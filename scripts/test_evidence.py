#!/usr/bin/env python3
"""The local comparison report must refer to this checkout and these outputs."""
from collections import Counter
from copy import deepcopy
import csv
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cursor_bridge import parse_checkpoint
from frame_samples import ledger_samples

EVIDENCE = runpy.run_path(str(Path(__file__).with_name("evidence")))


class EvidenceTests(unittest.TestCase):
    def test_ledger_projection_is_independent_of_pagination_scenario_order(self):
        rows = EVIDENCE["read_cases"]("session_pages")
        chosen = ledger_samples(rows)
        self.assertEqual(len(chosen), 9)
        self.assertEqual(chosen, ledger_samples(reversed(rows)))
        self.assertEqual(chosen["ledger-transfers"]["expected"], "1|2|3")
        self.assertEqual(chosen["ledger-equity"]["expected"], "0,3600000|7200000")
        self.assertEqual(chosen["ledger-pnl"]["expected"], "0|14400000")

    def test_ledger_projection_requires_one_populated_case_for_the_right_operation(self):
        rows = EVIDENCE["read_cases"]("session_pages")
        item = ledger_samples(rows)["ledger-transfers"]
        other = [r for r in rows if r is not item]
        for label, candidates in (
            ("Missing", other),
            ("Duplicate", rows + [item]),
            ("Unexpected", other + [dict(item, operation="listFills")]),
            ("Unexpected", other + [dict(item, frame="ledger-unknown")]),
            ("populated", other + [dict(item, expected="-|-")]),
            ("populated", other + [dict(item, expected="pagination")]),
            ("populated", other + [dict(item, expected="invalid")]),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, label):
                ledger_samples(candidates)

    def test_opaque_checkpoint_transcript_preserves_the_full_key(self):
        for key in ('A/B=', '  two words  ', 'a\tb\nc', '"\\', '♥'):
            encoded = "checkpoint listBuilderEarnings " + json.dumps(key)
            self.assertEqual(parse_checkpoint(encoded), ("listBuilderEarnings", key))
        for raw in ("", "null", "0", '""', "[]", "true", "raw"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_checkpoint("checkpoint listBuilderEarnings " + raw)

    def test_inventory_and_fixture_drift(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "workspace.blood").touch()
            for path in ["package.lock", "workspace.blood", "docs/values.csv", "docs/python-parameters.json",
                         "sdk/model.blood", "fixtures/inputs.json", "scripts/compare", "native/socket.blood",
                         "frames/ipc.blood", "examples/discover/main.blood"]:
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"v1")
                baseline = EVIDENCE["fingerprint"](root)
                file.write_bytes(b"v2")
                self.assertNotEqual(baseline, EVIDENCE["fingerprint"](root), path)
            # Fixing a typo or recording run metrics in a guide needs no rebuild.
            baseline = EVIDENCE["fingerprint"](root)
            (root / "docs/coverage.md").write_text("Notes")
            self.assertEqual(baseline, EVIDENCE["fingerprint"](root))

    def test_projection_checks_do_not_rely_on_output_lengths_or_agreement(self):
        results = EVIDENCE["results"]
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "build").mkdir()
            (root / "fixtures").mkdir()
            with patch.dict(results.__globals__, ROOT=root):
                for suite, label in EVIDENCE["PROJECTIONS"].items():
                    path = root / "fixtures" / f"{label}.txt"
                    path.write_bytes(b"first\nsecond\n")
                    if suite == "streams":
                        (root / "fixtures/streams.json").write_text("[{}, {}]")
                    suffix = "-" + suite if suite else ""
                    for data in (path.read_bytes(), b"first\n", b"second\nfirst\n"):
                        for lang in EVIDENCE["LANGUAGES"]:
                            (root / "build" / f"{lang}{suffix}.txt").write_bytes(data)
                        if data == path.read_bytes():
                            self.assertEqual(results(suite)[0]["cases"], 2)
                        else:
                            with self.assertRaisesRegex(SystemExit, "projection"):
                                results(suite)
                (root / "fixtures/streams.json").write_text("[{}]")
                with self.assertRaisesRegex(SystemExit, "one streams projection"):
                    results("streams")
                (root / "fixtures/streams.txt").write_bytes(b"\n")
                with self.assertRaisesRegex(SystemExit, "empty row"):
                    results("streams")

    def test_mislinked_cases_or_mismatched_environment(self):
        current = {"compiler": "one", "upstreams": {"typescript": "1", "python": "2"},
                   "operations": {"data/fetchOrderBook": ["books:1", "books:2"]}}
        verify = EVIDENCE["verify_report"]
        verify(deepcopy(current), current)
        for key in current:
            other = deepcopy(current)
            for change in (None, {}, "two"):
                other[key] = change
                with self.assertRaisesRegex(SystemExit, key):
                    verify(other, current)
            del other[key]
            with self.assertRaisesRegex(SystemExit, key):
                verify(other, current)
        other = deepcopy(current)
        other["operations"]["data/fetchOrderBook"].reverse()
        with self.assertRaisesRegex(SystemExit, "operations"):
            verify(other, current)
        with self.assertRaisesRegex(SystemExit, "unexpected"):
            verify(dict(current, unexpected=None), current)

    def test_count_one_difference_per_row_and_one_decision_per_reference(self):
        sample = {
            "compiler": "blood test", "input_sha256": "a" * 64, "upstreams": {"python": "2", "typescript": "1"},
            "operations": {"data/read": ["wire:1", "limits:1"]},
            "comparisons": {"wire": {"cases": 5}, "limits": {"cases": 2}},
            "models": {"details": {"cases": 8}},
            "decisions": {
                "wire:1:ts": {"suite": "wire", "row": 1, "category": "compatibility"},
                "wire:1:py": {"suite": "wire", "row": 1, "category": "compatibility"},
                "limits:1:py": {"suite": "limits", "row": 1, "category": "request"},
            },
        }
        stats = EVIDENCE["comparison_summary"](sample)
        self.assertEqual(stats, {
            "compiler": "blood test", "input_sha256": "a" * 64, "upstreams": sample["upstreams"],
            "operations": 1, "suites": 2, "rows": 7, "model_fields": 8, "differing_rows": 2,
            "decisions": 3, "by_category": {"compatibility": 2, "request": 1},
        })

    def test_inventory_has_no_claim_of_current_comparisons(self):
        root = Path(__file__).resolve().parents[1]
        payload = json.loads(subprocess.check_output([root / "scripts/parity", "--json"], text=True))
        with (root / "docs/methods.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(payload["mode"], "inventory")
        self.assertIsNone(payload["comparisons"])
        inventory = payload["inventory"]
        self.assertFalse(inventory["upstreams_checked"])
        self.assertEqual(inventory["operations"], len(rows))
        self.assertEqual(inventory["declared"], Counter(row["status"] for row in rows))
        for name in ("python", "typescript"):
            self.assertEqual(inventory[name], sum(bool(row[name]) for row in rows))
            self.assertRegex(inventory["pins"][name], r"^[0-9a-f]{40}$")

    def test_broken_inventory_does_not_produce_a_success_summary(self):
        columns = "group,typescript,python,blood,status,evidence\n"
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "docs").mkdir()
            (root / "scripts").mkdir()
            shutil.copy(Path(__file__).with_name("parity"), root / "scripts/parity")
            for data in ["", columns, columns + "data,method\n", columns + "data,unreviewed,,,open,,extra\n"]:
                with self.subTest(data=data):
                    (root / "docs/methods.csv").write_text(data)
                    run = subprocess.run(["scripts/parity", "--json"], cwd=root, capture_output=True, text=True)
                    self.assertNotEqual(run.returncode, 0)
                    self.assertEqual(run.stdout, "")
                    self.assertNotIn("Traceback", run.stderr)

    def test_strict_failure_does_not_leave_parseable_success_on_stdout(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for folder in ("docs", "examples", "sdk", "native", "frames"):
                (root / folder).symlink_to(repo / folder, target_is_directory=True)
            (root / "scripts").mkdir()
            for script in ("parity", "evidence", "differences"):
                shutil.copy(repo / "scripts" / script, root / "scripts" / script)
            for command in (["scripts/parity", "--require-complete"], ["scripts/evidence", "--require-current"]):
                with self.subTest(command=command):
                    run = subprocess.run(command + ["--json"], cwd=root, capture_output=True, text=True)
                    self.assertNotEqual(run.returncode, 0)
                    self.assertEqual(run.stdout, "")
                    self.assertIn("Missing comparisons", run.stderr)
            run = subprocess.run(["scripts/evidence", "--json"], cwd=root, capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, "")
            self.assertIn("--json requires --require-current", run.stderr)


if __name__ == "__main__":
    unittest.main()
