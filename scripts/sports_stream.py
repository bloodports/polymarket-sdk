"""Exercise the official sports subscription parser against the shared frames."""
from calendar import timegm
import json
from pathlib import Path

from polymarket.models.sports_events import parse_sports_event
from pydantic import ValidationError


def check(raw):
    try:
        event = parse_sports_event(raw)
    except ValidationError:
        return "drop"
    p = event.payload
    dt = p.finished_at
    ms = timegm(dt.utctimetuple()) * 1000 + dt.microsecond // 1000 if dt else None
    values = (event.type, p.game_id, p.sportradar_game_id, p.slug, p.league_abbreviation, p.home_team, p.away_team,
              p.status, str(p.live).lower(), str(p.ended).lower(), p.score, p.period, p.elapsed, p.turn, ms)
    return "|".join(str(v) if v is not None else "-" for v in values)


for row in json.loads(Path("fixtures/sports_stream.json").read_text()):
    print(row["operation"], check(row["frame"]))
