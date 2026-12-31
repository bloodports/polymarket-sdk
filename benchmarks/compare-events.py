#!/usr/bin/env python3
"""Verify ordered public CLOB events against two local SDKs and the original market frames."""

import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = HERE / "market-events"
TS = "4e6c363532876956054865efe5648f4b5e4e2f93"
PY = "8d7f6a75524375a5fcbf08cea9d137c0d262021a"
SCENARIO = runpy.run_path(str(HERE / "verify-books.py"))["scenario"]
GIT = runpy.run_path(str(HERE / "compare-market.py"))
KINDS = ("book", "price_change", "last_trade_price", "tick_size_change", "best_bid_ask", "new_market", "market_resolved")
SEED = 20261229


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pinned(path, revision, paths):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip()
    require(head == revision, f"Expected revision {revision} in {path}")
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *paths], cwd=path, check=True)


def events(frames):
    for i, text in enumerate(frames):
        if text == "PONG":
            continue
        obj = json.loads(text)
        rows = obj if isinstance(obj, list) else [obj]
        require(rows, f"Empty event array at frame {i}")
        for e in rows:
            require(isinstance(e, dict) and e.get("event_type") in KINDS,
                    f"Expected a public CLOB market event at frame {i}")
            yield i, e


def wire_metadata(record):
    """Compare the optional publisher cursor and 40-digit legacy hash to the source."""
    epoch = record.get("epoch")
    seq = str(record.get("seq"))
    cursor = [None, None]
    if isinstance(epoch, str) and epoch and re.fullmatch(r"[0-9]+", seq):
        n = seq.lstrip("0") or "0"
        if len(n) <= 16 and int(n) <= 2**53 - 1:
            cursor = [epoch, n]
    digest = record.get("hash")
    valid = isinstance(digest, str) and re.fullmatch("[0-9a-f]{40}", digest)
    return [*cursor, digest if valid else None]


def decimals(record, *keys):
    # Optional CLOB decimal strings use an empty string to mean missing.
    return [None if record.get(k) == "" else record.get(k) for k in keys]


def check_depth(row, event, index, counts):
    """Check the source quantities too. Two parsers could make the same mistake."""
    problem = f"Wire depth differs at frame {index}"
    if event["event_type"] == "book":
        risk = str(event["neg_risk"]).lower() if event.get("neg_risk") is not None else None
        expected = [event["asset_id"], *wire_metadata(event),
                    *decimals(event, "tick_size", "min_order_size", "last_trade_price"), risk]
        require(row[5:13] == expected, problem)
        at = 13
        for side in ("bids", "asks"):
            levels = event[side]
            require(row[at:at+1] == [str(len(levels))], problem)
            at += 1
            for level in levels:
                require(row[at:at+2] == [level["price"], level["size"]], problem)
                at += 2
            counts["levels"] += len(levels)
        require(len(row) == at, problem)
    elif event["event_type"] == "price_change":
        changes = event["price_changes"]
        require(len(row) == 5 + 9 * len(changes), problem)
        for n, c in enumerate(changes):
            at = 5 + 9*n
            # All three SDKs normalize the two recognized sides.
            require(isinstance(c["side"], str), problem)
            side = c["side"].upper()
            require(side in ("BUY", "SELL"), problem)
            expected = [c["asset_id"], side, c["price"], c["size"], *wire_metadata(c),
                        *decimals(c, "best_bid", "best_ask")]
            require(row[at:at+9] == expected, problem)
        counts["changes"] += len(changes)


