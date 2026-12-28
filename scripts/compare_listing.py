"""Pass actual official cursor bytes into the corresponding Blood walk.

Keep the original URL comparison output intact. Only synthetic fixture state
is read or written. Run with the same Python environment as scripts/compare.
"""
import json
from pathlib import Path
import subprocess
import sys

from cursor_bridge import parse_checkpoint


def capture(suite, language, command, names):
    output, tokens = [], []
    for line in subprocess.check_output([*command, "--checkpoints"], text=True).splitlines():
        if line.startswith("checkpoint "):
            tokens.append(parse_checkpoint(line))
        else:
            output.append(line)
    assert [op for op, _ in tokens] == names, (suite, language, names)
    Path(f"build/{language}-{suite}.txt").write_text("\n".join(output) + "\n")
    return [value for _, value in tokens]


def prepare(suite, upstream):
    expected = {
        "gamma_queries": 17, "data_queries": 11, "portfolio_queries": 6,
        "account_queries": 9, "reward_queries": 11,
    }[suite]
    rows = json.loads(Path(f"fixtures/{suite}.json").read_text())
    names = [row["operation"] for row in rows if row.get("resume")]
    assert len(names) == expected
    ts = capture(suite, "ts", ["node", f"scripts/{suite}.mjs", upstream], names)
    py = capture(suite, "py", [sys.executable, "-B", f"scripts/{suite}.py"], names)
    pairs = [{"ts": a, "py": b} for a, b in zip(ts, py, strict=True)]
    Path(f"build/{suite}-cursors.json").write_text(json.dumps(pairs))
    print(f"{2 * len(pairs)} official continuations for {suite}")


if __name__ == "__main__":
    prepare(sys.argv[2], sys.argv[1])
