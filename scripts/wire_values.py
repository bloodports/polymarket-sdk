"""Cross-check the subset defined by Python enums, Literals and tagged unions."""
from dataclasses import asdict
from enum import Enum
from importlib import import_module
import json
import re
from pathlib import Path
from typing import get_args, get_origin, Literal
from types import SimpleNamespace
from unittest.mock import patch

from polymarket._internal.actions.relayer import gasless
from polymarket.errors import UserInputError

from polymarket.environments import PRODUCTION
from polymarket._internal.wallet import signature_type_for
from polymarket.models.perps import position_snapshots as snapshots

ROOT = Path(__file__).resolve().parents[1]
MODULES = {
    "_internal.actions.gamma": "CommentParentEntityType SearchSort",
    "_internal.wallet": "SignerType WalletType",
    "errors": "TradingRestriction",
    "models.clob.account": "AssetType",
    "models.clob.notifications": "NotificationType",
    "models.clob.order_response": "OrderPostStatus OrderResponseErrorCode",
    "models.clob.orders": "OrderType",
    "models.clob.rewards": "RewardMarketSort",
    "models.collateral_return": "CollateralReturnOperationKind CollateralReturnScope",
    "models.data.common": (
        "ActivityType BiggestWinnerKind BuilderVolumeInterval ComboActivityType ComboPositionSortBy "
        "ComboPositionStatus LeaderboardWindow PositionFilterType PositionSortBy PositionStatus "
        "PriceHistoryInterval ResolutionMarketType ResolutionReporter ResolutionSettlementTimeBasis "
        "ResolutionSource ResolutionStatus SortDirection TipSide TradeFilterType TraderLeaderboardSort "
        "UserPnlFidelity UserPnlInterval"
    ),
    "models.data.tokens": "TokenModule",
    "models.gamma.common": "TeamOrdering",
    "models.gamma.market": "ComboKnownStatus MarketInstrumentKind MarketResolutionStatus ProtocolVersion",
    "models.perps.builders": "PerpsLiquidityRole",
    "models.perps.orders": "PerpsCancelOrderErrorCode PerpsLiquidationMethod",
    "models.perps.twaps": "PerpsTwapStatus",
    "models.perps.types": (
        "PerpsDepositStatus PerpsInternalTransferDirection PerpsKlineInterval "
        "PerpsKnownInstrumentCategory PerpsKnownInternalTransferType PerpsKnownWithdrawalStatus "
        "PerpsMarginType PerpsNotificationOrderType PerpsNotificationType PerpsOrderStatus PerpsSide "
        "PerpsSortDirection PerpsTimeInForce"
    ),
    "models.price_events": "EquityMarketStatus KnownPriceSource RealtimeErrorCode",
    "models.types": "OrderSide",
    "rfq": (
        "ComboAcceptFailureReason ComboQuoteUnavailableReason RfqConfirmationDecision RfqDirection "
        "RfqExecutionStatus RfqErrorCode RfqRejectionCode RfqRequestedSizeUnit RfqSide RfqStatus"
    ),
    "session_keys": "SessionKeyKnownScope",
    "streams._specs": "PriceProviderInput",
}
TYPESCRIPT = {
    "CollateralReturnOperationKind": "CollateralReturnKnownOperationKind",
    "PerpsCancelOrderErrorCode": "PerpsKnownCancelOrderErrorCode",
    "PriceProviderInput": "PriceProvider",
    "RealtimeErrorCode": "RealtimeKnownErrorCode",
    "RfqErrorCode": "RfqKnownErrorCode"
}
# Explicit set differences (TypeScript-only, Python-only).
DIFFERENCES = {
    "OrderResponseErrorCode": ({"insufficient_balance_or_allowance"}, {"not_enough_balance"}),
    "PriceHistoryInterval": (set(), {"all"}),
    "UserPnlInterval": (set(), {"all"}),
    "RfqSide": ({"NO"}, set()),
    "TradingRestriction": (set(), {"cancel_only"}),
}


