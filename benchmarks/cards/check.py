"""Validate exported chart geometry, outlined labels and embedded artwork."""

from base64 import b64decode
from decimal import Decimal
import json
from math import ceil, floor, isclose, log10
from pathlib import Path
import struct
import sys
from xml.etree import ElementTree as xml

ROOT = Path(__file__).resolve().parents[2]
SVG = "{http://www.w3.org/2000/svg}"
HREF = "{http://www.w3.org/1999/xlink}href"


def check(condition, field):
    if not condition:
        raise ValueError(f"Invalid chart element {field}")


def image(folder, name):
    stem = "polymarket-" + name
    svg = xml.parse(folder / f"{stem}.svg").getroot()
    check(svg.get("viewBox") == "0 0 1024 1280", stem)
    check(not svg.findall(".//" + SVG + "text"), "font dependency")
    check(svg.findtext(SVG + "title") and svg.findtext(SVG + "desc"), "accessible name")
    groups = [e for e in svg.iter() if "id" in e.attrib]
    by_id = {e.get("id"): e for e in groups}
    check(len(by_id) == len(groups) and "plug-drop" in by_id, "lockup or duplicate id")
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
            rail, shape = group.findall(SVG + "rect")
            for key in ("x", "y", "height"):
                close(shape, key, float(rail.get(key)))
            close(shape, "width", float(rail.get("width")) * value / maximum)
        check(shape.get("fill") == ("#DC1F3A" if sdk == "Blood" else "#AAAAAA"), sdk)
    return len(values)


def main(runtime, builds, folder):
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
    print(f"Checked {count} data labels and positions, 3 outlined SVGs and 6 PNG dimensions.")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Usage: check.py runtime.json builds.json cards_directory")
    main(*map(Path, sys.argv[1:]))
