#!/usr/bin/env python3
"""Test sensitivity of paired delivery times to CPU affinity and repeated process starts."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
from statistics import median
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SIDES = ("before", "after")
PERCENTILES = ("p50_ns", "p95_ns", "p99_ns", "max_ns")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def order(cpus, block):
    # Balance mask order, first SDK and the CPU used for the single-CPU
    # control independently over each group of eight blocks.
    masks = [[cpus[block // 4 % 2]], cpus]
    if block % 2:
        masks.reverse()
    pair = SIDES if block // 2 % 2 == 0 else SIDES[::-1]
    for mask in masks:
        for side in pair + pair[::-1]:
            yield mask, side


def validate(rows):
    require(isinstance(rows, list) and len(rows) == 2, "Expected both burst widths")
    for width, row in zip((1, 64), rows):
        require(type(row["burst"]) is int and row["burst"] == width and row["reuse"] is True,
                "Unexpected mode or burst")
        require(type(row["messages"]) is int and row["messages"] == 32768, "Incomplete message count")
        ns = [row[k] for k in (*PERCENTILES, "elapsed_ns")]
        require(all(type(v) is int and v > 0 for v in ns) and sorted(ns) == ns, "Invalid delivery timing")


def analyze(blocks, position, metric):
    samples = {side: [] for side in SIDES}
    for block in blocks:
        for run in block:
            samples[run["side"]].append(run["rows"][position][metric])
    # ABBA and BAAB both yield adjacent pairs when ordered by occurrence.
    # For each build, compare the two launches in the same four-run group.
    data = {}
    for side, values in samples.items():
        ratios = [max(x, y) / min(x, y) for x, y in zip(values[::2], values[1::2])]
        data[side] = dict(median_ns=median(values), repeated_ratio=median(ratios),
                          at_least_twice=sum(x >= 2 for x in ratios))
    pairs = zip(samples["before"], samples["after"], strict=True)
    data["lower"] = sum(b < a for a, b in pairs)
    data["pairs"] = 2 * len(blocks)
    data["repeats_per_side"] = len(blocks)
    return data


def summarize(data):
    cpus, n = data["cpus"], data["blocks"]
    require(type(n) is int and n > 0 and n % 8 == 0, "Use complete groups of eight blocks")
    require(type(data["threads"]) is int and data["threads"] == 2, "Expected BLOOD_THREADS=2")
    require(len(cpus) == 2 and all(type(c) is int and c >= 0 for c in cpus)
            and cpus[0] != cpus[1], "Select two different CPU numbers")
    runs = data["runs"]
    require(len(runs) == 8 * n, "Incomplete process list")
    groups = defaultdict(list)
    for i in range(n):
        launches = runs[8 * i:8 * i + 8]
        for (mask, side), run in zip(order(cpus, i), launches, strict=True):
            require(run["side"] == side and run["cpus"] == mask
                    and all(type(c) is int for c in run["cpus"]), f"Schedule mismatch in block {i+1}")
            validate(run["rows"])
        for group in [launches[:4], launches[4:]]:
            allowed = group[0]["cpus"]
            if len(allowed) == 1:
                groups["single"].append(group)
                groups[f"cpu_{allowed[0]}"].append(group)
            else:
                groups["both"].append(group)
    return {
        mask: {width: {k: analyze(blocks, i, k) for k in PERCENTILES}
               for i, width in enumerate(("1", "64"))}
        for mask, blocks in sorted(groups.items())
    }


def trials(dirs, cpus, blocks):
    def launch(mask, side):
        os.sched_setaffinity(0, mask)
        require(os.sched_getaffinity(0) == set(mask), "Unexpected affinity")
        output = subprocess.check_output(["./build/delivery", "--reuse"], env=dict(os.environ, BLOOD_THREADS="2"),
                                         cwd=dirs[side], timeout=180, text=True)
        rows = [json.loads(line) for line in output.splitlines()]
        validate(rows)
        return dict(cpus=mask, side=side, rows=rows)

    original = os.sched_getaffinity(0)
    try:
        for mask in ([cpus[0]], [cpus[1]], cpus):
            for side in reversed(SIDES):
                launch(mask, side)
        results = []
        for i in range(blocks):
            results.extend(launch(mask, side) for mask, side in order(cpus, i))
            print(f"Completed block {i+1}/{blocks}", flush=True)
        return results
    finally:
        os.sched_setaffinity(0, original)


def measure(args):
    source = runpy.run_path(str(HERE / "compare-market.py"))
    commit = source["commit"]
    base = commit(args.baseline or source["BASELINE"])
    candidate = commit(args.candidate or "HEAD")
    with tempfile.TemporaryDirectory(prefix="delivery-affinity-") as tmp:
        dirs = {s: Path(tmp) / s for s in SIDES}
        data = source["prepare"](dirs, base, candidate, candidate)
        digests = {}
        for side, folder in dirs.items():
            subprocess.run(["blood", "--frozen", "build", "discover.bench.main", "-o", "build/delivery"],
                           cwd=folder, check=True)
            digests[side] = sha256((folder / "build/delivery").read_bytes()).hexdigest()
        data.update(binary_sha256=digests, cpus=args.cpus, blocks=args.blocks, threads=2,
                    system=platform.system(), machine=platform.machine(),
                    driver_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
        data["runs"] = trials(dirs, args.cpus, args.blocks)
    data["summary"] = summarize(data)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cpus", type=int, nargs=2, metavar=("A", "B"))
    cli.add_argument("--blocks", type=int, help="positive multiple of 8, default 8 (64 timed processes)")
    cli.add_argument("--baseline", help="trusted local SDK revision, default v0.1.0")
    cli.add_argument("--candidate", help="trusted local SDK and workload revision, default HEAD")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=Path, help="recompute from the saved processes without a compiler")
    mode.add_argument("--out", type=Path, help="new local report file")
    args = cli.parse_args()
    if args.verify:
        if any(v is not None for v in (args.cpus, args.baseline, args.candidate, args.blocks)):
            cli.error("--verify only takes a report")
        data = json.loads(args.verify.read_bytes())
        require(summarize(data) == data["summary"], "Changed summary")
        require(data["driver_sha256"] == sha256(Path(__file__).read_bytes()).hexdigest(),
                "Use the same version of the scheduling script")
    else:
        if args.blocks is None:
            args.blocks = 8
        if args.blocks <= 0 or args.blocks % 8:
            cli.error("Choose a positive multiple of eight blocks")
        if (not args.cpus or len(set(args.cpus)) != 2 or not hasattr(os, "sched_getaffinity")
                or not set(args.cpus) <= os.sched_getaffinity(0)):
            cli.error("Select two different available Linux CPUs")
        if args.out.exists():
            cli.error("Choose a new file")
        data = measure(args)
    print("Times in ns. Repeat ratios compare the slower and faster launch of the same executable.")
    print("Mask      Burst Metric       Before       After      Lower      Repeat ratios   Repeats at least 2x")
    for mask, widths in data["summary"].items():
        for width, fields in widths.items():
            for metric, row in fields.items():
                a, b = [row[s] for s in SIDES]
                print(f"{mask:10s} {width:>3}  {metric[:3]:<6} {a['median_ns']:11,.1f} {b['median_ns']:11,.1f}"
                      f" {row['lower']:5d}/{row['pairs']:<3d}     "
                      f"{a['repeated_ratio']:5.2f}x {b['repeated_ratio']:5.2f}x"
                      f"      {a['at_least_twice']:3d} {b['at_least_twice']:3d} / {row['repeats_per_side']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Delivery check failed: {error}") from None
