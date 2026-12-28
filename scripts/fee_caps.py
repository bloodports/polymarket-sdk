"""Certify capped buys with exact fractions, optionally replay the unified Python drafts."""
from fractions import Fraction
import json
from pathlib import Path
import sys


def exact(row):
    # Compare each candidate to the real-valued fee before rounding the
    # order. Taking a positive integer power preserves order on [0, inf).
    price, amount, cap, rate, exp, builder = (
        Fraction(row[k]) for k in ("price", "amount", "max_spend", "rate", "exponent", "builder")
    )
    curve = (price * (1 - price)) ** exp.numerator

    def fits(cents):
        if not cents:
            return True
        margin = cap * 100 / cents - 1 - builder
        return margin >= 0 and margin ** exp.denominator >= (rate / price) ** exp.denominator * curve

    high = int(amount * 100) + 1
    low = 0
    while low + 1 < high:
        trial = (low + high) // 2
        if fits(trial):
            low = trial
        else:
            high = trial
    assert fits(low) and (low == int(amount * 100) or not fits(low + 1))
    if not low:
        return "zero"
    quantum = {"0.1": 1000, "0.01": 100, "0.005": 10, "0.0025": 1, "0.001": 10, "0.0001": 1}[row["tick"]]
    offered = low * 10_000
    requested = int(offered / price / quantum) * quantum
    if Fraction(offered, requested) >= price + Fraction(1, 10000):
        return "protection"
    return [str(offered), str(requested)]


def replay(row):
    from decimal import Decimal
    from types import SimpleNamespace
    from order_grid import CONTEXT, PrepareMarketOrderParams, UserInputError, _build_protected_market_order_draft

    try:
        draft = _build_protected_market_order_draft(
            CONTEXT,
            PrepareMarketOrderParams(
                asset_id="1", side="BUY", order_type="FOK", amount=Decimal(row["amount"]),
                max_price=Decimal(row["price"]), max_spend=Decimal(row["max_spend"]),
            ),
            metadata=SimpleNamespace(
                neg_risk=False, tick_size=Decimal(row["tick"]),
                fee_info=SimpleNamespace(rate=Decimal(row["rate"]), exponent=Decimal(row["exponent"])),
            ),
            builder_taker_fee_rate=Decimal(row["builder"]),
        )
    except UserInputError as exc:
        if str(exc).startswith("Cannot preserve max_price"):
            return "protection"
        if str(exc).startswith("Protected BUY amount rounds to zero"):
            return "zero"
        raise
    return [str(draft.offered_amount), str(draft.requested_amount)]


def main():
    assert sys.argv[1:] in ([], ["--python"])
    key = "python" if sys.argv[1:] else "exact"
    rows = json.loads(Path("fixtures/fee_caps.json").read_text())
    for i, row in enumerate(rows, 1):
        actual = replay(row) if key == "python" else exact(row)
        assert actual == row.get(key, row["exact"]), (i, row, actual)
        if key == "python" and key in row:
            assert actual != row["exact"], (i, "redundant override")
    print(f"{len(rows)} capped buys verified against {key}, {sum('python' in row for row in rows)} Python differences")


if __name__ == "__main__":
    main()
