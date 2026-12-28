# Protocol values

Use this index for a rejection, a close code, a query parameter or an SDK migration. Run from a checkout with the pinned compiler. These lookups are offline.

```bash
scripts/lookup --values REGISTRY_PENDING --one --json
scripts/lookup --values 1000 --exact
scripts/lookup --values PRICE_E6_NOT_POSITIVE --exact --json
scripts/lookup --values GatewayCode.SubmissionOutcomeUnknown --exact
scripts/lookup --values PerpsOrderStatus --exact --json
scripts/lookup --symbol PerpsOrder.state --source
```

Search by upstream name, wire value or Blood variant. The JSON array returns one row per upstream member. The `origin` field distinguishes JavaScript runtime values (`runtime`) from enums exported only as types (`declaration`). The latter still carry real protocol values. For example, `AuthorizationStatus.RegistryPending` encodes `REGISTRY_PENDING`. It preserves the wire type, so a numeric close code stays numeric. For code generation, check the array length, `note`, `variants` and the encoder signature. A member can map to a payload-bearing variant or several variants. A `null` parser means the type has no public `.parse` method. Inspect the owning model and its decoding operation.

A known value in the index does **not** make it a valid request. For example, `RfqSide.No` is exported, but RFQ legs require YES. Several position updates map to `PerpsNotice.Changed`. Their payloads distinguish the changes. Query filters, read models and session events can also share the same spelling with different sets of valid values.

## Decisions after errors

| Input | Read | Next action |
| --- | --- | --- |
| `submission_outcome_unknown`, `cancel_outcome_unknown`, `rfq_outcome_unknown` | `Error.CommandUncertain`, `Error.gateway_code()`, `GatewayCode.outcome_unknown()` | Stop automatic replay. Reconcile open orders, fills or RFQ state using a separately authorized read. An allowance message or retry delay cannot establish whether the write took effect. |
| Unrecognized public gateway code | `ApiProblem.code` and `.gateway_code()` | Keep the raw code on the public problem. A missing typed match conveys no retry or authorization decision. Keep private responses out of logs. |
| `PRICE_E6_NOT_POSITIVE` or `SIZE_E6_NOT_POSITIVE` | `Error.rfq_code()` | Inspect the [RFQ](rfq.md) price and size units. These are distinct from a generic request failure. |
| WebSocket close | `SocketCloseCode.parse(code)` | Consult [stream recovery](streams.md). A normal close still interrupts delivery. Discard stale depth before consuming new deltas. |

Absence of an explicit uncertainty code is no guarantee of failure. A transport interruption after a send can also require reconciliation.

## How to reproduce the checks

The [pinned export inventory](typescript-exports.json) has 82 distinct public value exports across the root and actions entry points. The compiled TypeScript modules and matching Python representations are checked by [wire_values.mjs](../scripts/wire_values.mjs) and [wire_values.py](../scripts/wire_values.py) during `scripts/ci --upstreams ../ts-sdk ../py-sdk`. These checks are separate from the [per-operation comparison ledger](parity.md#reading-the-comparison-results).

| What is checked | Native consumer evidence |
| --- | --- |
| [506 constants](../fixtures/values.json) in [80 families](values.csv), including reverse lookups for numeric TypeScript enums | [Typed values and wire encoders](../examples/discover/value_tests.blood). `scripts/lookup --check` also resolves every member to a declared variant, encoder and test. |
| [53 more constants](../fixtures/type-values.json) in 13 type-only enums | [Consumer tests](../examples/discover/value_tests.blood) compare each named member. The TypeScript compiler reads all 559 constants across 93 enums, including the 80 runtime families above. |
| [45 production settings](../fixtures/production.json) including origins, chain, contracts and polling defaults. Python has no predictions endpoint. | [Environment and deployment checks](../examples/discover/environment_tests.blood) |
| [13 metadata cases](../fixtures/gasless_metadata.json) against `GaslessTransactionMetadataSchema` and Python's gasless preparation with a mocked submission boundary | [Unicode fixtures and property test](../examples/discover/gasless_metadata_tests.blood). The pinned Zod 4.6.7 and Python count Unicode code points. The limit is 500. Combining marks count separately. |

For type-only exports, Python matches 50 members through 11 finite sets. This includes normalizing the REST trade status prefix. Its approval parser accepts both token standards. Its reaction parser accepts the known heart value and allows other text.

For runtime exports, Python contributes 443 shared values in 77 comparable families. The comparison handles string wallet names and numeric signature tags explicitly. It does not infer a finite Python enum for `GatewayKnownErrorCode`, `PerpsInstrumentType` or `WebSocketKnownCloseCode`. Five family differences are checked on every run.

| Family | Compatibility decision |
| --- | --- |
| `OrderResponseErrorCode` | Blood emits TypeScript's `insufficient_balance_or_allowance` for `.BalanceOrAllowance`. Python calls it `not_enough_balance`. |
| `PriceHistoryInterval` | Blood accepts the additional Python `all` via `Interval.All`. Keep it distinct from `.Max`. |
| `UserPnlInterval` | The [Data v2](market-data.md) query supports Python's additional `all` via `PnlInterval.All`. |
| `RfqSide` | TypeScript exports NO in addition to YES. Python and the TypeScript input schema only permit YES on a leg. Blood enforces the request constraint. |
| `TradingRestriction` | Blood recognizes Python's additional `cancel_only`. The client must not assume new orders are allowed. |

The searchable inventory uses the pinned TypeScript members. For additional Blood cases and unknown-value storage, use `scripts/lookup --symbol TYPE --source`. See [compatibility](parity.md) for scope, pins and operation-level exceptions.
