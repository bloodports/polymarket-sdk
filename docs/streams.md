# WebSocket subscriptions

Create a client and a list of typed interests. `subscribe` validates the list, builds a connection plan and returns a linear handle. **Network activity starts at `run`.** There are no background tasks after `run` returns.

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

## Choose a delivery model

| Provider | Callback or effect | Use |
| --- | --- | --- |
| `Feeds` | `RealtimeObserver.on_event` | Receive one event per decoded message or batch element. A rejected price filter fails the complete group. |
| `IndexedFeeds` | Also `TopicObserver.on_topic` | Receive one additional callback per matching topic in original input order. For example, a change to both assets may match two subscribers. Process the event only once if updating shared state. |
| `ControlledFeeds` | Also `RealtimeControl.poll` and `dropped` | Replace a watchlist in place and observe data loss. A rejected price filter is a `PriceRejected` event. Other accepted filters remain usable. |
| Host transport | `Subscriptions.driver(index)` | Send `initial()`, process `receive_checked` or `receive`, transmit pending frames from `poll` and `FeedStep.send`. Discard the driver after any socket loss. |

The connection observer runs before the indexed callbacks. Returning false stops sibling workers. Different sockets may call the observer concurrently. Keep handlers bounded and coordinate shared state explicitly. `Feed.recipients(event)` gives the original static listener indices for offline replay. Sequence gaps belong to a physical channel. The connection observer receives them even when there is no logical recipient.

## Select interests

| Topic | Selection | Access |
| --- | --- | --- |
| `.Market` | `Subscription.new(asset_ids, custom)`. Token IDs are the same outcome identifiers. Custom features enable best bid and ask, new markets and resolutions. | Public |
| `.Sports` | All results. Handle partial `SportsPatch` messages as well as complete snapshots. | Public |
| `.Perps` | Trades, best bid and ask, order book, candles, tickers and statistics. The last two allow all instruments. One-second candles are HTTP only. | Public, experimental |
| `.User` | `UserSubscription.new(conditions)`. An omitted or empty filter requests all user markets. | CLOB account |
| `.Prices` | Crypto pairs, equities and 60-second TWAPs. Pass an explicit provider. Crypto uses canonical lowercase USD pairs. Equities support snapshots, updates or both. | CLOB account, plus a provider key for Chainlink |

A single group coalesces listeners by endpoint. Polybolt additionally partitions by requested provider and Chainlink key, with a default of 64 filters per connection. The current task pool supports up to 64 sockets per group. Create a separate group only when it needs an independent lifetime. Separately created groups do not share physical sockets. The RFQ quoter and private perpetual sessions use distinct authenticated request/reply protocols.

## Track readiness and loss

- The market and user channels send `PING` every ten seconds and require a `PONG` within 30 seconds. Sports responds to the server's lowercase `ping`. Perpetual data uses a JSON heartbeat.
- Polybolt uses `wss://ws-live-v2.polymarket.com/ws`. It authenticates before subscribing. Await a `PriceSubscribed` event for each expected symbol. `FeedDriver.awaiting_acceptance()` covers pending login and outstanding filter replies. The low-level `receive` reports individual rejections. `receive_checked` fails on the first refusal. Check the actual price source even when a provider was requested. TWAPs require Chainlink and a key ID.
- For control updates replay the complete desired watchlist on the first poll of each connection. Changes use ordered deltas. Keep different providers or provider credentials in different controlled groups because the control callback is keyed by channel.
- `FeedStep.dropped` records malformed items or server-reported losses. Do not trade on a book after a sequence gap. Track one `LiveBook` per asset. Reset on disconnect and wait for a fresh snapshot. Check `state()`, `sequence()` and `fresh(now_ms, max_age_ms)` before using a quote. Unsequenced snapshots cannot establish continuity.
- Reconnect uses bounded full jitter, starting at 250 ms for ordinary feeds and one second for prices, capped at 30 seconds. Policy close 1008 is terminal. Polybolt 4001 and 4008 are terminal, while 4003 uses a ten-second drain window. Retry counts are per connection. A terminal error cancels sibling sockets.

## Stop and verify

Call `group.cancel()` from the supervising scope to interrupt a running group. Join the child tasks and consume the handle with `group.close()`. A cancelled handle cannot restart. To stop multiple independently created groups together, register them with [a client session](clients.md). Explicit closure is separate from server-side credential revocation.

```bash
blood --frozen run discover.mixed_feeds.main
blood --frozen test -k reconnect
blood --frozen test -k "socket"
```

The tests use local peers and synthetic messages. The cross-SDK comparison exercises both official managers through their public subscription APIs, including actual callback counts, refused filters, close and repeated close. Live delivery latency and availability depend on the network and have no guarantee here.
