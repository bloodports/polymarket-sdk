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
  <a href="#five-sdks-on-one-cpu">Benchmarks</a> ·
  <a href="docs/parity.md">Compatibility</a> ·
  <a href="llms.txt">Agent index</a>
</p>

Discover a prediction market, stream both outcomes and compute an exact midpoint in [Blood](https://github.com/anomalyco/blood). Once a reader detects a sequence gap, it clears both sides and waits for a new snapshot. Typed effects let the same code run against a live feed, a recorded response or a deterministic test.

> [!WARNING]
> **Independent · v0.1.2 experimental · Blood 0.0.28 pre-alpha**
>
> Built by [bloodports](https://bloodports.org). Unaffiliated with Polymarket and the Blood language project. Blood's TLS and cryptography are unaudited. Keep keys in the host, use synthetic account fixtures and never use this build with funds. [Security policy](SECURITY.md)

## Run an offline replay

Use Linux x86-64, Linux arm64 or macOS on Apple silicon. Check the [build prerequisites](CONTRIBUTING.md#set-up-the-compiler-once) first. Setup downloads the compiler and locked dependencies. The replay runs offline without an account.

For a fresh checkout, run the following commands. If you already have the source, start with the `toolchain` line from the repository root.

```bash
git clone https://github.com/bloodports/polymarket-sdk.git
cd polymarket-sdk
git checkout --detach e017500e4d57db3117c4ed4f0063930edf796391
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

Both commands use read-only public data. Behind an HTTPS proxy, discovery can use curl. On a trusted HTTP CONNECT network, the example also offers `blood --frozen run discover.pool.main -- --pair --system-proxy`. That option uses the host’s OpenSSL with certificate and hostname verification. Review the [WebSocket proxy options](docs/streams.md#public-feeds-over-a-proxy) first.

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

This manifest pins both packages to the same v0.1.2 sources. Use the same commit for [optional Arrow support](docs/frames.md). Blood 0.0.28 requires an explicit TLS layer. The [example](examples/discover/main.blood) uses `tls.Unaudited` for direct public reads. See [upgrading from v0.1.1](docs/clients.md#choose-a-tls-provider) for the changes to grants and providers.

```blood
Package {
    name: "quotes"
    toolchain: "0.0.28"
    deps: [
        Dep { name: "polymarket", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "e017500e4d57db3117c4ed4f0063930edf796391", path: "sdk" }, caps: [.Clock, .Random, .Scheduler] }
        Dep { name: "polymarket_native", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "e017500e4d57db3117c4ed4f0063930edf796391", path: "native" }, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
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

Run `scripts/check-consumer --frames` from a checkout to test the local commit in a separate project. Add `--remote` to test the GitHub revision pinned above. It exercises the README example, [borrowed depth](docs/streams.md#scan-fresh-depth-without-copying-levels), [strict callbacks](docs/streams.md#inspect-every-row-or-reject-the-frame) and Arrow exports against offline fixtures.

## Choose an entry point

| Goal | Start here | What to check |
| --- | --- | --- |
| Find markets and events | [Discovery](docs/discovery.md) · [Cursors](docs/checkpoints.md) | Keep the last successful checkpoint. Preserve filters when resuming. |
| Calculate quotes | [Books and price history](docs/market-data.md) · [Two outcomes](examples/discover/pair.blood) | Check age, condition and sequence before comparing two prices. Inspect depth before using a marginal price. |
| Keep a socket open | [Feed selection](docs/streams.md#choose-a-delivery-model) · [Loss and recovery](docs/streams.md#track-readiness-and-loss) | Close handles with `defer`. Wait for a new snapshot after a gap or disconnect. Handle [sports scores without a slug](docs/streams.md#read-sports-updates) separately from full results. |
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

## Five SDKs on one CPU

How many complete WebSocket frames can each SDK decode per second? We tested [v0.1.2](https://github.com/bloodports/polymarket-sdk/commit/e017500e4d57db3117c4ed4f0063930edf796391) alongside four [pinned SDKs](benchmarks/README.md#what-each-adapter-calls). The medians come from 15 fresh processes per SDK on one logical CPU of a shared AMD EPYC 9V74. All five produced the same prices, sizes and identifiers on 128 synthetic fixtures.

| Workload | Blood | Go* | Rust | TypeScript | Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Best bid and ask | 1,260,208 | 638,936 | 961,074 | 311,251 | 99,157 |
| Last trade | 1,118,212 | 569,164 | 823,633 | 290,142 | 90,662 |
| Paired price change | 617,763 | 287,114 | 392,706 | 140,365 | 53,982 |
| 128-level book | 63,886 | 18,605 | 26,094 | 17,042 | 4,280 |

\* The Go SDK is a community project. Each SDK performs different validation. A price change contains two edits. A book contains 64 bids and 64 asks. Network, signing and order submission are outside this test.

<p align="center">
  <a href="assets/campaign/polymarket-benchmarks.png"><img src="assets/campaign/polymarket-benchmarks.png" width="48%" alt="JSON decoding throughput for four kinds of CLOB messages"></a>
  <a href="assets/campaign/polymarket-replay.png"><img src="assets/campaign/polymarket-replay.png" width="48%" alt="Time to apply price changes and heap allocations in the 64-market replay, v0.1.0 and v0.1.2"></a>
  <br>
  <a href="assets/campaign/polymarket-memory-startup.png"><img src="assets/campaign/polymarket-memory-startup.png" width="48%" alt="Peak resident memory and process startup"></a>
  <a href="assets/campaign/polymarket-builds.png"><img src="assets/campaign/polymarket-builds.png" width="48%" alt="Clean builds, rebuilds and cache sizes on two logical CPUs"></a>
</p>

[Methods, ranges and raw results](benchmarks/README.md) · [Time from frame to book](docs/performance.md#from-frame-to-applied-book) · [Delivery to 1–512 readers](docs/performance.md#dispatch-to-many-readers)

The [64-market replay](benchmarks/README.md#compare-two-releases-on-64-markets) compares the two tagged releases from incoming JSON through the last book update. The [development benchmarks](docs/market-performance.md) also cover depth edits and the cost of retaining quotes.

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
