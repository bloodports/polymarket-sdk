# Compatibility with the unified SDKs

Use [methods.csv](methods.csv) for the operation-by-operation inventory. Each row gives the client or session, upstream spellings, the Blood entry point, implementation state and a named test. Sync and async Python methods share a row. A typed effect is the Blood equivalent of a client configured with an adapter.

| State | Evidence required |
| --- | --- |
| open | An implementation or the first public test is still missing. |
| partial | A tested subset exists. Additional options, response fields, lifecycle or error cases remain. |
| tested | Public request, response and relevant control flow work on offline fixtures. Further comparison or independent review remains. |
| verified | Full scoped behavior has been cross-checked against the pinned references, including rejection paths. |

Run `scripts/parity` offline to validate mappings. Run `scripts/parity --upstreams ../ts-sdk ../py-sdk` after [installing the pinned development dependencies](../CONTRIBUTING.md). It inspects both TypeScript client factories and their session classes using the upstream type checker. It also walks the Python client and session classes with the Python AST. Add `--require-complete` for the release gate. It fails if any entry remains below verified. Test names are references, so run the tests too. The script cannot prove semantic equivalence by inspecting source text.

See [saving and resuming pages](checkpoints.md) for worker handoffs, cursor formats and replay limits.

## Locate an upstream declaration

```bash
scripts/lookup --context ./actions/cancelOrder PerpsSession.cancelOrder
scripts/lookup AsyncSecureClient.get_order_book --one --json
scripts/lookup --one createPublicClient.fetchOrderBook
scripts/lookup --one wallet/executeCollateralReturnPlan
```

Qualifying `cancelOrder` distinguishes the CLOB action from cancellation within a perpetuals session. The [source index](operation-origins.json) links all 293 mappings to the receivers or package entry points that expose them. In the JSON returned by `scripts/lookup`, each declaration under `origins.typescript` or `origins.python` has a `url` pinned to a file and line. The lookup works offline. A link can lead to a factory binding, a shared mixin, a type declaration or an overload. Python's `async` flag describes the declaration at that line.

The TypeScript checker finds 76 public client methods, 132 secure client methods, 52 session methods and 214 callable exports, including the four predictions operations. Some names appear on multiple surfaces. The Python index retains 562 declarations across six client and session classes, including overloads. At these revisions 71 mappings have at least one experimental declaration and two have a deprecated declaration. The annotations come from explicit upstream tags, including those on a receiver, or a Python deprecation decorator. An empty list makes no promise of stability. Use the Blood signature and its direct effects to decide which capabilities a caller needs.

