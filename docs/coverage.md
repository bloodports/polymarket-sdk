# Test coverage

Run `scripts/ci` from the repository root. This checks every library function for actual execution, using a temporary instrumented copy of `sdk/`, `native/` and `frames/`. It includes private helpers and service implementations. It compares the count with `blood map` and an independent count of layer and trait methods. Unreached entries or a mismatched inventory fail the gate. Tests and example programs drive the libraries but are excluded from the denominator.

## Check type and ownership boundaries

`scripts/type-contracts` asks the pinned compiler to reject [invalid consumer definitions](../scripts/rejected.blood.txt) in a temporary workspace. The check matches every function to its expected diagnostic. It fails on an unexpected success or a stray error, including a missing import. It never runs those definitions.

The negative cases cover leaked groups, pools and readers, double close, consuming a borrowed handle, confusing asset and condition IDs, forged assets, decimals and signed orders, converting unsigned orders directly to signed orders, out-of-range literal page sizes and retry counts, missing transport, TLS and signer effects, and borrowed books, levels or quotes used after mutation or after their owner goes out of scope. The dedicated reader cases reject borrowed quotes across a receive, book views retained across a disconnect, and missing observer, connection or TLS providers. Validate runtime input with the corresponding parser or refinement's `.check` method. For example, use `PerpsDepth.check(n)` to check a depth from configuration.

## Guard allocations in the hot path

The private test wrappers in [levels.blood](../examples/discover/levels.blood) and [bench_pairs.blood](../examples/discover/bench_pairs.blood) set Blood budgets of zero heap allocations and zero buffer copies. The read tests check a borrowed scan of 32 long decimal sizes, a paired quote with wire-decoded IDs and midpoint and spread calculations on two padded CLOB prices. The [decimal tests](../sdk/decimal_tests.blood) check long operands that share a prefix. The stream test warms both books and the decoder, reloads the snapshot, applies one change frame, then checks 62 more frames of two or six changes. The rows keep their token order and epoch and have no legacy hash. Setup runs outside both budgets.

The [indexed reader tests](../sdk/indexed_ingest_tests.blood) also cover a two-sided edit and a checked quote with long asset IDs, plus alternating publisher UUIDs after warmup. The [borrowed payload test](../sdk/book_payload_tests.blood) enforces both budgets on a warmed `BookStream.receive_bytes` call. It overwrites the input buffer and then checks the retained book. WebSocket framing, TLS and socket reads sit outside that measurement.

```bash
blood --frozen test -k 'zero allocation budget' -k 'warmed paired changes' -k 'decimal ordering compares' \
  -k 'warmed two-sided quotes' -k 'alternating publisher UUIDs' -k 'a borrowed text payload may be reused'
```

These budgets cover specific synthetic inputs. Reordered tokens, new publishers, legacy hashes, growing depth, snapshots and owned return values can allocate. The budget annotations apply only to test functions. They do not add traps or counters to a consumer build.

## Inspect missed paths

Blood 0.0.30 has no built-in source coverage command. For a more detailed local run, use Python 3.12 or newer and a sibling checkout containing Blood's official release. Dependency setup is described in [CONTRIBUTING](../CONTRIBUTING.md).

```bash
git clone --branch v0.0.30 --depth=1 https://github.com/anomalyco/blood.git ../blood
scripts/statement-coverage ../blood
```

