#!/usr/bin/env python3
"""Time local RFC 6455 frame to checked, synchronized quote on two frozen SDK trees."""
import argparse
from collections import Counter
import datetime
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
TAPE = runpy.run_path(str(HERE / "quotes/inputs.py"))
SIDES, COUNT = COMPARE["SIDES"], TAPE["COUNT"]
digest = COMPARE["READERS"]["digest"]
MODES = ("direct", "single", "burst")
RANKS = dict(p50=500, p95=950, p99=990, p999=999, maximum=1000)
FILES = ("package.lock", "workspace.blood", "benchmarks/compare-quotes.py", "benchmarks/verify-books.py",
         "benchmarks/compare-market.py", "benchmarks/compare-readers.py",
         "benchmarks/quotes/reader.blood.in", "benchmarks/quotes/main.blood.in", "benchmarks/quotes/package.blood.in", "benchmarks/quotes/inputs.py")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def program(tmp, rev, recovery=False):
    folder = tmp / rev
    app = folder / "measure"
    app.mkdir(parents=True)
    COMPARE["READERS"]["export"](ROOT, rev, folder, ("sdk",))
    workspace, hits = re.subn(r'members: \[[^\]]+\]', 'members: ["sdk", "measure"]',
                              (ROOT / "workspace.blood").read_text())
    require(hits == 1, "Missing workspace members")
    (folder / "workspace.blood").write_text(workspace)
    (folder / "package.lock").write_bytes((ROOT / "package.lock").read_bytes())
    entry = "recovery.blood.in" if recovery else "main.blood.in"
    for src, dest in [("package.blood.in", "package.blood"), ("reader.blood.in", "reader.blood"),
                      (entry, "main.blood")]:
        (app / dest).write_bytes((HERE / "quotes" / src).read_bytes())
    for args in (["check"], ["lint"], ["build", "measure.main", "-o", "reader"]):
        subprocess.run(["blood", "--frozen", *args], cwd=folder, check=True)
    return folder / "reader"


def summarize(hist, n=COUNT):
    """Nearest ranks from a lossless frequency table of positive integer nanoseconds."""
    result = {}
    total = previous = 0
    for ns, count in hist:
        require(type(ns) is int and ns > previous and type(count) is int and count > 0, "Bad histogram")
        previous = ns
        total += count
        for name, p in RANKS.items():
            if name not in result and total * 1000 >= n * p:
                result[name] = ns
    require(total == n, "Wrong number of samples")
    return result


