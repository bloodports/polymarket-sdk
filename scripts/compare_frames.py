"""Read the actual native IPC stream with the pinned Python SDK's optional readers."""
import asyncio
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import json
import subprocess
import warnings

import community
import gamma
import perps_info
import session_pages
import session_reads
import pandas as pd
import polars as pl
from polars.testing import assert_frame_equal
import pyarrow as pa
from pydantic import BaseModel
from polymarket._internal.actions import account, rewards
from polymarket.frames import to_arrow, to_pandas, to_polars
from polymarket.models import OrderBook, PriceHistoryPoint, Trade, Position
from polymarket.models import MetaHolder, BuilderStanding, TraderLeaderboardEntry, MarketBiggestWinner
from polymarket.pagination import Page, Paginator
from polymarket.models.data.activity import parse_activity

ROOT = Path(__file__).resolve().parents[1]


class Observed(BaseModel):
    payload: bytes | None = None
    day: date | None = None
    observed: datetime


class NumericRow(BaseModel):
    count: bool | int | None = None
    amount: bool | int | Decimal | None = None
    metric: bool | int | float | None = None


class Quote(BaseModel):
    price: Decimal
    size: Decimal | None = None


class Metadata(BaseModel):
    active: bool
    tags: list[str | None]


class Snapshot(BaseModel):
    quotes: list[Quote | None] | None = None
    metadata: Metadata | None = None
    matrix: list[list[int]] | None = None


class ExactLedger(BaseModel):
    levels: list[Quote | None] | None = None
    net: Decimal | None = None
    residual: Decimal | None = None
    asset: str | None = None
    opaque: bytes | None = None
    active: bool | None = None
    count: int | None = None
    metric: float | None = None
    day: date | None = None
    observed: datetime | None = None


def cases():
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    yield "wide", [
        ExactLedger(
            levels=[Quote(price=Decimal("0.4300"), size=Decimal("1" + "0" * 38 + ".000001")), None],
            net=Decimal("-" + "9" * 76), residual=Decimal("-1e-76"), asset="700", opaque=b"\x00\xfe",
            active=False, count=2, metric=1.25, day=date(2024, 2, 29), observed=epoch - timedelta(microseconds=1),
        ),
        ExactLedger(levels=[], net=Decimal(1), residual=Decimal("0.010")),
        ExactLedger(),
    ]
    yield "calendar", [
        Observed(payload=b"\x00\xff\xc3(", day=date(1969, 12, 31), observed=epoch - timedelta(microseconds=1)),
        Observed(payload=b"", day=date(2024, 2, 29), observed=epoch + timedelta(seconds=1)),
        Observed(observed=epoch + timedelta(milliseconds=1234)),
    ]
    yield "promoted", [
        NumericRow(count=2, amount=False, metric=-3),
        NumericRow(count=True, amount=-9007199254740993, metric=0.125),
        NumericRow(count=False, amount=Decimal("0.4500"), metric=True),
        NumericRow(),
    ]
    yield "nested", [
        Snapshot(
            quotes=[Quote(price=Decimal("0.6200"), size=Decimal("9007199254740993.000010")),
                    None, Quote(price=Decimal("0.31"))],
            metadata=Metadata(active=False, tags=["ETF", None, "alpha"]),
            matrix=[[1, -4], []],
        ),
        Snapshot(quotes=[]),
        Snapshot(matrix=[[5]]),
    ]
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
    holder = MetaHolder.model_validate(data["listMarketHolders"]["data"][0])
    yield "holders", [holder]
    yield "holder", list(holder.holders)
    perps = {r["operation"]: r for r in json.loads((ROOT / "fixtures/perps_info.json").read_text())}
    yield "candles", asyncio.run(perps_info.run(perps["listPerpsCandles"], False))
    yield "funding", asyncio.run(perps_info.run(perps["listPerpsFundingHistory"], False))
    yield "perps-trades", asyncio.run(perps_info.run(perps["listPerpsTrades"], False))
    ledger = {r["operation"]: r for r in json.loads((ROOT / "fixtures/session_pages.json").read_text())
              if r["expected"] not in ("pagination", "invalid")}
    for label, method in (
        ("payments", "listFundingPayments"), ("transfers", "listInternalTransfers"),
        ("deposits", "listDeposits"), ("withdrawals", "listWithdrawals"),
        ("fills", "listFills"), ("earnings", "listBuilderEarnings"),
        ("notices", "listNotifications"),
        ("pnl", "listPnlHistory"), ("equity", "listEquityHistory"),
    ):
        yield f"ledger-{label}", asyncio.run(session_pages.run(ledger[method], as_models=True))
    events = json.loads((ROOT / "fixtures/session_reads.json").read_text())
    notices = next(row for row in events if row["operation"] == "listNotifications")
    yield "ledger-all-notices", asyncio.run(session_reads.run(notices))
    clob = {r["operation"]: r["response"] for r in json.loads((ROOT / "fixtures/account.json").read_text())}
    yield "account-orders", account.parse_open_orders_page(clob["listOpenOrders"]).items
    yield "account-wallet", account.parse_wallet_open_orders_page(clob["listWalletOpenOrders"]).items
    trades = account.parse_account_trades_page(clob["listAccountTrades"]).items
    yield "account-trades", trades
    yield "account-makers", trades[0].maker_orders
    yield "account-daily", rewards.parse_user_earnings_page(clob["listUserEarningsForDay"]).items
    yield "account-payout", rewards.parse_user_rewards_earnings_page(clob["listUserEarningsAndMarketsConfig"]).items
    listings = {r["operation"]: r["response"] for r in json.loads((ROOT / "fixtures/depth.json").read_text())["entries"]}
    yield "account-current", rewards.parse_current_rewards_page(listings["listCurrentRewards"]).items
    yield "account-market", rewards.parse_market_rewards_page(listings["listMarketRewards"]).items
    yield "account-directory", rewards.parse_reward_markets_page(listings["listRewardMarkets"]).items
    catalog = {op: item for op, item, _ in community.samples()}
    yield "community-builder", [catalog["listBuilderTrades"]]
    yield "community-markets", [catalog["listComboMarkets"]]
    yield "community-activity", [catalog["listComboActivity"]]
    yield "community-positions", [catalog["listComboPositions"]]
    yield "community-legs", catalog["listComboPositions"].legs
    yield "community-comments", [catalog["listComments"]]
    yield "community-user", [catalog["listCommentsByUserAddress"]]
    discovery = {op: item for op, item, _ in gamma.samples()}
    yield "gamma-tags", [discovery["listTags"]]
    yield "gamma-teams", [discovery["listTeams"]]
    yield "gamma-clarifications", [discovery["listMarketClarifications"]]
    yield "gamma-markets", [discovery["listMarkets"]]
    yield "gamma-events", [discovery["listEvents"]]
    yield "gamma-series", [discovery["listSeries"]]
    yield "gamma-search", [discovery["search"]]
    yield "traders", [TraderLeaderboardEntry.model_validate(data["listTraderLeaderboard"]["data"][0])]
    yield "builders", [BuilderStanding.model_validate(data["listBuilderLeaderboard"]["data"][0])]
    yield "winners", [MarketBiggestWinner.model_validate(data["listBiggestWinners"]["data"][0])]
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
    future = parse_activity(raw[26]["body"])
    yield "future", future
    yield "extended", [*activity, future]
    yield "activities", activity
    yield "credits", activity[9:20]
    yield "directions", activity[20:26]
    yield "combo", activity[1:2]

    points = tuple(PriceHistoryPoint.model_validate(r) for r in page["data"])
    for mode in ("page-skip", "page-one", "page-exact", "page-boundary", "page-all"):
        yield mode, points


