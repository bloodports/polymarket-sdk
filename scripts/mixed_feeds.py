"""Exercise the unified async client with an in-process WebSocket peer."""
import asyncio
from contextlib import ExitStack
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket._internal.ws.connection import ConnectResult
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import RequestRejectedError, UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.streams import _specs
from offline_http import mock_http
from price_stream import event_text

ADDRESS = "0x" + "0" * 39 + "1"
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")


def spec(params):
    classes = {
        "prices.crypto": "CryptoPrice", "prices.crypto.twap": "CryptoTwapPrice",
        "prices.equity": "EquityPrice", "prices.equity.twap": "EquityTwapPrice",
    }
    topic = params["topic"]
    kind = classes.get(topic, topic.title().replace(".", ""))
    args = {re.sub("([A-Z])", r"_\1", k).lower(): v for k, v in params.items() if k not in ("topic", "onSubscribed")}
    return getattr(_specs, kind + "Spec")(**args)


async def send(request):
    assert str(request.url) == "https://clob.polymarket.com/auth/api-keys"
    return httpx.Response(200, json={"apiKeys": [CREDS.key]}, request=request)


def wire_op(f):
    kind = f.get("operation", f.get("req", f.get("op")))
    change = {"subscribe": "+", "unsubscribe": "-", "sub": "+", "unsub": "-"}.get(kind, "=")
    keys = f.get("assets_ids") or f.get("markets") or f.get("chs") or [s["filter"]["symbol"] for s in f.get("subscriptions", [])]
    custom = "!" if f.get("custom_feature_enabled") else ""
    return change + ("auth" if kind == "auth" else ",".join(sorted(keys))) + custom


async def price_rejoin(c, row, live, opens, writes):
    anchor = await c.subscribe([spec(s) for s in row["subscriptions"]])
    first = await c.subscribe([spec(s) for s in row["second"]])
    socket, = live
    second = None
    try:
        socket.receive(row["frames"][0])
        events = aiter(first)
        assert (await anext(events)).seq == row["frames"][0]["seq"]
        if not row["overlap"]:
            await first.close()
        second = await c.subscribe([spec(s) for s in row["second"]])
        if row["overlap"]:
            await first.close()
        assert len(opens) == len(live) == 1
        trace = "/".join(writes)
        socket.receive(row["frames"][1])
        seen = []

        async def consume():
            async for event in second:
                seen.append(event_text(event))

        reader = asyncio.create_task(consume())
        for _ in range(10):
            await asyncio.sleep(0)
        await second.close()
        await reader
        assert len(seen) == (2 if row["overlap"] else 1)
        return f"{len(opens)} shared " + " | ".join([trace, *seen])
    finally:
        if second is not None:
            await second.close()
        await first.close()
        await anchor.close()


async def price_refusal(c, row, live, opens, writes):
    def group(*symbols):
        return spec({"topic": "prices.crypto", "provider": "pyth", "symbols": list(symbols)})

    original = await c.subscribe([group("btcusd")])
    try:
        try:
            newcomer = await c.subscribe([group("ethusd", "solusd")])
        except RequestRejectedError as error:
            assert row["fault"] == "subscribe" and error.code == row["code"]
            outcome = row["code"]
        else:
            assert row["fault"] == "unsubscribe"
            await newcomer.close()
            outcome = "reconnected"
        while len(writes) < (4 if row["fault"] == "subscribe" else 6):
            await asyncio.sleep(.005)
        socket, = live
        socket.receive(row["frames"][0])
        event = await anext(aiter(original))
        return f"{outcome} {len(opens)} {'/'.join(writes)} {event.payload.symbol.lower()}"
    finally:
        await original.close()


async def price_routing(c, row, live, opens, demand):
    def group(size, start):
        symbols = [f"asset{i}usd" if i else "btcusd" for i in range(start, start+size)]
        return spec({"topic": "prices.crypto", "provider": "pyth", "symbols": symbols})

    first = await c.subscribe([group(row["size"], 0)])
    socket, = live
    second = None
    try:
        socket.receive(row["frames"][0])
        await asyncio.sleep(0)
        extra = group(row["add"], row["size"]) if row["add"] else group(1, 0)
        second = await c.subscribe([extra])
        assert socket in live and len(opens) == len(live)
        return f"{len(opens)} sockets {len(demand)} keys"
    finally:
        if second is not None:
            await second.close()
        await first.close()


