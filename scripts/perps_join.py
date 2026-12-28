"""Join the same two public payloads through Python's asynchronous client."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import UnexpectedResponseError


def amount(value):
    return None if value is None else format(value, "f")


async def verify(row):
    calls = []

    async def get_json(path, *, params):
        calls.append(path)
        assert not any(v is not None for v in params.values())
        return row["tickers" if path.endswith("tickers") else "stats"]

    client = SimpleNamespace(_ctx=SimpleNamespace(perps=SimpleNamespace(get_json=get_json)))
    try:
        results = await AsyncPublicClient.fetch_perps_tickers(client)
    except UnexpectedResponseError:
        actual = None
    else:
        actual = [[str(t.instrument_id), t.symbol, amount(t.open_price), amount(t.volume_24h)] for t in results]
    assert actual == row["expected"], (row["name"], actual)
    assert sorted(calls) == ["/v1/info/statistics", "/v1/info/tickers"]


async def main():
    cases = json.loads(Path("fixtures/perps_join.json").read_text())
    for row in cases:
        await verify(row)
    print(len(cases), "Python ticker joins")


if __name__ == "__main__":
    asyncio.run(main())
