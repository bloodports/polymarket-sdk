"""Small offline checks. This never starts a compiler or imports another SDK."""

import copy
from decimal import Decimal
import json
from pathlib import Path
from random import Random
from runpy import run_path
from statistics import median
from tempfile import TemporaryDirectory
import unittest

from inputs import BATCH, KINDS, ROWS, frames, projection
from run import verify_report
from summary import LANGUAGES, NATIVE, build_summary, runtime_summary, schedule

HERE = Path(__file__).resolve().parent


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

        times = {
            (row["round"], row["sdk"]): median(row["batches_ns"]["price_change"])
            for row in self.runtime["processes"]
        }
        total = self.runtime["rounds"]
        faster = sum(times[i, "Blood"] < times[i, "Rust"] for i in range(1, total + 1))
        rates = [results[sdk]["price_change"]["median"] for sdk in ("Blood", "Rust")]
        guide = (HERE / "README.md").read_text()
        self.assertIn(f"Rust’s median was {rates[1] / rates[0] - 1:.2%} higher than Blood’s", guide)
        self.assertIn(f"more frames in {faster} of the {total} individual rounds", guide)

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


if __name__ == "__main__":
    unittest.main()