To check the index against the [pinned checkouts](../CONTRIBUTING.md#compare-against-upstream), run the following from the SDK root.

```bash
scripts/lookup --check --upstreams ../ts-sdk ../py-sdk
```

When updating the pins, regenerate with `python3 -B scripts/origins.py ../ts-sdk ../py-sdk > build/operation-origins.json` and review the diff before replacing the checked-in index.

## Check standalone functions

[The additional API table](standalone.csv) covers package functions without a same-named client action, plus the four experimental predictions methods. Read multiple symbols in the Blood column in workflow order or choose the matching overload. For example, `prepareMarketOrderPosting` splits into preparation, delegated signing and an explicit command. Preparing alone cannot post an order.

Run `scripts/exports` offline to check the table against the [pinned runtime export inventory](typescript-exports.json). With `--upstream ../ts-sdk`, it examines all six package entry points. It uses esbuild's in-memory export metadata to exclude type-only re-exports, then uses the TypeScript checker to distinguish callables, guards, error classes, constants, experimental APIs and internal helpers. The source pin has 742 export occurrences, counting re-exports on each entry point. Of 210 public package functions, 127 share an action name with the client. The additional table covers 83 more plus the four predictions methods.

| Coverage | Meaning |
| --- | --- |
| native | A Blood operation, provider or sequence of operations with local test evidence. Check the comparison ledger separately for differential coverage. |
| language | Native composition and error matching replace TypeScript action decorators and runtime type guards. Blood has no JavaScript object model. |
| host | Vendor-specific signing packages and private key management stay in the host. The referenced tests cover the SDK boundary. They do not execute JavaScript wallet libraries. |

The export check measures inventory drift. Separate [protocol value tests](values.md) exercise all 559 named enum members (506 runtime and 53 type-only), production settings and the metadata schema. Host integrations and JavaScript-specific runtime guards remain outside that comparison. The `@internal` group includes runtime symbols stripped from the public declarations. Group annotations for experimental and deprecated APIs may overlap other groups.

### Trace a package helper

The ledger links all 20 native equivalents exported at the TypeScript package root and the Node builder provider. The [58 dedicated vectors](../fixtures/root_helpers.json) cover 14 calldata helpers, HMAC and the local builder key. Both SDKs must agree on every byte and on invalid inputs. Existing workflows exercise the public and secure factories, environment forks, relayer keys and remote builder signing through the package entry point. Those cases overlap existing comparisons. This count excludes 13 TypeScript composition and type-guard helpers and four host wallet adapters.

```bash
scripts/lookup ./routerConvertCall --json
scripts/lookup ./node/builderApiKey
```

### Trace a standalone action

`scripts/evidence` requires at least one TypeScript comparison for each of the 172 public functions on `./actions`. The 127 shared names use client comparisons. The other 45 actions run directly in 352 cases. The counts overlap the client ledger where Python exposes a method for a standalone TypeScript function. After `scripts/ci --upstreams ../ts-sdk ../py-sdk`, look up the exact fixture rows in `build/comparisons.json`. Indices start at one.

```bash
python3 -c 'import json; d=json.load(open("build/comparisons.json")); print(d["actions"]["prepareLimitOrderPosting"])'
```

| Standalone group | Functions | Cases | What the comparison checks |
| --- | ---: | ---: | --- |
| [Market metadata](../fixtures/metadata.json) | 5 | 30 | Token routing, ticks, fee ratios and malformed responses |
| [Wallet preparation](../fixtures/wallet_review.json) | 19 | 93 | Reviewed calls and deprecated position aliases |
| [Key exchange](../fixtures/key_exchange.json) | 3 | 16 | Owner attestations, creation, derivation and fallback |
| [Key management](../fixtures/client_auth.json) | 5 | 20 | Signed listing, creation, deletion and revocation |
| [RFQ status](../fixtures/rfq_requests.json) | 1 | 16 | Status, error and terminal response handling |
| [Relay inspection](../fixtures/relay_inspection.json) | 4 | 32 | All five parameter types, deployment, transaction status and handles |
| [Balances](../fixtures/balance_refresh.json) | 2 | 36 | L2 signatures, aliases, optional identifiers, refresh failures and follow-up reads |
| [Gasless workflows](../fixtures/relay_preparation.json) | 2 | 26 | Prepared calls, stored plans, nonce correction and wallet mismatch before signing |
| [Order workflows](../fixtures/order_preparation.json) | 4 | 83 | Signed records, postings, two zero-quantity refusals and exchange errors |

Preparation fixtures reference the original input rows in the named source suite. The two order refusals reference [trading](../fixtures/trading.json) rows 90–91. Gasless plan rows 34 and 37 in [wallet_plans](../fixtures/wallet_plans.json) exercise the public decoder and then `prepare_plan_execution` with a stored plan. The input errors agree with TypeScript at that boundary. Fetching through the Blood planning client rejects the same wallet mismatch earlier.

## Check TypeScript types

The [migration guide](typescript.md) explains how to resolve 1,519 public type appearances through [1,151 migration records](type-map.csv). `scripts/exports --upstream ../ts-sdk` checks the [pinned declarations](typescript-types.json), including deprecated and experimental tags. `scripts/lookup --check` verifies that every export path resolves to public Blood declarations and that enum targets agree with the wire inventory.

## Check Python arguments

See [the Python migration guide](python.md#trace-a-python-field) for 1,659 model fields and properties across 209 records. Run `scripts/fields --python --upstream ../py-sdk` to inspect the installed Python package at the pinned revision and verify each target. This inventory complements the argument checks.

See the [Python migration guide](python.md) and [root export index](python-exports.csv) for the 355 public names, including exceptions, re-exports and the four condition ID converters.

`scripts/parameters get_order_book --json` returns the input names used by each Python method form, including positional and keyword-only parameters. `?` marks a parameter with a default. `/` and `*` retain their Python meanings. The [snapshot](python-parameters.json) records names and calling conventions. It excludes argument values, default expressions and annotations. Multiple overloads can collapse into a single form. It covers **596 named inputs across 191 operations** and the two public constructor inputs. A repeated parameter on several client surfaces counts once per operation.

Use `scripts/parameters --upstream ../py-sdk` to check the pinned checkout via the standard library AST. TypeScript paths resolve directly when unambiguous. [Explicit overrides](python-map.json) cover Python spellings, alternate Blood entry points, host services and grouped models. Every target must resolve to a public declaration. `@service` denotes a provider and `@function.argument` a function argument. Check the [client guide](clients.md) and units before adapting a call.

- `fetch_perps_fees(instrument_id=...)` uses `instrument_fees` in Blood. Omitting the instrument selects `perps_fees`.
- Python's `timeout_s` and seconds-based RFQ polling options map to milliseconds. Supply checked whole milliseconds.
- Authentication requires capabilities for the host wallet, credential store and any gateway key. Never copy a Python private key into a Blood function argument. A logger maps to opt-in HTTP samples and stream observations.
- These links establish where to express an input. They cannot establish identical defaults, accepted value domains, cursor encodings or behavior on every combination of fields. Use the separate differential results for tested behavior.

## Find a field

Use the offline map for any of the pinned TypeScript operations. Output includes the original request or result path, its Blood name and the declared type.

```bash
scripts/fields discovery/listMarkets conditionIds
scripts/fields discovery/listMarkets signal
scripts/fields discovery/fetchMarket oneDayPriceChange
scripts/fields discovery/listEvents --json
```

[The field inventory](typescript-fields.json) records the property names extracted from the pinned public TypeScript factories and session types. [The mapping](field-map.json) lists public Blood roots and spelling changes. A root starting with `@` refers to function parameters or a return value. `@service` identifies a public typed effect used in place of a service client. `@std.tasks.scope_token.result` refers to the native cancellation token for the enclosing task scope. The `~` marker flattens a container. Arrays share their element paths. Union members are combined. Predicates and response validators are callable interfaces. The inventory includes the `responseSchema` parameter itself. It treats Zod as an external dependency, just as it treats `Date` and `AbortSignal`. Library implementation properties such as `def.checks`, `def.error`, `def.type`, `description`, `spa` and `type` do not travel over the wire. Blood uses a typed decoder and checks its success and failure behavior with command replays. The checker verifies that each mapped path exists in the source declarations. Every upstream comparison also re-extracts the names with TypeScript's compiler API. The map includes `signal`, `timeout` and `retries` on every applicable operation. Opaque values, callbacks and type constraints require separate review. Path counts include repeated models and containers. Fixture comparisons track actual values and behavior separately.

Run `scripts/response-fields` to check populated discovery, CLOB book and last trade, builder trades, combo portfolios and Data v2 results through Blood. `scripts/ci --upstreams ../ts-sdk ../py-sdk` also compares those values with both pinned SDKs. The checker generates read-only projections in a temporary consumer, expands shared fixtures inside lists and parent objects, and checks every mapped leaf in each sampled operation. It rejects missing values and compares fixed-point data by exact value. Counts include the same field reached through different operations and parents. They measure fixture scope, independently of source coverage and rejection tests. The discovery comparison also checks the additional Python model paths, including AMM volume and liquidity, event translation state and the translation flags on tags and series. It fails on new unmatched Python paths in the populated discovery models. The Data v2 check exercises trade, directional and combo variants, compares the units of timestamps explicitly and requires a populated value for each result leaf across its variants.

## Capability matrix

| Area | Scope and remaining work |
| --- | --- |
| Gamma discovery | Binary market and event lists, ID and slug, keyset cursors, version selection, search, tags, teams, sports, series, profiles, comments and clarifications. The [discovery review](discovery.md) links all 22 actions to request, nested model and failure cases. The two comment pagination modes have separate fixtures. Python omits the combo pending flag, so that comparison uses TypeScript. |
| Market data | Single and batch CLOB books, prices, spreads, midpoints, last trades, tick sizes, negative risk, condition resolution, market info, marginal prices. [Price-dependent ticks](market-data.md#price-dependent-ticks) are a draft extension. Depth calculations refuse unrepresentable scales. See the [market data review](market-data.md) for action-level evidence. |
| Data v2 | History and as-of lookups, open interest, live volume, traders, winners, builders, activity, positions, public trades, holders, token references, portfolio value, stats, PnL, standing and resolutions. Walkers retain filters and reject cursor cycles. |
| [Arrow frames](frames.md) | Native IPC for books, all [41 shared paginators](frame-models.csv), typed custom records and nested columns. Comparisons exercise the Python SDK, PyArrow, pandas and Polars, with [explicit decimal comparisons](frames.md#compare-without-rounding-the-original-data). Other models can implement `FrameModel`. [Decimal256 export](frames.md#decimal256-streams) works with PyArrow and pandas. Blood’s in-memory Arrow type and Polars stop at 38 digits. Custom types use explicit implementations in place of Python runtime model inspection. |
| Rewards | [Reward and earnings checks](account.md#rewards-and-earnings) cover public directories, rebates, authenticated earnings, percentages and scoring. |
| Market WebSocket | [Independent readers sharing sockets](streams.md#share-connections-between-readers), initial subscription, add/remove message construction, snapshots, price changes, tick changes, last trade, best quote, listing, resolution, unknown events, per-asset sequence tracking, bounded retry and cancellation. Dedicated readers also accept [borrowed text payloads](streams.md#read-a-borrowed-text-payload). The [public smoke check](streams.md#try-system-tls-in-the-example) also verified an interrupted connection, invalidation of the local book and a replacement snapshot. |
| Other WebSockets | Private CLOB, sports, PolyBolt price and TWAP, experimental perpetuals and RFQ have separate protocol drivers and offline tests. The public ticker and sports channels delivered typed events in a Linux smoke test. Authenticated channels have only offline verification. Legacy RTDS is outside the unified API. |
| Account | External L1 typed data and L2 request signing boundary, closed-only status, balance and allowance, order details and open orders. Keep credentials and key management in the host. |
| Orders | Limit and market preparation, [signed payloads](account.md#portable-signed-orders), submission, [cancellation and heartbeat](account.md#cancellations-and-heartbeats), [settlement](account.md#fill-settlement) and wallet-scoped methods are separate operations in the inventory. No live submissions in verification. |
| [Wallet](wallet.md) | Approvals, transfer, split, merge, redeem, negative risk conversion, horizontal plans, collateral return, relayer, gasless and session key management require explicit host authority. |
| [Combos and RFQ](rfq.md) | Discovery, [portfolio and builder trades](account.md), requester, acceptance, polling, quoter and confirmation sessions are tracked separately. |
| [Perpetuals](perpetuals.md) | Experimental. Instruments, [scheduled starts and server time](perpetuals.md#scheduled-openings), fee tiers, books, joined tickers, candles, trades and funding are tested. Registration, builders, positions, authenticated sessions, account reads, transfers and order management have separate rows. |
| Client infrastructure | Transport, clock, random, observer and signer effects. Cancellable subscriptions, signed command rate telemetry and bounded public and account read retries are tested offline. Host signing and credential lifetimes require separate review. Python notebook frames and JavaScript framework integrations are language-specific. |

The method count excludes model-only exports, generated accessors, internal helpers and platform-specific third-party wallet adapters. It cannot certify field coverage. In particular, single-method subscription overloads represent multiple independent protocols. The experimental TypeScript [predictions getter](clients.md#experimental-predictions-service) has its own offline comparisons for GET, POST, PATCH and DELETE. Its upstream stability warning applies. Track deprecated aliases separately from current behavior, including legacy token identifiers, obsolete order book hash usage and `executeCollateralReturnPlan`.

## Client context

See [client lifetimes and environments](clients.md) for header scopes, optional wallet preparation, decorated clients, the distinction between local cleanup and revocation, and the offline replay commands.

For mixed market, sports, perpetual, user and price subscriptions see [WebSocket subscriptions](streams.md). It covers filters, acceptance, reconnects, dropped data and the indexed callback interface.

## HTTP controls

For TypeScript-style per-call options, scope `RetryingReads(ReadPolicy { ... })` around a call or page. Provide `DataTransport(env)` in the native adapter, `ReadDelay.Scoped` and an implementation of `RateUpdates` such as `RateUpdates.Ignore`. The basic `Public` and `Batches` adapters perform one attempt. Python has no equivalent per-call retry option on the public client. The [read policy fixtures](../fixtures/read_policy.json) compare the TypeScript client directly.

For authenticated CLOB reads, use `RetryingAccountReads(policy)` with `polymarket_native.AccountTransport`, `ReadDelay.Scoped`, `RateUpdates` and your signer. With a builder signer, use `RetryingBuilderReads(policy)`. Signatures are resolved once per call or page. The SDK permits retries for an explicit list of reads and the scoring POST. The two API key listing GETs are replayable. The balance refresh GET, credential exchange and unknown targets get one attempt. A create-or-derive exchange can still proceed from a rejected creation to a single derivation after HTTP 400. The simpler `SignedReads` and `BuilderSignedReads` adapters also make a single attempt. The account error path omits raw server messages to protect credentials.

- `ReadPolicy.retries` allows 0 through 5 retries, default 2. A network failure and an HTTP 429 share that budget. Retry delays start at 300 ms for transport failures and 1 s for a rate limit without a header. A 429 with a delay over 5 s returns immediately.
- `timeout_ms` is a fresh 30,000 ms per attempt by default. `.None` disables the SDK timeouts. A timeout ends the read. Cancelling its native task scope cancels HTTP and retry waits. Injected transports must interrupt their own in-flight work. See the [native cancellation tests](../native/quota_tests.blood). They exercise both pre-cancelled and in-flight reads with `std.tasks.scope_token().cancel()` and verify that the connection and response body are released.
- The unified client returns HTTP 408 and 5xx immediately. Set `retry_transient_status` to true to opt into retrying 408, 500, 502, 503 and 504 for eligible reads. The policy cannot wrap a signed command. Read-only batch POSTs have a closed route list.
- Inspect `Error.api_problem()` for status, code, message, response kind and exact retry delay. A valid Retry-After header takes precedence. Treat raw bodies as untrusted. Authenticated endpoints do not expose potentially sensitive response bodies through this API.

## Ranking markets

Use `MarketQuery` with `common.page.order = .Some("volume,liquidity")` and `common.page.ascending = .Some(false)` for the largest markets first. Gamma has both text and numeric columns. Blood follows the Python SDK and emits `volumeNum` and `liquidityNum` for these names. A read-only check on 2026-12-28 returned HTTP 200 for both numeric fields, lexicographic results for `volume` and HTTP 422 for the spec's `volume_num` and `liquidity_num` examples. Blood also accepts those two snake-case aliases. Set `raw_order = true` to send the literal order string like the TypeScript action. Event orders pass through unchanged.

For market lookups with `common.any_state = true`, Gamma accepts an identifier from any of the eight documented groups, including request IDs and on-chain event IDs. Each group can contain up to 100 values. The pinned TypeScript validation omits those two groups when testing for an identifier. Event lookups have no such requirement. The Python-specific `market_maker_addresses` filter is available on `MarketQuery`. Confirm that your service supports it before relying on server-side filtering.

The `gamma_queries` replay compares the actual HTTP targets and preserves the order of repeated values. Cases 3–7 cover missing identifiers, the two additional identifiers, numeric ranking and the maker filter. Blood rejects the unsupported slug options in cases 24 and 26 like Python. TypeScript drops them. For the clarification status and visibility filters and search normalization in cases 34, 37 and 38, Blood follows TypeScript. Python lacks those clarification filters, retains surrounding whitespace in queries and sends an empty status. All resumed cases consume the cursor returned by the first response and check that pagination stops on the last page.

### Discovery failure policy

The `gamma_failures` cases send null bodies and HTTP 422 through all 22 discovery operations on each public client. Only `find_profile` turns HTTP 404 into an absent profile. `public_profile` preserves the API error if preferred. Review the additional schema cases by one-based fixture number.

| Cases | Blood behavior and reference |
| --- | --- |
| 40, 43, 67, 68, 104 | Preserve unfamiliar version, resolution and instrument labels. Both clients reject several unknown enums. Like Python, only construct the instrument when the kind and index are both present. `book_asset` returns `None` for an unrecognized version. |
| 54, 55, 66 | Accept JSON numbers for prices and reject malformed decimals as Python does. Both SDKs accept a negative probability or a value above one. Blood enforces the price range. |
| 60, 63, 69, 70, 99 | Follow the TypeScript checks for flags, integer delays and hex identifiers and its treatment of an encoded null array. Python coerces several fields or leaves them as strings. |
| 76, 79, 84 | Follow the documented keyset envelope and TypeScript. Python also accepts a null cursor or an empty market object. |
| 91, 92 | Like Python, skip a categorical market in a list without decoding its unrelated binary trading fields. TypeScript validates the entire row first. |
| 118, 123, 134 | Reject a null comment cursor, a numeric parent comment ID and missing combo pending state as TypeScript does. Python accepts these payloads. |
| 121, 137 | Like Python, preserve unfamiliar comment reactions and parse exact numeric combo prices. TypeScript rejects the unrecognized reaction and requires strings for prices. |

## Reading the comparison results

[The difference table](differences.csv) records a decision for each differing output, by suite, one-based row and reference. `both` means both references differ from Blood. Their outputs can differ from one another. Each language contributes one difference, even if a single fixture triggers both.

```bash
scripts/differences
scripts/differences trading:90
scripts/differences --category identity --reference ts --json
```

The lookup is offline. To check for drift, run `scripts/ci --upstreams ../ts-sdk ../py-sdk`. This checks the actual comparison output against the table and refuses unexplained differences, obsolete decisions and duplicate row references. The `decisions` object in `build/comparisons.json` uses keys such as `trading:90:ts`. A named difference records a compatibility decision. It does not turn a differing output into an agreement.

For arithmetic beyond the client ledger, see [protected BUY sizing](account.md#size-a-buy-before-signing). The three-way grid covers every legal price. A separate set of fee boundary cases records where exact decimal thresholds differ from the two reference implementations.

### Trace a comparison row

```bash
scripts/lookup --fixture streams:11:ts --one --json
scripts/lookup --fixture gamma_queries:3 --one --json
scripts/lookup --fixture --json
```

The fixture index covers each output line in all 78 comparison suites. It works offline without compiling the SDK. A `SUITE:ROW` query uses **one-based output lines**. A suffix of `:ts` or `:py` matches only a reviewed difference. Omit the row to select a whole suite. Use `--one` to require a unique result and reject empty or ambiguous input before printing any JSON.

- `operations` lists the client or package entries this row exercises. Fifty rows check shared protocol behavior. These have an empty operation list, a Blood source file and a checked-in `expected` file. For example, line 11 of `streams` checks a nonnumeric best bid. The independent stream decoder rejects it.
- `references` lists the SDKs in the comparison. `decisions` contains the rationale for any differences. Passing the comparison does not imply that all references agreed.
- Pass `standalone_argv` to a subprocess in a trusted checkout. It runs the whole suite. For an optional prebuilt invocation, use `argv` if present. Append `reference_cursors` only to repeat a run using the corresponding locally generated reference cursors. See [replaying fixtures](../CONTRIBUTING.md#replay-a-fixture).
- The index describes the fixture set. Check `scripts/evidence --require-current` for a run against the current source.

### Verify the results

Run `scripts/ci --upstreams ../ts-sdk ../py-sdk` after the setup in [CONTRIBUTING.md](../CONTRIBUTING.md). The optional gate checks pinned revisions, executes both official clients or their bindings on the same fixtures, compares the Blood output and writes `build/comparisons.json`. The report links operation names to fixture rows and fingerprints the inputs and results. `scripts/evidence --require-current` rejects stale results. Use `scripts/parity --require-complete` to check that every operation has passed its scoped offline review. The inventory excludes external providers. Any differences listed below still apply.

Each comparison checks selected behavior. A row may exercise a binding, a public method, a wire payload or a protocol driver. Some controls exist in only one SDK. For example, Python exposes the unread count on the notifications page and TypeScript also has a dedicated method. Counts of fixtures, methods and instrumented functions measure different things.

### Use a parity report from an agent

```bash
scripts/parity --json
scripts/parity --require-complete --json
```

Check the exit status first. Each successful command writes one JSON object. In `inventory` mode, `inventory.declared` counts the states in [the method list](methods.csv) and `comparisons` is null, even if a previous build left a report. Pass `--upstreams TS PYTHON` to inspect actual method inventories at both pins. Only this option sets `inventory.upstreams_checked` to true.

In `offline_comparisons` mode the strict check also requires a current local comparison run and the verified state on every operation. A missing, changed or incomplete result gives a nonzero exit and empty stdout. It never falls back to inventory mode. Run the [local upstream check](../CONTRIBUTING.md#compare-against-upstream) first. Use `scripts/evidence --require-current --json` for just the comparison summary.

- `comparisons.rows` counts fixture rows across the replay suites. Nested model comparisons are counted separately in `model_fields`.
- `differing_rows` counts each affected suite and row once. `decisions` and `by_category` count one reviewed decision per reference. A single row can differ from both clients. Inspect `scripts/differences sports_stream:29 --json` for an example.
- Compare `input_sha256`, `compiler` and `upstreams` before reusing a result. The digest covers source and fixture inputs, including the comparison scripts. Keep `build/comparisons.json` locally for row links. The strict check does not place orders or test a funded account.

Read `comparisons.agreement` to distinguish method coverage from equality of the tested outputs. It partitions the fixture rows by which SDKs expose the behavior. A row matches a reference when the selected values produce the same line of output after projection. Single-reference rows contribute only to the group for that client.

The development run on the [pinned revisions](#reference-pins) matched every applicable reference on **2,606 of 2,947 rows**. The other 341 rows have [reviewed differences](differences.csv).

| Reference coverage | Rows | Matched both | Matched only TypeScript | Matched only Python | Matched none |
| --- | ---: | ---: | ---: | ---: | ---: |
| `shared` | 2,441 | 2,105 | 127 | 71 | 138 |
| `typescript_only` | 451 | — | 449 | — | 2 |
| `python_only` | 55 | — | — | 52 | 3 |

For `shared`, read `matched_both`, `matched_typescript_only`, `matched_python_only` and `matched_neither`. The single-reference groups have `matched` and `differed` counts. Each group has its own `rows` total. A shared row in `matched_neither` accounts for two decisions. The reference clients can also disagree with each other.

For example, `scripts/differences rfq_uncertain:1 --json` explains why an ambiguous acceptance stops after one attempt. `scripts/differences market_failures:77 --json` explains the check on negative book sizes. Read those decisions before assuming another SDK's retry or validation behavior.

To export a row-level index for an agent or spreadsheet, run the command below after the pinned comparisons finish.

```bash
scripts/evidence --require-current --csv > build/projections.csv
```

Each row identifies a suite and a one-based output line. Select `match`, `different` or `untested` independently in the `typescript` and `python` columns. Here `untested` means that the fixture only compares against the other reference. The operations include standalone helpers. A protocol fixture can have no method owner. The decision columns explain differences and `inspect` gives the exact [offline lookup](#trace-a-comparison-row). The export contains no response bodies. If the run is missing or stale, the command fails before emitting a header.

### Review specific differences

| Boundary | Observed behavior and decision |
| --- | --- |
| Marginal buy at `0.300000000000000001` | On the [depth fixture](../fixtures/depth.json), the first level covers exactly `0.3`. TypeScript accepts that level at `0.1` after binary rounding. Python and Blood reach the next level at `0.2`. Blood uses checked integer coefficients and fails on unrepresentable scales. |
| REST order books | [Cases 59–77](../fixtures/market_failures.json) check arrays, timestamps, identifiers, tick rules and decimal strings. The supported tick set follows TypeScript. Python accepts `0.02`. Blood supports Python's legacy `token_id` alias. In cases 66, 67, 76, 85, 90 and 99 it rejects conflicting or unrequested identities to avoid attaching a quote to the wrong instrument. |
| CLOB monetary data | TypeScript tags arbitrary decimal strings. Blood rejects invalid prices (70, 82, 86, 101), negative size (77), and values outside the prediction price range (88, 92). Python accepts the latter three numeric values. Case 108 reports an out-of-tick-range estimate as a schema error in Blood and Python and an invariant violation in TypeScript. |
| New CLOB sides | Both pinned clients reject unfamiliar side names in cases 81, 84 and 98. Blood keeps these strings in `TradeSide.Unknown` and `Prices.other` for inspection. No unknown side maps to a buy or sell. |
| Activity variants | [The activity replay](../fixtures/activity.json) includes all 18 known kinds and an unknown kind. In case 30 Blood and TypeScript require CLOB merge metadata that Python permits the server to omit. In case 33 Blood and Python reject non-numeric USDC. In case 34 Blood preserves a new string side as `TradeSide.Unknown`. Known tip directions remain invalid on trades. |
| [Public perpetuals failures](../fixtures/perps_failures.json) | Blood checks that the book instrument and builder address match the request, uses unsigned millisecond timestamps and refuses inverted windows before making a request. Both clients accept mismatched identities and a negative book timestamp, and send the inverted window. A further 13 malformed responses pass through Python, including coerced numeric prices, a malformed trade hash and missing or wrongly typed snapshot fields. The TypeScript and Blood decoders reject these. |
| [Proxy credentials](../fixtures/owner_keys.json) | With a disabled builder, Python also requests approvals before rejecting the selection. With an empty shared secret, Python attempts a registry read. TypeScript and Blood stop before that request. Private key matching in Blood uses the host keyring. |
| [Order placement and exits](../fixtures/session_orders.json) | Blood checks batch sizes, echoed client IDs, entry order and instrument IDs. Both SDKs can accept mismatches and surplus results. An omitted attached take-profit acknowledgement raises an invariant error in TypeScript and an index error in Python. Blood treats it as a schema failure. Only TypeScript accepts a completely empty batch response. |
| [Cancellation results](../fixtures/session_cancel.json) | Blood and Python reject mismatched IDs, including out-of-order batches. TypeScript accepts a matching count. When a caller signals cancellation between attempts, TypeScript and Blood keep the last replies. Python task cancellation raises `CancelledError`. A failed retry exposes the original indexes and previous outcomes on all three. |
| [Margin and leverage](../fixtures/session_risk.json) | Blood verifies the returned instrument even for a single change. Both references accept a different instrument on that path. Blood follows TypeScript on strict booleans, positive leverage and a fallback for an omitted per-item error. Blood uses the Python u32 bound on batch leverage receipts to match the request contract. |
| [Private event payloads](../fixtures/session_events.json) | Blood and Python retain a supplied trade hash on a fill update. The TypeScript session omits it. Python exposes typed session actions plus an iterator. Its internal signed request path cross-checks the expiry on the TypeScript generic command. |
| [Private session lifecycle](../fixtures/session_lifecycle.json) | With an empty authentication or subscription acknowledgement array, the TypeScript session becomes ready. Python and Blood require a positive response. A top-level array of private events is delivered in order by Python and Blood. TypeScript ignores that batch. The consumer keeps strict decoding for an individual message and counts malformed live updates separately from overflow. |
| Invalid perpetuals BBO | The TypeScript binding retains the string `invalid`. Python and Blood reject the malformed price. |
| [CLOB cursor bounds](../benchmarks/README.md#compare-decoded-market-events) | A sequence value above 9,007,199,254,740,991 cannot establish continuity in Blood or TypeScript. Python accepts larger integers. In Blood a change without a usable cursor invalidates previously sequenced depth. |
| Legacy CLOB book hash | Python keeps a nonempty invalid hash. TypeScript and Blood ignore it. Only a valid epoch and sequence establish continuity. |
| User feed prices | TypeScript accepts a malformed maker or trade price as text. Python and Blood discard the affected event and count it as dropped. Valid siblings still reach the caller. |
| User feed timestamps | The specification says milliseconds, and the raw examples use ten-digit Unix seconds. Blood and Python convert those seconds to milliseconds. TypeScript preserves the smaller integer. Trade match times retain microseconds. |
| Evolving user records | Blood and Python keep new order status strings and accept the deprecated `token_id` alias. TypeScript discards those events. Blood retains cancellation reasons and exposes unrecognized states through `UserOrderStatus.Unknown`. |
| Sports result times | Blood and Python fall back from an empty `finishedTimestamp` to `finished_timestamp` and reject invalid dates. TypeScript treats the empty field as missing without falling back and passes through invalid date-like text. |
| Sports field types | Python coerces a textual game ID or live flag. Blood and TypeScript require a number and a boolean. |
| Partial sports updates | Both clients discard updates missing expanded game fields. The AsyncAPI requires only `slug`. Blood emits `RealtimeEvent.SportsPatch`, preserving optional fields and the server's last update time. |
| Slugless sports scores | The public feed on 2026-12-28 sent tennis and cricket scores identified by `gameId` or `metadataGameId` without a slug or a complete game. Both pinned clients discarded them. Blood preserves [typed scores and live state](streams.md#read-sports-updates) without fabricating a slug or status. |
| Mixed subscriptions | The TypeScript client accepts an empty list and returns an inert handle. Python and Blood reject it before opening sockets. The official clients may retain idle Polybolt sockets until client close. A Blood pool releases a socket when the last watch leaves. [Shared subscription fixtures](../fixtures/mixed_feeds.json) compare socket reuse, wire changes, price acceptance and continued delivery to the second reader after the first closes. |
| Polybolt prices | TypeScript accepts a nonnumeric `full_accuracy_value` or `"NaN"` in the approximate field. Blood and Python reject the message. Blood keeps an unrecognized textual equity state as `EquityStatus.Other` so clients can decide whether to act on it. Both references discard that message. |
| Polybolt provider selection | Both pinned clients allow omitting a provider. The current service rejects that request with status 4011. Blood requires a provider on every price subscription, and a separate key ID for Chainlink. Both TWAP channels are served only by Chainlink. Provider confirmation and event source stay independent. |
| Multiple price filters on a channel | TypeScript rejects the entire pending batch when a rejection omits the symbol and multiple filters share that channel. Blood and Python use the request order within each channel. They report one failed filter and preserve unrelated subscriptions. Request-wide failures still end the batch. |
| Missing `fenced` in a revocation response | Python rejects the incomplete response. TypeScript and Blood follow the SDK section of the [session key guide](https://docs.polymarket.com/trading/session-keys.md) and wait for the signer to leave the active registry. For the raw API’s additional chain confirmation, pass the handle from `revoke_session_key_tracked` to `wait_for_relay`. |
| Deployment parameters | `/deployed` defaults to `SAFE`. TypeScript and Blood supply `type=WALLET` for deposit wallets only. Python also sends `SAFE` or `PROXY`. The relayer spec lists `SAFE` and `WALLET`. Offline checks cover all three wallet types, and live proxy support is unverified. |
| Proxy relay parameters | Blood follows Python and the relayer OpenAPI for the proxy nonce and relay address at `/relay-payload`. TypeScript obtains the same fields through `/v1/account/transactions/params`. Deposit wallets and Safe use the latter route in both SDKs. |
| Authentication teardown | Both clients clear local access after a failed key deletion. Blood reports HTTP 401 and 404 like TypeScript. Python treats them as completed revocations. Independently managed socket sessions still need closing. |
| Builder key timestamps | The TypeScript binding can pass an invalid calendar string through. Python and Blood reject it. Blood supports milliseconds and calendar strings up to nanosecond precision. |
| Builder signing for CLOB reads | Python applies builder keys to gasless and RFQ requests. TypeScript also signs CLOB calls. Opt in with `BuilderDataTransport` and `BuilderSignedReads`. The five public CLOB POST batches pass bare names (for example `midpoints`) to the builder signer in TypeScript. The wire URL still uses `/midpoints`. Blood follows that convention only there. Account, RFQ and relayer signatures use paths starting with `/`. |
| Allowance recovery | In [allowance](../fixtures/allowance.json) cases 2 and 14 a missing refresh endpoint returns HTTP 404. TypeScript and Blood skip the follow-up balance read and retry the same signed order once. Python reads the balance again first. Approval requires the explicitly chosen `AllowanceRecovery.Approve` layer. |
| Order size floors | [trading](../fixtures/trading.json) cases 90 and 91 supply `0.009` shares. TypeScript and Python sign zero maker and taker amounts. Blood refuses the order before signing. Protected market sizing allows a single tick refresh. All three refuse a protected buy rounded to zero after fees. |
| Portable orders | [order_records](../fixtures/order_records.json) case 3 posts a hex position ID through all three clients. Python’s separate typed-data builder fails its decimal conversion. Case 14 follows TypeScript's `insufficient_balance_or_allowance` spelling. Cases 19, 21, 24 and 35 follow TypeScript on boolean success, transaction hashes and safe salt limits. Case 20 rejects an invalid decimal as Python does. Cases 30–31 require exactly one result per input even though both references accept a length mismatch. |
| Settlement | [settlement](../fixtures/settlement.json) case 10 returns confirmed hashes in order of observation as in TypeScript. Python uses snapshot order. Cases 14–16 and 19 follow TypeScript for a zero timeout or invalid confirmed hash. Python can return an absent or malformed hash. In case 20 Blood keeps a new nonterminal status pending until confirmation. Both references reject the unknown status. |
| Cancellations | In [cancellations](../fixtures/cancellations.json) cases 9 and 21, only TypeScript submits empty IDs. Case 10 follows TypeScript by requiring the rejection map. Python defaults it to an empty dictionary. |
| [Quoter size limit](../fixtures/rfq_ws.json) | Blood and TypeScript reject the explicit size in case 28, which exceeds the safe integer bound by one base unit. Python accepts it. Cases 33–34 cover the exact upper bound and a two-unit order. |
| [Unknown RFQ acceptance outcomes](rfq.md#reconcile-an-unknown-outcome) | In 12 malformed HTTP successes, both references retry once. Blood stops after one attempt on an explicit unknown outcome. Reconcile the original RFQ before considering a replacement. |
| [Requester outcomes](../fixtures/rfq_requests.json) | In case 46, both reference clients decorate the gateway's expiry message with HTTP details. Blood keeps the gateway message as received. Case 59 returns an inspectable unknown RFQ state where Python and TypeScript reject the response. A new state cannot be mistaken for a fill. Cases 71 and 72 retain both E6 errors in Python and Blood. The TypeScript requester returns `REQUEST_FAILED` even though its bindings define both codes. |
| [Plan validation](../fixtures/wallet_plans.json) | Cases 27–28 reject a malformed router address and source transaction hash with TypeScript. Python accepts those values. Cases 34 and 37 reject a wallet mismatch as a schema error during planning. Both reference clients report an input error only at execution. The mismatched plan never reaches a signer. |
| [Direct wallet calls](../fixtures/wallet_calls.json) | Cases 15, 19, 23 and 25 reject 501 ASCII characters as TypeScript does. Python accepts that label on a direct EOA. All three accept 250 supplementary characters. The [metadata boundary](../fixtures/gasless_metadata.json) also tests 500 and 501 code points in the relayer path. |
| [Balances and builder fees](../fixtures/account_limits.json) | Cases 40–42 enforce canonical unsigned asset IDs, nonnegative base units and Ethereum spender addresses. Python accepts a leading-zero ID, a negative balance and a short spender label. |
| Orders, trades and notifications | [account_queries](../fixtures/account_queries.json) cases 9, 21, 37 and 66 reject empty identifiers as Python does. Cases 13, 22 and 41 accept a legacy asset alias or absent expiry with Python. Cases 11, 19 and 39 reject conflicting identities accepted by both references. Case 42 keeps an unfamiliar trade status for inspection. Cases 57–58 skip unknown notification types and 60 rejects a string ID as TypeScript does. Case 67 refuses an embedded comma that the other clients send as two keys. |
| Rewards and scoring | In [reward_queries](../fixtures/reward_queries.json), cases 8, 13 and 26 reject an empty order ID, empty score list and impossible earnings date as Python does. TypeScript submits all three. Case 14 rejects an unrelated order ID accepted by the two references. Case 19 follows TypeScript by rejecting an invalid condition key. In case 24, only TypeScript and Blood expose a total-earnings cursor. Python reports `unsupported`. |
| Combo sync | In [portfolio_queries](../fixtures/portfolio_queries.json), case 26 passes a watermark one second beyond the end of 9999. TypeScript sends the query. Python and Blood reject it locally. Case 4 classifies the TypeScript builder-code `TypeError` as invalid input alongside Python and Blood. |
| Data v2 time windows | In [data_queries](../fixtures/data_queries.json), case 4 rejects an inverted trade window in TypeScript and Blood. Python sends the range. Case 54 rejects a history start in the future in Python and Blood. TypeScript sends the query. A missing end means the current time, so a future start would invert the window. Case 65 covers the wallet P&L alias `all`. Data v2 documents it alongside `max`. Python and Blood send it unchanged. TypeScript rejects the alias. |
| Price history spellings | Case 55 sends only a token ID and `as_of` in Blood and TypeScript. Python adds a default limit. Case 59 uses `all` for the whole market life. The [API](https://docs.polymarket.com/api-reference/markets/get-a-tokens-price-history.md) and Python support both `all` and `max`. TypeScript accepts `max` alone. |
| Data v2 conditions | The API accepts `condition`, `condition_id` and `conditionId`. Blood emits `condition`. Comparison normalizes the documented aliases and query order while retaining every value. |
| Resolution state | A proposal or reproposal of `69` means unset. The decoder preserves absence and converts actual payouts into six-decimal units. |

## Reference pins

| Project | Revision | Used for |
| --- | --- | --- |
| [TypeScript](https://github.com/Polymarket/ts-sdk/tree/4e6c363532876956054865efe5648f4b5e4e2f93) | `4e6c363532876956054865efe5648f4b5e4e2f93` | Unified client, decorators, bindings, fixtures |
| [Python](https://github.com/Polymarket/py-sdk/tree/8d7f6a75524375a5fcbf08cea9d137c0d262021a) | `8d7f6a75524375a5fcbf08cea9d137c0d262021a` | Precision, validation, serialized requests, pagination |
| [Rust](https://github.com/Polymarket/rs-clob-client-v2/tree/2a608dbbc5884be7076e2b33635318ceec2c5975) | `2a608dbbc5884be7076e2b33635318ceec2c5975` | Domain types, capability separation, CLOB cross-checks |
| [Blood v0.0.30](https://github.com/anomalyco/blood/tree/c28f09053cb2fdabfd3bd6ee6aa8222ad3614309) | `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309` | Compiler, standard library and first-party packages |
| [Blood skill](https://github.com/anomalyco/blood/blob/c28f09053cb2fdabfd3bd6ee6aa8222ad3614309/skills/blood/SKILL.md) | `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309` | Authoring guide |

The experimental tick-table helpers use two additional draft references from 2026-12-29.
[TypeScript #580 at `b216af1b15851f153135e3e0573a5bb3abab5856`](https://github.com/Polymarket/ts-sdk/blob/b216af1b15851f153135e3e0573a5bb3abab5856/packages/client/src/tick-table.test.ts) and
[Python #477 at `778fd27a2f74f45de39765855ef3a761f9095c8a`](https://github.com/Polymarket/py-sdk/blob/778fd27a2f74f45de39765855ef3a761f9095c8a/tests/unit/test_tick_table.py)
supply the 38 price vectors and 16 invalid tables in [tick_grid.json](../fixtures/tick_grid.json).
These MIT-licensed examples carry the [Polymarket notice](../THIRD_PARTY_NOTICES).
[Compare the drafts separately](../CONTRIBUTING.md#check-the-tick-table-drafts). Draft checks do not count toward stable parity.

Official API documentation takes precedence on wire behavior. The [migration guide](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk) explains the change from legacy clients. For example, discovery uses Gamma keyset pagination and history uses the Data v2 envelope. Market WebSocket book ordering uses the per-asset cursor.

The following mutable pages were first read on 2026-12-27 unless a different date is shown. SHA-256 identifies the exact responses used. On 2026-12-30 we rechecked all 27 references below. Only the PolyBolt schema changed. It adds optional [measurement times](streams.md#read-a-polybolt-price-timestamp) without changing the protocol version. The three new price comparisons check the common fields against both SDKs and check the vendor times separately in Blood. On 2027-01-01 the digests of all 27 documents still matched. The three official SDK default branches also matched the revisions above.

| Page | SHA-256 |
| --- | --- |
| [Venue fees](https://docs.polymarket.com/trading/fees.md) (2026-12-28) | `8809c9e53bbdb04976262ffb8bcab24696b07826860aa45dd6403c96a9ea701e` |
| [Market details](https://docs.polymarket.com/market-data/market-details.md) (2026-12-28) | `cea612c85737d5c683d1d922bf7401aa952cae64ea669db26b689cba0c495cff` |
| [Prediction APIs](https://docs.polymarket.com/_llms/en/api-reference/predictions.txt) | `8b497131ae1cb2b08530d6743d8d234bef47d92ecda6e0bc04bc2e08628465a0` |
| [Migration](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk.md) | `06e4524b3f513d72d5114663ca9be790671fc35fa6f1dd259a82db570d6626de` |
| [Market stream](https://docs.polymarket.com/api-reference/wss/market.md) | `42082cc882c3a5882510a0c58bf594df56222330e9751386677eec97cb92fe8f` |
| [User WebSocket](https://docs.polymarket.com/api-reference/wss/user.md) | `7406c0870be926e3829e4a62f7075287112236dae4a7f35d582d9c8fa81e263a` |
| [Sports WebSocket](https://docs.polymarket.com/api-reference/wss/sports.md) (2026-12-28) | `09fefab7d31bc4f233c937b0998917981c7b5d7c78bae6e7d95b0bfcca83a537` |
| [Real-time data](https://docs.polymarket.com/market-data/realtime-data.md) | `e853a816fe5200f61d1c4cd3a373fee7a1c5afc7cd7fdf687e962ecde2a6b97e` |
| [Polybolt overview and limits](https://docs.polymarket.com/api-reference/live-data/overview.md) | `78eb6d248f392fe68d80f13de49f300c4d41116b640bd1d02a0687d1372d59df` |
| [Polybolt AsyncAPI 2.0.0](https://ws-live-v2.polymarket.com/asyncapi.json) (2026-12-30) | `e45b1d9dfeea10735042bfc598348a6961af8a74fc900799d03526d6aecde592` |
| [Real-time order updates](https://docs.polymarket.com/trading/realtime-order-updates.md) | `739ad847851deccb6fb9f022dbc104aad4b786db94fe16fd64d443c37ae69f40` |
| [Session keys](https://docs.polymarket.com/trading/session-keys.md) | `9662d9893b40f3c16eb6740ebd7ae72fce6d61595658e88bba2b24c753049d6a` |
| [Combos for builders](https://docs.polymarket.com/trading/combos/builders.md) | `6650646bbf644a24307c508f81457b9d9c8fef742c8ad328c75efe536c15cb70` |
| [Relayer OpenAPI](https://docs.polymarket.com/api-spec/relayer-openapi.yaml) | `bc166abe718228203d6d479af36eae5901d77f807a1e73444fc380ee5ae385a8` |
| [Matching engine](https://docs.polymarket.com/trading/matching-engine.md) | `72f5449339d078e30199caa91808ccc89b87a0be96e876f0357d36174133b0c2` |
| [Order book](https://docs.polymarket.com/api-reference/market-data/get-order-book.md) | `32b3ed6299f4147178367fb687e83d0d34a54248b19662e6310a3201f91897fa` |
| [Price history](https://docs.polymarket.com/api-reference/markets/get-a-tokens-price-history.md) | `a23112a6e07f987bd4dd265cb806d12effe3d898c19f3b83a8a260110328a4b1` |
| [Gamma OpenAPI](https://docs.polymarket.com/api-spec/gamma-openapi.yaml) | `c4effb587b47f7c34ed63c7433e586289bddd5afd4999fc59831eba50be65680` |
| [Market pagination](https://docs.polymarket.com/api-reference/markets/list-markets-keyset-pagination.md) | `c45e7c2a744fb96842583231540eabc224083748262f04f69bdc3f48eee38b6d` |
| [Data API v2 OpenAPI](https://data-api.polymarket.com/v2/openapi.json) | `e904923f771956bc8e8e8c688279f999d1d7b7ffee04acdeb47e5f81faaf4c01` |

Additional perpetuals references retrieved on 2026-12-28

| Source | SHA-256 |
| --- | --- |
| [Perps account management](https://docs.polymarket.com/perps/account-management.md) | `605b2d515da1de6ee2c202db6f01cd32c83d822bc23e72d76d07252c910a13d8` |
| [Perps authenticated sessions](https://docs.polymarket.com/perps/authenticated-sessions.md) | `1c9948f4377af50a2c2613edc8f00e36053761aeab8c591ddd951040d2a71b49` |
| [Perps builder codes](https://docs.polymarket.com/perps/builder-codes.md) | `b5dd964866c782bef6a54e8c72820a3e4a90b27f2b85caa02bb912826e156cfd` |
| [Perps market data](https://docs.polymarket.com/perps/market-data.md) | `9839e5e7722dbc692163ce51e8f7cfbcc632d65a59b3cba687a2dbe776ec2fce` |
| [Perps notifications](https://docs.polymarket.com/perps/notifications.md) | `ecfa4d9aa84c28303a8dba3d574e8a6d38bcb0df319696fdfd1ff2bcc30f04e4` |
| [Perps realtime updates](https://docs.polymarket.com/perps/realtime-updates.md) | `4bffb2c028ea1efde0c655017dca482162839c29394c4807fec4d7dcd72dfe42` |
| [Perps trading](https://docs.polymarket.com/perps/trading.md) | `60012a1917e0f18056ee8decef27026822824ad20d4b53cbaea8500b40d91de3` |

Scheduled openings were checked on 2027-01-01. The Perps changelog and error reference describe `opens_at`. The HTTP schema at this revision documents the exchange clock and UI display time but omits `opens_at`. The field remains optional in Blood.

| Source | SHA-256 |
| --- | --- |
| [Perps changelog](https://docs.polymarket.com/changelog/perps.md) | `50077b0a233b5e28662ca97e085a3976e5165ff32d5650ca119dcd4151a4b6ca` |
| [Perps errors](https://docs.polymarket.com/perps/errors.md) | `4ce323922494fba93c5afc4310d1b4429c01b0b5b78c6ec7418f938e48bf7919` |
| [Perps OpenAPI](https://docs.polymarket.com/api-spec/perps-openapi.json) | `f6f889cbeacc1e33b0023d9c8ea42cab2ffa4a51350d0c721ea01689791673bc` |
