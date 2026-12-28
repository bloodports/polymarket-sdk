"""Cross-check TS's generic operation using Python's signed transport and public iterator."""
import asyncio
import json
from pathlib import Path
import sys

from polymarket._internal.perps_session import _parse_session_ack
from polymarket.errors import RequestRejectedError, TransportError, UnexpectedResponseError
from session_socket import replay


async def dispatch(s, conn, row):
    p = row["params"]
    # Python only exports typed commands. Keep its actual signer and frame codec
    # for the untyped command with expiry and use update_margin where available.
    if "expiresAt" in p:
        await s._send_signed_command(p["op"], parse=_parse_session_ack, expires_at=p["expiresAt"],
                                     timeout_message="fixture missing response")
    else:
        op, (iid, amount) = p["op"]
        assert op == "updateMargin"
        await s.update_margin(instrument_id=iid, amount=amount)
    if "select" in row:
        for _ in range(len(row.get("prefix", [])) + 1):
            event = await asyncio.wait_for(anext(s), timeout=1)
            if event.type.replace("builder_fill", "builderFill") == row["select"]:
                return event
        raise AssertionError("event missing from iterator")


async def main():
    for row in json.loads(Path("fixtures/session_events.json").read_text()):
        try:
            event, digest = await replay(row, dispatch)
        except (RequestRejectedError, TransportError, UnexpectedResponseError) as error:
            if isinstance(error, RequestRejectedError):
                failure = "rejected"
            else:
                assert isinstance(error, UnexpectedResponseError) or "unexpected response" in str(error)
                failure = "schema"
            assert failure == row.get("failure")
            if "--fields" not in sys.argv:
                print(row["operation"], failure)
            continue
        assert "failure" not in row
        assert digest == row["hash"]
        if "--fields" in sys.argv:
            if event is not None:
                print(json.dumps({"operation": row["operation"], "value": event.model_dump(mode="json")}))
        else:
            kind = event.type.replace("builder_fill", "builderFill") if event else "ack"
            print(row["operation"], digest, "ok", kind)


asyncio.run(main())
