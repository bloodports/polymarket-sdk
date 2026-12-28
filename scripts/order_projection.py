"""Canonical consumer-facing models for the two order comparison suites."""
from dataclasses import asdict
import json
import re


def placement(r):
    if r.ok:
        data = dict(ok=True, orderId=r.order_id, status=r.status, makingAmount=f"{r.making_amount:f}",
                    takingAmount=f"{r.taking_amount:f}", tradeIds=r.trade_ids, transactionsHashes=r.transactions_hashes)
    else:
        data = dict(ok=False, code=r.code, message=r.message)
    return data


def portable(order):
    data = {re.sub(r"_(.)", lambda m: m[1].upper(), key): value for key, value in asdict(order).items()}
    for key in ("makerAmount", "takerAmount", "salt", "timestamp"):
        data[key] = str(data[key])
    if not data["postOnly"]:
        del data["postOnly"]
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
