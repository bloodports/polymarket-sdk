"""Generate the same complete price grid with the unified Python arithmetic."""
from decimal import Decimal
from types import SimpleNamespace

from polymarket._internal.actions.orders.limit import _compute_limit_order_amounts
from polymarket._internal.actions.orders.market import (
    PrepareMarketOrderParams, _build_protected_market_order_draft, _compute_market_order_amounts,
)
from polymarket.errors import UserInputError

# The draft constructor reads these addresses. Nothing can sign or send.
ADDR = "0x" + "11" * 20
CONTEXT = SimpleNamespace(
    environment_config=SimpleNamespace(chain_id=137, exchange_v3=ADDR, standard_exchange=ADDR),
    wallet=ADDR, signer=SimpleNamespace(address=ADDR),
)


def protected(price, amount, tick, buy):
    try:
        row = _build_protected_market_order_draft(
            CONTEXT,
            PrepareMarketOrderParams(asset_id="1", side="BUY", order_type="FOK", amount=amount, max_price=price),
            metadata=SimpleNamespace(tick_size=tick, neg_risk=False),
            builder_taker_fee_rate=Decimal(0),
        )
    except UserInputError as exc:
        assert str(exc).startswith("Cannot preserve max_price"), str(exc)
        return 0
    assert (row.offered_amount, row.requested_amount) == buy
    return 1


def main():
    for step in (100000, 10000, 5000, 2500, 1000, 100):
        tick = Decimal(step) / 1_000_000
        for i in range(1, 1_000_000 // step):
            p = step * i
            price = Decimal(p) / 1_000_000
            for units in (19999, (1 + (i * 7919) % 100000) * 10000 + (i * 47) % 10000):
                amount = Decimal(units) / 1_000_000
                data = [step, p, units]
                for side in ("BUY", "SELL"):
                    data.extend(_compute_limit_order_amounts(price=price, side=side, tick_size=tick, size=amount))
                buy = _compute_market_order_amounts(amount=amount, price=price, side="BUY", tick_size=tick)
                sell = _compute_market_order_amounts(amount=amount, price=price, side="SELL", tick_size=tick)
                print(*data, *buy, *sell, protected(price, amount, tick, buy))


if __name__ == "__main__":
    main()
