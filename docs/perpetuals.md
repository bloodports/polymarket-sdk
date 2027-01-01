# Experimental perpetuals

Use the perpetuals API for linear contracts. Price and quantity are exact
decimals. Rates, cash flows and PnL can be signed. Do not feed a perpetual
price through the prediction-market probability type.

## Public reads

| Need | Blood call | Result and invariants |
| --- | --- | --- |
| Discover instruments | `perps_instruments(id, category)` | Either filter can be absent. Inspect decimal places, notional limits, leverage tiers, trading restrictions, settlement, fee overrides and funding multipliers. Keep unfamiliar category names. |
| Check the exchange clock | `perps_server_time_ms()` | Public `GET /v1/info/time`. Returns Unix milliseconds with no client cache. |
| Inspect fee tiers | `perps_fees()` | Tier volume thresholds, maker and taker rates. Maker rates can be negative. `instrument_fees(id)` reads effective rates with instrument-specific volume windows. |
| Inspect depth | `perps_book(id)` | Defaults to 100. Use `PerpsDepth.check(n)` to validate 10, 100, 500 or 1,000. The response instrument must match. Retain the sequence and timestamp with the levels. |
| Join latest quotes | `perps_ticker(id)`, `perps_tickers(id)` | Two concurrent requests join by instrument ID. Open price and 24-hour volume are optional if statistics are absent. An empty single-ticker result fails. |
| Inspect the statistics response | `perps_statistics(.Some(id))`, `perps_statistics()` | Retain optional symbol, open price, volume and every OHLCV candle. Candle times are milliseconds. Use `parse_perps_statistics(body)` for a saved response. |
| Walk history | `perps_candles(cursor)`, `perps_funding(window)`, `perps_trades(cursor)` | Use `HistoryPage.next` until absent. Carry the entire cursor. An empty page can still have a continuation. |
| Check builder and registration | `perps_builder(address)`, `perps_registered(address)` | Registration, enabled and admission enabled are independent flags. Verify the fee limit before consent. |
| Inspect positions | `perps_snapshots(address, selection)` | Request up to 20 distinct active instruments and four distinct historical fills. Match each row's status before accessing a chart. The wire trade ID is a decimal string, including unsigned 64-bit values. |

### Scheduled openings

