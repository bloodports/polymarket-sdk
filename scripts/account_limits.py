"""High-level Python account methods, isolated from the network and signing keys."""
import asyncio
import json
from pathlib import Path

from clob_replay import replay


def rate(value):
    return format(value.normalize(), "f")


def project_balance(result):
    fields = [str(result.balance)]
    fields.extend(f"{spender.lower()}={units}" for spender, units in result.allowances.items())
    return " ".join(fields)


def project_rates(result):
    return f"{rate(result.maker)} {rate(result.taker)}"


async def main():
    for row in json.loads(Path("fixtures/account_limits.json").read_text()):
        project = project_balance if row["operation"] == "get_balance_allowance" else project_rates
        print(row["operation"], await replay(row, {"response": None}, True, project=project))


asyncio.run(main())
