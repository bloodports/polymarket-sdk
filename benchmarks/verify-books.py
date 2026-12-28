#!/usr/bin/env python3
"""Check the public LiveBooks reader against a synthetic integer order book."""

import argparse
from collections import Counter
from itertools import zip_longest
import json
from pathlib import Path
from random import Random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROUND_COUNT = 32
GAP = "G - - - 0 0 - - - -"


def level(price, amount):
    return {"price": f"0.{price:03d}", "size": f"{amount // 1000000}.{amount % 1000000:06d}"}


def display(row):
    return row["price"] + " " + row["size"]


class Market:
    """One integer book generates both outcomes. The second reverses sides at 1 - p."""

    def __init__(self, index, rng):
        self.index = index
        self.condition = f"0x{index + 1:064x}"
        self.ids = [str(10**76 + 2 * index + i) for i in (0, 1)]
        self.epoch = f"source-{index}"
        self.seq = 100_000 + 1000 * index
        self.sides = [{p: rng.randrange(1, 10**12) for p in range(base, base + 64)} for base in (390, 541)]

    def header(self):
        return {"market": self.condition, "timestamp": str(1780000000000 + self.seq)}

    def depth(self, outcome, side):
        # Consumer ranks start at the best price. The wire arrays reverse that order.
        levels = self.sides[side ^ outcome]
        return [level(1000 - p if outcome else p, levels[p]) for p in sorted(levels, reverse=side == outcome)]

    def snapshots(self):
        return [
            dict(
                event_type="book",
                **self.header(),
                asset_id=asset,
                epoch=self.epoch,
                seq=self.seq,
                bids=self.depth(i, 0)[::-1],
                asks=self.depth(i, 1)[::-1],
            )
            for i, asset in enumerate(self.ids)
        ]

    def state(self, i):
        bids = self.depth(i, 0)
        asks = self.depth(i, 1)
        top = " ".join(display(rows[0]) if rows else "- -" for rows in (bids, asks))
        return f"T {self.epoch} {self.seq} {self.header()['timestamp']} {len(bids)} {len(asks)} {top}"

    def ranks(self, i, counts):
        sides = [self.depth(i, side) for side in (0, 1)]
        counts["rank_checks"] += sum(map(len, sides))
        return "".join(" |" + "".join(" " + display(level) for level in rows) for rows in sides)

    def revise(self, rng, counts):
        edits = []
        for _ in range(rng.randrange(1, 4)):
            self.seq += 1
            side = rng.randrange(2)
            levels = self.sides[side]
            if levels and rng.randrange(4) == 0:
                p = min(levels) if side else max(levels)
            else:
                p = rng.randrange(520, 620) if side else rng.randrange(380, 480)
            quantity = rng.choice((0, rng.randrange(1, 10**12)))
            if quantity:
                counts["replace" if p in levels else "insert"] += 1
                levels[p] = quantity
            else:
                counts["remove" if p in levels else "absent"] += 1
                levels.pop(p, None)
            for i in rng.sample((0, 1), 2):
                edits.append(
                    dict(
                        asset_id=self.ids[i],
                        epoch=self.epoch,
                        seq=self.seq,
                        side=("BUY", "SELL")[side ^ i],
                        **level(1000 - p if i else p, quantity),
                    )
                )
        counts[f"width_{len(edits)}"] += 1
        return dict(event_type="price_change", **self.header(), price_changes=edits)


