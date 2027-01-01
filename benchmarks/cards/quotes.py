"""Verify the quoted latency series against the published runtime measurements."""

import gzip
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parents[1]
RUNNER = run_path(str(HERE / "compare-quotes.py"))
BASELINE = run_path(str(HERE / "compare-replay.py"))["BASELINE"]
require = RUNNER["require"]


def validate(data, runtime):
    expected = {"before": BASELINE, "after": runtime["pins"]["Blood"]}
    require(data["revisions"] == expected, "Wrong quote revisions")
    require(data["processor"] == runtime["cpu"] and data["compiler"] == runtime["versions"]["Blood"]
            and data["system"] == runtime["system"] and data["machine"] == runtime["arch"]
            and data["cpus"][:1] == runtime["cpus"], "Quote host mismatch")
    require(len(data["pairs"]) == 12, "Expected twelve paired trials")
    RUNNER["verify"](data)
    return {"summary_ns": data["summary_ns"], "count": data["count"], "pairs": len(data["pairs"])}


def load(path, runtime):
    with gzip.open(path, "rt") as stream:
        return validate(json.load(stream), runtime)


if __name__ == "__main__":
    report, runtime = map(Path, sys.argv[1:])
    print(json.dumps(load(report, json.loads(runtime.read_text())), allow_nan=False))
