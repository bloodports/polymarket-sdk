"""Verify the additional, pre-normalization fields returned by Gamma."""
from decimal import Decimal
import json


def program():
    return r'''
priv fn gamma_attributes() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let raw = std.sys.Fs.read_text("fixtures/gamma_attributes.json")?
    let market = polymarket.parse_markets(raw)?
    let event = polymarket.parse_events(raw)?
    std.sys.Stdio.write_out("{\"operation\":\"MarketExtra\",\"value\":${encode_MarketExtra(market.items[0].extra)}}\n")?
    std.sys.Stdio.write_out("{\"operation\":\"EventExtra\",\"value\":${encode_EventExtra(event.items[0].extra)}}\n")?
    let body = std.sys.Fs.read_text("fixtures/gamma_raw.json")?
    let rows = polymarket.parse_gamma_markets(body)?
    for item in rows.items {
        std.sys.Stdio.write_out("{\"operation\":\"GammaMarket\",\"value\":${encode_GammaMarket(item)}}\n")?
    }
    let binary = polymarket.parse_markets(body)?
    let ids: Vec<str> = []
    for item in binary.items { ids.push(item.id.clone()) }
    let cursor = std.json.encode(discover.replay.need(rows.next)?)
    std.sys.Stdio.write_out("{\"operation\":\"GammaPage\",\"value\":{\"ids\":${std.json.encode(ids)},\"next\":$cursor}}\n")?
}
'''


def paths(obj, root, prefix=""):
    for name, value in obj.items():
        path = prefix + name
        if not prefix and name in ("id", "outcomes"):
            continue  # These two are already part of the normalized surface.
        if isinstance(value, dict):
            yield from paths(value, root, path + ".")
        elif isinstance(value, list) and value and isinstance(value[0], dict) and (root, path) != ("MarketExtra", "categories"):
            yield from paths(value[0], root, path + ".")
        else:
            yield path


def project(root, key, tools, aliases, models):
    rules = {
        "MarketExtra": {"markets": "related", "categories": "categories_json"},
        "EventExtra": {"disqusThread": "thread"},
        "RelatedMarket": {"outcomes": "outcomes_json", "outcomePrices": "prices_json"},
    }
    names = {
        "new": "is_new", "disqusThread": "thread", "teamAID": "team_a_id", "teamBID": "team_b_id",
        "volume24hrClob": "volume_clob_24h", "volume1wkClob": "volume_clob_1w",
        "volume1moClob": "volume_clob_1m", "volume1yrClob": "volume_clob_1y",
    }
    if root == "MarketExtra":
        field = names.get(key, tools["snake"](key))
        for group in ("lifecycle", "timeline", "economics", "attribution", "presentation"):
            if field in models[models[root][group]]:
                rules[root][key] = group + "." + field
    return tools["resolve"](models, {**aliases, **rules}, set(), root, key)


def snapshots(samples):
    results = {}
    kinds = ("GammaMarket", "GammaPage")
    for lang in ("ts", "blood"):
        if lang not in samples:
            continue
        rows = [r for r in samples[lang] if r["operation"] in kinds]
        samples[lang] = [r for r in samples[lang] if r["operation"] not in kinds]
        if [r["operation"] for r in rows] != ["GammaMarket"] * 5 + ["GammaPage"]:
            raise SystemExit("Missing Gamma snapshot or normalized page: " + lang)
        results[lang] = rows
    if "ts" in results and results["ts"] != results["blood"]:
        for remote, local in zip(results["ts"], results["blood"], strict=True):
            if remote != local:
                raise SystemExit(f"Raw market mismatch\nBlood: {local}\nTypeScript: {remote}")
    print("5 unfiltered Gamma snapshots and normalized page selection")


def compare(work, folder, samples, tools, aliases, models, read, canonical, empty, number):
    snapshots(samples)
    fixture = json.loads((work / "fixtures/gamma_attributes.json").read_text())
    lines = {"blood": [], "ts": []}
    models_seen = set()
    for name, collection in (("MarketExtra", "markets"), ("EventExtra", "events")):
        row = fixture[collection][0]
        if len(row) != {"markets": 90, "events": 20}[collection]:
            raise SystemExit("Raw Gamma fixture changed: " + name)
        expected = list(paths(row, name))
        for lang in lines:
            if lang not in samples:
                continue
            records = [r["value"] for r in samples[lang] if r["operation"] == name]
            if len(records) != 1:
                raise SystemExit(f"Expected one {lang} {name} row")
            samples[lang] = [r for r in samples[lang] if r["operation"] != name]
            for key in expected:
                dest, typ = project(name, key, tools, aliases, models)
                if lang == "blood":
                    if dest in models_seen:
                        raise SystemExit("Duplicate Gamma destination: " + dest)
                    models_seen.add(dest)
                target = dest.split(".")[1:] if lang == "blood" else key.split(".")
                value = read(records[0], target)
                if empty(value):
                    raise SystemExit(f"Missing {lang} {name}.{key}")
                if name == "MarketExtra" and key == "categories" and lang == "blood":
                    value = [json.loads(v, parse_float=Decimal, parse_int=Decimal) for v in value]
                data = canonical(value, typ, key, lang)
                encoded = json.dumps(data, sort_keys=True, default=number, separators=(",", ":"))
                lines[lang].append(f"{name} {key} {encoded}")
    if len(models_seen) != 190:
        raise SystemExit("Raw Gamma projection count changed")
    if "ts" in samples:
        for local, ts in zip(lines["blood"], lines["ts"], strict=True):
            if local != ts:
                raise SystemExit(f"Gamma mismatch\nBlood: {local}\nTypeScript: {ts}")
        for lang, values in lines.items():
            (folder / f"{lang}-gamma-attributes.txt").write_text("\n".join(values) + "\n")
    print(f"{len(models_seen)} supplemental fields from raw Gamma bindings")
