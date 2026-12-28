"""Exercise the pinned SDK via public queries with a closed HTTP adapter."""
from datetime import datetime
import json
from pathlib import Path
from unittest.mock import patch

import httpx
from polymarket.clients.public import PublicClient
from polymarket.errors import RateLimitError


def verify(case):
    header = case["header"].encode("latin-1")
    expected = case.get("python", case["seconds"])
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(429, headers={b"Retry-After": header}, json={"error": "limited"})

    init = httpx.Client.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(respond)
        init(self, *args, **kwargs)

    now = datetime.fromisoformat(case["now"].replace("Z", "+00:00")).timestamp()
    with patch("time.time", return_value=now), patch.object(httpx.Client, "__init__", offline), PublicClient() as client:
        try:
            client.get_midpoint(asset_id="7")
        except RateLimitError as exc:
            if len(requests) != 1 or exc.retry_after != expected:
                raise AssertionError((case, len(requests), exc.retry_after)) from exc
        else:
            raise AssertionError("rate-limit error missing")


if __name__ == "__main__":
    cases = json.loads(Path("fixtures/retry_after.json").read_text())
    for row in cases:
        verify(row)
    print(f"{len(cases)} Python Retry-After cases, {sum('python' in r for r in cases)} numeric grammar differences")
