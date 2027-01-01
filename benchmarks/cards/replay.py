"""Check the recorded two-release replay before drawing it."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parents[1]
RUNNER = run_path(str(HERE / "compare-replay.py"))
require = RUNNER["require"]
digest = RUNNER["digest"]


def validate(data, runtime):
    """The card compares one fixed pair of SDKs on the same host as the decoding chart."""
    expected = {"before": RUNNER["BASELINE"], "after": runtime["pins"]["Blood"]}
    require(data["revisions"] == expected, "Wrong SDK revisions for the replay")
    require(data["processor"] == runtime["cpu"] and data["system"] == runtime["system"]
            and data["machine"] == runtime["arch"] and data["compiler"] == runtime["versions"]["Blood"]
            and [data["cpu"]] == runtime["cpus"] and data["loopback_only"] is True, "Replay host mismatch")
    require(len(data["pairs"]) == 8, "Expected eight paired trials")
    names = ["benchmarks/" + name for name in RUNNER["WORKLOAD_FILES"]]
    pins = {k.removeprefix("benchmarks/"): v for k, v in RUNNER["BOOKS"]["workload"](data["compiler"], names).items()}
    require(pins == data["workload_sha256"], "Replay workload changed")
    with TemporaryDirectory() as name:
        folder = Path(name)
        counts, _, labels = RUNNER["inputs"](folder)
        require(counts == data["counts"] and labels == data["labels"]
                and digest(folder / "frames.ndjson") == data["tape_sha256"]
                and digest(folder / "assets.txt") == data["asset_sha256"], "Replay inputs changed")
    source = (HERE / "replay.blood.in").read_text().replace("EXPECTED_EVENTS", str(counts["events"]))
    require(sha256(source.encode()).hexdigest() == data["observer_sha256"], "Replay program changed")
    RUNNER["verify"](data)
    return {"summary": data["summary"], "counts": counts, "pairs": len(data["pairs"]), "markets": data["markets"]}


def load(path, runtime):
    with gzip.open(path, "rt") as stream:
        return validate(json.load(stream), runtime)


if __name__ == "__main__":
    report, runtime = map(Path, sys.argv[1:])
    print(json.dumps(load(report, json.loads(runtime.read_text())), allow_nan=False))
