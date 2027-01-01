# Working in this repository

Use this file for code changes. For an integration, start with [README.md](README.md) and the [short agent index](llms.txt).

## Query the SDK offline

Run these commands from a checkout with the pinned compiler and packages installed. All of them are read-only.

```bash
scripts/parity --json
scripts/lookup get_order_book --context
scripts/lookup --public-http --context list_markets get_order_book fetchOrderBooks
scripts/lookup --symbol polymarket.AssetId.parse --one --json
scripts/lookup --context ./actions/cancelOrder PerpsSession.cancelOrder
scripts/lookup AsyncSecureClient.get_order_book --one --json
scripts/lookup market_failures:66:ts --exact --json
scripts/lookup --fixture streams:11:ts --one --json
scripts/lookup --group data --needs Http
scripts/lookup list_events --paginators --exact --json
scripts/lookup --symbol LiveBook.apply --exact --json
scripts/lookup --symbol BookStream.run --one --source --json
scripts/lookup --symbol TagQuery --source
scripts/lookup --values PRICE_E6_NOT_POSITIVE --exact --json
scripts/lookup --symbol Error --package polymarket_frames --json
scripts/fields data/fetchOrderBook --json
scripts/fields --python OrderBook --json
scripts/parameters get_order_book --json
scripts/lookup --ts-type ./actions/MarketEvent --one --json
scripts/lookup --python-export RfqStatusResult --one --json
scripts/differences market_failures:66 --json
```

