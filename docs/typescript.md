# Moving from the unified TypeScript client

Start with the exact import or client method. The offline index understands the package root and its subpaths. It uses `#` between the module and the named export.

```bash
scripts/lookup --ts-type '@polymarket/client/actions#FetchOrderBookRequest' --one --json
scripts/lookup data/fetchOrderBook --context
scripts/fields data/fetchOrderBook --json
scripts/lookup --symbol polymarket.Book --source --one --json
```

The request record points to `data/fetchOrderBook`. Blood takes a checked `AssetId` directly and returns a `Book`. Use the signature from the second command to identify the required `Http` provider. Use the field map for paths in the request and response. The final command gives the definition of the book, its source location and the methods that read it.

## Resolve imports before translating code

- `--ts-type MarketEvent --exact` returns **two** records. The package root exports the Gamma summary used inside a market. The actions subpath exports a live CLOB message. With `--one`, ambiguity exits nonzero and leaves stdout empty.
- `--ts-type ./MarketEvent --one` resolves to `EventSummary`. Use `--ts-type ./actions/MarketEvent --one` for `MarketEvent`. The latter carries a tagged `Update`. Follow the [stream lifecycle](streams.md) before applying it to a local book.
- `BuilderApiKeyCreds` is declared separately at the root and on `./node`. Both use redacted `Credentials`. The Node entry links to the builder provider. Keep all builder secrets outside fixtures and logs.
- Shared declarations collapse into a single record. Each element in `exports` preserves its own import path, declaration kind and the upstream `experimental` and `deprecated` annotations. An unmarked declaration may still belong to an experimental workflow. All Blood packages here are pre-alpha.

## Use the record

| Field | Next step |
| --- | --- |
| `typescript`, `name` | Read the exported name and the lookup key that resolves it uniquely. |
| `blood[]` | Resolve each qualified `name` with `--symbol --source --one`. Keep IDs opaque and money exact. Inspect the error and provider signatures. |
| `operations[]` | Look up each ID with `--context`. Read the test, replay references and known differences. An empty list means the record points directly to declarations. |
| `form`, `note` | Check how the concept is represented. A provider can require an external implementation. A generic method or model can represent several upstream names. |

- A `type` can span several records. A `member` lives inside its owner. A `variant` requires a match on the indicated enum. Use [wire values](values.md) to check which inputs are allowed and how to handle unfamiliar responses.
- A `method` may take arguments directly, return a scalar or use a builder. An `error` links to the Blood failure type or typed response. Use the operation to identify relevant failure paths. Reconcile ambiguous command results before considering any replay.
- An `alias` points to the common representation. A `language` entry covers constructs such as decorators and action sets that use Blood composition or pattern matching.
- A `provider` denotes a task-scoped capability. A `host` entry marks a vendor integration boundary. The library delegates signing and wallet execution. The tests use offline providers.

## Reproduce the checks

The [type inventory](typescript-types.json) has 1,519 public type appearances and 1,149 spellings across six package entry points. Two spellings have independent declarations, giving 1,151 [migration records](type-map.csv). The [runtime export inventory](typescript-exports.json) counts JavaScript values separately. Type-only exports do not add runtime methods.

```bash
scripts/exports
scripts/lookup --check
python3 -B scripts/test_lookup.py
```

The lookup checks every path exactly once, resolves declarations through the Blood compiler and cross-checks enum targets against the wire table. With [upstream dependencies](../CONTRIBUTING.md) installed, `scripts/exports --upstream ../ts-sdk` also compares declaration kinds, annotations and enum values with the pinned TypeScript checker. The maps explain how to migrate. Use the [comparison results](parity.md#reading-the-comparison-results) to assess tested behavior and intentional differences.
