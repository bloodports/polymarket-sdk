"""Cross-check reward actions through the Python unified client."""
import asyncio
import json
from pathlib import Path

from clob_replay import replay


async def main():
    public = json.loads(Path("fixtures/depth.json").read_text())["entries"]
    account = json.loads(Path("fixtures/account.json").read_text())
    for row in json.loads(Path("fixtures/reward_queries.json").read_text()):
        sample = next(r for r in public + account if r["operation"] == row["operation"])
        print(row["operation"], await replay(row, sample, sample in account))


asyncio.run(main())
