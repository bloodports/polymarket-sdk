"""Select the named, populated ledger fixtures shared with discover.session_pages."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ledger_samples(rows=None):
    with (ROOT / "docs/frame-models.csv").open(newline="") as source:
        required = {entry["example"]: entry["operation"].split("/", 1)[1]
                    for entry in csv.DictReader(source) if entry["operation"].startswith("perps-session/")}
    if rows is None:
        rows = json.loads((ROOT / "fixtures/session_pages.json").read_text())
    samples = {}
    for row in rows:
        if "frame" not in row:
            continue
        mode = row["frame"]
        if mode in samples:
            raise ValueError(f"Duplicate ledger frame fixture for {mode}")
        if mode not in required or row["operation"] != required[mode]:
            raise ValueError(f"Unexpected ledger frame fixture for {mode}")
        if row["expected"] in ("invalid", "pagination") or not row["expected"].strip("|-"):
            raise ValueError(f"Expected populated ledger frame fixture for {mode}")
        samples[mode] = row
    missing = required.keys() - samples.keys()
    if missing:
        raise ValueError(f"Missing ledger frame fixtures for {sorted(missing)}")
    return {name: samples[name] for name in required}