def values(definition):
    if isinstance(definition, type) and issubclass(definition, Enum):
        return {member.value for member in definition}
    if get_origin(definition) is Literal:
        return set(get_args(definition))
    if get_args(definition):
        return set().union(*(values(t) for t in get_args(definition)))
    raise TypeError(f"not a finite value type: {definition!r}")


def collect():
    found = {}
    for module, names in MODULES.items():
        source = import_module("polymarket." + module)
        for key in names.split():
            group = TYPESCRIPT.get(key, key)
            if group in found:
                raise ValueError(f"duplicate mapping: {group}")
            found[group] = values(getattr(source, key))
    marker = snapshots.PerpsPositionSnapshotMarker.model_fields["kind"]
    found["PerpsPositionSnapshotMarkerKind"] = values(marker.annotation)
    found["PerpsPositionSnapshotStatus"] = set().union(*(
        values(t.model_fields["status"].annotation)
        for t in (snapshots.PerpsPositionSnapshotSuccess, snapshots.PerpsPositionSnapshotFailure)
    ))
    return found


def deployment():
    """Python has no separate predictions URL. Check every other setting."""
    env = json.loads((ROOT / "fixtures/production.json").read_text())
    actual = asdict(PRODUCTION._config)
    if env["name"] != PRODUCTION.name:
        raise AssertionError("deployment name")

    def snake(fields):
        return {re.sub(r"(?<!^)([A-Z])", r"_\1", k).lower(): v for k, v in fields.items()}

    expected = {
        "chain_id": env["chainId"], "rpc_url": env["rpc"],
        "wallet_derivation": snake(env["walletDerivation"]), **snake(env["contracts"]),
        "gamma_url": env["gamma"]["rest"], "data_url": env["data"]["rest"],
        "relayer_url": env["relayer"]["rest"], "clob_url": env["clob"]["rest"],
        "clob_market_ws_url": env["clob"]["market"]["ws"], "clob_user_ws_url": env["clob"]["user"]["ws"],
        "perps_url": env["perps"]["rest"], "perps_ws_url": env["perps"]["ws"],
        "realtime_ws_url": env["realtime"]["ws"], "sports_ws_url": env["sports"]["ws"],
        "rfq_url": env["combos"]["rest"], "rfq_quoter_ws_url": env["combos"]["ws"],
        "builder_gateway_url": env["combos"]["builderGateway"]["rest"],
        "collateral_return_url": env["combos"]["collateralReturn"]["rest"],
        "rfq_quoter_ws_headers": None, "realtime_ws_headers": None,
        "relayer_max_polls": env["relayerMaxPolls"], "relayer_poll_frequency_ms": env["relayerPollFrequencyMs"],
    }
    if actual != expected:
        raise AssertionError(f"deployment drift: {sorted(k for k in actual.keys() | expected.keys() if k not in actual or k not in expected or actual[k] != expected[k])}")


def metadata():
    # Stop at the submission boundary. This object cannot sign or send.
    ctx = SimpleNamespace(api_key=object(), wallet_type="GNOSIS_SAFE")
    for row in json.loads((ROOT / "fixtures/gasless_metadata.json").read_text()):
        with patch.object(gasless, "submit_gasless_with_retry_sync") as boundary:
            try:
                gasless.prepare_gasless_transaction_sync(ctx, calls=[object()], metadata=row["text"] * row["repeat"])
            except UserInputError as exc:
                if row["accepted"] or "metadata" not in str(exc):
                    raise
                boundary.assert_not_called()
            else:
                if not row["accepted"]:
                    raise AssertionError("Python accepted oversized metadata")
                boundary.assert_called_once()


