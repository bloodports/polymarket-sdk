# WebSocket subscriptions

For low-latency CLOB quotes on a fixed list, start with [a dedicated book reader](#run-a-dedicated-book-reader). Use [a stream pool](#share-connections-between-readers) for independently cancellable readers. For a single fixed group create a client and a list of typed interests. `subscribe` validates the list, builds a connection plan and returns a linear handle. **Network activity starts at `run`.** There are no background tasks after `run` returns.

```blood
pub fn watch(c: polymarket.Client, asset: polymarket.AssetId) needs {
    polymarket.RealtimeConnection, polymarket.RealtimeObserver, std.tasks.Tasks, std.sys.Random,
} fails { polymarket.Error } {
    let market = polymarket.Subscription.new([asset.clone()], true)?
    let group = c.subscribe([.Market(market), .Sports])?
    defer group.close()
    group.run(3)?
}
```

Install `std.sys.Host`, `http.DnsLookup`, `std.tasks.PoolTasks`, a shareable `RealtimeObserver` and `polymarket_native.Feeds` at the entry point. The [single-event example](../examples/discover/watch.blood) shows the simpler market-only provider. The [offline replay](../examples/discover/mixed_feeds.blood) uses the same public plan, drivers and message types without a network.

## Discover and stream a real book

```bash
blood --frozen run discover.pool.main -- --discover
```

[The consumer example](../examples/discover/pool.blood) reads a Gamma page and a CLOB book. It starts two public readers on the same connection, cancels the first after its opening snapshot and checks the second. It applies the streamed snapshot to a new `LiveBook` for the HTTP book's condition and asset. It prints the streamed best bid and ask, sequence when available and the outcome ID. The HTTP and WebSocket observations can legitimately differ in time or price.

If the network requires a proxy, [choose a provider](#public-feeds-over-a-proxy). For example, `blood --frozen run discover.pool.main -- --discover --system-proxy` uses curl for the read-only discovery calls and the example's system TLS channel for the stream. Replace `--discover` with the outcome ID to skip discovery and HTTP entirely.

## Choose a delivery model

| Provider | Callback or effect | Use |
| --- | --- | --- |
| [`BookFeeds`](#run-a-dedicated-book-reader) | `BookObserver.on_frame` | Apply one complete market frame, borrow the current books and request fresh snapshots for individual gaps. |
| `SharedFeeds` | `StreamWatch.next` or `poll` | Subscribe and unsubscribe while running. Independent readers share sockets within one pool. |
| `Feeds` | `RealtimeObserver.on_event` | Receive one event per decoded message or batch element. A rejected price filter fails the complete group. |
| `IndexedFeeds` | Also `TopicObserver.on_topic` | Receive one additional callback per matching topic in original input order. For example, a change to both assets may match two subscribers. Process the event only once if updating shared state. |
| `ControlledFeeds` | Also `RealtimeControl.poll` and `dropped` | Replace a watchlist in place and observe data loss. A rejected price filter is a `PriceRejected` event. Other accepted filters remain usable. |
| Host transport | `Subscriptions.driver(index)` | Send `initial()`, process `receive_checked` or `receive`, transmit pending frames from `poll` and `FeedStep.send`. Discard the driver after any socket loss. |

The connection observer runs before the indexed callbacks. Returning false stops sibling workers. Different sockets may call the observer concurrently. Keep handlers bounded and coordinate shared state explicitly. `Feed.recipients(event)` gives the original static listener indices for offline replay. Sequence gaps belong to a physical channel. The connection observer receives them even when there is no logical recipient.

## Run a dedicated book reader

Choose `BookStream` for one fixed set of outcomes with a single consumer. The callback runs on the socket reader. It sees all changes in a complete message before the next read, including both halves of a mirrored update. Keep it short. A slow callback delays the next message, heartbeats and recovery. Use [a pool](#share-connections-between-readers) when independent readers need their own bounded queues.

```bash
# Replay a missed change and recovery offline
blood --frozen run discover.books.main

# Read the first fresh, synchronized pair from five high-volume candidates
blood --frozen run discover.books.main -- --discover

# Or supply the condition and the two token IDs in display order
blood --frozen run discover.books.main -- --live "$CONDITION" "$FIRST" "$SECOND"
```

The [example](../examples/discover/book_stream.blood) requires both books to be tracking the same revision, each with a bid and ask no more than five seconds old. Live mode stops after the first eligible quote or a 20-second timeout. Supply `--proxy` last to use a trusted HTTP CONNECT proxy from `HTTPS_PROXY`. That mode uses curl for public discovery and `PublicProxyBookFeeds` for the production market socket. Both native socket providers use your chosen [TLS layer](clients.md#choose-a-tls-provider). To use the example’s [OpenSSL adapter](#try-system-tls-in-the-example) instead, pass `--system-proxy` in place of `--proxy`.

```blood
pub fn stream_pair(market: polymarket.ConditionId, first: polymarket.AssetId,
    second: polymarket.AssetId) needs {
    polymarket.BookObserver, polymarket.BookConnection, std.sys.Random, std.tasks.Tasks,
} fails { polymarket.Error } {
    let stream = polymarket.BookStream.new([
        (market.clone(), first.clone()), (market.clone(), second.clone()),
    ])?
    stream.run(2)?
}
```

Provide `std.sys.Host`, `http.DnsLookup`, `std.tasks.PoolTasks`, your TLS provider, a shareable `polymarket.BookObserver` and `polymarket_native.BookFeeds(env)`. The example shows the full composition. See [the CLOB protocol](https://docs.polymarket.com/api-reference/wss/market) for the wire rules.

- In `on_frame(books, stats)`, inspect `stats.dropped` and call `books.checked_pair_view(first, second, now_ms, max_age_ms)`. Decode counts include duplicates and unrelated assets. The [pair check](#find-out-why-a-pair-is-unavailable) determines whether a price is usable. Copy a quote only when it must outlive the callback.
- Return false to shut down cleanly. Clear retained prices in `disconnected()`, including on normal completion. `run(2)` permits two retries in total with jitter. Terminal errors such as a policy refusal stop the run. Cancel the task scope to interrupt waits or signal `cancelled()`. The native reader checks the observer between reads and every 100 ms during long backoff.
- `BookStream.new` requests custom events by default. On a gap or changed publisher epoch it withholds that outcome, unsubscribes and subscribes again. It coalesces further requests until a full snapshot arrives. Other outcomes remain readable. A malformed sibling invalidates all unresolved books at its position. Later valid snapshots in the same frame can restore them.
- The default `snapshot_timeout_ms` is 10,000. An overdue opening or replacement snapshot ends the connection. On reconnect every unresolved book starts empty. A tracking quote requires a sequenced snapshot. The [freshness rules](#follow-clob-depth) explain cached snapshots without a cursor.

For a custom transport implement `BookConnection.listen`. On each new socket send `initial()?` once, create a new `MarketDecoder`, then call `poll()?` before every read, including while idle. Write **every** returned text frame in order. `.None` stops the socket. Pass complete UTF-8 messages, including `PONG`, to `receive(raw, mut decoder)?`. Forward data or loss to the observer and close the socket on every exit. `run` clears the stream and notifies the observer. If you drive these methods yourself without `run`, call `disconnected()` after a failed write, disconnect or cancellation.

### Read a borrowed text payload

For a transport that already supplies a complete WebSocket **text** message as a byte slice, use `stream.receive_bytes(payload, mut decoder)?`. If your host manages all deadlines and subscriptions, call `books.ingest_bytes(payload, mut decoder)?` on `LiveBooks`. Both accept the UTF-8 payload after WebSocket framing, reassembly and any negotiated decompression. Keep handling ping, pong, close and binary opcodes in the transport. Only a text message containing `PONG` acknowledges the CLOB heartbeat.

The slice may be recycled as soon as the method returns. Check `stats.dropped`, then read the book's current state, age and sequence. End the quote borrow before the next receive. The [payload tests](../sdk/book_payload_tests.blood) cover reuse and invalid UTF-8. A bad JSON envelope or invalid UTF-8 invalidates the group. A dedicated reader also disconnects. A valid JSON batch can still contain individual bad events. Their positions determine which later snapshots can restore depth.

The ordinary `receive` and `ingest` methods use the same reader. A single familiar `price_change` is staged with `std.json.Pull`. The SDK checks the complete message and all market and asset IDs before applying the edits. Aliases, extensions, unfamiliar encodings, arrays and large frames use the document decoder. The reader discards optional best-price hints only after validating them. Actual best prices come from the maintained depth.

The warmed allocation budget covers the tested edit path after setup. An opening snapshot, a new level, a different message shape, retained hashes, larger fields, socket framing and TLS can each allocate. The native transport still uses the first-party WebSocket client's owned text messages.

## Share connections between readers

Use `client.stream_pool()?` with `polymarket_native.SharedFeeds`, `std.sys.Host`, `http.DnsLookup` and `std.tasks.PoolTasks`. The [two-reader example](../examples/discover/pool.blood) compiles and its [test](../examples/discover/pool_tests.blood) uses an offline peer. Run that test with `blood --frozen test -k "shared socket example"`.

For a running pool, `pool.subscribe_ready(topics)?` returns the owned watch only after every requested filter is ready. This convenience method mirrors awaiting a unified client subscription. It releases its registration on timeout, cancellation or refusal. The default queue capacity is 1,024 and the default timeout is 30,000 ms. Pass capacity and timeout as the second and third arguments. Always consume a returned watch with `defer watch.close()`.

To control registration and readiness separately, use the following sequence.

1. Register with `pool.subscribe(topics, capacity)?`. Validation is synchronous. Call it before or during a run. One queue belongs to each watch. The default capacity is 1,024 messages, with a range of 1 through 65,536. A full queue ends only its own watch with `Error.StreamOverflow(capacity)`.
2. Inside a task scope, start `let runner = fork { try pool.run(5) }`. Use one runner per pool. New watches wake an idle runner. `run(5, true)` also stops and closes the pool once the last watch leaves. `connections()` reports the number of desired sockets, including ones still connecting.
3. For an acceptance barrier use `watch.wait_ready(10000)?` with a timeout in milliseconds. It leaves the watch active on timeout. `watch.ready()?` is false during a reconnect. Readiness means writes succeeded and Polybolt accepted every requested price key. A `PriceSubscribed` notification can arrive before the full batch settles. Wait for readiness to exclude a later rejection of the whole request. It gives no guarantee that a book snapshot has arrived.
4. Read `watch.read(.Some(100))?` for `.Message(item)`, `.Idle` or `.Closed`. Use `.Some(0)` for a nonblocking check and omit the argument for an indefinite wait. The lower-level `poll(100)?` returns `.None` on both timeout and local close. Cancelling a waiting task leaves the watch usable. A dequeue that wins the race with task cancellation still delivers its message. Terminal socket errors and refused filters fail only the dependent watches. Cancelled or failed watches discard any queued data.
5. Call `watch.cancel()` to stop that reader, `pool.close_subscriptions()` to stop all current readers, or `pool.cancel()` to stop the runner permanently. Join the runner with `std.tasks.Task.join_ok(move runner)` and inspect its result. Consume all watches and the pool with `close()` on every path. The last watch leaving an endpoint triggers a clean socket close. No watch or pool close revokes credentials.

| `StreamMessage` | Action |
| --- | --- |
| `.Event { topic, event }` | Use the zero-based topic index in this watch. An event matching two filters reaches both. A new price listener can receive a `PriceSubscribed` confirmation and a price history snapshot from the same connection. |
| `.Disconnected { channel, attempt }` | Invalidate state from that socket before processing any subsequent data. The runner emits this notice when it schedules a retry. Terminal failure reaches the reader as an error. |
| `.Gap { channel, previous, current }` | Resynchronize the affected channel before consuming deltas. |
| `.Dropped { channel, count }` | Treat malformed frames, unsupported binary frames or reported message loss as a possible data gap. |

Each pool belongs to one fixed client and credential scope. Provider and Chainlink key boundaries are preserved. Removing a filter leaves unrelated price keys on their original sockets. Reconnects reset both sequence and acceptance state. The [comparative replay](../examples/discover/shared_feeds.blood) exercises wire changes and listener delivery with a separate registration and removal.

### Share a market socket safely

A watch owns one bounded queue, even when it has several topics. An update for both outcomes produces **one** event for a topic that follows both. If two different topics match, the same watch receives two events in topic order. Each event retains the entire update. Size the queue for matching topics per frame and for the longest expected pause in your reader.

For example, to maintain both sides with one consumer, register a single `.Market` topic containing both tokens. Feed the event to [`LiveBooks`](#follow-both-outcomes-on-one-watch) once. To isolate a slow analytics reader from a quote reader, register two separate watches on the same pool. Each can fail or stop independently.

The shared pool looks up token listeners for ordinary books, trades, tick sizes and price changes. For changes covering two tokens, it merges the listener lists in registration order. It evaluates the full topic predicates for larger sets and custom events. Retiring multiple readers in a single delivery closes each queue and removes their subscriptions in one pass. A consumer that receives `StreamOverflow` must discard its state and start a fresh watch. Calling `poll` on the old watch cannot restore a missing update.

See the [delivery and overflow measurements](performance.md#dispatch-to-many-readers) and [how to reproduce them](../CONTRIBUTING.md#time-the-subscription-pool-and-reader).

### Follow CLOB depth

A `new_market` carries optional price bands in `Update.Listed.details.tick_table`.
On `tick_size_change`, match `.Tick { asset_id, current, tick_table, .. }`.
The new field is experimental. Older exhaustive patterns need `..`.
A missing or null table on a change restores the scalar tick. The local book
ignores older tick messages and retains the latest rule in `info()` and
`materialize()` until replacement or invalidation. A rule change never
refreshes depth. After a fresh snapshot, fetch [the full grid](market-data.md#price-dependent-ticks)
when you need to price limits. A book's scalar tick alone cannot establish the grid.

Use `parse_frame` to inspect a whole frame. A future textual trade side is returned as `.Unknown(original)`. For delivery, `parse_market_batch`, `MarketDecoder.decode_into` and the pool count an unsupported side as a dropped event, matching the unified protocols. This invalidates depth at that point in the frame. A later snapshot can restore it. A numeric side always fails the schema.

[Market messages](../fixtures/clob_stream.json) carry prices, quantities and timestamps as strings. A blank optional decimal means no value. Absent or null timestamps remain unknown. A numeric or blank timestamp makes the message unusable. The [wire comparisons](differences.csv) record Python's more permissive decoding.

Use `event.condition_id()` to retrieve a typed ID. New-market announcements use the separate optional `condition_id`, independent of the opaque `market` string. Unknown events have no inferred condition. Books, price changes, trades, tick sizes, best quotes and resolutions require a 31- or 32-byte hexadecimal condition. A malformed ID counts as damage in the [batch reader](#locate-damage-within-a-batch). Compare parsed IDs with `a.same_bytes(b)` to ignore hexadecimal letter case while preserving width. `text()` and structural equality retain the original spelling.

Maintain one `LiveBook.new(condition, asset)` for each asset. Pass each message from the associated watch to `book.apply_message(message)?`. A dropped market frame produces `.Gap`. A market disconnect produces `.Missing`. Both states immediately clear both sides. A resolution stays terminal until an explicit `reset()`. Perpetuals and reference price gaps do not affect a CLOB book.

If a watch closes, overflows or fails, reset the book yourself. The queue is no longer available to deliver a final loss notification. Use `defer book.reset()` when a book can outlive its read loop. Rebuilding depth requires a new snapshot. Never apply the first delta after a gap to old levels.

A dedicated reader can apply messages and handle terminal failures in one call.

```blood
pub fn update(mut book: polymarket.LiveBook, watch: polymarket.StreamWatch) -> bool fails { polymarket.Error } {
    match book.read(watch, .Some(100))? {
        .Message(.Tracking) => return true,
        .Message(_) | .Idle | .Closed => return false,
    }
}
```

Omit the timeout to wait indefinitely. Pass `.Some(0)` to check the queue without waiting. `.Idle` preserves the most recent depth. `.Closed` clears it. A terminal reader error, including `StreamOverflow`, invalidates depth before returning the error. A resolved book stays resolved. Only one reader should consume a watch. For multiple assets, [apply each message to an indexed set](#follow-both-outcomes-on-one-watch).

Read [a local two-sided quote](market-data.md#read-a-local-quote) with `book.fresh_top(now_ms, maximum_age_ms)`. Check `book.fresh(now_ms, maximum_age_ms)` before relying on deeper levels. It requires a sequenced snapshot, continuity after that snapshot and a timestamp no later than the supplied clock. The [market protocol](https://docs.polymarket.com/api-reference/wss/market) allows the initial cached snapshot to omit its cursor. In that case the book stays `.Unsequenced` even when `sequence()` starts returning a cursor from later changes. Those changes can expose a new gap. They cannot establish that untouched levels in the cached snapshot were current. A full snapshot at the same or a newer cursor establishes `.Tracking`. A fresh epoch can also start from a full snapshot.

Use the `epoch` and `seq` on each asset. A frame's top-level `sequence` can count other messages. The [cross-SDK boundary cases](../benchmarks/README.md#compare-decoded-market-events) check the largest accepted counter, 9,007,199,254,740,991. A larger value is treated as missing. A change without a usable cursor after sequenced depth puts the book in `.Gap`. A legacy hash cannot restore it.

Before the first snapshot (`.Missing`) and after a gap (`.Gap`), `sequence()` returns `.None` and the book has no usable depth. Within that connection the SDK still remembers the highest sequence observed for the asset in its current epoch, including changes that beat the opening snapshot on a new or replacement socket. If it saw sequence 13, a delayed snapshot at 12 cannot restore the quote, even with a recent timestamp. A full snapshot at 13 or later can. A snapshot from a new publisher epoch can start at a lower counter. Disconnects and an explicit `reset()` clear this threshold.

Read `book.level_count(.Buy)` for standing bids and `book.level_count(.Sell)` for asks. `book.level(.Sell, 0)` returns the best ask. Rank increases away from the touch, and an unavailable rank returns `.None`. This rank order differs from the HTTP book's wire order.

Use `book.info()` for snapshot metadata. Tick and last-trade changes update it without refreshing the depth timestamp. A new snapshot replaces metadata and an invalidation clears it. The optional hash is only the latest wire identifier and is cleared by an update without a corresponding hash.

`book.materialize()?` returns an independent `Book` in HTTP wire order if the stream supplied a minimum size, a supported tick and the negative-risk flag. Missing fields yield `.None` and an unsupported tick produces a schema error. The exported value can be used with `Book.estimate` or the [Arrow projections](frames.md). Keep the live sequence and freshness checks separate.

Use `book.estimate(.Buy(collateral))?` or `book.estimate(.Sell(shares), .Partial)?` to price directly against the live depth. The exact marginal-price calculation and fill policies are shared with `Book.estimate`. A missing tick requires the caller to provide one, for example `book.estimate(depth, .Full, .Some(.Cent))?`. A supplied tick conflicting with a feed update fails. Both sequenced and unsequenced snapshots support estimation. Run your own freshness check before using an estimate.

#### Inspect every row or reject the frame

Use the strict path when one bad sibling should reject the whole message. Starting in v0.1.1, `MarketDecoder.parse_frame_into` has the same inspection semantics as `parse_frame`. Keep a decoder and a vector per connection. The method replaces the contents of the vector on success and empties it on error. Copy or move any value you need to retain before the next call.

```blood
pub fn inspect_price_changes(text: str, mut decoder: polymarket.MarketDecoder,
    mut events: Vec<polymarket.MarketEvent>) -> u64 fails { polymarket.Error } {
    decoder.parse_frame_into(text, mut events)?
    let count = 0u64
    for event in events {
        if event.update is .Changes(rows) { count += rows.len() }
    }
    count
}
```

This [inspection example](../examples/discover/bench_callbacks.blood) counts rows, including those with an unknown side. For live depth, use `decode_into` and `apply_batch` or use `ingest` directly. Those paths invalidate depth at the position of a dropped message.

The single-market native adapter reuses a decoder through `Heartbeat.receive_reusing`. A text `PONG` refreshes the heartbeat without calling the observer. A valid array is checked in full, then callbacks run synchronously in order. Returning `false` stops delivery. Cancellation is checked between callbacks. Pass only application text messages to the heartbeat.

#### Read a fresh quote without copying levels

Starting in v0.1.1, `LiveBook.fresh_top_view(now_ms, max_age_ms)` returns an `OutcomeQuoteView` only when `fresh_top` would return a quote. A missing side, stale or future timestamp, unsequenced snapshot or gap produces `.None`. The maximum age is inclusive. A crossed quote still has two sides. Its spread is negative.

The view includes `bid`, `ask`, `book` and `timestamp_ms`. `midpoint()` and `spread()` work on the original price strings, including half ticks and inputs wider than 18 significant fractional places. The derived values are owned. This [tested example](../examples/discover/levels.blood) returns them in that order.

```blood
pub fn fresh_metrics(book: polymarket.LiveBook, now_ms: u64, max_age_ms: u64)
    -> Option<(polymarket.Price, polymarket.SignedAmount)> fails { polymarket.Error } {
    let .Some(q) = book.fresh_top_view(now_ms, max_age_ms) else { return .None }
    .Some((q.midpoint()?, q.spread()?))
}
```

End the read before mutating the book. To keep a copy, use `q.to_top_of_book()` for the two levels or `q.to_outcome_quote()` to include the asset ID and depth timestamp. Each leg of a [paired view](#inspect-both-outcomes-before-the-next-update) offers the same methods.

Run `blood --frozen test -k 'fresh metrics' -k 'borrowed quote'` to check the freshness boundary, gaps, precision and ownership.

#### Scan fresh depth without copying levels

Starting in v0.1.1, `book.level_view(side, rank)` borrows the same level that `book.level(side, rank)` copies. It returns `.None` for a missing rank. Finish using each view before applying a message, resetting or disconnecting. Blood enforces that lifetime, including when the book comes from `LiveBooks.get_view`. To keep a row, call `level` or `row.to_owned()` before updating the book.

This example sums up to `limit` bids in millionths of a share. A stale or unsequenced book returns `.None`. A fresh book with no bids returns `.Some(0)`. A size that cannot be represented exactly or a sum that overflows raises an error.

```blood
pub fn bid_size_micros(book: polymarket.LiveBook, now_ms: u64, max_age_ms: u64,
    limit: u64) -> Option<u64> fails { polymarket.Error } {
    if !book.fresh(now_ms, max_age_ms) { return .None }
    let total = 0u64
    for rank in 0..std.num.min(limit, book.level_count(.Buy)) {
        let .Some(row) = book.level_view(.Buy, rank) else { return .None }
        let units = row.size.atoms(6)?
        total = total.checked_add(units) catch { _ => fail .Precision }
    }
    .Some(total)
}
```

Run the [example and its checks](../examples/discover/levels.blood) with `blood --frozen test -k 'sum fresh bid sizes'`. Compare copying and borrowing the same 32 ranks with `blood --frozen bench examples/discover/levels.blood`. The wide sizes include trailing zeros so both formats represent the same amount.

#### When a missing update becomes visible

Suppose the last snapshot for one outcome has sequence 41. A change at 42 never reaches the reader. Without a loss notification, the reader learns about the gap only when it sees a higher sequence.

| What arrives | State | Can the consumer use the depth? |
| --- | --- | --- |
| Snapshot 41 | `.Tracking` | Only while the snapshot is fresh. |
| Nothing, or just a heartbeat | `.Tracking` | The original timestamp still applies. Once it ages out, stop using the book. |
| Change 43 | `.Gap` | No. The SDK clears both sides. |
| Delayed change 42 or snapshot 41 | `.Gap` | No. These cannot establish a complete book at 43. |
| Snapshot 43 | `.Tracking` | Check freshness again. The other outcome can still be missing. |

Use a clock in UTC milliseconds. Evaluate freshness when **using** a quote, including after an idle read. A heartbeat proves nothing about the age of a book. After a loss on one leg, use [the paired checks](#find-out-why-a-pair-is-unavailable) before combining outcomes. The [seeded replay](../benchmarks/README.md#replay-missing-and-duplicate-updates) exercises this sequence, duplicates and one-sided recovery without a network.

### Follow both outcomes on one watch

Build a `LiveBooks` set from the condition and asset pairs returned by discovery. Each asset ID must be unique. For a running pool, pass `[.Market(books.subscription())]` to `pool.subscribe_ready`. The subscription keeps the registration order and enables the extra market events. Use `books.subscription(false)` for the basic stream. Close the watch on every exit path.

Call `books.read(watch, .Some(100))?` **once per message**. This applies updates to the indexed assets and returns the original `.Message(message)` for inspection. An `.Idle` poll leaves depth unchanged. A clean close clears unresolved books. An error on receive or application marks them unusable. When using your own socket, call `books.ingest(frame, mut decoder)?` exactly once per complete text frame and `books.disconnected()` on connection loss. The returned counters describe decoded events and damage, including events that leave a quote unchanged.

An asset-specific sequence gap invalidates only that book. Damage without a reliable asset ID clears the whole set at the point of loss. Later snapshots in the same frame can restore individual assets. A resolution stays terminal across reconnects. Call `books.reset()` to explicitly forget every state, including resolutions.

`books.get_view(id)` borrows a book until its last use. For a pair, use `books.fresh_pair(first, second, now_ms, max_age_ms)`. It returns an owned `QuotePair` only when two distinct assets have the same condition, epoch and sequence. Each book must have a timestamp no later than `now_ms`, satisfy the age limit and have both a bid and an ask.

The result includes `condition_id`, `sequence` and two `OutcomeQuote` values in request order. Each has its own `asset_id`, `timestamp_ms` and `top`. These values survive a disconnect as historical data. Read the pair again before relying on its freshness. This [tested example](../examples/discover/pair.blood) computes both midpoints.

```blood
pub fn aligned_midpoints(books: polymarket.LiveBooks, first: polymarket.AssetId,
    second: polymarket.AssetId, now_ms: u64, max_age_ms: u64)
    -> Option<(polymarket.Price, polymarket.Price)> fails { polymarket.Error } {
    let .Some(pair) = books.fresh_pair(first, second, now_ms, max_age_ms) else { return .None }
    .Some((pair.first.top.midpoint()?, pair.second.top.midpoint()?))
}
```

Run `blood --frozen run discover.pair.main` to see the second token catch up. The unified [market binding](https://github.com/Polymarket/ts-sdk/blob/4e6c363532876956054865efe5648f4b5e4e2f93/packages/bindings/src/subscriptions/clob.ts#L103-L121) specifies that both outcome tokens share the market counter. Track it separately for each asset. The example uses synthetic snapshots. The equality check is a conservative policy. Never align unrelated markets by counter alone. A quote describes visible liquidity at an instant and gives no guarantee of execution.

### Find out why a pair is unavailable

Use `try books.checked_pair(first, second, now_ms, max_age_ms)` for diagnostics. It uses the same checks as `fresh_pair`. The success case owns both quotes. The failure case returns a [`PairUnavailable` value](../sdk/quote_pair.blood). It never includes a partial or stale quote.

| Reason | What to check |
| --- | --- |
| `.SameAsset`, `.UnknownAsset(leg)`, `.DifferentMarkets` | Verify the two asset IDs and the condition used to build the set. |
| `.NotTracking { leg, state }` | Wait for a sequenced snapshot after a gap or disconnect. A resolved market is terminal. |
| `.MissingTimestamp(leg)`, `.Future { leg, ahead_ms }` | Check the feed timestamp and host UTC clock. |
| `.Stale { leg, age_ms }` | The last depth update is older than the limit. Wait for new data. |
| `.NoSharedSequence` | One side can arrive before its sibling. Read the next message. |
| `.IncompleteDepth(leg)` | A quote needs at least one bid and one ask on each book. |

`PairLeg.First` and `PairLeg.Second` follow argument order. The SDK checks identity, each book's state and timestamp, the common revision, then depth. The age limit is inclusive. The [boundary tests](../sdk/quote_pair_tests.blood) include future timestamps and unsigned integer limits.

### Inspect both outcomes before the next update

Starting in v0.1.1, `books.checked_pair_view(first, second, now_ms, max_age_ms)` borrows both books with the same checks and `PairUnavailable` reasons as `checked_pair`. Use it only when both tokens share a market cursor. Each leg exposes `bid`, `ask`, `timestamp_ms` and `book`. For example, `pair.first.book.level_view(.Buy, 1)` reads the second bid on the first token. Treat `pair.sequence` as a common revision, never as a timestamp.

This example measures the smaller quantity displayed at the two best asks in millionths of a share. It rejects a missing revision, stale data, excess precision or overflow. The displayed sizes can change before execution.

```blood
pub fn paired_ask_micros(books: polymarket.LiveBooks, first: polymarket.AssetId,
    second: polymarket.AssetId, now_ms: u64, max_age_ms: u64)
    -> u64 fails { polymarket.PairUnavailable, polymarket.Error } {
    let pair = books.checked_pair_view(first, second, now_ms, max_age_ms)?
    std.num.min(pair.first.ask.size.atoms(6)?, pair.second.ask.size.atoms(6)?)
}
```

Finish reading the view before the next `ingest`, `apply`, `read`, reset or disconnect. Use `pair.to_quote_pair()` to keep the current quotes and cursor beyond that point. The owned value retains the original timestamps. Recheck freshness when making a new decision.

Run the [consumer test](../examples/discover/levels.blood) with `blood --frozen test -k 'paired liquidity read'`.

### Read a live pair

The [public pair reader](../examples/discover/pool_pair.blood) requests five open markets by 24-hour volume. It skips markets with missing book identifiers and those marked inactive, closed, archived or unavailable for orders or books. A busy market can still have an empty bid side. The example subscribes to both assets of every eligible market on **one socket**.

After each message the reader checks the candidates in page order. It returns the first pair with two-sided depth, a common revision and two fresh timestamps. Both tokens must belong to the same condition. The reader closes its watch and pool before printing the question, the market's own outcome labels and the two midpoints. To require one particular market, call `opening_pair(client, market, max_age_ms)` in the example. It never substitutes a different market.

```bash
blood --frozen run discover.pool.main -- --pair
```

On an HTTP CONNECT network, append `--proxy` or opt into the [example's system TLS adapter](#try-system-tls-in-the-example) with `--system-proxy`. To compile and test this path as an independent Git consumer, use `scripts/check-consumer --pair direct` or choose `proxy` or `system-proxy` explicitly. Omit `--pair` for the offline mock peer.

The example gives up after 20 seconds, eight seconds of inactivity or 256 messages. Each quote must be at most 30 seconds old according to the host's UTC clock. Unsequenced initial books, one-sided depth or a slow market can legitimately produce no pair. An idle or message-limit timeout includes the last candidate's failure reason when available. The outer deadline may expire first. Duplicate token assignments or a dropped message stop this short example. These time and message limits are example choices.

### Choose a reconnect budget

`pool.run(5)` allows five retries over the lifetime of each physical route. For a service that stays up across separate outages, use `pool.run(5, false, .PerOutage)`. In that mode each successful connection resets the retry budget. A connection counts after its initial write succeeds. Polybolt must also finish accepting a price filter. Authentication alone cannot renew the budget.

Both modes reset the random backoff after successful establishment. The first retry in an outage reports `attempt: 0`. Fatal errors and cancellation still stop retries. On a disconnect, discard the previous book and wait for a complete new snapshot. The SDK never reposts a trading command as a result of a streaming reconnect.

### Placement after reported loss

A positive Polybolt `dropped` count halves that socket's target for new filters, from 64 down to a minimum of one. Reports within five seconds count once. Polling after 60 quiet seconds restores the full target. A smaller `price_limit` on `stream_pool` remains a hard ceiling. These rules affect new keys only. Existing filters keep their sockets and another reader of the same key can still join.

[Thirteen placement cases](../fixtures/price_routing.json) compare socket counts and distinct accepted keys after two public subscriptions in each SDK. The first subscription holds `size` filters. The second requests `add` more, or reuses the first key when `add` is zero. `source` selects a [healthy snapshot or a loss report](../fixtures/price_stream.json).

A malformed message or an unrecognized binary frame is reported to readers as a loss. It does not lower the target. For a manually managed driver, use `PriceCapacity.record_loss()` on server reports and `.target()` when placing new filters.

### Handle a refused price operation

A channel-specific rejection ends the readers of that filter. A request-wide rejection affects the new batch, including any filters confirmed earlier within that same request. The SDK keeps older listeners alive. It sends a cleanup unsubscribe before retrying a symbol. If removal itself fails, the transport cannot establish the remaining server filters. It reconnects within the chosen retry budget and requests only the surviving filters.

[Six refusal transcripts](../fixtures/price_refusals.json) check the ordered subscribe and cleanup frames, reconnection count and delivery to the pre-existing listener. The simulated peer can acknowledge a single symbol before refusing the batch.

For a custom socket, `FeedDriver.receive` exposes one `PriceRejected` per affected key. `receive_checked` instead fails the whole operation on the first refusal. Authorization rejections are terminal except for `auth_unavailable`.

### Read a PolyBolt price timestamp

The [PolyBolt schema](https://ws-live-v2.polymarket.com/asyncapi.json) separates four clocks. All are Unix milliseconds. On Chainlink v8, v11 and v14 spot feeds, a fresh observation can carry an older measurement.

| Blood field | Wire field | Meaning |
| --- | --- | --- |
| `PricePoint.timestamp_ms` | `timestamp` | Observation time used to order and expire points in history |
| `PricePoint.measurement_ms` | `measurement_timestamp` | Optional original vendor measurement time on a live point or a snapshot row |
| `PriceData.Update.received_ms` | `received_at` | Optional upstream stream time on a live update |
| `PriceEvent.timestamp_ms` | `ts` | Producer time for the message envelope |

Use `measurement_ms` to check the age of the underlying data when available. It can repeat, lag or move backwards. Treat `.None` as unknown. Compare the timestamp with the clock before subtracting unsigned values. A malformed measurement rejects the entire event, including any earlier rows in that snapshot.

```blood
test "Read the original measurement time" {
    let raw = r#"{"v":1,"seq":12,"ts":1105,"channel":"price.equity","payload":{"symbol":"aapl","source":"chainlink","timestamp":1100,"measurement_timestamp":944,"received_at":1102,"value":7,"full_accuracy_value":"7.0000"}}"#
    let .Some(event) = polymarket.PriceEvent.decode(raw)? else { fail polymarket.Error.Schema("price event") }
    let .Update { point, received_ms, .. } = event.data else { fail polymarket.Error.Schema("price update") }
    assert point.measurement_ms == .Some(944)
    assert point.timestamp_ms == 1100 && received_ms == .Some(1102)
    assert event.timestamp_ms == 1105
}
```

The [offline price replay](../examples/discover/price_stream.blood) checks a snapshot and two newer observations with vendor times of 945, 944 and 944 ms. All three observations remain in history.

### Join an active Polybolt filter

A new reader on a shared price key receives its current confirmation, then the latest `PriceData.Snapshot` when available. `.Updates` readers skip the snapshot. The SDK maintains the same two-minute history even if earlier readers selected only updates. Equal timestamps replace a point, a new source starts a new history and an older equity quote can still change market status. A new snapshot keeps the data timestamp, never the reader's join time. Check freshness separately.

`PriceHistory.apply` advances an ordered window in amortized constant time. A server snapshot may be unordered. In that case updates scan the window in wire order until the retained samples are ordered again. A point expires at exactly 120,000 ms of age relative to the incoming observation. `current()` returns an independent snapshot and copies the visible points. Use incoming updates directly for a per-tick calculation and request a replay when a reader joins or needs the full window.

The replay counts against the reader's queue limit. Allocate at least two slots per active price key plus room for incoming events. A write barrier separates the initial history from subsequent live updates. For PolyBolt, a sequence gap or an explicit `dropped` count affects every symbol on that price channel. Only watches of the affected channel receive the loss signal. Other channels keep their cached history, even on the same socket. The socket still reduces capacity for new filters after an explicit drop. Unattributed transport loss clears history and alerts readers across the socket. Reconnects and removal of the final listener for a key discard confirmations too. Market order books are separate and require a new snapshot after loss.

To pass a price filter to a new reader without a break, subscribe the second watch and await its readiness **before** cancelling the first. Once all listeners leave a key, a later registration must wait for a fresh acknowledgment. This holds even when both changes arrive between socket polls. A pending reply from the old request cannot establish or reject the replacement.

[Thirty-two late-join cases](../fixtures/price_replays.json) feed the [same recorded prices](../fixtures/price_stream.json) to a first listener in each SDK. The second subscription must reuse the connection and produce one snapshot matching source, status, timestamps, sequence and full-precision values. Cases 21–32 include unsorted snapshots, duplicate observations, empty replacements, the exact 120-second cutoff and source changes on all four channels. The [eight handoff cases](../fixtures/price_rejoins.json) vary the order of close and subscribe with an independent reader holding the socket open. They compare the exact unsubscribe and subscribe sequence and the first price data after handoff. The one-based `source` field identifies the input. All credentials in these tests are synthetic.

For a custom `SharedConnection` provider, send the optional `SharedFeed.initial()` frame, then call `written()` even if there was no frame. Repeat for each ordered `poll()` batch and return on `.None`. Feed text to `receive` and immediately send its optional reply. Count binary or malformed transport data with `dropped`. Never acknowledge a failed write. Bound all socket waits, poll during quiet periods, and close on every exit. The native provider checks for changes at least every 100 ms while waiting on an idle, connected socket.

## Public feeds over a proxy

The default provider connects directly. To use a trusted HTTP CONNECT proxy, parse an explicit origin with `polymarket_native.PublicProxy.parse("http://proxy.example:8080")?` and install `polymarket_native.PublicProxyFeeds(proxy)` in place of `SharedFeeds`. The library never reads proxy settings on its own.

The proxy receives only the destination host and port. Blood handles the TLS handshake for the production hostname, checks the certificate and negotiates the WebSocket. A TLS-intercepting proxy with a locally trusted CA can see messages. Only use proxies you trust.

This provider accepts the production market, sports and public perpetuals sockets. It rejects custom endpoints, extra headers, credentials in proxy URLs, authenticated subscriptions and non-HTTP proxies. The pinned dialer needs an IPv4 address for the proxy. The tunnel has a 10-second setup deadline, an 8 KiB response header limit and no redirect or authentication fallback.

The [two-reader example](../examples/discover/pool.blood) can opt into `HTTPS_PROXY` or `https_proxy`. Set `ASSET_ID` to an active CLOB outcome ID.

```bash
blood --frozen run discover.pool.main -- "$ASSET_ID" --proxy
```

### Supply your own TLS channel

Implement [`SecureFeedStream`](../native/public_wire.blood) for the type that owns a verified TLS connection. Use `SharedConnection` for the pool or `BookConnection` for a dedicated reader. On every attempt follow these steps.

1. Get the server name from `polymarket_native.public_feed_host(stream)?` for the pool or `polymarket_native.public_book_host()?` for dedicated CLOB books. Both enforce public production origins.
2. Open a new TLS connection to that host on port 443. Validate its identity and require HTTP/1.1. The host owns the deadline, trust store and socket lifetime.
3. Defer closure, then call `polymarket_native.run_public_feed(mut wire, mut stream)?` for the pool or `polymarket_native.run_public_books(mut wire, mut stream)?` for dedicated books. Blood's WebSocket client computes the upgrade request, handles framing and masks each outgoing frame with new random bytes.
4. Implement `read_feed` to append available bytes and return `.Ok(true)`. Return `.Ok(false)` only on a timeout. On EOF or an interrupted write return an error. Bound each read and honor the requested timeout so control changes can proceed. `write_feed` must consume the whole slice or fail.

Keep the byte transport local to one worker. On a clean local stop, Blood sends a normal close frame. The adapter closes the underlying channel on every exit. The pool or `BookStream.run` controls the retry budget. See [the in-memory byte peer](../native/public_wire_tests.blood) for fragmented data, pings, remote close, truncation and rejected writes.

The native adapters return `Error.Cancelled` when a dial is cancelled. For other handshake failures, `Error.Transport` distinguishes a DNS failure, a refused connection, a timeout and a TLS problem. A certificate error includes only Blood's certificate error code and the depth in the chain. Depth zero denotes the peer certificate. Check the trust store and the selected provider before retrying. Never disable certificate or hostname verification.

### Try system TLS in the example

The optional [OpenSSL adapter](../examples/discover/system_tls.blood) implements this interface for a single public smoke test. It starts `openssl s_client` from the host's PATH with explicit certificate and hostname verification, an empty child environment and a 20-second lifetime. It uses no shell. This process is confined to the example. Neither SDK package requires OpenSSL.

```bash
blood --frozen run discover.pool.main -- "$ASSET_ID" --system-proxy
blood --frozen run discover.books.main -- --discover --system-proxy
```

Use a trusted executable and system trust store. The example fails closed on a certificate error. It never switches providers automatically.

On the Linux test network, both native providers on Blood 0.0.29 rejected the intercepting proxy’s leaf certificate with `CertError.BadEncoding` at depth zero. The [AWS-LC consumer](clients.md#opt-in-to-aws-lc-in-a-consumer) had accepted this proxy on 0.0.28. With explicit `--system-proxy` both the pool and the dedicated reader returned a synchronized public pair on 0.0.29. These results apply to one proxy and trust store. Authenticated channels remain offline-only in development.

To exercise reconnect and the two other public channels, run the [read-only probe](../examples/discover/recovery.blood) explicitly.

```bash
blood --frozen run discover.pool.main -- --probe --system-proxy
```

The first reader signals the transport to interrupt **its own connection** after a sequenced snapshot. The probe requires the next disconnect to clear both sides, then waits for a new snapshot on a replacement socket. It also opens a public perpetuals ticker subscription and the public sports feed in turn. It can time out during quiet periods. It uses no credentials, opens no private channels and runs only on explicit request. This check is independent of CI.

## Select interests

| Topic | Selection | Access |
| --- | --- | --- |
| `.Market` | `Subscription.new(asset_ids, custom)`. Token IDs are the same outcome identifiers. Custom features enable best bid and ask, new markets and resolutions. | Public |
| `.Sports` | Full results, [score updates and slug patches](#read-sports-updates). | Public |
| `.Perps` | Trades, best bid and ask, order book, candles, tickers and statistics. The last two allow all instruments. One-second candles are HTTP only. | Public, experimental |
| `.User` | `UserSubscription.new(conditions)`. An omitted or empty filter requests all user markets. | CLOB account |
| `.Prices` | Crypto pairs, equities and 60-second TWAPs. Pass an explicit provider. Crypto uses canonical lowercase USD pairs. Equities support snapshots, updates or both. | CLOB account, plus a provider key for Chainlink |

A single group coalesces listeners by endpoint. Polybolt additionally partitions by requested provider and Chainlink key, with a default of 64 filters per connection. The current task pool supports up to 64 sockets per group. Direct calls to `client.subscribe` own separate connection groups. Use `pool.subscribe` on a common pool for socket sharing. The RFQ quoter and private perpetual sessions use distinct authenticated request/reply protocols.

## Read sports updates

Subscribe to `.Sports` once per connection. No subscription frame is required. The driver replies to lowercase `ping` with `pong`. A single connection can serve several local subscribers. Use the same `sports_event(text)?` decoder to replay a stored message offline.

| Event | Identity | What the reader can rely on |
| --- | --- | --- |
| `.Sports(game)` | Numeric `game.game_id` | Expanded result with league, status, score and both flags. `SportsResult.decode` accepts this form only. |
| `.SportsPatch(patch)` | Nonempty `patch.slug` | Partial update. Preserve the previous value when a flag is absent. A present `false` can clear it. |
| `.SportsScore(score)` | `score.key` is `.Game(u64)` or `.Metadata(str)` | No slug. A nonempty league, score field and both flags are required. Status can be absent. Prefer the numeric game ID when both keys are present. |

Check expanded results first, then slug patches. Keep the namespaces of the two score keys separate. The top-level `details.id` is never a substitute for either key. Store an opaque metadata ID verbatim, including leading zeros. On all three events, `details.live_state` keeps the source object in `raw_json`. For tennis, `tennis` exposes the two point strings, serving side and tiebreak flag. Points and server may be null at match end. Unknown serving sides retain the original string.

A provider can add new shapes to `id`, `metadataGameId` or `liveState` without invalidating an expanded result or slug patch. Inspect `details.unparsed` for `.Id(raw)`, `.MetadataGameId(raw)` and `.LiveState(raw)`. Each carries the JSON for that field. A missing or null value stays absent. The slugless variant requires the observed field types because it relies on these extensions to identify the game.

The [sports specification](https://docs.polymarket.com/api-reference/wss/sports.md) requires a slug. The public socket also sent slugless tennis and cricket scores on 2026-12-28. Neither pinned client delivered those messages. The score variant is a Blood extension based on that observation. The server can change this undocumented format. Match all three variants when upgrading an exhaustive consumer. See [synthetic replays](../fixtures/sports_stream.json) for accepted and rejected examples.

## Track readiness and loss

- The market and user channels send `PING` every ten seconds and require a `PONG` within 30 seconds. Sports responds to the server's lowercase `ping`. Perpetual data uses a JSON heartbeat.
- Polybolt uses `wss://ws-live-v2.polymarket.com/ws`. It authenticates before subscribing. Await a `PriceSubscribed` event for each expected symbol. `FeedDriver.awaiting_acceptance()` covers pending login and outstanding filter replies. The low-level `receive` reports individual rejections. `receive_checked` fails on the first refusal. Check the actual price source even when a provider was requested. TWAPs require Chainlink and a key ID.
- For control updates replay the complete desired watchlist on the first poll of each connection. Changes use ordered deltas. Keep different providers or provider credentials in different controlled groups because the control callback is keyed by channel.
- `FeedStep.dropped` records malformed items or server-reported losses. Do not trade on a book after a sequence gap. Track one `LiveBook` per asset or use an indexed `LiveBooks` set. Clear depth on disconnect and wait for a fresh snapshot. Check `state()`, `sequence()` and `fresh(now_ms, max_age_ms)` before using a quote. Unsequenced snapshots cannot establish continuity.
- Reconnect uses bounded full jitter, starting at 250 ms for ordinary feeds and one second for prices, capped at 30 seconds. Policy close 1008 is terminal. Polybolt 4001 and 4008 are terminal, while 4003 uses a ten-second drain window. Retry counts are per connection. In a fixed group, a terminal error cancels sibling sockets. A pool limits terminal errors to watches using the failed socket.

The single-market `stream(subscription, retries)` adapter uses the same close-code policy as the market channel in a group. `Observer.disconnected()` runs once after each connection attempt, including a clean exit. A 1008 close returns `Error.SocketClosed(1008)` immediately. An eligible close retains its numeric status when the retry budget expires. The native adapters discard peer reason text and raw network errors.

The HTTP upgrade, application messages and a Close frame can arrive in a single transport read. Both native WebSocket paths drain decoded events in wire order. After the protocol parser sees Close, they stop sending subscriptions and application heartbeats. A queued close code still reaches the retry policy if the peer disconnects before accepting the Close echo. A socket that closes during the upgrade never marks the watch ready. The [byte-stream fixtures](../native/public_wire_tests.blood) cover a policy close in the upgrade, a failed echo and a sports heartbeat followed by Close.

### Locate damage within a batch

For a manually driven connection, read `step.loss_before(i)` **before** dispatching `step.events[i]`. After the loop, check `step.loss_before(step.events.len())` even for an empty batch. The last call accounts for damage following the final valid event. The positions in `FeedStep` include any sequence-gap events added by the driver. When the peer sends only a loss count, the driver reports it at position zero.

The same lookup works on a `MarketBatch`, a `UserBatch` and a `PerpsMarketBatch` before conversion to a feed step. Market, user and perpetual subscriptions count only matching events when assigning positions. An unrelated valid event is filtered silently. A malformed entry can share a position with another malformed entry. `ControlledFeeds` invokes the loss callback in order. A pool delivers the corresponding `Dropped` messages in order.

For example, consider a matching snapshot, a valid quote for an unrelated asset, an unreadable entry and a matching price change. The [market driver](../sdk/feed_driver.blood) returns two events. The quote consumes no output slot. The loss belongs to position one, immediately before the price change. See the [ordering tests](../sdk/ordered_loss_tests.blood) for leading, adjacent and trailing losses. Processing all losses before the book would incorrectly make the first snapshot look fresh. Use `LiveBook.apply_batch` or `ingest` to apply the invalidation at the correct point. For private streams, reconcile outstanding state before relying on subsequent updates.

## Stop and verify

Call `group.cancel()` from the supervising scope to interrupt a running group. Join the child tasks and consume the handle with `group.close()`. The parent can borrow the group into `fork { try group.run() }` and retain the right to signal `group.cancel()`. A second runner on the same handle fails. A cancelled handle cannot restart. To stop multiple independently created groups together, register them with [a client session](clients.md). Explicit closure is separate from server-side credential revocation.

```bash
blood --frozen run discover.mixed_feeds.main
blood --frozen test -k 'shared runner'
blood --frozen test -k reconnect
blood --frozen test -k "socket"
```

The tests use local peers and synthetic messages. The cross-SDK comparison exercises both official managers through their public subscription APIs, including actual callback counts, refused filters, close and repeated close. Live delivery latency and availability depend on the network and have no guarantee here.
