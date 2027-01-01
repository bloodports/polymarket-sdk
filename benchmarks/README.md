# Polymarket SDK comparison

On 2027-01-01, we compared [v0.1.3](https://github.com/bloodports/polymarket-sdk/commit/f4baa6f1a3a222b6f781eae79efe2b8339835091) and four other decoders on the same synthetic public CLOB frames. This run used an AMD EPYC 9V74 on a shared Linux x86-64 machine. Each decoding process used one logical CPU. Native builds and shared-reader timings used two. The benchmark runs locally with networking limited to loopback. It uses no credentials, exchange calls or signing.

[v0.1.4 WebSocket results](#websocket-measurements) · [v0.1.3 quote latency](#from-a-websocket-frame-to-a-checked-quote) · [Decoding](../assets/campaign/polymarket-benchmarks.png) · [Market replay](../assets/campaign/polymarket-replay.png) · [Memory and startup](../assets/campaign/polymarket-memory-startup.png) · [Development builds](../assets/campaign/polymarket-builds.png) · [Runtime samples](runtime.json) · [Build trials](builds.json) · [Replay samples](market-replay.json.gz)

The [v0.1.2 reports](https://github.com/bloodports/polymarket-sdk/tree/abfae02b14722b6db0caff18760102ab889c27b9/benchmarks) used Blood 0.0.28. For the earlier v0.1.1 measurements with Blood 0.0.26, see the [archived reports and matching scripts](https://github.com/bloodports/polymarket-sdk/tree/5f341e1f34ff9aac89241c7c069e2f0b4272820c/benchmarks). The runs took place at different times on a shared host. Use paired measurements from one run to compare SDK revisions.

The five-SDK charts and `run.py` stay pinned to v0.1.3 and Blood 0.0.29. Use the [v0.1.3 checkout](https://github.com/bloodports/polymarket-sdk/tree/v0.1.3/benchmarks) for that environment. The current replay, market event and quote comparison tools build both sides against the root workspace and lockfile on Blood 0.0.30. Historical report verification uses the original input digests and rechecks the generated tape and statistics.

## WebSocket measurements

On 2027-01-01 we compared v0.1.3 (`7fcb766`) with the [v0.1.4 package source](https://github.com/bloodports/polymarket-sdk/commit/b410959ae5778d09db7c2588779e4cfb1ba29724) (`b410959`). We built both with Blood 0.0.30 and the same dependencies on one shared AMD EPYC 9V74 Linux host. Each trial ran with only the loopback interface. These times exclude the network, TLS, order processing and exchange latency.

### From a complete frame to a quote

The [direct reader](quotes/main.blood.in) decodes the WebSocket frame, checks UTF-8, applies both changes with `LiveBooks.ingest` and reads a synchronized quote. The [dedicated reader](quotes/dedicated.blood.in) also checks heartbeat and snapshot deadlines. The consumer checks the sequence, prices and both sizes on every frame. All versions used the same string API, including the cost of constructing that string.

We ran one process at a time across five logical CPUs. Each CPU ran all six orders twice. Each process warmed up on 2,048 frames, then measured 32,768 frames across 64 markets. The first three columns show the median of the 60 process percentiles in **nanoseconds**. The last two count improvements against the same v0.1.3 direct reader in each group.

| Percentile | v0.1.3 direct | v0.1.4 direct | v0.1.4 BookStream | Direct lower | BookStream lower |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | 1,843.0 | 1,402.0 | 1,412.0 | 60/60 | 60/60 |
| p95 | 2,068.0 | 1,633.0 | 1,647.5 | 57/60 | 58/60 |
| p99 | 3,004.5 | 2,313.5 | 2,308.5 | 53/60 | 54/60 |
| p99.9 | 37,476.0 | 32,133.5 | 36,430.0 | 35/60 | 38/60 |

Direct p50 fell 23.9% and p99 fell 23.0%. The p99.9 result was less consistent. It fell on three CPUs and rose on two. [Chart](../assets/campaign/polymarket-direct-v014.png) · [Per-process histograms](v0.1.4/book-stream.json.gz)

### Shared readers and bursts

This separate run compares the same two direct readers with two [queued workloads](quotes/reader.blood.in). The producer waits for an acknowledgement after one frame or after a burst of 64. Each frame in a burst uses the same arrival timestamp, so later frames include time spent waiting in the queue. Each row reports the median process percentile in **nanoseconds** across 12 alternating process pairs. The direct run uses CPU 3. Queued runs use CPUs 3 and 2.

| Workload | v0.1.3 | v0.1.4 | v0.1.4 lower |
| --- | ---: | ---: | ---: |
| Direct p50 | 1,833.0 | 1,387.0 | 12/12 |
| Direct p99 | 2,794.5 | 2,283.0 | 11/12 |
| Direct p99.9 | 37,742.0 | 31,077.0 | 10/12 |
| Shared p50 | 12,691.5 | 5,238.0 | 7/12 |
| Shared p99 | 47,377.0 | 80,789.5 | 4/12 |
| Shared p99.9 | 160,331.5 | 194,746.0 | 4/12 |
| Shared burst p50 | 155,972.0 | 168,872.0 | 6/12 |
| Shared burst p99 | 410,753.0 | 460,577.5 | 4/12 |
| Shared burst p99.9 | 914,044.0 | 1,776,254.0 | 4/12 |

**Shared single-frame p99 increased.** This path creates owned events for a bounded queue. It uses the owned-event parser. We observed higher single-frame p99 in the first three 12-pair experiments, including a repeat on the same two CPUs. Direct p99 improved in 34 of 36 pairs, shared single-frame p99 in 11 and burst p99 in 16. A control used the same 0.1.4 executable twice, confirmed by its SHA-256. That control also showed substantial variation. The result warrants investigation before choosing shared delivery for a latency-sensitive consumer.

| p99 follow-up in ns | CPUs | Direct | Shared | Shared burst |
| --- | --- | ---: | ---: | ---: |
| [Alternate](v0.1.4/alternate.json.gz) | 0, 4 | 2,984.5 → 2,398.5 | 49,629.5 → 72,015.5 | 438,089.0 → 416,883.0 |
| [Repeat](v0.1.4/repeat.json.gz) | 3, 2 | 3,075.0 → 2,273.0 | 54,584.5 → 89,301.5 | 442,681.0 → 408,302.0 |
| [Identical binary](v0.1.4/identical.json.gz) | 3, 2 | 2,513.5 → 2,299.0 | 54,307.5 → 46,730.5 | 439,336.5 → 425,323.0 |

[Histograms for the first 12 pairs](v0.1.4/quote-latency.json.gz)

### Rotate both readers across five CPU pairs

We ran a follow-up with the same executables, inputs, 2,048 warmup frames and 32,768 measured frames. Each of 12 rounds visits all five pairs in rotating order. We use CPUs (0, 4), (1, 0), (2, 1), (3, 2) and (4, 3). Each CPU runs the direct reader 12 times and participates in 24 queued trials. Each version went first six times per CPU pair. We rotate which workload runs first independently of the version order.

| Workload at p99 | v0.1.3 in ns | v0.1.4 in ns | v0.1.4 lower |
| --- | ---: | ---: | ---: |
| Direct | 3,040.0 | 2,393.5 | 53/60 |
| Shared | 50,083.0 | 53,548.5 | 26/60 |
| Shared burst | 469,442.5 | 430,900.5 | 35/60 |

Direct p99 fell on all five CPU pairs. **Shared single-frame p99 rose 6.9%** overall and increased on four of five CPU pairs. **Burst p99 fell 8.2%** overall and increased on two pairs. In the identical-binary control, the single-frame p99 alone varied by 14%. Measure queued delivery on the target host with the expected traffic pattern.

[Chart for the rotation](../assets/campaign/polymarket-quotes-v014.png) · [Recorded per-process percentiles](v0.1.4/queue-balance.json.gz)

The rotation records p50, p95, p99, p99.9 and the maximum per process. Use `balanced.summary_ns.all` in the verified JSON for the median across all 60 trials. Keys `0` through `4` select the CPU listed first in each pair. Only the earlier runs store every latency in a histogram.

### Changes, duplicates and recovery on 128 books

We also timed individual `LiveBooks.ingest` calls on [the 64-market replay](#time-individual-updates-on-64-markets). Each of eight pairs used 31 measured passes per process. The table covers the 2,432 price-change frames per pass, with two, four or six edits per frame. Framing and quote checks sit outside this timer.

| Price change | v0.1.3 in ns | v0.1.4 in ns | v0.1.4 lower |
| --- | ---: | ---: | ---: |
| p50 | 2,179.0 | 1,998.0 | 8/8 |
| p95 | 3,380.0 | 3,239.5 | 7/8 |
| p99 | 4,517.0 | 4,301.5 | 7/8 |
| p99.9 | 57,621.5 | 53,861.5 | 6/8 |

Across **all 2,645 frames**, the median sum of ingest times fell from 9.72 to 9.19 ms. Both builds recorded six heap allocations, 1,894,240 heap bytes and zero buffer copies per warmed pass. On the large opening snapshot, p99 rose from 2.82 to 4.03 ms. Each process sees only 31 such snapshots, so that percentile is its maximum. [Chart](../assets/campaign/polymarket-replay-v014.png) · [Frame timings](v0.1.4/market-replay.json.gz)

### Verify the v0.1.4 results

`python3 -B benchmarks/stream_report.py` checks every stored histogram and replay, rebuilds the synthetic inputs, and prints JSON. It rejects a mixture of SDK revisions, workloads, CPUs, compilers or reader binaries across experiments. Only the identical-binary control compares `b410959` with `9ca5f81`, which has the same SDK source. To measure a different checkout, select available CPUs, keep the compiler fixed and use fresh output paths. Both SDKs must be present in local Git history.

```bash
mkdir -p build
rev=b410959ae5778d09db7c2588779e4cfb1ba29724
run_loopback_benchmark() { bwrap --die-with-parent --unshare-net --bind / / --dev /dev -- "$@"; }
run_loopback_benchmark python3 -B benchmarks/verify-books.py --markets 64 --seed 20261229
run_loopback_benchmark python3 -B benchmarks/compare-quotes.py --check-recovery --candidate "$rev"
run_loopback_benchmark python3 -B benchmarks/compare-dedicated.py --cpus 0 1 2 3 4 \
  --baseline v0.1.3 --candidate "$rev" --out build/reader-groups.json.gz
run_loopback_benchmark python3 -B benchmarks/compare-quotes.py --cpus 3,2 --pairs 12 \
  --baseline v0.1.3 --candidate "$rev" --out build/quote-pairs.json.gz
run_loopback_benchmark python3 -B benchmarks/queue_balance.py --cpus 0 1 2 3 4 \
  --baseline v0.1.3 --candidate "$rev" --out build/queue-balance.json.gz
run_loopback_benchmark python3 -B benchmarks/compare-replay.py --cpu 3 --pairs 8 \
  --baseline v0.1.3 --candidate "$rev" --out build/replay-pairs.json.gz
```

For the alternate run, rerun `compare-quotes.py` with `--cpus 0,4`. The repeat uses `--cpus 3,2`. For the control, use `--baseline "$rev" --candidate 9ca5f817efccf5b022e4fc722f7587d51dbea2d7` and check that both `program_sha256` values match. Give each run a separate `--out` path. The JSON field `p99_lower_pairs` counts the 36 version comparisons and excludes the control.

After installing the [chart dependencies](#rebuild-the-cards), render and validate the three v0.1.4 charts with these commands.

```bash
node benchmarks/cards/render.cjs --v014 build/v014
python3 -B benchmarks/cards/check.py --v014 build/v014
```

## Decoding

Each cell shows the median throughput across 15 processes, in **complete JSON frames per second**. A two-row update counts as one frame. A book counts once for all 128 levels. Higher rates are faster.

| Workload | Blood | Go* | Rust | TypeScript | Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Best bid and ask | 1,559,504 | 666,067 | 1,019,634 | 354,737 | 110,807 |
| Last trade | 1,401,663 | 624,845 | 875,602 | 314,999 | 103,265 |
| Paired price change | 784,779 | 314,374 | 421,779 | 154,476 | 59,329 |
| 128-level book | 97,748 | 22,047 | 27,699 | 18,273 | 4,649 |

\* Community GoPolymarket SDK. The three Polymarket references are linked below.

For paired price changes, Blood’s median throughput was 86.06% higher than Rust’s. Blood had the higher rate in 15 of 15 rounds. Each round rotated the launch order. The programs ran at different times on a shared host, so use the ranges below when interpreting small differences.

These are specific decoding paths. Every adapter returns a typed SDK representation. They perform different validation and expose different types, particularly for prices and asset IDs. A faster parse can leave more work for the caller. The measurements exclude order processing and venue latency. For handoff through a queue, use the [Blood delivery benchmark](../docs/performance.md#from-frame-to-applied-book).

### Workloads

| Input | Payload | Frames in each timed batch |
| --- | --- | ---: |
| `best_bid_ask` | Bid, ask and spread | 1,024 |
| `last_trade_price` | Price, size, side and fee rate | 1,024 |
| `price_change` | One bid and its complementary ask on the second token | 512 |
| `book` | 64 bids and 64 asks in venue order | 32 |

[The generator](inputs.py) produces 32 distinct compact JSON objects per workload. The adapters verify all 128 decoded messages before timing. They emit a shared transcript of event type, timestamp, condition, token IDs, sides and every price and size in order. Its SHA-256 is `1612ce2a5f1504b79ee7bd5ae004267652ab6c6840ad865e48e7f6f8dc787951`. The two-sided change has no sequence metadata so the workload uses fields common to all five clients.

Each process reads the inputs before starting its clocks. It runs eight warmup batches, then times 25 batches per workload. The timed loop includes JSON decoding, model construction, a kind check and a checksum of the timestamp’s millisecond component and row count. A wrong batch size or checksum invalidates the run. The transcript and output formatting are outside the timer. Each process runs the four workloads in the order above. The SDK running first rotates every round.

We compute frames/s for each batch, then take the median within each process and the median across processes. The low and high values below are the slowest and fastest process medians. These describe variation on this host. The sample size is too small to infer population limits.

| Workload | Blood | Go* | Rust | TypeScript | Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Best bid and ask | 1,428,334–1,614,085 | 259,949–738,541 | 959,694–1,042,750 | 326,095–380,757 | 101,227–117,317 |
| Last trade | 1,293,645–1,462,951 | 181,452–681,543 | 629,895–915,803 | 308,496–342,250 | 90,085–110,107 |
| Paired price change | 711,721–813,747 | 272,884–352,947 | 390,609–428,556 | 144,091–164,925 | 56,359–61,538 |
| 128-level book | 82,648–100,043 | 19,449–24,941 | 22,104–28,491 | 15,787–19,633 | 4,418–4,941 |

### What each adapter calls

| SDK | Exact revision | Decoding boundary |
| --- | --- | --- |
| [Blood](decode.blood.in) | [f4baa6f1a3a222b6f781eae79efe2b8339835091](https://github.com/bloodports/polymarket-sdk/commit/f4baa6f1a3a222b6f781eae79efe2b8339835091) | Blood 0.0.29 release build. Reuse a `MarketDecoder` and `MarketBatch` through `decode_into`. Decoded records own their strings. |
| [Go](decode.go) | [cac8a46b94a89704a175b76df7ef4588b7607481](https://github.com/GoPolymarket/polymarket-go-sdk/tree/cac8a46b94a89704a175b76df7ef4588b7607481) | Community GoPolymarket SDK. The standard JSON decoder populates the corresponding concrete `ws` event and an event type field. The harness selects a type per homogeneous batch and verifies every tag. Quantities remain strings. This excludes the socket's map conversion, extra marshal and dispatch. |
| [Rust](decode.rs) | [2a608dbbc5884be7076e2b33635318ceec2c5975](https://github.com/Polymarket/rs-clob-client-v2/tree/2a608dbbc5884be7076e2b33635318ceec2c5975) | The official CLOB client with `clob,ws` and an optimized Cargo build. `serde_json::from_str::<WsMessage>` constructs the tagged variant, integer IDs and Rust decimals. |
| [TypeScript](decode.mjs) | [4e6c363532876956054865efe5648f4b5e4e2f93](https://github.com/Polymarket/ts-sdk/tree/4e6c363532876956054865efe5648f4b5e4e2f93) | Node runs the compiled unified SDK binding used by its CLOB socket. `JSON.parse` followed by `MarketEventSchema.safeParse` validates the envelope and maps field names. This is an internal binding at this revision. |
| [Python](decode.py) | [8d7f6a75524375a5fcbf08cea9d137c0d262021a](https://github.com/Polymarket/py-sdk/tree/8d7f6a75524375a5fcbf08cea9d137c0d262021a) | The unified Python SDK uses `json.loads` and `parse_market_event`. This builds Pydantic models, decimal quantities and timestamps. |

## Peak memory and startup

| SDK | Peak RSS (MiB) | Startup (ms) |
| --- | ---: | ---: |
| Blood | 1.51 (1.45–1.51) | 1.126 (0.742–1.612) |
| Go* | 12.06 (11.82–12.64) | 3.823 (3.046–6.743) |
| Rust | 1.52 (1.48–1.57) | 1.304 (1.151–3.306) |
| TypeScript | 67.39 (66.39–68.07) | 190.292 (172.919–433.684) |
| Python | 63.65 (63.45–63.92) | 1,143.218 (1,000.178–1,426.020) |

Lower values mean less memory or less time. Each cell gives the median and the range across 15 fresh processes. A [small Linux launcher](measure.c) calls `posix_spawn` and `wait4`. Peak resident memory is the kernel’s high-water figure for the full decoding workload, converted from KiB to MiB. This metric includes runtime libraries and allocator behavior. Keeping network connections open would add other costs.

A separate launch per round measures wall time from immediately before process creation through a successful exit after the program writes a ready marker. The same adapter loads its runtime and imports, without opening an input file. Node loads the subscription bindings. Python imports the market event module and its parent packages. Installed dependencies and bytecode caches may be warm. The operating system page cache is left in place. No client connects to a service.

## Native development builds

| SDK | Clean (s) | Unchanged (ms) | Edit (ms) | Disk (MiB) |
| --- | ---: | ---: | ---: | ---: |
| Blood | 3.87 (3.39–4.16) | 39.2 (38.7–40.5) | 504.3 (488.8–526.9) | 20.2 (20.2–20.2) |
| Go* | 41.21 (39.74–43.43) | 151.9 (146.8–161.6) | 1,618.9 (1,042.4–1,651.0) | 141.4 (141.4–141.4) |
| Rust | 146.00 (142.12–154.67) | 383.2 (380.3–397.5) | 3,121.5 (2,982.6–3,238.2) | 1,170.8 (1,170.8–1,170.8) |

The three native programs use the same sources as the runtime test. Each trial starts in a fresh directory, with the SDK sources and all dependencies downloaded. We run three trials per language and rotate the order. Values are medians with the full range in parentheses. Lower is better.

1. A clean build starts with an empty compiler cache.
2. An unchanged rebuild repeats the command against the same target.
3. The edit changes a literal in the consumer from `ready-a` to `ready-b`. A second rebuild must print the new marker.

The harness executes the program after every build, outside the timer. It checks the marker and binary hashes. Disk usage is the allocated space reported by GNU `du -s -B1` for the cache and output directory together after the edit. A hard link counts once. Tools, source trees and downloaded packages are excluded. Development profiles, debug information and dependency graphs differ. Node and Python import installed packages here, so their launch costs appear in the preceding table.

| Consumer | Command | Cache |
| --- | --- | --- |
| Blood | `blood --frozen build --dev measure.main` | Empty `BLOOD_CACHE_DIR`, prepopulated `BLOOD_PKG_CACHE` |
| Go | `go build -mod=readonly` | Empty `GOCACHE`, external cache disabled and `-a` on the first build |
| Rust | `cargo build --frozen --features clob,ws --bin sdkdecode` | Empty `CARGO_TARGET_DIR`, Cargo development profile |

## Replay missing and duplicate updates

This is a correctness check. It runs independently of the five-SDK timings. Install the [pinned Blood compiler](../CONTRIBUTING.md#set-up-the-compiler-once) and fetch the locked packages first. Use Python 3.12 for a repeatable sequence from the same seed. No other SDK is needed.

```bash
python3 -B benchmarks/verify-books.py --markets 1 --seed 42
python3 -B benchmarks/verify-books.py --markets 40 --seed 42 --seed 721
```

The [generator](verify-books.py) represents each market with a single dictionary per side. It uses integer prices in thousandths and quantities in millionths. The second outcome reverses sides at `1 − price`. Each initial book contains 64 bids and 64 asks in venue order. Updates replace the quantity at a price, insert a new price or delete it with size zero.

The [Blood consumer](books.blood.in) uses the SDK sources in the current checkout. It passes each frame to `LiveBooks.ingest`. For every asset on every frame, the runner checks the book state, epoch, sequence, timestamp, level counts, best prices and sizes against the generator. It accepts a book at exactly 30 seconds old and rejects a future timestamp or an age of 30,001 milliseconds.

The runner checks all opening levels. After every market update it compares every available rank on **both outcomes** immediately. This catches a bad size far below the best price even if the next snapshot fixes it. A separate file tells the consumer which pair to inspect. It contains no prices or quantities. The runner checks all books again at the end and verifies that disconnect clears both sides, timestamps and cursors. The first discrepancy reports the seed, frame or final check, and first differing value.

The test exercises 32 rounds in a shuffled market order. Each change includes one, two or three pairs of edits, with either outcome first. A loss case withholds an entire change and delivers the next one. The reader must clear both books, ignore stale snapshots and stay empty until each outcome receives its own snapshot. A late duplicate after recovery must leave the result unchanged. Every other immediate duplicate has a timestamp one minute later. The original timestamp must still govern freshness. Read [the sequence example](../docs/streams.md#when-a-missing-update-becomes-visible) for the difference between freshness and continuity.

Use `--markets` from 1 through 64. Each `--seed` adds one scenario to the same build. The default uses seed 42 with 40 markets. Its JSON line reports 1,650 input frames, 132,000 book checks, 369,357 rank checks and 9,092 final levels on Python 3.12.14. The width and edit counters describe the generated changes before withholding or repeating frames. `frames` counts every delivered frame including heartbeats and duplicates. The `retimed` counter is a subset of `duplicates`. The runner works in a temporary directory and removes it on exit.

When scripting, read one JSON object per seed from stdout and check the exit status. Compiler diagnostics go to stderr. The `seed` is a decimal string so a JSON reader can replay large values exactly. A failure stops the run before it emits a result for the failing seed.

## Compare decoded market events

Use this optional check to separate a decoder disagreement from a book update problem. Prepare [the two pinned reference SDKs](../CONTRIBUTING.md#compare-against-upstream), including the built TypeScript bindings and the Python virtual environment in editable mode. Run from a trusted checkout with the locked Blood dependencies already fetched.

```bash
python3 -B benchmarks/compare-events.py --sdk f4baa6f1a3a222b6f781eae79efe2b8339835091 --upstreams ../ts-sdk ../py-sdk
```

The command emits one JSON report after all comparisons pass. `--sdk REV` selects a local Blood commit. The default is `HEAD`. The checkout supplies the runner, fixtures and locked benchmark package. For strict network isolation on Linux, prefix the command with `bwrap --die-with-parent --unshare-net --bind / / --dev /dev --`.

- `fixtures` covers all seven known public CLOB event types from [the shared fixtures](../fixtures/clob_stream.json). `synthetic` covers the 64-market scenario with seed `20261229`.
- Add `--tape /path/to/market.ndjson` for a local recording. Feed **only public CLOB market text**. Use one complete text frame per line, including JSON arrays or literal `PONG`. Keep recordings outside the repository. Heartbeats are counted separately.
- [Blood](market-events/project.blood.in) checks its strict and live projections against each other. [TypeScript](market-events/project.mjs) uses `MarketEventSchema`. [Python](market-events/project.py) uses its CLOB protocol parser. Output preserves sibling order. Missing or extra events and differing fields fail the run.
- For each asset with a snapshot, Blood also replays the entire recording through both `LiveBooks.ingest` and `parse_market_batch` followed by `apply_batch`. After every message, including heartbeats, it compares the state, sequence, timestamp, market metadata and every bid and ask. This catches changes below the best price. Recordings without snapshots still run the event comparison.
- The comparison includes event kind, market, condition and time. It checks all book levels, change rows, cursors, legacy hashes and selected metadata, including the assets and outcomes of a new listing. It also checks the decoded book and price change fields against the source frame, including sequence values, optional hashes, the negative risk flag and unrounded decimal strings. Known trade sides are compared in uppercase.
- `input_sha256` hashes the lines joined by LF with no final line break. `projection_sha256` hashes the ordered JSON rows. A field index on failure is zero-based in the projection for that event type. The runner writes the projections only in its temporary directory.
- `boundaries` covers 16 pairs of book and change events. It checks each SDK against [fixed expected rows](compare-events.py), including a frame counter unrelated to the book, an empty publisher, negative and non-integer counters, zero padding and prices wider than 18 decimal places. An unexpected field or a change in the set of differences fails the check.

The [TypeScript binding](https://github.com/Polymarket/ts-sdk/blob/4e6c363532876956054865efe5648f4b5e4e2f93/packages/bindings/src/subscriptions/clob.ts#L123-L145) and Blood omit the cursor above `9007199254740991`. The [Python parser](https://github.com/Polymarket/py-sdk/blob/8d7f6a75524375a5fcbf08cea9d137c0d262021a/src/polymarket/models/clob/market_events.py#L62-L84) keeps the integer. Only Python retains a nonempty legacy hash outside the 40-character lowercase hexadecimal format. `boundaries.differing_python_frames` identifies the four synthetic frames with these differences. Each includes a snapshot and one change. The other comparison groups, including a supplied recording, require identical projected rows.

This checks successful decoding of known events. For malformed input, dropped siblings, unknown event types and documented differences between clients, see [the fixture comparisons](../docs/parity.md#reading-the-comparison-results). For continuity, removals and recovery use [the integer book model](#replay-missing-and-duplicate-updates).

## Compare two releases on 64 markets

The [replay graph](../assets/campaign/polymarket-replay.png) compares [v0.1.2](https://github.com/bloodports/polymarket-sdk/commit/abfae02b14722b6db0caff18760102ab889c27b9) with [v0.1.3](https://github.com/bloodports/polymarket-sdk/commit/f4baa6f1a3a222b6f781eae79efe2b8339835091). Both SDK cores use the same standalone consumer, Blood 0.0.29 compiler and locked `uint` dependency. This isolates the SDK code from changes to the compiler and native transport. Both consumers read the same sequence of 2,645 frames covering 128 order books. The timer starts with JSON in memory and stops when `LiveBooks.ingest` returns. Exchange and network latency are outside this measurement.

In a separate [decoder check](#compare-decoded-market-events), Blood v0.1.3, TypeScript and Python agreed on the projected fields of all 2,712 events. To check that the comparison used the timed input, match `synthetic.input_sha256` in the comparison report to `tape_sha256` in the replay report.

The four latency rows cover the 2,432 price changes per pass. Allocations cover the whole pass, including snapshots and heartbeats. Each cell is a median over eight processes per release. The last column counts the paired trials in which v0.1.3 recorded a lower value.

| Measurement | v0.1.2 | v0.1.3 | v0.1.3 lower |
| --- | ---: | ---: | ---: |
| Price change p50 | 2.97 µs | 2.22 µs | 8/8 |
| Price change p95 | 4.45 µs | 3.33 µs | 8/8 |
| Price change p99 | 6.77 µs | 4.48 µs | 8/8 |
| Price change p99.9 | 77.20 µs | 68.07 µs | 5/8 |
| Allocations per replay | 11,964 | 6 | 8/8 |
| Bytes allocated per replay | 5,591,792 | 1,894,240 | 8/8 |

In this run, p50 was 25.4% lower and p99 was 33.8% lower. Across v0.1.3 processes, p99 ranged from 4.21 to 5.47 µs. Large snapshots still require temporary storage. The six allocations include work on the opening frame, and the whole replay allocated 66.1% fewer bytes. A first run with the same consumer, before a change to the reporting precision, measured 2.99 vs 2.16 µs at p50 and 61.25 vs 62.05 µs at p99.9. Extreme percentiles vary substantially on this shared host. The [raw samples](market-replay.json.gz) include every timed call. The [development study](../docs/market-performance.md) used a separate run and commit.

## Time individual updates on 64 markets

Run the [correctness replay](#replay-missing-and-duplicate-updates) first. Then choose a Linux logical CPU and two trusted local Git revisions. The example selects the v0.1.2 tag and the exact v0.1.3 SDK source commit. With no revisions specified, the [timing runner](compare-replay.py) compares the v0.1.2 SDK with `HEAD`.

```bash
python3 -B benchmarks/verify-books.py --markets 64 --seed 20261229
bwrap --die-with-parent --unshare-net --bind / / --dev /dev -- \
  python3 -B benchmarks/compare-replay.py --baseline v0.1.2 --candidate f4baa6f1a3a222b6f781eae79efe2b8339835091 \
  --cpu 3 --pairs 8 --out build/ingest.json.gz
python3 -B benchmarks/compare-replay.py --verify build/ingest.json.gz
```

The same [native consumer](replay.blood.in) and locked packages run on both sides. Use `--baseline` and `--candidate` to choose different SDK commits. The workload comes from the checkout that runs the command. Its source hashes, input hashes and every timed sample are in the compressed report. `--verify` recomputes the summary from the samples without building or timing anything.

A process reads the generated inputs into memory, warms up on four whole replays, then runs 31 more. It measures one call to `LiveBooks.ingest` at a time, with the clock reads in the same thread. This includes JSON decoding, validation, routing and book updates. Scheduling pauses can affect an individual call. Reading files, formatting output and checking final depth happen outside the timed calls.

- `all_changes` includes duplicates and updates during recovery. `changes_2`, `changes_4` and `changes_6` split these frames by the number of price rows. A message that updates both outcomes counts once.
- `initial` is the entire 128-book opening frame. `snapshot` and `snapshot_pair` are recovery messages. Heartbeats are counted separately.
- Within each process, the runner takes nearest-rank percentiles over the individual calls in each class. The table shows medians of those percentiles across processes. `lower` counts pairs with a smaller candidate value. The order alternates after a discarded warmup process on each side.
- `full_replay` reports the median sum of all call times, allocation counts, cumulative allocated bytes and buffer copies per complete pass. These bytes measure allocation traffic. See [peak memory](#peak-memory-and-startup) for a different measurement.

The consumer rejects lost events, checks the decoded count and requires every book to recover on each pass. The runner also compares the final ranked levels, including their decimal strings, to the integer model before accepting a process. See the [release comparison](#compare-two-releases-on-64-markets).

## From a WebSocket frame to a checked quote

The [latency chart](../assets/campaign/polymarket-quotes.png) starts with an entire unmasked server frame already in memory. The [Blood reader](quotes/reader.blood.in) decodes RFC 6455 framing, validates UTF-8, applies both edits and calls `checked_pair_view` with zero permitted age. The clock stops when the quote is available to its consumer. A wrong sequence, price, size or dropped event fails the trial. The check covers 64 binary markets with 128 levels per book. The test excludes network transit, TLS, order processing and exchange latency.

| Path | What runs inside the interval | Logical CPUs |
| --- | --- | ---: |
| Direct | `LiveBooks.ingest` and the quote check run on the caller’s thread. This measures the core used by `BookStream`. It excludes the socket driver, heartbeat and observer. | 1 |
| Shared | A producer calls `SharedFeed.receive_reusing`. A separate reader drains a bounded `StreamWatch` with `LiveBooks.read`. The producer waits for an acknowledgement after every edit pair. | 2 |
| Shared burst | The same queue receives 64 frames per acknowledgement. All 64 use the burst’s arrival time, so the latency includes work on earlier frames and queueing. | 2 |

The [driver](compare-quotes.py) discards a trial per mode and revision. It then alternates the two revisions in 12 paired runs and rotates the first mode every two runs. Each process warms up on 2,048 edits to pairs of books, then checks 32,768 more. The [input generator](quotes/inputs.py) varies the publisher ID by market, alternates the order of the two rows and changes both quantities on every frame. Each column shows the median of 12 process percentiles, calculated by nearest rank. The final column counts pairs in which the v0.1.3 latency was lower. The chart scales each comparison independently.

| Measurement | v0.1.2 | v0.1.3 | v0.1.3 lower |
| --- | ---: | ---: | ---: |
| Direct p50 | 2.37 µs | 1.85 µs | 12/12 |
| Direct p95 | 2.62 µs | 2.09 µs | 12/12 |
| Direct p99 | 3.73 µs | 2.97 µs | 12/12 |
| Direct p99.9 | 38.56 µs | 51.00 µs | 7/12 |
| Shared p50 | 12.92 µs | 12.55 µs | 6/12 |
| Shared p95 | 19.65 µs | 19.93 µs | 5/12 |
| Shared p99 | 55.71 µs | 55.87 µs | 5/12 |
| Shared p99.9 | 217.24 µs | 209.92 µs | 5/12 |
| Shared burst p50 | 186.01 µs | 167.31 µs | 6/12 |
| Shared burst p95 | 409.81 µs | 356.33 µs | 8/12 |
| Shared burst p99 | 545.41 µs | 436.97 µs | 7/12 |
| Shared burst p99.9 | 1,866.36 µs | 1,574.40 µs | 7/12 |

Direct p50 and p99 fell by 21.9% and 20.3% respectively. Both fell in all 12 pairs. **Direct p99.9 rose 32.3%** even though seven pairs improved. Its per-process values spanned 21.98–373.38 µs on v0.1.2 and 21.51–81.42 µs on v0.1.3. Comparing the two medians and counting pairwise improvements can give different results.

Shared p99 was essentially unchanged at one frame per acknowledgement (+0.3%). The 64-frame burst median p99 fell 19.9%, with seven of 12 pairs improving. Individual v0.1.3 burst p99.9 values ranged from 0.53 to 55.53 ms. Measure under your own scheduling and queue load before choosing a reader.

Use the [lossless nanosecond histograms](quote-latency.json.gz) for all percentiles, ranges, maxima, process orders and input hashes. To repeat the measurement, select two available logical CPUs. The first is also used alone for the direct path.

```bash
mkdir -p build
python3 -B benchmarks/compare-quotes.py --check-recovery --candidate f4baa6f1a3a222b6f781eae79efe2b8339835091
bwrap --die-with-parent --unshare-net --bind / / --dev /dev -- \
  python3 -B benchmarks/compare-quotes.py --baseline v0.1.2 --candidate f4baa6f1a3a222b6f781eae79efe2b8339835091 \
  --cpus 3,2 --pairs 12 --out build/quotes.json.gz
python3 -B benchmarks/compare-quotes.py --verify build/quotes.json.gz
```

### Time the dedicated reader

A [second experiment](compare-dedicated.py) compares the direct paths with [`BookStream`](../docs/streams.md#run-a-dedicated-book-reader). Each of five logical CPUs ran 12 groups of three processes. One process ran at a time, pinned to one CPU. Each path occupied each position in the order four times per CPU. The inputs, warmup, quote checks and timing boundaries match the primary direct test.

The [dedicated consumer](quotes/dedicated.blood.in) also calls `BookStream.poll` and `BookStream.receive`. Those calls check heartbeat and snapshot deadlines. Every quote has a valid sequence and arrives before the heartbeat is due. This measures normal operation. The callback, socket and TLS are outside the test.

| Reader | p50 | p95 | p99 | p99.9 |
| --- | ---: | ---: | ---: | ---: |
| v0.1.2 direct | 2.374 µs | 2.734 µs | 3.971 µs | 57.050 µs |
| v0.1.3 direct | 1.843 µs | 2.073 µs | 2.869 µs | 46.365 µs |
| v0.1.3 BookStream | 1.883 µs | 2.223 µs | 3.075 µs | 50.181 µs |

Each cell is the median of 60 process percentiles. Direct p99.9 fell in this experiment and rose in the primary 12-pair run. Against v0.1.2, v0.1.3 direct recorded a lower p50 in 60 of 60 comparisons, a lower p99 in 56 and a lower p99.9 in 43. Compare the [per-CPU histograms](book-stream.json.gz) with the primary results above. Scheduling pauses affect the rarest events. A difference between median percentiles cannot predict the latency of a particular connection.

The verification command needs only Python. For new measurements, substitute available CPU numbers and choose an unused path.

```bash
python3 -B benchmarks/compare-dedicated.py --verify benchmarks/book-stream.json.gz
bwrap --die-with-parent --unshare-net --bind / / --dev /dev -- \
  python3 -B benchmarks/compare-dedicated.py --baseline v0.1.2 --candidate f4baa6f1a3a222b6f781eae79efe2b8339835091 \
  --cpus 0 1 2 3 4 --out build/book-stream.json.gz
```

### Check recovery and a stalled reader

The [recovery consumer](quotes/recovery.blood.in) skips 64 frames and reads the next revision for each market. `BookStream` invalidates both affected outcomes and requests one unsubscribe and one subscribe for the group. The test delivers one replacement snapshot per millisecond. Pairs stay unavailable until the second snapshot, from 2 ms for the first pair to 128 ms for the last. Next it disconnects, waits 37 ms and delivers a pair every 2 ms. The first pair returns at 39 ms and the last at 165 ms. These intervals are **injected by a test clock**. A real outage also depends on the server and connection.

In a separate test two subscribers first see all 128 opening books. One stops draining a queue of 128 messages. Its next read must report `StreamOverflow(128)` and invalidate its depth. The other reader must see all 34,816 edits in order, including warmup. A dropped revision or a stale published pair fails the check.

## Verify the reports

From the repository root, use a standard Python 3.12 installation. These checks need no package installation or network. They validate source digests, fixture generation, round order, counts, checksums, medians and ranges. They cannot independently certify the hardware or prove that a particular run took place.

```bash
python3 -B benchmarks/run.py verify benchmarks/runtime.json benchmarks/builds.json
python3 -B benchmarks/test_reports.py
```

## Repeat the run

Use a trusted Linux machine with Python 3.12 or newer, a C toolchain, GNU coreutils, Bubblewrap and unprivileged network namespaces. Use a full SDK checkout with the measured Blood revision in Git history. [Install Blood and fetch the locked packages](../CONTRIBUTING.md#set-up-the-compiler-once). Prepare the [TypeScript and Python worktrees](../CONTRIBUTING.md#compare-against-upstream) and the [Rust checkout and Cargo cache](../CONTRIBUTING.md#optional-rust-clob-cross-check). Leave the tracked TypeScript and Python sources at their pinned revisions. Use the pinned checkout’s Python virtual environment and the bindings compiled from the pinned TypeScript sources.

The reference host ran Blood 0.0.29, Rust and Cargo 1.88.0, Go 1.27.5, Node 24.22.3, pnpm 10.33.0 and Python 3.11.18 for the Python SDK. The orchestrator was Python 3.12.14. The JSON reports include the compiler and host versions. Use the [official Go download](https://go.dev/dl/) with its checksum. Install the additional community dependency outside this repository.

```bash
git clone https://github.com/GoPolymarket/polymarket-go-sdk.git ../go-sdk
git -C ../go-sdk checkout --detach cac8a46b94a89704a175b76df7ef4588b7607481
(cd ../go-sdk && go list -mod=readonly -deps ./pkg/clob/ws >/dev/null)
```

Confirm two available logical CPUs with `python3 -c 'import os; print(sorted(os.sched_getaffinity(0)))'`. Replace `3 2` below with that selection. The first CPU runs every timed decoder. Stop other CPU-intensive work on the selected CPUs. Each output file must be new. The first command measures runtime and the second measures development builds.

```bash
mkdir -p build
bwrap --die-with-parent --unshare-net --bind / / --dev /dev -- \
  python3 -B benchmarks/run.py runtime --cpus 3 2 \
  --go ../go-sdk --rust ../rs-clob-client-v2 --ts ../ts-sdk --py ../py-sdk \
  --out build/runtime.json
bwrap --die-with-parent --unshare-net --bind / / --dev /dev -- \
  python3 -B benchmarks/run.py builds --cpus 3 2 \
  --go ../go-sdk --rust ../rs-clob-client-v2 --out build/builds.json
python3 -B benchmarks/run.py verify build/runtime.json build/builds.json
```

Network isolation does not restrict access to local files. Only run trusted checkouts and compilers. The [driver](run.py) extracts native sources into temporary directories, keeping the original checkouts unchanged. Use `--rounds 1` for a smoke test. Compare measurements on the same host and keep the raw samples. The stored report tests require the full sample sizes.

## Rebuild the cards

The artwork uses the [project identity](../assets/README.md). The optional renderer needs Node and three locked development packages. These dependencies stay outside the Blood library. Run the commands from the repository root. The renderer verifies the recorded samples before drawing. Use the scripts in the same checkout as the reports. It writes 1024 × 1280 and 2048 × 2560 PNGs plus self-contained SVGs with outlined type.

```bash
npm ci --prefix benchmarks/cards --ignore-scripts --no-audit --no-fund
node benchmarks/cards/render.cjs benchmarks/runtime.json benchmarks/builds.json build/cards \
  --replay benchmarks/market-replay.json.gz --quotes benchmarks/quote-latency.json.gz
python3 -B benchmarks/cards/check.py benchmarks/runtime.json benchmarks/builds.json build/cards \
  --replay benchmarks/market-replay.json.gz --quotes benchmarks/quote-latency.json.gz
```

The last command checks 68 data labels and positions, four percentage changes, rounding, the logarithmic axis, the release labels and Go attribution. It also checks PNG dimensions and the embedded illustration. Omit `--replay` and `--quotes` from both commands to generate only the three cross-SDK charts.

The artwork’s CPU label and sample notes describe these recorded runs. The market replay must use the same compiler, CPU model and logical CPU as the decoding run, with only the loopback interface available. For measurements on different hardware or with a different sample count, update the label and matching checks in [the renderer](cards/render.cjs) together. All bars start at zero. The quote chart uses a separate scale for each pair of bars. The other charts use one scale per panel. Startup uses the labeled log axis. The timings in [the Blood benchmarks](../docs/performance.md) use a separate harness and different inputs.