def type_only_enums():
    """Compare declarations that the JS client only exports as types."""
    from polymarket._internal.actions import session_keys
    from polymarket._internal.actions.relayer import approvals
    from polymarket.models.clob import account, relayer
    from polymarket.models.gamma import clarification, comment, market
    from polymarket.models.perps import types as perps
    from polymarket.session_keys import SessionKeyKnownScope

    data = json.loads((ROOT / "fixtures/type-values.json").read_text())
    finite = {
        "MarketClarificationState": clarification.MarketClarificationState,
        "PerpsPnlInterval": perps.PerpsPnlInterval,
        "PerpsTpSlKind": perps.PerpsTpSlKind,
        "PerpsTpSlScope": perps.PerpsTpSlScope,
        "RelayerAuthorizeSessionSignerStatus": session_keys._AuthorizeSessionSignerStatus,
        "RelayerRevokeSessionSignerStatus": session_keys._RevokeSessionSignerStatus,
        "RelayerTransactionState": relayer.RelayerTransactionState,
        "RelayerTransactionType": relayer.RelayerTransactionType,
        "SessionSignerKnownScope": SessionKeyKnownScope,
        "TradeStatus": account.TradeStatus,
        "UmaResolutionStatus": market.UmaResolutionStatus,
    }
    if data.keys() != finite.keys() | {"ApprovalStandard", "ReactionType"}:
        raise AssertionError("Unexpected type-only enum families")
    for group, definition in finite.items():
        expected = set(data[group].values())
        if group == "TradeStatus":
            expected = {account._normalize_trade_status(v) for v in expected}
        if values(definition) != expected:
            raise AssertionError(f"Different Python representation for {group}")

    # The remaining three values are accepted by Python response parsers.
    # Neither field has a finite Python enum or Literal of its own.
    for value in data["ReactionType"].values():
        result = comment.Reaction.model_validate({"id": "r", "reactionType": value})
        if result.reaction_type != value:
            raise AssertionError("Python reaction type")
    config = PRODUCTION._config
    tokens, operators = approvals._required_trading_approvals(config)
    wallet = "0x" + "17" * 20
    standards = data["ApprovalStandard"]
    rows = [
        {"standard": standards["Erc20"], "token": a.token_address, "spender": a.spender,
         "amount": "max", "approved": True} for a in tokens
    ] + [
        {"standard": standards["Erc1155"], "token": a.token_address, "spender": a.operator,
         "approved": True} for a in operators
    ]
    state = approvals._parse_indexed_trading_approvals(
        {"address": wallet, "chain_id": config.chain_id, "contracts": rows}, wallet=wallet, config=config
    )
    if not tokens or not operators or not state.is_fully_approved:
        raise AssertionError("Python approval standards")
    print(f"{sum(len(data[g]) for g in finite)} type-only members match Python sets, 3 more pass response parsers")


def compare():
    type_only_enums()
    deployment()
    metadata()
    fixture = json.loads((ROOT / "fixtures/values.json").read_text())
    actual = collect()
    # Python's wallet type is a string. Compare names first, then compare
    # the numeric identity used in signatures for each concrete wallet.
    wallet = fixture["WalletType"]
    if actual["WalletType"] != set(wallet):
        raise AssertionError("Python wallet types")
    actual["WalletType"] = {signature_type_for(name) for name in wallet}
    for name, tag in wallet.items():
        if signature_type_for(name) != tag:
            raise AssertionError(f"signature mapping for {name}")
    actual["SignatureType"] = set(actual["WalletType"])
    skipped = {"GatewayKnownErrorCode", "PerpsInstrumentType", "WebSocketKnownCloseCode"}
    if set(fixture) - skipped != set(actual):
        raise AssertionError(f"missing or surplus comparisons: {(set(fixture) - skipped) ^ set(actual)}")
    count = 0
    for name, other in actual.items():
        expected = set(fixture[name].values())
        delta = (expected - other, other - expected)
        if delta != DIFFERENCES.get(name, (set(), set())):
            raise AssertionError(f"changed Python values for {name}: {delta}")
        count += len(expected & other)
    print(f"{count} common values in {len(actual)} Python families, {len(DIFFERENCES)} reviewed differences")


if __name__ == "__main__":
    compare()
