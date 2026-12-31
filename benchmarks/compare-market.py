#!/usr/bin/env python3
"""Compare local SDK commits with the same frozen Blood market benchmarks."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "e8ca1f5ddd02de069079d4bc31e105cc34f3478d"
SIDES = ("before", "after")
READERS = runpy.run_path(str(ROOT / "benchmarks/compare-readers.py"))
BENCH = runpy.run_path(str(ROOT / "scripts/bench"))
SUITES = BENCH["SUITES"]
LOCAL_ONLY = ("examples/discover/levels.blood", *BENCH["LOCAL_SUITES"])
summarize = BENCH["summarize"]


def commit(name):
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{name}^{{commit}}"], cwd=ROOT, text=True
    ).strip()


def manifest_inputs(content):
    """Ignore only a library's own numeric release version when comparing build inputs."""
    return re.sub(
        rb'\A(Package \{\n    name: "[a-z_]+"\n)    version: "[0-9]+\.[0-9]+\.[0-9]+"\n',
        rb'\1', content,
    )


def changed_sources(before, after):
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if not changed or any(not k.startswith(("sdk/", "native/")) or k.endswith("/package.blood") for k in changed):
        raise ValueError("Expected library changes only, with the same dependencies and compiler")
    return changed


def require_compiler(manifest, compiler):
    """Whole-workspace comparisons use the selected revision's compiler."""
    versions = re.findall(r'^\s*toolchain:\s*"(\d+\.\d+\.\d+)"\s*$', manifest, re.M)
    if len(versions) != 1 or not compiler.startswith(f"blood {versions[0]} "):
        raise ValueError("Use the Blood version pinned in the selected workspace.blood")


def prepare(dirs, base, candidate, workload):
    export = READERS["export"]
    trees = {}
    versions = set()
    for label, revision in zip(SIDES, (base, candidate)):
        folder = dirs[label]
        export(ROOT, revision, folder, ("workspace.blood", "package.lock", "sdk", "native", "frames"))
        # Skip same-revision benchmarks that call methods added after v0.1.0.
        omit = tuple(f":(exclude){path}" for path in LOCAL_ONLY)
        export(ROOT, workload, folder, ("examples/discover", *omit))
        trees[label] = READERS["sources"](folder)
        for path in ("workspace.blood", "package.lock"):
            trees[label][path] = READERS["digest"](folder / path)
        compiler = subprocess.check_output(["blood", "--version"], cwd=folder, text=True).strip()
        require_compiler((folder / "workspace.blood").read_text(), compiler)
        versions.add(compiler)
        (folder / "build").mkdir()
    if len(versions) != 1:
        raise ValueError("Use the same compiler build for both workspaces")
    # Keep the original files in the reported hashes and in the builds.
    inputs = {label: tree.copy() for label, tree in trees.items()}
    for label, folder in dirs.items():
        for manifest in ("sdk/package.blood", "native/package.blood", "frames/package.blood"):
            inputs[label][manifest] = manifest_inputs((folder / manifest).read_bytes())
    changed = changed_sources(inputs["before"], inputs["after"])
    before = trees["before"]
    return {
        "baseline_sdk": base, "measured_sdk": candidate, "workload_commit": workload,
        "compiler": versions.pop(), "package_lock_sha256": before["package.lock"],
        "tools_sha256": {name: READERS["digest"](ROOT / name) for name in (
            "scripts/bench", "scripts/bench-delivery",
            "benchmarks/compare-market.py", "benchmarks/compare-readers.py",
        )},
        "changed_files": changed,
        "benchmarks_sha256": {path: before[path] for path in (
            *SUITES, "examples/discover/delivery.blood", "examples/discover/fanout.blood",
        )},
        "source_sha256": {k: sha256(json.dumps(v, sort_keys=True).encode()).hexdigest() for k, v in trees.items()},
    }


def compare(pairs, samples):
    if not pairs or len(pairs) % 2:
        raise ValueError("Provide a positive even number of complete pairs")
    combined = []
    scores = []
    for i, pair in enumerate(pairs):
        if pair["order"] != list(SIDES if i % 2 == 0 else reversed(SIDES)):
            raise ValueError("Trial order must alternate")
        rows = [pair[side] for side in SIDES]
        if any(row["median_ns"] <= 0 for report in rows for row in report["rows"]):
            raise ValueError("Expected positive timing in every run")
        combined.extend(rows)
        scores.append([summarize([row], samples) for row in rows])
    # Cross-check targets, counters, samples and benchmark names across both sides.
    summarize(combined, samples)
    a, b = (summarize([pair[side] for pair in pairs], samples) for side in SIDES)
    output = {}
    for name, old in a.items():
        new = b[name]
        output[name] = {
            "before": old, "after": new,
            "change_pct": 100 * (new["median_ns"] / old["median_ns"] - 1),
            "faster_pairs": sum(r[name]["median_ns"] < l[name]["median_ns"] for l, r in scores),
        }
    return output


