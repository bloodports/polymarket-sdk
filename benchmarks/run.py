#!/usr/bin/env python3
"""Offline SDK comparison on Linux. All programs run in a loopback-only namespace."""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter_ns

from inputs import KINDS, SAMPLES, WARMUP, write
from summary import LANGUAGES, NATIVE, PINS, STEPS, build_summary, require, runtime_summary, schedule

HERE = Path(__file__).resolve().parent
SOURCES = (
    "decode.blood.in",
    "decode.go",
    "decode.rs",
    "package.blood.in",
    "package.lock",
    "workspace.blood.in",
    "run.py",
    "inputs.py",
    "summary.py",
)
RUNTIME = ("decode.mjs", "decode.py", "measure.c")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output(command, **kwargs):
    return subprocess.check_output(command, text=True, **kwargs).strip()


def export(checkout, lang, folder):
    args = ["git", "-C", checkout, "archive", "--format=tar", PINS[lang]]
    if lang == "Blood":
        args.append("sdk")
    with subprocess.Popen(args, stdout=subprocess.PIPE) as git:
        with tarfile.open(fileobj=git.stdout, mode="r|") as tar:
            tar.extractall(folder, filter="data")
        require(git.wait() == 0, "Cannot export " + lang)


def source_check(checkout, lang):
    require(output(["git", "-C", checkout, "rev-parse", "HEAD"]) == PINS[lang], lang + " revision")
    subprocess.run(["git", "-C", checkout, "diff", "--quiet", "HEAD"], check=True)


def prepare(name, checkout, root):
    src = root / "source"
    src.mkdir()
    export(checkout, name, src)
    if name == "Blood":
        for filename in ("workspace.blood.in", "package.lock", "package.blood.in"):
            directory = src / "measure" if filename == "package.blood.in" else src
            directory.mkdir(exist_ok=True)
            shutil.copyfile(HERE / filename, directory / filename.removesuffix(".in"))
    source, adapter = {
        "Blood": ("measure/main.blood", "decode.blood.in"),
        "Go": ("cmd/sdkdecode/main.go", "decode.go"),
        "Rust": ("src/bin/sdkdecode.rs", "decode.rs"),
    }[name]
    path = src / source
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.exists(), "adapter name collision")
    shutil.copyfile(HERE / adapter, path)
    return src, path


def commands(name, root, release, cold, jobs):
    cache = root / "artifacts"
    binary = cache / "reader"
    env = os.environ.copy()
    cache.mkdir(exist_ok=True)
    if name == "Blood":
        env.update(BLOOD_CACHE_DIR=str(cache / "blood"), BLOOD_JOBS=str(jobs))
        env.setdefault("BLOOD_PKG_CACHE", str(Path.home() / ".cache/blood/v1/pkgs"))
        cmd = ["blood", "--frozen", "build", *([] if release else ["--dev"]), "measure.main", "-o", binary]
    elif name == "Go":
        env.update(GOCACHE=str(cache / "go"), GOMAXPROCS=str(jobs))
        cmd = ["go", "build", "-mod=readonly", *(["-a"] if cold else []), "-o", binary, "./cmd/sdkdecode"]
    else:
        target = cache / "target"
        if release and "CARGO_TARGET_DIR" in env:
            target = Path(env["CARGO_TARGET_DIR"]).resolve()
        env["CARGO_TARGET_DIR"] = str(target)
        cmd = [
            "cargo",
            "build",
            "--frozen",
            *(["--release"] if release else []),
            "-j",
            str(jobs),
            "--features",
            "clob,ws",
            "--bin",
            "sdkdecode",
        ]
        binary = target / ("release" if release else "debug") / "sdkdecode"
    return cmd, env, binary


