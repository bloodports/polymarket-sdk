# Local performance

See the [v0.1.4 WebSocket results](../benchmarks/README.md#websocket-measurements) for the current measurements on Blood 0.0.30. The indexed parser speeds up a single reader. The [shared queue](../benchmarks/README.md#rotate-both-readers-across-five-cpu-pairs) delivers owned events. Across five CPU pairs, p99 rose 6.9% for single frames and fell 8.2% for bursts of 64. Measure your workload with the same queue capacity and acknowledgement pattern you plan to use.

For v0.1.3 start with [time to a checked quote](../benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote) and [allocations per replay](../benchmarks/README.md#compare-two-releases-on-64-markets). Use [a dedicated reader](streams.md#run-a-dedicated-book-reader) if you can perform the entire callback promptly. Use [separate bounded watches](streams.md#share-connections-between-readers) if one consumer could delay another.

For the stream changes in v0.1.1, see [market stream performance](market-performance.md). It compares two revisions on the same inputs, including individual update latencies across 64 markets. The figures below describe earlier builds.

How much time does a new market update spend in the SDK before the reader can use it? The [delivery benchmark](../examples/discover/delivery.blood) follows a message from an in-memory WebSocket frame to a live book. The [CPU benchmarks](../examples/discover/bench.blood) separate the cost of decoding, filtering, updating levels and reading quotes.

Measured on [956a2ad](https://github.com/bloodports/polymarket-sdk/commit/956a2adf489f793e4c75bb4e33d855701c595d55) with Blood 0.0.26 on Linux x86-64, AMD EPYC 9V74, in a shared cloud environment. All input was synthetic. Network latency, TLS, exchange processing, signing and strategy code are outside these measurements. Use these results to choose what to profile on your own machine.

For the [five-SDK comparison](../benchmarks/README.md), use its separate workload and source pins. It measures whole frame decoding on one CPU, startup, memory and native build costs. The tables here follow the Blood SDK through subscription filters, queues and book updates.

## From frame to applied book

| Feed entry point | Messages per burst | p50 | p95 | p99 | Messages/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| `receive` | 1 | 13.02 µs | 16.40 µs | 46.60 µs | 46,072 |
| `receive_reusing` | 1 | 11.33 µs | 16.68 µs | 44.60 µs | 50,683 |
| `receive` | 64 | 356.52 µs | 440.61 µs | 570.79 µs | 180,510 |
| `receive_reusing` | 64 | 350.10 µs | 422.82 µs | 570.92 µs | 184,072 |

All latency columns measure **one entire burst**. Timing starts immediately before the producer feeds the first wire string into the shared connection. It stops after the consumer applies the final message through `LiveBook.read`. The producer waits for acknowledgement before starting another burst. Throughput includes these waits.

Each configuration ran on two logical CPUs with two Blood workers. We discarded one warmup run, then took the median of each statistic across nine runs. Each run warms a 128-level book with 1,024 messages and measures 32,768 updates. A timeout, loss or wrong final sequence fails the run. The 64-message case has 512 timed bursts per run. Its tail estimates are sensitive to scheduling.

## Dispatch to many readers

The [fan-out benchmark](../examples/discover/fanout.blood) times one in-memory CLOB frame through `SharedFeed.receive_reusing`, from decoding to the final enqueue. Both tokens can change at the same sequence. One watch listening to both receives the entire event exactly once. A six-row frame carries three successive paired edits. It must retain all six prices and sequences.

The rows below use the same seven reader configurations for each workload. All queues start empty. Broadcasts mix first-token, second-token and two-token filters for paired edits. In the selective cases only the last reader matches. The remaining readers follow an unrelated token.

| Changes in frame | Readers | Matches | p50 | p95 | p99 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1 | 1.72 µs | 1.94 µs | 2.84 µs |
| 1 | 16 | 16 | 4.46 µs | 6.21 µs | 9.56 µs |
| 1 | 16 | 1 | 1.77 µs | 2.53 µs | 3.94 µs |
| 1 | 128 | 128 | 36.31 µs | 50.66 µs | 101.83 µs |
| 1 | 128 | 1 | 1.76 µs | 3.00 µs | 5.38 µs |
| 1 | 512 | 512 | 163.48 µs | 248.18 µs | 312.14 µs |
| 1 | 512 | 1 | 3.52 µs | 4.69 µs | 7.44 µs |
| 2 | 1 | 1 | 2.57 µs | 3.06 µs | 6.36 µs |
| 2 | 16 | 16 | 6.45 µs | 10.70 µs | 38.97 µs |
| 2 | 16 | 1 | 2.71 µs | 3.17 µs | 9.14 µs |
| 2 | 128 | 128 | 53.07 µs | 98.12 µs | 152.69 µs |
| 2 | 128 | 1 | 3.27 µs | 4.82 µs | 6.44 µs |
| 2 | 512 | 512 | 237.30 µs | 358.32 µs | 546.45 µs |
| 2 | 512 | 1 | 4.96 µs | 6.74 µs | 11.51 µs |
| 6 | 1 | 1 | 5.11 µs | 5.73 µs | 28.57 µs |
| 6 | 16 | 16 | 14.01 µs | 24.01 µs | 76.42 µs |
| 6 | 16 | 1 | 5.35 µs | 5.85 µs | 25.89 µs |
| 6 | 128 | 128 | 130.57 µs | 164.30 µs | 239.28 µs |
| 6 | 128 | 1 | 7.09 µs | 8.47 µs | 28.54 µs |
| 6 | 512 | 512 | 518.76 µs | 640.53 µs | 849.64 µs |
| 6 | 512 | 1 | 8.80 µs | 11.61 µs | 34.94 µs |

Each case warms up with 64 frames and times 1,024 more. A complete run at one width validates 675,840 deliveries across 7,168 measured frames. The consumer checks every token, side and sequence, and checks every unmatched queue. Subscription setup, those checks and book application are outside the interval. We discarded the warmup run and took medians across nine runs per width.

The workloads reflect a specific observation. On 2026-12-28, a short public sample across ten tokens returned 311 two-row price changes and 159 larger changes. A second sample returned 338 pairs and 104 larger messages, all 104 covering exactly two tokens. The largest carried 34 rows. These brief observations informed the fixtures. They do not establish exchange-wide frequencies.

## When queues fill together

The [pressure benchmark](../examples/discover/pressure.blood) closes one old watch, registers a fresh group, then sends two paired updates. Every watch receives the first. On the second update all but the final reader run out of queue space. Their errors must remain distinct, and the healthy reader must receive both complete revisions. The pool keeps the first terminal reason for each reader and rebuilds the remaining subscriptions once per delivery.

| Filters | Readers | Register all | First dispatch | Overflow dispatch |
| --- | ---: | ---: | ---: | ---: |
| shared | 16 | 65.88 µs | 36.11 µs | 66.76 µs |
| distinct | 16 | 58.91 µs | 18.89 µs | 53.74 µs |
| shared | 128 | 535.37 µs | 103.93 µs | 587.71 µs |
| distinct | 128 | 425.79 µs | 99.79 µs | 416.97 µs |
| shared | 512 | 2.22 ms | 327.23 µs | 2.33 ms |
| distinct | 512 | 1.57 ms | 342.72 µs | 1.37 ms |

`shared` uses the same pair throughout. `distinct` adds a different third token to each reader’s filter. Setup uses prebuilt topics. Each timing is a median of nine separate measurements. These are single stress events per run. They do not estimate p99 latency or the probability of an overflow.

## Comparing the pool implementations

Both sides used the same workload from [b5684d1](https://github.com/bloodports/polymarket-sdk/commit/b5684d1e27eaced70dbb5b952427b2217a3dad58) and Blood 0.0.26. The earlier SDK is [f207067](https://github.com/bloodports/polymarket-sdk/commit/f207067db0fc6dbaa580de5a8333bf3747a01ffc), the current measurement is [956a2ad](https://github.com/bloodports/polymarket-sdk/commit/956a2adf489f793e4c75bb4e33d855701c595d55). We built both from Git archives. Only source files under `sdk/` differed between the two benchmark workspaces. Each workload ran once on each side to warm up, then ten times per side in alternating order on the same two logical CPUs.

### Dispatch

Each time is a median of ten per-run p50 values. The percentage is the change in that median. A negative value means lower latency. The last column counts pairs in which the new p50 was lower.

| Price rows | Readers | Matches | Before | After | Change | Faster pairs |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1 | 2.20 µs | 2.06 µs | −6.6% | 6/10 |
| 1 | 16 | 16 | 7.53 µs | 6.76 µs | −10.2% | 6/10 |
| 1 | 16 | 1 | 2.88 µs | 2.36 µs | −17.9% | 7/10 |
| 1 | 128 | 128 | 55.09 µs | 37.06 µs | −32.7% | 8/10 |
| 1 | 128 | 1 | 5.72 µs | 2.16 µs | −62.3% | 9/10 |
| 1 | 512 | 512 | 289.98 µs | 185.99 µs | −35.9% | 10/10 |
| 1 | 512 | 1 | 17.23 µs | 3.52 µs | −79.6% | 10/10 |
| 2 | 1 | 1 | 2.83 µs | 2.76 µs | −2.5% | 6/10 |
| 2 | 16 | 16 | 6.75 µs | 7.98 µs | +18.2% | 6/10 |
| 2 | 16 | 1 | 3.06 µs | 2.72 µs | −11.1% | 7/10 |
| 2 | 128 | 128 | 55.75 µs | 52.47 µs | −5.9% | 7/10 |
| 2 | 128 | 1 | 7.13 µs | 3.93 µs | −44.9% | 10/10 |
| 2 | 512 | 512 | 364.18 µs | 244.50 µs | −32.9% | 10/10 |
| 2 | 512 | 1 | 14.11 µs | 4.90 µs | −65.3% | 10/10 |
| 6 | 1 | 1 | 5.65 µs | 7.71 µs | +36.4% | 4/10 |
| 6 | 16 | 16 | 19.82 µs | 21.83 µs | +10.1% | 5/10 |
| 6 | 16 | 1 | 9.10 µs | 8.25 µs | −9.4% | 6/10 |
| 6 | 128 | 128 | 144.66 µs | 130.22 µs | −10.0% | 7/10 |
| 6 | 128 | 1 | 15.60 µs | 8.42 µs | −46.0% | 10/10 |
| 6 | 512 | 512 | 639.39 µs | 453.26 µs | −29.1% | 9/10 |
| 6 | 512 | 1 | 24.68 µs | 8.62 µs | −65.1% | 10/10 |

### Reader setup and simultaneous overflow

The final column counts faster overflow dispatches. Each group uses the reader counts and prebuilt topics from the pressure test. Setup includes queue creation. The first fill is outside both measured intervals.

| Filters | Readers | Register before | Register after | Overflow before | Overflow after | Faster pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| shared | 16 | 256.73 µs | 63.53 µs | 237.14 µs | 78.24 µs | 10/10 |
| distinct | 16 | 216.81 µs | 45.39 µs | 279.98 µs | 72.82 µs | 10/10 |
| shared | 128 | 16.42 ms | 581.11 µs | 19.49 ms | 526.27 µs | 10/10 |
| distinct | 128 | 18.15 ms | 430.35 µs | 18.63 ms | 437.08 µs | 10/10 |
| shared | 512 | 383.25 ms | 2.41 ms | 396.98 ms | 2.30 ms | 10/10 |
| distinct | 512 | 372.80 ms | 1.47 ms | 409.84 ms | 1.65 ms | 10/10 |

### Interpreting these numbers

With 512 readers, selecting just one reduced the median p50 by 65–80% depending on frame width. Broadcasting to all 512 reduced it by 29–36%. The overflow test with 512 shared filters dropped from 397 ms to 2.30 ms. This is deliberately a worst-case queueing event. It retires 511 watches at once.

Small broadcasts were mixed. For two edits and 16 recipients the median rose 18.2%, even though the newer build was faster in six of ten individual pairs. With six edits it rose 36.4% for one reader and 10.1% for 16 readers. Retain both the win counts and medians when evaluating noisy runs. A result for hundreds of queues is a poor guide for a single reader.

- A fresh, dense pool resolves output slots directly. After churn, a map tracks the readers whose IDs have moved away from their initial positions. The pool no longer walks every queue for each matching topic.
- Market subscription lookup takes additional memory proportional to the number of token and topic memberships. A materialized event still needs an independent payload for every recipient except the final one. Broadcasting a large book can therefore be much more expensive than delivering these short edits.
- A market-only pool can append to an existing registration. A change in custom-event scope can still require a new wire union. Removals rebuild the surviving routes and preserve first-seen order. One delivery that ends many readers performs that rebuild once.
- A leading JSON object on the CLOB market channel skips two intermediate event lists. The decoder uses the same validation as the batch path. When the pool revision changes, even one remaining reader must recheck the event against its current filters.

### When both workers share one logical CPU

We repeated the four workloads with two Blood workers on logical CPU 3. For each workload we ran 20 pairs, alternating which revision went first. The earlier ten pairs could use CPUs 2 and 3. Each percentage below compares the median of the newer build with the median of the earlier build **within the same series**. Compare the direction across columns. The runs took place at different times on a shared host, so they cannot isolate a cause.

| Workload | Two CPUs, change | Faster pairs | One CPU, before | One CPU, after | Change | Faster pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 change, 1 reader | −6.6% | 6/10 | 1.93 µs | 1.76 µs | −8.8% | 15/20 |
| 2 changes, 1 reader | −2.5% | 6/10 | 4.32 µs | 4.01 µs | −7.2% | 15/20 |
| 6 changes, 1 reader | +36.4% | 4/10 | 6.49 µs | 7.71 µs | +18.7% | 15/20 |
| 2 changes, all 16 | +18.2% | 6/10 | 10.06 µs | 9.67 µs | −3.9% | 14/20 |
| 6 changes, all 16 | +10.1% | 5/10 | 14.97 µs | 21.90 µs | +46.3% | 11/20 |
| 1 change, last of 512 | −79.6% | 10/10 | 10.28 µs | 2.42 µs | −76.4% | 20/20 |
| 2 changes, last of 512 | −65.3% | 10/10 | 22.40 µs | 5.02 µs | −77.6% | 20/20 |
| 6 changes, last of 512 | −65.1% | 10/10 | 41.40 µs | 8.94 µs | −78.4% | 20/20 |
| 1 change, all 512 | −35.9% | 10/10 | 231.60 µs | 145.65 µs | −37.1% | 20/20 |
| 2 changes, all 512 | −32.9% | 10/10 | 377.44 µs | 261.59 µs | −30.7% | 20/20 |
| 6 changes, all 512 | −29.1% | 9/10 | 694.68 µs | 536.64 µs | −22.7% | 19/20 |
| 511 overflows, shared pair | −99.4% | 10/10 | 401.52 ms | 2.80 ms | −99.3% | 20/20 |
| 511 overflows, distinct filters | −99.6% | 10/10 | 424.81 ms | 2.37 ms | −99.4% | 20/20 |

The large-pool improvement held in both series. For the last of 512 readers, every pair at all three frame widths was faster on the new build. For 512 recipients, the six-change broadcast was faster in 19 of 20 pairs on one CPU and 9 of 10 on two.

For small groups the result depends on how you summarize the trials. Six changes for one reader had two clusters of p50 times, near 5 and 8 µs. Comparing the two medians gives a slowdown of 18.7%. Computing `100 × (after / before − 1)` for each matched pair and taking the median of those changes gives a **3.8% decrease**. With 16 readers the corresponding figures are a 46.3% increase and a 1.4% decrease. Neither measure establishes a reliable speedup for those workloads. If your system has a single reader, measure that path on the machine where it will run.

## Time inside the SDK

Selected results from 43 benchmarks. Each row times one iteration of the named case. Blood reports per-iteration averages for timed batches. The p95 below is the 95th percentile of those averages. Individual events can take longer. The allocation count is the compiler harness's per-iteration estimate.

| Work | Filter for `-k` | Median | p95 | Allocations |
| --- | --- | ---: | ---: | ---: |
| Decode one price change | `clob_delta_decode` | 2.09 µs | 2.13 µs | 6 |
| Use a persistent decoder | `clob_delta_reuse` | 1.67 µs | 2.02 µs | 4 |
| Decode a 128-level snapshot | `clob_snapshot_128_decode` | 22.60 µs | 24.51 µs | 9 |
| Replace one size in 512 levels | `clob_replace_512` | 112.7 ns | 114.4 ns | 0 |
| Delete and insert in 512 levels | `clob_delete_insert_512` | 3.64 µs | 3.74 µs | 0 |
| Ingest one snapshot and 63 deltas | `clob_stream_64_ingest` | 175.92 µs | 178.65 µs | 257 |
| Read fresh bid and ask | `clob_fresh_top` | 73.8 ns | 77.1 ns | 0 |
| Compute midpoint and spread | `clob_fresh_metrics` | 363.3 ns | 366.0 ns | 0 |
| Same calculation at 23 decimal places | `clob_fresh_metrics_wide` | 1.36 µs | 1.51 µs | 21 |
| Decode and select from four events, 2 topics | `clob_driver_2` | 3.64 µs | 4.69 µs | 14 |
| Same frame, 512 topics | `clob_driver_512` | 4.36 µs | 4.90 µs | 14 |
| Change eight subscriptions among 512 | `clob_filter_rotate_512` | 61.74 µs | 65.87 µs | 25 |
| Decode a PolyBolt spot update | `polybolt_crypto_decode` | 1.09 µs | 1.50 µs | 1 |
| Advance a 1,200-point history | `polybolt_rolling_1200` | 71.0 ns | 76.7 ns | 0 |
| Read that history after eight updates | `polybolt_replay_shifted_1200` | 17.18 µs | 17.72 µs | 1 |
| Estimate a buy over 100 levels | `buy_100_levels` | 3.97 µs | 4.05 µs | 0 |
| Estimate a sell over 100 levels | `sell_100_levels` | 2.16 µs | 2.34 µs | 0 |
| Prepare limit amounts | `limit_amounts` | 167.4 ns | 195.5 ns | 0 |
| Join 2,048 perpetuals tickers | `perps_join_2048` | 2.63 ms | 2.84 ms | 18 |

We used one logical CPU and three release runs of 41 timed batches, with 200 ms warmup and a 1,000 ms minimum target per case. Each reported counter is the median of its three run-level values.

## Reproduce locally

Start with a clean checkout at the revision above. [Install the toolchain](../CONTRIBUTING.md#set-up-the-compiler-once), fetch the locked dependencies and run `scripts/ci`. Stop other CPU-intensive work during measurement. On Linux, choose CPU numbers available to your process. Omit the affinity flags on macOS.

```bash
scripts/bench --cpu 3 --save build/cpu.json
scripts/bench-delivery --cpus 2 3 --runs 9 --save build/delivery.json
scripts/bench-delivery --cpus 2 3 --runs 9 --reuse --save build/reuse.json
scripts/bench-delivery --cpus 2 3 --runs 9 --fanout --save build/fanout.json
scripts/bench-delivery --cpus 2 3 --runs 9 --fanout --changes 2 --save build/paired.json
scripts/bench-delivery --cpus 2 3 --runs 9 --fanout --changes 6 --save build/burst.json
scripts/bench-delivery --cpus 2 3 --runs 9 --pressure --save build/pressure.json
```

For one topic count use `scripts/bench -k clob_driver_512`. Keep the `runs` arrays together with the commit, compiler and CPU details. Compare versions on the same host with the same fixture and check the `dirty` flag before sharing results.

### Repeat the before and after comparison

Use a full Git checkout that includes both SDK revisions and the benchmark commit. Run these historical commands from its current root with Blood 0.0.26 and Python 3.12 or newer. Choose unused output paths. The [comparison script](../benchmarks/compare-readers.py) exports the pinned files into temporary directories and compiles both consumers. A dirty working tree cannot substitute different source files. Use `--check-inputs` to inspect the pins without compiling.

```bash
python3 -B benchmarks/compare-readers.py . --check-inputs
python3 -B benchmarks/compare-readers.py . --cpus 2 3 --out build/readers
python3 -B benchmarks/compare-readers.py . --single-cpu 3 --pairs 20 --out build/readers-fixed
```

On Linux choose one or two allowed logical CPUs. On macOS omit `--cpus 2 3` and skip the last command. Use `--only burst` for six changes or `--only pressure` for the simultaneous overflow case. Each output records the operator-selected CPUs, worker count, binary and input hashes, trial order, row counts and timing series.

## Earlier measurements on Blood 0.0.25

We compared each change against a version of the same benchmark with the previous implementation. Both sides used Blood 0.0.25. The tables above use 0.0.26, so changes between sections can reflect the compiler as well as the SDK.

| Work in one iteration | Before | After | Change | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| Decode a 128-level snapshot | 35.27 µs | 24.61 µs | −30.2% | 6/6 |
| Ingest a snapshot and 63 deltas | 181.88 µs | 143.67 µs | −21.0% | 5/6 |
| Compute an exact midpoint and spread | 890 ns | 355 ns | −60.2% | 6/6 |
| Compute with a wider decimal | 1.47 µs | 1.44 µs | −2.0% | 4/6 |
| Check a hit and a miss among 512 assets | 7.09 µs | 95.8 ns | −98.6% | 6/6 |
| Replace eight of 512 asset IDs and serialize both frames | 1.91 ms | 64.76 µs | −96.6% | 6/6 |
| Decode and filter four events across 2 topics | 4.95 µs | 4.95 µs | −0.1% | 4/6 |
| Same frame across 64 topics | 6.30 µs | 5.15 µs | −18.3% | 6/6 |
| Same frame across 512 topics | 13.83 µs | 5.18 µs | −62.6% | 6/6 |
| Advance a 1,200-point rolling price history | 17.75 µs | 70.8 ns | −99.6% | 6/6 |
| Materialize that history for a new reader | 12.37 µs | 12.43 µs | +0.6% | 3/6 |
| Decode and drain 1,024 synthetic perpetuals events | 28.73 ms | 1.73 ms | −94.0% | 6/6 |
| Decode and drain 1,024 synthetic RFQ events | 16.63 ms | 0.98 ms | −94.1% | 6/6 |
| Join 2,048 perpetuals instruments and ticker rows | 8.83 ms | 2.55 ms | −71.1% | 6/6 |

The CLOB driver reads one tick change, a best quote filtered out for an ordinary subscription, an eligible best quote and an unrelated change. Its two-topic case was effectively unchanged. The index helps most with a large watchlist. This measurement ends at selection. The [multi-reader measurements](#dispatch-to-many-readers) also include delivery into each matching queue.

The rolling window advances its starting index as old samples expire. It compacts occasionally and copies the requested points when a late subscriber needs a snapshot. These measurements cover ordered prices with one expiration per update. Out-of-order input can require a scan.

Large batches benefited more than single events. A one-item perpetuals queue took 5.71 µs after the change, up from 5.53 µs. A one-instrument join took 2.11 µs, up from 1.98 µs. The 2,048-instrument join used five additional allocations. Differences of a few percent on this shared host deserve another measurement on the deployment CPU.

### Comparison method

Each row compares medians of six run medians. The last column counts pairs in which the new version took less time. We interleaved four variants for the first two rows and alternated before and after order for the others. Each run used 31 samples with a 200 ms warmup and a 700 ms minimum, except the first two rows (600 ms minimum) and ticker joins (21 samples, 150 ms warmup, 500 ms minimum).

The changes are [decoding](https://github.com/bloodports/polymarket-sdk/commit/12b791b), [decimal arithmetic](https://github.com/bloodports/polymarket-sdk/commit/416574a), [membership](https://github.com/bloodports/polymarket-sdk/commit/b6959d7), [driver selection](https://github.com/bloodports/polymarket-sdk/commit/10cc0e1), [price history](https://github.com/bloodports/polymarket-sdk/commit/45f67cc), [queues](https://github.com/bloodports/polymarket-sdk/commit/f757b2f) and [joins](https://github.com/bloodports/polymarket-sdk/commit/0e635e3). Some comparisons used isolated source changes in development checkouts to keep the harness and unrelated code identical. Running the complete parent and child commits can give different results.
