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
- Keep transaction metadata at or below 500 UTF-16 code units. An emoji can use two. Keep all secrets out of the label.
- `execute_transaction` validates the batch before dispatch. Direct EOA execution is sequential. It confirms each preceding call, then returns the last handle. A later failure cannot undo an earlier confirmed transaction. A relayed wallet receives one batch.
- Read `TransactionHandle.relayer_id()` for the optional relay ID. A direct transaction has a chain hash immediately. A relayed one may acquire a hash upon confirmation. Reconcile uncertain outcomes before issuing another command.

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
