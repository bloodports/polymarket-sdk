"""Offline test doubles at the I/O and private-key boundaries of the pinned SDK."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import re
from unittest.mock import patch

from polymarket._internal import perps_session
from polymarket._internal.actions.perps import builders
from polymarket._internal.actions.perps.signing import build_perps_op_typed_data
from polymarket.models.perps.credentials import PerpsCredentials

STAMP = 1_700_000_000_000
SIGNATURE = "0x" + "ab" * 64 + "1b"
BASE = "https://fixture.invalid"
CREDENTIALS = PerpsCredentials(
    proxy="0x" + "0" * 39 + "3", private_key="unused", secret="stub only",
    expires_at=datetime(2100, 1, 1, tzinfo=timezone.utc),
)


def snake(s):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()


def session():
    return perps_session.PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid")


@contextmanager
def offline_signer(owner=None):
    signed = []

    def capture(unused_key, **kwargs):
        assert unused_key == (owner if owner is not None else CREDENTIALS.private_key)
        typed = build_perps_op_typed_data(**kwargs)
        assert typed["domain"] == {"name": "Polymarket", "version": "1", "chainId": 137}
        assert typed["primaryType"] == "Op"
        assert typed["message"]["ts"] == STAMP
        signed.append(typed["message"])
        return SIGNATURE

    def check(frame, expected):
        (record,) = signed
        signed.clear()
        assert frame["ts"] == STAMP
        assert frame["salt"] == record["salt"]
        assert frame.get("exp") == expected["params"].get("expiresAt")
        assert frame["sig"] == SIGNATURE
        assert frame["op"] == json.loads(expected["wire"]), frame["op"]
        return record["data"]

    with patch.object(perps_session, "now_ms", return_value=STAMP), \
            patch.object(perps_session, "sign_perps_op_with_key", capture), \
            patch.object(builders, "now_ms", return_value=STAMP), \
            patch.object(builders, "sign_perps_op", capture):
        yield check
    assert not signed
