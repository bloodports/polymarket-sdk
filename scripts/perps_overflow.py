"""Queue overflow counts are exposed on Python's bounded session iterator."""
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from perps_oracle import perps_session, session


class Connection:
    def __init__(self, events):
        self.events = events

    async def connect(self, *, on_message, **kwargs):
        self.emit = on_message

    async def close(self):
        pass

    async def send(self, frame):
        if frame["req"] == "sub":
            for message in self.events:
                self.emit(message)
        self.emit({"id": frame["id"], "data": {"status": "ok"}})
        return True


async def main():
    for row in json.loads(Path("fixtures/perps_overflow.json").read_text()):
        # Use a small bound to exercise the real eviction loop deterministically.
        with patch.object(perps_session, "_QUEUE_SIZE", row["capacity"]):
            s = session()
        s._connection = Connection(row["events"])
        async with s:
            await s.open()
            fields = [s.dropped_events]
            for _ in range(row["capacity"]):
                event = await asyncio.wait_for(anext(s), timeout=1)
                assert event.channel == "balances" and event.payload.asset == "USDC"
                fields.append(event.sequence)
            assert " ".join(map(str, fields)) == row["expected"], fields
            print("dropped_events", *fields)


asyncio.run(main())
