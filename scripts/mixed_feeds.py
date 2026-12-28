"""Exercise the unified async client with an in-process WebSocket peer."""
import asyncio
from contextlib import ExitStack
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket._internal.ws.connection import ConnectResult
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import RequestRejectedError, UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.streams import _specs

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


async def send(client, request, **kwargs):
    assert str(request.url) == "https://clob.polymarket.com/auth/api-keys"
    return httpx.Response(200, json={"apiKeys": [CREDS.key]}, request=request)


async def run(row):
    live, demand, accepted = set(), set(), []

    class Local:
        def __init__(self, **kw):
            self.is_open = False

        async def connect(self, **kw):
            if kw["url"].startswith("wss://sports-api.polymarket.com"):
                demand.add("sports")
            self.receive = kw["on_message"]
            reused = self.is_open
            live.add(self)
            self.is_open = True
            return ConnectResult(reused=reused)

        async def send(self, f):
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
        stack.enter_context(patch.object(httpx.AsyncClient, "send", send))
        stack.enter_context(patch("polymarket.clients.async_secure.Account.from_key", return_value=SimpleNamespace(address=ADDRESS)))
        for module in ("clob.market", "clob.user", "sports.manager", "perps.market", "realtime.socket"):
            stack.enter_context(patch("polymarket._internal.streams." + module + ".AsyncWebSocketConnection", Local))
        c = await AsyncSecureClient.create(private_key="offline", wallet=ADDRESS, credentials=CREDS) if row["secure"] else AsyncPublicClient()
        try:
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
    for row in json.loads(Path("fixtures/mixed_feeds.json").read_text()):
        result = await asyncio.wait_for(run(row), timeout=5)
        print(row["operation"], result, flush=True)


asyncio.run(main())
