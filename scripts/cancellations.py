"""Exercise cancellation and heartbeat commands over intercepted HTTP."""
import asyncio
import json
from pathlib import Path

from clob_replay import replay


async def main():
    samples = json.loads(Path("fixtures/account.json").read_text())
    for row in json.loads(Path("fixtures/cancellations.json").read_text()):
        if "repeat" in row:
            row["params"]["orderIds"] *= row["repeat"]
        sample = next(r for r in samples if r["operation"] == row["operation"])
        print(row["operation"], await replay(row, sample, True))


asyncio.run(main())
