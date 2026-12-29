# Changelog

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
