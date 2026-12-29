"""Derive medians independently from each fresh process. Requires only Python."""

from statistics import median

from inputs import BATCH, KINDS, SAMPLES

NATIVE = ("Blood", "Go", "Rust")
LANGUAGES = (*NATIVE, "TypeScript", "Python")
STEPS = ("clean", "unchanged", "edit")
PINS = {
    "Blood": "3cd244028c8987c8da7625704c85e1508a537024",
    "Go": "cac8a46b94a89704a175b76df7ef4588b7607481",
    "Rust": "2a608dbbc5884be7076e2b33635318ceec2c5975",
    "TypeScript": "4e6c363532876956054865efe5648f4b5e4e2f93",
    "Python": "8d7f6a75524375a5fcbf08cea9d137c0d262021a",
}


def require(valid, message):
    if not valid:
        raise ValueError(message)


def positive_ns(value):
    return type(value) is int and value > 0


def schedule(slots, trial):
    i = trial % len(slots)
    return list(slots[i:] + slots[:i])


def stats(values):
    return dict(median=median(values), minimum=min(values), maximum=max(values))


def runtime_summary(report):
    n = report["rounds"]
    require(n > 0 and len(report["processes"]) == n * len(LANGUAGES), "process count")
    require(report["pins"] == PINS and set(report["inputs"]) == set(KINDS), "runtime inputs")
    measurements = {name: [] for name in LANGUAGES}
    for index, row in enumerate(report["processes"]):
        group, position = divmod(index, len(LANGUAGES))
        name = row["sdk"]
        require(row["round"] == group + 1 and name == schedule(LANGUAGES, group)[position], "run order")
        require(positive_ns(row["startup_ns"]) and positive_ns(row["peak_kib"]), "process metrics")
        require(set(row["batches_ns"]) == set(KINDS), "workload coverage")
        require(set(row["checksums"]) == set(KINDS), "checksum count")
        summaries = {}
        for key, size in zip(KINDS, BATCH):
            times = row["batches_ns"][key]
            require(len(times) == SAMPLES and all(map(positive_ns, times)), "timed batches")
            require(report["inputs"][key]["frames_per_sample"] == size, "batch size")
            require(row["checksums"][key] == report["inputs"][key]["checksum"], "frame checksum")
            summaries[key] = median(size * 1_000_000_000 / ns for ns in times)
        measurements[name].append(
            dict(**summaries, startup_ms=row["startup_ns"] / 1_000_000, peak_mib=row["peak_kib"] / 1024)
        )
    return {
        name: {key: stats([p[key] for p in runs]) for key in runs[0]} for name, runs in measurements.items()
    }


def build_summary(report):
    n = report["rounds"]
    require(n > 0 and len(report["trials"]) == n * len(NATIVE), "trial count")
    require(report["pins"] == {k: PINS[k] for k in NATIVE}, "build inputs")
    measurements = {name: [] for name in NATIVE}
    for index, trial in enumerate(report["trials"]):
        group, position = divmod(index, len(NATIVE))
        name = trial["sdk"]
        require(trial["round"] == group + 1 and name == schedule(NATIVE, group)[position], "build order")
        steps = trial["steps"]
        require(set(steps) == set(STEPS), "build phases")
        for step in STEPS:
            result = steps[step]
            require(len(bytes.fromhex(result["sha256"])) == 32, "binary digest")
            require(result["output"] == ("ready-b" if step == "edit" else "ready-a"), "wrong executable")
            require(
                all(positive_ns(result[k]) for k in ("time_ns", "allocated_bytes", "binary_bytes")),
                "incomplete build",
            )
        require(
            steps["clean"]["sha256"] == steps["unchanged"]["sha256"] != steps["edit"]["sha256"],
            "stale executable",
        )
        require(steps["clean"]["cache_files"] > (100 if name == "Go" else 1), "empty build cache")
        measurements[name].append(
            dict(
                clean_s=steps["clean"]["time_ns"] / 1e9,
                unchanged_ms=steps["unchanged"]["time_ns"] / 1e6,
                edit_ms=steps["edit"]["time_ns"] / 1e6,
                disk_mib=steps["edit"]["allocated_bytes"] / 2**20,
            )
        )
    return {
        name: {key: stats([p[key] for p in runs]) for key in runs[0]} for name, runs in measurements.items()
    }
