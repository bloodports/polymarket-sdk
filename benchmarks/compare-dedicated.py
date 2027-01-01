#!/usr/bin/env python3
"""Compare both direct readers and the candidate BookStream, one CPU at a time."""

import argparse
import datetime
import gzip
from itertools import permutations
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
QUOTE = runpy.run_path(str(HERE / "compare-quotes.py"))
TAPE = QUOTE["TAPE"]
COMPARE = QUOTE["COMPARE"]
require = QUOTE["require"]
FILES = (*QUOTE["FILES"], "benchmarks/compare-dedicated.py", "benchmarks/quotes/dedicated.blood.in")
METHODS = ("before", "after", "dedicated")


def plan(cpus):
    """Balance all six method orders twice per CPU. Rotate which CPU runs first."""
    require(cpus and all(type(c) is int and c >= 0 for c in cpus) and len(set(cpus)) == len(cpus),
            "Choose distinct logical CPUs")
    orders = list(permutations(METHODS))
    for i, order in enumerate(orders + orders[::-1]):
        start = i % len(cpus)
        for cpu in cpus[start:] + cpus[:start]:
            yield cpu, list(order)


def programs(tmp, revisions):
    paths = {side: QUOTE["program"](tmp, rev) for side, rev in revisions.items()}
    dependencies = {COMPARE["manifest_inputs"]((tmp / rev / "sdk/package.blood").read_bytes())
                    for rev in revisions.values()}
    require(len(dependencies) == 1, "Different SDK dependencies")
    folder = tmp / revisions["after"]
    paths["after"] = paths["after"].rename(folder / "direct")

    # Keep the same frame decoder and quote assertions in the dedicated
    # binary. Omit the queue helpers so that unused-code lint stays enabled.
    reader = folder / "measure/reader.blood"
    common, marker, shared = reader.read_text().partition("priv shareable service Arrival")
    require(marker and "priv fn quote_time" in common and "priv fn consume" in shared, "Reader layout changed")
    reader.write_text(common)
    (folder / "measure/main.blood").write_bytes((HERE / "quotes/dedicated.blood.in").read_bytes())
    for args in (["check"], ["lint"], ["build", "measure.main", "-o", "dedicated"]):
        subprocess.run(["blood", "--frozen", *args], cwd=folder, check=True)
    paths["dedicated"] = folder / "dedicated"
    return paths


def summarize(cpus, trials):
    order = list(plan(cpus))
    require(len(trials) == len(order), "Incomplete trials")
    rows = []
    for (cpu, methods), row in zip(order, trials):
        require(set(row) == {"cpu", "order", *METHODS} and type(row["cpu"]) is int and
                row["cpu"] == cpu and row["order"] == methods, "Unexpected CPU or method order")
        rows.append({method: QUOTE["summarize"](row[method]) for method in METHODS})
    result = {}
    for selected in ["all", *cpus]:
        group = [row for row, (cpu, _) in zip(rows, order) if selected == "all" or selected == cpu]
        metrics = {}
        for key in QUOTE["RANKS"]:
            stats = {}
            for method in METHODS:
                values = [row[method][key] for row in group]
                stats[method] = dict(median=median(values), minimum=min(values), maximum=max(values))
                if method != "before":
                    stats[method]["lower"] = sum(row[method][key] < row["before"][key] for row in group)
            metrics[key] = stats
        result[str(selected)] = metrics
    return result


def verify(data):
    require(type(data["format"]) is int and data["format"] == 1, "Unexpected format")
    require(data["compiler"].startswith("blood 0.0.29 ") and data["loopback_only"] is True,
            "Expected the pinned toolchain with loopback only")
    require(data["system"] == "Linux" and data["processor"] and data["machine"], "Missing host details")
    for name, keys, length in (("revisions", QUOTE["SIDES"], 40), ("program_sha256", METHODS, 64)):
        values = data[name]
        require(set(values) == set(keys) and len(set(values.values())) == len(keys) and
                all(re.fullmatch(r"[a-f0-9]+", v) and len(v) == length for v in values.values()), f"Bad {name}")
    require(data["workload_sha256"] == QUOTE["hashes"](HERE.parent, FILES), "Workload changed")
    require(data["summary_ns"] == summarize(data["cpus"], data["trials"]), "Statistics changed")
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        TAPE["write"](tmp)
        require(data["tape_sha256"] == QUOTE["hashes"](tmp, TAPE["FILES"]), "Tape changed")


def measure(revisions, cpus):
    schedule = list(plan(cpus))
    require(hasattr(os, "sched_getaffinity") and set(cpus) <= os.sched_getaffinity(0),
            "Select available Linux CPU numbers")
    require([name for _, name in socket.if_nameindex()] == ["lo"], "Run with loopback only")
    compiler = subprocess.check_output(["blood", "--version"], text=True).strip()
    require(compiler.startswith("blood 0.0.29 "), "Use Blood 0.0.29")
    with tempfile.TemporaryDirectory(prefix="quotes-") as path:
        tmp = Path(path)
        TAPE["write"](tmp)
        binaries = programs(tmp, revisions)

        def trial(method, cpu):
            mode = "dedicated" if method == "dedicated" else "direct"
            return QUOTE["trial"](tmp, binaries[method], mode, [cpu])

        for cpu in cpus:
            for method in reversed(METHODS):
                trial(method, cpu)
        trials = []
        for i, (cpu, order) in enumerate(schedule, 1):
            trials.append(dict(cpu=cpu, order=order, **{method: trial(method, cpu) for method in order}))
            print(f"Trial {i}/{len(schedule)}", flush=True)
        info = Path("/proc/cpuinfo").read_text().splitlines()
        processor = next((s.split(":", 1)[1].strip() for s in info if s.startswith("model name")), "")
        return dict(format=1, compiler=compiler, revisions=revisions, cpus=cpus, processor=processor,
                    system=platform.system(), machine=platform.machine(), python=platform.python_version(),
                    loopback_only=[name for _, name in socket.if_nameindex()] == ["lo"],
                    date=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                    program_sha256={key: QUOTE["digest"](path) for key, path in binaries.items()},
                    workload_sha256=QUOTE["hashes"](HERE.parent, FILES),
                    tape_sha256=QUOTE["hashes"](tmp, TAPE["FILES"]),
                    trials=trials, summary_ns=summarize(cpus, trials))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--baseline", default="v0.1.2")
    cli.add_argument("--candidate", default="HEAD")
    cli.add_argument("--cpus", nargs="+", type=int, help="one or more logical CPUs, measured sequentially")
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    args = cli.parse_args()
    if args.verify:
        with gzip.open(args.verify, "rt") as stream:
            data = json.load(stream)
        verify(data)
    else:
        if not args.cpus or args.out.exists():
            cli.error("Choose --cpus and a new output file")
        revisions = {side: COMPARE["commit"](ref) for side, ref in zip(QUOTE["SIDES"], (args.baseline, args.candidate))}
        if revisions["before"] == revisions["after"]:
            cli.error("Choose different SDK commits")
        data = measure(revisions, args.cpus)
        verify(data)
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("xb") as out:
            out.write(gzip.compress(json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0))
    print("percentile     baseline      direct   dedicated    lower than baseline (direct / dedicated)")
    for key, row in data["summary_ns"]["all"].items():
        values = " ".join(f"{row[m]['median']:11,.1f}" for m in METHODS)
        pairs = " / ".join(f"{row[m]['lower']}/{len(data['trials'])}" for m in METHODS[1:])
        print(f"{key:10s} {values} ns   {pairs}")


if __name__ == "__main__":
    main()
