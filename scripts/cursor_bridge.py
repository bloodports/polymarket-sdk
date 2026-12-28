"""Optional checkpoint exchange for deterministic Python paginator fixtures."""
import json
from pathlib import Path
import sys

_ACTIVE = "--checkpoints" in sys.argv
_SOURCE = sys.argv[sys.argv.index("--checkpoints") + 1:] if _ACTIVE else []
_INCOMING = json.loads(Path(_SOURCE[0]).read_text()) if _SOURCE else None


async def pages(paginator, op):
    if not _ACTIVE or op in {"listFills", "listBuilderEarnings"}:
        async for page in paginator:
            yield page
        return
    while True:
        page = await paginator.first_page()
        yield page
        if not page.has_more:
            break
        assert page.next_cursor
        cursor = page.next_cursor
        if _INCOMING is not None:
            expected, cursor = _INCOMING.pop(0)
            assert op == expected
        else:
            print("checkpoint", op, cursor)
        paginator = paginator.from_cursor(cursor)


def consumed():
    assert not _INCOMING
