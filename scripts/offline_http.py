"""Run the pinned client's real HTTPX request path against an in-memory peer."""
from unittest.mock import patch

import httpx


def mock_http(handler):
    # Install the transport before the SDK constructs its scoped clients.
    # This also skips proxy discovery and repeated system CA-store loads.
    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        init(self, *args, **kwargs)

    return patch.object(httpx.AsyncClient, "__init__", offline)
