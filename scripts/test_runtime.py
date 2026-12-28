#!/usr/bin/env python3
"""The runtime check must partition tests without hiding a refusal or skipped simulation."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest

RUNTIME = runpy.run_path(str(Path(__file__).with_name("check-runtime")))


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        state = {"target": "linux", "head": "123", "compiler_hash": "456", "omitted": 0}
        self.plan = dict(state, listing=True, listed=2, choices=[{"name": "a", "engine": ""}, {"name": "b", "engine": ""}])
        run = {"name": "b", "engine": "native", "cached": False,
               "observation": {"engine": "native", "stop": "Complete", "ran": 1}}
        self.report = dict(state, picked=1, passed=1, executed=1, skipped=0, failed=0, cached=0, refused=0,
                           release=False, sanitizer="none", guard="off", choices=[run])
        vm = {"name": "a", "engine": "vm", "cached": False,
              "observation": {"engine": "vm", "stop": "Complete", "ran": 1}}
        self.baseline = dict(self.report, picked=2, passed=2, executed=2, choices=[run, vm])

    def test_selection_uses_real_engines_even_when_listing_is_plan_only(self):
        engines = RUNTIME["engines"]
        self.assertEqual(engines(self.plan, self.baseline), {"vm": ["a"], "native": ["b"]})
        for field, value in (("engine", "unavailable"), ("name", "b")):
            baseline = deepcopy(self.baseline)
            baseline["choices"][1][field] = value
            with self.assertRaises(SystemExit):
                engines(self.plan, baseline)
        with self.assertRaises(SystemExit):
            engines(self.plan, self.report)
        for field, value in (("listed", 1), ("omitted", 1), ("listing", False)):
            with self.assertRaises(SystemExit):
                engines(dict(self.plan, **{field: value}), self.baseline)
        self.plan["choices"][1]["name"] = "a"
        with self.assertRaises(SystemExit):
            engines(self.plan, self.baseline)

    def test_check_execution_records(self):
        check = RUNTIME["validate"]
        check(self.plan, self.report, ["b"])
        for field in ("picked", "passed", "failed", "omitted", "skipped", "executed", "cached", "refused",
                      "head", "target", "compiler_hash"):
            with self.assertRaises(SystemExit):
                check(self.plan, dict(self.report, **{field: 2}), ["b"])
        with self.assertRaises(SystemExit):
            check(self.plan, self.report, ["a"])
        for key, value in (("ran", 0), ("engine", "vm"), ("stop", "Trap")):
            report = deepcopy(self.report)
            report["choices"][0]["observation"][key] = value
            with self.assertRaises(SystemExit):
                check(self.plan, report, ["b"])
        self.report["choices"][0]["cached"] = True
        with self.assertRaises(SystemExit):
            check(self.plan, self.report, ["b"])

    def test_mode_must_match_both_summary_and_observation(self):
        check = RUNTIME["validate"]
        check(self.plan, dict(self.report, sanitizer="asan"), ["b"], "asan")
        for mode in ("asan", "tsan", "ubsan", "release", "guard", "guard=underflow", "vm"):
            with self.assertRaises(SystemExit):
                check(self.plan, self.report, ["b"], mode)
        for mode, engine, changes in (("guard=underflow", "guarded", {"guard": "underflow"}),
                                      ("guard", "guarded", {"guard": "on"}),
                                      ("release", "release", {"release": True})):
            report = dict(deepcopy(self.report), **changes)
            with self.assertRaises(SystemExit):
                check(self.plan, report, ["b"], mode)
            report["choices"][0]["engine"] = engine
            report["choices"][0]["observation"]["engine"] = engine
            check(self.plan, report, ["b"], mode)


if __name__ == "__main__":
    unittest.main()
