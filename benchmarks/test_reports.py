"""Small offline checks. This never starts a compiler or imports another SDK."""

import copy
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
import gzip
import json
from pathlib import Path
from random import Random
from runpy import run_path
from statistics import median
from tempfile import TemporaryDirectory
import unittest

from cards import quotes as quotes_card, replay as replay_card
from inputs import BATCH, KINDS, ROWS, frames, projection
from run import verify_report
import stream_report
from summary import LANGUAGES, NATIVE, build_summary, runtime_summary, schedule

HERE = Path(__file__).resolve().parent


class BalancedQueueTests(unittest.TestCase):
    def test_rotation_balances_each_cpu_and_executable(self):
        schedule = list(stream_report.BALANCE["plan"]([0, 1, 2, 3, 4]))
        self.assertEqual(len(schedule), 60)
        for cpu in range(5):
            local = [s for s in schedule if s[0][0] == cpu]
            self.assertEqual(len(local), 12)
            self.assertEqual({pair[1] for pair, _, _ in local}, {(cpu - 1) % 5})
            for side in ("before", "after"):
                self.assertEqual(sum(first == side for _, _, [first, _] in local), 6)
                for mode in ("direct", "single", "burst"):
                    self.assertEqual(sum(first == side and modes[0] == mode
                                         for _, modes, [first, _] in local), 2)

    def test_missing_trials_bad_ranks_and_changed_binaries_fail(self):
        runner = stream_report.BALANCE
        data = stream_report.read("queue-balance")
        cpus = data["cpus"]
        trials = data["trials"]
        with self.assertRaisesRegex(ValueError, "Missing trials"):
            runner["summarize"](cpus, trials[:-1])
        with self.assertRaisesRegex(ValueError, "order changed"):
            runner["summarize"](cpus, trials[::-1])
        with self.assertRaisesRegex(ValueError, "Bad ranks"):
            bad = copy.deepcopy(trials)
            bad[25]["burst"]["after"]["p99"] = False
            runner["summarize"](cpus, bad)
        with self.assertRaisesRegex(ValueError, "program_sha256"):
            runner["verify"]({**data, "program_sha256": {}}, data)
        with self.assertRaisesRegex(ValueError, "statistics"):
            runner["verify"]({**data, "summary_ns": {}}, data)


