"""Validate exported chart geometry, outlined labels and embedded artwork."""

import argparse
from base64 import b64decode
from decimal import Decimal
import json
from math import ceil, floor, isclose, log10
from pathlib import Path
from runpy import run_path
import struct
from xml.etree import ElementTree as xml

from quotes import load as load_quotes
from replay import load as load_replay

ROOT = Path(__file__).resolve().parents[2]
SVG = "{http://www.w3.org/2000/svg}"
HREF = "{http://www.w3.org/1999/xlink}href"


def check(condition, field):
    if not condition:
        raise ValueError(f"Invalid chart element {field}")


def image(folder, name, preview=False):
    stem = "polymarket-" + name + ("-v014" if preview else "")
    svg = xml.parse(folder / f"{stem}.svg").getroot()
    check(svg.get("viewBox") == "0 0 1024 1280", stem)
    check(not svg.findall(".//" + SVG + "text"), "font dependency")
    check(svg.findtext(SVG + "title") and svg.findtext(SVG + "desc"), "accessible name")
    groups = [e for e in svg.iter() if "id" in e.attrib]
    by_id = {e.get("id"): e for e in groups}
    check(len(by_id) == len(groups) and "plug-drop" in by_id, "lockup or duplicate id")
    versions = [p.get("aria-label") for p in by_id["release"].findall(SVG + "path")]
    expected = ["sdk v0.1.4 dev", "/", "blood 0.0.30"] if preview else ["sdk v0.1.3", "/", "blood 0.0.29"]
    check(versions == expected, "release label")
    [embedded] = [e.get(HREF) for e in svg.iter() if HREF in e.attrib]
    prefix = "data:image/png;base64,"
    art = ROOT / "assets/artwork/sculpture-dark.png"
    check(embedded.startswith(prefix), "external reference")
    check(b64decode(embedded[len(prefix) :], validate=True) == art.read_bytes(), "hero illustration")
    for width, suffix in ((1024, ""), (2048, "@2x")):
        with (folder / f"{stem}{suffix}.png").open("rb") as png:
            check(png.read(8) == b"\x89PNG\r\n\x1a\n", stem)
            png.seek(16)
            check(struct.unpack(">II", png.read(8)) == (width, width * 5 // 4), "dimensions")
    return by_id


def label(group, sdk, value):
    name, number = [path.get("aria-label") for path in group.findall(SVG + "path")]
    check(name == ("Go*" if sdk == "Go" else sdk), name)
    # Allow at most half a unit at the printed precision, including k and M.
    suffix = number[-1]
    scale = {"k": 1000, "M": 1000000}.get(suffix, 1)
    printed = Decimal((number if scale == 1 else number[:-1]).replace(",", ""))
    error = abs(Decimal(str(value)) - printed * scale)
    check(error <= Decimal(5).scaleb(printed.as_tuple().exponent - 1) * scale, (name, number))


def close(element, key, expected):
    check(isclose(float(element.get(key)), expected, abs_tol=0.00006), (key, expected))


def bar(group, fraction):
    rail, shape = group.findall(SVG + "rect")
    for key in ("x", "y", "height"):
        close(shape, key, float(rail.get(key)))
    close(shape, "width", float(rail.get("width")) * fraction)
    return shape


def series(groups, data, metric, prefix=None):
    values = {lang: metrics[metric]["median"] for lang, metrics in data.items()}
    maximum = max(values.values())
    if metric == "peak_mib":
        maximum = 10 * ceil(maximum / 10)
    for sdk, value in values.items():
        group = groups[(prefix or metric) + "-" + sdk]
        label(group, sdk, value)
        if metric == "startup_ms":
            low = min(-1, floor(log10(min(values.values()))))
            high = max(3, ceil(log10(maximum)))
            [axis] = group.findall(SVG + "rect")
            [shape] = group.findall(SVG + "circle")
            position = (log10(value) - low) / (high - low)
            close(shape, "cx", float(axis.get("x")) + position * float(axis.get("width")))
            close(shape, "cy", float(axis.get("y")))
        else:
            shape = bar(group, value / maximum)
        check(shape.get("fill") == ("#DC1F3A" if sdk == "Blood" else "#AAAAAA"), sdk)
    return len(values)


RELEASE = (("before", "v0.1.2", "#AAAAAA"), ("after", "v0.1.3", "#DC1F3A"))
PREVIEW = (("before", "v0.1.3", "#AAAAAA"), ("after", "v0.1.4", "#DC1F3A"))


def stream(groups, report, sides=RELEASE, direct=False):
    if direct:
        stats = report["summary_ns"]["all"]
        rows = {p: {key: stats[p][key]["median"] for key, _, _ in sides} for p in ("p50", "p95", "p99")}
        last = {key: stats["p999"][key]["median"] for key, _, _ in sides}
    else:
        summary = report["summary"]
        rows = {p: summary["all_changes"][p + "_ns"] for p in ("p50", "p95", "p99")}
        last = summary["full_replay"]["allocs"]
    maximum = max(row[k] for row in rows.values() for k, _, _ in sides)
    rows["p999" if direct else "allocs"] = last
    for metric, row in rows.items():
        scale = max(row["before"], row["after"]) if metric in ("allocs", "p999") else maximum
        title, change = [p.get("aria-label") for p in groups[metric].findall(SVG + "path")]
        check(title == {"allocs": "all", "p999": "p99.9"}.get(metric, metric), metric)
        check(change.endswith("%"), change)
        printed = Decimal(change[:-1].replace("−", "-"))
        measured = 100 * (Decimal(str(row["after"])) / Decimal(str(row["before"])) - 1)
        tolerance = Decimal("0.005" if metric == "allocs" else "0.05")
        check(abs(printed - measured) <= tolerance, change)
        for key, version, color in sides:
            group = groups[metric + "-" + key]
            label(group, version, row[key] if metric == "allocs" else row[key] / 1000)
            shape = bar(group, row[key] / scale)
            check(shape.get("fill") == color, version)
    return len(rows) * len(sides)


def latency(groups, report, sides=RELEASE):
    count = 0
    for mode in ("direct", "single", "burst"):
        for side, version, color in sides:
            key = f"{mode}-{side}"
            [tag] = groups[key].findall(SVG + "path")
            check(tag.get("aria-label") == version, key)
            for field in ("p50", "p99", "p999"):
                metric = report["summary_ns"][mode][field]
                group = groups[key + "-" + field]
                [number] = group.findall(SVG + "path")
                value = Decimal(str(metric[side])) / 1000
                printed = Decimal(number.get("aria-label"))
                check(printed.as_tuple().exponent == -2 and abs(value - printed) <= Decimal("0.005"), key)
                shape = bar(group, metric[side] / max(metric["before"], metric["after"]))
                check(shape.get("fill") == color, key)
                count += 1
    return count


def main(runtime, builds, folder, replay, quotes):
    speed, process, dev = (image(folder, k) for k in ("benchmarks", "memory-startup", "builds"))
    observed = json.loads(runtime.read_text())["summary"]
    compiled = json.loads(builds.read_text())["summary"]
    count = sum(
        series(speed, observed, k) for k in ("best_bid_ask", "last_trade_price", "price_change", "book")
    )
    count += series(process, observed, "peak_mib", "peak")
    count += series(process, observed, "startup_ms", "startup")
    count += sum(series(dev, compiled, k) for k in ("clean_s", "unchanged_ms", "edit_ms", "disk_mib"))
    check(count == 42, "number of observations")
    cards = 3
    if replay:
        report = load_replay(replay, json.loads(runtime.read_text()))
        count += stream(image(folder, "replay"), report)
        cards += 1
    if quotes:
        report = load_quotes(quotes, json.loads(runtime.read_text()))
        count += latency(image(folder, "quotes"), report)
        cards += 1
    print(f"Checked {count} data labels and positions, {cards} outlined SVGs and {2 * cards} PNG dimensions.")


def preview(folder):
    data = run_path(str(ROOT / "benchmarks/stream_report.py"))["load"]()
    count = stream(image(folder, "direct", True), data["readers"], PREVIEW, direct=True)
    count += stream(image(folder, "replay", True), data["replay"], PREVIEW)
    count += latency(image(folder, "quotes", True), {"summary_ns": data["balanced"]["summary_ns"]["all"]}, PREVIEW)
    print(f"Checked {count} data labels and positions, 3 outlined SVGs and 6 PNG dimensions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path, nargs="?")
    parser.add_argument("builds", type=Path, nargs="?")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--quotes", type=Path)
    parser.add_argument("--v014", action="store_true")
    args = parser.parse_args()
    if args.v014:
        if args.runtime or args.builds or args.quotes or args.replay:
            parser.error("Use --v014 OUTPUT on its own.")
        preview(args.folder)
    elif args.runtime and args.builds:
        main(args.runtime, args.builds, args.folder, args.replay, args.quotes)
    else:
        parser.error("Pass the runtime report, build report and output folder.")
