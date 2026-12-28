#!/usr/bin/env python3
"""Link SDK entries to the exact declared methods at the upstream pins."""
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "docs/operation-origins.json"
PINS = runpy.run_path(str(ROOT / "scripts/parity"))
METHODS = ("createPublicClient", "createSecureClient", "RfqWebSocketSession", "PerpsSession")


def matrix():
    records = {}
    for table in ("methods.csv", "standalone.csv"):
        with (ROOT / "docs" / table).open(newline="") as src:
            for row in csv.DictReader(src):
                group = row.get("group", row.get("surface"))
                key = group + "/" + (row["typescript"] or row["python"])
                records[key] = row
    return records


def snapshot(ts, py):
    for checkout, pin, paths in ((ts, PINS["TS"], ["packages/client/src", "packages/client/package.json"]),
                                 (py, PINS["PYTHON"], ["src/polymarket"])):
        if subprocess.check_output(["git", "-C", checkout, "rev-parse", "HEAD"], text=True).strip() != pin:
            raise SystemExit(f"Use upstream revision {pin}")
        subprocess.run(["git", "-C", checkout, "diff", "--quiet", "HEAD", "--", *paths], check=True)
    ts_rows = json.loads(subprocess.check_output(
        ["node", ROOT / "scripts/client-methods.mjs", ts, "--origins"], text=True))
    params = runpy.run_path(str(ROOT / "scripts/parameters"))
    py_rows = defaultdict(list)
    params["snapshot"](py, params["inventory"](), origins=py_rows)
    records = {}
    for key, row in matrix().items():
        targets = ts_rows.pop(key, [])
        # Shared action names belong to the client factory, never to a
        # session method which happens to have the same spelling.
        if row.get("group") and not row["group"].endswith("-session") and row["typescript"]:
            targets.extend(ts_rows.pop("./actions/" + row["typescript"], []))
        records[key] = {"typescript": targets, "python": py_rows.pop(key, [])}
    if ts_rows or py_rows:
        raise SystemExit(f"Unmapped upstream locations {sorted(ts_rows.keys() | py_rows.keys())}")
    validate(records)
    return records


def validate(records):
    aliases = matrix()
    exports = json.loads((ROOT / "docs/typescript-exports.json").read_text())
    parameters = json.loads((ROOT / "docs/python-parameters.json").read_text())
    if aliases.keys() != records.keys():
        raise SystemExit("Missing or unexpected source locations")
    package_entries = set()
    for key, row in aliases.items():
        item = records[key]
        for lang, pattern in (("typescript", r"packages/client/src/[A-Za-z0-9_./-]+\.ts"),
                              ("python", r"src/polymarket/[A-Za-z0-9_./-]+\.py")):
            if bool(item[lang]) != bool(row.get(lang)):
                raise SystemExit(f"Missing or unexpected {lang} source for {key}")
            sites = {(d["surface"], d["path"], d["line"]) for d in item[lang]}
            if len(sites) != len(item[lang]):
                raise SystemExit(f"Duplicate {lang} location for {key}")
            for decl in item[lang]:
                if (not re.fullmatch(pattern, decl["path"]) or ".." in Path(decl["path"]).parts
                        or type(decl["line"]) is not int or decl["line"] < 1
                        or (lang == "python" and type(decl["async"]) is not bool)
                        or decl["annotations"] != sorted(set(decl["annotations"]))
                        or set(decl["annotations"]) - {"deprecated", "experimental"}):
                    raise SystemExit(f"Invalid location for {key}")
        owners = {x["surface"] for x in item["python"]}
        if owners != {cls for classes in parameters.get(key, {}).values() for cls in classes}:
            raise SystemExit(f"Python client mismatch for {key}")
        methods = {decl["surface"] for decl in item["typescript"]} & set(METHODS)
        if bool(methods) != bool(row.get("group") and row["typescript"]):
            raise SystemExit(f"TypeScript client mismatch for {key}")
        group = row.get("group", "")
        for decl in item["typescript"]:
            owner = decl["surface"]
            if owner in METHODS:
                expected = {"perps-session": {"PerpsSession"}, "rfq-session": {"RfqWebSocketSession"}}
                if owner not in expected.get(group, set(METHODS[:2])):
                    raise SystemExit(f"Unexpected TypeScript receiver for {key}")
                continue
            if owner != row.get("surface", "./actions") or group.endswith("-session"):
                raise SystemExit(f"Unexpected TypeScript entry point for {key}")
            name = row["typescript"]
            tags = [tag for tag in ("deprecated", "experimental") if name in exports[owner].get(tag, "").split()]
            if decl["annotations"] != tags or (owner, name) in package_entries:
                raise SystemExit(f"Stale or duplicate export annotations for {key}")
            package_entries.add((owner, name))
    expected = {(owner, name) for owner, group in exports.items() for name in group.get("functions", "").split()}
    if package_entries != expected:
        raise SystemExit(f"Missing or unexpected TypeScript locations {sorted(package_entries ^ expected)}")


def load():
    records = json.loads(INDEX.read_text())
    validate(records)
    return records


def links(records):
    for name, item in records.items():
        result = {}
        for lang, repo, pin in (("typescript", "ts-sdk", PINS["TS"]), ("python", "py-sdk", PINS["PYTHON"])):
            base = f"https://github.com/Polymarket/{repo}/blob/{pin}/"
            result[lang] = [dict(decl, url=base + decl["path"] + "#L" + str(decl["line"]))
                            for decl in item[lang]]
        yield name, result


def check(ts, py):
    if snapshot(ts, py) != load():
        raise SystemExit("Client and session declarations changed. Review docs/operation-origins.json.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 scripts/origins.py TS PYTHON")
    entries = snapshot(Path(sys.argv[1]), Path(sys.argv[2]))
    print("{")
    print(",\n".join("  " + json.dumps(k) + ": " + json.dumps(entries[k]) for k in sorted(entries)))
    print("}")
