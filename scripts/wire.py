"""Run the same wire cases through the Python client's request and response helpers."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

from polymarket._internal.actions import clob
from polymarket.errors import UnexpectedResponseError
from polymarket.models.clob import PriceRequest


def book(b):
    elapsed = b.timestamp - datetime(1970, 1, 1, tzinfo=timezone.utc)
    millis = (elapsed.days * 86400 + elapsed.seconds) * 1000 + elapsed.microseconds // 1000
    return [
        b.asset_id, b.condition_id, millis, b.bids[-1].price, b.bids[-1].size,
        b.asks[-1].price, b.asks[-1].size, b.min_order_size, b.tick_size,
        str(b.neg_risk).lower(), b.last_trade_price, b.hash or "-",
    ]


PROJECTIONS = {
    "midpoint": lambda x: [x],
    "price": lambda x: [x],
    "spread": lambda x: [x],
    "midpoints": lambda x: ["7", x["7"]],
    "spreads": lambda x: ["7", x["7"]],
    "prices": lambda x: ["7", x["7"]["BUY"], x["7"].get("SELL", "-")],
    "order_book": book,
    "order_books": lambda x: book(x[0]),
    "last_trade_price": lambda x: [x.side, x.price] if x is not None else ["-"],
    "last_trade_prices": lambda x: [x[0].asset_id, x[0].side, x[0].price],
}

for case in json.loads(Path("fixtures/wire.json").read_text()):
    operation = case["operation"]
    key = re.sub(r"(?<!^)(?=[A-Z])", "_", operation.removeprefix("fetch")).lower()
    params = {"asset_id": "7"} if case["body"] is None else {"asset_ids": ["7"]}
    if key == "prices":
        params = {"requests": [PriceRequest(asset_id="7", side="BUY")]}
    if key == "price":
        params["side"] = "BUY"
    path, data = getattr(clob, f"build_{key}_request")(**params)
    url = urlsplit(case["target"])
    assert url.path == path, (operation, url.path, path)
    if case["body"] is None:
        assert {k: [v] for k, v in data.items()} == parse_qs(url.query), operation
    else:
        assert data == case["body"], operation
    parse = getattr(clob, f"parse_{key}")
    result = parse(case["response"])
    if "--fields" in sys.argv:
        if key in ("last_trade_price", "last_trade_prices", "order_book", "order_books"):
            item = result[0] if isinstance(result, (tuple, list)) else result
            print(json.dumps({"operation": operation, "value": item.model_dump(mode="json") if item is not None else None}))
        continue
    value = " ".join(map(str, PROJECTIONS[key](result)))
    assert value == case["expected"], (operation, value)
    try:
        parse(case["invalid"])
    except UnexpectedResponseError:
        pass
    else:
        raise AssertionError(f"{operation} accepted malformed data")
    print(operation, value)
