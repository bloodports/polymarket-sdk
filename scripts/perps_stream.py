"""Wire changes from Python's perps stream manager on the same watchlists."""
import asyncio
import json
from pathlib import Path

from polymarket._internal.streams.perps.market import PerpsMarketStreamManager
from polymarket._internal.ws.connection import ConnectResult
from polymarket.streams import _specs


def spec(step):
    topic, _, id_ = step.partition(":")
    cls = getattr(_specs, "Perps" + topic.title() + "Spec")
    extra = {"interval": "1m"} if topic == "candles" else {}
    return cls(instrument_id=int(id_) if id_ else None, **extra)


async def check(steps):
    trace = []

    class Local:
        is_open = False

        async def connect(self, **kw):
            reused = self.is_open
            self.is_open = True
            return ConnectResult(reused=reused)

        async def send(self, message):
            trace.append(message)
            return True

        async def close(self):
            self.is_open = False

    manager = PerpsMarketStreamManager(url="wss://perps.invalid")
    manager._connection = Local()
    live = []
    try:
        for step in steps:
            if step.startswith("-"):
                await live[int(step[1:])].close()
            else:
                live.append(await manager.subscribe(spec(step)))
            assert manager.is_open
    finally:
        await manager.close()
    assert not manager.is_open
    return json.dumps(trace, separators=(",", ":"))


async def main():
    for row in json.loads(Path("fixtures/perps_stream.json").read_text()):
        print(row["operation"], await check(row["steps"]))


asyncio.run(main())
