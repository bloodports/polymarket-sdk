"""Repeat the two-revision quote comparison with CPU pairs interleaved throughout."""

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import platform
from runpy import run_path
import socket
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
Q = run_path(str(HERE / "compare-quotes.py"))
require = Q["require"]
FILES = (*Q["FILES"], "benchmarks/queue_balance.py")


def plan(cpus):
    """Each CPU heads one pair and participates in a second pair every round."""
    require(len(cpus) == 5 and len(set(cpus)) == 5 and all(type(c) is int and c >= 0 for c in cpus),
            "Expected five distinct logical CPUs")
    for i in range(12):
        modes, order = Q["schedule"](i)
        for j in range(len(cpus)):
            k = (i + j) % len(cpus)
            yield [cpus[k], cpus[k - 1]], modes, order


def summarize(cpus, rows):
    """Keep per-process nearest ranks. The primary 12-pair report retains full histograms."""
    schedule = list(plan(cpus))
    require(len(rows) == len(schedule), "Missing trials")
    for row, (pair, modes, order) in zip(rows, schedule):
        require(row["cpus"] == pair and row["modes"] == modes and row["order"] == order, "Trial order changed")
        require(set(row) == {"cpus", "order", "modes", *modes}, "Wrong modes")
        for mode in modes:
            require(set(row[mode]) == set(order), "Incomplete pair")
            for ranks in row[mode].values():
                require(set(ranks) == set(Q["RANKS"]), "Missing percentile")
                values = [ranks[p] for p in Q["RANKS"]]
                require(all(type(n) is int and n > 0 for n in values) and values == sorted(values), "Bad ranks")
    result = {}
    for key in ["all", *cpus]:
        group = rows if key == "all" else [r for r in rows if r["cpus"][0] == key]
        modes = {}
        for mode in Q["MODES"]:
            metrics = {}
            for name in Q["RANKS"]:
                a, b = [[r[mode][side][name] for r in group] for side in Q["SIDES"]]
                metrics[name] = dict(before=median(a), after=median(b), lower_pairs=sum(y < x for x, y in zip(a, b)))
            modes[mode] = metrics
        result[str(key)] = modes
    return result


def measure(revisions, cpus):
    compiler = subprocess.check_output(["blood", "--version"], text=True).strip()
    Q["COMPARE"]["require_compiler"]((HERE.parent / "workspace.blood").read_text(), compiler)
    with TemporaryDirectory(prefix="queue-balance-") as path:
        tmp = Path(path)
        Q["TAPE"]["write"](tmp)
        binaries = {k: Q["program"](tmp, rev) for k, rev in revisions.items()}
        manifests = {Q["COMPARE"]["manifest_inputs"]((tmp / rev / "sdk/package.blood").read_bytes())
                     for rev in revisions.values()}
        require(len(manifests) == 1, "Different SDK dependencies")
        for pair, modes, order in list(plan(cpus))[:len(cpus)]:
            for side in reversed(order):
                for mode in modes:
                    Q["trial"](tmp, binaries[side], mode, pair)
        rows = []
        for pair, modes, order in plan(cpus):
            row = dict(cpus=pair, modes=modes, order=order)
            for mode in modes:
                row[mode] = {side: Q["summarize"](Q["trial"](tmp, binaries[side], mode, pair)) for side in order}
            rows.append(row)
            print(f"Pair {len(rows)}/60", flush=True)
        cpuinfo = Path("/proc/cpuinfo").read_text().splitlines()
        return dict(format=1, cpus=cpus, compiler=compiler, revisions=revisions, date=datetime.now(timezone.utc).isoformat(),
                    system=platform.system(), machine=platform.machine(),
                    loopback_only=[n for _, n in socket.if_nameindex()] == ["lo"],
                    processor=next(s.split(":", 1)[1].strip() for s in cpuinfo if s.startswith("model name")),
                    count=Q["COUNT"], markets=Q["TAPE"]["MARKETS"], warmup=Q["TAPE"]["WARMUP"],
                    program_sha256={k: Q["digest"](p) for k, p in binaries.items()},
                    workload_sha256=Q["hashes"](HERE.parent, FILES),
                    tape_sha256=Q["hashes"](tmp, Q["TAPE"]["FILES"]), trials=rows, summary_ns=summarize(cpus, rows))


def verify(data, primary):
    """For publication, match the compiler and exact reader binaries to the initial experiment."""
    for key in ("compiler", "processor", "system", "machine", "revisions", "program_sha256", "count",
                "markets", "warmup", "tape_sha256"):
        require(data[key] == primary[key], "Different queue experiment at " + key)
    require(data["loopback_only"] is True and data["format"] == 1, "Expected loopback-only measurement")
    require(data["workload_sha256"] == Q["hashes"](HERE.parent, FILES), "Queue workload changed")
    require(data["summary_ns"] == summarize(data["cpus"], data["trials"]), "Queue statistics changed")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cpus", type=int, nargs=5, required=True)
    cli.add_argument("--baseline", required=True)
    cli.add_argument("--candidate", default="HEAD")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if not hasattr(os, "sched_getaffinity") or not set(args.cpus) <= os.sched_getaffinity(0):
        cli.error("Select available Linux CPUs")
    if [name for _, name in socket.if_nameindex()] != ["lo"]:
        cli.error("Run with only the loopback interface")
    if len(set(args.cpus)) != 5 or args.out.exists():
        cli.error("Use five distinct CPUs and a fresh output path")
    revisions = {k: Q["COMPARE"]["commit"](v) for k, v in zip(Q["SIDES"], (args.baseline, args.candidate))}
    require(revisions["before"] != revisions["after"], "Identical revisions")
    report = measure(revisions, args.cpus)
    with args.out.open("xb") as out:
        out.write(gzip.compress(json.dumps(report, separators=(",", ":"), allow_nan=False).encode(), mtime=0))
    print(json.dumps(report["summary_ns"]["all"]))