def compare(frames, streams):
    """Demand one matching row per event, including every sibling, in input order."""
    require(set(streams) == {"blood", "typescript", "python"}, "Missing SDK")
    counts = Counter(frames=len(frames), heartbeats=frames.count("PONG"), events=0, levels=0, changes=0)
    kinds = Counter()
    digest = sha256()
    readers = {key: iter(value) for key, value in streams.items()}
    for index, event in events(frames):
        kind = event["event_type"]
        fields = ["condition_id" if kind == "new_market" else "market", "timestamp"]
        header = [str(index), kind, event.get("market"),
                  *[str(event[k]) if event.get(k) is not None else None for k in fields]]
        rows = {}
        for name, source in readers.items():
            line = next(source, None)
            require(line, f"Missing {name} event at frame {index}")
            row = json.loads(line)
            require(isinstance(row, list) and row[:5] == header,
                    f"Unexpected {name} event header at frame {index}")
            rows[name] = row
        actual = rows["blood"]
        for name in ("typescript", "python"):
            other = rows[name]
            require(len(actual) == len(other), f"Different {name} field count at frame {index}")
            if actual != other:
                pos = next(j for j, (x, y) in enumerate(zip(actual, other)) if x != y)
                raise ValueError(f"Blood and {name} disagree at frame {index}, {kind}, field {pos}")
        check_depth(actual, event, index, counts)
        digest.update(json.dumps(actual, separators=(",", ":")).encode() + b"\n")
        kinds[kind] += 1
        counts["events"] += 1
    require(counts["events"], "No market events")
    for name, source in readers.items():
        require(next(source, None) is None, f"Extra {name} events")
    return dict(counts=counts, event_types=kinds, projection_sha256=digest.hexdigest())


# Inspired by Polymarket/ts-sdk packages/bindings/src/subscriptions/clob.test.ts.
# See THIRD_PARTY_NOTICES. Each vector carries the same metadata on a book and
# an edit. An unrelated top-level 'sequence' must never become a book cursor.
def boundary_cases():
    digest = "a7" * 20
    none = (None, None, None)
    vectors = [
        ("no cursor", {}, none, None),
        ("snapshot zero", dict(epoch="p", seq=0), ("p", "0", None), None),
        ("omitted counter", dict(epoch="p"), none, None),
        ("empty epoch", dict(epoch="", seq=1), none, None),
        ("negative", dict(epoch="p", seq=-1), none, None),
        ("fractional", dict(epoch="p", seq="0.5"), none, None),
        ("non-decimal", dict(epoch="p", seq="1e2"), none, None),
        ("leading zeros", dict(epoch="p", seq="007", hash=digest), ("p", "7", digest), None),
        ("max integer", dict(epoch="p", seq=2**53-1), ("p", "9007199254740991", None), None),
        ("next integer", dict(epoch="p", seq=2**53), none, ("p", "9007199254740992", None)),
        ("wide string", dict(epoch="p", seq="18446744073709551615"), none, ("p", "18446744073709551615", None)),
        ("empty hash", dict(hash=""), none, None),
        ("non-text hash", dict(hash=7), none, None),
        ("short hash", dict(hash="old"), none, (None, None, "old")),
        ("uppercase hash", dict(hash="A"*40), none, (None, None, "A"*40)),
        ("legacy hash without epoch", dict(hash=digest, seq="19"), (None, None, digest), None),
    ]
    frames = []
    expected = {name: [] for name in ("blood", "typescript", "python")}
    differences = []
    condition, timestamp = "0x" + "07"*32, "1780000000000"
    base = dict(market=condition, timestamp=timestamp, sequence=300)
    amount = "9007199254740993.2500"
    price = "0.2500000000000000001"
    for i, (label, metadata, common, python) in enumerate(vectors):
        book = dict(base, event_type="book", asset_id="1", bids=[dict(price=price, size=amount)],
                    asks=[], neg_risk=True, last_trade_price="", **metadata)
        change = dict(asset_id="1", side="buy", price=price, size="0.00", best_bid="", best_ask="", **metadata)
        edit = dict(base, event_type="price_change", price_changes=[change])
        frames.append(json.dumps([book, edit], separators=(",", ":")))
        if python:
            differences.append(dict(frame=i, field="seq" if python[0] else "hash", case=label))
        for sdk, rows in expected.items():
            fields = python if sdk == "python" and python else common
            rows.append([str(i), "book", condition, condition, timestamp, "1", *fields, None,
                         None, None, "true", "1", price, amount, "0"])
            rows.append([str(i), "price_change", condition, condition, timestamp, "1",
                         "BUY", price, "0.00", *fields, None, None])
    return frames, expected, differences


def compare_boundaries(frames, streams):
    """Use exact SDK-specific projections only for the fixed synthetic boundary corpus."""
    originals, expected, differences = boundary_cases()
    require(frames == originals and streams.keys() == expected.keys(), "Invalid boundary inputs")
    projections = {}
    for name, source in streams.items():
        rows = [json.loads(line) for line in source]
        require(len(rows) == len(expected[name]), f"Wrong {name} boundary event count")
        for i, (got, want) in enumerate(zip(rows, expected[name])):
            require(got == want, f"Unexpected {name} boundary result at frame {i//2}, event {i%2}")
        projections[name] = sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
    return dict(frames=len(frames), events=len(expected["blood"]),
                differing_python_frames=differences, projection_sha256=projections)


