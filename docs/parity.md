# Compatibility with the unified SDKs

Use [methods.csv](methods.csv) for the operation-by-operation inventory. Each row gives the client or session, upstream spellings, the Blood entry point, implementation state and a named test. Sync and async Python methods share a row. A typed effect is the Blood equivalent of a client configured with an adapter.

| State | Evidence required |
| --- | --- |
| open | An implementation or the first public test is still missing. |
| partial | A tested subset exists. Additional options, response fields, lifecycle or error cases remain. |
| tested | Public request, response and relevant control flow work on offline fixtures. Cross-SDK comparison is pending. |
| verified | Full scoped behavior has been cross-checked against the pinned references, including rejection paths. |

Run `scripts/parity` offline to validate mappings. Run `scripts/parity --upstreams ../ts-sdk ../py-sdk` to enumerate the pinned TypeScript decorators, client methods and RFQ and perpetuals session methods, and Python public and secure clients and sessions. Add `--require-complete` for the release gate. It fails if any entry remains below verified. Test names are references, so run the tests too. The script cannot prove semantic equivalence by inspecting source text.

## Capability matrix

| Area | Scope and remaining work |
| --- | --- |
| Gamma discovery | Binary market and event lists, ID and slug, keyset cursors, version selection, search, tags, teams, sports, series, profiles, comments and clarifications. Selected fields and filters. |
| Market data | Single and batch CLOB books, prices, spreads, midpoints, last trades, tick sizes, negative risk, condition resolution, market info, marginal prices. Depth calculations refuse unrepresentable scales. |
| Data v2 | History and as-of lookups, open interest, live volume, traders, winners, builders, activity, positions, public trades, holders, token references, portfolio value, stats, PnL, standing and resolutions. Extra projections and filters remain. |
| Rewards | Current, condition and market directories and daily maker rebates. Authenticated earnings and scoring are tracked separately. |
| Market WebSocket | Initial subscription, add/remove message construction, snapshots, price changes, tick changes, last trade, best quote, listing, resolution, unknown events, per-asset sequence tracking, bounded retry and cancellation. |
| Other WebSockets | Private CLOB, sports, PolyBolt crypto and equities, price and TWAP, experimental perpetuals and RFQ each need distinct protocol tests. Legacy RTDS is outside the current unified API. |
| Account | External L1 typed data and L2 request signing boundary, closed-only status, balance and allowance, order details and open orders. Keep credentials and key management in the host. |
| Orders | Limit and market preparation, signed payloads, submission, cancellation, heartbeat, settlement and wallet-scoped methods are separate operations in the inventory. No live submissions in verification. |
| Wallet | Approvals, transfer, split, merge, redeem, negative risk conversion, horizontal plans, collateral return, relayer, gasless and session key management require explicit host authority. |
| Combos and RFQ | Discovery, portfolio, requester, acceptance, polling, quoter and confirmation sessions are tracked separately. |
| Perpetuals | Experimental. Instruments, fee tiers, books, joined tickers, candles, trades and funding are tested. Registration, builders, positions, authenticated sessions, account reads, transfers and order management have separate rows. |
| Client infrastructure | Transport, clock, random, observer and signer effects. Service handles, signer-specific adapters, rate limit reporting and authorization lifetimes need separate review. Python notebook frames and JavaScript framework integrations are language-specific. |

The method count excludes model-only exports, generated accessors, internal helpers and platform-specific third-party wallet adapters. It cannot certify field coverage. In particular, single-method subscription overloads represent multiple independent protocols. The lower-level experimental TypeScript `predictions` getter is an internal UI surface. Treat it as unstable. Track deprecated aliases separately from current behavior, including legacy token identifiers, obsolete order book hash usage and `executeCollateralReturnPlan`.

## Reference pins

| Project | Revision | Used for |
| --- | --- | --- |
| [TypeScript](https://github.com/Polymarket/ts-sdk/tree/4e6c363532876956054865efe5648f4b5e4e2f93) | `4e6c363532876956054865efe5648f4b5e4e2f93` | Unified client, decorators, bindings, fixtures |
| [Python](https://github.com/Polymarket/py-sdk/tree/8d7f6a75524375a5fcbf08cea9d137c0d262021a) | `8d7f6a75524375a5fcbf08cea9d137c0d262021a` | Precision, validation, serialized requests, pagination |
| [Rust](https://github.com/Polymarket/rs-clob-client-v2/tree/2a608dbbc5884be7076e2b33635318ceec2c5975) | `2a608dbbc5884be7076e2b33635318ceec2c5975` | Domain types, capability separation, CLOB cross-checks |
| [Blood v0.0.25](https://github.com/anomalyco/blood/tree/427981f4d5a53da52eaa1f70b75170bd23c2de46) | `427981f4d5a53da52eaa1f70b75170bd23c2de46` | Compiler, standard library and first-party packages |
| [Blood skill](https://github.com/anomalyco/blood/blob/2cae2b6ab22a3710ff4e448bb35976c1530f93b4/skills/blood/SKILL.md) | `2cae2b6ab22a3710ff4e448bb35976c1530f93b4` | Authoring guide |

Official API documentation takes precedence on wire behavior. The [migration guide](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk) explains the change from legacy clients. For example, discovery uses Gamma keyset pagination and history uses the Data v2 envelope. Market WebSocket book ordering uses the per-asset cursor.

The following mutable pages were read on 2026-12-27. SHA-256 identifies the exact responses used.

| Page | SHA-256 |
| --- | --- |
| [Prediction APIs](https://docs.polymarket.com/_llms/en/api-reference/predictions.txt) | `8b497131ae1cb2b08530d6743d8d234bef47d92ecda6e0bc04bc2e08628465a0` |
| [Migration](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk.md) | `06e4524b3f513d72d5114663ca9be790671fc35fa6f1dd259a82db570d6626de` |
| [Market stream](https://docs.polymarket.com/api-reference/wss/market.md) | `42082cc882c3a5882510a0c58bf594df56222330e9751386677eec97cb92fe8f` |
| [Order book](https://docs.polymarket.com/api-reference/market-data/get-order-book.md) | `32b3ed6299f4147178367fb687e83d0d34a54248b19662e6310a3201f91897fa` |
| [Price history](https://docs.polymarket.com/api-reference/markets/get-a-tokens-price-history.md) | `a23112a6e07f987bd4dd265cb806d12effe3d898c19f3b83a8a260110328a4b1` |
| [Market pagination](https://docs.polymarket.com/api-reference/markets/list-markets-keyset-pagination.md) | `c45e7c2a744fb96842583231540eabc224083748262f04f69bdc3f48eee38b6d` |
