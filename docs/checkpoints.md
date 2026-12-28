# Save a page and resume in another worker

Run the [offline price-history example](../examples/discover/checkpoint.blood) from the checkout.

```bash
blood --frozen run discover.checkpoint.main
```

```text
1710000000 0.4100
1710000060 0.4175
```

The example keeps the price scale and Unix seconds intact. Its second read rebuilds the request and imports a Python-compatible cursor. The test switches the asset and verifies rejection before any HTTP call.

## Find a continuation by SDK name

```bash
scripts/lookup --paginators
scripts/lookup listPriceHistory --exact --json
scripts/lookup --symbol HistoryPages.resume --exact --source
```

All 41 [paginated operations](paginators.csv) resolve to compiler-checked Blood declarations. The optional upstream check reads TypeScript return types and Python return annotations to detect changes. In JSON, inspect `pagination.kind`, `pagination.methods`, `pagination.variant` and the format notes in `pagination.typescript` and `pagination.python`.

## The handoff

1. Build the typed query. Use an explicit time range for a backfill. Pin the account, environment and filters in your own job record.
2. Call `.pages(...)?`, then `.next()?`. An empty result can have a next page.
3. After successful processing, commit the output rows, cursor format and `.checkpoint(format)?` together. Save a separate completion flag. The absence of a token can also mean the walk has never started.
4. In a new worker, rebuild the same query. Pass the saved value to `.resume(saved, format)?`, then read the next page. If a read fails, retry from the last committed point. Bound retries and retain a deduplication key per item.
5. Stop when the walker is done. Check `limit_reached` or `CollectionEnd.DepthLimit` for routes where the server can cap the accessible results.

Restoration is local and never signs a request. The next read still needs its usual effects. A resumed walk starts cycle detection at the saved boundary. A restart loses the older in-memory set of requested tokens. Keep a job-level page budget and record processed keys if a restart must also detect a longer cycle. Offsets can shift when listings change.

For search and offset comments, `pages.limit_cursor(format)?` returns the opaque continuation advertised **beyond** the depth cap. It is available for diagnostics after `.next()?` delivers a page with `limit_reached`. It stays separate from `checkpoint`, which returns `.None` at that boundary. Blood rejects the blocked token on resume before making a request. The pinned Python search accepts a page 101 token. Blood uses the TypeScript cap of 100 pages. The [boundary fixtures](../fixtures/limit_cursors.json) exercise all three paginators and compare both cursor encodings byte for byte.

### Which value to save

| Listing | TypeScript | Python |
| --- | --- | --- |
| Events and eligible comment threads | Key plus normalized query | Versioned key bound to service, path and filter checksum |
| Markets, Data v2 and combo markets | Opaque server key | Versioned key with the same Python checks |
| Series, teams, tags, clarifications and offset comments | Offset and page size | Bound offset and page size |
| Search | One-based page in the offset field, plus size | Bound one-based page and size |
| Builder trades, CLOB orders, trades and rewards | Opaque service key | Same |
| Perpetuals candles, trades, funding and account history | Typed state in camel case | Typed state in snake case |
| Perpetuals fills and builder earnings | Opaque service key | Same |

For Gamma, Data and combo walks, the default is `CursorFormat.TypeScript`. Choose `.Python` explicitly when continuing a Python walk or saving for Python. Pass a raw historical Gamma server token to the query's cursor field. Use `.resume` for SDK envelopes. Do not copy a base64 envelope into the HTTP parameter.

`EventQuery` and `MarketQuery` also provide `.resume` for single-page callers. Their `.cursor_scope(format)?` can encode `.Key(token)` from a response. Both keyset formats allow a page size change. Offset and search cursors restore the size at which they were issued. Comments saved as offsets keep using the offset endpoint.

For raw CLOB walks, use `.checkpoint()` and `.resume(raw)?` without a format argument. Standard CLOB listings treat `LTE=` as terminal. Wallet open orders can use that value on a continuing page. Their terminator is the empty string. Both map terminal responses to `.None`.

### Perpetuals

Each of the 12 perpetuals paginators also offers a reusable walk. Collect from a copy with a limit, or step one page at a time and inspect the page metadata. The [public funding example](../examples/discover/funding_tests.blood) is checked both in the workspace and from a separate package.

```blood
pub fn funding_window(instrument_id: u64, start_ms: u64, end_ms: u64, limit: u64) -> polymarket.Collected<polymarket.FundingRate> needs { polymarket.Http } fails { polymarket.Error } {
    let range = polymarket.PerpsRange { instrument_id, start_ms, end_ms }
    range.funding_pages().collect(.Some(limit))?
}
```

`limit` counts items. Zero makes no request. A limit equal to the exact number of results returns `.Complete` once the reader proves the stream ended. If the last item sits on a page boundary, this can take another request. A further item produces `.ItemLimit`. Use `.None` instead of `.Some(limit)` for a full traversal.

