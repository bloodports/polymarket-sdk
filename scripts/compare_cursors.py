"""Cross-resume official page chains through native Blood cursor import/export.

Each oracle still verifies every requested path, query and projected result.
Run from scripts/compare with the same pinned upstream modules and test data.
"""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def state(raw):
    return json.loads(base64.b64decode(raw, validate=True))


def equivalent_state(raw):
    # Both oracles filter against sets. Python sorts before saving, JS keeps
    # insertion order. Retain every member (including duplicate counts) here.
    obj = state(raw)
    for field in ("seenTradeIds", "seen_trade_ids", "seenKeys", "seen_keys"):
        if field in obj:
            obj[field] = sorted(obj[field])
    return obj


def invoke(command, source=None):
    lines = subprocess.check_output(
        [*command, "--checkpoints", *([source] if source else [])], text=True,
    ).splitlines()
    checkpoints, output = [], []
    for line in lines:
        if line.startswith("checkpoint "):
            _, op, raw = line.split()
            checkpoints.append((op, raw))
        else:
            output.append(line)
    return checkpoints, output


def compare(suite, directory):
    engines = {
        "ts": ["node", f"scripts/{suite}.mjs", sys.argv[1]],
        "py": [sys.executable, "-B", f"scripts/{suite}.py"],
    }
    recorded = {language: invoke(cmd) for language, cmd in engines.items()}
    assert recorded["ts"][1] == recorded["py"][1]
    result = []
    for origin, target in [("ts", "py"), ("py", "ts")]:
        outgoing = []
        local, _ = recorded[origin]
        remote, baseline = recorded[target]
        for (op, raw), (expected, other) in zip(local, remote, strict=True):
            assert op == expected
            pair = subprocess.check_output(["build/cursors", origin, raw], text=True).split()
            output = dict(zip(("ts", "py"), pair, strict=True))
            assert state(output[origin]) == state(raw), (suite, op, origin)
            assert equivalent_state(output[target]) == equivalent_state(other), (suite, op, target)
            outgoing.append((op, output[target]))
            result.append(op)
        path = directory / f"{suite}-{target}.json"
        path.write_text(json.dumps(outgoing))
        assert invoke(engines[target], path) == ([], baseline), (suite, target)
    return result


with tempfile.TemporaryDirectory() as tmp:
    cases = compare("perps_info", Path(tmp)) + compare("session_pages", Path(tmp))
    assert len(cases) == 40 and len(set(cases)) == 10, cases
    print(f"{len(cases)} cross-language resumes over {len(set(cases))} perpetuals paginators")