def export(mode, models, adapter):
    if not mode.startswith("page-"):
        return adapter(models)
    limit = {"page-skip": 0, "page-one": 1, "page-exact": 3, "page-boundary": 3, "page-all": None}[mode]
    calls = []

    def fetch(cursor):
        calls.append(cursor)
        if cursor is None:
            return Page(items=models, next_cursor="page+2/=", has_more=True)
        if cursor != "page+2/=":
            raise AssertionError(f"unexpected cursor {cursor}")
        last = PriceHistoryPoint.model_validate({"timestamp": 1751673700, "price": 0.41, "resolution_seconds": 0})
        return Page(items=() if mode == "page-exact" else (last,), has_more=False)

    paginator = Paginator(fetch)
    table = getattr(paginator, adapter.__name__)(limit=limit)
    expected = {"page-skip": [], "page-one": [None]}.get(mode, [None, "page+2/="])
    if calls != expected:
        raise AssertionError(f"{mode} expected {expected}, got {calls}")
    return table


def align_decimal_metrics(mode, actual, expected):
    # Require the Blood output to be decimal and verify every value first.
    metrics = {
        "account-current": ["rewards_max_spread"],
        "account-market": ["rewards_max_spread", "market_competitiveness"],
        "account-directory": ["rewards_max_spread", "market_competitiveness"],
        "account-payout": ["rewards_max_spread", "market_competitiveness", "earning_percentage"],
        "community-markets": ["volume"],
    }.get(mode)
    if not metrics:
        return actual
    for name in metrics:
        ours = actual.column(name)
        theirs = expected.column(name)
        if not pa.types.is_decimal128(ours.type) or not pa.types.is_float64(theirs.type):
            raise AssertionError(f"{mode}/{name} expected Decimal128 and Float64")
        converted = [None if v is None else Decimal(str(v)) for v in theirs.to_pylist()]
        if ours.to_pylist() != converted:
            raise AssertionError(f"{mode}/{name} loses precision")
        actual = actual.set_column(actual.schema.get_field_index(name), name, ours.cast(theirs.type))
    print(mode, "checked Decimal128 vs Python Float64 for", ", ".join(metrics))
    return actual


