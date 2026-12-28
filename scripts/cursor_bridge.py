"""Optional checkpoint exchange for deterministic Python paginator fixtures."""
import json
from pathlib import Path
import sys

_ACTIVE = "--checkpoints" in sys.argv
_SOURCE = sys.argv[sys.argv.index("--checkpoints") + 1:] if _ACTIVE else []
_INCOMING = json.loads(Path(_SOURCE[0]).read_text()) if _SOURCE else None


def parse_checkpoint(line):
    label, op, raw = line.split(maxsplit=2)
    cursor = json.loads(raw)
    if label != "checkpoint" or not isinstance(cursor, str) or not cursor:
        raise ValueError(f"Invalid checkpoint for {op}")
    return op, cursor


def checkpoint(op, cursor):
    if not _ACTIVE:
        return cursor
    if _INCOMING is not None:
        expected, other = _INCOMING.pop(0)
        assert op == expected
        return other
    print("checkpoint", op, json.dumps(cursor))
    return cursor


async def pages(paginator, op):
    if not _ACTIVE:
        async for page in paginator:
            yield page
        return
    while True:
        page = await paginator.first_page()
        yield page
        if not page.has_more:
            break
        assert page.next_cursor
        paginator = paginator.from_cursor(checkpoint(op, page.next_cursor))


def consumed():
    assert not _INCOMING
