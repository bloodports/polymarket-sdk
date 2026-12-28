"""Cross-check the four root conversion helpers and directional wire validators."""
import json
from pathlib import Path

from polymarket import to_combo_condition_id, to_condition_id, to_ctf_condition_id, to_market_condition_id
from polymarket.models._directional import parse_directional_condition_id, parse_directional_event_id


def result(convert, value):
    try:
        return convert(value)
    except (TypeError, ValueError):
        return None


def main():
    cases = json.loads(Path("fixtures/condition_ids.json").read_text())
    for row in cases:
        for field, converter in [
            ("condition", to_condition_id), ("condition", to_ctf_condition_id),
            ("combo", to_combo_condition_id), ("market", to_market_condition_id),
            ("event", parse_directional_event_id), ("directional", parse_directional_condition_id),
        ]:
            actual = result(converter, row["value"])
            if actual != row[field]:
                raise AssertionError((converter.__name__, row, actual))
    print(len(cases), "Python condition ID cases")


if __name__ == "__main__":
    main()
