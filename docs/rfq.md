# Combo quotes and maker sessions

The [requester replay](../examples/discover/rfq_requests.blood) and
[maker replay](../examples/discover/rfq_ws.blood) use synthetic identities, local
transports and fixed signatures. Both exercise the public API without a wallet
connection. Do not send fixture messages to a live exchange.

## Requester

| Step | Blood entry point | Check before continuing |
| --- | --- | --- |
| Define the legs | `ComboRequest.from_legs(ids, intent)` | Use 2–50 distinct decimal position IDs. Leading zeros are insignificant. The outcome is YES. Use `.Buy(notional)` or `.Sell(shares)` with up to six decimal places. |
| Ask for a price | `request_combo_quote(wallet, request)` | Match `.Unavailable` separately from transport errors. Inspect the returned price, maker and taker amounts, total required, optional net proceeds, builder and expiration in milliseconds. |
| Authorize acceptance | `accept_combo_quote(contracts, wallet, quote)` | This signs and can commit funds with a real provider. Supply an owner signer. The SDK can retry the identical signed acceptance once after an interrupted request, timeout or schema failure. |
| Inspect progress | `fetch_rfq_status(wallet, id)` | Retain the RFQ ID across interruptions. An unknown status preserves the wire label. |
| Wait for settlement | `wait_for_combo_fill(wallet, id, timeout_ms, poll_ms)` | Default timeout is 30 s with 1 s polling. Only FILLED or CONFIRMED with a transaction hash yields `.Filled`. On timeout, reconcile by ID before considering any new action. |

Acceptance waits for the maker using a separate 30 s budget with 500 ms polling.
Check settlement separately. A declined maker, expired window or execution
failure can return a typed failure even on HTTP success.

### Reconcile an unknown outcome

Stop on `Error.CommandUncertain { status, code: .RfqOutcomeUnknown }`. Retain
the RFQ ID and check its status with a separate read. Do not retry acceptance,
request a replacement quote or infer that the maker declined. A transport
failure without a gateway code can also leave the final outcome in doubt.

The [35 offline comparisons](../fixtures/rfq_uncertain.json) put seven response
shapes through the same acceptance at HTTP 200, 202, 400, 429 and 502.
The mock transport checks every signed body. Each SDK signs once. These
are synthetic conflicts and malformed inputs, with no claim that the
live service emits them.

| Reply | Pinned TypeScript and Python | Blood |
| --- | --- | --- |
| 200 or 202 with an unparseable status and an explicit unknown outcome | Retry once with identical bytes in 12 cases | Return the unknown outcome after one attempt |
| 200 or 202 reporting both failure and uncertainty | Report terminal failure | Require reconciliation |
| 429 reporting uncertainty | Report a rate limit | Require reconciliation |
| 400 or 502 with one or more error fields | Python retains the code on three inputs. Other inputs yield a rejection or expiry. | Check each error field before classifying a rejection |

The output columns are the operation, HTTP status, number of acceptance
attempts and normalized result. The initial quote request is excluded
from that count. Compare the [TypeScript](../fixtures/rfq_uncertain-ts.txt)
and [Python](../fixtures/rfq_uncertain-py.txt) results with this local run.

```bash
blood --frozen run discover.rfq_uncertain.main
scripts/lookup rfq_uncertain:1:ts --one --json
scripts/differences rfq_uncertain:1 --json
```

For status reads, bind only `RfqStatusReader` with `polymarket_native.RfqStatus`.
The two POST operations have distinct capabilities. The native `QuoteRequests`
and `QuoteAcceptances` layers take builder credentials. Use
`BuilderQuoteRequests` and `BuilderQuoteAcceptances` with an external
`BuilderSigner` to delegate that proof. Account authorization is still required.

## Maker

Open one authenticated socket with `open_rfq_session`. Arrange `close()` on
every exit. The session owns its connection and cannot be cloned. Move it
to the task that drives it. A mutable session serializes commands. Read business events via
`next(timeout_ms)` and inspect the request, its deadline and requested units.
`QuoteRequest.terms(offer)` computes the asset, direction, size, price and amounts
without signing. A collateral quote buys and an inventory quote sells. The
complementary outcome may be required. Explicit sizes above 9,007,199,254,740,991
millionths are rejected for TypeScript wire compatibility.

`quote` can sign a binding offer. Use the resulting reference for
`cancel_quote` or `respond_to_confirmation`. Only matching acknowledgements
complete commands. Business events received while waiting are queued in arrival
order. A full queue (1,024 by default), cancellation or connection failure closes
the socket. An idle read returns `.None`. A peer close on the native transport
returns `Error.SocketClosed(code)`. Only the status travels with the error.
This includes a Close delivered with the upgrade response or a message
immediately before another write. The adapter retires that socket ID.
Reconcile an earlier request before resending it.
After a disconnect, reconcile pending
requests, then explicitly reconnect. The library never automatically resends
maker commands.

WebSocket command errors use status zero. The SDK keeps known codes and
short uppercase identifiers. It replaces free text in a rejection code
with `REQUEST_FAILED`. The unsolicited execution event still carries the
gateway's business status. Treat its details as untrusted data and keep
them out of logs.

## Offline evidence

The [72 requester cases](../fixtures/rfq_requests.json) check the two independent
authorization proofs, sorted legs, amount limits, retry identity and terminal
outcomes. The [34 session cases](../fixtures/rfq_ws.json) check authenticated
frames, both quote sources, stale acknowledgements, each confirmation decision,
execution updates and repeated close. See [the comparison notes](parity.md) for
different expiry error text, future status handling and the Python size limit.
These tests establish behavior for the fixture inputs only.

Use `error.rfq_code()` on `Error.RfqRejected`, `RfqProblem.known_code()` on a status response or `QuoterProblem.known_code()` on a socket rejection. The last uses the smaller quoter code set. Each returns `.None` on unrecognized values. Cases 71 and 72 verify the distinct `PRICE_E6_NOT_POSITIVE` and `SIZE_E6_NOT_POSITIVE` responses through the public requester. TypeScript lists both codes in its bindings but returns `REQUEST_FAILED` from the requester for these two responses. Python and Blood retain the precise codes. The fallback still rejects unfamiliar numeric strings.
