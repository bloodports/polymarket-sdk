"""Replay portable signed fields without a private key, wallet or network."""
import asyncio
import json
from pathlib import Path

from order_projection import placement
from clob_replay import replay, snake
from eth_account.messages import encode_typed_data
from eth_utils.crypto import keccak
from polymarket._internal.actions.orders.typed_data import build_order_typed_data
from polymarket._internal.actions.orders.types import SignedOrder, UnsignedOrder


def fields(record):
    data = {snake(k): v for k, v in record.items()}
    for key in ("maker_amount", "taker_amount", "salt", "timestamp"):
        data[key] = int(data[key])
    return data


def digest(record):
    data = fields(record)
    data.pop("signature")
    data.pop("post_only", None)
    draft = UnsignedOrder(**data, chain_id=137, protocol_version="3",
                          exchange_address="0xe3333700cA9d93003F00f0F71f8515005F6c00Aa")
    try:
        payload = build_order_typed_data(draft)
    except ValueError:
        if record["tokenId"].startswith("0x"):
            return "unsupported-hex"
        raise
    msg = encode_typed_data(full_message=payload)
    return "0x" + keccak(b"\x19\x01" + msg.header + msg.body).hex()


async def main():
    for row in json.loads(Path("fixtures/order_records.json").read_text()):
        batch = row["operation"] == "postOrders"
        records = row["orders"] * row.get("repeat", 1) if batch else [row["order"]]
        orders = [SignedOrder(**fields(r)) for r in records]
        sample = {"method": "POST", "response": row["body"]}

        def render(result):
            items = [placement(r) for r in (result if batch else [result])]
            hashes = dict.fromkeys(map(digest, records))
            return " ".join([*hashes, json.dumps(items, sort_keys=True, separators=(",", ":"), ensure_ascii=False)])

        args = (orders if batch else orders[0],)
        print(row["operation"], await replay({**row, "params": {}}, sample, True, positional=args, project=render))


asyncio.run(main())
