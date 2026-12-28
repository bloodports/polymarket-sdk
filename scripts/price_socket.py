"""Run the official asynchronous price protocol over an in-memory connection."""
import asyncio
import json
from pathlib import Path

from polymarket._internal.streams.realtime.protocol import subscriptions_for
from polymarket._internal.streams.realtime.socket import PriceConnection
from polymarket.errors import RequestRejectedError
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.streams._specs import CryptoPriceSpec, CryptoTwapPriceSpec, EquityPriceSpec, EquityTwapPriceSpec


def keys(row):
    specs = {"prices.crypto": CryptoPriceSpec, "prices.crypto.twap": CryptoTwapPriceSpec,
             "prices.equity": EquityPriceSpec, "prices.equity.twap": EquityTwapPriceSpec}
    for item in row["filters"]:
        topic, symbol = item["topic"], item["symbol"]
        args = {"symbols": [symbol]} if topic.startswith("prices.crypto") else {"symbol": symbol}
        yield from subscriptions_for(specs[topic](provider=row["provider"], **args))


async def check(row):
    out = []

    class Local:
        async def connect(self, **kw):
            self.receive = kw["on_message"]

        async def send(self, frame):
            rid, op = frame["rid"], frame["op"]
            if op == "auth":
                assert frame["auth"] == {"apiKey": "key", "secret": "mock", "passphrase": "offline"}
                key = "chainlink-key" if row["provider"] == "chainlink" else None
                assert frame.get("chainlink_api_key") == key
                out.append("auth-" + rid + ("-key" if key else ""))
                self.receive({"op": "error", "rid": rid, "code": row["auth"]} if row.get("auth")
                             else {"op": "authed", "rid": rid})
                return True
            batch = frame["subscriptions"]
            out.append(op + "-" + rid + "=" + json.dumps(batch, separators=(",", ":")))
            if "batchError" in row:
                self.receive({"op": "error", "rid": rid, "code": row["batchError"]})
                return True
            messages = [
                {"rid": rid, "channel": part["channel"], **(
                    {"op": "error", "code": "bad_filter"} if row.get("reject") == i
                    else {"op": op + "d", "provider": "fallback"}
                )} for i, part in enumerate(batch)
            ]
            if row.get("reorder"):
                messages.reverse()
                messages.append(messages[0])
            for message in messages:
                self.receive(message)
            return True

        async def close(self):
            pass

    creds = ApiKeyCreds(apiKey="key", secret="mock", passphrase="offline")
    socket = PriceConnection(url="wss://prices.invalid", credentials=creds, provider=row["provider"], api_key="chainlink-key")
    socket._connection = Local()
    await socket.open(event=lambda e: None, dropped=lambda: None, disconnected=lambda e: None)
    try:
        filters = list(keys(row))
        await socket.authorize()
        rejected = await socket.change("subscribe", filters)
        for key, error in rejected:
            out.append(key.symbol + "=" + error.code)
        if row.get("unsubscribe"):
            await socket.change("unsubscribe", filters)
        out.append("done")
    except RequestRejectedError as error:
        out.append("error=" + error.code)
    finally:
        await socket.close()
    return " ".join(out)


async def main():
    for row in json.loads(Path("fixtures/price_socket.json").read_text()):
        print(row["operation"], await check(row))


asyncio.run(main())