An instrument can already have a price while trading is still closed. Read the
[scheduled opening](https://docs.polymarket.com/changelog/perps) from
`Instrument.opens_at_ms`. The separate `live_ms` comes from `ui_live_time`
and controls display. Missing or null `opens_at` means the response gives no
scheduled delay.

```blood
let instruments = polymarket.perps_instruments()?
let now = polymarket.perps_server_time_ms()?
for instrument in instruments {
    let delay = instrument.opening_delay_ms(now)
    if delay > 0 { continue }
    // Refresh restrictions before using this listing. Zero only clears the time check.
}
```

The delay reaches zero exactly at the opening millisecond. Newly opened markets
start in post-only mode. Refresh the instrument and check `post_only` and
`close_only`. Keep the exchange clock separate from your local monotonic timer.

For batch results, inspect `OrderAck.rejection()` on every row. A single placement
can fail with `Error.PerpsRejected(.InstrumentNotOpen)` or
`Error.PerpsRejected(.InstrumentPostOnly)`. Neither rejection causes a retry.
See the [venue errors](https://docs.polymarket.com/perps/errors).
Keep raw acknowledgement text private.

For a saved ticker response, call `parse_perps_tickers(tickers, statistics)` with both raw response bodies. It has no transport or clock effects. The [13 join fixtures](../fixtures/perps_join.json) pass through both reference actions and the [public Blood client and parser](../examples/discover/perps_join_tests.blood). All three keep the quote order and duplicate IDs. The last statistic with the same instrument ID supplies the opening price and 24-hour volume. Both amounts stay absent if no row matches. An invalid statistic fails the entire join, including a malformed row that would have been overwritten. For a filtered single-ticker call, both reference clients take the first returned row. Blood searches for the requested ID and fails if it is missing, so an unrelated instrument cannot supply a trading signal.

The [45 statistics cases](../fixtures/perps_statistics.json) compare all retained fields and rejected shapes. The Blood result differs from the TypeScript projection in nine cases. Blood rejects invalid amounts, negative prices and volumes and a negative timestamp. It expands an exponent to its exact decimal value. Across 15 differences from Python, Blood requires the REST field names, a nonempty string for a supplied symbol, nonnegative integer IDs and timestamps, numeric trade counts and a seven-element candle tuple. Python also accepts some negative values, alternative field names, object-shaped candles and numeric coercions. Run `scripts/ci --upstreams ../ts-sdk ../py-sdk` to verify these auxiliary fixtures alongside the main comparison ledger.

See [bounded collection](checkpoints.md#perpetuals) for all 12 history readers. The [public example](../examples/discover/funding_tests.blood) takes explicit millisecond bounds and reports whether the result was truncated.

Use `PerpsRange.last_day(id)` with a supplied clock or pass explicit
`start_ms` and `end_ms`. Candles advance by interval width. Funding history
walks backward by one millisecond from the oldest item. Trades can share a
millisecond. Their cursor keeps the boundary IDs and only retreats past that
millisecond when every result is a duplicate. Persisting the time alone can
duplicate or lose fills.

Use `RetryingReads` with a scoped `ReadPolicy` for retries and per-attempt
timeouts. Snapshot queries use a read-only POST through `BatchHttp`. Read
controls and cancellation are checked against the public TypeScript client
for all three transport shapes.

## Evidence

[Public replay](../examples/discover/perps_info.blood) exercises both
successful reads and resumptions. The [failure cases](../fixtures/perps_failures.json)
go through the unified clients with intercepted HTTP. Each of the 11 actions
has an HTTP rejection and malformed response. The field comparison checks
136 distinct populated result paths including both snapshot branches and the
fee and settlement models. Registration returns a boolean directly. See the
[known differences](parity.md) for wire validation and identity checks.
The [stream guide](streams.md) covers the experimental market feed.

## Owner and proxy boundary

`open_perps_session(contracts, wallet, access, options)` is effectful. Creating
a proxy registers a key with an owner signature. Resuming verifies the external
key, checks that the registry belongs to the owner, refreshes the expiry from
the server, then authenticates the socket. Close the session on every exit.

| TypeScript concept | Blood representation |
| --- | --- |
| New credentials | `PerpsAccess.Create(CreatePerpsProxy { ... })` with optional label and a seven-day default lifetime in milliseconds |
| Saved credentials | `PerpsAccess.Resume(saved)` with `proxy`, redacted `secret` and `expires_at_ms` |
| Proxy private key | Host-owned `PerpsKeyring` and `TypedSigner`. Bind the same key store to both. Resolve by address, verify ownership in `has_proxy` and sign only for an authorized address. No private key appears in the returned credentials. |
| Builder selection | `PerpsSessionOptions.builder = .Resolve(address)` checks registration and admission. The smaller of the configured maximum and approved fee applies. Missing or zero approval omits attribution. |
| Optional receipts | `builder_fills = true` subscribes to `builderFills` separately. A rejected optional subscription produces `.BuilderFillsUnavailable`. |

Protect the proxy secret like a password. Do not log request bodies, key
material or session headers. Closing a socket leaves the proxy registered.
`revoke_perps_credentials` is a separate owner-authorized operation.
If creation was interrupted after signing, check the registry before creating
another proxy.

`transfer_perps_collateral` signs an internal transfer in decimal units. Its
optional label is unsigned and limited to 64 UTF-8 bytes.
`withdraw_from_perps` uses integer base units, an owner signature, the
wallet as destination and a timestamp in seconds. These operations can move
funds. Never retry an uncertain outcome automatically.

The [owner fixtures](../fixtures/owner_keys.json) reference synthetic key slots
and the [internal transfer fixtures](../fixtures/owner_transfer.json) cover
the TypeScript-only operation. Native tests compare typed payloads, digests,
request bodies and non-secret session state using intercepted transports.

### Inspect a proxy registry

Use `PerpsCredentialsInfo.decode(body, owner)` on saved data or
`fetch_perps_credentials_info(owner, credentials)` with an authorized
`PerpsReads` provider. Both check the account address and every key.
`registry.find(proxy)` selects the first matching address. This is metadata
only. Session resumption also verifies the private key provider and clock.

Each key carries an optional label, `expiry_wire` and `expires_at_ms`. The
server currently sends nanoseconds. Like the unified SDK, treat positive
integers above 9,007,199,254,740,991 as nanoseconds and divide by one million.
Blood floors the original integer. For example, `1700000040999999999`
becomes `1700000040999`. JavaScript number conversion can advance it to
`1700000041000`. Keep the integer token until after conversion.

The [22 boundary cases](../fixtures/proxy_expiry.json) record the exact input
and each client's projected milliseconds. A null result means the decoder
rejected that input. Blood requires a positive unsigned 64-bit JSON integer.
Python can accept zero or a negative timestamp and rejects dates outside its
datetime range. The TypeScript client can accept integral decimal and
exponent literals after JSON number conversion.

## Private account reads

Provide `PerpsReads` for account queries. Position snapshots also use
`PerpsSnapshotReads` to POST a read-only selection for the resolved owner.
The native `polymarket_native.ProxyReads` layer implements both. Bind the
proxy to the intended account. Never send these headers to a public data
host. A notification receipt changes state and requires `PerpsWrites`.

| Need | Start here | Keep on continuation |
| --- | --- | --- |
| Collateral and risk | `fetch_balances`, `fetch_portfolio`, `fetch_stats`, `fetch_account_config`, `fetch_position_snapshots` | Read monetary values with `.text()`. A missing risk snapshot is distinct from a zero-sized position. |
| Working orders and schedules | `fetch_open_orders`, `fetch_orders`, `fetch_auto_cancel_status`, `fetch_twaps`, `fetch_chases` | The order lookup accepts order ID, client ID, instrument and time bounds. Keep status strings you do not recognize. |
| Fills | `list_fills(query)` | Assign `page.next` to `query.cursor`, leaving the instrument, sort and window intact. A trade ID is an unsigned integer. Use `total_fee` once. It already includes the builder fee. |
| Transfers and funding | `list_funding_payments`, `list_deposits`, `list_withdrawals`, `list_internal_transfers` | Pass the returned continuation back unchanged. Its private overlap keys prevent duplicates at inclusive boundaries. Internal transfers recheck a single millisecond when necessary. |
| Performance | `list_pnl_history`, `list_equity_history` | Reuse the next `PerformanceQuery`. It advances by one chart interval. |
| Builder reports | `fetch_builder_approvals`, `list_builder_earnings`, `fetch_builder_earnings_summary` | Pin `as_of_sequence` for the first page and summary. Pass the server cursor to the next earnings call. Only the cursor goes on the wire. |
| Missed notifications | `list_notifications`, `fetch_unread_notifications_count` | Reuse the next `NoticeQuery`. Check `skipped_unknown`, persist the durable source sequence after processing, and opt into `mark_notifications_read` by IDs or through a timestamp and ID. |

For example, a transfer query ending at millisecond 100 can return rows at both 100 and 99. Repeating the same upper bound can be necessary to include every transfer in that millisecond. Preserve the typed cursor, including the IDs already seen. If every row repeats, the SDK reads the boundary alone. If the boundary response still reports more rows, it returns `.Pagination` instead of silently skipping transfers. [Cases 16–20](../fixtures/session_pages.json) cover repeated boundaries, a zero-width interval and timestamp zero. Cases 21–26 exercise terminal equity and PnL pages in both unified clients.

Stop on `.None`, even if the last page contained items. An empty page can
still carry a continuation. A `.Pagination` failure can mean that one
millisecond holds too many transfers for a lossless replay. Stop and
reconcile before advancing the checkpoint. Use [typed cursor handoffs](checkpoints.md#perpetuals) to preserve
filters and inclusive boundary keys across processes.

Run `blood --frozen run discover.session_pages.main` for a credential-free
replay through the [consumer code](../examples/discover/session_pages.blood).
The [account cases](../fixtures/session_reads.json) include HTTP refusals,
schema errors and exact fee calculations. The Python SDK exposes the unread
count on the notifications page. Blood also offers the TypeScript convenience
method.

## Builder consent

Only the owner can authorize a fee. The
[builder rules](https://docs.polymarket.com/perps/builder-codes.md) require
different trader and builder addresses. Use `approve_builder_fee` with
a nonnegative fixed-point rate of at most 28 fractional digits. Pass zero or
use `revoke_builder_fee` to revoke. With no explicit address, both use the
session's configured builder. Revoking another builder leaves the current
attribution in place. Earlier orders retain their recorded fee terms.

Blood checks the returned trader, builder, version and rate before applying a
grant. It uses the highest version when a read contains overlapping records
for one builder, as Python does. The TypeScript client uses the first match.
Conflicting grants at the same version fail validation. A lost receipt can
mean consent changed on the server. Blood clears the cached rate for that
builder on dispatch. After an uncertain response, use
`fetch_builder_approvals` for the target address and
`refresh_builder_fee()` to refresh the configured builder by reading the
cap and grant. Do not retry the signature automatically.

The [consent replay](../fixtures/session_consent.json) checks six receipt
fields, signed operation bytes, effective terms and error classes without
a private key.

## Schedules, cancellations and ambiguous responses

A chase or TWAP is a server-side instruction. A successful create returns a
`ScheduleReceipt` with the schedule ID and acceptance timestamp in milliseconds.
It does not prove execution. If the response is lost, inspect `fetch_twaps`,
`fetch_chases`, working orders and fills before deciding whether to retry.
An active schedule disappearing can mean completion or cancellation.

| Action | Values to supply |
| --- | --- |
| `create_chase` | `ChaseInput` with a positive quantity. Use an absolute maximum distance or a bound of 1–1,000 basis points. Post-only defaults to true. |
| `create_twap` | `TwapInput` with a 5-minute to 24-hour duration. A nonzero interval must be at least 30 seconds and divide the duration. Set price bounds and slippage explicitly. |
| `pause_twap`, `resume_twap`, `cancel_twap`, `cancel_chase` | The accepted schedule ID. Control operations preserve earlier fills. |
| `cancel_all_orders` | Optional instrument ID. Omitting it broadens the cancellation to the whole account. |
| `arm_auto_cancel`, `disarm_auto_cancel` | Arm at least 5 seconds ahead of the clock. Check the echoed deadline. Handle `.PerpsRejected(.AutoCancelDailyLimit)` separately and check `fetch_auto_cancel_status`. |

For schedule inputs such as `"2.5e-6"`, `Decimal.parse_schedule` expands
the digits without binary floating point. The normalized amount must fit a
96-bit coefficient and at most 28 fractional digits. Keep command expiry
separate from the schedule duration or auto-cancel deadline.

The experimental TypeScript helper `executeDeleteCommand` accepts a path,
a signed operation and a Zod validator. In Blood, select a `PerpsDelete`
action to bind the path and operation together, then supply a typed decoder
to `execute_delete_with`. Use `execute_delete_command` for the default
acknowledgement check. Only supported trade routes can carry proxy headers.
The [offline consumer](../examples/discover/session_rest.blood) exercises
these methods with synthetic signatures, including unsuccessful responses.

## Private socket lifecycle

1. Use `connect_perps` to authenticate and subscribe with a saved proxy, or
   use `open_perps_session` to handle the owner and proxy workflow as well.
   Use `defer session.close()` as soon as the session opens. The compiler
   prevents cloning the session. Move it to one owner or pass a mutable
   borrow to a function in the same scope.
   `PerpsSession.new` creates a disconnected handle for REST reads and
   explicit setup. Call `session.connect()` before the first `next()`. A
   first read cannot resolve builder terms and returns `.Transport` without
   sending any frames. Repeating `connect()` on a connected handle is safe.
2. Drive the socket with `next(timeout_ms)` in a scoped task. Each command
   and read takes exclusive access to the session. A pending command also
   drives reads. Keep polling between commands so the SDK can send the
   25-second ping and detect a stale connection after 65 seconds of silence.
   The native provider closes sockets that remain when its scope exits.
3. Match `.Update(info, payload)` for account changes. A zero event horizon
   decodes to `info.event_ms == .None`. Use `event_type()` or pattern match
   the typed variant. The optional `session.gateway_pod()` is diagnostic
   metadata for the current connection only.
4. On `.SequenceGap`, `.Reconnect` or `.ServerResync`, reconcile with a fresh
   snapshot or a durable history before acting on new state. See
   `resync_reason()`. Sequences on notifications and builder fills are
   sparse. Deduplicate by notification ID or earning ID, never by sequence
   alone. If the optional receipt subscription is rejected or expires, the
   core session stays connected and emits `.BuilderFillsUnavailable`.
   A failed transport write retires the socket and queues the same notice.
   Inspect `connected()` before further work. A disconnected session refuses
   commands before asking the signer. A later read can reconnect.
5. Check `dropped_events()` for eviction of the oldest queued events and
   `malformed_messages()` for invalid input. The default queue holds 1,024
   events. Even loss of a gap marker counts as an eviction. Backfill after
   either count increases. Direct `PerpsEvent.decode` reports schema errors.
6. Close is idempotent. Inspect `closed()` for local teardown. A session
   can be disconnected without having been closed. `connected()` records
   the local handle, and cannot prove that a peer is responsive. Broker
   credentials remain accessible after close. Delete or revoke them
   separately if required. Never log the full credential object.

The session checks authentication and required channel acknowledgements
before returning. Events interleaved with those acknowledgements enter the
reader queue only if both checks succeed. On failure, older unread events
and the eviction count survive. The first successful connection after an
initial setup failure does not emit a reconnect notice. A successful manual
reopen retains the newest events across the old and new queues up to
`capacity`, in arrival order.

Reads may reconnect within `reconnect_attempts`. A lost
command response leaves the outcome uncertain. Reconcile with the venue
before deciding how to continue. A command in flight is never re-signed on
a new socket. `Error.SocketClosed(code)` retains the peer status without
the free-form reason. Read recovery stops on a policy close (1008) and
preserves the close code if a retry budget expires during a reconnect.
Subsequent `next()` calls can drain previously authenticated events, then
return `Error.SocketClosed(1008)` without reopening, even when a command
or heartbeat encountered the close. Review the cause and call
`session.connect()` explicitly to resume. The TypeScript session schedules
reconnects whenever its own close operation has not begun.

The native session adapter checks for a queued Close before exposing a new
socket ID or writing to an already closed connection. This also applies
when one read contains a text message followed by the policy close. The
[loopback tests](../native/close_tests.blood) exercise both timings with
synthetic messages and no account. A disconnect cannot establish the
outcome of any previously sent command.

[Session cases](../fixtures/session_lifecycle.json) use a synthetic transport
and compare handshake traffic, iterator delivery and teardown. The
[overflow cases](../fixtures/perps_overflow.json) also run through Python's
bounded iterator.

### Correlating replies and events

Use `execute_command` with a typed `PerpsOp`, an acknowledgement decoder
and an optional millisecond expiry. With `execute_command_with_event`, pass
a predicate as the third argument. Install a predicate that identifies the
specific order or operation you expect. A channel name alone may also match
unrelated traffic. The result has `.response` and `.event`.

The waiter starts listening before it sends the command. An event received
first remains queued for `next()`. It cannot turn a refusal or a malformed
acknowledgement into a success. The two-second deadline for a missing event
starts after the acknowledgement. On timeout, check current state. Do not
retry the operation automatically.

Match `PerpsEvent.Update(info, payload)` for typed messages. Both timestamps
are in milliseconds. An engine horizon of zero becomes `info.event_ms == .None`.
Use `event_type()` for routing and `resync_reason()` for recovery. The
[correlation tests](../examples/discover/session_events.blood) use synthetic
keys, a fixed clock and a scripted socket. They exercise every private update
variant, server resync and a local sequence gap.

### Decode a saved acknowledgement

| Incoming payload | Decoder | Decision |
| --- | --- | --- |
| Single command | `PerpsCommandAck.decode(body)` | Use `.check()` to reduce a private reason to a safe error. |
| Session handshake or subscription | `PerpsCommandAck.session(body)` | Validate a single reply or every element of a nonempty array. Select the first rejection. |
| Individual post result | `OrderAck.decode_post(body)` | Success requires an order ID. A refusal retains the client ID for correlation and drops any exchange ID or attribution. |
| Individual cancel result | `OrderAck.decode_cancel(body)` | A rejected cancel requires a nonempty code. Match supplied IDs to the original request before retry decisions. |

An order acknowledgement describes one item. Successful parsing alone does
not imply acceptance. Check `status()`, then reconcile ambiguous outcomes.
Do not log an order's `error` field or raw command response.

The [54 saved replies](../fixtures/perps_ack.json) compare Blood to the
TypeScript schemas and record Python's projection separately. Each result
lists status, order ID, client ID, builder rate and rejection text. A dash
marks an absent field. Null means schema rejection. Python accepts some
coerced identifiers, normalizes empty error messages and may retain more
fields on refusal. Blood follows TypeScript here. A signed
`ReportedBuilderTerms.fee_rate` from the exchange cannot be reused as the
unsigned `PerpsBuilderTerms.fee_rate` in a request.

### Margin and leverage

- `update_margin(instrument_id, amount)` takes a `SignedAmount`. Preserve
  the sign and supplied decimal places. They are part of the signed bytes.
- `update_leverage(q)` returns a typed `Leverage` on success. Its fields
  are `instrument_id`, `value` and `cross`. A mismatched response is a schema
  failure. Re-read the configuration before assuming any change.
- `update_leverages(updates)` accepts one to 100 distinct instruments with
  unsigned 32-bit IDs and positive 32-bit leverage. Results follow request
  order. Match every `LeverageUpdate` as `.Applied(q)` or
  `.Rejected { instrument_id, reason }`. The reason `internal_error` leaves
  the outcome uncertain. A request-wide rejection fails the whole call.

The [replay](../fixtures/session_risk.json) includes a fractional debit of
one quintillionth, a credit beyond the precise integer range of binary64,
a partial batch and a reordered response.

### Safe cancellation and partial results

Use `cancel_order(.Exchange(id))` or `cancel_order(.Client(coid))`. The
batch method `cancel_orders(keys, options)` requires a nonempty vector of
one identifier type. A command refusal and an individual rejection have
different outcomes. A successful call can include rejected items.

1. For a first-attempt error, inspect the typed failure. A transport loss
   leaves execution uncertain. The SDK never repeats a lost first attempt.
2. On return, **check `report.interrupted` first**. When present, it
   contains the failure and zero-based `pending_indexes` in the original
   input. Their last replies are historical. Reconcile those orders before
   deciding what to do next.
3. Inspect `report.results`, a single `OrderAck` or a vector in input order.
   Each exposes `status()`, optional IDs and an optional `error` string.
   Treat unfamiliar rejection codes as final for that call.
4. Only `order_in_flight` enters another attempt. The default allows four
   attempts total and two seconds before starting retries, with full
   jitter from a 100 ms base up to 1 s. The command expiry can shorten
   that window. Set `max_attempts: 1` to disable retries.
5. For a separate stop signal, pass `signal: .Some(source.token())` from
   a live `std.tasks.CancelSource`. Before dispatch the call fails with
   `.Cancelled`. Between attempts the last results are retained. The signal
   does not withdraw a request already sent. Close the source after use.

The [scripted cancellation cases](../fixtures/session_cancel.json) check the
signed IDs on every attempt. For `[11, 22, 33, 44]`, the next two subsets
are `[22, 44]` and then `[22]` when only those IDs remain in flight.

### Entry orders and exits

Choose a `PerpsPolicy` for the order. The variant controls which fields
can appear in the signed tuple.

| Policy | Limit price | Other fields |
| --- | --- | --- |
| `.Gtc` | Required | `post_only` |
| `.Gtd` | Required | `post_only` and `expiry_ms`, strictly in the future, at most 18,446,744,073,709 |
| `.Ioc`, `.Fok` | Optional | No post-only flag |

A GTD deadline controls how long a resting order lives. The optional
`expires_at_ms` argument applies to the signed command. Keep those separate.

- `PerpsOp.create_orders` prepares bytes without submitting anything.
  Inspect `.body()` and `.message_pack()` with offline fixtures. Omitted
  fields do not introduce a nil slot in the signed payload.
- `post_orders` returns one `OrderAck` for each input, with rejected entries
  retained in place. Check every item. The method does not wait for fills.
- `place_order` joins a successful acknowledgement with the first matching
  order update. Supply a 32-character lowercase hexadecimal `ClientOrderId`
  for reconciliation. Omitting it generates 16 bytes through `std.sys.Random`.
  Inspect `.order.status`, `.filled`, `.resting` and any `.exits`. Placement
  does not imply a fill.
- `place_position_tp_sl` reads the current position. It sells to close a
  long and buys to close a short. A missing or flat position prevents a
  command. A missing quantity requests a full close. An explicit quantity
  must be positive with a 96-bit coefficient and at most 28 decimal places.

Use `ExitOrders` with at least one leg. A fixed take-profit or stop-loss
can specify a limit on an attached leg. Attached legs inherit the entry
quantity. A trailing stop-loss takes 10 through 2,000 basis points and an
optional positive activation price. Exit legs are reduce-only and can
carry the same builder terms as the entry.

If the command times out, returns a partial acknowledgement set or
disagrees with an update, reconcile by client ID and check the position
before taking any further action. The [offline replay](../examples/discover/session_orders.blood)
uses a scripted socket and a synthetic signature for every case.
