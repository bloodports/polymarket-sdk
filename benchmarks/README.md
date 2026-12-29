# Polymarket SDK comparison

Five decoders read the same synthetic public CLOB frames. This run used an AMD EPYC 9V74 on a shared Linux x86-64 machine. Runtime processes used one logical CPU. Native builds used two. The benchmark runs locally with networking limited to loopback. It uses no credentials, exchange calls or signing.

[Decoding](../assets/campaign/polymarket-benchmarks.png) · [Memory and startup](../assets/campaign/polymarket-memory-startup.png) · [Development builds](../assets/campaign/polymarket-builds.png) · [Runtime samples](runtime.json) · [Build trials](builds.json)

## Decoding

Each cell shows the median throughput across 15 processes, in **complete JSON frames per second**. A two-row update counts as one frame. A book counts once for all 128 levels. Higher rates are faster.

| Workload | Blood | Go* | Rust | TypeScript | Python |
| --- | ---: | ---: | ---: | ---: | ---: |
| Best bid and ask | 840,705 | 596,210 | 663,865 | 225,345 | 97,517 |
| Last trade | 735,222 | 512,723 | 581,957 | 202,563 | 86,231 |
| Paired price change | 352,484 | 191,642 | 353,748 | 102,453 | 52,379 |
| 128-level book | 41,678 | 18,297 | 23,961 | 13,538 | 3,230 |

\* Community GoPolymarket SDK. The three Polymarket references are linked below.

Read the paired price change as a close result. Rust’s median was 0.36% higher than Blood’s. Blood decoded more frames in 10 of the 15 individual rounds. Those observations can coexist because the table takes a separate median for each SDK. A round rotates the launch order and runs the programs at different times on a shared host. This sample does not establish a consistent winner on that workload.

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
| Best bid and ask | 789,762–1,394,953 | 372,422–681,270 | 640,024–1,049,116 | 218,732–354,630 | 67,077–112,503 |
| Last trade | 694,746–1,195,284 | 229,730–630,314 | 567,402–912,494 | 124,884–320,555 | 65,210–105,660 |
| Paired price change | 331,214–578,438 | 179,108–313,878 | 273,522–421,851 | 87,759–156,836 | 36,225–62,501 |
| 128-level book | 38,237–54,976 | 13,064–23,323 | 18,211–27,975 | 9,062–18,720 | 2,755–4,810 |

### What each adapter calls

