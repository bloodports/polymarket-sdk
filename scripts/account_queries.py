"""Exercise authenticated account reads over intercepted HTTP."""
import asyncio
import json
from pathlib import Path

from clob_replay import replay


async def main():
    samples = json.loads(Path("fixtures/account.json").read_text())
    for row in json.loads(Path("fixtures/account_queries.json").read_text()):
        sample = next(r for r in samples if r["operation"] == row["operation"])
        print(row["operation"], await replay(row, sample, True))


asyncio.run(main())
