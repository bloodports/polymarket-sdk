#!/usr/bin/env python3
"""Repeat the interleaved reader trials using only local, pinned SDK trees."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
import subprocess
import tarfile
import tempfile

BASE = "f207067db0fc6dbaa580de5a8333bf3747a01ffc"
WORKLOAD = "b5684d1e27eaced70dbb5b952427b2217a3dad58"
CURRENT = "956a2adf489f793e4c75bb4e33d855701c595d55"
HARNESSES = (
    "examples/discover/fanout.blood",
    "examples/discover/pressure.blood",
    "scripts/bench-delivery",
    "scripts/test_bench.py",
)
MODES = ((1, "fanout"), (2, "paired"), (6, "burst"), ("pressure", "pressure"))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def sources(folder):
    return {
        path.relative_to(folder).as_posix(): digest(path)
        for package in ("sdk", "native", "frames", "examples")
        for path in (folder / package).rglob("*.blood")
    }


def export(checkout, revision, folder, files=()):
    cmd = ["git", "archive", "--format=tar", revision, "--", *files]
    with subprocess.Popen(cmd, cwd=checkout, stdout=subprocess.PIPE) as git:
        with tarfile.open(fileobj=git.stdout, mode="r|") as archive:
            archive.extractall(folder, filter="data")
        check(git.wait() == 0, f"Cannot export {revision}")


def prepare(checkout, dirs):
    before, after = dirs["before"], dirs["after"]
    export(checkout, BASE, before)
    export(checkout, WORKLOAD, before, HARNESSES)
    export(checkout, CURRENT, after)
    for path in (*HARNESSES, "workspace.blood", "package.lock"):
        check(digest(before / path) == digest(after / path), f"Workload mismatch at {path}")
    a, b = sources(before), sources(after)
    delta = {
        k: {"before": a.get(k), "after": b.get(k)}
        for k in sorted(a.keys() | b.keys())
        if a.get(k) != b.get(k)
    }
    check(delta and all(k.startswith("sdk/") for k in delta), "Unexpected changes outside sdk/")
    version = subprocess.check_output(["blood", "--version"], cwd=before, text=True).strip()
    check(version.startswith("blood 0.0.26 "), "Install Blood 0.0.26")
    return {
        "baseline_sdk": BASE,
        "measured_sdk": CURRENT,
        "workload_commit": WORKLOAD,
        "compiler": version,
        "package_lock_sha256": digest(before / "package.lock"),
        "source_changes": delta,
        "harness_sha256": digest(before / HARNESSES[0]),
        "pressure_sha256": digest(before / HARNESSES[1]),
        "cli_sha256": digest(before / HARNESSES[2]),
    }


def measure(dirs, binaries, parser, width, count):
    metric = "overflow_ns" if width == "pressure" else "p50_ns"
    change = "change_pct" if width == "pressure" else "p50_change_pct"

    def collect(runs):
        if width == "delivery":
            return parser["summarize"](runs, True)
        if width == "pressure":
            return parser["summarize_pressure"](runs)
        return parser["summarize_fanout"](runs, width)

    def trial(side):
        result = subprocess.check_output(
            [binaries[side], "--reuse" if width == "delivery" else str(width)],
            cwd=dirs[side],
            text=True,
            env=dict(os.environ, BLOOD_THREADS="2"),
            timeout=180,
        )
        rows = [json.loads(line) for line in result.splitlines()]
        collect([rows])
        return rows

    for side in ("after", "before"):
        trial(side)
    runs = []
    for i in range(count):
        order = ["before", "after"] if i % 2 == 0 else ["after", "before"]
        runs.append({"order": order, **{side: trial(side) for side in order}})
        print(f"changes={width}  pair {i + 1}/{count}", flush=True)
    stats = {s: collect([run[s] for run in runs]) for s in dirs}
    rows = {}
    for i, key in enumerate(stats["before"]):
        item = {side: stats[side][key] for side in dirs}
        item[change] = round(100 * (item["after"][metric] / item["before"][metric] - 1), 2)
        item["faster_pairs"] = sum(p["after"][i][metric] < p["before"][i][metric] for p in runs)
        rows[key] = item
        print(key, metric, item["before"][metric], item["after"][metric], item[change], item["faster_pairs"])
    mode = {"reuse": True} if width == "delivery" else {"changes": width}
    return {**mode, "metric": metric, "pairs": runs, "medians": rows}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("checkout", type=Path, help="trusted local Git checkout containing both SDK revisions")
    cli.add_argument("--out", type=Path, help="new results directory, required for timed runs")
    cli.add_argument("--cpus", type=int, nargs=2, metavar=("A", "B"))
    cli.add_argument("--single-cpu", type=int, help="bind both workers to one CPU for a sensitivity check")
    cli.add_argument(
        "--only", action="append", choices=[n for _, n in MODES], help="measure selected workloads"
    )
    cli.add_argument("--pairs", type=int, default=10)
    cli.add_argument(
        "--check-inputs", action="store_true", help="verify revisions and sources without building"
    )
    args = cli.parse_args()
    check(args.pairs > 0, "Choose a positive pair count")
    if args.single_cpu is not None:
        check(args.cpus is None, "Choose --cpus or --single-cpu")
        args.cpus = [args.single_cpu]
    if not args.check_inputs:
        check(args.out is not None and not args.out.exists(), "Choose a new --out directory")
        if args.cpus:
            check(
                len(set(args.cpus)) == len(args.cpus)
                and hasattr(os, "sched_getaffinity")
                and set(args.cpus) <= os.sched_getaffinity(0),
                "Choose distinct available CPUs on Linux",
            )
    with tempfile.TemporaryDirectory(prefix="sdk-readers-") as tmp:
        dirs = {s: Path(tmp) / s for s in ("before", "after")}
        data = prepare(args.checkout.resolve(), dirs)
        print("Pinned inputs verified.", len(data["source_changes"]), "changed SDK files.", flush=True)
        if args.check_inputs:
            packet = Path(__file__).resolve().parent
            for _, name in MODES:
                for suffix in ("-pairs.json", "-fixed.json"):
                    source = packet / (name + suffix)
                    if source.exists():
                        old = json.loads(source.read_text())
                        for k, value in data.items():
                            if k != "compiler":
                                check(value == old[k], f"Mismatch for {source.name}, {k}")
                        print("Source inputs agree with", source.name)
            return
        args.out.mkdir(parents=True)
        binaries = {}
        for side, folder in dirs.items():
            binaries[side] = folder / "build" / "fanout"
            binaries[side].parent.mkdir(exist_ok=True)
            subprocess.run(["blood", "--frozen", "check"], cwd=folder, check=True)
            subprocess.run(
                ["blood", "--frozen", "build", "discover.fanout.main", "-o", "build/fanout"],
                cwd=folder,
                check=True,
            )
        if args.cpus:
            os.sched_setaffinity(0, set(args.cpus))
        data.update(
            system=platform.system(),
            machine=platform.machine(),
            cpus=args.cpus,
            threads=2,
            binary_sha256={side: digest(path) for side, path in binaries.items()},
        )
        parser = runpy.run_path(str(dirs["after"] / HARNESSES[2]))
        for width, name in MODES:
            if args.only and name not in args.only:
                continue
            result = measure(dirs, binaries, parser, width, args.pairs)
            target = args.out / (name + "-pairs.json")
            target.write_text(json.dumps({**data, **result}, indent=2, allow_nan=False) + "\n")
            print("Saved", target, flush=True)


if __name__ == "__main__":
    main()
