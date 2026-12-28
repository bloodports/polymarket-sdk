"""Saved replies through Python's order and session response parsers."""
import json
from pathlib import Path

from polymarket._internal.perps_session import _CANCEL_RESULT_ADAPTER, _parse_session_ack
from polymarket.errors import RequestRejectedError
from polymarket.models.perps.orders import PerpsPostOrderAck


def parse(case):
    payload = case["reply"]
    try:
        if case["kind"] == "command":
            try:
                _parse_session_ack(payload)
            except RequestRejectedError as err:
                return ["err", "-", "-", "-", str(err)]
            return ["ok", "-", "-", "-", "-"]
        if case["kind"] == "post":
            result = PerpsPostOrderAck.model_validate(payload)
        elif case["kind"] == "cancel":
            result = _CANCEL_RESULT_ADAPTER.validate_python(payload)
        else:
            raise AssertionError("Unexpected action")
    except ValueError:
        return None
    builder = getattr(result, "builder", None)
    return [result.status, str(result.order_id) if result.order_id is not None else "-",
            result.client_order_id or "-", str(builder.fee_rate) if builder else "-",
            str(getattr(result, "error", None) or "-")]


if __name__ == "__main__":
    cases = json.loads(Path("fixtures/perps_ack.json").read_text())
    for case in cases:
        actual = parse(case)
        if actual != case["py"]:
            raise AssertionError((case, actual))
    print(len(cases), "Python perpetual acknowledgement checks")
