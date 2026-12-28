"""Cross-resume official page chains through native Blood cursor import/export.

Each oracle still verifies every requested path, query and projected result.
Run from scripts/compare with the same pinned upstream modules and test data.
"""
import base64
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit

from cursor_bridge import parse_checkpoint


# Expected continuations in each direction. A new case for one pager must
# never hide lost coverage of another with the same aggregate count.
EXPECTED = {
    "listPerpsCandles": 1, "listPerpsFundingHistory": 1, "listPerpsTrades": 3,
    "listDeposits": 3, "listWithdrawals": 3, "listFundingPayments": 3,
    "listEquityHistory": 1, "listPnlHistory": 1, "listNotifications": 1,
    "listInternalTransfers": 10, "listFills": 2, "listBuilderEarnings": 2,
}
OPAQUE = {"listFills", "listBuilderEarnings"}


def service_keys():
    # Blood's native session walk verifies these exact request targets.
    for case in json.loads(Path("fixtures/session_pages.json").read_text()):
        op = case["operation"]
        if op in OPAQUE:
            for request in case["requests"][1:]:
                key, = parse_qs(urlsplit(request["target"]).query)["cursor"]
                yield op, key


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
            checkpoints.append(parse_checkpoint(line))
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
            if op in OPAQUE:
                # Never normalize, decode or wrap a key owned by the service.
                assert raw == other, (suite, op, origin)
                outgoing.append((op, raw))
                result.append((origin, op))
                continue
            pair = subprocess.check_output(["build/cursors", origin, raw], text=True).split()
            output = dict(zip(("ts", "py"), pair, strict=True))
            assert state(output[origin]) == state(raw), (suite, op, origin)
            assert equivalent_state(output[target]) == equivalent_state(other), (suite, op, target)
            outgoing.append((op, output[target]))
            result.append((origin, op))
        if suite == "session_pages":
            assert [(op, key) for op, key in outgoing if op in OPAQUE] == list(service_keys())
        path = directory / f"{suite}-{target}.json"
        path.write_text(json.dumps(outgoing))
        assert invoke(engines[target], path) == ([], baseline), (suite, target)
    return result


with tempfile.TemporaryDirectory() as tmp:
    cases = compare("perps_info", Path(tmp)) + compare("session_pages", Path(tmp))
    for side in ("ts", "py"):
        totals = Counter(op for origin, op in cases if origin == side)
        if totals != EXPECTED:
            raise AssertionError(f"Unexpected continuation counts for {side}: {totals}")
    keys = sum(1 for _, op in cases if op in OPAQUE)
    print(f"{len(cases)} cross-language resumes over {len(EXPECTED)} perpetuals paginators "
          f"({len(cases) - keys} converted, {keys} opaque)")
