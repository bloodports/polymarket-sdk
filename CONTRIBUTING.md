# Contributing

Start with one observable behavior. Pick a row in [the operation inventory](docs/methods.csv), write a fixture for the request or failing response, then exercise the public Blood function a consumer would call.

## Set up the compiler once

Use Linux x86-64, Linux arm64 or macOS arm64 with a native C toolchain, Bash, Git, curl, tar, shasum and Python 3. Blood **0.0.30** is pinned in the workspace. Use Clang 16 or later on x86-64. On arm64, use Clang 18 or later or Apple Clang 17 or later. Set `BLOOD_CC` to the compiler path when several versions are installed. The installer checks the official archive against the platform digest before extraction. It takes an unused destination.

```bash
toolchain="$(mktemp -d)/blood"
scripts/install-blood "$toolchain"
export PATH="$toolchain:$PATH"
blood --version
blood pkg fetch
```

Dependency setup needs network access. The ordinary local checks run offline once the package store is populated. No Polymarket account, wallet, RPC URL or secrets are needed.

## Run CI locally

```bash
scripts/ci
python3 -B benchmarks/test_reports.py
python3 -B benchmarks/verify-books.py --markets 5 --seed 42
```

This runs the operation inventory, frozen check, lint, tests, 64-seed property cases, example builds and library function coverage. Test verdict caching is disabled. The second command checks the recorded [five-SDK results](benchmarks/README.md) and their source digests with the standard library. The third compiles a standalone Blood reader and checks ten books after each simulated frame. Neither check measures timing or needs another SDK. To iterate on one change use `blood --frozen check` and `blood --frozen test`. Use `scripts/check` for the same checks and builds as the ARM runners.