def compile_program(name, src, root, release, cold):
    cmd, env, binary = commands(name, root, release, cold, 2)
    start = perf_counter_ns()
    proc = subprocess.run(cmd, cwd=src, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    elapsed = perf_counter_ns() - start
    if proc.returncode:
        raise SystemExit(proc.stdout[-3000:])
    return binary, elapsed


def build_trial(name, checkout, root):
    src, adapter = prepare(name, checkout, root)
    records = {}
    for step in STEPS:
        if step == "clean":
            require(not (root / "artifacts").exists(), "cache already exists")
        if step == "edit":
            old = adapter.read_text()
            require(old.count("ready-a") == 1, "wrong edit location")
            adapter.write_text(old.replace("ready-a", "ready-b"))
        binary, elapsed = compile_program(name, src, root, False, step == "clean")
        cache = root / "artifacts"
        result = output([binary, "ready"], cwd=root)
        require(result == ("ready-b" if step == "edit" else "ready-a"), "stale executable")
        size = int(output(["du", "-s", "-B1", cache]).split()[0])
        pattern = "*-d" if name == "Go" else "*"
        files = sum(1 for p in cache.rglob(pattern) if p.is_file() and p != binary)
        records[step] = dict(
            time_ns=elapsed,
            binary_bytes=binary.stat().st_size,
            sha256=digest(binary),
            allocated_bytes=size,
            cache_files=files,
            output=result,
        )
        print(
            name, step, f"{elapsed / 1e6:.1f} ms", f"{size / 2**20:.2f} MiB", files, "cache files", flush=True
        )
    return records


def builds(report, checkouts, tmp):
    report["trials"] = []
    for i in range(report["rounds"]):
        for name in schedule(NATIVE, i):
            with tempfile.TemporaryDirectory(dir=tmp) as folder:
                stages = build_trial(name, checkouts[name], Path(folder))
                report["trials"].append(dict(sdk=name, round=i + 1, steps=stages))
    report["summary"] = build_summary(report)


def runner(cmd, tmp, mode):
    proc = subprocess.run(
        [tmp / "process", *cmd, mode],
        cwd=tmp / "input",
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )
    parsed = re.fullmatch(r"process (\d+) (\d+)\n", proc.stderr)
    require(proc.returncode == 0 and parsed, f"adapter failed in {mode}: {proc.stderr[-1000:]}")
    elapsed, kib = map(int, parsed.groups())
    return proc.stdout.splitlines(), elapsed, kib


def measure_one(cmd, tmp, meta):
    ready, startup, _ = runner(cmd, tmp, "ready")
    require(ready == ["ready-a"], "wrong startup marker")
    lines, _, rss = runner(cmd, tmp, "run")
    require(len(lines) == len(KINDS) * SAMPLES, "missing timing data")
    batches = {key: [] for key in KINDS}
    checksums = {}
    for i, line in enumerate(lines):
        kind, frames, checksum, ns = line.split()
        require(kind == KINDS[i // SAMPLES], "workload order")
        require(
            int(frames) == meta[kind]["frames_per_sample"] and int(checksum) == meta[kind]["checksum"],
            "frame count or content check failed",
        )
        batches[kind].append(int(ns))
        checksums[kind] = int(checksum)
    return dict(startup_ns=startup, peak_kib=rss, batches_ns=batches, checksums=checksums)


def runtime(report, checkouts, tmp):
    subprocess.run(
        ["cc", "-O2", "-Wall", "-Wextra", "-Werror", HERE / "measure.c", "-o", tmp / "process"], check=True
    )
    (tmp / "input").mkdir()
    expected, meta = write(tmp / "input")
    commands_by_name, hashes = {}, {}
    for name in NATIVE:
        folder = tmp / name
        folder.mkdir()
        src, _ = prepare(name, checkouts[name], folder)
        print("Building", name, flush=True)
        binary, _ = compile_program(name, src, folder, True, False)
        hashes[name] = digest(binary)
        commands_by_name[name] = [binary]
    for name in ("Python", "TypeScript"):
        source_check(checkouts[name], name)
    py = checkouts["Python"] / ".venv/bin/python"
    ts = checkouts["TypeScript"] / "packages/bindings/dist/subscriptions/index.js"
    module = output([py, "-B", "-c", "import polymarket.models.clob.market_events as m;print(m.__file__)"])
    require(
        Path(module).resolve() == checkouts["Python"] / "src/polymarket/models/clob/market_events.py",
        "Python SDK location",
    )
    hashes["TypeScript"] = digest(ts)
    hashes["Python"] = digest(Path(module))
    commands_by_name.update(
        TypeScript=[shutil.which("node"), HERE / "decode.mjs", ts], Python=[py, "-B", HERE / "decode.py"]
    )
    report.update(
        inputs=meta,
        warmup_batches=WARMUP,
        measured_batches=SAMPLES,
        processes=[],
        binary_or_module_sha256=hashes,
        transcript_sha256=hashlib.sha256(("\n".join(expected) + "\n").encode()).hexdigest(),
    )
    os.environ.update(BLOOD_THREADS="1", GOMAXPROCS="1")
    os.sched_setaffinity(0, {report["cpus"][0]})
    for name, cmd in commands_by_name.items():
        actual, _, _ = runner(cmd, tmp, "verify")
        require(actual == expected, name + " representation differs on a verification frame")
        print(name, len(actual), "messages matched", flush=True)
    for i in range(report["rounds"]):
        for name in schedule(LANGUAGES, i):
            results = measure_one(commands_by_name[name], tmp, meta)
            report["processes"].append(dict(sdk=name, round=i + 1, **results))
            print(f"{i + 1}/{report['rounds']} {name} {results['peak_kib']} KiB", flush=True)
    report["summary"] = runtime_summary(report)


def metadata(action, checkouts, cpus, rounds):
    keys = NATIVE if action == "builds" else LANGUAGES
    adapters = SOURCES if action == "builds" else SOURCES + RUNTIME
    versions = {
        k: output([tool, "--version"] if k != "Go" else [tool, "version"]).splitlines()[0]
        for k, tool in (("Blood", "blood"), ("Rust", "rustc"), ("Go", "go"), ("cc", "cc"), ("Cargo", "cargo"))
    }
    if action == "runtime":
        versions.update(
            node=output(["node", "--version"]),
            python=output([checkouts["Python"] / ".venv/bin/python", "--version"]),
        )
    versions["Blood CC"] = output([os.environ.get("BLOOD_CC") or "cc", "--version"]).splitlines()[0]
    processor = next(
        s.split(":", 1)[1].strip()
        for s in Path("/proc/cpuinfo").read_text().splitlines()
        if s.startswith("model name")
    )
    require(versions["Blood"].startswith("blood 0.0.29 "), "Install the pinned Blood compiler")
    return dict(
        kind=action,
        network="loopback only",
        versions=versions,
        pins={n: PINS[n] for n in keys},
        rounds=rounds,
        cpus=cpus[:1] if action == "runtime" else cpus,
        cpu=processor,
        system=platform.system(),
        arch=platform.machine(),
        kernel=platform.release(),
        inputs_sha256={k: digest(HERE / k) for k in adapters},
        date=datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
    )


def verify_report(report):
    kind = report["kind"]
    require(kind in ("runtime", "builds"), "report kind")
    require(report["network"] == "loopback only", "network isolation")
    cpus = report["cpus"]
    require(len(set(cpus)) == len(cpus) == (1 if kind == "runtime" else 2), "affinity")
    require(all(type(cpu) is int and cpu >= 0 for cpu in cpus), "CPU identifiers")
    require(
        report["system"] == "Linux" and report["versions"]["Blood"].startswith("blood 0.0.29 "),
        "host and toolchain",
    )
    require(type(report["rounds"]) is int and report["rounds"] > 0, "trial count")
    if kind == "runtime":
        hashes = report["binary_or_module_sha256"]
        require(
            set(hashes) == set(LANGUAGES)
            and all(re.fullmatch("[0-9a-f]{64}", digest) for digest in hashes.values()),
            "adapter digests",
        )
    adapters = SOURCES if kind == "builds" else SOURCES + RUNTIME
    require(report["inputs_sha256"] == {k: digest(HERE / k) for k in adapters}, "source digests")
    if kind == "runtime":
        with tempfile.TemporaryDirectory() as tmp:
            expected, meta = write(Path(tmp))
        sha = hashlib.sha256(("\n".join(expected) + "\n").encode()).hexdigest()
        require(report["inputs"] == meta and report["transcript_sha256"] == sha, "workload digest")
        require(report["warmup_batches"] == WARMUP and report["measured_batches"] == SAMPLES, "batch counts")
        require(runtime_summary(report) == report["summary"], "runtime statistics")
    else:
        require(build_summary(report) == report["summary"], "build statistics")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="action", required=True)
    verify = command.add_parser(
        "verify", help="check recorded results without compiling or contacting the network"
    )
    verify.add_argument("reports", type=Path, nargs="+")
    for action in ("runtime", "builds"):
        sub = command.add_parser(action)
        sub.add_argument("--cpus", type=int, nargs=2, required=True, metavar=("A", "B"))
        sub.add_argument("--sdk", type=Path, default=HERE.parent)
        sub.add_argument("--rust", type=Path, required=True)
        sub.add_argument("--go", type=Path, required=True)
        if action == "runtime":
            sub.add_argument("--ts", type=Path, required=True)
            sub.add_argument("--py", type=Path, required=True)
        sub.add_argument("--rounds", type=int, default=15 if action == "runtime" else 3)
        sub.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "verify":
        for path in args.reports:
            report = json.loads(path.read_text())
            verify_report(report)
            print(path, report["kind"], report["rounds"], "rounds verified")
        return
    if sys.platform != "linux":
        parser.error("measurement requires Linux")
    if [s for _, s in socket.if_nameindex()] != ["lo"]:
        parser.error("run inside a network namespace limited to loopback, see README.md")
    if args.out.exists() or not args.out.parent.is_dir() or args.rounds < 1:
        parser.error("choose an unused --out in an existing directory and a positive --rounds")
    if len(set(args.cpus)) != 2 or not set(args.cpus) <= os.sched_getaffinity(0):
        parser.error("choose two distinct available CPUs")
    for key in (
        "RUSTC_WRAPPER",
        "RUSTC_WORKSPACE_WRAPPER",
        "RUSTFLAGS",
        "CARGO_ENCODED_RUSTFLAGS",
        "GOCACHEPROG",
        "GOFLAGS",
        "PYTHONPATH",
        "NODE_OPTIONS",
        "LD_PRELOAD",
        "CARGO_INCREMENTAL",
        "BLOOD_CACHE_DIR",
    ):
        os.environ.pop(key, None)
    for key in list(os.environ):
        if key.startswith("CARGO_PROFILE_"):
            os.environ.pop(key)
    os.environ.update(
        GOENV="off",
        GOTELEMETRY="off",
        GOPROXY="off",
        GOTOOLCHAIN="local",
        CARGO_NET_OFFLINE="true",
        TZ="UTC",
        BLOOD_NO_VERDICT_CACHE="1",
    )
    os.sched_setaffinity(0, args.cpus)
    paths = dict(Blood=args.sdk.resolve(), Rust=args.rust.resolve(), Go=args.go.resolve())
    if args.action == "runtime":
        paths.update(TypeScript=args.ts.resolve(), Python=args.py.resolve())
    report = metadata(args.action, paths, args.cpus, args.rounds)
    with tempfile.TemporaryDirectory(prefix="polymarket-measure-") as tmp:
        (runtime if args.action == "runtime" else builds)(report, paths, Path(tmp))
    verify_report(report)
    with args.out.open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print("Saved", args.out)


if __name__ == "__main__":
    main()
