"""Cross-check OHLCV projections through the unified Python package."""
from calendar import timegm
import json
from pathlib import Path

from polymarket.errors import UnexpectedResponseError
from polymarket.models.perps.market import PerpsStatistic


def candle(c):
    ms = timegm(c.timestamp.utctimetuple()) * 1_000 + c.timestamp.microsecond // 1_000
    return [str(ms), *(format(n, "f") for n in (c.open, c.high, c.low, c.close, c.volume)), str(c.trades)]


def decode(body):
    try:
        values = PerpsStatistic.parse_response_list(body)
    except UnexpectedResponseError:
        return None
    return [[str(r.instrument_id), r.symbol, format(r.volume, "f"), format(r.open_price, "f"),
             [candle(c) for c in r.klines]] for r in values]


if __name__ == "__main__":
    cases = json.loads(Path("fixtures/perps_statistics.json").read_text())
    for row in cases:
        actual = decode(row["body"])
        if actual != row["py"]:
            raise AssertionError((row["name"], actual))
    print(len(cases), "Python statistics responses")
