"""Generate two-sided CLOB edits with a common per-market revision and unique per-frame sizes."""
import json
from pathlib import Path
from random import Random
from runpy import run_path

Market = run_path(str(Path(__file__).resolve().parents[1] / "verify-books.py"))["Market"]
MARKETS, WARMUP, COUNT = 64, 2048, 32768
START_MS = 1_780_000_000_000
FILES = ("pairs.txt", "opening.ndjson", "edits.ndjson")


def wire(obj):
    return json.dumps(obj, separators=(",", ":"))


def change(market, i):
    # Replace the best bid and its mirror ask. Flip wire order every lap.
    common = dict(size=f"{i + 1}.000001", epoch=market.epoch, seq=100001 + i // MARKETS, hash="")
    left = dict(asset_id=market.ids[0], side="BUY", price="0.453", best_bid="0.453", best_ask="0.541", **common)
    right = dict(asset_id=market.ids[1], side="SELL", price="0.547", best_bid="0.459", best_ask="0.547", **common)
    rows = [right, left] if (i // MARKETS) % 2 else [left, right]
    return dict(event_type="price_change", market=market.condition, timestamp=str(START_MS + i), price_changes=rows)


def write(folder, recovery=False):
    rng = Random(20261229)
    markets = [Market(i, rng) for i in range(MARKETS)]
    for i, market in enumerate(markets):
        market.seq = 100000
        market.epoch = f"01234567-89ab-cdef-0123-{i:012d}"
    (folder / FILES[0]).write_text("\n".join(" ".join([m.condition, *m.ids]) for m in markets))
    with (folder / FILES[1]).open("w") as file:
        for m in markets:
            snapshots = m.snapshots()
            for book in snapshots:
                book["timestamp"] = str(START_MS - 1)
            print(wire(snapshots), file=file)
    with (folder / FILES[2]).open("w") as file:
        for i in range(WARMUP + COUNT):
            print(wire(change(markets[i % MARKETS], i)), file=file)

    if recovery:
        # Withhold the first lap. At the end of the next lap both outcomes
        # share cursor 100002 and the changed bid is also the mirrored ask.
        with (folder / "replacement.ndjson").open("w") as file:
            for i, market in enumerate(markets, start=MARKETS):
                market.seq += 2
                market.sides[0][453] = (i + 1) * 1_000_000 + 1
                for book in market.snapshots():
                    book["timestamp"] = str(START_MS + i)
                    print(wire(book), file=file)
