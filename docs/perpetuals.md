# Experimental perpetuals

Use the perpetuals API for linear contracts. Price and quantity are exact
decimals. Rates, cash flows and PnL can be signed. Do not feed a perpetual
price through the prediction-market probability type.

## Public reads

| Need | Blood call | Result and invariants |
| --- | --- | --- |
| Discover instruments | `perps_instruments(id, category)` | Either filter can be absent. Inspect decimal places, notional limits, leverage tiers, trading restrictions, settlement, fee overrides and funding multipliers. Keep unfamiliar category names. |
| Inspect fee tiers | `perps_fees()` | Tier volume thresholds, maker and taker rates. Maker rates can be negative. `instrument_fees(id)` reads effective rates with instrument-specific volume windows. |
| Inspect depth | `perps_book(id)` | Defaults to 100. Use `PerpsDepth.check(n)` to validate 10, 100, 500 or 1,000. The response instrument must match. Retain the sequence and timestamp with the levels. |
| Join latest quotes | `perps_ticker(id)`, `perps_tickers(id)` | Two concurrent requests join by instrument ID. Open price and 24-hour volume are optional if statistics are absent. An empty single-ticker result fails. |
| Walk history | `perps_candles(cursor)`, `perps_funding(window)`, `perps_trades(cursor)` | Use `HistoryPage.next` until absent. Carry the entire cursor. An empty page can still have a continuation. |
| Check builder and registration | `perps_builder(address)`, `perps_registered(address)` | Registration, enabled and admission enabled are independent flags. Verify the fee limit before consent. |
| Inspect positions | `perps_snapshots(address, selection)` | Request up to 20 distinct active instruments and four distinct historical fills. Match each row's status before accessing a chart. The wire trade ID is a decimal string, including unsigned 64-bit values. |

Use `PerpsRange.last_day(id)` with a supplied clock or pass explicit
`start_ms` and `end_ms`. Candles advance by interval width. Funding history
walks backward by one millisecond from the oldest item. Trades can share a
millisecond. Their cursor keeps the boundary IDs and only retreats past that
millisecond when every result is a duplicate. Persisting the time alone can
duplicate or lose fills.

Use `RetryingReads` with a scoped `ReadPolicy` for retries and per-attempt
timeouts. Snapshot queries use a read-only POST through `BatchHttp`. Read
controls and cancellation are checked against the public TypeScript client
for all three transport shapes.

## Evidence

[Public replay](../examples/discover/perps_info.blood) exercises both
successful reads and resumptions. The [failure cases](../fixtures/perps_failures.json)
go through the unified clients with intercepted HTTP. Each of the 11 actions
has an HTTP rejection and malformed response. The field comparison checks
136 distinct populated result paths including both snapshot branches and the
fee and settlement models. Registration returns a boolean directly. See the
[known differences](parity.md) for wire validation and identity checks.
The [stream guide](streams.md) covers the experimental market feed.
