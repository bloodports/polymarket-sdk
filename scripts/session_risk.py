"""Cross-check margin and leverage at the Python session boundary."""
import asyncio
import json
from pathlib import Path
import sys

from polymarket.errors import RequestRejectedError, TransportError, UnexpectedResponseError, UserInputError
from polymarket.models.perps.requests import PerpsLeverageUpdate
from perps_oracle import snake
from session_socket import replay, unpack


async def dispatch(s, conn, row):
    op, params = row["operation"], unpack(row["params"])
    try:
        if op == "updateLeverages":
            params["updates"] = [PerpsLeverageUpdate(**unpack(x)) for x in params["updates"]]
        return await getattr(s, snake(op))(**params)
    except UserInputError:
        return "invalid"
    except RequestRejectedError:
        return "rejected"
    except UnexpectedResponseError:
        return "schema"
    except TransportError as error:
        assert "unexpected response" in str(error)
        return "schema"


def label(v):
    if v.status == "ok":
        return f"ok {v.instrument_id} {v.leverage} {str(v.cross_margin).lower()}"
    return f"err {v.instrument_id} {v.error}"


async def main():
    for row in json.loads(Path("fixtures/session_risk.json").read_text()):
        result, digest = await replay(row, dispatch)
        if row.get("hash"):
            assert digest == row["hash"]
        if result is None or isinstance(result, str):
            items = []
        else:
            items = result if isinstance(result, tuple) else (result,)
        if "--fields" in sys.argv:
            if row.get("compareFields"):
                assert items
                for item in items:
                    print(json.dumps({"operation": row["operation"], "value": item.model_dump(mode="json")}))
        else:
            text = " | ".join(map(label, items)) if items else result or "ok"
            print(row["operation"], digest or "-", text)


asyncio.run(main())
