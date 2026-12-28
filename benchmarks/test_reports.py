"""Small offline checks. This never starts a compiler or imports another SDK."""

import copy
from decimal import Decimal
import json
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