- `scripts/parity --json` checks the inventory and returns `comparisons: null`. For current evidence run `scripts/parity --require-complete --json` after the [local comparison](CONTRIBUTING.md#compare-against-upstream). Require a successful exit and `mode` equal to `offline_comparisons`. A declared status does not prove a run happened. See [counts and failure behavior](docs/parity.md#use-a-parity-report-from-an-agent).
- `scripts/lookup` returns the compiler signature, direct effects, file and line, test, guide and one-based fixture references. Select by TypeScript, Python or Blood name. A JSON query always returns an array. Resolve an empty array or multiple matches before generating a call. For instance, `cancelOrder` names both a CLOB operation and a perpetuals session operation.
- Qualify an ambiguous upstream name by receiver or export path. The [source index](docs/parity.md#locate-an-upstream-declaration) maps each `origins.typescript` and `origins.python` entry to its own pinned `url`, source location, `surface` and `annotations`. Check every declaration for `deprecated` or `experimental`. Python overloads have separate lines and an `async` flag. A method exposed by a secure client can still be a public read. Check effects before choosing a provider.
- Start with `scripts/lookup NAME --context` when generating a call. Pass several names to resolve them in one compiler query. Each must match exactly one operation. The JSON array preserves the order and length of the input, including repeated aliases. Any miss or ambiguity fails the whole request with empty stdout. `context.types` includes the SDK types named directly in the signatures, their source declarations and member names. For a service, `layers` lists matching SDK providers and their own requirements. An empty list means the application supplies it. Resolve additional payload fields through `--symbol`. External types such as `std.sys.Clock` stay in the signature.
- Use `--public-http` to narrow a lookup to signatures where each target needs a public GET or a read-only batch and may also need `std.tasks.Tasks`. Check `public_http_only` in JSON. A plain `--needs Http` also matches order placement and wallet execution. The filter describes direct effects. Always inspect the provider and its authority before allowing any network access.
- `context.argv.test` runs the exact fully qualified offline test in `test.qualified_name`. `context.argv.fields` and `context.argv.parameters` exist when the operation has TypeScript fields or a Python spelling. Pass these vectors directly to a process in a trusted checkout. Inspect the records before deciding which call to generate.
- Use the `pagination` object for the walk constructor, checkpoint format, resume method and optional collector. It is `null` on operations without a paginator. See [checkpoints](docs/checkpoints.md) before transferring state across clients.
- Find an offline Arrow example under `pagination.projection`. Its `call` returns an Arrow batch. Its `ipc_call` returns IPC bytes and supports 76 decimal digits with compatible readers. Both expect materialized `rows` and the collection `end`. Run `build/frames` with its `example` argument after building the [IPC example](docs/frames.md). Keep the [projection index](docs/frame-models.csv) aligned with the compiler and the reader checks.
- Search every library declaration with `--symbol`. A symbol record has a qualified `name`, `kind`, `signature`, `needs`, `fails`, `members`, source location and a list of linked `operations`. The latter can be empty for native utilities. Pass `--source` to see the compiler's declaration, including defaults, fields or enum variants. Respect private fields. Use `--package` to resolve `Error` or another shared short name.
- Search [wire values](docs/values.md) with `--values`. Inspect `wire`, `variants`, `note`, `encoder` and `parser`. A constant alone cannot establish that an input schema permits it. Treat `Error.CommandUncertain` as requiring reconciliation before replay.
- Pass `--one` to require one exact result in any lookup mode. On a missing or ambiguous match it exits nonzero and leaves stdout empty. Use `--exact` to inspect all exact matches. Chain `operations` back into ordinary lookup to see the associated test and known differences. For a service, inspect `--source` for the signatures of its operations.
- `needs` lists only direct providers. Inspect the provider layers too. `AccountCommands`, `RelayCommands` and wallet execution are distinct capabilities. A signed GET may have side effects. Keep private workflows offline during development.
- For [TypeScript migrations](docs/typescript.md), resolve the import with `--ts-type`. Use `./MarketEvent` for the event summary and `./actions/MarketEvent` for the WebSocket update. Inspect `exports` for per-path annotations and `form` for host boundaries. Follow `blood[].name` into `--symbol` and each linked operation into `--context`.
- For [Python migrations](docs/python.md), look up a package-level type, exception or helper with `--python-export`. Match the `form` and note before relying on a similar spelling. For method arguments use `scripts/parameters METHOD --json`. A parameter can select a different function, a typed service, or a variant within a query. Check time units on the target. An empty parameter map is valid for a method with no explicit input.
- For a Python model, run the returned `fields_argv` if present. Inspect every target, including variants and service requirements. Fields on nested types and runtime behavior require separate checks.
- Use `scripts/fields GROUP/METHOD` for operations with a nonzero `field_count`. Look up `SUITE:ROW` in `scripts/differences` to see why a reference behaves differently. Fixture links represent test coverage. Only `scripts/evidence --require-current` checks for a completed run against this checkout.
- To trace a failing fixture, look up `SUITE:ROW` or `SUITE:ROW:REFERENCE`. A row can cover several actions. The `replays` array groups **one-based** row numbers by suite. Each entry supplies a `fixture`, a `standalone_argv` for one run and a shorter `argv` for the [prebuilt runner](CONTRIBUTING.md#replay-a-fixture). Run the whole suite before selecting the output row. `reference_cursors` is an optional additional argument produced during an upstream check.
- Use `scripts/lookup --fixture SUITE:ROW --one --json` to start from a comparison row. It works for the low-level protocol checks with no client-method owner. The `operations` array can be empty. Use `standalone_argv` to rerun the suite, then read the indicated one-based output line. A `:ts` or `:py` suffix selects a reviewed difference for that reference. See [the row index](docs/parity.md#trace-a-comparison-row).
- To rerun a single contract, pass its fully qualified name as one argument to `blood --frozen test --exact -k`. Check the picked and failed counts. When using JSON output in a subprocess, pass an argument vector without a shell.

## Find the operation

- Search by either upstream method spelling in `docs/methods.csv`. The Blood symbol and test name identify the implementation and its contract. The status definitions and pinned references are in [docs/parity.md](docs/parity.md).
- Read the actual signature with `blood --frozen --json map sdk native frames --kind fn --all`. In an editor, search for `pub fn` and the symbol. Check `needs` for providers and `fails` for recoverable errors.
- Follow the current unified TypeScript action and tests. Compare Python behavior and use the official API specification to resolve differences. Keep dated, pinned references when recording a discrepancy.

## Make the change

- Put models, validation, serialization and protocols in `sdk/`. Keep network adapters in `native/` and optional Arrow conversions in `frames/`. Code in `examples/discover/` consumes the published surface. SDK runtime code is Blood.
- Preserve unknown enum strings when the protocol admits new values. Refuse ambiguous amounts and identifiers. Keep asset IDs opaque, distinguish seconds from milliseconds and retain precision in decimal strings.
- Supply network, clock, randomness, signing and wallet operations through typed services. Avoid ambient credentials and global mutable clients. Keep retries bounded and limited to operations whose outcome is known to be safe to repeat.
- Use only synthetic identities for private test cases. Never log credentials, signatures or authenticated payloads. Never submit live orders, create keys, initiate transactions, move funds, or use a funded wallet. Read [SECURITY.md](SECURITY.md).
- Add an ordinary test for the public entry point and a failing case. Use a seed parameter for properties. Wire new comparisons into the existing fixture runner when possible.

## Verify locally

```bash
blood --version
blood --frozen check
blood --frozen test
scripts/ci
python3 -B benchmarks/test_reports.py
python3 -B benchmarks/verify-books.py --markets 5 --seed 42
python3 -B benchmarks/compare-quotes.py --check-recovery
```

See [CONTRIBUTING.md](CONTRIBUTING.md) to populate the package cache and prepare the optional pinned upstream comparisons. A passing inventory checks names and evidence links. Full parity requires the strict gate and executed differential tests.

[Benchmark reports](benchmarks/README.md) record synthetic input and specific SDK commits. Run the offline verification above before quoting them. Use the documented command with a new output path for different code or hardware.

For book changes, [replay gaps and duplicates](benchmarks/README.md#replay-missing-and-duplicate-updates) before timing. The integer replay prints one JSON object per seed after checking every quote against an integer model. A failed comparison identifies the first mismatch and exits nonzero. The [recovery check](benchmarks/README.md#check-recovery-and-a-stalled-reader) separately builds the last committed SDK and checks that a gap, reconnect or overflow never exposes a stale quote. Its clock uses synthetic delays. Use [paired measurements](benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote) for performance claims.

Keep local commits small. Batch pushes. Never change repository visibility, transfer ownership, publish packages or create releases without explicit approval.
