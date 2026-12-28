"""Replay the metadata cases from sdk/earnings_tests.blood through the Python parser."""
import json

from polymarket._internal.actions.rewards import parse_user_rewards_earnings_page
from polymarket.errors import UnexpectedResponseError

next_page = dict(data=[], count=0, limit=100, next_cursor="again", total_count=9007199254740993)
page = parse_user_rewards_earnings_page(next_page)
assert page.total_count == 9007199254740993 and page.has_more and page.next_cursor == "again"
cases = [next_page]
terminal = dict(data=[], count=0, limit=100, next_cursor="LTE=")
assert parse_user_rewards_earnings_page(terminal).total_count is None
cases.append(terminal)
for value in [None, 0, 42, 2**64 - 1, True, -1, 3.5, "2", 2**64]:
    sample = dict(terminal, total_count=value)
    cases.append(sample)
    try:
        page = parse_user_rewards_earnings_page(sample)
    except UnexpectedResponseError:
        assert value is not None and type(value) is not int
    else:
        # Blood requires an unsigned count that fits u64.
        assert value is None or type(value) is int
        assert page.total_count == value
        assert not page.has_more and page.next_cursor is None
print(json.dumps(cases))
