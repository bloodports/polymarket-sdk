# Arrow tables

`polymarket_frames` is an optional Blood library for offline analysis. It builds Apache Arrow record batches from already collected data. It requires no network service, signing provider or Python process. The package declaration grants the same capabilities as the core dependency. Its projection functions have no `needs` clause.

Use the same pinned revision as the core SDK with package path `frames` and name `polymarket_frames`. Add a direct dependency on the first-party `arrow` package when calling its IPC, array or compute functions.

## Custom projections

`Table.new()` creates an empty projection. Use `table.add(name, array)` in column order. Each name must be unique and each array must match the first column's length. `table.finish()` consumes the builder and returns a validated `arrow.RecordBatch`. Use `table.finish(true)` if an explicit pagination depth cap stopped collection. This sets both `polymarket_truncated` and `polymarket_limit_reached` to `true`. A continuation cursor alone does not set either flag.

`decimal_column` takes a slice of optional `polymarket.SignedAmount` values. It selects the largest integer width and the largest fractional scale across the inputs, then aligns every coefficient to that scale. An all-null column has type Null. Integers and fixed-point values stay exact. The result can lose the *individual* spelling of trailing zeros when several scales share a column. Preserve the source text separately for byte-level replay.

The pinned Blood Arrow package supports Decimal128 up to 38 digits. `Error.DecimalPrecision` means the column would need more. A host that needs Decimal256 can store the original decimal strings in a UTF-8 column and convert explicitly in a compatible reader. `Error.Arrow` retains underlying Arrow failures such as a column length mismatch.
