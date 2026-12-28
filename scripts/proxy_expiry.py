"""Cross-check integer flooring and the supported Python datetime range."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from polymarket.models.perps.account import PerpsProxyKey


def expiry_ms(wire):
    try:
        row = PerpsProxyKey.model_validate({"proxy": "0x" + "01" * 20, "expiry": json.loads(wire)})
    except ValueError:
        return None
    return (row.expires_at - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(milliseconds=1)


if __name__ == "__main__":
    cases = json.loads(Path("fixtures/proxy_expiry.json").read_text())
    for case in cases:
        actual = expiry_ms(case["wire"])
        if actual != case["py"]:
            raise AssertionError((case, actual))
    print(len(cases), "Python proxy expiry checks")