class StreamPreviewTests(unittest.TestCase):
    def test_measured_medians_match_the_guide(self):
        report = stream_report.load()
        guide = (HERE / "README.md").read_text().splitlines()
        for metric, label in (("p50", "p50"), ("p95", "p95"), ("p99", "p99"), ("p999", "p99.9")):
            row = report["readers"]["summary_ns"]["all"][metric]
            values = " | ".join(f"{row[key]['median']:,.1f}" for key in ("before", "after", "dedicated"))
            self.assertIn(f"| {label} | {values} | {row['after']['lower']}/60 | {row['dedicated']['lower']}/60 |", guide)
            replay = report["replay"]["summary"]["all_changes"][metric + "_ns"]
            self.assertIn(f"| {label} | {replay['before']:,.1f} | {replay['after']:,.1f} | {replay['lower_pairs']}/8 |", guide)
        for mode, label in (("direct", "Direct"), ("single", "Shared"), ("burst", "Shared burst")):
            values = report["quotes"]["summary_ns"][mode]
            for metric, name in (("p50", "p50"), ("p99", "p99"), ("p999", "p99.9")):
                v = values[metric]
                self.assertIn(f"| {label} {name} | {v['before']:,.1f} | {v['after']:,.1f} | {v['lower_pairs']}/12 |", guide)

        for mode, label in (("direct", "Direct"), ("single", "Shared"), ("burst", "Shared burst")):
            row = report["balanced"]["summary_ns"]["all"][mode]["p99"]
            self.assertIn(f"| {label} | {row['before']:,.1f} | {row['after']:,.1f} | {row['lower_pairs']}/60 |", guide)
        self.assertEqual(report["p99_lower_pairs"], {"direct": 34, "single": 11, "burst": 16})
        for name, label in (("alternate", "Alternate"), ("repeat", "Repeat"), ("identical", "Identical binary")):
            row = report["controls"][name]
            cpu = ", ".join(map(str, row["cpus"]))
            metrics = [row["summary_ns"][m]["p99"] for m in ("direct", "single", "burst")]
            cells = " | ".join(f"{r['before']:,.1f} → {r['after']:,.1f}" for r in metrics)
            self.assertIn(f"| [{label}](v0.1.4/{name}.json.gz) | {cpu} | {cells} |", guide)

    def test_identical_control_requires_matching_executables(self):
        quotes = stream_report.read("quote-latency")
        other = {**quotes, "revisions": stream_report.IDENTICAL}
        with self.assertRaisesRegex(ValueError, "control binaries"):
            stream_report.check_control("identical", other, quotes)
        with self.assertRaisesRegex(ValueError, "control trials"):
            stream_report.check_control("alternate", quotes, quotes)

    def test_reject_mixed_experiments(self):
        readers, quotes, replay = map(stream_report.read, ("book-stream", "quote-latency", "market-replay"))
        for field, value, issue in (
            ("compiler", "blood 0.0.30 (other)", "host or compiler"),
            ("revisions", {**stream_report.REVISIONS, "after": "0" * 40}, "revisions"),
            ("pairs", quotes["pairs"][:-2], "quote pairs"),
            ("cpus", [2, 3], "quote pairs"),
            ("tape_sha256", {}, "quote inputs"),
            ("program_sha256", {**quotes["program_sha256"], "before": "0" * 64}, "quote binaries"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, issue):
                stream_report.check_experiment(readers, {**quotes, field: value}, replay)


class CampaignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = json.loads((HERE / "runtime.json").read_text())
        cls.builds = json.loads((HERE / "builds.json").read_text())

    def test_complete_runs(self):
        for data, size in ((self.runtime, 15), (self.builds, 3)):
            self.assertEqual(data["rounds"], size)
            verify_report(data)
        self.assertEqual(self.runtime["cpu"], self.builds["cpu"])
        for name in NATIVE:
            self.assertEqual(self.runtime["pins"][name], self.builds["pins"][name])
            self.assertEqual(self.runtime["versions"][name], self.builds["versions"][name])

    def test_published_throughput(self):
        # The two public tables must not silently retain a faster, outdated run.
        results = self.runtime["summary"]
        for path in (HERE / "README.md", HERE.parent / "README.md"):
            lines = path.read_text().splitlines()
            for key, title in zip(
                KINDS, ("Best bid and ask", "Last trade", "Paired price change", "128-level book")
            ):
                rates = [format(results[sdk][key]["median"], ",.0f") for sdk in LANGUAGES]
                self.assertIn("| " + " | ".join([title, *rates]) + " |", lines, f"{path}: {key}")
                if path == HERE / "README.md":
                    ranges = [f"{results[s][key]['minimum']:,.0f}–{results[s][key]['maximum']:,.0f}" for s in LANGUAGES]
                    self.assertIn("| " + " | ".join([title, *ranges]) + " |", lines)

        times = {
            (row["round"], row["sdk"]): median(row["batches_ns"]["price_change"])
            for row in self.runtime["processes"]
        }
        total = self.runtime["rounds"]
        faster = sum(times[i, "Blood"] < times[i, "Rust"] for i in range(1, total + 1))
        rates = [results[sdk]["price_change"]["median"] for sdk in ("Blood", "Rust")]
        guide = (HERE / "README.md").read_text()
        gap = rates[0] / rates[1] - 1
        direction = "higher" if gap > 0 else "lower"
        self.assertIn(f"Blood’s median throughput was {abs(gap):.2%} {direction} than Rust’s", guide)
        self.assertIn(f"Blood had the higher rate in {faster} of {total} rounds", guide)
        for name, revision in self.runtime["pins"].items():
            link = "commit" if name == "Blood" else "tree"
            self.assertIn(f"/{link}/{revision}", guide)

    def test_published_memory_startup_and_builds(self):
        guide = (HERE / "README.md").read_text().splitlines()
        for data, fields in [
            (self.runtime, [("peak_mib", 2), ("startup_ms", 3)]),
            (self.builds, [("clean_s", 2), ("unchanged_ms", 1), ("edit_ms", 1), ("disk_mib", 1)]),
        ]:
            for sdk, row in data["summary"].items():
                cells = ["Go*" if sdk == "Go" else sdk]
                for field, decimals in fields:
                    mid, low, high = [f"{row[field][k]:,.{decimals}f}" for k in ("median", "minimum", "maximum")]
                    cells.append(f"{mid} ({low}–{high})")
                self.assertIn("| " + " | ".join(cells) + " |", guide)

    def test_build_instructions_survive_table_refresh(self):
        guide = (HERE / "README.md").read_text().splitlines()
        for sdk, command, cache in (
            ("Blood", "blood --frozen build", "BLOOD_CACHE_DIR"),
            ("Go", "go build", "GOCACHE"),
            ("Rust", "cargo build", "CARGO_TARGET_DIR"),
        ):
            rows = [line for line in guide if line.startswith(f"| {sdk} | `{command}")]
            self.assertEqual(len(rows), 1, sdk)
            self.assertIn(f"`{cache}`", rows[0])

    def test_published_replay(self):
        report = replay_card.load(HERE / "market-replay.json.gz", self.runtime)
        summary = report["summary"]
        guide = (HERE / "README.md").read_text().splitlines()
        for p, key in (("p50", "p50"), ("p95", "p95"), ("p99", "p99"), ("p99.9", "p999")):
            metric = summary["all_changes"][key + "_ns"]
            a, b = metric["before"] / 1000, metric["after"] / 1000
            self.assertIn(f"| Price change {p} | {a:.2f} µs | {b:.2f} µs | {metric['lower_pairs']}/8 |", guide)
        m = summary["full_replay"]["allocs"]
        self.assertIn(f"| Allocations per replay | {m['before']:,.0f} | {m['after']:,.0f} | {m['lower_pairs']}/8 |", guide)

    def test_replay_must_use_matching_revisions_host_and_workload(self):
        with gzip.open(HERE / "market-replay.json.gz", "rt") as stream:
            data = json.load(stream)
        for key, value, message in (
            ("revisions", {**data["revisions"], "after": "0" * 40}, "revisions"),
            ("loopback_only", False, "host"),
            ("processor", "other", "host"),
            ("cpu", data["cpu"] + 1, "host"),
            ("pairs", data["pairs"][:-2], "paired trials"),
            ("workload_sha256", {}, "workload"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                replay_card.validate({**data, key: value}, self.runtime)

    def test_replay_cli_verifies_the_experiment(self):
        with gzip.open(HERE / "market-replay.json.gz", "rt") as stream:
            data = json.load(stream)
        check = replay_card.RUNNER["verify_report"]
        for key, value, message in (
            ("compiler", "blood 0.0.30 (test)", "workload"),
            ("program_sha256", {}, "program_sha256"),
            ("revisions", dict.fromkeys(data["revisions"], "0" * 40), "Identical revisions"),
            ("loopback_only", False, "loopback"),
            ("cpu", True, "CPU"),
            ("observer_sha256", "", "program changed"),
            ("asset_sha256", "", "inputs changed"),
            ("tape_sha256", "", "inputs changed"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                check({**data, key: value})

    def test_rotation(self):
        for names in (NATIVE, LANGUAGES):
            for position in range(len(names)):
                self.assertCountEqual((schedule(names, i)[position] for i in range(len(names))), names)

    def test_book_order_and_two_outcomes(self):
        for count in BATCH:
            self.assertEqual(count % ROWS, 0)
        for i in range(ROWS):
            messages = list(frames(i))
            self.assertEqual([r["event_type"] for r in messages], list(KINDS))
            quote, trade, update, book = messages
            self.assertEqual(quote["best_bid"], trade["price"])
            yes, no = update["price_changes"]
            self.assertNotEqual(yes["asset_id"], no["asset_id"])
            self.assertEqual(Decimal(yes["price"]) + Decimal(no["price"]), 1)
            self.assertEqual(Decimal(yes["best_ask"]) + Decimal(no["best_bid"]), 1)
            self.assertEqual([yes["side"], no["side"]], ["BUY", "SELL"])
            for key in ("bids", "asks"):
                prices = [Decimal(row["price"]) for row in book[key]]
                self.assertEqual(len(prices), 64)
                self.assertEqual(prices, sorted(set(prices), reverse=(key == "asks")))
            self.assertEqual(book["bids"][-1]["price"], quote["best_bid"])
            self.assertEqual(book["asks"][-1]["price"], quote["best_ask"])
            self.assertEqual(len(projection(book).split()), 260)

    def test_reject_missing_or_reordered_processes(self):
        changed = copy.deepcopy(self.runtime)
        rows = changed["processes"]
        rows.reverse()
        with self.assertRaisesRegex(ValueError, "order"):
            runtime_summary(changed)
        rows.pop()
        with self.assertRaisesRegex(ValueError, "process count"):
            runtime_summary(changed)

    def test_reject_partial_message_or_timer(self):
        changed = copy.deepcopy(self.runtime)
        row = changed["processes"][0]
        row["checksums"]["book"] -= 1
        with self.assertRaisesRegex(ValueError, "checksum"):
            runtime_summary(changed)
        row["checksums"]["book"] += 1
        row["batches_ns"]["price_change"][1] = 0
        with self.assertRaisesRegex(ValueError, "timed batches"):
            runtime_summary(changed)

    def test_reject_wrong_inputs(self):
        for field, value, expected in (
            ("measured_batches", 0, "batch counts"),
            ("transcript_sha256", "0" * 64, "workload digest"),
            ("network", "online", "network isolation"),
            ("binary_or_module_sha256", {}, "adapter digests"),
            ("cpus", [1, 2], "affinity"),
        ):
            with self.subTest(field=field):
                changed = copy.deepcopy(self.runtime)
                changed[field] = value
                with self.assertRaisesRegex(ValueError, expected):
                    verify_report(changed)
        changed = copy.deepcopy(self.runtime)
        changed["pins"]["Go"] = "1" * 40
        with self.assertRaisesRegex(ValueError, "runtime inputs"):
            verify_report(changed)

    def test_reject_timing_loss(self):
        changed = copy.deepcopy(self.runtime)
        row = changed["processes"][-1]
        row["batches_ns"]["last_trade_price"].pop()
        with self.assertRaisesRegex(ValueError, "timed batches"):
            runtime_summary(changed)
        del row["batches_ns"]["last_trade_price"]
        with self.assertRaisesRegex(ValueError, "workload coverage"):
            runtime_summary(changed)

    def test_reject_wrong_executable(self):
        changed = copy.deepcopy(self.builds)
        steps = changed["trials"][1]["steps"]
        steps["edit"]["output"] = "ready-a"
        with self.assertRaisesRegex(ValueError, "wrong executable"):
            build_summary(changed)

    def test_reject_stale_binary(self):
        changed = copy.deepcopy(self.builds)
        steps = changed["trials"][0]["steps"]
        steps["edit"]["sha256"] = steps["unchanged"]["sha256"]
        with self.assertRaisesRegex(ValueError, "stale executable"):
            build_summary(changed)

    def test_reject_incomplete_build(self):
        changed = copy.deepcopy(self.builds)
        steps = changed["trials"][0]["steps"]
        steps["clean"]["cache_files"] = 0
        with self.assertRaisesRegex(ValueError, "empty build cache"):
            build_summary(changed)
        del steps["clean"]
        with self.assertRaisesRegex(ValueError, "phases"):
            build_summary(changed)

    def test_reject_changed_summaries_and_sources(self):
        for original in (self.runtime, self.builds):
            changed = copy.deepcopy(original)
            changed["summary"]["Blood"].clear()
            with self.assertRaisesRegex(ValueError, "statistics"):
                verify_report(changed)
            changed["inputs_sha256"]["decode.rs"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "source digests"):
                verify_report(changed)


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.replay = run_path(str(HERE / "verify-books.py"))

    def test_complementary_wire_order(self):
        model = self.replay["Market"](1, Random(42))
        yes, no = model.snapshots()
        self.assertNotEqual(yes["asset_id"], no["asset_id"])
        for side, opposite in [("bids", "asks"), ("asks", "bids")]:
            prices = [Decimal(row["price"]) for row in yes[side]]
            self.assertEqual(prices, sorted(set(prices), reverse=side == "asks"))
            self.assertEqual(len(prices), 64)
            self.assertEqual([1 - p for p in prices], [Decimal(row["price"]) for row in no[opposite]])
            self.assertEqual([v["size"] for v in yes[side]], [v["size"] for v in no[opposite]])

    def test_retimed_changes_and_independent_recovery(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            counts = self.replay["scenario"](path, 42, 1)
            frames = (path / "frames.ndjson").read_text().splitlines()
            targets = (path / "targets.txt").read_text().splitlines()
            rows = (path / "expected.txt").read_text().splitlines()
        pairs = [rows[3 * i + 1 : 3 * i + 3] for i in range(len(frames))]
        self.assertEqual(len(targets), len(frames))
        self.assertEqual([line.count(" |") for line in pairs[0]], [2, 2])
        self.assertEqual(
            sum(len(block.split()) // 2 for pair in pairs for line in pair for block in line.split(" |")[1:]),
            counts["rank_checks"],
        )
        self.assertEqual(len(rows), len(frames) * 3 + 5)
        self.assertEqual(rows[-1], "cleared")
        self.assertEqual(counts["lost"], 1)
        gap = self.replay["GAP"]
        start = pairs.index([gap, gap])
        flags = [[row == gap for row in pair] for pair in pairs[start : start + 7]]
        self.assertEqual(flags, [[True, True]] * 3 + [[False, True]] * 2 + [[False, False]] * 2)
        self.assertEqual(pairs[start + 5], pairs[start + 6])
        repeated = 0
        for i in range(1, len(frames)):
            if frames[i] == "PONG":
                self.assertEqual(targets[i], "1")
                self.assertEqual(pairs[i], [row.split(" |")[0] for row in pairs[i - 1]])
                continue
            self.assertEqual(targets[i], "0")
            if frames[i - 1] == "PONG":
                continue
            a, b = (json.loads(frame) for frame in frames[i - 1 : i + 1])
            if not all(isinstance(v, dict) and "price_changes" in v for v in (a, b)):
                continue
            if a["price_changes"] == b["price_changes"] and a["timestamp"] != b["timestamp"]:
                self.assertEqual(int(b["timestamp"]) - int(a["timestamp"]), 60_000)
                self.assertEqual(pairs[i - 1], pairs[i])
                repeated += 1
        self.assertGreater(repeated, 0)
        self.assertEqual(repeated, counts["retimed"])

    def test_reject_wrong_depth_and_truncated_or_extra_observations(self):
        check = self.replay["check_observations"]
        prefix = "levels 0" + " 0.400 8.000000" * 32
        expected = ["frame 0 2 0", "T left", "T right", prefix + " 0.300 17.005400", "cleared"]
        check(expected, list(expected), 42, 1, 1)
        with self.assertRaisesRegex(SystemExit, r"Seed 42, frame 0, slot 1"):
            check(expected, [expected[0], "G"] + expected[2:], 42, 1, 1)
        with self.assertRaisesRegex(SystemExit, r"final depth.*17\.005400.*17\.005401"):
            check(expected, expected[:3] + [prefix + " 0.300 17.005401", "cleared"], 42, 1, 1)
        for changed in (expected[:-1], expected + ["extra"]):
            with self.assertRaisesRegex(SystemExit, "final depth or disconnect"):
                check(expected, changed, 42, 1, 1)


class IngestTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = run_path(str(HERE / "compare-replay.py"))

    def test_core_reader_uses_the_workspace_uint_without_http_grants(self):
        with TemporaryDirectory() as tmp:
            self.module["BOOKS"]["core_workspace"](Path(tmp))
            manifest = Path(tmp, "workspace.blood").read_text()
            self.assertIn(manifest.splitlines()[1], (HERE.parent / "workspace.blood").read_text())
            self.assertNotIn("grants", manifest)
            lock = Path(tmp, "package.lock").read_text()
            self.assertEqual(lock.count("LockedDep {"), 1)
            self.assertIn('name: "uint"', lock)
            self.assertIn(lock.split("deps: [", 1)[1].rsplit("]", 1)[0].strip(),
                          (HERE.parent / "package.lock").read_text())

    def test_workspace_comparison_requires_the_selected_toolchain(self):
        require_compiler = self.module["COMPARE"]["require_compiler"]
        for version in ("0.0.26", "0.0.28", "0.0.29", "0.0.30"):
            pin = f'Workspace {{\n    toolchain: "{version}"\n}}\n'
            require_compiler(pin, f"blood {version} (#1234)")
            for manifest, compiler in (("", version), (pin + pin, version),
                                       (pin, version + "0"), (pin, "0.0.27")):
                with self.assertRaisesRegex(ValueError, "workspace.blood"):
                    require_compiler(manifest, f"blood {compiler} (#1234)")

    def sample(self):
        labels = ["initial", "changes_2", "changes_4", "changes_6", "snapshot_pair", "snapshot", "snapshot", "PONG"]
        times = [100, 10, 20, 30, 75, 60, 61, 5]
        # Each process has its own distribution. A tail across pooled processes
        # need not equal the median of the individual process tails.
        def run(scale):
            return [{"ns": [t * scale for t in times], "allocs": 23, "heap_bytes": 512, "buffer_copies": 0}
                    for _ in range(self.module["REPETITIONS"])]

        data = {
            "format": 1, "markets": self.module["MARKETS"], "seed": self.module["SEED"],
            "labels": labels, "class_sha256": self.module["label_hash"](labels),
            "counts": {"frames": len(labels), "lost": 1, "events": self.module["MARKETS"] * 2 + 7, "heartbeats": 1},
            "pairs": [
                {"order": ["before", "after"], "before": run(4), "after": run(2)},
                {"order": ["after", "before"], "before": run(2), "after": run(2)},
            ],
        }
        data["summary"] = self.module["compare"](data)
        return data

    def test_nearest_rank_and_paired_ingest(self):
        data = self.sample()
        self.module["verify"](data)
        edits = data["summary"]["all_changes"]
        self.assertEqual(edits["p50_ns"], {"before": 60, "after": 40, "change_pct": -33.333, "lower_pairs": 1})
        self.assertEqual(edits["n"]["before"], 3 * self.module["REPETITIONS"])
        self.assertEqual(edits["p99_ns"]["before"], 90)
        self.assertEqual(data["summary"]["full_replay"]["allocs"]["before"], 23)
        self.assertNotIn("change_pct", data["summary"]["full_replay"]["buffer_copies"])

    def test_nonzero_remaining_allocations_do_not_round_to_a_total_reduction(self):
        # The displayed precision should preserve the stored percentage.
        original = self.sample()["summary"]["full_replay"]["allocs"]
        values = dict(before=11964, after=6, change_pct=-99.95, lower_pairs=8)
        self.assertEqual(set(values), set(original))
        report = {name: {} for name in ("all_changes", "changes_2", "changes_4", "changes_6",
                                         "initial", "snapshot", "snapshot_pair", "PONG")}
        report["full_replay"] = {"allocs": values}
        text = StringIO()
        with redirect_stdout(text):
            self.module["show"](report)
        self.assertIn("-99.950%", text.getvalue())

    def test_replay_extreme_tail_requires_enough_observations(self):
        def replay(n):
            row = dict(allocs=12, heap_bytes=3328, buffer_copies=0, ns=list(range(1, n + 1)))
            return self.module["summarize"]([row] * self.module["REPETITIONS"], ["changes_2"] * n)

        self.assertNotIn("p999_ns", replay(32)["all_changes"])
        # Each latency occurs 31 times in this artificial replay.
        stats = replay(2000)["all_changes"]
        self.assertEqual(stats["p999_ns"], 1998)
        self.assertEqual(stats["p100_ns"], 2000)

    def test_reject_missing_samples_and_inconsistent_timing_reports(self):
        for case in ("frame", "zero", "count", "class", "trial", "order", "pair", "summary", "counter"):
            with self.subTest(case=case), self.assertRaises(ValueError):
                data = self.sample()
                first = data["pairs"][0]["before"]
                if case == "frame":
                    first[0]["ns"].pop()
                elif case == "zero":
                    first[0]["ns"][3] = 0
                elif case == "count":
                    data["counts"]["events"] += 1
                elif case == "class":
                    data["labels"][3] = "changes_2"
                elif case == "trial":
                    first.pop()
                elif case == "order":
                    data["pairs"][1]["order"].reverse()
                elif case == "pair":
                    data["pairs"].pop()
                elif case == "summary":
                    data["summary"]["changes_4"]["p99_ns"]["after"] = 0
                else:
                    first[1]["allocs"] = -1
                self.module["verify"](data)



class QuoteTimingTests(unittest.TestCase):
    def test_nearest_rank_uses_integer_counts_and_preserves_the_tail(self):
        fn = quotes_card.RUNNER["summarize"]
        hist = [[1, 500], [12, 450], [13, 40], [42, 9], [100, 1]]
        self.assertEqual(fn(hist, 1000), dict(p50=1, p95=12, p99=13, p999=42, maximum=100))
        self.assertEqual(fn([[20, 1], [21, 2]], 3)["p50"], 21)
        for bad in ([], hist[:-1], hist + [[101, 1]], hist[::-1], [[1, 500], [1, 500]], [[0, 1000]],
                    [[1, 0], [2, 1000]], [[2, 1000.0]], [[True, 1000]], [[1, -3], [2, 1003]]):
            with self.subTest(invalid=bad), self.assertRaises(ValueError):
                fn(bad, 1000)

    def test_balanced_mode_rotation_and_paired_tails(self):
        mod = quotes_card.RUNNER
        pairs = []
        for i in range(6):
            modes, order = mod["schedule"](i)
            hist = dict(before=[[12, mod["COUNT"]]], after=[[10 + i, mod["COUNT"]]])
            pairs.append({"modes": modes, "order": order, **{k: copy.deepcopy(hist) for k in modes}})
        self.assertEqual([p["modes"][0] for p in pairs[::2]], list(mod["MODES"]))
        metric = mod["compare"](pairs)["burst"]["p999"]
        self.assertEqual(metric["after_range"], [10, 15])
        self.assertEqual((metric["after"], metric["lower_pairs"]), (12.5, 2))
        for key in ("modes", "order", "burst", "single", "direct"):
            bad = copy.deepcopy(pairs)
            if key in ("modes", "order"):
                bad[1][key].reverse()
            else:
                del bad[2][key]["after"]
            with self.subTest(invalid=key), self.assertRaises(ValueError):
                mod["compare"](bad)
        with self.assertRaises(ValueError):
            mod["compare"](pairs[:-1])

    def test_recovery_snapshot_carries_the_skipped_depth(self):
        tape = quotes_card.RUNNER["TAPE"]
        with TemporaryDirectory() as path:
            tmp = Path(path)
            tape["write"](tmp, recovery=True)
            n = tape["MARKETS"]
            with (tmp / "edits.ndjson").open() as stream:
                edits = [json.loads(next(stream)) for _ in range(n * 2)]
            fresh = [json.loads(row) for row in (tmp / "replacement.ndjson").read_text().splitlines()]
            self.assertEqual(len(fresh), 2 * n)
            for i in range(n):
                snapshots = fresh[2 * i:2 * i + 2]
                changes = {c["asset_id"]: c for c in edits[i + n]["price_changes"]}
                for book, side in zip(snapshots, ["bids", "asks"]):
                    event = changes[book["asset_id"]]
                    self.assertEqual(book["timestamp"], edits[i + n]["timestamp"])
                    self.assertEqual(book["seq"], event["seq"])
                    self.assertEqual(book["epoch"], event["epoch"])
                    self.assertEqual(book[side][-1], {k: event[k] for k in ("price", "size")})

    def test_current_and_archived_workload_pins_are_distinct(self):
        runner = quotes_card.RUNNER
        workload = runner["BOOKS"]["workload"]
        current = workload("blood 0.0.30 (test)", runner["FILES"])
        self.assertEqual(current, runner["hashes"](HERE.parent, runner["FILES"]))
        with gzip.open(HERE / "quote-latency.json.gz", "rt") as stream:
            old = json.load(stream)
        self.assertNotEqual(old["workload_sha256"]["package.lock"], current["package.lock"])
        for compiler in ("blood 0.0.30 (test)", "blood 0.0.29 (other)", "blood 0.0.300 (test)"):
            with self.assertRaises(ValueError):
                runner["verify"]({**old, "compiler": compiler})

    def test_published_quote_medians_are_reproducible(self):
        runtime = json.loads((HERE / "runtime.json").read_text())
        with gzip.open(HERE / "quote-latency.json.gz", "rt") as stream:
            data = json.load(stream)
        report = quotes_card.validate(data, runtime)
        self.assertEqual(report["count"], 32768)
        guide = (HERE / "README.md").read_text().splitlines()
        for mode, title in (("direct", "Direct"), ("single", "Shared"), ("burst", "Shared burst")):
            for key, label in (("p50", "p50"), ("p95", "p95"), ("p99", "p99"), ("p999", "p99.9")):
                row = report["summary_ns"][mode][key]
                times = [f"{row[k] / 1000:,.2f} µs" for k in ("before", "after")]
                self.assertIn(f"| {title} {label} | {times[0]} | {times[1]} | {row['lower_pairs']}/12 |", guide)
        for key, value in (("cpus", [3, 3]), ("processor", "other"), ("workload_sha256", {}),
                           ("loopback_only", False), ("revisions", {}), ("program_sha256", {}),
                           ("count", 0), ("tape_sha256", {}), ("pairs", data["pairs"][:-2]), ("summary_ns", {})):
            with self.subTest(invalid=key), self.assertRaises(ValueError):
                quotes_card.validate({**data, key: value}, runtime)


class DedicatedReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = run_path(str(HERE / "compare-dedicated.py"))

    def test_rotates_cpus_and_balances_every_position(self):
        plan = self.reader["plan"]
        self.assertEqual(len(list(plan([3]))), 12)
        cpus = [3, 0, 4, 1, 2]
        ordered = list(plan(cpus))
        self.assertEqual([cpu for cpu, _ in ordered[::5]][:5], cpus)
        for c in cpus:
            methods = [row for cpu, row in ordered if cpu == c]
            self.assertEqual(len(methods), 12)
            self.assertEqual(len({tuple(order) for order in methods}), 6)
            self.assertEqual(methods, methods[::-1])
            for positions in zip(*methods):
                for method in self.reader["METHODS"]:
                    self.assertEqual(positions.count(method), 4)
        for bad in ([], [-1], [2, 2], [True], [2.0], ["3"]):
            with self.subTest(cpus=bad), self.assertRaises(ValueError):
                list(plan(bad))

    def test_recomputes_paired_counts_within_each_cpu_and_rejects_lost_readings(self):
        cpus = [2, 0]
        count = self.reader["QUOTE"]["COUNT"]
        trials = [dict(cpu=c, order=order, before=[[10, count]], after=[[10 + c, count]],
                       dedicated=[[8 + c, count]]) for c, order in self.reader["plan"](cpus)]
        calculate = self.reader["summarize"]
        actual = calculate(cpus, trials)
        self.assertEqual(actual["all"]["p999"]["dedicated"], dict(median=9, minimum=8, maximum=10, lower=12))
        self.assertEqual(actual["2"]["p99"]["dedicated"]["lower"], 0)
        self.assertEqual(actual["0"]["p99"]["dedicated"]["lower"], 12)
        self.assertEqual(actual["all"]["p50"]["after"]["lower"], 0)
        for case in ("cpu", "order", "lost", "extra", "missing", "histogram"):
            bad = copy.deepcopy(trials)
            if case == "cpu":
                bad[0]["cpu"] = 0
            elif case == "order":
                bad[0]["order"].reverse()
            elif case == "lost":
                bad.pop()
            elif case == "extra":
                bad[0]["extra"] = []
            elif case == "missing":
                del bad[0]["dedicated"]
            else:
                bad[-1]["after"][0][1] -= 1
            with self.subTest(case=case), self.assertRaises(ValueError):
                calculate(cpus, bad)

    def test_published_dedicated_trials_use_the_quote_inputs(self):
        with gzip.open(HERE / "book-stream.json.gz", "rt") as stream:
            data = json.load(stream)
        with gzip.open(HERE / "quote-latency.json.gz", "rt") as stream:
            quotes = json.load(stream)
        self.reader["verify"](data)
        for field in ("tape_sha256", "compiler", "revisions", "processor", "system", "machine"):
            self.assertEqual(data[field], quotes[field])
        self.assertEqual(data["cpus"], list(range(5)))
        self.assertEqual(len(data["trials"]), 60)
        guide = (HERE / "README.md").read_text().splitlines()
        for method, label in (("before", "v0.1.2 direct"), ("after", "v0.1.3 direct"),
                              ("dedicated", "v0.1.3 BookStream")):
            row = [label]
            for key in ("p50", "p95", "p99", "p999"):
                row.append(f"{data['summary_ns']['all'][key][method]['median'] / 1000:,.3f} µs")
            self.assertIn("| " + " | ".join(row) + " |", guide)
        for key, value in (("format", True), ("cpus", [0]), ("loopback_only", False), ("program_sha256", {}),
                           ("workload_sha256", {}), ("summary_ns", {}), ("tape_sha256", {})):
            with self.subTest(invalid=key), self.assertRaises(ValueError):
                self.reader["verify"]({**data, key: value})


class EventProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = run_path(str(HERE / "compare-events.py"))

    def scenario(self):
        snapshot = {"event_type": "book", "asset_id": "1", "market": "m", "timestamp": "100",
                    "neg_risk": False, "tick_size": "0.01", "last_trade_price": "", "hash": "e" * 40,
                    "bids": [{"price": "0.100", "size": "2.0"}], "asks": []}
        edit = {"event_type": "price_change", "market": "m", "timestamp": "101", "price_changes": [
            {"asset_id": "1", "side": "buy", "price": "0.20", "size": "24",
             "seq": 7, "epoch": "a", "best_bid": "0.20", "best_ask": ""},
            {"asset_id": "2", "side": "sell", "price": "0.80", "size": "24",
             "seq": "07", "epoch": "a"},
        ]}
        frames = ["PONG", json.dumps([snapshot, edit])]
        book = ["1", "book", "m", "m", "100", "1", None, None, "e" * 40, "0.01", None, None,
                "false", "1", "0.100", "2.0", "0"]
        delta = ["1", "price_change", "m", "m", "101", "1", "BUY", "0.20", "24", "a", "7",
                 None, "0.20", None, "2", "SELL", "0.80", "24", "a", "7", None, None, None]
        reports = {k: [json.dumps(book), json.dumps(delta)] for k in ("blood", "typescript", "python")}
        return frames, reports

    def test_complete_ordered_arrays_and_heartbeat(self):
        self.assertEqual(len(self.events["fixtures"]()), 7)
        summary = self.events["compare"](*self.scenario())
        self.assertEqual(summary["counts"], {"frames": 2, "events": 2, "heartbeats": 1, "levels": 1, "changes": 2})
        self.assertEqual(summary["event_types"], {"book": 1, "price_change": 1})

    def test_missing_or_misordered_rows_are_not_matches(self):
        for case in ("missing", "extra", "reorder", "header", "timestamp", "price", "absent", "cursor"):
            frames, reports = self.scenario()
            with self.subTest(case=case), self.assertRaises(ValueError):
                if case == "missing":
                    reports["python"].pop()
                elif case == "extra":
                    reports["typescript"].append(reports["typescript"][0])
                elif case == "reorder":
                    reports["blood"].reverse()
                elif case == "absent":
                    del reports["python"]
                else:
                    index = {"header": 3, "timestamp": 4, "price": 7, "cursor": 10}[case]
                    row = json.loads(reports["typescript"][1])
                    row[index] = "incorrect"
                    reports["typescript"][1] = json.dumps(row)
                self.events["compare"](frames, reports)

    def test_common_projection_mistakes_cannot_hide_wire_changes(self):
        for index, field, value in (
            (0, 8, None), (0, 9, "0.02"), (0, 12, None), (0, 14, "0.1"), (0, 15, "2"),
            (1, 7, "0.2"), (1, 17, "25"), (1, 15, "BUY"), (1, 10, "8"), (1, 12, None), (1, 18, ""),
        ):
            frames, reports = self.scenario()
            with self.subTest(index=index, field=field), self.assertRaisesRegex(ValueError, "Wire depth differs"):
                for lines in reports.values():
                    row = json.loads(lines[index])
                    row[field] = value
                    lines[index] = json.dumps(row)
                self.events["compare"](frames, reports)

    def test_book_and_change_boundary_differences_are_exact_and_scoped(self):
        frames, rows, differences = self.events["boundary_cases"]()
        reports = {sdk: [json.dumps(row) for row in events] for sdk, events in rows.items()}
        check = self.events["compare_boundaries"]
        summary = check(frames, reports)
        self.assertEqual(summary["events"], 32)
        self.assertEqual([x["field"] for x in differences], ["seq", "seq", "hash", "hash"])
        self.assertEqual(rows["blood"], rows["typescript"])
        self.assertEqual(sum(x != y for x, y in zip(rows["blood"], rows["python"])), 8)
        with self.assertRaisesRegex(ValueError, "Blood and python disagree"):
            self.events["compare"](frames, reports)
        with self.assertRaisesRegex(ValueError, "Invalid boundary inputs"):
            check(frames[::-1], reports)
        for case in differences:
            for offset in (0, 1):
                i = 2 * case["frame"] + offset
                altered = copy.deepcopy(reports)
                altered["python"][i] = reports["blood"][i]
                with self.subTest(frame=case["frame"], offset=offset), self.assertRaisesRegex(ValueError, "python boundary"):
                    check(frames, altered)

    def test_optional_metadata_requires_complete_safe_sequence_and_lowercase_hash(self):
        metadata = self.events["wire_metadata"]
        for value in (None, -1, "2.1", "1e4", 2**53, 1.1, True, "７"):
            self.assertEqual(metadata(dict(epoch="a", seq=value, hash="F"*40)), [None, None, None])
        for epoch in (None, "", 1):
            self.assertEqual(metadata(dict(epoch=epoch, seq=1)), [None, None, None])
        for value in (0, 2**53 - 1):
            self.assertEqual(metadata(dict(epoch="a", seq="00"+str(value), hash="f"*40)),
                             ["a", str(value), "f"*40])

    def test_reject_empty_or_unrelated_input_before_projection(self):
        for frames in ([], ["[]"], ["PONG"], ['{"event_type":"order"}'], ['[{"event_type":"book"},null]']):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                self.events["compare"](frames, self.scenario()[1])


class AffinityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checks = run_path(str(HERE / "check-affinity.py"))

    def sample(self):
        cpus, runs = [2, 5], []
        for block in range(8):
            for i, (mask, side) in enumerate(self.checks["order"](cpus, block)):
                t = (100 if side == "before" else 90) * (1 if i % 4 < 2 else 2)
                rows = [dict(burst=w, reuse=True, messages=32768, elapsed_ns=50000, p50_ns=t * w,
                             p95_ns=t * w+1, p99_ns=t * w+2, max_ns=t * w+3) for w in (1, 64)]
                runs.append(dict(side=side, cpus=mask, rows=rows))
        return dict(cpus=cpus, threads=2, blocks=8, runs=runs)

    def test_reverses_sdk_and_mask_order_independently(self):
        settings = set()
        for i in range(8):
            launches = list(self.checks["order"]([2, 5], i))
            for group in (launches[:4], launches[4:]):
                sides = [side for _, side in group]
                self.assertIn(sides, [["before", "after", "after", "before"], ["after", "before", "before", "after"]])
                self.assertTrue(all(mask == group[0][0] for mask, _ in group))
            single = [mask[0] for mask, _ in launches if len(mask) == 1]
            self.assertEqual(single, [single[0]] * 4)
            settings.add((len(launches[0][0]), launches[0][1], single[0]))
        self.assertEqual(len(settings), 8)

    def test_repeat_ratio_is_separate_from_the_revision_delta(self):
        summary = self.checks["summarize"](self.sample())
        for name in ("both", "single", "cpu_2", "cpu_5"):
            row = summary[name]["1"]["p50_ns"]
            expected = 8 if name.startswith("cpu_") else 16
            self.assertEqual((row["lower"], row["pairs"]), (expected, expected))
            self.assertEqual((row["before"]["median_ns"], row["after"]["median_ns"]), (150, 135))
            self.assertEqual(row["after"]["repeated_ratio"], 2)
            self.assertEqual(row["before"]["at_least_twice"], expected // 2)
            self.assertEqual(summary[name]["64"]["p99_ns"]["before"]["median_ns"], 150 * 64 + 2)

    def test_bad_schedule_or_wrong_workload_never_yields_a_summary(self):
        for change in (
            lambda d: d.update(blocks=1),
            lambda d: d.update(threads=1),
            lambda d: d.update(cpus=[2, 2]),
            lambda d: d["runs"].pop(),
            lambda d: d["runs"][0].update(side="after"),
            lambda d: d["runs"][1].update(cpus=[5]),
            lambda d: d["runs"][-1]["rows"].reverse(),
            lambda d: d["runs"][0]["rows"][0].update(messages=32767),
            lambda d: d["runs"][1]["rows"][1].update(reuse=False),
            lambda d: d["runs"][2]["rows"][0].update(p99_ns=10),
            lambda d: d["runs"][3]["rows"][1].update(p50_ns=True),
        ):
            data = self.sample()
            change(data)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.checks["summarize"](data)

    def test_original_affinity_restored_if_child_fails(self):
        from unittest.mock import patch

        with (patch("os.sched_getaffinity", side_effect=[{0, 2, 5}, {2}], create=True),
              patch("os.sched_setaffinity", create=True) as select,
              patch("subprocess.check_output", side_effect=OSError("launch failed"))):
            with self.assertRaisesRegex(OSError, "launch failed"):
                self.checks["trials"]({"after": HERE}, [2, 5], 8)
            select.assert_called_with(0, {0, 2, 5})


if __name__ == "__main__":
    unittest.main()
