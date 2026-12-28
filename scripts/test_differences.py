#!/usr/bin/env python3
"""Exercise the failure paths of the difference inventory without the network."""
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

TOOL = Path(__file__).with_name("differences")
CODE = runpy.run_path(str(TOOL))
HEADER = "suite,reference,rows,category,decision\n"


class DifferenceChecks(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "notes.csv"
            file.write_text(HEADER + text)
            return CODE["load"](file)

    def test_overlap(self):
        with self.assertRaisesRegex(SystemExit, "duplicate difference"):
            self.read("depth,both,1 9,precision,Exact amounts.\ndepth,ts,9,request,One request.\n")

    def test_bad_rows(self):
        for value in ("0", "01", "-1", "3,4", "1.5"):
            with self.subTest(value=value), self.assertRaises(SystemExit):
                self.read(f"depth,py,{value},schema,Review.\n")

    def test_both_languages_required(self):
        notes = self.read("depth,both,3,precision,Exact amounts.\n")
        meta = {"depth": {"differences": [{"row": 3, "language": "ts"}]}}
        with self.assertRaisesRegex(SystemExit, "obsolete.*depth:3:py"):
            CODE["verify"](notes, meta)
        meta["depth"]["differences"].append({"row": 3, "language": "py"})
        CODE["verify"](notes, meta)
        meta["depth"]["differences"].append({"row": 4, "language": "ts"})
        with self.assertRaisesRegex(SystemExit, "Unexplained.*depth:4:ts"):
            CODE["verify"](notes, meta)

    def test_offline_query(self):
        result = subprocess.check_output([TOOL, "trading:90", "--reference", "ts", "--json"])
        self.assertEqual(json.loads(result), [CODE["load"]()["trading:90:ts"]])


if __name__ == "__main__":
    unittest.main()
