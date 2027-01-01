# Portfolio and account verification

Run [the offline comparisons](../CONTRIBUTING.md) to reproduce these results. Row numbers start at one. Use the [field map](field-map.json) and `scripts/fields account/listComboPositions` to trace the parameters and model fields, including nested leg details.

See [saving and resuming pages](checkpoints.md) for worker handoffs, cursor formats and replay limits.

## Builder trades and combo portfolios

These three operations are public reads. The [populated response fixtures](../fixtures/portfolio-models.json) extend the [community examples](../fixtures/community.json). The comparison checks 107 result fields in all three clients. The [query fixtures](../fixtures/portfolio_queries.json) run through the client factories and assert the emitted requests. All three groups include HTTP 422, malformed envelopes and invalid rows.

| Operation | Community example | Query rows | Checks |
| --- | ---: | ---: | --- |
| `listBuilderTrades` | 5 | 1–7 | Builder code, order and market filters, `assetId` and `tokenId`, starting cursor, continuation, end marker, invalid builder code |
| `listComboActivity` | 7 | 8–16 | Wallet, deduplication including an outcome suffix, multiple conditions, service limits, continuation |
| `listComboPositions` | 8 | 17–30 | Same filters plus statuses, ordering, watermark boundaries and invalid ranges |

Use `BuilderTrades.pages()`, `ComboUser.position_pages(filter)` or `ComboUser.activity_pages()` to retain the initial filters across requests. Keep separate cursors for each user and filter combination. A failed page leaves the pending cursor intact. A repeated cursor produces a pagination error. Python wraps Data v2 cursors with filter metadata, so the comparisons resume each client with its own returned cursor and check the server request.

- The watermark filters use epoch seconds and include both endpoints. Blood follows Python's last supported second of 9999 in query 26. The two optional response clocks ending in `_us` preserve the server's microseconds.
- Builder match times accept seconds, milliseconds, microseconds and calendar timestamps. Creation and update dates use milliseconds for numeric inputs. Calendar strings retain up to nine fractional digits within the signed nanosecond range.
- Blood keeps a single asset ID and refuses conflicting aliases. `ComboActivity.action()` and `ComboStatus.parse()` leave unfamiliar wire values available for logging or a later decoder.

## Rewards and earnings

The [reward queries](../fixtures/reward_queries.json) run through the public and authenticated client factories. Blood uses the native HTTP adapters over a closed stub. The fixtures use a synthetic EOA and compare the signature after `#` for every authenticated request. The [account samples](../fixtures/account.json) also exercise a deposit wallet. Numbers in the sample column refer to these rows or to the [public depth entries](../fixtures/depth.json).

| Method | Sample | Query rows | Checks |
| --- | --- | ---: | --- |
| `fetchCurrentRebates` | Depth 4–5 | 1–6 | Null response, calendar validation, nonzero maker |
| `fetchOrderScoring` | Account 11 | 7–11 | Escaped ID, empty ID and boolean |
| `fetchOrdersScoring` | Account 12 | 12–17 | POST body escaping, ID membership and scores |
| `fetchRewardPercentages` | Account 13 | 18–22 | Condition keys and percentages |
| `fetchTotalEarningsForUserForDay` | Account 15 | 23–28 | Calendar, sponsored true and false, optional TypeScript cursor |
| `listCurrentRewards` | Depth 1 | 29–33 | Daily rates and sponsor count |
| `listMarketRewards` | Depth 2 | 34–38 | Condition, token prices, reward configuration |
| `listRewardMarkets` | Depth 3 | 39–46 | Repeated filters, defaults, bounds, sort, invalid selectors |
| `listUserEarningsAndMarketsConfig` | Account 16 | 47–51 | Competition, ordering, position, page size and earnings |
| `listUserEarningsForDay` | Account 14 | 52–56 | UTC date, asset, maker and amount |

