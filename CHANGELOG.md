# Changelog

## Unreleased · 0.1.4 — Experimental

### Order books

- `LiveBooks.ingest` and `BookStream.receive` now use Blood's streaming JSON parser for single `price_change` objects, including multi-row updates. They validate the whole message before moving a cursor. Mixed batches and less common wire formats use the document reader.
- [Borrow a complete text payload](docs/streams.md#read-a-borrowed-text-payload) with `LiveBooks.ingest_bytes` or `BookStream.receive_bytes`. A host transport can recycle the input buffer immediately. Invalid UTF-8 invalidates the group. The dedicated reader also ends the session.
- In [60 local trials](benchmarks/README.md#preview-websocket-measurements), direct quote latency dropped 23.9% at p50 and 23.0% at p99 against v0.1.3. Both versions used the same compiler and fixtures. In a [separate test of shared readers](benchmarks/README.md#rotate-both-readers-across-five-cpu-pairs), p99 rose 6.9% for single frames and fell 8.2% for bursts of 64.

### Market rules

- [Price-dependent ticks](docs/market-data.md#price-dependent-ticks) follow the pinned TypeScript and Python drafts. Query `fetch_tick_table` or reuse the table on market metadata. Validate limit prices, find the next or previous tick, or round a model price down for a buy and up for a sell. A missing table uses the flat tick. A malformed table fails validation.
- On a tick update, call `OrderCache.invalidate_ticks` to evict cached metadata for both outcomes. It matches condition IDs regardless of hex letter case. A failed refresh cannot restore an obsolete grid. Limit preparation checks the price against the new grid without silently rounding it. Market orders continue to use the scalar step.
- [Scheduled Perps openings](docs/perpetuals.md#scheduled-openings) use `Instrument.opens_at_ms`, `perps_server_time_ms()` and `opening_delay_ms`. A visible listing can still be closed to orders. `OrderAck.rejection()` distinguishes a scheduled opening from a post-only restriction. Neither response triggers automatic resubmission.

### Upgrade from 0.1.3

- Use [Blood 0.0.30](CONTRIBUTING.md#set-up-the-compiler-once) and update the lockfile. Keep all SDK packages at one revision. [Test a local commit](CONTRIBUTING.md#install-a-local-revision) before changing a shared manifest.
- Update exhaustive `Update.Tick` patterns to bind the new `tick_table` field or end the pattern with `..`. Add `tick_table: .None` when constructing a scalar tick event. Handle `InstrumentNotOpen` and `InstrumentPostOnly` in exhaustive matches on `PerpsRejection`.
- Tick tables are a preview. The [54 draft comparisons](CONTRIBUTING.md#check-the-tick-table-drafts) run separately from released SDK parity checks.

## 0.1.3 — Experimental

This release pairs Blood 0.0.29 with a faster CLOB book reader. Existing `LiveBooks` consumers get the decoding changes when they rebuild. The dedicated WebSocket reader is opt-in.

### Market data

- Use [`BookStream`](docs/streams.md#run-a-dedicated-book-reader) for one fixed set of outcomes. `BookObserver.on_frame` sees an entire message before the next socket read. A gap requests replacement depth for just the affected assets. Unresolved books start empty on each reconnect. Long callbacks delay heartbeats, so keep independent consumers on the [stream pool](docs/streams.md#share-connections-between-readers).
- `LiveBooks.ingest` routes known asset IDs directly from parsed bytes, reuses bounded buffers and validates every edit in an event before advancing cursors. Decimal strings retain their original scale. Aliases and other markets still go through the general decoder.
- [Replay an interrupted pair](examples/discover/book_stream.blood) with `blood --frozen run discover.books.main`. After setup it runs without credentials or network access. Append `-- --discover` for read-only public discovery.
- The [latency comparison](benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote) measures complete local frames through a synchronized quote. The [loss check](benchmarks/README.md#check-recovery-and-a-stalled-reader) tests a stalled watch, missing updates and reconnects separately.

### Upgrade from 0.1.2

1. Install [Blood 0.0.29](CONTRIBUTING.md#set-up-the-compiler-once). Update the toolchain and all [SDK revisions](README.md#add-the-package) together. The optional Arrow package now uses the 0.0.29 IPC interfaces.
2. Keep the explicit `tls.Tls` layer. Review [proxy certificate handling](docs/clients.md#opt-in-to-aws-lc-in-a-consumer) if upgrading an AWS-LC application. On one intercepting proxy, both native providers rejected the leaf on 0.0.29. The public examples offer a separate, explicit `--system-proxy` mode with hostname and certificate verification.
3. Run `blood pkg update` and `blood pkg fetch`. Review the changed lockfile, then run `blood --frozen check` and `blood --frozen test`.

Blood is pre-alpha. Its TLS and cryptography are unaudited. Keep live credentials, orders and funds out of development and testing.

## 0.1.2 — Experimental

This update preserves the age of PolyBolt measurements and moves the SDK to Blood 0.0.28. **Native consumers must update their TLS setup.** The library remains experimental. Use public data and synthetic account fixtures only.

### Price streams

- Read `PricePoint.measurement_ms` for the optional vendor measurement time on updates, snapshots and shared-reader replays. A newer observation can carry an older measurement. Missing values stay unknown.
- History still uses `timestamp_ms` for observation order and the two-minute window. A malformed measurement rejects the entire event. See [the four price timestamps](docs/streams.md#read-a-polybolt-price-timestamp).

### Upgrade from 0.1.1

1. Install [Blood 0.0.28](CONTRIBUTING.md#set-up-the-compiler-once). Update all SDK pins together, including the optional Arrow package.
2. For native HTTP or WebSockets, add the first-party `tls` dependency and update grants as shown in the [consumer manifest](README.md#add-the-package). Pass `tls.Tls` through helpers and provide a [TLS layer](docs/clients.md#choose-a-tls-provider) for the full connection lifetime. The core package needs no TLS dependency.
3. Run `blood pkg update`, review the new lockfile and run `blood --frozen check` and `blood --frozen test`.

Blood's built-in TLS and cryptography are unaudited. Hosts that permit native code can [opt in to AWS-LC](docs/clients.md#opt-in-to-aws-lc-in-a-consumer) with `scripts/check-consumer --aws-lc`. The [security policy](SECURITY.md) describes the host's responsibilities.

## 0.1.1 — Experimental

This release adds borrowed reads for live order books and a reusable decoder for strict frame inspection. It uses Blood 0.0.26 and the same locked dependencies as 0.1.0. Use public market data and synthetic account fixtures only. See the [security policy](SECURITY.md).

### Streaming

- Read the [first fresh pair](docs/streams.md#read-a-live-pair) from up to five markets on one socket. A one-sided volume leader no longer blocks the other quotes.
- Borrow a single level with [`LiveBook.level_view`](docs/streams.md#scan-fresh-depth-without-copying-levels). Inspect both fresh, sequenced books with [`LiveBooks.checked_pair_view`](docs/streams.md#inspect-both-outcomes-before-the-next-update) and call `to_quote_pair()` to retain the quotes after the next update.
- Read a [fresh quote](docs/streams.md#read-a-fresh-quote-without-copying-levels) with `LiveBook.fresh_top_view`. Compute an exact midpoint and signed spread on one or both outcomes. Trailing zeros alone no longer trigger arbitrary-precision arithmetic.
- Reuse a decoder for [strict inspection](docs/streams.md#inspect-every-row-or-reject-the-frame) with `MarketDecoder.parse_frame_into` and `Heartbeat.receive_reusing`. Invalid arrays publish no partial result. The native single-market observer uses this path.
- Move incoming WebSocket text directly into the reader, filter events as they decode, reuse bounded change storage and shift compact rank entries when editing depth. Prices and sizes retain the original decimal strings, including trailing zeros.
- [Compare ordered market events](benchmarks/README.md#compare-decoded-market-events) across Blood, TypeScript and Python. The [comparison index](docs/parity.md#use-a-parity-report-from-an-agent) also distinguishes tested matches, explained differences and rows with no reference for a client.
- Add offline [allocation checks](docs/coverage.md#guard-allocations-in-the-hot-path), compile-time lifetime tests and [matched stream benchmarks](CONTRIBUTING.md#compare-market-streams-across-revisions).

## 0.1.0 — Experimental

This first release targets public market data, replay and integration testing on Blood 0.0.26. The API may change between releases.

### Added

- Discover markets and events, read order books and prices, and query history, positions and public analytics. Resume paginated reads from typed [checkpoints](docs/checkpoints.md).
- Follow [WebSocket feeds](docs/streams.md) with bounded queues, cancellation and reconnects. Local books discard stale depth on sequence gaps and wait for fresh snapshots.
- Keep prices and sizes exact through parsing, quote calculations and optional [Arrow IPC exports](docs/frames.md).
- Exercise account, order, RFQ and wallet protocols against synthetic fixtures. The host supplies signing and authorizes commands.
- Look up public APIs, typed effects, tests and known differences through the [agent index](llms.txt). Review the [compatibility matrix](docs/parity.md) and [offline benchmark methods](benchmarks/README.md).

### Safety

Blood's TLS and cryptography are unaudited. Keep credentials, funded wallets and live orders out of this release. Private workflows have only been tested offline. See the [security policy](SECURITY.md).