| History | Open the walk |
| --- | --- |
| Public candles | `candle_cursor.pages()` |
| Public trades | `trade_cursor.pages()` |
| Public funding | `range.funding_pages()` |
| Private fills | `session.fill_pages(filter)?` |
| Builder receipts | `session.builder_earnings_pages(filter, cursor)?` |
| Private notices | `session.notification_pages(filter)?` |
| Account funding | `session.funding_payment_pages(filter)?` |
| Deposits, withdrawals | `session.deposit_pages(filter)?`, `session.withdrawal_pages(filter)?` |
| Internal transfers | `session.internal_transfer_pages(window)?` |
| Equity, PnL | `session.equity_pages(query)?`, `session.pnl_pages(query)?` |

For public reads use `walk.next()?` or `walk.collect(limit)?`. For private reads use `walk.next(session)?` or `walk.collect(session, limit)?`. Private walks retain a chain and proxy address. They never store a private key, shared secret or copy of the live session. You can renew credentials for the same proxy. Reusing the walk with a different proxy or chain fails before HTTP.

The current state is available as `walk.cursor()`. It advances only after a successful read and continuation check. For builder earnings, an absent cursor can mean initial or finished. Persist completion separately. For notices and builder receipts, read page by page to retain skipped notice counts, unread and durable sequence metadata, or the reporting snapshot. Collection returns the item rows and the reason it stopped.

**Save the typed query.** Supply the returned typed continuation to the corresponding `PerpsCursor` variant, then call `.encode(format)?`. After `PerpsCursor.parse(raw, format)?`, pattern match the expected variant before reading. This preserves IDs at inclusive boundaries, including multiple trades in a single millisecond.

| Read | Variant | Restored value |
| --- | --- | --- |
| Candles | `.Candles` | `CandleCursor` |
| Trade history | `.Trades` | `PerpsTradeCursor` |
| Funding rates | `.FundingHistory` | `PerpsRange` |
| Account funding | `.FundingPayments` | `PaymentsQuery` |
| Deposits and withdrawals | `.Deposits`, `.Withdrawals` | `DepositsQuery`, `WithdrawalsQuery` |
| Internal transfers | `.InternalTransfers` | `LedgerWindow` |
| Performance | `.EquityHistory`, `.PnlHistory` | `PerformanceQuery` |
| Notifications | `.Notifications` | `NoticeQuery` including the server key |

For fills, put the next server key in the original `PerpsFillsQuery.cursor`. For builder earnings, follow the cursor-only continuation rules in the [perpetuals guide](perpetuals.md). Do not reconstruct overlap keys by subtracting a millisecond.

## Compatibility and privacy

- Treat tokens as sensitive job state. They can contain account identifiers, query text and trade IDs. Avoid logs, command lines and shared caches. Base64 is reversible. Python's truncated checksum detects accidental mixups and provides no authentication.
- Recheck the account and environment on every restore. TypeScript offset cursors and opaque service keys cannot validate filters. The keyset clients bind different subsets of inputs. Use only a trusted checkpoint store.
- Blood rejects malformed UTF-8, unknown or duplicate envelope fields, out-of-range positions and TypeScript integers above `9007199254740991`. Python can retain full unsigned 64-bit IDs. A narrower upstream representation can prevent a cross-language handoff.
- The typed query builders use the checked request path. Keep the same representation when switching languages. Python distinguishes integer and floating numeric filters. TypeScript distinguishes a single protocol value from a one-item array. The wire request can look identical even when the fingerprint differs. The low-level `CursorSource.bind` accepts explicit normalized `CursorFilters` for such cases. Keep identifiers as text and use `Decimal` for fractional filters. Values rounded by a foreign client must agree with the original normalized query.
- Current envelopes are pinned to the [reference revisions](parity.md). Private job storage should include the originating SDK revision. A schema upgrade can require a new backfill.

## Verification

The [query replay](../scripts/compare_listing.py) checks 108 official tokens across discovery, Data, portfolios, accounts and rewards. Blood emits identical bytes, restores both forms and checks the next request against fixtures. The [perpetuals replay](../scripts/compare_cursors.py) verifies 62 cross-language continuations through all 12 perpetuals paginators. Each direction covers 27 structured cursors, two fill keys and two builder earnings keys. The [native walk](../examples/discover/session_pages.blood) checks the same service keys in the exact next requests. Python sorts seen keys while TypeScript preserves insertion order. The comparison checks the same keys with duplicate counts, then resumes through the actual opposing client. These cases are offline. No user credentials or external account operations are involved.

```bash
blood --frozen test -k 'checkpoint' -k 'cursor'
scripts/ci --upstreams ../ts-sdk ../py-sdk
```

See [contributing](../CONTRIBUTING.md) for the pinned reference setup.
