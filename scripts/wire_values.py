"""Cross-check the subset defined by Python enums, Literals and tagged unions."""
from enum import Enum
from importlib import import_module
import json
from pathlib import Path
from typing import get_args, get_origin, Literal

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


def compare():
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