On Linux, use `scripts/ci --isolated` to run with a loopback-only network namespace. Install [Bubblewrap](https://github.com/containers/bubblewrap) and populate the package cache first. The namespace keeps native tests on local peers working. The command stops if isolation cannot be established. It leaves access to the checkout, home directory and local sockets unchanged. Run only trusted source.

For the comparison run, set up the [reference SDKs](#compare-against-upstream) before starting isolation.

```bash
scripts/ci --isolated --upstreams ../ts-sdk ../py-sdk
scripts/parity --require-complete --json
```

The second command validates the local outputs again and emits a [compact summary](docs/parity.md#use-a-parity-report-from-an-agent) on success. A fresh checkout can run `scripts/parity --json` for the inventory without the upstream packages.

Run `scripts/check-consumer` in a Git checkout to test installation and the README example from an independent project. The default uses the current committed revision and redirects the two Git dependencies to the local repository. It will ignore uncommitted library changes. Blood can contact its package sources to resolve a first installation. After populating the cache for the selected revision, use `scripts/check-consumer --offline` to prohibit fetching. This standalone installation test is separate from the offline CI suite. Use `scripts/check-consumer --remote` to test the exact README pin from GitHub. Add `--frames` to check the optional Arrow dependency, wide exports and a custom consumer model. Use `--frames --print-manifest` to print the complete pinned manifest without invoking Git or Blood. Add `--public` to read Gamma and a CLOB order book. The default test suite uses an HTTP stub and recorded fixtures.

Local and remote installations both compile the [borrowed reads](examples/discover/levels.blood) and [strict callback examples](examples/discover/bench_callbacks.blood) and run their tests.

The consumer check also compiles the pooled and dedicated readers and exercises them against synthetic peers. Only `--pair direct`, `--pair proxy` or `--pair system-proxy` connects [both readers](docs/streams.md#read-a-live-pair) to live public streams. If none of the markets supplies fresh, aligned depth, the examples can time out. Keep those options out of CI.

The optional `--aws-lc` flag explicitly enables [native FFI in the disposable consumer](docs/clients.md#opt-in-to-aws-lc-in-a-consumer). Inspect `scripts/check-consumer --frames --aws-lc --print-manifest` before running it. With a trusted HTTP CONNECT proxy, `--aws-lc --pair proxy` exercises the AWS-LC WebSocket. The `system-proxy` example uses a different TLS channel.

### Install a local revision

To try an unreleased SDK from another project, generate its manifest from a trusted checkout. This uses the exact commit at `HEAD`. Commit any SDK edits you intend to test first. The example creates an empty project in a fresh directory.

```bash
project="$(mktemp -d)"
scripts/check-consumer --print-local-manifest > "$project/package.blood"
mkdir "$project/src"
cd "$project"
printf '%s\n' 'namespace quotes' 'test "one cent" { assert polymarket.Tick.table(.Cent).is_valid_price(polymarket.Price.parse("0.51")?) }' > src/grid_tests.blood
BLOOD_PKG_ALLOW_LOCAL=1 blood pkg lock
BLOOD_PKG_ALLOW_LOCAL=1 blood pkg fetch
blood --frozen check
blood --frozen test
```

Use `--frames` for Arrow or `--aws-lc` for the optional native TLS provider when generating the manifest. Local manifests and locks contain machine-specific file URLs. Keep them out of published projects. Use `--print-manifest` for the shared GitHub pin.

Batch small local commits before pushing. The hosted matrix checks the main branch and pull requests. Please include the compiler version, the commands you ran and any checks you skipped with the reason. Keep the Git history free of local compiler installations, dependency checkouts, captures with private headers and build products.

### Hosted runners

[GitHub Actions](.github/workflows/ci.yml) schedules all three jobs on [Blacksmith](https://docs.blacksmith.sh/blacksmith-runners/overview). Ubuntu 24.04 x86-64 runs the offline report check, the five-market replay and `scripts/ci`. Ubuntu 24.04 ARM64 and macOS 15 on Apple Silicon run `scripts/check`. Each job installs the pinned compiler, fetches the locked packages and disables test verdict caching. No Polymarket account or API key is needed. The larger cross-SDK comparison stays local.

Run [actionlint](https://github.com/rhysd/actionlint) from the repository root after editing the workflow. The [runner labels](.github/actionlint.yaml) allow it to check for typos. If a job stays queued, check that the [Blacksmith GitHub App](https://docs.blacksmith.sh/introduction/quickstart) has access to this repository and that the requested runner label is available. Check the platform name before changing a job name, since branch rules can refer to it.

For statement and explicit branch coverage, see [coverage instrumentation and reference runs](docs/coverage.md). To check TypeScript field paths offline, run `scripts/fields discovery/listMarkets signal`.

## Check a release build or sanitizer

The optional [runtime check](scripts/check-runtime) compares the names from `blood --frozen --json test --list` with an uncached default run. Since Blood 0.0.26 the listing omits engine choices. The actual execution identifies simulations that need the VM. Each requested mode runs those tests on the VM and the remaining tests on the native engine. The check fails on skipped, refused, cached, missing or duplicate results, a changed workspace or an unexpected engine or sanitizer.

```bash
scripts/check-runtime release asan ubsan
```

Run one test command per checkout. Overlapping Blood test runs can leave cases marked `superseded before execution`. If that happens, discard the incomplete run and repeat it alone. A separate checkout of the same commit works for concurrent runtime checks.

Use one mode to run it alone. The combined command shares the initial run. Blood's UBSan option checks C and Objective-C. The sanitizers leave interpreted test bodies outside their coverage. They cannot establish the safety of host signers, TLS or cryptography. Run benchmarks on an unsanitized release build.

## Replay a fixture

Resolve any [comparison row](docs/parity.md#trace-a-comparison-row) without a compiler using `scripts/lookup --fixture streams:11:ts --one --json`. The `standalone_argv` field runs the entire suite through Blood. Use the one-based row number to select the output.

For one suite, use `blood --frozen run discover.market_failures.main`. For several suites, build the [offline entry point](examples/discover/replays.blood) once. A fresh process per suite keeps the clock, stub queues and scheduler state independent.

```bash
mkdir -p build
blood --frozen build --dev discover.replays.main -o build/replays
scripts/lookup market_failures:66:ts --exact --json
build/replays market_failures > build/observed.txt
sed -n '66p' build/observed.txt
scripts/differences market_failures:66
```

The runner accepts only named, offline suites. Rebuild after changing source. A few tests use Blood's deterministic task provider for simulated relay waits, so the native build can warn about inline scheduling. The concurrent pool and socket tests use real workers where scheduling matters. Passing an optional cursor file to a query suite, for example `build/replays gamma_queries build/gamma_queries-cursors.json`, also verifies continuation bytes produced by the reference SDKs. Generate those files with the full comparison below.

A replay prints the observed result. Use `scripts/ci --upstreams ../ts-sdk ../py-sdk` to validate all reference outputs and update local evidence. Add a new comparison suite to both `discover.replays` and `scripts/compare`. The lookup tests reject a missing or surplus dispatch entry.

## Compare against upstream

Use the exact commits in [the matrix](docs/parity.md). Fetch the two reference checkouts outside this repository. For example, with Node 24, pnpm 10.33.0 and uv installed, run the following from the SDK root.

```bash
git clone https://github.com/Polymarket/ts-sdk.git ../ts-sdk
git -C ../ts-sdk checkout --detach 4e6c363532876956054865efe5648f4b5e4e2f93
git clone https://github.com/Polymarket/py-sdk.git ../py-sdk
git -C ../py-sdk checkout --detach 8d7f6a75524375a5fcbf08cea9d137c0d262021a
(
  cd ../ts-sdk
  pnpm install --frozen-lockfile --ignore-scripts
  pnpm --filter @polymarket/types --filter @polymarket/bindings run build
)
(cd ../py-sdk && uv sync --frozen --all-extras --all-groups)
scripts/ci --upstreams ../ts-sdk ../py-sdk
```

The optional comparison reads local fixtures and runs the reference implementations in their own environments. The package has no runtime dependency on Node, Python or Rust. Run `scripts/parity --require-complete` to check the release criterion. It intentionally fails while any operation lacks verification.

The [public event comparison](benchmarks/README.md#compare-decoded-market-events) also checks every level and change on a synthetic 64-market feed. It accepts a local recording of public market messages.

### Optional Python coverage

Run these checks on Linux after the `uv sync` step above. They require Python 3.12 or newer for the harness, Bubblewrap with user and network namespaces and the Python SDK's own locked environment.

```bash
scripts/coverage-python ../py-sdk --wallet-only
scripts/coverage-python ../py-sdk
```

The harness extracts the pinned Git object to a temporary directory. It runs `tests/unit` with the integration and metered markers excluded, branch coverage enabled and only loopback networking. Two upstream tests for the default deposit wallet make an implicit public relayer lookup. The [fixture provider](scripts/python_deployment_fixture.py) accepts one unsigned `GET /deployed` in each test and supplies the [recorded response shape](fixtures/relay_inspection.json). It checks the host, method, query, body and absence of authentication headers. It fails on unexpected, missing or duplicate lookups. No upstream source file changes. The short command runs just those two cases.

A successful full run writes `build/python-coverage.json`. Compare [the coverage counters](docs/coverage.md#reference-runs) separately from operation checks. Use an idle CPU for the reference suite's short real-time deadlines. Only run trusted local checkouts. The namespace limits networking, and the test process can still read the host filesystem.

### Optional Rust CLOB cross-check

The Blood tests replay a recorded Rust transcript of HTTP books and all seven public CLOB event types. To regenerate the reference in a temporary directory, install Rust 1.88.0 and Python 3.12 and populate Cargo's cache once. The comparison uses the exact Git object even if the working tree is on a different revision.

```bash
git clone https://github.com/Polymarket/rs-clob-client-v2.git ../rs-clob-client-v2
git -C ../rs-clob-client-v2 checkout --detach 2a608dbbc5884be7076e2b33635318ceec2c5975
(cd ../rs-clob-client-v2 && cargo fetch --locked)
scripts/compare-rust ../rs-clob-client-v2
```

The comparison runs offline. It checks ordered levels, decimal strings, all six tick sizes, identifiers, times and selected event fields. It includes a real book, synthetic boundary values and two invalid inputs. It does not compare the entire Rust SDK. Build artifacts go to `build/rust` or `CARGO_TARGET_DIR`.

## Change a protocol

1. Resolve the [pinned declarations](docs/parity.md#locate-an-upstream-declaration) with `scripts/lookup --context`. Locate the unified TypeScript action, binding and tests. Cross-check the corresponding Python cases. Resolve disagreements against the official API and record your decision. Preserve applicable attribution in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES).
2. Add the smallest synthetic or redacted public fixture that shows the behavior. Include an error path. For money, compare exact strings or integer units. For pagination include the terminal page and a repeated cursor. For streaming include a disconnect or a time advance under the test clock.
3. Keep request construction and decoding in `sdk/`. Put platform I/O in `native/`. Prefer a typed service when a platform primitive is missing. Update the inventory and the relevant consumer example.
4. Run the gate and inspect the staged diff. Include lockfile updates only for intentional dependency changes. Leave visibility, publishing and releases to the repository owner.

## Safety

Read [SECURITY.md](SECURITY.md) before touching auth, signing, wallet execution or streaming. Use offline doubles for every authenticated operation. Keep public smoke tests opt-in. Never use live orders, wallet transactions, real account credentials or asset transfers for development or CI.

Report security problems privately. For ordinary bugs include a small offline reproduction, platform, expected wire data, observed behavior and Blood version.

## Run local benchmarks

See the [measured workloads and tradeoffs](docs/performance.md) for an example report. Use `scripts/bench` on an idle machine after the correctness checks pass. It runs the native `blood --frozen bench` harness three times. Each run uses 41 timed batches per case with a 200 ms warmup and a 1,000 ms minimum target. The runner reports medians of the three run-level counters and keeps the raw Blood JSON under `build/bench.json`. Use `--save PATH` to preserve a baseline, `-k SUBSTRING` to filter benchmarks and `--cpu N` to pin a logical CPU on Linux.

The [benchmark source](examples/discover/bench.blood) exercises public, offline operations on synthetic messages. The 64-frame replay includes a 128-level snapshot and 63 ordered updates. Its iteration time covers the entire group. The p95 is calculated from batch averages. It is unsuitable for estimating individual-message latency or network round trips.

For a short run that skips the wrapper, use `blood --frozen bench examples/discover/bench.blood --samples 5 --min-ms 100`. The library and examples do not depend on Python.

### Compare market streams across revisions

The [64-market replay](benchmarks/README.md#time-individual-updates-on-64-markets) builds the core SDK twice with the current workspace's compiler and lockfile. Use it to compare any two compatible SDK commits.

For delivery through the native package, use two commits with the **same** workspace, grants, toolchain and lockfile. The market runner exports both SDKs, overlays one copy of the example sources and rejects unrelated changes. Only the libraries' own version numbers may differ in their manifests. It records Git revisions, source digests and individual runs. Choose a new output path each time.

The first four commands reproduce the historical v0.1.0 to v0.1.1 comparison with Blood 0.0.26 on your path. For newer comparisons, set both `--baseline` and `--candidate` to compatible local commits and use their pinned compiler. The example sources default to the candidate. Use `--workload` to select a different local revision.

```bash
python3 -B benchmarks/compare-market.py --candidate v0.1.1 --check-inputs
python3 -B benchmarks/compare-market.py --candidate v0.1.1 --cpu 3 -k '' --pairs 8 --out build/market.json
python3 -B benchmarks/compare-market.py --candidate v0.1.1 --delivery-cpus 2 3 --pairs 12 --out build/delivery.json
python3 -B benchmarks/compare-market.py --candidate v0.1.1 --delivery-cpus 2 3 --pairs 48 --out build/repeat.json
```

Use the current checkout's compiler for the single-revision benchmarks.

```bash
scripts/bench --views --cpu 3 --runs 8 --samples 31 --warmup-ms 80 --min-ms 350 --save build/views.json
scripts/bench -k clob_strict --cpu 3 --runs 8 --samples 31 --warmup-ms 80 --min-ms 350 --save build/strict.json
```

On Linux substitute available logical CPUs. Omit `--cpu` on platforms without affinity control. The two-worker comparison requires Linux. Run the commands separately on an idle host. Both sides get a discarded warmup, then the order alternates within an even number of pairs. A lower median with few pairwise wins can come from scheduling noise.

- The CPU comparison selects `clob_` by default. Use `-k clob_paired_` to isolate two-outcome ingestion or `-k ''` to include all CPU benchmarks. The 64-frame workload starts with both snapshots in a single frame. Then 63 updates each carry two rows, or six in the burst case. The alternating case flips the row order each update.
- The delivery comparison measures an in-memory producer, queue and live-book reader using `receive_reusing`. It reports latency per whole burst of 1 or 64 messages. The three dispatch workloads stop after the final enqueue and vary how many readers match.
- The [borrowed-read suite](examples/discover/levels.blood) compares two public APIs on a single checkout. Run it on v0.1.1 or later. The calculations consume the same values and reject lost precision.
- The [strict callback and inspection cases](examples/discover/bench_callbacks.blood) alternate between two valid frames on the same revision. They compare the one-off and reusable decoders in the same executable. Neither method can publish a valid prefix of a malformed array.

Before measuring [frame-to-quote latency](benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote), commit the library changes and run `python3 -B benchmarks/compare-quotes.py --check-recovery`. This tests `HEAD` against dropped edits, partial snapshots, a reconnect and queue overflow. Use `--candidate` for a different local commit. The injected outage durations test correctness. Keep them separate from measured wall time.

For p50, p95, p99 and p99.9 of **individual** `LiveBooks.ingest` calls, use the [64-market replay](benchmarks/README.md#time-individual-updates-on-64-markets). It separates two-, four- and six-row changes from snapshots. See [the development measurements](docs/market-performance.md) for the exact SDK revisions and limits.

### Check the effect of process scheduling

When a queue measurement varies widely, repeat the same executable before attributing the change to SDK code. On Linux, choose two available logical CPUs and a new output file.

```bash
python3 -B benchmarks/check-affinity.py --cpus 2 3 --blocks 24 --out build/affinity.json
python3 -B benchmarks/check-affinity.py --verify build/affinity.json
```

The [scheduling check](benchmarks/check-affinity.py) keeps `BLOOD_THREADS=2` and reuses the delivery benchmark with its decoder enabled. Each block tests both CPUs together and one CPU alone. For each setting it runs the baseline, candidate, candidate and baseline in that order. Half the blocks swap the two builds and start with the candidate. A group of eight blocks covers all combinations of mask order, starting build and single CPU. The default is one group. Both builds get a discarded run per CPU setting before recording.

Inspect `both` and `single` separately. The two `cpu_` sections split the same single-CPU runs by processor. Latency measures the full burst. The repeat ratio is the median of slower divided by faster for two launches of one executable under the same CPU restriction. Compare the repeat counts with the adjacent cross-build pairs before drawing a conclusion. See the [measurements](docs/market-performance.md#how-much-can-the-same-executable-vary) for an example.

### Time the subscription pool and reader

```bash
blood --frozen build discover.bench.main -o build/delivery
BLOOD_THREADS=2 build/delivery
scripts/bench-delivery --runs 9
scripts/bench-delivery --runs 9 --reuse
```

[The delivery benchmark](examples/discover/delivery.blood) uses one pool, a synthetic public source in a worker and a reader maintaining a 128-level live book. It waits for the reader to acknowledge each burst. It warms with 1,024 messages including a snapshot, then measures 32,768 deltas. It fails on loss, timeout or wrong sequence. Neither network I/O nor signing is involved.

Each output line is a JSON object. `burst` is the number of messages per timed interval, either 1 or 64. Timing starts immediately before the producer calls `SharedFeed.receive` on the first wire string and ends after the consumer applies the final message through `LiveBook.read`. The p50, p95, p99 and maximum are nearest-rank **whole-burst** nanoseconds. Elapsed time includes the acknowledgements between bursts. Calculate throughput as `messages × 1,000,000,000 / elapsed_ns`. Avoid comparing these readings directly with the isolated benchmark's batch averages.

### Time one socket with many readers

```bash
scripts/bench-delivery --fanout --runs 9
scripts/bench-delivery --fanout --changes 2 --runs 9
scripts/bench-delivery --fanout --changes 6 --runs 9
scripts/bench-delivery --pressure --runs 9
```

[The fan-out benchmark](examples/discover/fanout.blood) uses one market socket and 1, 16, 128 or 512 independent watches. Each queue has one slot. In the `all` cases every watch matches the frame. In the `last` cases only the newest watch matches it. The other watches follow an unrelated token.

The default sends one price change per message. Use `--changes 2` for one edit on each outcome at a common market sequence. Use `--changes 6` for three consecutive paired edits in one message. The broadcasts mix readers of the first outcome, the second outcome and both. A matching reader receives the entire message exactly once, including any other token’s updates.

Timing starts immediately before `SharedFeed.receive_reusing` and stops on return. For each frame the consumer checks every token, side and sequence at each matching watch and verifies that the others are open and empty. The next frame waits for all checks. These checks and the subscription setup fall outside the interval. Each case warms up with 64 updates and measures 1,024 more. A run at one width checks 675,840 deliveries across 7,168 measured frames. The p50, p95 and p99 use nearest rank. On Linux, add `--cpus A B` to limit the run to two logical CPUs.

The [pressure test](examples/discover/pressure.blood) first retires a previous watch. It times subscription of 16, 128 or 512 readers with prebuilt topics, then two separate paired updates. Every watch follows both sides. The `distinct` case adds a different third token to each filter. The first update fills every one-slot queue. The last reader has two slots. On the next update every other reader must close with its own `StreamOverflow(1)` and the last must retain both complete revisions in order. This stress case measures one simultaneous loss of readers per run. It cannot estimate a normal per-frame p99.

Use the same Blood version and benchmark source on both sides of a comparison. Alternate the order of runs, include the single-reader case, and record any regressions alongside gains.

### Check depth across missed frames

Run `python3 -B benchmarks/verify-books.py --markets 40 --seed 42 --seed 721` after changing sequence handling, level order, duplicate suppression or recovery. The [offline replay](benchmarks/README.md#replay-missing-and-duplicate-updates) builds a Blood consumer using this checkout. It compares every observed quote with an independent integer model.

To include the heartbeat and recovery checks of `BookStream`, use the [dedicated reader benchmark](benchmarks/README.md#time-the-dedicated-reader). The report retains per-CPU histograms. Verify it with `python3 -B benchmarks/compare-dedicated.py --verify benchmarks/book-stream.json.gz`.

### Compare five SDKs

Follow the [benchmark guide](benchmarks/README.md) to reproduce CLOB decoding, process startup and native development builds. Pin the workload and SDKs before changing either code or hardware. Keep the original reports alongside any new results. The workflow checks the stored samples and never runs a speed contest on shared CI workers.

## Check the tick-table drafts

The default offline tests run the Blood [fixture consumer](examples/discover/tick_grid.blood).
For a three-way comparison, use separate TypeScript and Python working trees at
the [draft pins](docs/parity.md#reference-pins). Fetch the pull request heads
and verify each SHA before installing dependencies. Use the pinned package managers
and lockfiles in those trees. Keep the ordinary comparison on the stable pins.

```bash
scripts/compare-ticks ../ts-ticks ../py-ticks
```

The command requires Node with the TypeScript checkout's pnpm-installed `tsx`
loader and the Python checkout's `.venv/bin/python`. Pass `--interpreter PATH`
to select an existing interpreter with those dependencies. It checks both commits,
replays the same fixture in all three SDKs and fails on the first difference.
No exchange connection, keys or signer are involved.
