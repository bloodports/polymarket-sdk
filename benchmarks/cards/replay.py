"""Check the recorded two-release replay before drawing it."""

import gzip
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parents[1]
RUNNER = run_path(str(HERE / "compare-replay.py"))
require = RUNNER["require"]


def validate(data, runtime):
    """The card compares one fixed pair of SDKs on the same host as the decoding chart."""
    expected = {"before": RUNNER["BASELINE"], "after": runtime["pins"]["Blood"]}
    require(data["revisions"] == expected, "Wrong SDK revisions for the replay")
    require(data["processor"] == runtime["cpu"] and data["system"] == runtime["system"]
            and data["machine"] == runtime["arch"] and data["compiler"] == runtime["versions"]["Blood"]
            and [data["cpu"]] == runtime["cpus"] and data["loopback_only"] is True, "Replay host mismatch")
    require(len(data["pairs"]) == 8, "Expected eight paired trials")
    RUNNER["verify_report"](data)
    return {"summary": data["summary"], "counts": data["counts"], "pairs": len(data["pairs"]), "markets": data["markets"]}


def load(path, runtime):
    with gzip.open(path, "rt") as stream:
        return validate(json.load(stream), runtime)


if __name__ == "__main__":
    report, runtime = map(Path, sys.argv[1:])
    print(json.dumps(load(report, json.loads(runtime.read_text())), allow_nan=False))
