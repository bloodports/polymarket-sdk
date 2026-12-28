# Wallet operations

Start with `Contracts.polygon()` and the **funding wallet**. Keep the signer separate. For a deposit wallet these are usually different addresses. Most applications that inspect a wallet only need `Http`, a read-only `ChainReader` and an `EthereumHash` implementation. A wallet signature alone does not grant the SDK permission to send a transaction.

## Pick the narrowest interface

| Task | Inspect | Execute only after authorization |
| --- | --- | --- |
| Check a wallet's trading approvals | `Client.trading_approvals(.Some(address))` or `client.trading_approvals()` on an authenticated client | `setup_trading_approvals` |
| Transfer ERC-20 or change allowances | `Call.transfer`, `Call.approve`, `Call.approve_all` | `transfer_erc20`, `approve_erc20`, `approve_erc1155_for_all` |
| Split, merge or redeem positions | `prepare_position_change`, `prepare_multiple_merges`, `prepare_redemption` | `split_position`, `merge_positions`, `merge_multiple_positions`, `redeem_positions` |
| Convert or reorganize negative-risk positions | `prepare_convert`, `prepare_horizontal_split`, `prepare_horizontal_merge` | `convert`, `horizontal_split`, `horizontal_merge` |
| Manage delegated access | [Read the registry](account.md#base-units-builder-fees-and-session-keys) | Grant or revoke a scoped session key |

The index can lag. `TradingApprovals.missing` contains the requirements still unsatisfied, in catalog order. For an ERC-20 pair, `Approval.amount()` is the required maximum uint256 allowance. It is not the wallet's current balance. For ERC-1155 it is absent because the permission applies to all positions for that operator. `prepare_trading_approvals` checks the current chain state. **Setup can grant unlimited spending or operator permissions.** Review every token address and spender individually.

## Calls, amounts and receipts

- Use `Units.parse` with integer base units. Give each field its actual denomination. Example inputs include `"1000000"` for one token at six decimals and `"0"` for clearing an ERC-20 allowance.
- Select a market, combo or directional pair with `PositionSet`. A `RedeemTarget` identifies a market or position. The TypeScript market API forbids an amount on redemption.
- Check the returned market and condition before preparing a position call. Both outcome IDs must be present and name distinct unsigned 256-bit values. The SDK rejects a decimal ID paired with the same balance in hexadecimal. It preserves the original identifiers for display.
- A batch merge may consume a condition only once. The V2 router uses the same 31 bytes for compact and padded identifiers. The CTF adapter uses all 32 bytes, including the last one.
- Use `Call.convert(contracts, event, index, units)` or `Call.horizontal(contracts, event, .Split, units)` to encode negative-risk calldata without a wallet. `NegativeRiskEvent.parse` accepts a bytes29 protocol event or its zero-padded bytes32 form. Indices run from zero through `event.arity()` inclusive. That last index denotes Other. A horizontal operation covers every condition, including Other.
- Keep transaction metadata at or below 500 Unicode code points. A single `🩸` counts once. Combining marks count separately. Keep all secrets out of the label.
- `execute_transaction` validates the batch before dispatch. Direct EOA execution is sequential. It confirms each preceding call, then returns the last handle. A later failure cannot undo an earlier confirmed transaction. A relayed wallet receives one batch.
- Read `TransactionHandle.relayer_id()` for the optional relay ID. A direct transaction has a chain hash immediately. A relayed one may acquire a hash upon confirmation. Reconcile uncertain outcomes before issuing another command.

## Review a gasless operation

Use `Transfer.prepare`, `Approve.prepare`, `ApproveAll.prepare` or `prepare_perps_deposit` to build an inspectable `Transaction`. A prepared batch is a linear value in Blood. It has a single owner and cannot be cloned. An inspection function needs no network, clock or signing capability.

```blood
pub fn preview(tx: polymarket.Transaction, c: polymarket.Contracts) -> polymarket.Transaction fails { polymarket.Error } {
    let pending = tx.prepare_gasless(c)?
    defer pending.discard()
    pending.review()
}
```

For a stored collateral plan, use `polymarket.prepare_plan_execution(c, wallet, plan)?`. This checks the wallet, chain and calls. Confirm `plan_hash()`, `plan_scope()` and `review().calls` against the user's instructions. A standalone review can always end with `discard()`.

Only the application can authorize execution. A call to `execute()` consumes the pending value, including on failure. Linearity prevents accidental reuse of the same handle. It cannot stop the host from preparing a separate one from the same input. Reconcile timeouts and lost responses before taking further action. Discarding a local review has no effect on a submitted request.

## Reproduce the checks

These suites use synthetic signer responses, intercepted HTTP and deterministic RPC replies. No chain access is required. Run `blood --frozen run discover.wallet_approvals.main` for one suite, or follow [the comparison instructions](../CONTRIBUTING.md) to run all pinned clients.

| Evidence | What the check observes |
| --- | --- |
| [Wallet calls](../fixtures/wallet_calls.json) and [EOA batches](../fixtures/wallet_batch.json) | Targets, calldata, value, metadata limits, absent relay IDs, confirmation order and deposit-to-perps encoding |
| [Trading approvals](../fixtures/wallet_approvals.json) | Index identity, all token and spender pairs, amounts, implicit wallet selection, reversed RPC batch replies, malformed responses and zero writes on an invalid result |
| [Position changes](../fixtures/wallet_positions.json) and [merge batches](../fixtures/wallet_merges.json) | CTF, V2, combo, directional and batch validation paths, including incompatible inputs |
| [Negative risk](../fixtures/negative_risk.json) | Prepared and dispatched selectors, condition indices, amount and explicit metadata |
| [Relays](../fixtures/wallet_relay.json) | Deposit, Safe and proxy envelopes, target routes, nonce reconciliation, refusal and failed confirmation |

The relay tests verify the SDK's serialization and state transitions with mock services. They cannot establish current on-chain deployments or the availability of any specific wallet service.

## Read a plan before executing it

`plan_collateral_return(w)` requests a combo plan. The optional second argument selects directional collateral return. `plan_directional_split(w, max_spend, market)` requires an owner signer, a gasless wallet, a positive maximum spend no greater than one billion pUSD and at most six fractional digits. The optional market is a directional condition. The SDK derives its event ID.

Use `PlanReport` to inspect the proposed wallet, chain, net collateral movement, consumed and created positions, source merges and ordered router calls. The block number is an exact integer. The API encodes operation and position amounts in millionths and the SDK decodes them to decimals. Use `operation_kind()` for matching known variants. Review unknown kinds and truncated results before deciding whether the plan is acceptable.

| Capability | Behavior |
| --- | --- |
| `polymarket_native.PlanQueries` | One planning request with a 120-second deadline |
| `RetryingPlanReads(.None)` with `polymarket_native.PlanTransport`, `ReadDelay.Scoped`, `RateUpdates.Ignore` and a gateway provider | Read retries with the endpoint deadline. Use `.Some(policy)` to override the read settings. Only the two planning paths are eligible. |
| `execute_plan` | Separate opt-in execution of the reviewed `report.plan`. Also covers the deprecated `executeCollateralReturnPlan` spelling. No automatic execution on a planning response. |

Execution checks the wallet, chain, call count, zero native currency value and, for directional plans, the configured router address. **Review the destination and calldata of each call independently**, particularly the single combo call. A plan hash is an identifier supplied by the service. It does not establish that the transaction is safe.

[Plan comparisons](../fixtures/wallet_plans.json) cover successful combo, directional and directional split outputs, including individual merge sources and block numbers beyond JavaScript's safe integer range. They also cover invalid budgets, malformed responses, wrong chains and mismatched wallets. Cases 60–77 of [the read policy suite](../fixtures/read_policy.json) check both POST routes against the TypeScript client's request options and cancellations.
