"""Audit the native price sweep offline using whole units and a dual-reference digest."""
from hashlib import sha256
from pathlib import Path

# Both upstream programs in scripts/compare produced this exact transcript.
DIGEST = "96a88631ad46d31a5fccd15c43f8be13bf2edbdd66fd6f409fe1e7ab261d38de"
UNIT = 1_000_000
TICKS = {100000: 1000, 10000: 100, 5000: 10, 2500: 1, 1000: 10, 100: 1}


def audit(lines):
    count = refused = 0
    for step, quantum in TICKS.items():
        for p in range(step, UNIT, step):
            for _ in range(2):
                count += 1
                row = [int(x) for x in next(lines, b"").split()]
                if len(row) != 12 or row[:2] != [step, p] or row[2] <= 0:
                    raise SystemExit(f"Unexpected price or size in order grid row {count}")
                # Price p and amounts are in millionths. The floor must be
                # within one quantum even when input has a partial cent.
                _, _, size, cost, shares, a, b, spend, received, x, y, safe = row
                if not (shares == a == spend == x and cost == b == y
                        and 0 <= size - shares < 10000 and shares % 10000 == 0
                        and min(cost, shares, received) > 0 and cost % quantum == received % quantum == 0
                        and cost * UNIT <= shares * p < (cost + quantum) * UNIT
                        and received * p <= spend * UNIT < (received + quantum) * p
                        and safe == int(spend * UNIT < received * (p + 100))):
                    raise SystemExit(f"Wrong order amount or protection in row {count} {row}")
                refused += 1 - safe
    if next(lines, None) is not None:
        raise SystemExit("Unexpected additional order grid output")
    return count, refused


if __name__ == "__main__":
    data = Path("build/blood-order-grid.txt").read_bytes()
    count, refused = audit(iter(data.splitlines()))
    if sha256(data).hexdigest() != DIGEST:
        raise SystemExit("Order grid differs from the checked TypeScript and Python output")
    print(f"{count} order grid cases on {len(TICKS)} ticks | {refused} protected buys refused")