| SDK | Exact revision | Decoding boundary |
| --- | --- | --- |
| [Blood](decode.blood.in) | [956a2adf489f793e4c75bb4e33d855701c595d55](https://github.com/bloodports/polymarket-sdk/commit/956a2adf489f793e4c75bb4e33d855701c595d55) | Blood 0.0.26 release build. Reuse a `MarketDecoder` and `MarketBatch` through `decode_into`. Decoded records own their strings. |
| [Go](decode.go) | [cac8a46b94a89704a175b76df7ef4588b7607481](https://github.com/GoPolymarket/polymarket-go-sdk/tree/cac8a46b94a89704a175b76df7ef4588b7607481) | Community GoPolymarket SDK. The standard JSON decoder populates the corresponding concrete `ws` event and an event type field. The harness selects a type per homogeneous batch and verifies every tag. Quantities remain strings. This excludes the socket's map conversion, extra marshal and dispatch. |
| [Rust](decode.rs) | [2a608dbbc5884be7076e2b33635318ceec2c5975](https://github.com/Polymarket/rs-clob-client-v2/tree/2a608dbbc5884be7076e2b33635318ceec2c5975) | The official CLOB client with `clob,ws` and an optimized Cargo build. `serde_json::from_str::<WsMessage>` constructs the tagged variant, integer IDs and Rust decimals. |
| [TypeScript](decode.mjs) | [4e6c363532876956054865efe5648f4b5e4e2f93](https://github.com/Polymarket/ts-sdk/tree/4e6c363532876956054865efe5648f4b5e4e2f93) | Node runs the compiled unified SDK binding used by its CLOB socket. `JSON.parse` followed by `MarketEventSchema.safeParse` validates the envelope and maps field names. This is an internal binding at this revision. |
| [Python](decode.py) | [8d7f6a75524375a5fcbf08cea9d137c0d262021a](https://github.com/Polymarket/py-sdk/tree/8d7f6a75524375a5fcbf08cea9d137c0d262021a) | The unified Python SDK uses `json.loads` and `parse_market_event`. This builds Pydantic models, decimal quantities and timestamps. |

## Peak memory and startup

| SDK | Peak RSS (MiB) | Startup (ms) |
| --- | ---: | ---: |
| Blood | 1.52 (1.50–1.58) | 1.151 (0.790–1.562) |
| Go* | 11.95 (11.79–12.95) | 4.551 (3.557–9.780) |
| Rust | 1.48 (1.46–1.59) | 1.648 (1.170–3.288) |
| TypeScript | 67.81 (66.72–68.87) | 233.299 (188.598–321.193) |
| Python | 63.74 (63.40–63.92) | 1,437.604 (1,234.918–2,119.414) |

Lower values mean less memory or less time. Each cell gives the median and the range across 15 fresh processes. A [small Linux launcher](measure.c) calls `posix_spawn` and `wait4`. Peak resident memory is the kernel’s high-water figure for the full decoding workload, converted from KiB to MiB. This metric includes runtime libraries and allocator behavior. Keeping network connections open would add other costs.

A separate launch per round measures wall time from immediately before process creation through a successful exit after the program writes a ready marker. The same adapter loads its runtime and imports, without opening an input file. Node loads the subscription bindings. Python imports the market event module and its parent packages. Installed dependencies and bytecode caches may be warm. The operating system page cache is left in place. No client connects to a service.

## Native development builds

| SDK | Clean (s) | Unchanged (ms) | Edit (ms) | Disk (MiB) |
| --- | ---: | ---: | ---: | ---: |
| Blood | 6.57 (4.94–8.04) | 53.0 (49.2–53.4) | 888.5 (878.4–1,868.8) | 20.3 (20.3–20.3) |
| Go* | 56.19 (52.82–59.67) | 232.6 (197.7–266.4) | 2,496.4 (2,084.8–2,671.6) | 141.4 (141.4–141.4) |
| Rust | 190.41 (186.84–193.20) | 492.4 (422.2–657.6) | 4,430.7 (4,393.8–4,685.6) | 1,170.8 (1,170.8–1,170.8) |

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
python3 -B benchmarks/compare-events.py --upstreams ../ts-sdk ../py-sdk
```

The command emits one JSON report after all comparisons pass. `--sdk REV` selects a local Blood commit. The default is `HEAD`. The checkout supplies the runner, fixtures and locked benchmark package. For strict network isolation on Linux, prefix the command with `bwrap --die-with-parent --unshare-net --bind / / --dev /dev --`.

- `fixtures` covers all seven known public CLOB event types from [the shared fixtures](../fixtures/clob_stream.json). `synthetic` covers the 64-market scenario with seed `20261229`.
- Add `--tape /path/to/market.ndjson` for a local recording. Feed **only public CLOB market text**. Use one complete text frame per line, including JSON arrays or literal `PONG`. Keep recordings outside the repository. Heartbeats are counted separately.
- [Blood](market-events/project.blood.in) checks its strict and live projections against each other. [TypeScript](market-events/project.mjs) uses `MarketEventSchema`. [Python](market-events/project.py) uses its CLOB protocol parser. Output preserves sibling order. Missing or extra events and differing fields fail the run.
- The comparison includes event kind, market, condition and time. It checks all book levels, change rows, cursors, legacy hashes and selected metadata, including the assets and outcomes of a new listing. It also checks the decoded book and price change fields against the source frame, including sequence values, optional hashes, the negative risk flag and unrounded decimal strings. Known trade sides are compared in uppercase.
- `input_sha256` hashes the lines joined by LF with no final line break. `projection_sha256` hashes the ordered JSON rows. A field index on failure is zero-based in the projection for that event type. The runner writes the projections only in its temporary directory.
- `boundaries` covers 16 pairs of book and change events. It checks each SDK against [fixed expected rows](compare-events.py), including a frame counter unrelated to the book, an empty publisher, negative and non-integer counters, zero padding and prices wider than 18 decimal places. An unexpected field or a change in the set of differences fails the check.

The [TypeScript binding](https://github.com/Polymarket/ts-sdk/blob/4e6c363532876956054865efe5648f4b5e4e2f93/packages/bindings/src/subscriptions/clob.ts#L123-L145) and Blood omit the cursor above `9007199254740991`. The [Python parser](https://github.com/Polymarket/py-sdk/blob/8d7f6a75524375a5fcbf08cea9d137c0d262021a/src/polymarket/models/clob/market_events.py#L62-L84) keeps the integer. Only Python retains a nonempty legacy hash outside the 40-character lowercase hexadecimal format. `boundaries.differing_python_frames` identifies the four synthetic frames with these differences. Each includes a snapshot and one change. The other comparison groups, including a supplied recording, require identical projected rows.

This checks successful decoding of known events. For malformed input, dropped siblings, unknown event types and documented differences between clients, see [the fixture comparisons](../docs/parity.md#reading-the-comparison-results). For continuity, removals and recovery use [the integer book model](#replay-missing-and-duplicate-updates).

## Time individual updates on 64 markets

Run the [correctness replay](#replay-missing-and-duplicate-updates) first. Then choose a Linux logical CPU and two trusted local Git revisions. By default the [timing runner](compare-replay.py) compares the v0.1.0 SDK with `HEAD`.

```bash
python3 -B benchmarks/verify-books.py --markets 64 --seed 20261229
python3 -B benchmarks/compare-replay.py --cpu 3 --pairs 8 --out build/ingest.json.gz
python3 -B benchmarks/compare-replay.py --verify build/ingest.json.gz
```

The same [native consumer](replay.blood.in) and locked packages run on both sides. Use `--baseline` and `--candidate` to choose different SDK commits. The workload comes from the checkout that runs the command. Its source hashes, input hashes and every timed sample are in the compressed report. `--verify` recomputes the summary from the samples without building or timing anything.

A process reads the generated inputs into memory, warms up on four whole replays, then runs 31 more. It measures one call to `LiveBooks.ingest` at a time, with the clock reads in the same thread. This includes JSON decoding, validation, routing and book updates. Scheduling pauses can affect an individual call. Reading files, formatting output and checking final depth happen outside the timed calls.

- `all_changes` includes duplicates and updates during recovery. `changes_2`, `changes_4` and `changes_6` split these frames by the number of price rows. A message that updates both outcomes counts once.
- `initial` is the entire 128-book opening frame. `snapshot` and `snapshot_pair` are recovery messages. Heartbeats are counted separately.
- Within each process, the runner takes nearest-rank percentiles over the individual calls in each class. The table shows medians of those percentiles across processes. `lower` counts pairs with a smaller candidate value. The order alternates after a discarded warmup process on each side.
- `full_replay` reports the median sum of all call times, allocation counts, cumulative allocated bytes and buffer copies per complete pass. These bytes measure allocation traffic. See [peak memory](#peak-memory-and-startup) for a different measurement.

The consumer rejects lost events, checks the decoded count and requires every book to recover on each pass. The runner also compares the final ranked levels, including their decimal strings, to the integer model before accepting a process. See [measured results](../docs/market-performance.md).

## Verify the reports

From the repository root, use a standard Python 3.12 installation. These checks need no package installation or network. They validate source digests, fixture generation, round order, counts, checksums, medians and ranges. They cannot independently certify the hardware or prove that a particular run took place.

```bash
python3 -B benchmarks/run.py verify benchmarks/runtime.json benchmarks/builds.json
python3 -B benchmarks/test_reports.py
```

## Repeat the run

Use a trusted Linux machine with Python 3.12 or newer, a C toolchain, GNU coreutils, Bubblewrap and unprivileged network namespaces. Use a full SDK checkout with the measured Blood revision in Git history. [Install Blood and fetch the locked packages](../CONTRIBUTING.md#set-up-the-compiler-once). Prepare the [TypeScript and Python worktrees](../CONTRIBUTING.md#compare-against-upstream) and the [Rust checkout and Cargo cache](../CONTRIBUTING.md#optional-rust-clob-cross-check). Leave the tracked TypeScript and Python sources at their pinned revisions. Use the pinned checkout’s Python virtual environment and the bindings compiled from the pinned TypeScript sources.

The reference host ran Blood 0.0.26, Rust and Cargo 1.88.0, Go 1.27.5, Node 24.22.3, pnpm 10.33.0 and Python 3.11.18 for the Python SDK. The orchestrator was Python 3.12.14. The JSON reports include the compiler and host versions. Use the [official Go download](https://go.dev/dl/) with its checksum. Install the additional community dependency outside this repository.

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

The artwork uses the [project identity](../assets/README.md). The optional renderer needs Node and three locked development packages. These dependencies stay outside the Blood library. Run the commands from the repository root. The renderer verifies both reports before drawing. It writes 1024 × 1280 and 2048 × 2560 PNGs plus self-contained SVGs with outlined type.

```bash
npm ci --prefix benchmarks/cards --ignore-scripts --no-audit --no-fund
node benchmarks/cards/render.cjs benchmarks/runtime.json benchmarks/builds.json build/cards
python3 -B benchmarks/cards/check.py benchmarks/runtime.json benchmarks/builds.json build/cards
```

The last command checks every printed number and bar or point position against the input, including rounding, the logarithmic scale and the Go attribution. It also checks PNG dimensions and the embedded illustration.

The artwork’s CPU label and sample notes describe these recorded runs. For measurements on different hardware or with a different sample count, update the label and matching checks in [the renderer](cards/render.cjs) together. Each bar chart starts at zero with one scale per panel. Startup uses the labeled log axis. The timings in [the Blood benchmarks](../docs/performance.md) use a separate harness and different inputs.
