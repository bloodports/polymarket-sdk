"""Cross-check terminal cursors and local refusal through Python's public API."""
import json
from pathlib import Path
from unittest.mock import patch

import httpx
from polymarket import PublicClient
from polymarket.errors import PaginationLimitError

ADDRESS = "0x" + "1" * 40


def verify(client, row):
    op, size, count = row["operation"], row["size"], row["pages"]
    calls = 0
    if op == "search":
        walk = client.search(q="sport", page_size=size)
        route = "/public-search"
    elif op == "listComments":
        walk = client.list_comments(parent_entity_type="Event", parent_entity_id="7", holders_only=True,
                                    page_size=size)
        route = "/comments"
    else:
        assert op == "listCommentsByUserAddress"
        walk = client.list_comments_by_user_address(address=ADDRESS, page_size=size)
        route = "/comments/user_address/" + ADDRESS

    def send(_, request, **kwargs):
        nonlocal calls
        url = request.url
        assert request.method == "GET" and url.host == "gamma-api.polymarket.com" and url.path == route
        expected = ({"q": "sport", "limit_per_type": str(size), "page": str(calls + 1)}
                    if op == "search" else {"limit": str(size), "offset": str(calls * size)})
        if op == "listComments":
            expected.update(parent_entity_type="Event", parent_entity_id="7", holders_only="true")
        assert dict(url.params) == expected
        calls += 1
        # The pinned Python search accepts a page 101 continuation.
        if op == "search" and calls == count + 1:
            return httpx.Response(200, json={"pagination": {"hasMore": False}}, request=request)
        assert calls <= count
        return httpx.Response(200, json=row["response"], request=request)

    with patch.object(httpx.Client, "send", send):
        for page in walk:
            assert page.has_more and page.limit_reached == (op != "search" and calls == count)
            if calls == count:
                break
        assert calls == count and page.next_cursor == row["py"]
        if op == "search":
            extra = walk.from_cursor(page.next_cursor).first_page()
            assert not extra.has_more and calls == count + 1
            print("Python search at", count, "allows one more request")
            return
        try:
            walk.from_cursor(page.next_cursor).first_page()
        except PaginationLimitError:
            pass
        else:
            raise AssertionError("accepted a blocked cursor")
        assert calls == count
        print("Python depth cursor", op, calls)


with PublicClient() as client:
    for row in json.loads(Path("fixtures/limit_cursors.json").read_text()):
        verify(client, row)
