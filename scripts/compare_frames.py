"""Read the actual native IPC stream with the pinned Python SDK's optional readers."""
from pathlib import Path
import json
import subprocess
import warnings

import pandas as pd
import polars as pl
from polars.testing import assert_frame_equal
import pyarrow as pa
from polymarket.frames import to_arrow, to_pandas, to_polars
from polymarket.models import OrderBook, PriceHistoryPoint, Trade, Position
from polymarket.pagination import Page
from polymarket.models.data.activity import parse_activity

ROOT = Path(__file__).resolve().parents[1]


def cases():
    raw = json.loads((ROOT / "fixtures/book.json").read_text())
    book = OrderBook.model_validate(raw)
    second = OrderBook.model_validate({
        **raw, "timestamp": None, "hash": None, "bids": [],
        "asks": [{"price": "0.0050", "size": "9007199254740993.000010"}],
    })
    yield "book", book
    yield "books", [book, second]
    yield "unattributed", [second]
    yield "limited", Page(items=(book, second), has_more=False, limit_reached=True)
    yield "empty", []
    page = json.loads((ROOT / "fixtures/history.json").read_text())
    yield "history", [PriceHistoryPoint.model_validate(row) for row in page["data"]]
    data = {r["operation"]: r["response"] for r in json.loads((ROOT / "fixtures/data.json").read_text())}
    base = data["listTrades"]["data"][0]
    trade = Trade.model_validate(base)
    yield "trade", trade
    yield "trades", [trade, Trade.model_validate({
        **base, "size": "9007199254740993.000010", "price": "0.6000", "side": "SELL",
        "outcome_index": 0, "slug": "yes-no", "bio": "Trader α",
    })]
    raw = data["listPositions"]["data"][0]
    position = Position.model_validate(raw)
    other = Position.model_validate({
        **raw, "metadata": {"module": "binary", "module_id": 1},
        "end_date": "2026-03-31", "first_entry_at": 1700000000, "event_id": "321",
        "outcome_index": 1, "total_pnl": "11111111111111111111.250001",
    })
    missing = Position.model_validate({
        **raw, "metadata": None, "end_date": "1970-01-01", "event_id": "0",
    })
    yield "position", position
    yield "absent", [missing]
    yield "binary", [missing, other]
    yield "positions", [missing, position, other]
    raw = json.loads((ROOT / "fixtures/activity.json").read_text())
    activity = [parse_activity(r["body"]) for r in raw[:26]]
    yield "activities", activity
    yield "credits", activity[9:20]
    yield "directions", activity[20:26]
    yield "combo", activity[1:2]


def check(mode, models):
    raw = subprocess.check_output([ROOT / "build/frames", mode], cwd=ROOT)
    actual = pa.ipc.open_stream(raw).read_all()
    expected = to_arrow(models)
    if not actual.schema.equals(expected.schema, check_metadata=True):
        raise AssertionError(f"{mode} schema\n{actual.schema}\nexpected\n{expected.schema}")
    if not actual.equals(expected):
        raise AssertionError(f"{mode} differs\n{actual}\nexpected\n{expected}")
    df = actual.to_pandas(types_mapper=pd.ArrowDtype)
    for name in ("polymarket_limit_reached", "polymarket_truncated"):
        if (actual.schema.metadata or {}).get(name.encode()) == b"true":
            df.attrs[name] = True
    reference = to_pandas(models)
    pd.testing.assert_frame_equal(df, reference, check_exact=True)
    if df.attrs != reference.attrs:
        raise AssertionError(f"{mode} pandas metadata")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert_frame_equal(pl.from_arrow(actual), to_polars(models), check_exact=True)
    warns = any("pagination depth" in str(w.message) for w in caught)
    if warns != bool(df.attrs.get("polymarket_limit_reached")):
        raise AssertionError(f"{mode} Polars limit warning")
    print(f"{mode} {actual.num_rows} rows × {actual.num_columns} columns")


if __name__ == "__main__":
    for mode, models in cases():
        check(mode, models)
