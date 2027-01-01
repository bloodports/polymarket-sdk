# Arrow tables

`polymarket_frames` is an optional Blood library for offline analysis. It builds Apache Arrow record batches from already collected data. It requires no network service, signing provider or Python process. The package declaration grants the same capabilities as the core dependency. Its projection functions have no `needs` clause.

Use the same pinned revision as the core SDK with package path `frames` and name `polymarket_frames`. Add a direct dependency on the first-party `arrow` package when calling its IPC, array or compute functions. In the [README manifest](../README.md#add-the-package) add these entries to `deps` and replace `CORE_REVISION` with the core package's 40-character commit. If your other packages use a release tag, replace the entire `rev` field with the same `tag` field.

```blood
Dep { name: "polymarket_frames", source: .Git { url: "https://github.com/bloodports/polymarket-sdk.git", rev: "CORE_REVISION", path: "frames" }, caps: [.Clock, .Random, .Scheduler] }
Dep { name: "arrow", source: .Blood, caps: [] }
```

From a repository checkout, `scripts/check-consumer --frames --print-manifest` prints the complete manifest with the README pin. `scripts/check-consumer --frames` tests the local commit in a temporary project. Add `--remote` to verify the pinned revision from GitHub.

## Select the projection by type

Use `polymarket_frames.to_arrow<polymarket.Trade>(page.items)?` for a materialized sequence. Use `polymarket_frames.collected<polymarket.Trade>(result)?` on the result of `pages.collect(.Some(200))?` to carry its truncation metadata into the schema automatically. Both operations are pure with respect to network access. Neither accepts a paginator directly.

The [projection index](frame-models.csv) covers all 41 paginators shared by the pinned TypeScript and Python clients. Look up an operation by either spelling. The command prints a Blood call and a fixture name. With `--json`, read `pagination.projection` for the item type, signature, schema choice and example.

```bash
scripts/lookup list_events --paginators --exact
scripts/lookup listRewardMarkets --paginators --exact --json
mkdir -p build
blood --frozen build --dev discover.frames.main -o build/frames
build/frames gamma-events > build/events.arrow
```

In the JSON result, `pagination.projection.call` builds an in-memory batch and `pagination.projection.ipc_call` returns a portable stream. In both calls, `rows` is the materialized sequence and `end` is a `polymarket.CollectionEnd`. Use the collector's actual end reason when available. `.Complete` is the default for a sequence you already hold. It says nothing about whether more records exist at the venue.

| Data | Input to `to_arrow<T>` or `collected<T>` |
| --- | --- |
| Discovery | `Market`, `Event`, `Series`, `Tag`, `Team`, `Clarification`, `Results`, `Comment` |
| Market data | `Book`, `Trade`, `Point`, `Holders`, `Holder` |
| Portfolios and rankings | `Activity`, `Position`, `Trader`, `Builder`, `BuilderTrade`, `Winner` |
| Combos | `ComboMarket`, `ComboActivity`, `ComboPosition`, `ComboLeg` |
| Trading and rewards | `OpenOrder`, `WalletOrder`, `AccountTrade`, `MakerOrder`, `DailyEarning`, `MarketEarnings` |
| Perpetuals | `Candle`, `FundingRate`, `PerpsTrade`, `BuilderEarning`, `PerpsFill`, `PerpsDeposit`, `PerpsWithdrawal`, `FundingPayment`, `InternalTransfer`, `NoticeEntry` |

All names in the table are in `polymarket`. You can also use `polymarket_frames.Row` or implement `FrameModel` on a local type. See the [complete consumer example](../examples/discover/custom_frame_tests.blood). Each search result keeps its three lists together. A comment with no media and a comment with an explicitly empty media list remain distinguishable. Use the same rule for optional series collections and tag templates.

### Choose the schema when one model serves multiple routes

| Source | Call in `polymarket_frames` |
| --- | --- |
| Current rewards | `rewards(rows, .Current, end)?` |
| One market's rewards | `rewards(rows, .Market, end)?` |
| Reward market directory | `rewards(rows, .Directory, end)?` |
| Perpetuals account equity | `performance(rows, .Equity, end)?` |
| Perpetuals P&L | `performance(rows, .Pnl, end)?` |
| Combo listings with the venue's `pending` flag | `combo_markets(rows, .Native, end)?` |
| Combo listings using Python's columns | `combo_markets(rows, .Python, end)?` |

The default `ComboMarket` implementation uses `.Native`. Public and authenticated fixture conversions run offline. An export never opens a session or signs a request. Treat private account tables as sensitive data.

### Compare without rounding the original data

The fixture runner reads every mapped IPC stream and checks schema, field order, values, nulls and pagination metadata against Python. Blood keeps spread, competitiveness, earning percentage, combo volume, event fee basis points and sports lines as Decimal128 where Python emits Float64. The [comparison](../scripts/compare_frames.py) first checks these specific cells against the decimal spelling of the Python values. It casts only the comparison copy for the downstream pandas and Polars checks. The IPC stream retains the original decimals. Image sizes in kilobytes are nonmonetary measurements.

All-null columns use nullable UTF-8. Inspect the inferred schema when combining sparse batches. UTC timestamps must fit signed microseconds. A finer timestamp fails conversion. Opaque identifiers remain text where the upstream model declares strings. Integer columns such as numeric team IDs require a representable Int64. Account transfers preserve base units and exact fees. Keep the unprojected records for byte-for-byte replay.

## Decimal256 streams

Choose the output by consumer and maximum **column** precision. The widest integer part plus the largest scale determine the required precision, even when they occur on different rows. For example, an integer with 38 digits and a fractional price with 38 decimal places need a 76-digit column.

| Consumer | Call | Bound |
| --- | --- | --- |
| Blood Arrow compute or Polars | `to_arrow<T>(rows, end)?`, `collected<T>(page_set)?` | 38 digits per column |
| PyArrow, Arrow-backed pandas or another Decimal256 reader | `to_ipc<T>(rows, end)?`, `collected_ipc<T>(page_set)?` | 76 digits, including nested fields |

The IPC functions return `std.bytes.Bytes` containing a single uncompressed Arrow stream. The SDK keeps Decimal128 for precision 1–38 and uses Decimal256 only for 39–76. It fails with `Error.DecimalPrecision` on overflow. A maximum-width unsigned EVM integer can require 78 digits. Use an explicit text column if you need to store that range.

The signed coefficients use exact integer arithmetic. The [schema writer](../frames/ipc.blood) uses Blood's Arrow FlatBuffers builder to describe Decimal256 fields. The first-party writer handles the validity bits, alignment and data buffers. Blood v0.0.29 [omits Decimal256](https://github.com/anomalyco/blood/blob/e81cbcb1b714fe58b5f7105029795fb684385674/pkg/arrow/README.md#L55) in its in-memory Arrow type. Read a wide stream with a compatible reader. Sending it through this version of Blood's `arrow.read_stream` or Polars is unsupported.

```bash
blood --frozen build --dev discover.frames.main -o build/frames
build/frames wide > build/wide.arrow
```

```python
from decimal import Decimal
import pandas as pd
import pyarrow as pa

with pa.ipc.open_stream("build/wide.arrow") as reader:
    table = reader.read_all()
assert table["net"][0].as_py() == Decimal("-" + "9" * 76)
assert table["residual"][0].as_py() == Decimal("-1e-76")
frame = table.to_pandas(types_mapper=pd.ArrowDtype)
assert frame["residual"].iloc[1] == Decimal("0.010")
```

[The consumer example](../examples/discover/wide_tables.blood) includes a list of structs, a missing list, an empty list and an intentionally unrepresentable column. The comparison checks the full PyArrow schema and values, Arrow-backed pandas and the Python SDK's Polars rejection before crossing into Polars.

Use `records_ipc` for custom rows, `book_ipc` for an individual book without repeating its identifiers, and `activities_ipc` for a non-default unknown-activity layout. For route-dependent schemas, use `performance_ipc`, `rewards_ipc` and `combo_markets_ipc` with the same arguments as their batch equivalents. A custom `FrameModel` inherits an IPC writer for ordinary batches. Override `ipc_stream` with a call to `records_ipc` to support wide columns.

## Export order books

| Input | Call | Output |
| --- | --- | --- |
| One snapshot | `polymarket_frames.book(snapshot)` | `side`, `level`, `price`, `size` |
| Several snapshots | `polymarket_frames.books(snapshots)` | `market`, `token_id`, `timestamp`, `hash`, then the four level columns |

Bids precede asks. Each side preserves the venue’s order, starting at level zero. For CLOB HTTP books the touch is at the **last** level on each side. The multi-book projection retains identity even for a one-element list. Empty books add no rows. If no rows are emitted the result has zero columns.

The [fixture example](../examples/discover/frames.blood) writes an Arrow IPC stream to standard output. It does not open a network connection. Its input is a recorded public response and a synthetic second snapshot with a missing timestamp and a size exceeding the exact integer range of binary64.

```bash
mkdir -p build
blood --frozen build --dev discover.frames.main -o build/frames
build/frames books > build/books.arrow
```

For downstream Python consumers, install PyArrow with optional pandas or Polars. Use Arrow-backed dtypes to retain exact amounts. Inspect schema metadata before converting to Polars, which drops the pagination flags.

```python
import pyarrow as pa
import pandas as pd
import polars as pl

with pa.ipc.open_stream("build/books.arrow") as reader:
    table = reader.read_all()
print(table.schema.metadata)
data = table.to_pandas(types_mapper=pd.ArrowDtype)
levels = pl.from_arrow(table)
```

`scripts/ci --upstreams ../ts-sdk ../py-sdk` reads these streams with all three libraries and compares the values, column order, data types, nulls and pagination markers with the pinned Python SDK. Python is only needed for the differential checks and the optional reader example.

## Price history

Use `polymarket_frames.history(page.items)` for a `polymarket.Page<polymarket.Point>`. Columns are `timestamp`, `price` and `resolution_seconds`. Inputs are epoch seconds. The output uses UTC microseconds, as in the multi-book projection. Zero resolution means an exact tick. Input order is preserved and a cursor never triggers another fetch. Run `build/frames history` for a three-point example.

## Bounded exports

Separate retrieval from conversion. The [collector](market-data.md#collect-a-bounded-sample) uses the network through `polymarket.Http`. The table projection is pure. Carry the end reason into the projection to distinguish a complete result from a partial sample.

```blood
pub fn recent(token: polymarket.AssetId) -> arrow.RecordBatch needs { polymarket.Http } fails { polymarket.Error, polymarket_frames.Error } {
    let q = polymarket.History { window: .Recent(.Day), limit: 100 }
    let result = q.pages(token)?.collect(.Some(200))?
    polymarket_frames.history(result.items, result.end)?
}
```

| End reason | Arrow schema metadata |
| --- | --- |
| `.Complete` | None |
| `.NotRequested` | None. The explicit zero limit skipped the fetch. |
| `.ItemLimit` | `polymarket_truncated=true` |
| `.DepthLimit` | Both `polymarket_truncated=true` and `polymarket_limit_reached=true` |

The `page-skip`, `page-one`, `page-exact`, `page-boundary` and `page-all` example modes compare request counts and output with Python's paginator. A limit that lands exactly on a boundary requires checking the next page, including when that page is empty.

## Public trades

`polymarket_frames.trades(page.items)` emits the 20 fields in Python model order. The deprecated `token_id` column aliases `asset_id`. Unknown sides remain text. Missing display details, including a suppressed outcome index, remain null. The `trade` and `trades` example modes exercise sparse and mixed columns respectively.

## Positions

`polymarket_frames.positions(page.items)` emits the Python SDK's 39 columns in order. P&L retains its sign and scale. Calendar dates become Arrow Date32. Nested `metadata` and `instrument` structs have independent validity bitmaps, so a missing instrument is distinguishable from missing metadata. The first non-null model determines struct field order. The `position`, `positions`, `binary` and `absent` example modes cover these variations.

## Public activity

`polymarket_frames.activities(page.items)` maps each variant to its own columns, then aligns by name. A trade has shares and amount. A threshold composition has shares without an amount. A rebate has an amount without shares. A mixed page leaves the inapplicable cells null. The `activities` mode compares 26 records with 25 fields, including combo and ordinary trades, credits, tips, redemptions, directional events and thresholds. `credits`, `directions` and `combo` also test narrower schemas.

For an unknown activity, `activities(rows)` emits the Python model's nested `raw` struct. To keep the untouched input instead, use `activities(rows, .Complete, .Json)`. This produces the `raw_json` string column and can accommodate incompatible shapes across future variants.

`Row.from_json(text)` uses the same conversion. It expects one object with distinct keys. Nulls, Booleans, strings, arrays and objects retain their shapes. Signed 64-bit integers stay integers. Fixed-point tokens fitting 38 digits use Decimal128. Exponents, larger integers and wider fractional values retain their exact spelling as strings. Python may treat fractional values as floats. A common scale across several decimal cells can still exceed 38 digits, which raises `.DecimalPrecision`.

## Mixed records

Use `Row.new()`, `row.add(name, cell)` and `polymarket_frames.records(rows)` for custom projections whose fields vary by record. The result uses first-seen column order. Omitted fields and `.Missing` become null. The latter introduces the field even if no value is known yet. Duplicate names in one row fail. Conflicting types across rows fail with `.Arrow(.TypeMismatch)`.

Use `.Price`, `.Quantity` and `.Signed` for amounts. These three can share a decimal column. `.EpochSeconds`, `.EpochMillis` and signed `.EpochMicros` can share a UTC timestamp column. Use `.Date(std.time.parse_date("2026-03-31")?)` for a calendar day from year 1 to 9999. `.Binary(bytes)` preserves arbitrary byte sequences, including empty values. Mixed flags and integers become Int64. A decimal promotes flags and integers to exact decimal values. `.Float` is for nonmonetary measurements. Flags and integers can share a Float64 column only when every integer falls within ±9,007,199,254,740,991. Combining a float with a monetary type always fails. Text stays separate. Choose the units explicitly. A typed projection function replaces a Python type-specific override without any shared registration state.

Use `.List([...])` for repeated values and `.Struct(row)` for a nested record. The field order inside a struct also follows first appearance. Lists distinguish `.Missing`, `.List([])` and `.List([.Missing])`. When every list is empty or every element is missing, the item type defaults to nullable UTF-8. Mixed nested shapes fail with `.Arrow(.TypeMismatch)`. The Arrow package bounds nesting at 64 and list offsets at 2,147,483,647 elements per child column.

The [nested projection](../examples/discover/frames.blood) shows a list of quotes with exact decimal values, a struct containing nullable tags and a list of lists. The Python comparison uses Pydantic models for the same data and checks the full IPC schema, values and optional readers.

## Custom projections

Use `flags(rows, select)` for nullable Booleans. Use `table.nested(validity)` to turn a projection into an Arrow struct column. Supply a validity bitmap of the same length as the child arrays.

`strings(rows, select)`, `integers(rows, select)` and `seconds(rows, select)` let you select fields from any typed records without serializing them to JSON. Return an optional string for `strings` and an optional unsigned integer for the other two. Integers must fit in a signed Arrow Int64. Seconds are checked before conversion to UTC microseconds.

`Table.new()` creates an empty projection. Use `table.add(name, array)` in column order. Each name must be unique and each array must match the first column's length. `table.finish()` consumes the builder and returns a validated `arrow.RecordBatch`. Pass `table.finish(result.end)` for a collected result. A continuation cursor alone does not set a truncation flag.

`decimal_column` takes a slice of optional `polymarket.SignedAmount` values. It selects the largest integer width and the largest fractional scale across the inputs, then aligns every coefficient to that scale. When every value is missing the Python adapter infers nullable UTF-8, even for amounts and timestamps. Blood follows that convention. Integers and fixed-point values stay exact. The result can lose the *individual* spelling of trailing zeros when several scales share a column. Preserve the source text separately for byte-level replay.

The pinned Blood Arrow package supports Decimal128 up to 38 digits. `Error.DecimalPrecision` means the column would need more. Use [Decimal256 streams](#decimal256-streams) to export larger amounts. `Error.Arrow` retains underlying Arrow failures such as a column length mismatch.