All five paginated methods compare the resumed request. Use `Rewards.pages`, `RewardFilter.pages`, `daily_earning_pages` or `EarningsFilter.pages`. The total-earnings request accepts an optional cursor as in TypeScript and returns a list without a next cursor. Directory range bounds follow the service's minimum-exclusive and maximum-inclusive convention. A zero bound disables the filter.

The [field comparison](../scripts/account_fields.py) populates all 96 structured result fields, including attached token and reward schedules. Scalar and dictionary returns have dedicated projections. Both scoring routes also exercise the [signed request policy](../fixtures/read_policy.json) in cases 33–50. The [difference ledger](parity.md#reading-the-comparison-results) records validation choices where one or both references disagree.

## Order history and notifications

Use `OrderFilter.pages()`, `WalletOrders.pages(wallet_kind)` and `TradeFilter.pages()` for demand-driven reads. A wallet page ends on an empty marker. Case 30 resumes even on `LTE=`, which ends the individual order and account trade feeds. Each resumed request uses the new cursor and retains its filters.

| Operation | [Response](../fixtures/account.json) | [Client cases](../fixtures/account_queries.json) | Checks |
| --- | ---: | ---: | --- |
| `fetchClosedOnlyMode` | 1 | 1–4 | Strict boolean, envelope and HTTP failure |
| `listOpenOrders` | 5 | 5–16 | Order, asset and market selectors, aliases and unknown statuses |
| `fetchOrder` | 6 | 17–24 | Missing order, returned ID, trade list and expiry |
| `listWalletOpenOrders` | 7 | 25–32 | Deposit scope, signer set, continuation marker |
| `listAccountTrades` | 8 | 33–44 | Maker, time window, aliases, price type and status |
| `fetchNotifications` | 9 | 45–62 | All eleven payload discriminants, unknown tags and timestamps |
| `dropNotifications` | 10 | 63–68 | Opaque keys, empty input, comma injection and rejection |

The [model checks](../scripts/account_fields.py) compare 315 populated values across 172 distinct result fields with both SDKs. [Notification variants](../fixtures/notification-models.json) are synthetic. `parse_notification_batch` exposes the number of skipped future types. Malformed **known** payloads fail the read. Use `drop_notification_keys` to preserve leading zeroes in text keys. Deletion cases use intercepted HTTP only.

## Cancellations and heartbeats

[These cases](../fixtures/cancellations.json) pass through both official clients and the native signed command adapter with a fixed clock. Each client compares the complete ordered cancellation list and the entire map of rejection reasons. The request proof covers the verb, path and exact serialized body. The fixtures also assert that a restart or post-only response does not trigger a replay.

| Operation | Cases | Checks |
| --- | ---: | --- |
| `cancelOrder` | 1–11 | Escaping, empty ID, missing reasons |
| `cancelOrders` | 12–24 | Duplicate IDs, 3,000 and 3,001 entries |
| `cancelAll` | 25–33 | Empty DELETE body |
| `cancelMarketOrders` | 34–47 | Condition, asset, alias, both, ambiguous and absent selectors |
| `cancelWalletOrders` | 48–62 | Deposit owner, hash shape, 1,000 and 1,001 entries |
| `cancelAllWalletOrders` | 63–72 | Deposit owner and explicit all flag |
| `sendOrderHeartbeat` | 73–85 | Empty initial ID, subsequent acknowledgement, stale ID, unrelated 400/409 |

A heartbeat rejection does not extend the deadline. Handle `HeartbeatMismatch(expected)` explicitly, including the empty legacy ID. Retain the next successful ID. An interrupted write may have reached the server. Reconcile open orders and trades before deciding what to do next.

## Fill settlement

Pass the `AcceptedOrder` from a successful placement to `wait_for_order_fill_settlement`. The snapshot tracks fills created at placement. Later matches on a resting order need separate account or user-feed reconciliation. Use `Settlement.start`, `pending`, `observe` and `result` to own the polling loop.

The default wait uses up to eight signed reads at a time, a 250 ms polling interval and a 30 s timeout. Pass a third argument of `1` for serial reads. The timeout is checked between rounds. Configure the read transport's own timeout to bound a stalled HTTP call. Cancelling the parent scope cancels polling and joins its children.

[Settlement comparisons](../fixtures/settlement.json) use a closed GET transport on all three clients.

- Cases 1–5 cover empty snapshots, fallback hashes, duplicate trades and replacements before confirmation.
- Cases 6–12 cover all-failed and mixed outcomes, shared hashes, unrelated trades, confirmation order and terminal corrections.
- Cases 13–20 cover timeouts, missing and malformed hashes, schema and HTTP failures and an unknown status followed by confirmation.

A mined hash is provisional. The returned list contains each confirmed hash once in first-observed trade order. When there are no trade IDs, both references return the placement's hash list unchanged. See [the comparison ledger](parity.md#reading-the-comparison-results) for the Python ordering difference.

## Portable signed orders

`signed.record().json()` exports a redacted string in the TypeScript `SignedOrder` shape. It contains a replayable signature. Do not write it to logs or source control. `OrderRecord.parse` reads that object. Call `record.restore(contracts, wallet, neg_risk)` with the original context. The portable form omits chain ID, exchange address and the session flag. Keep them separately, and compare the restored `signing_digest()` to a trusted record. The signing digest does not cover every posting instruction, including expiration and post-only. Preserve and check those independently.

Restoration checks account identity, bounds, order type and deposit envelope consistency. It cannot establish who signed an EVM message, guarantee that an order is still valid, or protect against replay. Treat the record as untrusted until your host has performed its own checks. The SDK has separate capabilities for signing, account reads and commands.

[Portable order comparisons](../fixtures/order_records.json) use a synthetic signature, an intercepted HTTP client and independent hashes from the official TypeScript and Python builders. They check all fifteen input fields and all nine normalized placement fields on each posting method.

| Operation | Cases | Checks |
| --- | ---: | --- |
| `postOrder` | 1–5 | Matched, live and delayed placements, zero and maximum safe salt, nonzero metadata and large amounts |
| `postOrder` | 6–18 | All eleven rejection codes, default messages and empty IDs |
| `postOrder` | 19–25 | Bad boolean, amount, hash, trade ID, response, unsafe salt and HTTP rejection |
| `postOrders` | 26–35 | Mixed placements, zero to sixteen orders, result count and malformed inputs |

Inspect each `Placement` even after HTTP success. A rejected item is a business result. A truncated batch produces a schema error. Never assume that a missing result means the order failed. Reconcile against open orders and trades.

## Order preparation and placement

Use `OrderCache.prepare_limit` or `prepare_market` for an unsigned review. Keep one cache per environment. Metadata and builder rates expire after ten minutes. Use `create_limit_order` or `create_market_order` with an external signer to obtain a portable record. These functions have no command authority. The corresponding `place_*` methods also require the account command, credential and allowance policies.

For [price-dependent increments](market-data.md#price-dependent-ticks),
`OrderMetadata.validate_limit(price)?` and `prepare_limit` use the current table.
A rejected price prompts at most one metadata refresh. The SDK never rounds a limit
silently. A failed refresh discards the old grid. Market orders and the standalone
scalar `limit_amounts(tick, ...)` calculation continue to use the original tick.

When you receive an `Update.Tick` event, call `cache.invalidate_ticks(event)`
on the cache for that environment. It evicts the condition for **both** assets.
The next lookup refreshes the table, risk mode and fee terms together. If your
reader lost events or disconnected, discard the cache or explicitly refresh
affected assets. The reader does not own or mutate your order cache.

The [trading fixtures](../fixtures/trading.json) adapt the pinned TypeScript SDK's `actions/orders/{limit,market,amounts,orders}.test.ts` cases to all three clients. They compare complete signed records, EIP-712 digests, request MACs and normalized outcomes. Where a row has no explicit `reads` list, the comma-separated prefix counts GETs in [context](../fixtures/trading_context.json) order or the row's own route order.

| Operation | Cases | Checks |
| --- | --- | --- |
| `createLimitOrder` | 2–3, 13, 22–29, 45–46, 88–90 | GTC/GTD, 180-second boundary, post-only, legacy alias, tick refresh, exchange domains and zero lots |
| `createMarketOrder` | 4–6, 14, 30–44, 47–48, 82–87, 91–93 | Six tick sizes, protected FAK/FOK, capped buys, sell depth and fees |
| `placeLimitOrder` | 9, 19, 49–56, 72–76 | Posting, validation, rejection, delayed and canceled results |
| `placeMarketOrder` | 10, 20, 57–71, 77–81 | Full and partial fills, execution bounds, allowance and rejection |

A protected buy checks the final rounded amounts against the next executable price. Sizing stays in fixed point. Blood rejects an order when either amount rounds to zero. Use `MarketIntent.Buy` with an explicit price and spend cap when both limits matter. A partial fill can use the last available level when depth is insufficient. A full fill returns `InsufficientLiquidity` instead.

### When a command's result is unknown

Match `Error.CommandUncertain { status, code }` on CLOB submission, cancellation and RFQ requests. The gateway may have processed the write. Reconcile against open orders, trade history or RFQ status before deciding what to do. The SDK keeps only the HTTP status and one of the three known outcome codes. An explicit unknown outcome takes priority over an allowance message, a retry delay or a conflicting heartbeat. It never triggers approval or automatic replay. On a signed batch, reconcile every item even if an earlier item looks malformed.

The check examines `code`, an exact token in `error` and the immediate nested error object, including duplicate fields. It also runs on HTTP success. Per-order rejection reasons remain data. A sentence mentioning an unknown outcome is insufficient to identify a code. See the [RFQ acceptance comparisons](rfq.md#reconcile-an-unknown-outcome).

`error.gateway_code()` also recognizes known public gateway errors. Check `code.outcome_unknown()` to identify this specific signal. A timeout, disconnect or malformed acknowledgement can also leave a write in doubt without such a code.

### Size a BUY before signing

Get metadata with `cache.market(asset_id)?` and the builder fraction with `cache.taker_rate(builder)?`. Call `metadata.buy_amounts(price, amount, max_spend, builder_rate)?` to calculate the protected BUY in memory. All four inputs use decimal money or prices. A builder rate of 0.01 means 1%. The result gives `offered` collateral and `requested` shares as integer base units. Call `.text()` on each to inspect it. No clock, entropy, wallet, signing provider or I/O is needed once you have the inputs.

The order cache retains `OrderMetadata.exponent` as a `Decimal`. Callers constructing metadata directly should change integer literals to `Decimal.parse("1")?` or the supplied exponent. The `BuyCap` convenience record still takes a whole exponent.

For price *p* and exponent *e*, the SDK evaluates the capped amount from the unified order helpers

```text
min(amount, max_spend / (1 + builder_rate + rate × (p × (1 − p))^e / p))
```

It rounds the offer down to cents, rounds shares down for the tick and checks the effective price against the next possible ask on the finest grid. For example, at 0.20 with a 5% rate, exponent 0.5 and 1% builder fee, a cap of 11.10 permits 10.00. A cap of 11.099999999999999999 permits 9.99. The fee estimate for sizing cannot predict realized fills or venue settlement rounding. See [market details](https://docs.polymarket.com/market-data/market-details) and [venue fees](https://docs.polymarket.com/trading/fees).

Fractional curves use integer inequalities to test affordability. With a nonzero platform rate, exponents must be at most 32 with a reduced denominator at most 100. Fee inputs and spend caps allow up to 77 fractional places. Values outside supported arithmetic limits fail with `Error.Precision`. The amount and resulting order fields must fit the wire's unsigned 256-bit representation. Limit and uncapped orders do not need this calculation.

**Reproduce the boundary checks.** Run `python3 -B scripts/fee_caps.py` for the independent fraction calculation and `blood --frozen test -k 'capped buy differential'` for Blood. The [183 cases](../fixtures/fee_caps.json) supply `exact` outputs and sparse `ts` or `python` overrides. On 15 caps a tiny amount below an exact threshold, JavaScript permits one extra cent. Python's decimal context gives one cent less in three other high-precision cases. The Blood result follows the exact inequality. These supplemental differences are counted separately from the client ledger.

The strict check also exhausts all 11,704 legal prices across six ticks, at two sizes each, in [the grid replay](../examples/discover/order_grid.blood). All three SDKs agree on the 23,408 uncapped rows, including 615 protected BUY refusals. Each row also checks limit BUY, limit SELL and market SELL. These checks use no live orders.

### Allowance policy

Prefer `AllowanceRecovery.Never`. The opt-in `AllowanceRecovery.Approve` layer can grant an **unlimited ERC-20 allowance or ERC-1155 operator approval**. It needs a separately supplied wallet execution capability. A qualifying 400 error, insufficient allowance for the exact exchange, confirmed approval and balance refresh permit one retry using the same signed order. A missing refresh endpoint is tolerated. Other refresh failures stop the retry.

[Approval tests](../fixtures/allowance.json) intercept every operation. Cases 1–12 cover collateral buys, 13–24 cover position sells and 25–27 check the opposite sides and legacy conditional tokens. They include exact allowance, one unit short, different spenders, malformed balances, confirmation failure, an absent refresh endpoint and a second refusal. No real approval or submission is part of verification.

## Base units, builder fees and session keys

Use `BalanceQuery.fetch(kind)` to read collateral, conditional or conditional V2 balances. Supply the actual wallet kind, which selects the signature type. Use one `asset_id` for either upstream spelling. The emitted parameter is `token_id`. The amount and each spender allowance are unsigned decimal **integer strings in base units**. Do not divide by a token scale until you know its decimals. `builder_rates(code)` is a public read that returns decimal fractions. For example, 12 basis points becomes 0.0012. A zero builder code is invalid and a 404 reports an unknown builder.

[Python account vectors](../fixtures/account_limits.json) exercise signed reads with an EOA and deposit wallet, empty and multi-spender allowances, uint256 values, fractions smaller than one basis point and invalid or refused inputs. Cases 40–42 document stricter validation in Blood.

Only a deposit wallet owner can manage session keys. The SDK needs the **public** session address. Keep the corresponding private key at the signing provider. Specify the narrowest scopes you need. Omitting them grants all scopes, including new ones covered by `ALL`.

| Entry point | What success proves | Offline cases |
| --- | --- | --- |
| `fetch_session_keys` | Owner and registry wallet match. Expiries are Unix seconds. Unknown scopes survive reads. | [Registry](../fixtures/session_keys.json) 1–4, 18 and [read controls](../fixtures/read_policy.json) 51–59 |
| `authorize_session_key` | A transaction was confirmed and the key appears with the requested scopes and expiry. The handle includes the final hash alongside the relay ID. | 5–13, 20 |
| `revoke_session_key` | The key is absent from the active registry. Use `revoke_session_key_tracked` then `wait_for_relay` if chain confirmation is also required. | 14–17, 19, 21 |

For offline reconciliation, pass a saved **response body** to `AuthorizationReply.decode(body)` or `RevocationReply.decode(body)`. Read `transaction_id` and `status`. Only authorizations can also carry `transaction_hash`. Unknown statuses remain visible as `.Unknown(text)`. A new status cannot advance the SDK's confirmation workflow. Use [the wire lookup](values.md) to check which operation a status belongs to.

A timeout is an uncertain outcome. Read the registry and reconcile the relay ID before issuing another command. The fixtures intercept signing, relaying and registry reads. They include the typed digests from both reference SDKs, a signer with the wrong expiry, reordered scopes, failed transactions and unknown operation states.
