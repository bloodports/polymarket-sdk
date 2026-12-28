<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/header-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/header-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/header-dark.svg">
  <img src="assets/readme/header-light.svg" width="100%" alt="polymarket sdk — Native Polymarket SDK for Blood. bloodports.org">
</picture>

# Polymarket SDK for Blood

A native [Blood](https://github.com/anomalyco/blood) library for reading Polymarket markets, following order books and testing account workflows. Decimal quantities stay exact, network access is explicit, and the same public functions work with a live client or an offline fixture.

**Pre-alpha · Blood 0.0.26 · MIT · unofficial**
Blood's TLS and crypto libraries are unaudited. Keep signing keys outside this library. Use synthetic account data for development and never use this build with funds. [Security policy](SECURITY.md)

[Find an operation](docs/methods.csv) · [Compatibility and upstream pins](docs/parity.md) · [Agent guide](AGENTS.md) · [Local CI](CONTRIBUTING.md)

## Read your first book

Run these commands from a checkout. The installer verifies the release archive. The first setup needs a native C toolchain and network access.

```bash
toolchain="$(mktemp -d)/blood"
scripts/install-blood "$toolchain"
export PATH="$toolchain:$PATH"
blood pkg fetch
blood --frozen test
blood --frozen run discover.main
```

[The discovery example](examples/discover/main.blood) fetches a keyset page from Gamma, chooses a book using the market's protocol version, checks the condition and prints the best bid and ask. It needs no account. With an HTTPS proxy it uses the example's read-only curl provider. Pass `-- --native` or `-- --curl` to choose explicitly.

Use the SDK from a function whose effects describe what it can do.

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

Provide `std.sys.Host`, `http.DnsLookup`, `std.tasks.PoolTasks`, `http.Client.Live` and `polymarket_native.Public` at the entry point. For deterministic execution substitute [the HTTP stub](examples/discover/main_tests.blood). Use `Price.text()` to preserve the wire precision and `Price.atoms(6)?` for checked conversion. An empty side has no best price.

## Add the package

The repository is private. Git must already have read access. Pin both packages to the same revision in your application's `package.blood`. The client and HTTP transport can be used without any JavaScript, Python or Rust runtime.

```blood
Package {
    name: "quotes"
    deps: [
        Dep { name: "polymarket", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "bd5de6593d737f3b7ddf6869b515fceb6ed22979", path: "sdk" }, caps: [.Clock, .Random, .Scheduler] }
        Dep { name: "polymarket_native", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "bd5de6593d737f3b7ddf6869b515fceb6ed22979", path: "native" }, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
        Dep { name: "http", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
    ]
    grants: [
        Grant { via: ["http", "schedule"], caps: [.Clock] }
        Grant { via: ["http", "tls"], caps: [.Fs] }
        Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

Run `blood pkg lock`, commit the generated `package.lock` and use `blood --frozen check`. If you provide your own transports, keep only the `polymarket` dependency and omit the HTTP grants.

## Find the right entry point

| Task | Start with | Contract |
| --- | --- | --- |
| Discover instruments | [MarketQuery](sdk/filters.blood) and [MarketPages](sdk/discovery.blood) | Advance on demand. A failed request leaves its cursor retryable. |
| Read prices and depth | [fetch_book](sdk/book.blood), [fetch_books](sdk/batch.blood), [Book.estimate](sdk/estimate.blood) | Buy by collateral, sell by shares. Check the marginal price and choose FOK or FAK explicitly. |
| Maintain a book | [LiveBook](sdk/live_book.blood) and [FeedDriver](sdk/feed_driver.blood) | Track epoch and sequence per asset. Discard invalid depth after a gap, reset on disconnect and wait for a fresh snapshot. |
| Subscribe to several feeds | [Client.subscribe](sdk/subscription_set.blood) and [ControlledFeeds](native/feeds.blood) | Scope concurrent sockets, replay desired interests on reconnect and close the linear handle on every exit. |
| Handle quotas | [RetryingReads](sdk/retry.blood) and [RateUpdates](sdk/quota.blood) | Bound read retries. A timeout after an authenticated write is an ambiguous outcome. Reconcile before resubmitting. |
| Inspect account protocols | [Account fixtures](examples/discover/account.blood) and [experimental perps sessions](examples/discover/session_reads.blood) | External signer and transport capabilities. All account examples are offline. |

For a one-event smoke test run `blood --frozen run discover.watch.main -- "$ASSET_ID"` with an open book's asset ID. The native WebSocket provider needs direct access to the secure origin. It has no HTTP proxy tunnel.

## Verify changes

```bash
scripts/ci                        # offline after package setup
scripts/parity                    # check mapped symbols and named tests
scripts/evidence                  # list comparison coverage
blood --frozen --json map sdk native --kind fn --all
```

The [operation inventory](docs/methods.csv) maps 206 unified client and session operations. A passing test for each operation leaves field coverage, failure behavior and platform support to verify. Full parity remains unproven. See [the comparison workflow](CONTRIBUTING.md#compare-against-upstream) for the optional cross-SDK run and [third-party notices](THIRD_PARTY_NOTICES) for provenance.
