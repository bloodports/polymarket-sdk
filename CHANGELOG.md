# Changelog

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
