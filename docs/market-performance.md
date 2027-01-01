# Market stream performance

For v0.1.4 see the [frame-to-quote measurements](../benchmarks/README.md#websocket-measurements), [shared queue results](../benchmarks/README.md#rotate-both-readers-across-five-cpu-pairs) and [64-market replay](../benchmarks/README.md#changes-duplicates-and-recovery-on-128-books) on Blood 0.0.30.

For v0.1.3 use the [paired 64-market replay](../benchmarks/README.md#compare-two-releases-on-64-markets) and [frame-to-quote latency](../benchmarks/README.md#from-a-websocket-frame-to-a-checked-quote). Both rebuild the v0.1.2 core on Blood 0.0.29. The measurements below come from a separate run during development.

Choose the read path by what should happen to an incomplete message.

| Consumer | Use | What the caller gets |
| --- | --- | --- |
| Watch one fixed set of outcomes | [`BookStream`](streams.md#run-a-dedicated-book-reader) | The observer sees all updates in a complete frame. Gaps request fresh depth only for affected assets. |
| Keep one or many books current | `LiveBook.ingest` or `LiveBooks.ingest` | Valid updates applied in order. A lost sibling invalidates depth at its position. |
| Inspect a message as a unit | `MarketDecoder.parse_frame_into` or `Heartbeat.receive_reusing` | Complete inspection results, including unknown textual side names. A malformed sibling rejects the frame. |
| Distribute updates to readers | `SharedFeed.receive_reusing` | Each matching queue owns its copy. A consumer can cancel or overflow independently. |
| Calculate a midpoint and spread | `fresh_top_view` | Both levels and the last depth timestamp. Retain the result of each calculation independently. |
| Inspect a price level | `level_view` | A reference into the book. Check freshness separately. |
| Read two aligned outcomes | `checked_pair_view` | Two fresh, two-sided books at a common cursor. Use only on feeds that share the cursor. |

Use one decoder per physical market connection. [The streaming guide](streams.md#follow-clob-depth) covers the lifetime, loss and disconnect rules. The dedicated reader requires v0.1.3 or later. The other read paths are available in v0.1.1 and later.

## Test conditions

We compared v0.1.0 (`e8ca1f5ddd02de069079d4bc31e105cc34f3478d`) with `e840775f391c61e0c2202f4b25ee5164c1150f95`. The development commit contains the same market stream code as v0.1.1. Both used the latter commit's common workload and locked dependencies, Blood 0.0.26, Linux x86-64 and a shared AMD EPYC 9V74 host. Inputs were synthetic. All workloads ran offline. The results exclude exchange time, network transit, TLS, order signing and strategy logic.

The runner discarded one warmup on each revision and alternated which ran first. Each time is the median of the per-run medians. The change compares those two medians. “Lower” counts pairs where the development revision took less time. The full comparison used CPU 3 for Blood benchmarks and CPUs 2 and 3 for two-worker delivery. CPU affinity constrains where a process can run. It does not reserve hardware or pin a particular worker to one core.

## Individual updates across 64 markets

The [replay](../benchmarks/README.md#time-individual-updates-on-64-markets) starts with 128 outcome books and 16,384 levels. It shuffles the markets, skips 38 revisions, repeats 270 messages and recovers each affected outcome separately. One pass has 2,645 messages, including 98 application heartbeats. A frame with edits to both tokens counts once.

We timed each `LiveBooks.ingest` call from JSON text through the last book update. Each process warmed up on four passes and ran 31 timed passes. Percentiles use the nearest rank within each process. Each cell shows the median across eight processes per revision, in **v0.1.0 → development** order. The first row combines the next three rows.

| Frame | Per replay | p50 | Change | Lower p50 | p95 | p99 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All price changes | 2,432 | 3.76 µs → 3.12 µs | −16.9% | 8/8 | 6.56 µs → 4.83 µs | 27.00 µs → 9.49 µs |
| Two rows | 820 | 2.26 µs → 2.00 µs | −11.5% | 8/8 | 3.77 µs → 3.25 µs | 6.82 µs → 5.16 µs |
| Four rows | 823 | 3.70 µs → 3.09 µs | −16.5% | 8/8 | 5.83 µs → 4.27 µs | 28.61 µs → 8.17 µs |
| Six rows | 789 | 5.10 µs → 4.11 µs | −19.5% | 8/8 | 7.70 µs → 5.43 µs | 33.87 µs → 27.35 µs |
| Opening snapshot, 128 books | 1 | 3.55 ms → 2.85 ms | −19.8% | 8/8 | 5.88 ms → 4.53 ms | 6.51 ms → 4.90 ms |
| Recovery, one book | 76 | 20.89 µs → 16.84 µs | −19.4% | 8/8 | 46.02 µs → 23.11 µs | 138.29 µs → 109.35 µs |
| Delayed pair of snapshots | 38 | 36.46 µs → 29.37 µs | −19.4% | 8/8 | 83.96 µs → 56.38 µs | 202.86 µs → 172.54 µs |

All eight pairs showed lower p50 and p95 times for price changes. Six of eight also showed a lower p99. The initial snapshots and one- and two-token recoveries split four to four at p99, so the lower column medians there are less conclusive.

The sum of call times per replay fell from 18.34 to 15.10 ms. Allocations fell from 26,153 to 11,964 and allocated bytes from 12,085,088 to 5,591,792. Those counts were the same on every pass for a given revision. They measure total heap traffic over the pass. Peak memory use needs a separate measurement.

## Depth edits

Each [rotating edit](../examples/discover/bench.blood) deletes one level and inserts it again. The order visits every rank before it repeats. A replacement only changes the size at an existing price. The events are already decoded.

These and the following CPU benchmarks use eight pairs of processes, 31 timed batches per case, an 80 ms warmup and a 350 ms minimum time target. The times are per iteration. The allocation column reports heap allocations per iteration in the same order.

| One iteration | v0.1.0 | Development | Change | Lower | Allocations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Remove and reinsert, rotating over 8 bids | 159.0 ns | 152.6 ns | −4.1% | 6/8 | 0 → 0 |
| Remove and reinsert, rotating over 512 bids | 3.81 µs | 374.1 ns | −90.2% | 8/8 | 0 → 0 |
| Remove and reinsert, middle of 512 | 3.51 µs | 234.1 ns | −93.3% | 8/8 | 0 → 0 |
| Remove and reinsert, best of 512 | 134.4 ns | 107.7 ns | −19.9% | 7/8 | 0 → 0 |
| Replace a size among 8 bids | 57.0 ns | 56.0 ns | −1.9% | 5/8 | 0 → 0 |
| Replace a size among 512 bids | 72.5 ns | 63.1 ns | −13.0% | 7/8 | 0 → 0 |
| Estimate a sale across 100 bids | 1.79 µs | 1.78 µs | −0.9% | 4/8 | 0 → 0 |
| Estimate a buy across 100 asks | 2.92 µs | 3.10 µs | +6.3% | 3/8 | 0 → 0 |

[RankedSide](../sdk/ranked_side.blood) now moves compact price keys and slot numbers when ranks shift. The exact price and size strings stay together. Equal six-place keys fall back to exact comparison. This costs an extra slot number per live level and a second vector per side. On reset, capacities above 1,024 levels are released. This retention limit does not truncate incoming depth.

The largest gains came from moving ranks in deep books. Removing and reinserting a bid at a rotating position across 512 prices took less time in all eight pairs. Rotating over eight bids improved by 4.1%. Changes to the best price shifted no other ranks.

Reading many consecutive levels can cost more. The buy estimate across 100 asks took 6.3% longer, with only three faster pairs. The sell estimate through 100 bids was within 1% and split four to four. This workload needs each payload behind its rank, so an edit benchmark alone cannot predict its performance.

## Decoding and applying frames

The [two-outcome replay](../examples/discover/bench_pairs.blood) measures 64 frames as one operation. The opening frame carries two snapshots. The next 63 carry a bid and its complementary ask, or three such pairs in the burst case. The single-outcome replay starts with 128 bids. The driver consumes a mixed array of four events. Two match the subscriptions. The membership test checks one hit and one miss without decoding.

| One iteration | v0.1.0 | Development | Change | Lower | Allocations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Decode one change, one-off | 1.39 µs | 1.14 µs | −18.6% | 8/8 | 6 → 5 |
| Decode one change, reusable decoder | 1.32 µs | 1.10 µs | −16.7% | 8/8 | 4 → 0 |
| Decode 128 levels | 18.79 µs | 17.52 µs | −6.8% | 5/8 | 9 → 8 |
| Read both best prices and convert to atoms | 54.4 ns | 55.9 ns | +2.8% | 3/8 | 0 → 0 |
| Calculate midpoint and spread | 261.0 ns | 255.0 ns | −2.3% | 4/8 | 0 → 0 |
| Calculate both with padded prices | 874.7 ns | 374.7 ns | −57.2% | 8/8 | 21 → 2 |
| Ingest one snapshot and 63 changes | 114.27 µs | 100.92 µs | −11.7% | 7/8 | 257 → 5 |
| Ingest two outcomes, stable row order | 172.57 µs | 142.58 µs | −17.4% | 8/8 | 650 → 18 |
| Swap the two token positions each frame | 171.50 µs | 143.95 µs | −16.1% | 8/8 | 650 → 142 |
| Include a 40-character legacy hash per row | 192.72 µs | 155.38 µs | −19.4% | 7/8 | 1,280 → 270 |
| Process six rows per update | 372.94 µs | 308.18 µs | −17.4% | 8/8 | 1,658 → 26 |
| Decode and filter four events, 2 topics | 3.16 µs | 2.93 µs | −7.5% | 7/8 | 14 → 9 |
| Decode and filter four events, 64 topics | 3.17 µs | 3.00 µs | −5.3% | 8/8 | 14 → 9 |
| Decode and filter four events, 512 topics | 3.26 µs | 3.02 µs | −7.4% | 7/8 | 14 → 9 |
| Check one hit and one miss, 2 assets | 27.4 ns | 26.3 ns | −4.1% | 6/8 | 0 → 0 |
| Check one hit and one miss, 512 assets | 77.1 ns | 70.4 ns | −8.7% | 7/8 | 0 → 0 |

The [decoder](../sdk/market_decoder.blood) can retain the JSON tape, prior rows and owned identifiers for the next message on the same connection. It validates each new field. Token strings can be reused only when the decoded bytes match the same row position. Inputs over 64 KiB use a separate tape. Oversized event and change vectors are discarded before reuse.

For 64 frames on two outcomes, stable token order reduced allocated bytes from 84,016 to 1,920. Alternating token positions needed 14,816 bytes and 142 allocations, compared with 18 allocations for stable order. The single-change decoder used no heap allocation after warmup on this input. The padded-price calculation avoided 19 allocations. Best-price conversion took 2.8% longer in this sample.

The [driver](../sdk/feed_driver.blood) filters events as they decode. On a frame with two relevant events and two irrelevant ones, it allocated 3,912 bytes instead of 7,408. It still accounts for malformed rows at their position among the delivered events. The [ordered loss tests](../sdk/ordered_loss_tests.blood) include failures separated by filtered rows.

Across all 50 CPU workloads, 41 median times fell and nine rose. The three largest increases were the 100-ask buy estimate (+6.3%), limit-order amount calculation (+5.6%) and a shifted PolyBolt replay (+4.7%). Each of these three improved in three of eight pairs. These are descriptive results on a shared host.

## Choosing between owned and borrowed data

These tests run both methods **on the development revision**. Each row summarizes eight runs of the same executable. The first five call [the public depth APIs](../examples/discover/levels.blood). The last two alternate valid two-row updates and check the [strict decoder and callback paths](../examples/discover/bench_callbacks.blood).

| Workload | Own or parse once | Borrow or reuse | Change | Allocations | Heap bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sum 32 bid sizes, short decimals | 1.03 µs | 624.1 ns | −39.6% | 0 → 0 | 0 → 0 |
| Sum the same sizes, padded decimals | 1.86 µs | 892.0 ns | −52.0% | 32 → 0 | 2,048 → 0 |
| Read the smaller of two fresh ask sizes | 240.5 ns | 115.2 ns | −52.1% | 4 → 0 | 376 → 0 |
| Midpoint and spread, short prices | 273.0 ns | 264.4 ns | −3.1% | 0 → 0 | 0 → 0 |
| Midpoint and spread, padded prices | 404.6 ns | 370.0 ns | −8.6% | 2 → 0 | 128 → 0 |
| Inspect two changes and count rows | 1.60 µs | 1.45 µs | −9.5% | 11 → 0 | 6,528 → 0 |
| Validate and invoke a callback | 1.65 µs | 1.47 µs | −10.6% | 11 → 0 | 6,528 → 0 |

Short decimals fit inside a Blood string. The padded prices and sizes have the same values with more trailing zeros. Borrowing avoids retaining a separate copy. If data must survive a book update, keep an owned level or call `pair.to_quote_pair()` before updating. The [allocation tests](coverage.md#guard-allocations-in-the-hot-path) cover specific warmed inputs.

Borrowing reduced the median time of both 32-level scans and the paired read in all eight runs. Copying the short quote needed no heap allocation and took about 9 ns more than borrowing it. Keep the owned form if it simplifies handing data to another task. Padded quotes needed two allocations to copy both levels. Prices with more than 18 significant fractional places can still require arbitrary-precision arithmetic.

In the last two cases the reusable decoder avoided 11 allocations and 6,528 allocated bytes per frame. Its median was lower in eight of eight inspection runs and seven of eight callback runs. These messages kept token order stable. A new identifier, a longer array or a change of event type can require new storage.

## Delivery through a shared connection

[Delivery](../examples/discover/delivery.blood) starts before the producer submits the first text frame to `SharedFeed.receive_reusing`. Timing stops after the reader applies the last update. Each process handles 32,768 messages per configuration. Acknowledgement waits count toward throughput. Latency covers the **entire burst**, including the 64-message case.

**First 12 pairs**

| Messages | p50 | p95 | p99 | Lower p50 | Messages/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 8.15 µs → 14.46 µs | 16.47 µs → 16.22 µs | 39.53 µs → 55.12 µs | 6/12 | 42,969 → 42,086 |
| 64 | 365.64 µs → 263.59 µs | 413.03 µs → 349.99 µs | 519.74 µs → 480.18 µs | 11/12 | 176,051 → 230,955 |

**Repeat with 48 pairs**

| Messages | p50 | p95 | p99 | Lower p50 | Messages/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 15.29 µs → 6.03 µs | 17.70 µs → 16.73 µs | 44.92 µs → 42.78 µs | 37/48 | 42,789 → 53,553 |
| 64 | 362.46 µs → 279.65 µs | 422.03 µs → 341.06 µs | 595.15 µs → 475.08 µs | 45/48 | 169,047 → 214,119 |

[Dispatch](../examples/discover/fanout.blood) stops at the final enqueue. The reader checks each delivery afterwards. One matching reader among 512 is the last registered reader. Each process times 1,024 updates per configuration. Both tables show the first twelve pairs and a separate run of 48 pairs. An earlier build gave conflicting results for single-message delivery. We scheduled both lengths before starting this measurement series.

**First 12 pairs**

| Price rows | Readers matched | p50 | Change | Lower p50 | p99 |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 1 of 1 | 1.73 µs → 1.43 µs | −17.6% | 9/12 | 3.58 µs → 3.08 µs |
| 1 | 1 of 512 | 3.41 µs → 2.86 µs | −16.1% | 11/12 | 6.16 µs → 6.91 µs |
| 1 | 512 of 512 | 169.82 µs → 168.29 µs | −0.9% | 6/12 | 326.72 µs → 349.26 µs |
| 2 | 1 of 1 | 2.60 µs → 2.12 µs | −18.5% | 12/12 | 5.15 µs → 3.61 µs |
| 2 | 1 of 512 | 4.82 µs → 4.10 µs | −14.9% | 11/12 | 11.41 µs → 7.86 µs |
| 2 | 512 of 512 | 192.63 µs → 190.78 µs | −1.0% | 8/12 | 433.81 µs → 475.59 µs |
| 6 | 1 of 1 | 5.09 µs → 4.02 µs | −21.0% | 9/12 | 22.86 µs → 7.97 µs |
| 6 | 1 of 512 | 8.79 µs → 6.71 µs | −23.6% | 8/12 | 29.37 µs → 20.25 µs |
| 6 | 512 of 512 | 397.51 µs → 395.34 µs | −0.6% | 6/12 | 914.61 µs → 862.05 µs |

**Repeat with 48 pairs**

| Price rows | Readers matched | p50 | Change | Lower p50 | p99 |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 1 of 1 | 1.71 µs → 1.41 µs | −17.6% | 46/48 | 3.31 µs → 2.61 µs |
| 1 | 1 of 512 | 3.46 µs → 2.90 µs | −16.1% | 39/48 | 7.45 µs → 5.90 µs |
| 1 | 512 of 512 | 170.49 µs → 169.96 µs | −0.3% | 21/48 | 398.01 µs → 408.81 µs |
| 2 | 1 of 1 | 2.57 µs → 2.11 µs | −17.8% | 45/48 | 4.72 µs → 3.64 µs |
| 2 | 1 of 512 | 4.75 µs → 4.09 µs | −13.9% | 31/48 | 9.49 µs → 7.41 µs |
| 2 | 512 of 512 | 209.15 µs → 205.42 µs | −1.8% | 26/48 | 533.63 µs → 483.85 µs |
| 6 | 1 of 1 | 5.12 µs → 3.91 µs | −23.6% | 41/48 | 19.57 µs → 8.16 µs |
| 6 | 1 of 512 | 8.61 µs → 6.60 µs | −23.4% | 35/48 | 28.20 µs → 19.21 µs |
| 6 | 512 of 512 | 400.73 µs → 395.32 µs | −1.4% | 27/48 | 859.94 µs → 831.97 µs |

For a burst of 64, p50 fell in 11 of the first 12 pairs and 45 of the next 48. In the repeat, the change between column medians (−22.8%) closely matched the median change within each pair (−22.7%). The p95 fell in 41 of 48 pairs.

Single-message results varied sharply. The first series gave a higher p50 for the development build in the table and a six-to-six split across pairs. The repeat gave a lower p50 in 37 of 48 pairs, but the change between column medians (−60.6%) exaggerated the typical change within a pair (−6.8%). Only 23 pairs improved at p99. The scheduling check below explores that spread.

With one matching reader among 512, median dispatch improved at every row count in both series. Sending to all 512 readers still requires an owned event per queue. All three broadcast medians were within 2% of the baseline and the p99 moved in both directions.

## How much can the same executable vary?

Even with one message per acknowledgement, the interval from the start of decoding to the reader applying the update includes time waiting for another task to run. To measure how much results depend on CPU placement, we kept `BLOOD_THREADS=2` and ran the [same delivery program](../examples/discover/delivery.blood) in two settings. The process could use both logical CPUs or only one of them. Each worker in a process inherits the same allowed set.

In each of 24 blocks the [repeatability check](../benchmarks/check-affinity.py) ran each executable twice per setting, for 192 timed processes. It balanced which build ran first, which setting came first and which CPU was used in the one-CPU control. It compares the adjacent launches of different builds. For each build it also checks how often the higher p50 from its two launches was at least **twice** the lower p50.

| Allowed CPUs | Burst | p50, v0.1.0 → development | Lower p50 | Repeats ≥2×, v0.1.0 | Repeats ≥2×, development |
| --- | ---: | ---: | ---: | ---: | ---: |
| Both | 1 | 11.13 → 10.64 µs | 32/48 | 9/24 | 12/24 |
| Both | 64 | 334.19 → 263.09 µs | 36/48 | 0/24 | 0/24 |
| One | 1 | 3.70 → 3.40 µs | 48/48 | 0/24 | 0/24 |
| One | 64 | 344.56 → 243.40 µs | 47/48 | 0/24 | 0/24 |

Single-message median latency was sensitive to the allowed CPUs. With either CPU alone, successive runs of the same build differed by a factor of 1.01 at the median. With both CPUs allowed, the median factor rose to 1.34 for v0.1.0 and 2.29 for the development build. On two CPUs the single-message p99 rose from 38.30 to 42.14 µs, with 20 faster pairs out of 48. A reliable reduction in single-message tail latency remains unproven.

Treat each control as a diagnostic. Restricting both workers to one CPU changes how the producer and consumer can overlap. The check does not trace individual scheduler decisions. It cannot establish how often a live feed will enter either regime.

## Reproduce the measurements

Use [the matched comparison commands](../CONTRIBUTING.md#compare-market-streams-across-revisions) in a checkout containing both revisions. Pass `--candidate e840775f391c61e0c2202f4b25ee5164c1150f95` to the two-revision runners. For the same-revision methods, use that commit in a clean working tree.

Run [local CI](../CONTRIBUTING.md#run-ci-locally) and [the book model](../benchmarks/README.md#replay-missing-and-duplicate-updates) before timing. The five model seeds used here were `0`, `42`, `2127`, `20261229` and `4294967295`. With 64 markets per seed they exercised 1,697,536 book states and 2,974,362 ranked levels. The timing runner uses `20261229`. The [five-SDK comparison](../benchmarks/README.md) has its own revisions and measures different operations.

We also ran the [event comparison](../benchmarks/README.md#compare-decoded-market-events) on seven fixtures, the timed synthetic input and 1,578 recorded public frames from 40 markets. The three decoders agreed on the selected fields of all 4,376 events, including 49,774 book levels and 13,400 change rows. This is a separate check from the [full comparison ledger](parity.md#reading-the-comparison-results), which includes invalid inputs and known differences. Only the synthetic input contributed timings.
