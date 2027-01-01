#!/usr/bin/env python3
"""Replay a frozen multi-market scenario through both public LiveBooks APIs."""

import argparse
from collections import Counter, defaultdict
import datetime
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
import platform
import re
import runpy
import socket
from statistics import median
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COMPARE = runpy.run_path(str(HERE / "compare-market.py"))
READERS = COMPARE["READERS"]
SIDES = COMPARE["SIDES"]
BASELINE = "abfae02b14722b6db0caff18760102ab889c27b9"  # v0.1.2
digest = READERS["digest"]
BOOKS = runpy.run_path(str(HERE / "verify-books.py"))
SCENARIO = BOOKS["scenario"]
SEED, MARKETS, REPETITIONS = 20261229, 64, 31
TOOLS = ("compare-replay.py", "replay.blood.in", "verify-books.py", "package.blood.in")


def workload(compiler):
    tools = ["benchmarks/" + name for name in TOOLS]
    if compiler == BOOKS["V013_COMPILER"]:
        # v0.1.3 recorded paths relative to benchmarks/ and used the old benchmark package.
        archived = BOOKS["workload"](compiler, [*tools, "benchmarks/workspace.blood.in", "benchmarks/package.lock"])
        return {name.removeprefix("benchmarks/"): pin for name, pin in archived.items()}
    return BOOKS["workload"](compiler, [*tools, "workspace.blood", "benchmarks/core.lock"])


def require(value, why):
    if not value:
        raise ValueError(why)


def inputs(tmp):
    """Classify messages on the wire. Duplicates, omitted edits and recovery change their mix."""
    counts = SCENARIO(tmp, SEED, MARKETS)
    expected = [s for s in (tmp / "expected.txt").read_text().splitlines() if s.startswith("levels ")]
    require(len(expected) == MARKETS * 4, "Missing final levels")
    labels = []
    for line in (tmp / "frames.ndjson").read_text().splitlines():
        if line == "PONG":
            label = "PONG"
        else:
            obj = json.loads(line)
            if isinstance(obj, list):
                label = "initial" if not labels else "snapshot_pair"
            elif obj["event_type"] == "book":
                label = "snapshot"
            else:
                require(obj["event_type"] == "price_change", "Unknown event type")
                label = f"changes_{len(obj['price_changes'])}"
        labels.append(label)
    require(len(labels) == counts["frames"], "Frame count")
    return counts, expected, labels


def program(tmp, rev, events):
    folder = tmp / rev
    app = folder / "measure"
    app.mkdir(parents=True)
    READERS["export"](ROOT, rev, folder, ("sdk",))
    BOOKS["core_workspace"](folder)
    (app / "package.blood").write_bytes((HERE / "package.blood.in").read_bytes())
    code = (HERE / "replay.blood.in").read_text().replace("EXPECTED_EVENTS", str(events))
    (app / "main.blood").write_text(code)
    for args in (["check"], ["lint"], ["build", "measure.main", "-o", "replay"]):
        subprocess.run(["blood", "--frozen", *args], cwd=folder, check=True)
    return folder / "replay"


def trial(tmp, binary, expected, n):
    """Require exact decimal text in the final consumer projection before keeping timings."""
    rows = subprocess.check_output([binary], cwd=tmp, timeout=90, text=True).splitlines()
    require(rows[REPETITIONS:] == expected, "Final ranked depth differs")
    runs = []
    for row in rows[:REPETITIONS]:
        head, allocations, heap, copies, *times = row.split()
        samples = list(map(int, times))
        require(head == "sample" and len(samples) == n and min(samples) > 0, "Missing measurements")
        runs.append(dict(allocs=int(allocations), heap_bytes=int(heap), buffer_copies=int(copies), ns=samples))
    require(len(runs) == REPETITIONS, "Sample count")
    return runs


