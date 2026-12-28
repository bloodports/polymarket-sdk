"""Replay the private session iterator and verify idempotent close without credentials."""
import asyncio
from calendar import timegm
import json
from pathlib import Path

from polymarket._internal.perps_session import PerpsSession
from polymarket.errors import RequestRejectedError, TransportError, UnexpectedResponseError
from polymarket.models.perps.builders import PerpsBuilderAttribution
from perps_oracle import BASE, CREDENTIALS

CHANNELS = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]
STOP = {"ch": "tpsl::999", "sq": 7, "ts": 10, "ets": 0, "data": {"oid": 88, "st": "armed"}}


class Connection:
    def __init__(self, row):
        self.row = row
        self.sends = self.opened = self.closes = 0

    async def connect(self, *, url, on_message, **kwargs):
        assert url == "wss://fixture.invalid"
        self.opened += 1
        self.emit = on_message

    async def close(self):
        if self.opened:
            self.closes += 1

    async def send(self, frame):
        self.sends += 1
        idx = self.sends
        if idx == 1:
            args = {"proxy": CREDENTIALS.proxy, "secret": CREDENTIALS.secret}
            assert frame == {"id": 1, "req": "post", "op": {"type": "auth", "args": args}}
            self.emit({"id": 1, "data": self.row.get("auth", {"status": "ok", "pod": "unit"})})
        elif idx == 2:
            assert frame == {"id": 2, "req": "sub", "chs": CHANNELS}
            for item in self.row.get("frames", []):
                self.emit(item)
            self.emit(STOP)
            self.emit({"id": 2, "data": self.row.get("sub", [{"status": "ok"}])})
        else:
            assert frame == {"id": 3, "req": "sub", "chs": ["builderFills"]}
            self.emit({"id": 3, "data": self.row["receipts"]})
        return True


async def run(row):
    builder = None
    if "builder" in row:
        b = row["builder"]
        builder = PerpsBuilderAttribution(address=b["builderAddress"], fee_rate=b["feeRate"])
    s = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid",
                     builder_attribution=builder, include_builder_fills="receipts" in row)
    conn = s._connection = Connection(row)
    try:
        if not row.get("before"):
            await s.open()
        assert not s.closed
        op = row["operation"]
        if op == "connect":
            events = []
            while True:
                e = await asyncio.wait_for(anext(s), timeout=1)
                if e.channel == STOP["ch"]:
                    break
                if e.type == "resync":
                    prev = "-" if e.previous_sequence is None else e.previous_sequence
                    events.append(f"{e.reason}/{prev}/{e.sequence}")
                else:
                    events.append(f"{e.type}/{e.sequence}")
            outcome = ",".join(events) or "ready"
        elif op == "credentials":
            await s.close()
            assert s.credentials.secret == CREDENTIALS.secret
            outcome = f"{s.credentials.proxy} {timegm(s.credentials.expires_at.utctimetuple()) * 1000}"
        elif op == "builder_attribution":
            terms = s.builder_attribution
            outcome = f"{terms.address} {terms.fee_rate}" if terms else "none"
        else:
            await s.close()
            await s.close()
            outcome = f"false {s.closed}".lower() if op == "closed" else "closed"
    except RequestRejectedError as exc:
        assert exc.status == 200
        outcome = "rejected"
    except (TransportError, UnexpectedResponseError) as exc:
        assert "unexpected response" in str(exc)
        outcome = "schema"
    finally:
        await s.close()
        assert s.closed and conn.closes == conn.opened
    return f"{outcome} {conn.sends} {conn.closes}"


async def main():
    for row in json.loads(Path("fixtures/session_lifecycle.json").read_text()):
        print(row["operation"], await run(row))


asyncio.run(main())