This optional command exports [the pinned Git object](https://github.com/anomalyco/blood/tree/c28f09053cb2fdabfd3bd6ee6aa8222ad3614309) into a temporary directory. It builds [the scanner](../scripts/coverage_points.blood) there against the official parser. It runs the suite in a separate disposable directory with the compiler's default engine selection and cached verdicts disabled. Empty blocks contribute no implicit unit expression to the statement count. The report goes under the SDK's ignored `build/` directory. After setup the run works offline.

| Counter | What earns a hit |
| --- | --- |
| Entry | The function, layer method or trait implementation body starts running. |
| Statement | Execution reaches a written block statement, a binding or the final expression of a nonempty block. Synthetic continuation blocks from `let` and `defer` share their first statement's offset and are counted once. |
| Arm | A written `if`, `else`, `let else`, `match` or `catch` branch runs. This includes single-expression arms. Implicit fallthrough, compiler-inserted error propagation, short-circuit operands and individual condition combinations are outside this metric. |

The local thresholds are 100% entry, 90% statement and 80% written arms. A statement hit records entry, even if a nested expression then fails. Inspect the misses in `build/statement-coverage.json`. Positions include a one-based line and zero-based byte offsets into the original file. For example, to find untested paths in the WebSocket transports, run

```bash
python3 - <<'PY'
import json
with open("build/statement-coverage.json") as source:
    sites = json.load(source)["sites"]
for site in sites:
    if not site["hit"] and site["path"] in ("native/feeds.blood", "native/stream.blood", "native/book_stream.blood"):
        print(site["path"], site["line"], site["role"])
PY
```

Instrumentation adds diagnostic output and changes scheduling. In a previous run, teardown raced a final write notification and reached one additional statement and branch body. Concurrent paths can change these counts slightly between runs. Always run the ordinary uninstrumented tests too. Use uninstrumented builds for timing. Report implementation coverage independently of the [operation inventory](methods.csv) and [fixture comparisons](parity.md).

## Reference runs

These local baselines use the [pinned revisions](parity.md) and each SDK's own test suite on x86-64 Linux. The projects expose different public surfaces. Their coverage tools count different units. Percentages are useful for identifying coverage gaps within each project. Use the [cross-SDK comparisons](parity.md#verify-the-results) to inspect behavioral differences. Coverage alone cannot establish equivalence.

| Code | Passing tests | Function coverage | Additional counters |
| --- | ---: | ---: | --- |
| TypeScript unified SDK | 1,473 | 1,415 / 2,232 (63.39%) | V8 statements 5,701 / 7,906 (72.10%), branches 2,158 / 3,531 (61.11%), lines 5,557 / 7,689 (72.27%) |
| Python unified SDK | 3,531 | 1,945 / 2,350 (82.77%, proxy) | coverage.py statements 18,294 / 20,553 (89.01%), branches 3,445 / 4,552 (75.68%) |
| Rust CLOB v2 | 570 | 764 / 918 (83.22%) | LLVM lines 5,519 / 6,557 (84.17%) |
| Blood at [956a2ad](https://github.com/bloodports/polymarket-sdk/commit/956a2adf489f793e4c75bb4e33d855701c595d55) | 896 | 2,417 / 2,417 (100.00%) | Block statements 13,591 / 13,908 (97.72%), written arms 4,875 / 5,356 (91.02%) |
| Blood development at `e840775` | 932 | 2,462 / 2,462 (100.00%) | Block statements 13,761 / 14,079 (97.74%), written arms 4,952 / 5,427 (91.25%) |
| Blood v0.1.2 at [e017500](https://github.com/bloodports/polymarket-sdk/commit/e017500e4d57db3117c4ed4f0063930edf796391) | 938 | 2,462 / 2,462 (100.00%) | Block statements 13,761 / 14,079 (97.74%), written arms 4,952 / 5,427 (91.25%) |
| Blood v0.1.3 at [f4baa6f](https://github.com/bloodports/polymarket-sdk/commit/f4baa6f1a3a222b6f781eae79efe2b8339835091) | 961 | 2,491 / 2,491 (100.00%) | Block statements 14,052 / 14,383 (97.70%), written arms 5,048 / 5,534 (91.22%) |
| Blood v0.1.4 at [b410959](https://github.com/bloodports/polymarket-sdk/commit/b410959ae5778d09db7c2588779e4cfb1ba29724) | 979 | 2,531 / 2,531 (100.00%) | Block statements 14,278 / 14,619 (97.67%), written arms 5,123 / 5,620 (91.16%) |

On Blood 0.0.30, [the runtime checks](../CONTRIBUTING.md#check-a-release-build-or-sanitizer) passed in release, AddressSanitizer, UndefinedBehaviorSanitizer, guard and guard-underflow modes. Every run used 972 native tests and seven tests that require the VM. All 44 invalid consumers were rejected. A separate uncached run with `blood --frozen test --seeds 1024` passed all 99 properties across 101,376 generated cases. The [tick-table draft comparison](../CONTRIBUTING.md#check-the-tick-table-drafts) adds 38 price cases and 16 malformed tables outside the stable upstream counts.

For v0.1.4, Linux ARM64 under QEMU 10.0.13 reproduced all 78 x86-64 comparison transcripts (2,947 rows), 23,408 order calculations, 54 draft grid cases and both offline book examples byte for byte. Across both targets, the regular and dedicated readers passed 64 local TLS cases with the two providers. These used temporary certificates and tested P-256 and RSA, hostname and issuer rejection, and both directions of a normal close. For Apple silicon the local check covered cross-compilation of seven consumers to Mach-O objects only. Linking and execution still require macOS.

The v0.1.3 run on Blood 0.0.29 included 95 properties at 64 seeds each and 41 rejected programs. A separate uncached `blood --frozen test --seeds 1024` passed all 97,280 generated cases. The [recovery check](../benchmarks/README.md#check-recovery-and-a-stalled-reader) also verifies that one stalled subscriber cannot block the other.

For v0.1.3, the release, AddressSanitizer, UndefinedBehaviorSanitizer, guard and guard-underflow runs each passed 954 native tests and seven VM tests without cached verdicts. [Run the same modes locally](../CONTRIBUTING.md#check-a-release-build-or-sanitizer) with `scripts/check-runtime release asan ubsan guard guard=underflow`.

For v0.1.3, the Linux ARM64 binaries under QEMU 10.0.13 matched x86-64 byte for byte on 78 fixture transcripts (2,947 rows), 23,408 order calculations and both offline book examples. Two public readers, both native TLS providers and both Linux targets passed 64 loopback cases with ephemeral certificates. The cases include valid P-256 and RSA certificates, a mismatched hostname, an untrusted issuer and both close directions.

One earlier threaded Python test peer reported an abnormal WebSocket close after a valid snapshot. An instrumented server reproduced three premature read timeouts while the closing thread switched the socket from blocking to a two-second timeout. Each subsequent read received a normal close frame. A single-threaded peer confirmed all 384 Linux x86-64 close handshakes, including a snapshot and close in one write. This exercise checks protocol behavior. It cannot audit the underlying TLS implementation.

On 2027-01-01, a 20-second read-only sample of five public markets yielded 903 messages including two heartbeats. Blood, TypeScript and Python agreed on the [projected fields](../benchmarks/README.md#compare-decoded-market-events) of all 910 events, including 2,022 changes and 3,918 snapshot levels. On that same input, `BookStream` and `LiveBooks.apply_batch` agreed with a Python decimal model on 9,030 book states and 1,006,204 ranked levels. The recording stays out of the repository and CI.

The v0.1.2 run on Blood 0.0.28 exercised 91 property tests with 64 seeds each and confirmed 35 compiler rejections. A separate `blood --frozen test --seeds 1024` run passed all 93,184 cases. The release, AddressSanitizer and UndefinedBehaviorSanitizer checks each ran 931 native tests and seven VM-only tests without cached verdicts. The [comparison results](parity.md#use-a-parity-report-from-an-agent) track differences between SDKs separately from coverage.

For v0.1.2 on Linux ARM64 under QEMU 10.0.13, the 78 replay transcripts (2,947 rows) and 23,408 order-grid calculations matched the x86-64 output byte for byte. The macOS ARM64 check generated Mach-O objects for discovery, watch, the subscription pool and the price replay. Linking and execution on a Mac still require a native runner.

The development run used `scripts/ci --isolated --upstreams` with the pinned checkouts. It exercised 90 seeded tests with 64 cases each and checked 33 compiler rejections. All ten properties added since v0.1.0 also passed 1,024 cases each. The [runtime checks](../CONTRIBUTING.md#check-a-release-build-or-sanitizer) repeated 925 native tests in each build mode and seven VM-only tests on the VM. Release, AddressSanitizer and UndefinedBehaviorSanitizer runs all passed with verdict caching disabled.

The TypeScript run used the `types`, `bindings` and `client` Vitest projects and coverage-v8 4.1.2. It included `packages/*/src/**/*.ts` and excluded `**/*.test*.ts` and `**/*.d.ts`.

Python ran 3.11.18 with coverage.py 7.13.5. The [isolated Python run](../CONTRIBUTING.md#optional-python-coverage) used `pytest -m 'not integration and not metered' tests/unit --cov=polymarket --cov-branch` in a loopback-only network namespace. It provided two unsigned relayer discovery responses for the default-wallet tests. The function proxy counts named functions with a nonempty statement set and at least one covered statement. A separate run without the substitutions passed 3,531 tests with 18,293 covered statements. It allowed external networking. Do not assume that every upstream unit test runs offline.

Rust used rustc 1.88.0 with `-C instrument-coverage` and `cargo test --locked --offline --all-features --lib --tests`. A second report from the ten individual test executable profiles confirmed the same counts over 33 SDK source files. `llvm-cov report --dump` named three mismatched functions. All three belong to dependencies outside the measured `src/` directory, one in `dashmap` and two in `hashbrown`. The Rust SDK is an architecture and interoperability reference for the CLOB subset.

The Blood counts include the examples and offline fixture replays as tests. Each property test counts once even though it runs multiple cases. The separate 64-seed pass expands the property suite. The operation-by-operation comparison uses additional pinned upstream tooling and synthetic peers. No private API call or wallet transaction is required.
