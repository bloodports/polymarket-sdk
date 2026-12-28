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
        self.plan = dict(state, listed=2, choices=[{"name": "a", "engine": "vm"}, {"name": "b", "engine": "native"}])
        run = {"name": "b", "observation": {"stop": "Complete", "ran": 1}}
        self.report = dict(state, picked=1, passed=1, executed=1, skipped=0, failed=0, cached=0, refused=0, choices=[run])

    def test_selects_each_name_once(self):
        self.assertEqual(RUNTIME["engines"](self.plan), {"vm": ["a"], "native": ["b"]})
        for what, value in (("engine", "unavailable"), ("name", "b")):
            plan = deepcopy(self.plan)
            plan["choices"][0][what] = value
            with self.assertRaises(SystemExit):
                RUNTIME["engines"](plan)

    def test_check_execution_records(self):
        check = RUNTIME["validate"]
        check(self.plan, self.report, ["b"])
        for field in ("passed", "failed", "omitted", "skipped", "executed", "cached", "refused", "head"):
            report = dict(self.report, **{field: 2})
            with self.assertRaises(SystemExit):
                check(self.plan, report, ["b"])
        with self.assertRaises(SystemExit):
            check(self.plan, self.report, ["a"])
        self.report["choices"][0]["observation"]["ran"] = 0
        with self.assertRaises(SystemExit):
            check(self.plan, self.report, ["b"])


if __name__ == "__main__":
    unittest.main()
