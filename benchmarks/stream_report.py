"""Reconstruct the v0.1.4 WebSocket measurements offline without a compiler."""

import gzip
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "v0.1.4"
READERS = run_path(str(HERE / "compare-dedicated.py"))
QUOTES = READERS["QUOTE"]
BALANCE = run_path(str(HERE / "queue_balance.py"))
REPLAY = run_path(str(HERE / "compare-replay.py"))
require = QUOTES["require"]
REVISIONS = {
    "before": "7fcb76693d3ca64964012948541e407b8d157ac8",  # v0.1.3
    "after": "b410959ae5778d09db7c2588779e4cfb1ba29724",
}
IDENTICAL = {"before": REVISIONS["after"], "after": "9ca5f817efccf5b022e4fc722f7587d51dbea2d7"}
HOST = {
    "processor": "AMD EPYC 9V74 80-Core Processor",
    "compiler": "blood 0.0.30 (#b47e811c, store vintage #0a10e4f8)",
    "system": "Linux",
    "machine": "x86_64",
}


def read(name):
    with gzip.open(ARCHIVE / (name + ".json.gz"), "rt") as source:
        return json.load(source)


def check_experiment(readers, quotes, replay):
    """Prevent mixing published timings, alternative CPU sets or different message sequences."""
    for row in (readers, quotes, replay):
        require(row["revisions"] == REVISIONS, "Wrong SDK revisions")
        require(all(row[key] == value for key, value in HOST.items()), "Wrong host or compiler")
        require(row["loopback_only"] is True, "Expected loopback only")
    require(readers["cpus"] == list(range(5)) and len(readers["trials"]) == 60, "Wrong reader trials")
    require(quotes["cpus"] == [3, 2] and len(quotes["pairs"]) == 12, "Wrong quote pairs")
    require(replay["cpu"] == 3 and len(replay["pairs"]) == 8, "Wrong replay pairs")
    expected = {key: readers["program_sha256"].get(key) for key in QUOTES["SIDES"]}
    require(quotes["program_sha256"] == expected, "Different quote binaries")
    require(readers["tape_sha256"] == quotes["tape_sha256"], "Different quote inputs")


def quote_summary(data):
    return {"summary_ns": data["summary_ns"], "cpus": data["cpus"], "revisions": data["revisions"],
            "pairs": len(data["pairs"]), "count": data["count"]}


def check_control(name, data, original):
    """The identical-binary control has two different Git revisions and one executable digest."""
    require(name in ("alternate", "repeat", "identical"), "Unknown control")
    expected = [0, 4] if name == "alternate" else original["cpus"]
    require(data["cpus"] == expected and len(data["pairs"]) == 12, "Wrong control trials")
    require(data["revisions"] == (IDENTICAL if name == "identical" else REVISIONS), "Wrong control revisions")
    for key in (*HOST, "workload_sha256", "tape_sha256"):
        require(data[key] == original[key], "Control mismatch at " + key)
    programs = original["program_sha256"]
    if name == "identical":
        programs = dict.fromkeys(programs, programs["after"])
    require(data["program_sha256"] == programs, "Wrong control binaries")


def load_controls(original):
    controls = {}
    for name in ("alternate", "repeat", "identical"):
        row = read(name)
        check_control(name, row, original)
        QUOTES["verify"](row)
        controls[name] = quote_summary(row)
    return controls


def load():
    readers, quotes, replay = map(read, ("book-stream", "quote-latency", "market-replay"))
    check_experiment(readers, quotes, replay)
    READERS["verify"](readers)
    QUOTES["verify"](quotes)
    REPLAY["verify_report"](replay)
    balance = read("queue-balance")
    require(balance["cpus"] == readers["cpus"], "Wrong queue CPU rotation")
    BALANCE["verify"](balance, quotes)
    controls = load_controls(quotes)
    # The same-executable control is not a comparison between releases.
    comparisons = [quotes, controls["alternate"], controls["repeat"]]
    lower = {mode: sum(row["summary_ns"][mode]["p99"]["lower_pairs"] for row in comparisons)
             for mode in QUOTES["MODES"]}
    return {
        **HOST, "revisions": REVISIONS, "date": replay["date"],
        "readers": {"summary_ns": readers["summary_ns"], "cpus": readers["cpus"],
                    "trials": len(readers["trials"]), "count": QUOTES["COUNT"]},
        "quotes": quote_summary(quotes),
        "controls": controls,
        "balanced": {"summary_ns": balance["summary_ns"], "cpus": balance["cpus"],
                     "trials": len(balance["trials"]), "count": balance["count"]},
        "p99_lower_pairs": lower,
        "replay": {"summary": replay["summary"], "counts": replay["counts"], "cpu": replay["cpu"],
                   "pairs": len(replay["pairs"]), "markets": replay["markets"], "passes": REPLAY["REPETITIONS"]},
    }


if __name__ == "__main__":
    print(json.dumps(load(), allow_nan=False, indent=2))