def schedule(i):
    start = (i // 2) % len(MODES)
    return list(MODES[start:] + MODES[:start]), list(SIDES if i % 2 == 0 else reversed(SIDES))


def compare(pairs):
    require(pairs and len(pairs) % 2 == 0, "Unbalanced trial count")
    out = {}
    for i, pair in enumerate(pairs):
        modes, order = schedule(i)
        require(pair["modes"] == modes and pair["order"] == order, "Unexpected order")
        require(set(pair) == {"modes", "order", *MODES}, "Wrong modes")
        for mode in modes:
            require(set(pair[mode]) == set(SIDES), "Incomplete pair")
    for mode in MODES:
        trials = {side: [summarize(pair[mode][side]) for pair in pairs] for side in SIDES}
        out[mode] = {}
        for key in RANKS:
            a, b = [[trial[key] for trial in trials[side]] for side in SIDES]
            out[mode][key] = {
                "before": median(a), "after": median(b),
                "before_range": [min(a), max(a)], "after_range": [min(b), max(b)],
                "lower_pairs": sum(y < x for x, y in zip(a, b)),
                "change_pct": round(100 * (median(b) / median(a) - 1), 3),
            }
    return out


def trial(tmp, binary, mode, cpus):
    affinity = cpus[:1] if mode == "direct" else cpus
    cmd = ["taskset", "-c", ",".join(map(str, affinity)), binary, mode]
    head, *raw = subprocess.check_output(cmd, cwd=tmp, timeout=90, text=True,
                                         env=dict(os.environ, BLOOD_THREADS=str(len(affinity)))).split()
    require(head == mode and len(raw) == COUNT, "Wrong trial")
    hist = sorted(Counter(map(int, raw)).items())
    summarize(hist)
    return hist


def hashes(folder, files):
    return {name: digest(folder / name) for name in files}


def valid_cpus(cpus):
    return len(cpus) == 2 and all(type(c) is int and c >= 0 for c in cpus) and cpus[0] != cpus[1]


def verify(report):
    require(type(report["format"]) is int and report["format"] == 1 and report["compiler"].startswith("blood 0.0.29 "), "Wrong toolchain")
    require(valid_cpus(report["cpus"]), "Wrong CPU set")
    require(report["loopback_only"] is True, "Run with only the loopback interface")
    for field, length in [("revisions", 40), ("program_sha256", 64)]:
        values = report[field]
        require(set(values) == set(SIDES) and all(re.fullmatch(r"[0-9a-f]+", v) and len(v) == length
                                                for v in values.values()), f"Bad {field}")
    require(report["revisions"]["before"] != report["revisions"]["after"], "Identical revisions")
    require(report["workload_sha256"] == hashes(ROOT, FILES), "Workload changed")
    require((report["markets"], report["warmup"], report["count"]) ==
            (TAPE["MARKETS"], TAPE["WARMUP"], COUNT), "Wrong workload")
    require(report["summary_ns"] == compare(report["pairs"]), "Quote statistics changed")
    with tempfile.TemporaryDirectory() as path:
        tmp = Path(path)
        TAPE["write"](tmp)
        require(hashes(tmp, TAPE["FILES"]) == report["tape_sha256"], "Tape changed")


def measure(revisions, cpus, n):
    compiler = subprocess.check_output(["blood", "--version"], text=True).strip()
    require(compiler.startswith("blood 0.0.29 "), "Use pinned Blood 0.0.29")
    with tempfile.TemporaryDirectory(prefix="quotes-") as path:
        tmp = Path(path)
        TAPE["write"](tmp)
        binaries = {s: program(tmp, rev) for s, rev in revisions.items()}
        manifests = {COMPARE["manifest_inputs"]((tmp / r / "sdk/package.blood").read_bytes())
                     for r in revisions.values()}
        require(len(manifests) == 1, "Different SDK dependencies")
        for mode in MODES:
            for side in reversed(SIDES):
                trial(tmp, binaries[side], mode, cpus)
        pairs = []
        for i in range(n):
            modes, order = schedule(i)
            pair = dict(order=order, modes=modes)
            for mode in modes:
                pair[mode] = {s: trial(tmp, binaries[s], mode, cpus) for s in order}
            pairs.append(pair)
            print(f"Quote pair {i + 1}/{n}", flush=True)
        cpuinfo = Path("/proc/cpuinfo").read_text().splitlines()
        processor = next((row.split(":", 1)[1].strip() for row in cpuinfo if row.startswith("model name")), "")
        return dict(format=1, revisions=revisions, compiler=compiler, cpus=cpus, processor=processor,
                    python=platform.python_version(), system=platform.system(), machine=platform.machine(),
                    loopback_only=[name for _, name in socket.if_nameindex()] == ["lo"],
                    date=datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                    markets=TAPE["MARKETS"], warmup=TAPE["WARMUP"], count=COUNT,
                    tape_sha256=hashes(tmp, TAPE["FILES"]), workload_sha256=hashes(ROOT, FILES),
                    program_sha256={k: digest(p) for k, p in binaries.items()}, pairs=pairs,
                    summary_ns=compare(pairs))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--baseline", default="v0.1.2")
    cli.add_argument("--candidate", default="HEAD")
    cli.add_argument("--cpus", help="two comma-separated Linux CPU numbers")
    cli.add_argument("--pairs", default=12, type=int)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    group.add_argument("--check-recovery", action="store_true",
                       help="exercise missing updates, reconnects and a stalled subscriber on the candidate")
    args = cli.parse_args()
    if args.check_recovery:
        with tempfile.TemporaryDirectory(prefix="quotes-") as path:
            tmp = Path(path)
            TAPE["write"](tmp, recovery=True)
            revision = COMPARE["commit"](args.candidate)
            binary = program(tmp, revision, recovery=True)
            subprocess.run([binary], cwd=tmp, check=True, timeout=90, env=dict(os.environ, BLOOD_THREADS="2"))
            print("Recovery checks passed at", revision)
        return
    if args.verify:
        with gzip.open(args.verify, "rt") as file:
            report = json.load(file)
        verify(report)
    else:
        if not re.fullmatch(r"\d+,\d+", args.cpus or "") or not hasattr(os, "sched_getaffinity"):
            cli.error("Specify --cpus A,B on Linux")
        if [name for _, name in socket.if_nameindex()] != ["lo"]:
            cli.error("Measure inside a loopback-only network namespace")
        cpus = list(map(int, args.cpus.split(",")))
        if not valid_cpus(cpus) or not set(cpus) <= os.sched_getaffinity(0):
            cli.error("Choose two distinct available CPUs")
        if args.out.exists() or args.pairs < 2 or args.pairs % 2:
            cli.error("Choose a new --out path and a positive even number of pairs")
        revisions = {k: COMPARE["commit"](r) for k, r in zip(SIDES, (args.baseline, args.candidate))}
        if revisions["before"] == revisions["after"]:
            cli.error("Choose two different SDK commits")
        report = measure(revisions, cpus, args.pairs)
        verify(report)
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("xb") as file:
            file.write(gzip.compress(json.dumps(report, separators=(",", ":"), allow_nan=False).encode(), mtime=0))
    print("process medians (ns)       before        after    change   lower pairs")
    for mode in MODES:
        for k, s in report["summary_ns"][mode].items():
            print(f"{mode:8s} {k:9s} {s['before']:12,.1f} {s['after']:12,.1f} "
                  f"{s['change_pct']:8.1f}% {s['lower_pairs']:4d}/{len(report['pairs'])}")


if __name__ == "__main__":
    main()
