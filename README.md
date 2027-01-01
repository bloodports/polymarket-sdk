<h1 align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/header-dark.png">
    <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/header-light.png">
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme/header-dark.svg">
    <img src="assets/readme/header-light.svg" width="100%" alt="polymarket sdk — Native Polymarket SDK for Blood. bloodports.org">
  </picture>
</h1>

<p align="center">
  <a href="#run-an-offline-replay">Quick start</a> ·
  <a href="#add-the-package">Install</a> ·
  <a href="docs/streams.md">WebSockets</a> ·
  <a href="#from-a-websocket-frame-to-a-quote">Benchmarks</a> ·
  <a href="docs/parity.md">Compatibility</a> ·
  <a href="llms.txt">Agent index</a>
</p>

Find a prediction market, follow both outcomes and compute an exact midpoint in [Blood](https://github.com/anomalyco/blood). If an update goes missing, the [dedicated book reader](docs/streams.md#run-a-dedicated-book-reader) requests fresh snapshots for the affected tokens. For several independent consumers, use a [shared connection](docs/streams.md#share-connections-between-readers) with bounded queues.

> [!WARNING]
> **Independent · v0.1.4 development · Blood 0.0.30 pre-alpha**
>
> Built by [bloodports](https://bloodports.org). Unaffiliated with Polymarket and the Blood language project. Blood's TLS and cryptography are unaudited. Keep keys in the host, use synthetic account fixtures and never use this build with funds. [Security policy](SECURITY.md)

This checkout adds [price-dependent ticks](docs/market-data.md#price-dependent-ticks), [scheduled Perps openings](docs/perpetuals.md#scheduled-openings) and [a borrowed WebSocket payload API](docs/streams.md#read-a-borrowed-text-payload). The tick-table format follows two upstream drafts. The published v0.1.3 package uses scalar ticks.

## Run an offline replay

Use Linux x86-64, Linux arm64 or macOS on Apple silicon. Check the [build prerequisites](CONTRIBUTING.md#set-up-the-compiler-once) first. Setup downloads the compiler and locked dependencies. The replay runs offline without an account.

The commands below check out the latest published SDK, v0.1.3. To test the development version on Blood 0.0.30, start at the `toolchain` line from this checkout.

```bash
git clone https://github.com/bloodports/polymarket-sdk.git
cd polymarket-sdk
git checkout --detach v0.1.3
toolchain="$(mktemp -d)/blood"
scripts/install-blood "$toolchain"
export PATH="$toolchain:$PATH"
blood pkg fetch
blood --frozen run discover.quote.main
```

```text
0.4950 / 0.5000  mid 0.4975  spread 0.005
0.4975 / 0.5000  mid 0.49875  spread 0.0025
BookState.Gap  waiting for a fresh book
0.4910 / 0.4980  mid 0.4945  spread 0.007
```

[The four input frames](examples/discover/quote.blood) start with a snapshot, improve the bid, skip sequence 9 and recover on snapshot 11. The half-tick midpoint stays exact. The skipped update makes both sides unavailable. [Stream recovery](docs/streams.md#follow-clob-depth) also covers a change that arrives before the initial snapshot.

## Read your first book

```bash
blood --frozen run discover.main
blood --frozen run discover.pool.main -- --pair
```

[Discovery](examples/discover/main.blood) selects an open market from Gamma and checks that the returned CLOB book matches its condition. [The paired reader](docs/streams.md#read-a-live-pair) watches up to five markets on one socket. It returns the first two-sided pair at a shared revision and rejects books older than 30 seconds. [`LiveBooks.checked_pair`](docs/streams.md#find-out-why-a-pair-is-unavailable) reports which condition failed.

For a single consumer, run `blood --frozen run discover.books.main -- --discover`. It waits for a synchronized pair no more than five seconds old. Omit `-- --discover` to replay a missed sequence, the subscription repair and the first valid quote offline.

These examples read public data. Behind an HTTPS proxy, discovery can use curl. On a trusted HTTP CONNECT network, append `--system-proxy` to either live reader command to select the example’s OpenSSL channel. [Proxy options and certificate checks](docs/streams.md#try-system-tls-in-the-example) describe a leaf certificate rejected by both built-in providers in our 0.0.29 test environment.

The function below needs only the HTTP read capability. A market can disappear between discovery and the book request, so handle `polymarket.Error` at the call site.

```blood
pub fn first_book() -> polymarket.Book needs { polymarket.Http } fails { polymarket.Error } {
    let page = polymarket.list_markets(limit: 5)?
    for market in page.items {
        if market.accepting_orders == .Some(false) { continue }
        if market.book_asset(true) is .Some(id) {
            let book = polymarket.fetch_book(id)?
            if market.condition_id is .Some(cid) && !cid.same_bytes(book.market) { fail .Schema("condition mismatch") }
            return book
        }
    }
    fail .Schema("no open book on this page")
}
```

Provide `std.sys.Host`, [a TLS layer](docs/clients.md#choose-a-tls-provider), `http.DnsLookup`, `std.tasks.PoolTasks`, `http.Client.Live` and `polymarket_native.Public` at the entry point. For deterministic execution substitute [the HTTP stub](examples/discover/main_tests.blood). Use `Price.text()` to preserve the wire precision and `Price.atoms(6)?` for checked conversion. An empty side has no best price.

## Add the package

The manifest below installs the published v0.1.3 source with Blood 0.0.30. Keep all packages, including [optional Arrow support](docs/frames.md), on the same Git revision. For the development APIs, [generate a manifest from a local checkout](CONTRIBUTING.md#install-a-local-revision). After an upgrade run `blood pkg update` and review the new lockfile. Keep your existing [TLS provider](docs/clients.md#choose-a-tls-provider). The [example](examples/discover/main.blood) uses `tls.Unaudited` for direct public reads.

```blood
Package {
    name: "quotes"
    toolchain: "0.0.30"
    deps: [
        Dep { name: "polymarket", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "f4baa6f1a3a222b6f781eae79efe2b8339835091", path: "sdk" }, caps: [.Clock, .Random, .Scheduler] }
        Dep { name: "polymarket_native", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "f4baa6f1a3a222b6f781eae79efe2b8339835091", path: "native" }, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Dep { name: "tls", source: .Blood, caps: [.Fs] }
        Dep { name: "http", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
    ]
    grants: [
        Grant { source: .Blood, via: ["http", "schedule"], caps: [.Clock] }
        Grant { source: .Blood, via: ["http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

Run `blood pkg lock` and `blood pkg fetch`, then `blood --frozen check`. Commit the generated `package.lock` so other builds resolve the same source. If you provide your own transports, keep only the `polymarket` dependency and omit the HTTP grants.

Run `scripts/check-consumer --frames` from a checkout to test the local commit in a separate project. Add `--remote` to test the GitHub revision pinned above. It exercises the README example, the [dedicated reader](examples/discover/book_stream.blood), [borrowed depth](docs/streams.md#scan-fresh-depth-without-copying-levels), [strict callbacks](docs/streams.md#inspect-every-row-or-reject-the-frame) and Arrow exports against offline fixtures.

## Choose an entry point

| Goal | Start here | What to check |
| --- | --- | --- |
| Find markets and events | [Discovery](docs/discovery.md) · [Cursors](docs/checkpoints.md) | Keep the last successful checkpoint. Preserve filters when resuming. |
| Calculate quotes | [Books and price history](docs/market-data.md) · [Two outcomes](examples/discover/pair.blood) | Check age, condition and sequence before comparing two prices. Inspect depth before using a marginal price. |
| Keep a socket open | [Feed selection](docs/streams.md#choose-a-delivery-model) · [Loss and recovery](docs/streams.md#track-readiness-and-loss) | Close handles with `defer`. Wait for a new snapshot after a gap or disconnect. Handle [sports scores without a slug](docs/streams.md#read-sports-updates) separately from full results. |
| Check a limit price | [Price-dependent ticks](docs/market-data.md#price-dependent-ticks) | Reuse a validated grid. Evict cached market rules after a tick change. |
| Check when a Perps market opens | [Scheduled openings](docs/perpetuals.md#scheduled-openings) | Compare exchange milliseconds with `opens_at_ms`. Check post-only and close-only separately. |
| Check a reference price's age | [PolyBolt timestamps](docs/streams.md#read-a-polybolt-price-timestamp) | Use `measurement_ms` for vendor time when present. New observations can carry older measurements. |
| Export data | [Arrow and IPC](docs/frames.md) | Inspect scale, nullable values and the collection stop reason. |
| Test account flows | [Account](docs/account.md) · [Wallet](docs/wallet.md) · [RFQ](docs/rfq.md) · [Experimental perpetuals](docs/perpetuals.md) | Inject external signing. Reconcile an uncertain command before deciding what to do next. |

## For coding agents

Read [AGENTS.md](AGENTS.md) for the offline workflow. Run these from the repository root.

```bash
scripts/lookup --public-http --context list_markets get_order_book fetchOrderBooks
scripts/lookup --symbol LiveBook --package polymarket --one --source --json
scripts/differences market_failures:134 --json
scripts/lookup --fixture streams:11:ts --one --json
```

The first command accepts Python, TypeScript and Blood names in order. Each JSON record gives the signature, effects, providers and exact offline test. `--public-http` limits matches to public reads. Check the provider before granting network access. An ambiguous or missing operation fails the whole request with empty stdout. Qualify shared names as `./actions/cancelOrder` or `PerpsSession.cancelOrder`. Each result includes [pinned declarations and stability tags](docs/parity.md#locate-an-upstream-declaration) in `origins`.

Use the second command to inspect a type and the third to explain a wallet mismatch. The last command retrieves a [protocol replay](docs/parity.md#trace-a-comparison-row) and explains why Blood rejects a nonnumeric best bid. See [the agent index](llms.txt) for more queries.

## From a WebSocket frame to a quote

In the [0.1.4 preview](benchmarks/README.md#preview-websocket-measurements), direct frame-to-quote latency fell **23.9% at p50** (1.843 to 1.402 µs) and **23.0% at p99** (3.00 to 2.31 µs) against v0.1.3. Both versions ran on Blood 0.0.30. The p50 improved in all 60 pairs and the p99 in 53. At p99.9, results varied by CPU.

For a single reader, [`BookStream`](docs/streams.md#run-a-dedicated-book-reader) adds heartbeat and snapshot deadlines. It measured 1.412 µs at p50. For independent consumers, [shared watches](docs/streams.md#choose-a-delivery-model) provide bounded queues. In a [separate 60-pair comparison](benchmarks/README.md#rotate-both-readers-across-five-cpu-pairs), **shared p99 rose 6.9%** for single frames and fell 8.2% for bursts of 64. Queue timings varied by CPU.

The timer starts with a complete frame in memory and stops at a synchronized two-outcome quote. It includes WebSocket framing, UTF-8 checks, both book updates and `checked_pair_view`. It excludes network transit, TLS and exchange latency. One process ran at a time on a shared AMD EPYC 9V74.

<p align="center">
  <a href="assets/campaign/polymarket-direct-v014.png"><img src="assets/campaign/polymarket-direct-v014.png" width="46%" alt="Direct quote latency for v0.1.3 and the 0.1.4 preview, with the p99.9 results on a separate scale"></a>
  <a href="assets/campaign/polymarket-quotes-v014.png"><img src="assets/campaign/polymarket-quotes-v014.png" width="46%" alt="Direct, shared and 64-frame burst latency across 60 trials on five CPU pairs"></a>
</p>

[64-market replay](benchmarks/README.md#changes-duplicates-and-recovery-on-128-books) · [Allocation checks](docs/coverage.md#guard-allocations-in-the-hot-path) · [Earlier v0.1.3 results](benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote)

## Five SDKs on one CPU

How many JSON messages can each SDK decode per second? We tested [v0.1.3](https://github.com/bloodports/polymarket-sdk/commit/f4baa6f1a3a222b6f781eae79efe2b8339835091) alongside four [pinned SDKs](benchmarks/README.md#what-each-adapter-calls). The medians come from 15 fresh processes per SDK on one logical CPU of a shared AMD EPYC 9V74. All five produced the same prices, sizes and identifiers on 128 synthetic fixtures.

| Workload | Blood | Go* | Rust | TypeScript | Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Best bid and ask | 1,559,504 | 666,067 | 1,019,634 | 354,737 | 110,807 |
| Last trade | 1,401,663 | 624,845 | 875,602 | 314,999 | 103,265 |
| Paired price change | 784,779 | 314,374 | 421,779 | 154,476 | 59,329 |
| 128-level book | 97,748 | 22,047 | 27,699 | 18,273 | 4,649 |

\* The Go SDK is a community project. Each SDK performs different validation. A price change contains two edits. A book contains 64 bids and 64 asks. Network, signing and order submission are outside this test.

<p align="center">
  <a href="assets/campaign/polymarket-benchmarks.png"><img src="assets/campaign/polymarket-benchmarks.png" width="48%" alt="JSON decoding throughput for four kinds of CLOB messages"></a>
  <a href="assets/campaign/polymarket-replay.png"><img src="assets/campaign/polymarket-replay.png" width="48%" alt="Time to apply price changes and heap allocations in the 64-market replay, v0.1.2 and v0.1.3"></a>
  <br>
  <a href="assets/campaign/polymarket-memory-startup.png"><img src="assets/campaign/polymarket-memory-startup.png" width="48%" alt="Peak resident memory and process startup"></a>
  <a href="assets/campaign/polymarket-builds.png"><img src="assets/campaign/polymarket-builds.png" width="48%" alt="Clean builds, rebuilds and cache sizes on two logical CPUs"></a>
</p>

[Methods, ranges and raw results](benchmarks/README.md) · [Frame to synchronized quote](benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote) · [Delivery to 1–512 readers](docs/performance.md#dispatch-to-many-readers)

The [64-market replay](benchmarks/README.md#compare-two-releases-on-64-markets) measures the work from JSON to a book update. A complete pass over 2,645 frames took 6 heap allocations on v0.1.3, down from 11,964 on v0.1.2. The [development benchmarks](docs/market-performance.md) also cover depth edits and the cost of retaining quotes.

## Verify changes

```bash
scripts/ci
python3 -B benchmarks/test_reports.py
scripts/parity --json
scripts/evidence
```

Run [local CI](CONTRIBUTING.md#run-ci-locally) after fetching packages. [The matrix](docs/methods.csv) covers 206 operations from the unified clients and their sessions. Each row links to tests against [pinned revisions](docs/parity.md#reference-pins). [Differences](docs/differences.csv) include stricter data checks and explicit support for future enum values. The [inventory report](docs/parity.md#use-a-parity-report-from-an-agent) shows what is mapped. After running the upstream comparison, use `scripts/parity --require-complete --json` to require fresh results. A passing comparison covers the tested cases. Private operations are exercised offline only.

<details>
<summary>equilibrium · a four-second loop</summary>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="assets/studio/equilibrium-still.png">
    <img src="assets/studio/equilibrium.webp" width="480" alt="Two crimson volumes float above a black mirror and draw a lowercase p.">
  </picture>
</p>

The two positions in the [project emblem](assets/svg/emblem-dark.svg) stay separate as the liquid moves. [View the still frame](assets/studio/equilibrium-still.png) or [explore the identity](assets/README.md).

</details>

[Changelog](CHANGELOG.md) · [Coverage](docs/coverage.md) · [Cross-SDK checks](CONTRIBUTING.md#compare-against-upstream) · [Visual identity](assets/README.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES)