def align_nested_metrics(mode, actual, expected):
    paths = {
        "gamma-markets": {"sports.line"},
        "gamma-events": {"trading.neg_risk_fee_bips", "sports.best_lines.line"},
    }.get(mode)
    if not paths:
        return actual

    # Permit conversions only at explicitly named leaves. First compare
    # every such value in decimal, including nulls below nested structures.
    seen = set()

    def compatible(here, left, right):
        if left.equals(right):
            return
        if pa.types.is_struct(left) and pa.types.is_struct(right) and left.num_fields == right.num_fields:
            for a, b in zip(left, right, strict=True):
                if (a.name, a.nullable, a.metadata) != (b.name, b.nullable, b.metadata):
                    raise AssertionError(f"{mode}/{here} changed field order or metadata")
                compatible(f"{here}.{a.name}".lstrip("."), a.type, b.type)
            return
        if pa.types.is_list(left) and pa.types.is_list(right):
            if (left.value_field.name, left.value_field.nullable) != (right.value_field.name, right.value_field.nullable):
                raise AssertionError(f"{mode}/{here} list type")
            compatible(here, left.value_type, right.value_type)
            return
        if here not in paths or not pa.types.is_decimal128(left) or not pa.types.is_float64(right):
            raise AssertionError(f"{mode}/{here} expected {right}, got {left}")
        seen.add(here)

    def numbers(value, keys):
        if value is None:
            yield None
        elif isinstance(value, list):
            for item in value:
                yield from numbers(item, keys)
        elif keys:
            yield from numbers(value[keys[0]], keys[1:])
        else:
            yield Decimal(str(value))

    if actual.schema.metadata != expected.schema.metadata:
        raise AssertionError(f"{mode} table metadata")
    compatible("", pa.struct(actual.schema), pa.struct(expected.schema))
    if seen != paths:
        raise AssertionError(f"{mode} decimal alignment changed: {sorted(seen ^ paths)}")
    for path in sorted(paths):
        ours = list(numbers(actual.to_pylist(), path.split(".")))
        theirs = list(numbers(expected.to_pylist(), path.split(".")))
        if not any(n is not None for n in ours) or ours != theirs:
            raise AssertionError(f"{mode}/{path} decimal values differ")
    print(mode, "checked nested decimal metrics", ", ".join(sorted(paths)))
    return actual.cast(expected.schema)


def check(mode, models):
    raw = subprocess.check_output([ROOT / "build/frames", mode], cwd=ROOT)
    actual = pa.ipc.open_stream(raw).read_all()
    expected = export(mode, models, to_arrow)
    actual = align_decimal_metrics(mode, actual, expected)
    actual = align_nested_metrics(mode, actual, expected)
    if not actual.schema.equals(expected.schema, check_metadata=True):
        raise AssertionError(f"{mode} schema\n{actual.schema}\nexpected\n{expected.schema}")
    if not actual.equals(expected):
        raise AssertionError(f"{mode} differs\n{actual}\nexpected\n{expected}")
    df = actual.to_pandas(types_mapper=pd.ArrowDtype)
    for name in ("polymarket_limit_reached", "polymarket_truncated"):
        if (actual.schema.metadata or {}).get(name.encode()) == b"true":
            df.attrs[name] = True
    reference = export(mode, models, to_pandas)
    pd.testing.assert_frame_equal(df, reference, check_exact=True)
    if df.attrs != reference.attrs:
        raise AssertionError(f"{mode} pandas metadata")
    if mode == "wide":
        # The pinned Polars reader cannot accept precision above 38 digits.
        # Its Python adapter rejects this before crossing the Rust boundary.
        try:
            export(mode, models, to_polars)
        except TypeError as exc:
            if "decimal256" not in str(exc):
                raise
        else:
            raise AssertionError("revisit the Decimal256 Polars gate")
        print("wide Decimal256, PyArrow and pandas exact, Polars rejected")
        return
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert_frame_equal(pl.from_arrow(actual), export(mode, models, to_polars), check_exact=True)
    warns = any("pagination depth" in str(w.message) for w in caught)
    if warns != bool(df.attrs.get("polymarket_limit_reached")):
        raise AssertionError(f"{mode} Polars limit warning")
    print(f"{mode} {actual.num_rows} rows × {actual.num_columns} columns")


if __name__ == "__main__":
    with (ROOT / "docs/frame-models.csv").open(newline="") as stream:
        projections = list(csv.DictReader(stream))
    checked = set()
    for mode, models in cases():
        if mode in checked:
            raise AssertionError(f"duplicate Arrow comparison: {mode}")
        check(mode, models)
        checked.add(mode)
    missing = {row["operation"]: row["example"] for row in projections if row["example"] not in checked}
    if missing:
        raise AssertionError(f"missing paginator Arrow comparisons: {missing}")
    print(f"{len(checked)} IPC cases covering {len(projections)} paginators")
