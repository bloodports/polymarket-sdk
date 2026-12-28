# Moving from the Python unified SDK

Start with the call you already use. The [operation lookup](../scripts/lookup) takes a Python method, TypeScript spelling or Blood name. A [second index](python-exports.csv) covers the classes, errors, constants, aliases and helpers exported by `from polymarket import …`.

```bash
scripts/lookup get_order_book --context
scripts/parameters get_order_book --json
scripts/lookup --python-export OrderBook --one --json
scripts/fields --python OrderBook --json
scripts/lookup --symbol polymarket.Book --source --one
```

The first query resolves the public function and its direct model and service dependencies. The second shows both original Python parameter spellings. Use a single checked `AssetId` for `asset_id` or the legacy `token_id`. The third query returns a migration record. Pass each qualified `blood[].name` into `--symbol` to see its declaration.

## Read the migration record

The [pinned Python package](parity.md) declares 355 names in `__all__`. `scripts/lookup --check --upstreams ../ts-sdk ../py-sdk` checks each name and originating import against the pinned source AST and resolves the Blood targets through the compiler. This verifies the links. The [comparison suites](parity.md#reading-the-comparison-results) check behavior separately.

| Form | How to use the result |
| --- | --- |
| `type` | Read the target declarations together. Preserve opaque IDs as strings, the declared clock units and exact numbers. Constructors may reject invalid combinations. |
| `variant` | Match an enum, including variants within a record. Check unknown values before deciding whether to continue. |
| `member` | Extract a field from its containing model. A member can be optional, redacted or grouped with other fields. |
| `method` | Follow the named method or sequence of operations. Read the note and required providers first. |
| `provider` | Supply the host capability in a scope. Never pass a private key through a model field. |
| `alias` | Migrate the deprecated spelling to the current Blood operation. |
| `constant`, `package` | Construct the production environment or inspect the SDK manifest. The compiler and library versions are independent. |

## Trace a Python field

```bash
scripts/fields --python OrderBook condition_id
scripts/fields --python SignedOrder timestamp
scripts/fields --python ComboQuoteResult rfq_id --json
scripts/fields --python PerpsCredentials private_key
```

The [model inventory](python-models.json) covers **1,659 fields and properties on 209 records** exported from the Python package root. The upstream check reads the Pydantic models, dataclasses, typed dictionaries and production configuration in the pinned environment. It includes public properties such as the deprecated `OrderBook.token_id`. Union aliases and other root names still have [migration records](python-exports.csv). For nested fields in an action, also check `scripts/fields GROUP/METHOD`.

An agent can take `fields_argv` from `scripts/lookup --python-export NAME --one --json` and run the argument vector directly in the checkout. A null value means that name has no record in this inventory. Each result names the original `source` and one or more `targets`. Read all targets before choosing a variant.

| Target form | How to use it |
| --- | --- |
| `field` | Read a public member or match an enum variant. For `ComboQuoteResult.rfq_id`, match `QuoteResult.Ready` or `QuoteResult.Unavailable` first. |
| `call` | A path starting with `@` names an input or a return value. For example, `@SignedOrder.record.result.timestamp_ms` means `order.record().timestamp_ms`. Check the signature for required effects. |
| `service` | Supply a provider, such as a proxy keyring and typed signer. The SDK keeps private keys outside its record types. |
| `constant` | The type or page contract fixes the value. Accepted chase and TWAP receipts always mean `ok`. Builder earnings pages have no total count or pagination depth cap. |

`Page.total_count` is optional. For market earnings Blood preserves a supplied nonnegative integer through the maximum unsigned 64-bit value. TypeScript drops it. Python permits a signed integer of arbitrary size. Use `page.has_more()` to decide whether to continue, even on an empty page. Search results and offset-limited comments expose their own `has_more` and `limit_reached` flags.

For perpetuals builder earnings, follow only `page.next`. Python exposes the original cursor even on a final page. Blood retains it separately in `page.reported_cursor` and follows TypeScript's continuation rule. An explicit JSON null cursor is invalid under the TypeScript schema. A missing cursor is valid for a final page.

The field check verifies names and public paths. It cannot establish runtime conversions, nullability or all legal inputs. Consult the [comparison results](parity.md#reading-the-comparison-results) and test the public call with representative data.

## Check for misleading names

| Python | Blood | Meaning |
| --- | --- | --- |
| `ComboStatus` | `ComboAvailability` | Whether a listing is enabled. |
| `ComboPositionStatus` | `ComboStatus` | Whether a position is open, redeemable, partial or resolved. |
| `RfqStatus` | `RfqState` | The state tag. Keep unknown values. |
| `RfqStatusResult` | `polymarket.RfqStatus` | The complete response with identifiers and an optional problem. |
| `OrderHeartbeat` | `send_order_heartbeat` | The returned ID becomes the next input. The WebSocket transport heartbeat is independent. |
| `MarketOrderType` | `Fill` | Use `Full` for FOK and `Partial` for FAK. |
| `PerpsCancelRetryOptions` | `PerpsCancelOptions` | Convert elapsed seconds to checked milliseconds. On interruption inspect the report and pending indexes. |

## Normalize identifiers for the operation

The [68 fixture rows](../fixtures/condition_ids.json) exercise the four Python root helpers, the corresponding TypeScript bindings and direction-specific validators. Each column holds the expected output or null for a rejection. The [consumer test](../examples/discover/condition_ids_tests.blood) reads the same inputs through public Blood methods.

- `to_condition_id` and the deprecated `to_ctf_condition_id` map to `ConditionId.parse`. They preserve the original spelling of a valid 31-byte or 32-byte identifier.
- `to_market_condition_id` maps to `ConditionId.parse(value)?.canonical_market()?`. This lowercases a 32-byte ID. It pads a supported 31-byte binary, negative-risk or directional market with a zero outcome byte. Keep the original value for feeds.
- `to_combo_condition_id` maps to `ComboId.parse`. It accepts a structural combo ID or the corresponding 32-byte form ending in `00` or `01`. It returns the lowercase 31-byte key.
- `ConditionId.directional()` verifies the directional descriptor, bucket count and reserved bits. The generic market formatter accepts any valid 32-byte condition, so use the appropriate domain parser when the module matters.

## Choose a lifetime

Python's synchronous and asynchronous clients share the same Blood operations. Run them under the appropriate [providers](clients.md) and task scope. Advance a [paginator](checkpoints.md) explicitly and check the end state of a bounded collection. Use [Arrow IPC](frames.md) to move a result into a notebook. Keep [stream handles](streams.md) inside the scope that owns their workers.

Keep private protocols offline in development. Inspect [account errors](account.md) and [uncertain command outcomes](values.md) before choosing a recovery action. A transport failure can leave a command's result unknown.