async def price_replay(c, row, live, opens, writes):
    first = await c.subscribe([spec(s) for s in row["subscriptions"]])
    socket, = live
    second = None
    try:
        for frame in row["frames"]:
            socket.receive(frame)
            await asyncio.sleep(0)
        second = await c.subscribe([spec(s) for s in row["second"]])
        assert len(opens) == len(live) == 1 and len(writes) == 2
        seen = []

        async def consume():
            async for event in second:
                seen.append(event)

        reader = asyncio.create_task(consume())
        for _ in range(10):
            await asyncio.sleep(0)
        await second.close()
        await reader
        event, = seen
        assert event.type == "subscribe"
        return event_text(event)
    finally:
        if second is not None:
            await second.close()
        await first.close()


async def churn(c, row, live, opens, writes):
    first = await c.subscribe([spec(s) for s in row["subscriptions"]])
    second = await c.subscribe([spec(s) for s in row["second"]])
    assert len(live) == len(opens) == 1
    socket = next(iter(live))
    counts = [0, 0]

    async def read(handle, index):
        async for event in handle:
            assert event
            counts[index] += 1

    async def flush():
        for _ in range(10):
            await asyncio.sleep(0)

    left = asyncio.create_task(read(first, 0))
    right = asyncio.create_task(read(second, 1))
    await flush()
    socket.receive(row["incoming"])
    await flush()
    await first.close()
    await left
    assert len(live) == 1 and socket in live
    previous = counts[1]
    socket.receive(row["after"])
    await flush()
    trace = "/".join(writes) or "none"
    await second.close()
    await right
    # The Python API resolves each price subscription on acceptance.
    acks = sum(s.get("onSubscribed", False) for s in row["subscriptions"] + row["second"])
    return f"{len(opens)} shared {trace} acks {acks} delivered {counts[0]} {previous} {counts[1] - previous}"


