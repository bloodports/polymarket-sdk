"""Exercise the unified Python spec builders and validators without an HTTP client."""
import inspect
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

from polymarket._internal.actions import gamma
from polymarket.errors import UnexpectedResponseError


def snake(value):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower()


def project(key, item):
    projections = {
        "market": lambda m: [m.id, m.metrics.volume, m.prices.one_day_price_change,
                             m.trading.taker_delay_ms, m.trading.fee_schedule.rate,
                             m.rewards.clob_rewards[0].rewards_daily_rate, m.instrument.index, m.tags[0].id],
        "event": lambda e: [e.id, e.metrics.open_interest, e.sports.best_lines[0].line,
                            e.sports.teams[0].id, e.sports.sport.id, e.series[0].id,
                            e.partners[0].partner.name],
        "tag": lambda t: [t.id, t.slug, t.active_events_count, t.templates[0].event_slug],
        "series": lambda s: [s.id, s.title, s.volume, s.tags[0].id],
        "links": lambda r: [r.id, r.related_tag_id, r.rank],
        "team": lambda t: [t.id, t.name, t.ordering],
        "sports": lambda s: [s.id, s.sport, s.series],
        "types": lambda s: s.market_types,
        "profile": lambda p: [p.name, p.wallet, p.users[0].id],
        "clarifications": lambda c: [c.id, c.market_id, c.event_id, c.state],
    }
    return projections[key](item)


def samples():
    fixtures = json.loads(Path("fixtures/gamma.json").read_text())
    for row in fixtures["cases"]:
        op, payload, paging = row["operation"], row["payload"], row.get("paging")
        name = snake(op).replace("fetch_", "get_").replace("list_sports", "get_sports")
        build = getattr(gamma, name + "_spec")
        params = {snake(k): v for k, v in row["params"].items() if k != "pageSize"}
        for key in ("market_id", "provider_id"):
            if key in params:
                params[key + "s"] = params.pop(key)
        for key, info in inspect.signature(build).parameters.items():
            if info.default is inspect.Parameter.empty:
                params.setdefault(key, None)
        spec = build(**params)
        url = urlsplit(row["target"])
        assert spec.path == url.path, (op, spec.path, url.path)
        actual = dict((spec.base_params if paging else spec.params) or {})
        if paging == "search":
            actual.update(page=1, limit_per_type=row["params"]["pageSize"])
        elif paging:
            actual["limit"] = row["params"]["pageSize"]
            if paging == "offset":
                actual["offset"] = 0
        query = {}
        for key, value in actual.items():
            if value is not None:
                values = value if isinstance(value, (tuple, list)) else [value]
                query[key] = [str(x).lower() if isinstance(x, bool) else str(x) for x in values]
        assert query == parse_qs(url.query), (op, query, url.query)
        parse = spec.parse_items if paging == "offset" else spec.parse_page if paging else spec.parse
        value = parse(fixtures["payloads"][payload])
        items = value.items if paging in ("keyset", "search") else value
        if paging == "keyset":
            assert len(items) == 1
        item = items[0] if isinstance(items, (tuple, list)) else items
        key = {"markets": "market", "events": "event", "seriesList": "series", "tags": "tag"}.get(payload, payload)
        if paging == "search":
            assert value.has_more
            fields = [value.total_count, item.events[0].id, item.tags[0].event_count, item.profiles[0].name]
        elif op in ("fetchMarketTags", "fetchEventTags"):
            fields = [item.id, item.slug]
        else:
            fields = project(key, item)
        output = " ".join(map(str, fields))
        assert output == row["expected"], (op, output, row["expected"])
        try:
            parse(None)
        except UnexpectedResponseError:
            pass
        else:
            raise AssertionError(f"{op} accepted null")
        yield op, item, output


if __name__ == "__main__":
    for op, item, output in samples():
        if "--fields" in sys.argv:
            print(json.dumps({"operation": op, "value": item.model_dump(mode="json")}))
        else:
            print(op, output)