def measure(dirs, args):
    command = ["blood", "--frozen", "bench", *SUITES, "--samples", str(args.samples),
               "--warmup-ms", str(args.warmup_ms), "--min-ms", str(args.min_ms)]
    if args.k:
        command.extend(["-k", args.k])
    command.extend(["--save", "build/measure.json"])

    def trial(side):
        result = dirs[side] / command[-1]
        result.unlink(missing_ok=True)
        subprocess.run(command, cwd=dirs[side], check=True, stdout=subprocess.DEVNULL)
        report = json.loads(result.read_text())
        summarize([report], args.samples)
        return report

    print("Warming both builds", flush=True)
    for side in reversed(SIDES):
        trial(side)
    pairs = []
    for i in range(args.pairs):
        order = list(SIDES if i % 2 == 0 else reversed(SIDES))
        pairs.append({"order": order, **{side: trial(side) for side in order}})
        print(f"Pair {i+1}/{args.pairs} complete", flush=True)
    return {"command": command, "cpu": args.cpu, "system": platform.system(), "machine": platform.machine(),
            "pairs": pairs, "summary": compare(pairs, args.samples)}


def measure_delivery(dirs, args):
    parser = runpy.run_path(str(ROOT / "scripts/bench-delivery"))
    modes = {"delivery": "discover.bench.main", "fanout": "discover.fanout.main"}
    binaries = {}
    for name, entry in modes.items():
        binaries[name] = {}
        for side, folder in dirs.items():
            path = Path("build") / name
            subprocess.run(["blood", "--frozen", "build", entry, "-o", path], cwd=folder, check=True)
            binaries[name][side] = folder / path
    os.sched_setaffinity(0, set(args.delivery_cpus))
    results = {}
    for name, width in (("delivery", "delivery"), ("one", 1), ("paired", 2), ("burst", 6)):
        program = binaries["delivery" if name == "delivery" else "fanout"]
        results[name] = READERS["measure"](dirs, program, parser, width, args.pairs)
    return {
        "cpus": args.delivery_cpus, "threads": 2,
        "system": platform.system(), "machine": platform.machine(),
        "binary_sha256": {name: {s: READERS["digest"](p) for s, p in by_side.items()}
                          for name, by_side in binaries.items()},
        "workloads": results,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--baseline", default=BASELINE, help="trusted local revision (default v0.1.0)")
    cli.add_argument("--candidate", default="HEAD", help="trusted local revision (default HEAD)")
    cli.add_argument("--workload", help="trusted revision with both benchmark files (default candidate)")
    cli.add_argument("--out", type=Path, help="new file for raw reports and summary")
    cli.add_argument("--check-inputs", action="store_true")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--cpu", type=int, help="bind CPU benchmarks to this Linux CPU")
    mode.add_argument("--delivery-cpus", nargs=2, type=int, metavar=("A", "B"),
                      help="measure reader delivery and dispatch on two logical CPUs instead")
    cli.add_argument("--pairs", type=int, default=8)
    cli.add_argument("--samples", type=int, default=31)
    cli.add_argument("--min-ms", type=int, default=350)
    cli.add_argument("--warmup-ms", type=int, default=80)
    cli.add_argument("-k", default="clob_", help="benchmark substring, empty for all")
    args = cli.parse_args()
    if args.pairs < 2 or args.pairs % 2 or args.samples < 3 or args.min_ms <= 0 or args.warmup_ms < 0:
        cli.error("Use even pairs, at least three samples, positive duration and nonnegative warmup")
    if not args.check_inputs and (args.out is None or args.out.exists()):
        cli.error("Choose a new --out file")
    if args.delivery_cpus:
        cpus = set(args.delivery_cpus)
        if len(cpus) != 2 or not hasattr(os, "sched_getaffinity") or not cpus <= os.sched_getaffinity(0):
            cli.error("Select two distinct available Linux CPUs")
        if any(getattr(args, k) != cli.get_default(k) for k in ("k", "samples", "min_ms", "warmup_ms")):
            cli.error("Delivery uses fixed workloads. Omit -k, --samples, --min-ms and --warmup-ms")
    if args.cpu is not None:
        if not hasattr(os, "sched_getaffinity") or args.cpu not in os.sched_getaffinity(0):
            cli.error("Select an available Linux CPU")
        os.sched_setaffinity(0, {args.cpu})
    with tempfile.TemporaryDirectory(prefix="market-compare-") as tmp:
        dirs = {side: Path(tmp) / side for side in SIDES}
        candidate = commit(args.candidate)
        data = prepare(dirs, commit(args.baseline), candidate, commit(args.workload) if args.workload else candidate)
        print(f"{data['baseline_sdk']} vs {candidate} on {data['compiler']}", flush=True)
        if args.check_inputs:
            return
        data.update(measure_delivery(dirs, args) if args.delivery_cpus else measure(dirs, args))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    if args.delivery_cpus:
        print(f"Saved full-burst latency and dispatch results to {args.out}")
        return
    print("Medians of run medians, ns per iteration")
    for name, stats in data["summary"].items():
        print(f"{name:32s} {stats['before']['median_ns']:10.1f} {stats['after']['median_ns']:10.1f}"
              f" {stats['change_pct']:+7.1f}% {stats['faster_pairs']:3d}/{args.pairs}")


if __name__ == "__main__":
    main()