def summarize(runs, labels):
    """One process. Pool the timed calls per class, use nearest ranks and keep counters per tape."""
    require(len(runs) == REPETITIONS, "Wrong replay count")
    samples = defaultdict(list)
    for r in runs:
        require(all(type(r[k]) is int and r[k] >= 0 for k in ("allocs", "heap_bytes", "buffer_copies")),
                "Invalid allocation counters")
        require(len(r["ns"]) == len(labels), "Frame timing count")
        for name, ns in zip(labels, r["ns"]):
            require(type(ns) is int and ns > 0, "Bad frame timing")
            samples[name].append(ns)
            if name.startswith("changes_"):
                samples["all_changes"].append(ns)
    summary = {}
    for name, measurements in samples.items():
        ordered = sorted(measurements)
        n = len(ordered)
        summary[name] = {"n": n, **{f"p{p}_ns": ordered[(n * p + 99) // 100 - 1] for p in (50, 95, 99, 100)}}
        if n >= 1000:
            summary[name]["p999_ns"] = ordered[(n * 999 + 999) // 1000 - 1]
    summary["full_replay"] = dict(
        **{k: median(r[k] for r in runs) for k in ("allocs", "heap_bytes", "buffer_copies")},
        summed_ns=median(sum(r["ns"]) for r in runs))
    return summary


def compare(data):
    pairs = data["pairs"]
    require(len(pairs) > 0 and len(pairs) % 2 == 0, "Unbalanced pairs")
    labels = data["labels"]
    summaries = []
    for i, pair in enumerate(pairs):
        require(set(pair) == {"order", *SIDES}, "Incomplete trial")
        require(pair["order"] == list(SIDES if i % 2 == 0 else reversed(SIDES)), "Wrong order")
        summaries.append({key: summarize(pair[key], labels) for key in SIDES})
    results = {}
    for name, metrics in summaries[0]["before"].items():
        for field in metrics:
            a, b = [[s[key][name][field] for s in summaries] for key in SIDES]
            x, y = median(a), median(b)
            entry = {"before": x, "after": y, "lower_pairs": sum(v < u for u, v in zip(a, b))}
            if x:
                entry["change_pct"] = round(100 * (y / x - 1), 3)
            results.setdefault(name, {})[field] = entry
    return results


def show(summary):
    print("Single ingest calls in ns, full replay counters per pass. Lower counts trial pairs.")
    print(f"{'workload':16s} {'metric':13s} {'baseline':>12s} {'candidate':>12s}    change  lower")
    for kind in ("all_changes", "changes_2", "changes_4", "changes_6", "initial", "snapshot", "snapshot_pair",
                 "PONG", "full_replay"):
        for metric, stats in summary[kind].items():
            if metric not in ("n", "p100_ns"):
                delta = f"{stats['change_pct']:+8.3f}%" if "change_pct" in stats else "      n/a"
                print(f"{kind:16s} {metric:13s} {stats['before']:12,.1f} {stats['after']:12,.1f}"
                      f" {delta} {stats['lower_pairs']:4d}")


def label_hash(labels):
    return sha256("\n".join(labels).encode()).hexdigest()


def verify(data):
    require(data["format"] == 1 and data["seed"] == SEED and data["markets"] == MARKETS, "Wrong workload")
    labels = data["labels"]
    counts = data["counts"]
    observed = Counter(labels)
    require(data["class_sha256"] == label_hash(labels), "Frame classes changed")
    require(observed["initial"] == 1 and labels[0] == "initial" and len(labels) == counts["frames"]
            and observed["PONG"] == counts["heartbeats"] and observed["snapshot_pair"] == counts["lost"]
            and observed["snapshot"] == 2 * counts["lost"], "Missing snapshot or heartbeat")
    require(set(observed) == {"initial", "PONG", "snapshot", "snapshot_pair", "changes_2", "changes_4", "changes_6"},
            "Missing or unknown replay class")
    events = 2 * MARKETS + 2 * observed["snapshot_pair"] + observed["snapshot"]
    events += sum(observed[f"changes_{n}"] for n in (2, 4, 6))
    require(events == counts["events"], "Wrong event count")
    require(data["summary"] == compare(data), "Summary mismatch")


def verify_report(data):
    """Check the recorded experiment as well as its statistics, without compiling or using Git."""
    require(data["loopback_only"] is True, "Run with only the loopback interface")
    require(type(data["cpu"]) is int and data["cpu"] >= 0, "Wrong CPU")
    require(data["system"] == "Linux" and data["processor"] and data["machine"], "Missing host details")
    for key, width in (("revisions", 40), ("program_sha256", 64)):
        values = data[key]
        require(set(values) == set(SIDES) and all(re.fullmatch(r"[a-f0-9]+", v) and len(v) == width
                                                  for v in values.values()), f"Bad {key}")
    require(data["revisions"]["before"] != data["revisions"]["after"], "Identical revisions")
    require(workload(data["compiler"]) == data["workload_sha256"], "Replay workload changed")
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        counts, _, labels = inputs(folder)
        require(counts == data["counts"] and labels == data["labels"]
                and digest(folder / "frames.ndjson") == data["tape_sha256"]
                and digest(folder / "assets.txt") == data["asset_sha256"], "Replay inputs changed")
    source = (HERE / "replay.blood.in").read_text().replace("EXPECTED_EVENTS", str(counts["events"]))
    require(sha256(source.encode()).hexdigest() == data["observer_sha256"], "Replay program changed")
    verify(data)


def measure(cpu, n, revisions):
    compiler = subprocess.check_output(["blood", "--version"], text=True).strip()
    COMPARE["require_compiler"]((ROOT / "workspace.blood").read_text(), compiler)
    before, after = revisions["before"], revisions["after"]
    with tempfile.TemporaryDirectory(prefix="book-times-") as work:
        tmp = Path(work)
        counts, expected, labels = inputs(tmp)
        binaries = {k: program(tmp, rev, counts["events"]) for k, rev in revisions.items()}
        manifests = [COMPARE["manifest_inputs"]((tmp / rev / "sdk/package.blood").read_bytes())
                     for rev in (before, after)]
        require(manifests[0] == manifests[1], "Unequal inputs at sdk/package.blood")
        for name in ("measure/main.blood", "package.lock"):
            require(digest(tmp / before / name) == digest(tmp / after / name), f"Unequal inputs at {name}")
        os.sched_setaffinity(0, {cpu})
        pairs = []
        for side in reversed(SIDES):
            trial(tmp, binaries[side], expected, len(labels))
        for i in range(n):
            order = list(SIDES if i % 2 == 0 else reversed(SIDES))
            pairs.append({"order": order, **{s: trial(tmp, binaries[s], expected, len(labels)) for s in order}})
            print(f"Replay pair {i + 1}/{n}", flush=True)
        cpuinfo = Path("/proc/cpuinfo")
        lines = cpuinfo.read_text().splitlines() if cpuinfo.exists() else []
        processor = next((line.split(":", 1)[1].strip() for line in lines if line.startswith("model name")), "")
        report = dict(format=1, revisions=revisions, compiler=compiler, cpu=cpu, seed=SEED, markets=MARKETS,
                      processor=processor, date=datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                      loopback_only=[name for _, name in socket.if_nameindex()] == ["lo"],
                      python=platform.python_version(), system=platform.system(), machine=platform.machine(),
                      asset_sha256=digest(tmp / "assets.txt"), tape_sha256=digest(tmp / "frames.ndjson"),
                      workload_sha256=workload(compiler), observer_sha256=digest(tmp / after / "measure/main.blood"),
                      program_sha256={k: digest(p) for k, p in binaries.items()}, counts=counts,
                      labels=labels, class_sha256=label_hash(labels), pairs=pairs)
    report["summary"] = compare(report)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--baseline", default=BASELINE)
    cli.add_argument("--candidate", default="HEAD")
    cli.add_argument("--cpu", type=int)
    cli.add_argument("--pairs", type=int, default=8)
    outputs = cli.add_mutually_exclusive_group(required=True)
    outputs.add_argument("--out", type=Path)
    outputs.add_argument("--verify", type=Path)
    args = cli.parse_args()
    if args.verify:
        with gzip.open(args.verify, "rt") as stream:
            report = json.load(stream)
        verify_report(report)
        show(report["summary"])
        return
    if not hasattr(os, "sched_getaffinity") or args.cpu not in os.sched_getaffinity(0):
        cli.error("Select an available Linux CPU with --cpu")
    if args.pairs <= 0 or args.pairs % 2 or args.out.exists():
        cli.error("Use a positive even number of pairs and a new --out FILE.json.gz")
    revisions = {k: COMPARE["commit"](v) for k, v in zip(SIDES, (args.baseline, args.candidate))}
    if revisions["before"] == revisions["after"]:
        cli.error("Select two different SDK revisions")
    report = measure(args.cpu, args.pairs, revisions)
    verify_report(report)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("xb") as stream:
        stream.write(gzip.compress(json.dumps(report, separators=(",", ":"), allow_nan=False).encode(), mtime=0))
    show(report["summary"])


if __name__ == "__main__":
    main()
