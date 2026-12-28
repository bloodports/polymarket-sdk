"""Resolve Python record fields through declarations shared with scripts/fields."""
import csv
import json
from pathlib import Path
import runpy
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "docs" / "python-models.json"
ALIASES = ROOT / "docs" / "python-fields.json"
CONSTANTS = {
    ("PerpsBuilderEarningsPage", "limit_reached"): ("#false", "bool"),
    ("PerpsBuilderEarningsPage", "total_count"): ("#none", "Option<u64>"),
    ("PerpsChaseAccepted", "status"): ("#ok", "str"),
    ("PerpsTwapAccepted", "status"): ("#ok", "str"),
}


def snapshot(upstream, record):
    if record and not upstream:
        raise SystemExit("--record needs --upstream <py-sdk>")
    if upstream:
        pin = runpy.run_path(str(ROOT / "scripts" / "parity"))["PYTHON"]
        actual = subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip()
        if pin != actual:
            raise SystemExit(f"Python reference must be at {pin}")
        subprocess.run(["git", "-C", upstream, "diff", "--quiet", "HEAD", "--", "src/polymarket"], check=True)
        data = json.loads(subprocess.check_output([
            upstream / ".venv/bin/python", "-B", ROOT / "scripts/python_models.py", upstream,
        ], text=True))
        if record:
            SNAPSHOT.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
        if data != json.loads(SNAPSHOT.read_text()):
            raise SystemExit("Python model fields changed. Review before recording.")
    return json.loads(SNAPSHOT.read_text())


def target(models, root, source, field, binding):
    """Plain paths start at the principal type. ^ changes root and @ names a call."""
    if binding.startswith("#"):
        if (source, field) not in CONSTANTS or CONSTANTS[source, field][0] != binding:
            raise SystemExit(f"Unexpected constant on {source}.{field}")
        return {"blood": binding[1:], "type": CONSTANTS[source, field][1], "form": "constant"}
    form = "field"
    if binding.startswith("@"):
        root, _, binding = binding.partition(":")
        form = "service" if root == "@service" else "call"
    elif binding.startswith("^"):
        root, _, binding = binding[1:].partition(".")
    elif root.startswith("@"):
        form = "call"
    path, model = [root], root
    for part in binding.split("."):
        if part not in models.get(model, {}):
            raise SystemExit(f"{source}.{field} has no public target {model}.{part}")
        kind = models[model][part]
        path.append(part)
        model = kind
        while model.endswith(">") and model.partition("<")[0] in ("Option", "Vec"):
            model = model.partition("<")[2][:-1]
    return {"blood": ".".join(path), "type": kind, "form": form}


def resolve(models, data, roots, aliases):
    rows = []
    used = set()
    for name, entry in sorted(data.items()):
        if name not in roots:
            raise SystemExit(f"Unknown Python export {name}")
        root = roots[name]
        if root not in models and "@" + root in models:
            root = "@" + root
        fields = entry["fields"]
        if not fields or sorted(set(fields)) != fields:
            raise SystemExit(f"Invalid fields on {name}")
        for field in fields:
            binding = aliases.get(name, {}).get(field, field)
            if field in aliases.get(name, {}):
                used.add((name, field))
            paths = [target(models, root, name, field, item) for item in binding.split(",")]
            rows.append({"model": name, "kind": entry["kind"], "source": field, "targets": paths})
    defined = {(n, f) for n, items in aliases.items() for f in items}
    if used != defined:
        raise SystemExit(f"Stale Python model aliases: {sorted(defined - used)}")
    return rows


def main(args, models):
    data = snapshot(args.upstream, args.record)
    with (ROOT / "docs/python-exports.csv").open() as stream:
        roots = {r["name"]: r["blood"].split()[0] for r in csv.DictReader(stream) if r["blood"]}
    rows = resolve(models, data, roots, json.loads(ALIASES.read_text()))
    if args.operation:
        rows = [r for r in rows if r["model"] == args.operation and
                (args.path in r["source"] or any(args.path in t["blood"] for t in r["targets"]))]
        if not rows:
            raise SystemExit("No mapped field matches that Python model and path.")
    if args.json:
        print(json.dumps(rows, indent=2))
    elif args.operation:
        for row in rows:
            dest = ", ".join("{blood} ({type}, {form})".format(**t) for t in row["targets"])
            print("{model}.{source} -> ".format(**row) + dest)
    else:
        print(f"{len(rows)} mapped fields and properties across {len(data)} Python records")
