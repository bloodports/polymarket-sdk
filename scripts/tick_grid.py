"""Exercise the Python draft's own Decimal grid helpers and limit validation."""
from decimal import Decimal
import json
from pathlib import Path
import sys

from polymarket import TickTable, get_tick_table, is_valid_price, next_tick, prev_tick, round_to_valid_price
from polymarket._internal.actions.orders.context import validate_price_on_tick_table
from polymarket.errors import UnexpectedResponseError, UserInputError


def text(p):
    return "-" if p is None else format(p, "f")


data = json.loads(Path(sys.argv[1]).read_text())
for case in data["cases"]:
    name, price = case["table"], case["price"]
    wire = data["tables"][name]
    table = get_tick_table(tick_size=wire["ranges"][0]["increment"],
                           tick_table=None if name.startswith("flat_") else TickTable.parse_response(wire))
    valid = is_valid_price(price, table)
    try:
        validate_price_on_tick_table(Decimal(price), table, "price")
    except UserInputError:
        if valid:
            raise
    else:
        if not valid:
            raise ValueError("unexpectedly accepted " + price)
    print(str(valid).lower(), text(prev_tick(price, table)), text(next_tick(price, table)),
          *(text(round_to_valid_price(price, table, side=side)) for side in ("BUY", "SELL")))
for wire in data["invalid"]:
    try:
        TickTable.parse_response(wire)
    except UnexpectedResponseError:
        print("schema")
    else:
        raise ValueError("expected an invalid table")
