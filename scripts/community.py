"""Replay both Gamma comment pagination shapes and the CLOB, RFQ and Data actions."""
from calendar import timegm
from pathlib import Path
import json
import re
import sys
from urllib.parse import parse_qs, urlsplit

from polymarket._internal.actions import builders, data, gamma, rfq
from polymarket.errors import UnexpectedResponseError


def comment(c):
    return [c.id, c.body, c.profile.name, c.profile.positions[0].position_size, c.reaction_count]


build = {
    "listCommentsByUserAddress": gamma.list_comments_by_user_address_spec,
    "fetchCommentsById": gamma.get_comment_thread_spec,
    "listComboMarkets": rfq.list_combo_markets_spec,
    "listComboActivity": data.list_combo_activity_spec,
    "listComboPositions": data.list_combo_positions_spec,
}
project = {
    "listComments": comment,
    "listCommentsByUserAddress": comment,
    "fetchCommentsById": comment,
    "listBuilderTrades": lambda t: [t.id, t.asset_id, t.size, t.size_usdc, t.fee_usdc, timegm(t.matched_at.utctimetuple())],
    "listComboMarkets": lambda m: [m.id, m.outcomes.yes.price, m.outcomes.no.price, m.volume],
    "listComboActivity": lambda a: [a.id, a.condition_id, a.position_id, a.block_number, a.payout],
    "listComboPositions": lambda p: [p.condition_id, p.position_id, p.current_size, p.entry_fees_usdc, p.status],
}


def canonical(query, is_data):
    result = {}
    for key, value in (query or {}).items():
        if value is not None:
            if is_data and key in ("condition_id", "conditionId"):
                key = "condition"
            values = value if isinstance(value, (tuple, list)) else [value]
            result[key] = [str(x).lower() if isinstance(x, bool) else str(x) for x in values]
    return result


def samples():
    for row in json.loads(Path("fixtures/community.json").read_text()):
        op, page = row["operation"], row["page"]
        params = {re.sub(r"(?<!^)(?=[A-Z])", "_", k).lower(): v for k, v in row["params"].items()}
        limit = params.pop("page_size", 100)
        if op == "listBuilderTrades":
            path, query = builders.build_list_builder_trades_request(**params)
            parse = builders.parse_builder_trades_page
        else:
            if op == "listComments":
                build[op] = gamma.list_comments_keyset_spec if page == "keyset" else gamma.list_comments_spec
            spec = build[op](**params)
            path = spec.path
            if page == "single":
                query, parse = spec.params, spec.parse
            else:
                query = {**(spec.base_params or {}), "limit": limit}
                if page == "offset":
                    query["offset"] = 0
                    parse = spec.parse_items
                else:
                    parse = spec.parse_page
        url = urlsplit(row["target"])
        assert url.path == path, (op, path, url.path)
        is_data = row["api"] == "data"
        assert canonical(query, is_data) == canonical(parse_qs(url.query), is_data), (op, query, url.query)
        result = parse(row["response"])
        if page == "keyset":
            assert bool(result.server_next_cursor) == row["next"]
            result = result.items
        elif page == "offset":
            count = spec.page_fill(result) if spec.page_fill else len(result)
            assert (count >= limit) == row["next"]
        elif page == "clob":
            assert result.has_more == row["next"]
            result = result.items
        fields = " ".join(map(str, project[op](result[0])))
        assert fields == row["expected"], (op, fields, row["expected"])
        try:
            parse(False)
        except UnexpectedResponseError:
            pass
        else:
            raise AssertionError(f"{op} accepted malformed data")
        yield op, result[0], fields


if __name__ == "__main__":
    for op, value, fields in samples():
        if "--fields" in sys.argv:
            print(json.dumps({"operation": op, "value": value.model_dump(mode="json")}))
        else:
            print(op, fields)
