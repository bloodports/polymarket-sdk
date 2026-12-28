#!/usr/bin/env python3
"""The local comparison report must refer to this checkout and these outputs."""
from copy import deepcopy
from pathlib import Path
import runpy
import tempfile
import unittest

EVIDENCE = runpy.run_path(str(Path(__file__).with_name("evidence")))


class EvidenceTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
