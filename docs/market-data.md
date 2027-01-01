# Market data verification

This review covers 29 public operations in the pinned clients. The checks run offline with synthetic or recorded public responses. They exercise **113 input paths** and **303 distinct populated result paths**. Scalar and dictionary returns, such as a single midpoint or a map of quotes, have separate value assertions. See [compatibility decisions](parity.md#reading-the-comparison-results) for discrepancies and [methods.csv](methods.csv) for the corresponding Python and Blood names.

See [saving and resuming pages](checkpoints.md) for worker handoffs, cursor formats and replay limits.

## Read a local quote

`Book.top_of_book()` and `LiveBook.top_of_book()` return both best levels with their original sizes. A missing side gives `.None`. For decisions based on live depth, ask for a sequenced, timestamped book and supply your own maximum age. Call `book.reset()` on a disconnect.

```blood
pub fn current_quote(mut book: polymarket.LiveBook, mut decoder: polymarket.MarketDecoder,
    frame: str, now_ms: u64, max_age_ms: u64) -> Option<polymarket.TopOfBook> fails { polymarket.Error } {
    let _ = book.ingest(frame, mut decoder)?
    book.fresh_top(now_ms, max_age_ms)
}
```

This function takes a complete CLOB text frame and epoch milliseconds. Pass the same book and decoder between calls. It returns the current quote even when a duplicate frame or PONG leaves it unchanged. To decide whether to publish a new quote, compare the book's sequence before and after the call. If you connect through the [shared pool](streams.md#share-connections-between-readers), use `book.apply_message(message)?` followed by `book.fresh_top(now_ms, max_age_ms)` instead.

Run `blood --frozen run discover.quote.main` to [replay four synthetic frames](../examples/discover/quote.blood) offline. Sequence 9 is missing. Update 10 invalidates both sides and snapshot 11 restores them.

```text
0.4950 / 0.5000  mid 0.4975  spread 0.005
0.4975 / 0.5000  mid 0.49875  spread 0.0025
BookState.Gap  waiting for a fresh book
0.4910 / 0.4980  mid 0.4945  spread 0.007
```

`quote.midpoint()?` is the arithmetic mean. It can sit between ticks. `quote.spread()?` is ask minus bid. A negative value indicates a crossed book, even when both sides pass the age check. Neither value accounts for fees or available depth beyond the best levels. For the marginal price at a particular size, use `book.estimate(.Buy(collateral))?` or `book.estimate(.Sell(shares))?`. For a separate venue observation, use `fetch_midpoint(asset)?` or `fetch_spread(asset)?`.

## Price-dependent ticks

**Experimental** · [TypeScript #580 and Python #477](parity.md#reference-pins) are drafts. Use
`fetch_tick_table(asset)?` when you need a limit price. It reads the same public
CLOB endpoint as `fetch_tick_size` and creates a single range for a flat market.
A malformed table fails with `Error.Schema`. The scalar tick is the finest step.

```blood
pub fn passive_bid(asset: polymarket.AssetId, model: polymarket.Price)
    -> Option<polymarket.Price> needs { polymarket.Http } fails { polymarket.Error } {
    let grid = polymarket.fetch_tick_table(asset)?
    grid.round_to_valid_price(model, .Buy)?
}
```

Fetch once per rule change and reuse the grid. For a sheet of already loaded
markets, read `market.trading.tick_table` (Gamma) or `info.tick_table`
(CLOB). When absent, use `tick.table()` on the scalar `Tick`. Each range is
inclusive at its start and exclusive at its end. `ranges()` borrows the validated
entries. The fields `start_micros`, `end_micros` and `increment_micros` are
millionths, so one cent is 10,000. Tables must be symmetric across both outcomes.
Zero and one are never limit prices.

For example, take a market with steps of 0.001 below 0.1 and from 0.9 onward
and 0.01 between those boundaries. The following prices are exact.

| Input | Valid | Previous | Next | Buy at most | Sell at least |
| --- | --- | --- | --- | --- | --- |
| 0.0005 | No | None | 0.001 | None | 0.001 |
| 0.053 | Yes | 0.052 | 0.054 | 0.053 | 0.053 |
| 0.1 | Yes | 0.099 | 0.11 | 0.1 | 0.1 |
| 0.523 | No | 0.52 | 0.53 | 0.52 | 0.53 |
| 0.9 | Yes | 0.89 | 0.901 | 0.9 | 0.9 |

- `is_valid_price(p)` checks the grid. `validate(p)?` returns exact millionths.
- `prev_tick(p)?` and `next_tick(p)?` move strictly. A missing price returns `.None`.
- `round_to_valid_price(p, side)?` preserves valid prices. It rounds buys down and sells up.
- `around(estimate)?` computes all five columns for a `SignedAmount`. It also handles estimates outside the price domain. Blood preserves nonzero sub-micro residuals, even those smaller than the TypeScript floating-point tolerance.

Inspect the [offline example](../examples/discover/tick_grid.blood) with
`blood --frozen run discover.tick_grid.main` and see
[cache invalidation](account.md#order-preparation-and-placement) before preparing limits.

## Collect a bounded sample

Call `.collect(.Some(n))` on a Data API paginator to collect at most `n` items from its current cursor. Choose `.None` explicitly to materialize every remaining item. This is available for trades, activity, positions, price history, holders, trader rankings, winners, builder rankings, combo activity and combo positions. It also works on market, event, combo, comment, builder trade and reward cursors. The same method on open orders, account trades, wallet orders and earnings preserves the authenticated provider requirements.

```blood
pub fn sample(token: polymarket.AssetId) -> polymarket.Collected<polymarket.Point> needs { polymarket.Http } fails { polymarket.Error } {
    let q = polymarket.History { window: .Recent(.Day), limit: 100 }
    let pages = q.pages(token)?
    pages.collect(.Some(200))?
}
```

Here the page size is 100 and the item cap is 200. Collection uses a copy of the cursor. An interrupted or malformed response fails the operation and leaves the original traversal available for retry. Calling it again can see different market data.

| `result.end` | What happened |
| --- | --- |
| `.NotRequested` | An explicit zero limit skipped the fetch. |
| `.Complete` | No more items were reported. |
| `.ItemLimit` | The SDK saw an item beyond the chosen limit. |
| `.DepthLimit` | The venue prevented a deeper check. Completeness is unknown. |

Use `result.end.truncated()` for the last two cases. At an exact page boundary the SDK follows a continuation to distinguish an empty page from a further item. This can require another request. For manual control over every request, iterate `pages.next()?` and process each page individually. For other sources use `Collector.new<T>(limit)`, `pending()`, `push(page)` or `append(items, boundary)`, then `finish()?` once complete. An unfinished collector cannot produce a complete result.

## Read the evidence

Numbers refer to one-based rows in each fixture. The sample column uses **D** for [Data v2](../fixtures/data.json), **W** for [CLOB](../fixtures/wire.json) and **E** for [depth estimates](../fixtures/depth.json) under `estimates`. The requests column links to [filter and cursor cases](../fixtures/data_queries.json). The responses column covers [the full public clients](../fixtures/market_failures.json) with schema errors, HTTP 422, and additional success and boundary cases for CLOB. A dash means the sample and response cases cover the inputs directly.

| Action | Sample | Requests | Responses | Behavior reviewed |
| --- | --- | --- | --- | --- |
| `fetchOrderBook` | W 10 | — | 53–54, 59–73, 118 | Identity, ordering, tick sizes, null fields and legacy hash checks. |
| `fetchOrderBooks` | W 11 | — | 55–56, 74–77, 119 | Read-only POST, empty response, identity and level guards. |
| `fetchPrice` | W 3 | — | 41–42, 92–93, 111 | Buy and sell request model, decimal range. |
| `fetchPrices` | W 4 | — | 43–44, 94–99, 112 | Sparse sides, unknown side, empty prices and batch membership. |
| `fetchMidpoint` | W 1 | — | 37–38, 86–88, 109 | Exact string parsing, absent and out-of-range values. |
| `fetchMidpoints` | W 2 | — | 39–40, 89–91, 110 | Sparse and unrequested IDs, typed price values. |
| `fetchSpread` | W 5 | — | 45–46, 100–102, 113 | Boundary zero and malformed decimal data. |
| `fetchSpreads` | W 6 | — | 47–48, 103–105, 114 | Empty result, quoted numbers and malformed records. |
| `fetchLastTradePrice` | W 7–8 | — | 49–50, 78–82, 115–116 | Empty side means no trade. Preserve other unknown strings. |
| `fetchLastTradePrices` | W 9 | — | 51–52, 83–85, 117 | Sparse results, side and asset validation. |
| `estimateMarketPrice` | E 1–15 | — | 57–58, 106–108 | Buy by cash, sell by shares, FOK and FAK, precision cutoff and depth exhaustion. |
| `fetchEventLiveVolume` | D 12 | 34–35 | 23–24, 155–156 | Global and per-condition volumes, repeated event identifiers. |
| `fetchOpenInterest` | D 9 | 39–40 | 17–18, 147–148 | Global and market filters, v2 condition padding. |
| `fetchResolutions` | D 13 | 30–33 | 25–26, 157–162 | Question, event and condition selectors, sentinel values and six-place payouts. |
| `fetchTokenReferences` | D 11 | 36–38 | 21–22, 152–154, 179–183 | Condition selector or normalized decimal tokens, structural IDs and final prices. |
| `listMarketHolders` | D 8 | 14–16, 62 | 15–16, 144–146 | Minimum balance, PnL limits, profiles and multi-market pages. |
| `listPriceHistory` | D 10 | 41–60 | 19–20, 149–151 | Recent intervals, bounded and open ranges, one-point as-of reads, clock and buckets. |
| `listTrades` | D 1 | 1–5, 63–64 | 1–2, 120–124, 186–187, 213–214, 239–267 | User or market inputs, events, side, minimum cash or tokens, cursor preservation. |
| `listActivity` | D 2 | 6–7 | 3–4, 125–127, 188–189, 215–216 | All 18 known kinds, combo and directional IDs, tip sides and evolving variants. |
| `listPositions` | D 3 | 8–13, 61 | 5–6, 128–131, 190, 217–218, 268–270 | Eligibility, filters, instrument details, status and exact PnL splits. |
| `fetchPortfolioValue` | D 4 | 29 | 7–8, 132–134 | Wallet and multiple canonical conditions. |
| `fetchUserStats` | D 7 | 27 | 13–14, 141–143 | Join date, wins, views, volumes and lifetime PnL. |
| `fetchUserVolume` | D 6 | 28 | 11–12, 138–140 | Full history and explicit epoch windows. |
| `fetchUserPnl` | D 5 | 26, 65 | 9–10, 135–137 | Requested interval (including the documented `all` alias) and fidelity, source granularity and all accounting components. |
| `listTraderLeaderboard` | D 16 | 18, 21 | 31–32, 168–169 | Sort, category, time period and page boundaries. |
| `listBiggestWinners` | D 18 | 19–20 | 35–36, 174–178 | Market versus combo payouts and identifier domains. |
| `fetchBuilderVolume` | D 15 | 23–24 | 29–30, 166–167, 184–185 | Day buckets, default interval and history bounds. |
| `listBuilderLeaderboard` | D 14 | 17, 22 | 27–28, 163–165 | Window, rank, active users, builder ID and page size. |
| `fetchTraderLeaderboardStanding` | D 17 | 25 | 33–34, 170–173 | Independent PnL and volume ranks, optional category. |

## Validate a Data v2 response

[Responses 120–185](../fixtures/market_failures.json) use the requests from [the 18 Data v2 examples](../fixtures/data.json). They test malformed fields, new enum values, and valid-looking records that belong to a different request. Each goes through a Blood public operation and the two unified clients with an offline HTTP transport. The comparison checks acceptance or rejection. The original 18 examples also compare field values.

- For portfolio value, PnL history, user stats and a single leaderboard standing, check the echoed address against the requested wallet. Letter case can change. The PnL series for an active wallet can still aggregate earlier wallets as the [Data API](https://data-api.polymarket.com/v2/openapi.json) describes.
- A holder must refer to the outcome token of its group. `TokenSelector.Assets` returns known tokens once in request order. Missing tokens are valid. A condition lookup can expand to a family of related tokens, so the same check would be incorrect there.
- Bucket dates must be UTC calendar dates in `YYYY-MM-DD` form. A missing or null resolution payout is distinct from a payout of zero. Keep the original decimal scale when inspecting a settlement.
- Treat `.Schema` as a failed read. Never substitute a previous user's data. Look up a deliberate difference with `scripts/differences market_failures:134 --json`.

### Resume a page after a bad reply

The Data API describes the `user` filter in terms of the proxy wallet. For trades, activity, positions, combo activity and combo positions, Blood checks each returned wallet before advancing the cursor. A mismatch rejects the entire page with `.Schema`. Keep the last successful checkpoint. A market-wide query permits different wallets on the same page. A valid empty page is distinct from a failed read.

- [Cases 186–212](../fixtures/market_failures.json) exercise mixed-wallet pages, [combo records](../fixtures/community.json), malformed leg metadata and future activity kinds. Preserve unfamiliar status strings for inspection. Only a redemption carries a typed payout.
- Cases 213–238 cover terminal pages, different valid cursors, empty collections and optional replies. These comparisons use the full SDK result, independently of the single-row examples.
- Cases 239–264 check the [Data API pagination schema](https://data-api.polymarket.com/v2/openapi.json). Both `limit` and `offset` must be integers from 0 through 2,147,483,647. They describe the page and never determine the next request. A nonempty `next_cursor` must accompany `has_more: true`. A contradictory cursor raises `.Pagination`. Avoid retrying a broken cursor in a tight loop.
- Cases 265–270 exercise single-condition trade and position filters. Both pinned clients accept a page with rows outside that filter. Blood returns `.Schema("unexpected condition")` before moving the cursor. The [resumption tests](../examples/discover/market_paging_tests.blood) cover multi-market queries with both cursor formats, including activity records with a typed condition.

Condition comparison ignores hexadecimal letter case. A supported 31-byte market ID matches its 32-byte encoding with a final zero byte. Combo activity uses its own condition rules. An event can cover several markets, so an event filter cannot verify membership by itself. Cash, directional event summaries and opaque activity variants have no typed condition to verify.

[The resume test](../examples/discover/market_paging_tests.blood) reuses a cursor after a mismatched second row. It checks both [checkpoint formats](checkpoints.md), accepts case normalization and stops after the corrected terminal page.

## Reproduce the checks

- Run `scripts/ci` with the pinned Blood compiler and cached packages. This exercises the Blood projections, page walks and typed failures.
- Run `scripts/ci --upstreams ../ts-sdk ../py-sdk` with the [reference setup](../CONTRIBUTING.md) to compare all three SDKs. [Additional populated fields](../fixtures/data-models.json) are merged into temporary copies. [The activity cases](../fixtures/activity.json) exercise all known kinds plus a future kind and invalid rows.
- Run `scripts/fields data/listPriceHistory` or `scripts/fields account/fetchUserPnl points` to locate consumer fields. Epoch seconds in Data, epoch milliseconds in the CLOB book and time-zone-aware timestamps in Python are compared in the same units. No binary floats are used for Blood quantities.
- Run `scripts/evidence --require-current` to check the local comparison files and the input fingerprint. These results cover schema and behavior at the pinned revisions. They do not measure exchange uptime, historical completeness or live latency.
