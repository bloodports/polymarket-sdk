"""Check the benchmark report parser on Blood 0.0.25's JSON schema."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest

summarize = runpy.run_path(str(Path(__file__).with_name("bench")))["summarize"]


delivery_summary = runpy.run_path(str(Path(__file__).with_name("bench-delivery")))["summarize"]


def report(ns):
    return {"v": 1, "target": "x86_64-unknown-linux-gnu", "rows": [{
        "name": "discover.bench.bench_clob_replace_8", "ips": 50,
        "batch_ns": [50 * (ns - 1), 50 * ns, 50 * (ns + 1)],
        "median_ns": ns, "p95_ns": ns + 1, "allocs": 0.0, "heap_bytes": 0.0, "buffer_copies": 0.0,
    }]}


class Reports(unittest.TestCase):
    def test_summary_is_median_of_runs(self):
        actual = summarize([report(100), report(800), report(102)], 3)["clob_replace_8"]
        self.assertEqual(actual["median_ns"], 102)
        self.assertEqual(actual["p95_ns"], 103)
        self.assertEqual(actual["allocs"], 0)

    def test_invalid_or_partial_results(self):
        run = report(2)
        for key, bad in [("batch_ns", [1]), ("batch_ns", [0, 1, 2]), ("ips", 0), ("heap_bytes", -1),
                         ("allocs", float("nan")), ("name", "external.bench_one")]:
            altered = deepcopy(run)
            altered["rows"][0][key] = bad
            with self.subTest(field=key), self.assertRaises(ValueError):
                summarize([altered], 3)
        for bad in [{"target": "other"}, {"v": 5}, {"rows": []}, {"rows": run["rows"] * 2}]:
            with self.assertRaises(ValueError):
                summarize([run, {**run, **bad}], 3)
        extra = deepcopy(run)
        extra["rows"][0]["name"] += "_extra"
        extra["rows"].extend(run["rows"])
        for runs in [[], [run, extra], [extra, run]]:
            with self.assertRaises(ValueError):
                summarize(runs, 3)

    def test_delivery_validates_complete_ordered_bursts(self):
        rows = [{"burst": n, "messages": 32768, "elapsed_ns": 10**9, "reuse": True,
                 "p50_ns": 3 * n, "p95_ns": 4 * n, "p99_ns": 4 * n, "max_ns": 9 * n} for n in (1, 64)]
        results = delivery_summary([rows], True)
        self.assertEqual(results[64]["p50_ns"], 192)
        self.assertEqual(results[1]["messages_per_second"], 32768)
        for bad in [[], [rows[:1]], [rows[::-1]], [rows, rows[:1]]]:
            with self.assertRaises(ValueError):
                delivery_summary(bad, True)
        for key, value in [("burst", True), ("p50_ns", 5), ("p95_ns", -2), ("p99_ns", 10),
                           ("max_ns", 10**10), ("messages", 0), ("reuse", False), ("elapsed_ns", 1.0)]:
            altered = deepcopy(rows)
            altered[0][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                delivery_summary([altered], True)


if __name__ == "__main__":
    unittest.main()
