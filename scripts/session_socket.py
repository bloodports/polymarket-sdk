"""In-memory PerpsSession transport at the wire boundary."""
import httpx
from polymarket._internal.perps_session import PerpsSession
from polymarket.clients._transport import AsyncTransport
from polymarket.models.perps.builders import PerpsBuilderAttribution
from perps_oracle import BASE, CREDENTIALS, offline_signer, snake

CHANNELS = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]


class Connection:
    def __init__(self, row, malformed, check):
        self.row, self.malformed, self.check = row, malformed, check
        self.closes = self.calls = self.reads = 0
        self.attempts = row.get("attempts", [row] if "wire" in row else [])
        self.hashes = []

    async def connect(self, *, url, on_message, **kwargs):
        assert url == "wss://fixture.invalid"
        self.emit = on_message

    async def close(self):
        self.closes += 1

    def fetch(self, request):
        self.reads += 1
        assert request.method == "GET"
        assert str(request.url) == BASE + "/v1/account/portfolio"
        return httpx.Response(200, json=self.row["portfolio"])

    async def send(self, frame):
        self.calls += 1
        idx = self.calls
        row = self.row
        if idx == 1:
            args = {"proxy": CREDENTIALS.proxy, "secret": CREDENTIALS.secret}
            assert frame == {"id": 1, "req": "post", "op": {"type": "auth", "args": args}}
            self.emit({"id": 1, "data": {"status": "ok"}})
        elif idx == 2:
            assert frame == {"id": 2, "req": "sub", "chs": CHANNELS}
            self.emit({"id": 2, "data": [{"status": "ok"}]})
        else:
            assert frame["id"] == idx and frame["req"] == "post"
            step = self.attempts[idx - 3]
            self.hash = self.check(frame, {"wire": step["wire"], "params": row["params"]})
            if step.get("hash"):
                assert self.hash == step["hash"]
            self.hashes.append(self.hash)
            for prior in row.get("prefix", []):
                self.emit(prior)
            if row.get("before"):
                self.emit(row["event"])
            self.emit({"id": idx, "data": {} if self.malformed else step["response"]})
            if "event" in row and not row.get("before"):
                self.emit(row["event"])
        return True


def unpack(item):
    return {snake(k): v for k, v in item.items()}


async def replay(row, dispatch, malformed=False):
    p = row["params"]
    builder = None
    if "builder" in row:
        p = row["builder"]
    if row["operation"] == "builder_attribution" or "builder" in row:
        builder = PerpsBuilderAttribution(address=p["builderAddress"], fee_rate=p["feeRate"])
    s = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid",
                     builder_attribution=builder)
    await s._api.close()
    with offline_signer() as check:
        conn = s._connection = Connection(row, malformed, check)
        async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(conn.fetch)) as client:
            s._api = AsyncTransport(base_url=BASE, client=client, header_resolver=s._resolve_auth_headers)
            try:
                await s.open()
                assert not s.closed
                result = await dispatch(s, conn, row)
                return result, getattr(conn, "hash", None)
            finally:
                await s.close()
                assert s.closed and conn.closes == 1
                assert conn.calls == 2 + len(conn.attempts)
                assert conn.reads == int("portfolio" in row)