def scenario(root, seed, n):
    """The model knows when loss is observable. It need not parse a wire message."""
    rng = Random(seed)
    markets = [Market(i, rng) for i in range(n)]
    counts = Counter()
    ids = [item.condition + " " + asset for item in markets for asset in item.ids]
    (root / "assets.txt").write_text("\n".join(ids))
    expected = [m.state(i) for m in markets for i in (0, 1)]
    frames = []
    targets = []
    with (root / "expected.txt").open("w") as out:

        def emit(wire, market=None, available=(True, True)):
            if market is not None:
                for i in (0, 1):
                    expected[2 * market.index + i] = market.state(i) if available[i] else GAP
            count = 0 if wire == "PONG" else len(wire) if isinstance(wire, list) else 1
            print("frame", len(frames), count, 0, file=out)
            # A later snapshot may repair a corrupted deep level before the final comparison.
            # Check both complete books at the instant a market receives any update.
            projected = expected.copy()
            targets.append(str(market.index if market else n))
            if count:
                for target in ([market] if market else markets):
                    for i in (0, 1):
                        slot = 2 * target.index + i
                        if projected[slot] != GAP:
                            projected[slot] += target.ranks(i, counts)
            print("\n".join(projected), file=out)
            frames.append("PONG" if count == 0 else json.dumps(wire, separators=(",", ":")))
            counts["events"] += count

        opening = [x for market in markets for x in market.snapshots()]
        rng.shuffle(opening)
        emit(opening)
        for turn in range(ROUND_COUNT):
            for market in rng.sample(markets, n):
                if turn in (5, 16, 27) and (market.index + turn) % 5 == 0:
                    stale = market.snapshots()
                    market.revise(rng, counts)  # Never sent. The next edit exposes the gap.
                    counts["lost"] += 1
                    earlier = market.revise(rng, counts)
                    emit(earlier, market, (False, False))
                    emit(stale, market, (False, False))  # Too old for either outcome.
                    emit(market.revise(rng, counts), market, (False, False))
                    emit(market.snapshots()[0], market, (True, False))
                    emit(market.revise(rng, counts), market, (True, False))
                    emit(market.snapshots()[1], market)
                    emit(earlier, market)  # Late deltas must not roll back either repaired side.
                else:
                    change = market.revise(rng, counts)
                    emit(change, market)
                    if rng.randrange(7) == 0:
                        # Even a later timestamp on an old sequence must not renew a quote.
                        if counts["duplicates"] % 2:
                            emit(dict(change, timestamp=str(int(change["timestamp"]) + 60_000)), market)
                            counts["retimed"] += 1
                        else:
                            emit(change, market)
                        counts["duplicates"] += 1
                if rng.randrange(23) == 0:
                    emit("PONG")
                    counts["heartbeats"] += 1
        for market in markets:
            for i in (0, 1):
                for side in (0, 1):
                    rows = market.depth(i, side)
                    print("levels", 2 * market.index + i, *map(display, rows), file=out)
                    counts["final_levels"] += len(rows)
        print("cleared", file=out)
    (root / "frames.ndjson").write_text("\n".join(frames))
    (root / "targets.txt").write_text("\n".join(targets))
    counts.update(frames=len(frames), book_checks=2 * n * len(frames))
    return dict(counts)


def compile_reader(root):
    # Use the current working tree, including local edits to SDK sources.
    (root / "sdk").mkdir()
    for path in (HERE.parent / "sdk").glob("*.blood"):
        shutil.copyfile(path, root / "sdk" / path.name)
    (root / "measure").mkdir()
    shutil.copyfile(HERE / "workspace.blood.in", root / "workspace.blood")
    shutil.copyfile(HERE / "package.lock", root / "package.lock")
    shutil.copyfile(HERE / "package.blood.in", root / "measure/package.blood")
    shutil.copyfile(HERE / "books.blood.in", root / "measure/main.blood")
    for args in (["check"], ["lint"], ["build", "--dev", "measure.main", "-o", "replay"]):
        subprocess.run(["blood", "--frozen", *args], cwd=root, check=True, stdout=sys.stderr)


def check_observations(reference, actual, seed, markets, frames):
    for i, (want, got) in enumerate(zip_longest(reference, actual, fillvalue="")):
        if want == got:
            continue
        frame, slot = divmod(i, markets * 2 + 1)
        where = f"frame {frame}, slot {slot}" if frame < frames else "final depth or disconnect"
        # A mismatch can be many ranks into a long line. Show the differing value.
        column = next(j for j, (a, b) in enumerate(zip_longest(want, got)) if a != b)
        context = slice(max(0, column - 28), column + 48)
        raise SystemExit(
            f"Seed {seed}, {where}, line {i + 1}, column {column + 1}. "
            f"Expected {want[context]!r}, got {got[context]!r}"
        )


def compare(root, seed, markets):
    counts = scenario(root, seed, markets)
    with (root / "observed.txt").open("w") as out:
        result = subprocess.run([root / "replay"], cwd=root, stdout=out)
        if result.returncode:
            raise SystemExit(f"Seed {seed}, consumer exited with code {result.returncode}")
    with (root / "expected.txt").open() as reference, (root / "observed.txt").open() as actual:
        check_observations(reference, actual, seed, markets, counts["frames"])
    print(json.dumps(dict(seed=str(seed), markets=markets, **counts), sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed", type=int, action="append", help="repeat to run several scenarios after one build"
    )
    parser.add_argument("--markets", type=int, default=40, help="number of binary markets, 1 to 64")
    args = parser.parse_args()
    if not 1 <= args.markets <= 64:
        parser.error("choose between 1 and 64 markets")
    with TemporaryDirectory(prefix="clob-replay-") as tmp:
        root = Path(tmp)
        compile_reader(root)
        for seed in args.seed or [42]:
            compare(root, seed, args.markets)


if __name__ == "__main__":
    main()