async def run(row):
    opens, writes = [], []
    injected = False
    live, demand, accepted = set(), set(), []

    class Local:
        def __init__(self, **kw):
            self.is_open = False

        async def connect(self, **kw):
            if kw["url"].startswith("wss://sports-api.polymarket.com"):
                demand.add("sports")
            self.receive = kw["on_message"]
            reused = self.is_open
            if not reused:
                opens.append(self)
            live.add(self)
            self.is_open = True
            return ConnectResult(reused=reused)

        async def send(self, f):
            nonlocal injected
            writes.append(wire_op(f))
            if f.get("operation") == "unsubscribe" and "markets" in f:
                demand.difference_update("u" + s for s in f["markets"])
                if not any(s.startswith("u") for s in demand):
                    demand.add("u*")
            if f.get("req") == "unsub" or f.get("operation") == "unsubscribe":
                return True
            auth = {"apiKey": CREDS.key, "secret": CREDS.secret, "passphrase": CREDS.passphrase}
            if "assets_ids" in f:
                demand.update("m" + s for s in f["assets_ids"])
                if f.get("custom_feature_enabled"):
                    demand.add("custom")
            elif f.get("type") == "user" or "markets" in f:
                if f.get("type") == "user":
                    assert f["auth"] == auth
                demand.update("u" + s for s in (f.get("markets") or ["*"]))
            elif f.get("req") == "sub":
                demand.update(f["chs"])
            elif f.get("op") == "auth":
                assert f["auth"] == auth
                if f.get("chainlink_api_key"):
                    assert f["chainlink_api_key"] == "test-provider"
                    demand.add("chainlink-key")
                self.receive({"op": "authed", "rid": f["rid"]})
            elif f.get("op") in ("subscribe", "unsubscribe"):
                if (not injected and row.get("fault") == f["op"] and
                        f["subscriptions"][0]["filter"]["symbol"] == "ethusd"):
                    injected = True
                    if row["partial"]:
                        self.receive({"op": f["op"] + "d", "rid": f["rid"], "channel": "price.crypto", "provider": "pyth"})
                    self.receive({"op": "error", "rid": f["rid"], "code": row["code"]})
                    return True
                for item in f["subscriptions"]:
                    channel, filters = item["channel"], item["filter"]
                    if f["op"] == "subscribe":
                        demand.add(":".join((channel, filters["provider"], filters["symbol"])))
                        # Python resolves subscribe on acceptance. It has no separate callback.
                        accepted.append(filters["symbol"])
                    if f["op"] == "subscribe" and filters["symbol"] == row.get("refusal"):
                        self.receive({"rid": f["rid"], "channel": channel, "op": "error", "code": "bad_filter", "status": 4011})
                    else:
                        self.receive({"rid": f["rid"], "channel": channel, "op": f["op"] + "d", "provider": filters["provider"]})
            else:
                raise AssertionError("unexpected socket operation")
            return True

        async def close(self):
            self.is_open = False
            live.discard(self)

    with ExitStack() as stack:
        stack.enter_context(mock_http(send))
        stack.enter_context(patch("polymarket.clients.async_secure.Account.from_key", return_value=SimpleNamespace(address=ADDRESS)))
        for module in ("clob.market", "clob.user", "sports.manager", "perps.market", "realtime.socket"):
            stack.enter_context(patch("polymarket._internal.streams." + module + ".AsyncWebSocketConnection", Local))
        c = await AsyncSecureClient.create(private_key="offline", wallet=ADDRESS, credentials=CREDS) if row["secure"] else AsyncPublicClient()
        try:
            if "overlap" in row:
                return await price_rejoin(c, row, live, opens, writes)
            if "fault" in row:
                return await price_refusal(c, row, live, opens, writes)
            if "size" in row:
                return await price_routing(c, row, live, opens, demand)
            if "frames" in row:
                return await price_replay(c, row, live, opens, writes)
            if "second" in row:
                return await churn(c, row, live, opens, writes)
            h = await c.subscribe([spec(s) for s in row["subscriptions"]])
            result = " ".join([str(len(live)), *sorted(demand), "acks", *sorted(set(accepted))])
            if "incoming" in row:
                assert len(live) == 1
                seen = []

                async def consume():
                    async for event in h:
                        seen.append(event)

                reader = asyncio.create_task(consume())
                await asyncio.sleep(0)
                next(iter(live)).receive(row["incoming"])
                # Flush the ready tasks for each branch of the merged iterator.
                for _ in range(8):
                    await asyncio.sleep(0)
                await h.close()
                await reader
                result += f" delivered {len(seen)}"
            if row["operation"] == "closeSubscriptions":
                await c.close()
                await c.close()
            else:
                await h.close()
                await h.close()
                await c.close()
            assert not live
            return result
        except RequestRejectedError:
            if row.get("refusal"):
                return "rejected"
            raise
        except UserInputError:
            return "invalid"
        except AssertionError as error:
            # The public Python overload excludes secure specs statically.
            if not row["secure"] and str(error).startswith("Expected code to be unreachable, but got: "):
                return "invalid"
            raise
        finally:
            await c.close()
            assert not live


async def main():
    routing = sys.argv[1:] == ["--routing"]
    refusals = sys.argv[1:] == ["--refusals"]
    rejoins = sys.argv[1:] == ["--rejoins"]
    replay = rejoins or refusals or routing or sys.argv[1:] == ["--replays"]
    source = json.loads(Path("fixtures/price_stream.json").read_text()) if replay else []
    suite = ("price_rejoins" if rejoins else "price_refusals" if refusals else "price_routing" if routing else
             "price_replays" if replay else "mixed_feeds")
    cases = json.loads(Path(f"fixtures/{suite}.json").read_text())
    for number, row in enumerate(cases, 1):
        if replay:
            row["frames"] = source[row["source"] - 1]["frames"]
        try:
            result = await asyncio.wait_for(run(row), timeout=5)
        except asyncio.TimeoutError as error:
            raise AssertionError(f"{suite}:{number} failed to complete in 5s") from error
        print(row["operation"], result, flush=True)


asyncio.run(main())
