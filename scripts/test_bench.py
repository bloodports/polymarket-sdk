"""Check the benchmark report parser against the pinned Blood JSON schema."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

bench = runpy.run_path(str(Path(__file__).with_name("bench")))
summarize = bench["summarize"]

market = runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks/compare-market.py"))
compare = market["compare"]

delivery = runpy.run_path(str(Path(__file__).with_name("bench-delivery")))
delivery_summary = delivery["summarize"]
fanout_summary = delivery["summarize_fanout"]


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

    def test_borrowed_reads_use_their_own_suite(self):
        run = report(125)
        prefix = bench["VIEW_PREFIX"]
        run["rows"][0]["name"] = "discover.levels.bench_pair_view"
        self.assertEqual(summarize([run], 3, prefix)["pair_view"]["median_ns"], 125)
        with self.assertRaises(ValueError):
            summarize([run], 3)
        with self.assertRaises(ValueError):
            summarize([report(125)], 3, prefix)
        run["rows"][0]["name"] = prefix
        with self.assertRaises(ValueError):
            summarize([run], 3, prefix)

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

    def test_fanout_validates_workloads_and_preserves_delivery_scope(self):
        rows = [{"readers": n, "broadcast": all_readers, "changes": 1, "messages": 1024,
                 "p50_ns": n if all_readers else 1, "p95_ns": 2 * n, "p99_ns": 3 * n, "max_ns": 4 * n}
                for n in (1, 16, 128, 512) for all_readers in (True, False) if n != 1 or all_readers]
        other = deepcopy(rows)
        other[-1]["p50_ns"] = 3
        totals = fanout_summary([rows, other])
        self.assertEqual(totals["all-512"]["p50_ns"], 512)
        self.assertEqual(totals["last-512"]["p50_ns"], 2)
        for width in (2, 6):
            burst = [dict(row, changes=width) for row in rows]
            self.assertEqual(fanout_summary([burst], width)["last-512"]["p50_ns"], 1)
            with self.assertRaises(ValueError):
                fanout_summary([burst, rows], width)
        for width in (True, 0, 3, 6.0):
            with self.assertRaises(ValueError):
                fanout_summary([rows], width)
        for bad in [[], [rows[1:]], [rows[::-1]], [rows, rows + [rows[-1]]]]:
            with self.assertRaises(ValueError):
                fanout_summary(bad)
        for key, value in [("readers", True), ("messages", 0), ("messages", 1024.0),
                           ("broadcast", 1), ("changes", True), ("changes", 2), ("max_ns", 2), ("p50_ns", 0), ("p95_ns", 2.0)]:
            altered = deepcopy(rows)
            altered[0][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                fanout_summary([altered])

    def test_pressure_requires_one_survivor_and_positive_intervals(self):
        collect = delivery["summarize_pressure"]
        rows = [dict(readers=n, distinct=d, overflows=n - 1, register_ns=10, fill_ns=12, overflow_ns=8)
                for n in (16, 128, 512) for d in (False, True)]
        changed = [dict(r, register_ns=30) for r in rows]
        medians = collect([rows, changed])
        self.assertEqual(medians["shared-16"]["register_ns"], 20)
        self.assertEqual(medians["distinct-512"]["fill_ns"], 12)
        for bad in ([], [rows[:-1]], [rows, rows[::-1]]):
            with self.assertRaises(ValueError):
                collect(bad)
        for field, value in (("readers", 16.0), ("distinct", 0), ("overflows", 16), ("overflows", 15.0),
                             ("register_ns", False), ("fill_ns", -1), ("overflow_ns", 0)):
            bad = deepcopy(rows)
            bad[0][field] = value
            with self.assertRaises(ValueError):
                collect([rows, bad])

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


class MarketComparisons(unittest.TestCase):
    def test_only_library_version_may_differ_between_manifests(self):
        inputs = market["manifest_inputs"]
        header = b'Package {\n    name: "polymarket_native"\n'
        version = b'    version: "0.1.1"\n'
        rest = b'    caps: [.Net]\n    deps: [\n        Dep { name: "http", version: "0.1.0" }\n    ]\n}\n'
        manifest = header + version + rest
        self.assertEqual(inputs(manifest), header + rest)
        self.assertEqual(inputs(manifest.replace(version, b'    version: "0.1.0"\n')), header + rest)
        for change in (manifest.replace(b".Net", b".Fs"), manifest.replace(b"0.1.0", b"0.1.1"),
                       manifest.replace(b"_native", b"_frames"), header + version * 2 + rest):
            with self.subTest(change=change):
                self.assertNotEqual(inputs(change), inputs(manifest))

    def test_market_comparison_accepts_only_library_changes(self):
        files = {"sdk/book.blood": "a", "native/feeds.blood": "b", "package.lock": "c"}
        changed = market["changed_sources"]
        self.assertEqual(changed(files, {**files, "native/feeds.blood": "d"}), ["native/feeds.blood"])
        self.assertEqual(changed(files, {**files, "sdk/new.blood": "e"}), ["sdk/new.blood"])
        with self.assertRaises(ValueError):
            changed(files, files)
        for path in ("package.lock", "sdk/package.blood", "native/package.blood",
                     "workspace.blood", "examples/discover/bench.blood", "frames/book.blood"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                changed(files, {**files, path: "modified", "sdk/book.blood": "changed"})

    def test_pairs_keep_sides_fixed_while_order_alternates(self):
        pairs = [
            {"order": ["before", "after"], "before": report(100), "after": report(50)},
            {"order": ["after", "before"], "before": report(200), "after": report(100)},
        ]
        row = compare(pairs, 3)["clob_replace_8"]
        self.assertEqual(row["before"]["median_ns"], 150)
        self.assertEqual(row["after"]["median_ns"], 75)
        self.assertEqual(row["change_pct"], -50)
        self.assertEqual(row["faster_pairs"], 2)
        pairs[1]["after"] = report(210)
        self.assertEqual(compare(pairs, 3)["clob_replace_8"]["faster_pairs"], 1)

    def test_reused_delivery_counts_complete_bursts_in_trial_order(self):
        dirs = {side: Path(side) for side in ("before", "after")}
        paths = {side: folder / "delivery" for side, folder in dirs.items()}
        calls = []

        def invoke(args, cwd, env, **kwargs):
            side = cwd.name
            calls.append(side)
            self.assertEqual(args, [paths[side], "--reuse"])
            self.assertEqual(env["BLOOD_THREADS"], "2")
            # Discard the first two runs. The first measured pair improves,
            # then a tie tests that only strict improvements count.
            elapsed = (99, 99, 80, 40, 70, 70)[len(calls) - 1]
            return "\n".join(json.dumps({
                "messages": 32768, "elapsed_ns": 10**9, "burst": n, "reuse": True,
                "p50_ns": n * elapsed, "p95_ns": n * 120, "p99_ns": n * 140, "max_ns": n * 150,
            }) for n in (1, 64))

        with patch("subprocess.check_output", side_effect=invoke), patch("builtins.print"):
            results = market["READERS"]["measure"](dirs, paths, delivery, "delivery", 2)
        self.assertEqual(calls, ["after", "before", "before", "after", "after", "before"])
        self.assertEqual(results["medians"][1]["before"]["p50_ns"], 75)
        self.assertEqual(results["medians"][64]["after"]["p50_ns"], 55 * 64)
        self.assertEqual(results["medians"][64]["faster_pairs"], 1)

    def test_comparisons_reject_incomplete_or_mismatched_trials(self):
        first = {"order": ["before", "after"], "before": report(10), "after": report(12)}
        reverse = {"order": ["after", "before"], "before": report(11), "after": report(10)}
        target = deepcopy(reverse)
        target["after"]["target"] = "other"
        missing = deepcopy(reverse)
        missing["after"]["rows"][0]["name"] += "_other"
        zero = deepcopy(reverse)
        zero["before"]["rows"][0]["median_ns"] = 0
        for pairs in ([], [first], [first, first], [first, target], [first, missing], [first, zero]):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                compare(pairs, 3)


if __name__ == "__main__":
    unittest.main()