def build(tmp, sdk):
    GIT["READERS"]["export"](ROOT, sdk, tmp, ("sdk",))
    (tmp / "measure").mkdir()
    for src, dest in [("workspace.blood.in", "workspace.blood"), ("package.lock", "package.lock"),
                      ("package.blood.in", "measure/package.blood"),
                      ("market-events/project.blood.in", "measure/main.blood")]:
        (tmp / dest).write_bytes((HERE / src).read_bytes())
    for args in (["check"], ["lint"], ["build", "measure.main", "-o", "project"]):
        subprocess.run(["blood", "--frozen", *args], cwd=tmp, stdout=subprocess.DEVNULL, check=True)


def replay(tmp, ts, py, frames, check=compare):
    # Validate the input before passing it to any decoder. Keep projections temporary.
    require(sum(1 for _ in events(frames)) > 0, "No market events")
    raw = "\n".join(frames).encode()
    (tmp / "frames.ndjson").write_bytes(raw)
    commands = {
        "blood": ["./project"],
        "typescript": ["node", PROJECT / "project.mjs", ts],
        "python": [py / ".venv/bin/python", "-I", "-B", PROJECT / "project.py", py],
    }
    with ExitStack() as stack:
        sources = {}
        for name, command in commands.items():
            path = tmp / f"{name}.out"
            with path.open("wb") as output:
                subprocess.run(command, cwd=tmp, stdout=output, check=True)
            sources[name] = stack.enter_context(path.open(encoding="utf-8"))
        result = check(frames, sources)
    return dict(input_sha256=sha256(raw).hexdigest(), **result)


def fixtures():
    data = json.loads((ROOT / "fixtures/clob_stream.json").read_bytes())
    rows = [data[i]["frame"] for i in (0, 2, 3, 4, 5, 6, 7)]
    require(tuple(e["event_type"] for e in rows) == KINDS, "The market fixtures changed")
    return [json.dumps(e, separators=(",", ":")) for e in rows]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--upstreams", nargs=2, required=True, type=Path, metavar=("TS", "PYTHON"))
    cli.add_argument("--sdk", default="HEAD", help="local SDK Git revision (default HEAD)")
    cli.add_argument("--tape", type=Path, help="also verify a local public market tape, one text frame per line")
    args = cli.parse_args()
    ts, py = [p.resolve() for p in args.upstreams]
    pinned(ts, TS, ["packages/bindings/src", "packages/types/src", "packages/client/src"])
    pinned(py, PY, ["src/polymarket"])
    sdk = GIT["commit"](args.sdk)
    compiler = subprocess.check_output(["blood", "--version"], text=True).strip()
    require(compiler.startswith("blood 0.0.28 "), "Use pinned Blood 0.0.28")
    with tempfile.TemporaryDirectory(prefix="market-events-") as path:
        tmp = Path(path)
        build(tmp, sdk)
        examples = replay(tmp, ts, py, fixtures())
        boundaries = replay(tmp, ts, py, boundary_cases()[0], compare_boundaries)
        counts = SCENARIO(tmp, SEED, 64)
        mixed = replay(tmp, ts, py, (tmp / "frames.ndjson").read_text().splitlines())
        for key in ("frames", "events", "heartbeats"):
            require(mixed["counts"][key] == counts[key], f"Simulated {key} count differs")
        tools = [
            "compare-events.py", "market-events/project.blood.in", "market-events/project.mjs",
            "market-events/project.py", "verify-books.py", "package.blood.in", "workspace.blood.in", "package.lock",
        ]
        hashes = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in tools}
        result = dict(sdk=sdk, typescript=TS, python=PY, compiler=compiler, workload_sha256=hashes,
                      fixtures=examples, boundaries=boundaries, seed=SEED, synthetic=mixed)
        if args.tape:
            result["recorded"] = replay(tmp, ts, py, args.tape.read_text(encoding="utf-8").removesuffix("\n").split("\n"))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError) as e:
        raise SystemExit(f"Event comparison failed: {e}") from None
