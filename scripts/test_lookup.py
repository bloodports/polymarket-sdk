#!/usr/bin/env python3
"""Check all agent lookups against the pinned compiler and exercise ambiguous names."""
from pathlib import Path
from copy import deepcopy
import runpy
import subprocess
import sys
import unittest

LOOKUP = runpy.run_path(str(Path(__file__).with_name("lookup")))


class LookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(LOOKUP["catalog"]())
        cls.ts_types = list(LOOKUP["typescript_types"](cls.rows))
        cls.values = list(LOOKUP["value_catalog"]())
        cls.public = list(LOOKUP["declarations"](cls.rows))

    def find(self, term, group=None, effect=None):
        return LOOKUP["select"](self.rows, term, group, effect)

    def test_pinned_origin_spelling_round_trips_including_shared_actions(self):
        by_name = {}
        for row in self.rows:
            for name in set(LOOKUP["qualified_origins"](row)):
                with self.subTest(name=name):
                    self.assertNotIn(name, by_name)
                    self.assertIn(name, LOOKUP["names"](row))
                    by_name[name] = row["id"]
            for lang, locations in row["origins"].items():
                self.assertEqual(bool(row[lang]), bool(locations))
                for loc in locations:
                    self.assertTrue(loc["url"].endswith("/" + loc["path"] + "#L" + str(loc["line"])))
                    self.assertRegex(loc["url"], r"^https://github.com/Polymarket/(ts|py)-sdk/blob/[a-f0-9]{40}/")
        for alias in ("createPublicClient.fetchOrderBook", "createSecureClient.fetchOrderBook",
                      "AsyncSecureClient.get_order_book", "PublicClient.get_order_book", "./actions/fetchOrderBook"):
            row, = self.find(alias)
            self.assertEqual(row["id"], "data/fetchOrderBook")
        for name, expected in [("./actions/cancelOrder", "trading/cancelOrder"),
                               ("PerpsSession.cancelOrder", "perps-session/cancelOrder"),
                               ("PerpsSession.cancel_order", "perps-session/cancelOrder")]:
            row, = self.find(name)
            self.assertEqual(row["id"], expected)
        self.assertEqual(self.find("createPublicClient.cancelOrder"), [])

    def test_declarations_preserve_receiver_annotations_and_overloads(self):
        row, = self.find("PerpsSession.cancelOrder")
        self.assertEqual(row["origins"]["typescript"][0]["annotations"], ["experimental"])
        self.assertEqual(len(row["origins"]["python"]), 3)
        self.assertEqual(len({r["line"] for r in row["origins"]["python"]}), 3)
        row, = self.find("wallet/executeCollateralReturnPlan")
        self.assertTrue(all(it["annotations"] == ["deprecated"] for arr in row["origins"].values() for it in arr))
        row, = self.find("predictions/post")
        self.assertEqual(row["origins"]["typescript"][0]["annotations"], ["experimental"])

    def test_origin_index_refuses_stale_links_and_missing_surfaces(self):
        api = runpy.run_path(str(Path(__file__).with_name("origins.py")))
        original = api["load"]()
        op = "data/fetchOrderBook"
        for field, bad in (("path", "packages/client/src/../.env.ts"), ("line", 0),
                           ("annotations", ["unknown"]), ("surface", "PerpsSession")):
            copy = deepcopy(original)
            copy[op]["typescript"][0][field] = bad
            with self.assertRaises(SystemExit):
                api["validate"](copy)
        for lang in ("python", "typescript"):
            copy = deepcopy(original)
            copy[op][lang].pop()
            with self.assertRaises(SystemExit):
                api["validate"](copy)
            copy = deepcopy(original)
            copy[op][lang].append(copy[op][lang][0])
            with self.assertRaises(SystemExit):
                api["validate"](copy)

    def test_one_accepts_only_unique_exact_matches(self):
        one = LOOKUP["require_single"]
        one(LOOKUP["select"](self.rows, "fetchOrderBook", None, None, strict=True))
        one(LOOKUP["select"](self.rows, "trading/cancelOrder", None, None, strict=True))
        with self.assertRaisesRegex(SystemExit, "No exact match"):
            one(LOOKUP["select"](self.rows, "fetchOrderBo", None, None, strict=True))
        with self.assertRaises(SystemExit) as failure:
            one(self.find("cancelOrder"))
        self.assertIn("trading/cancelOrder", str(failure.exception))
        self.assertIn("perps-session/cancelOrder", str(failure.exception))

    def test_one_reports_symbol_and_wire_alternatives(self):
        one = LOOKUP["require_single"]
        pair = LOOKUP["select_symbols"](self.public, "Error", exact=True)
        with self.assertRaisesRegex(SystemExit, "polymarket_frames.Error"):
            one(pair)
        with self.assertRaisesRegex(SystemExit, "more"):
            one(LOOKUP["select_values"](self.values, "GatewayKnownErrorCode", exact=True))

    def test_operation_context_is_scoped_to_native_declarations(self):
        row, = self.find("get_order_book")
        context = LOOKUP["contexts"](self.rows, ["get_order_book"])[0]["context"]
        types = {t["name"]: t for t in context["types"]}
        self.assertEqual(types.keys(), {"polymarket.AssetId", "polymarket.Book", "polymarket.Error", "polymarket.Http"})
        self.assertIn("polymarket.Book.best_ask", types["polymarket.Book"]["members"])
        self.assertIn("pub bids:", types["polymarket.Book"]["source"])
        self.assertIn("priv value:", types["polymarket.AssetId"]["source"])
        providers = {x["name"]: x for x in types["polymarket.Http"]["layers"]}
        self.assertIn("polymarket.RetryingReads", providers)
        self.assertEqual(providers["polymarket_native.Public"]["needs"], ["http.Client"])
        self.assertEqual(context["argv"]["test"], ["blood", "--frozen", "test", "--exact", "-k",
                                                    row["test"]["qualified_name"]])
        for script in ("fields", "parameters"):
            self.assertEqual(context["argv"][script], ["scripts/" + script, row["id"], "--json"])

    def test_contexts_preserve_order_aliases_and_type_scope(self):
        records = LOOKUP["contexts"](self.rows, ["get_order_book", "listMarkets", "data/fetchOrderBook"])
        self.assertEqual([r["id"] for r in records],
                         ["data/fetchOrderBook", "discovery/listMarkets", "data/fetchOrderBook"])
        self.assertEqual(records[0], records[2])
        self.assertNotIn("polymarket.Book", {t["name"] for t in records[1]["context"]["types"]})
        for row in self.rows:
            test = row["test"]
            self.assertTrue(test["qualified_name"].endswith("." + test["name"]))
            self.assertEqual(LOOKUP["context_for"](row, [], {})["argv"]["test"],
                             ["blood", "--frozen", "test", "--exact", "-k", test["qualified_name"]])

    def test_contexts_require_every_name_to_resolve_once_after_filtering(self):
        for query, error in (("cancelOrder", "exact matches"), ("fetchOrderBo", "No exact match"),
                             (" ", "nonempty")):
            with self.subTest(query=query), self.assertRaisesRegex(SystemExit, error):
                LOOKUP["contexts"](self.rows, ["get_order_book", query])
        with self.assertRaisesRegex(SystemExit, "listMarkets: No exact match"):
            LOOKUP["contexts"](self.rows, ["get_order_book", "listMarkets"], group="data")

    def test_public_http_requires_a_read_transport_on_every_target(self):
        classify = LOOKUP["public_http_only"]
        self.assertFalse(classify([]))
        for extra in ([], ["std.tasks.Tasks"], ["Http", "TypedSigner"], ["BatchHttp", "AccountCommands"],
                      ["Http", "Unknown"], ["AccountHttp"]):
            with self.subTest(extra=extra):
                self.assertFalse(classify([{"needs": ["Http"]}, {"needs": extra}]))
        reads = [r for r in self.rows if r["public_http_only"]]
        self.assertEqual(len(reads), 76)
        for op in ("get_order_book", "fetchOrderBooks", "perps/fetchPerpsTickers", "listMarkets"):
            self.assertEqual(len(LOOKUP["select"](reads, op, None, None, strict=True)), 1, op)
        for op in ("trading/createLimitOrder", "trading/placeMarketOrder", "wallet/mergePositions"):
            self.assertTrue(self.find(op, effect="Http"))
            self.assertFalse(LOOKUP["select"](reads, op, None, None, strict=True))
        self.assertFalse(LOOKUP["select"](reads, "subscriptions/subscribe", None, None, strict=True))

    def test_direct_types_on_every_operation_resolve_through_blood(self):
        index = {item["name"]: item for item in self.public}
        types = {}
        for row in self.rows:
            related = LOOKUP["related_types"](row, index)
            self.assertTrue(related, row["id"])
            types.update((item["name"], item) for item in related)
        emitted = LOOKUP["with_source"](list(types.values()))
        self.assertEqual(types.keys(), {item["name"] for item in emitted if item["source"]})

    def test_context_does_not_invent_external_providers(self):
        row, = self.find("perps-session/cancelOrder")
        index = {item["name"]: item for item in self.public}
        types = {r["name"] for r in LOOKUP["related_types"](row, index)}
        self.assertIn("polymarket.PerpsSession", types)
        self.assertIn("polymarket.TypedSigner", types)
        self.assertNotIn("polymarket.Clock", types)
        self.assertNotIn("polymarket.TypedSigner", LOOKUP["implementations"](index))
        custom, = self.find("./actions/prepareLimitOrderPosting")
        commands = LOOKUP["context_for"](custom, [], {})["argv"]
        self.assertEqual(set(commands), {"test"})

    def test_all_typescript_paths_have_a_compiler_checked_target(self):
        items = self.ts_types
        self.assertEqual(len(items), 1151)
        self.assertEqual(len({r["typescript"] for r in items}), 1149)
        self.assertEqual(len({e["path"] for row in items for e in row["exports"]}), 1519)
        self.assertTrue(all(entry["blood"] for entry in items))
        find = LOOKUP["select_types"]
        for term in ("FetchOrderBookRequest", "./actions/FetchOrderBookRequest",
                     "@polymarket/client/actions#FetchOrderBookRequest", "FetchOrderBookResponse"):
            result, = find(items, term, exact=True)
            self.assertEqual(result["operations"], ["data/fetchOrderBook"])
            self.assertEqual(result["blood"][0]["name"], "polymarket.fetch_book")
        book, = find(items, "@polymarket/client#OrderBook", exact=True)
        self.assertEqual(book["blood"][0]["name"], "polymarket.Book")
        self.assertEqual(find(items, "OrderBo", exact=True), [])
        self.assertIn(book, find(items, "orderbo"))
        self.assertEqual(find(items, "./actions/OrderBook", exact=True), [])

    def test_sports_migration_links_every_event_form_and_the_decoder(self):
        find = LOOKUP["select_types"]
        event, = find(self.ts_types, "./actions/SportsEvent", exact=True)
        kind, = find(self.ts_types, "SportsEventType", exact=True)
        topic, = find(self.ts_types, "SportsSubscription", exact=True)
        for row in (event, kind, topic):
            self.assertEqual(row["operations"], ["subscriptions/subscribe"])
        self.assertEqual({target["name"] for target in event["blood"]}, {
            "polymarket.SportsResult", "polymarket.SportsPatch", "polymarket.SportsScore", "polymarket.sports_event",
        })
        self.assertEqual(kind["blood"][0]["name"], "polymarket.RealtimeEvent")
        self.assertEqual(topic["blood"][0]["name"], "polymarket.Topic")

    def test_typescript_duplicates_must_be_disambiguated_by_entry(self):
        find = LOOKUP["select_types"]
        for name in ("MarketEvent", "BuilderApiKeyCreds"):
            with self.assertRaisesRegex(SystemExit, "2 exact matches"):
                LOOKUP["require_single"](find(self.ts_types, name, exact=True))
        event, = find(self.ts_types, "./MarketEvent", exact=True)
        update, = find(self.ts_types, "@polymarket/client/actions#MarketEvent", exact=True)
        self.assertEqual(event["blood"][0]["name"], "polymarket.EventSummary")
        self.assertEqual(update["blood"][0]["name"], "polymarket.MarketEvent")
        node, = find(self.ts_types, "./node/BuilderApiKeyCreds", exact=True)
        self.assertEqual(node["operations"], ["./node/builderApiKey"])
        multi, = find(self.ts_types, "ExecuteCollateralReturnPlanRequest", exact=True)
        self.assertEqual(len(multi["exports"]), 2)
        self.assertTrue(all(e["deprecated"] for e in multi["exports"]))

    def test_typescript_annotations_and_boundaries_are_queryable(self):
        def match(term):
            row, = LOOKUP["select_types"](self.ts_types, term, exact=True)
            return row
        self.assertTrue(match("PerpsStatistic")["exports"][0]["experimental"])
        self.assertFalse(match("OrderBook")["exports"][0]["experimental"])
        self.assertEqual(match("RfqStatus")["exports"][0]["kind"], "enum")
        self.assertEqual(match("RfqStatus")["blood"][0]["name"], "polymarket.RfqState")
        self.assertEqual(match("PrivateKeySignerOptions")["form"], "host")
        self.assertEqual(match("ClientDecorator")["form"], "language")

    def test_typescript_ledger_rejects_missing_overlapping_and_stale_links(self):
        convert = LOOKUP["typescript_types"]
        records = {r["name"]: r for r in LOOKUP["table"]("type-map.csv")}
        event = records["./MarketEvent"]
        with self.assertRaisesRegex(SystemExit, "Missing TypeScript mappings"):
            list(convert(self.rows, []))
        with self.assertRaisesRegex(SystemExit, "overlapping"):
            list(convert(self.rows, [event, dict(event, name="MarketEvent")]))
        with self.assertRaisesRegex(SystemExit, "operation"):
            list(convert(self.rows, [dict(event, operations="unknown/method")]))
        with self.assertRaisesRegex(SystemExit, "Missing migration target"):
            list(convert(self.rows, [dict(event, blood="")]))
        with self.assertRaisesRegex(SystemExit, "wire table"):
            list(convert(self.rows, [dict(records["OrderSide"], blood="AssetId")]))

    def test_python_package_exports_are_distinct_from_method_names(self):
        items = list(LOOKUP["python_exports"]())
        self.assertEqual(len(items), 355)
        self.assertEqual(len({entry["python"] for entry in items}), len(items))
        find = LOOKUP["select_python_exports"]
        for term in ("OrderBook", "polymarket.OrderBook", "polymarket.models.OrderBook"):
            row, = find(items, term, exact=True)
            self.assertEqual(row["blood"][0]["name"], "polymarket.Book")
        self.assertEqual(find(items, "OrderBo", exact=True), [])
        status, = find(items, "RfqStatus", exact=True)
        result, = find(items, "RfqStatusResult", exact=True)
        self.assertEqual(status["blood"][0]["name"], "polymarket.RfqState")
        self.assertEqual(result["blood"][0]["name"], "polymarket.RfqStatus")
        self.assertEqual(result["blood"][0]["kind"], "struct")
        combo, = find(items, "ComboStatus", exact=True)
        self.assertEqual(combo["blood"][0]["name"], "polymarket.ComboAvailability")
        self.assertTrue(all(entry["blood"] or entry["file"] for entry in items))

    def test_python_helpers_link_in_execution_order(self):
        items = list(LOOKUP["python_exports"]())
        row, = LOOKUP["select_python_exports"](items, "to_market_condition_id", exact=True)
        self.assertEqual([x["name"] for x in row["blood"]], [
            "polymarket.ConditionId.parse", "polymarket.ConditionId.canonical_market",
        ])
        self.assertEqual(row["form"], "method")
        meta, = LOOKUP["select_python_exports"](items, "__version__", exact=True)
        self.assertEqual(meta["file"], "sdk/package.blood")

    def test_exact_names_precede_partial_matches(self):
        for name in ("fetchOrderBook", "get_order_book", "fetch_book", "polymarket.fetch_book"):
            with self.subTest(name=name):
                row, = self.find(name)
                self.assertEqual(row["id"], "data/fetchOrderBook")
                self.assertEqual(row["blood"][0]["needs"], ["Http"])
                self.assertEqual(row["blood"][0]["fails"], ["Error"])
                self.assertGreater(row["field_count"], 0)
                self.assertIn("market_failures:66:ts", row["differences"])
                self.assertIn("market_failures:66", row["cases"])

    def test_ambiguous_names_stay_distinct(self):
        ids = {row["id"] for row in self.find("cancelOrder")}
        self.assertEqual(ids, {"perps-session/cancelOrder", "trading/cancelOrder"})
        self.assertEqual(self.find("cancel_order", group="trading"), self.find("trading/cancelOrder"))
        self.assertEqual(self.find("cancelOrder", effect="SessionSocket"), self.find("perps-session/cancelOrder"))
        self.assertFalse(self.find("cancelOrder", group="data"))

    def test_standalone_workflow_order(self):
        row, = self.find("./actions/prepareLimitOrderPosting")
        self.assertEqual([e["name"] for e in row["blood"]], [
            "polymarket.OrderCache.prepare_limit", "polymarket.UnsignedOrder.sign", "polymarket.post_order",
        ])
        self.assertTrue(row["cases"])
        self.assertTrue(all(case.startswith("order_preparation:") for case in row["cases"]))

    def test_package_helper_evidence(self):
        for row in self.rows:
            if row["group"] not in (".", "./node"):
                continue
            with self.subTest(helper=row["id"]):
                self.assertEqual(bool(row["cases"]), row["status"] == "native")
        for term, suite in (("./node/builderApiKey", "root_helpers"),
                            ("./createSecureClient", "wallet_ready"),
                            ("./remoteBuilderSigning", "builder_auth"),
                            ("./forkEnvironmentConfig", "extensions")):
            row, = self.find(term)
            self.assertTrue(all(case.startswith(suite + ":") for case in row["cases"]))

    def test_all_declarations_resolve_to_compiler_sources(self):
        entries = LOOKUP["with_source"](self.public)
        expected = set(LOOKUP["symbols"]()[0])
        self.assertEqual({row["name"] for row in entries}, expected)
        self.assertEqual(len(entries), len(expected))
        for row in entries:
            with self.subTest(symbol=row["name"]):
                self.assertIn("pub ", row["source"])
                self.assertGreater(row["line"], 0)
                self.assertTrue(set(row["members"]) <= expected)
                self.assertIn(row["package"], ("polymarket", "polymarket_native", "polymarket_frames"))

    def test_symbol_ambiguity_and_package_selection(self):
        pick = LOOKUP["select_symbols"]
        self.assertEqual([x["name"] for x in pick(self.public, "Error")],
                         ["polymarket.Error", "polymarket_frames.Error"])
        core, = pick(self.public, "Error", package="polymarket")
        self.assertEqual(pick(self.public, "polymarket.Error"), [core])
        self.assertEqual(core["kind"], "enum")
        self.assertIn("polymarket.Error.retry_after", core["members"])
        self.assertEqual(pick(self.public, "Error", kind="fn", exact=True), [])
        book, = pick(self.public, "fetch_book", effect="Http", exact=True)
        self.assertIn("data/fetchOrderBook", book["operations"])
        self.assertFalse(pick(self.public, "fetch_book", effect="AccountCommands", exact=True))
        self.assertTrue(pick(self.public, "LiveBook.app"))
        self.assertFalse(pick(self.public, "LiveBook.app", exact=True))
        self.assertFalse(LOOKUP["select"](self.rows, "fetchOrderB", None, None, strict=True))
        self.assertFalse(LOOKUP["with_source"]([]))

    def test_unmapped_native_calls_and_grouped_results(self):
        pick = LOOKUP["select_symbols"]
        for symbol in ("LiveBook.apply", "CatalogPages.next", "TradePages.collect", "polymarket_frames.history"):
            row, = pick(self.public, symbol, kind="fn", exact=True)
            self.assertEqual(row["fails"], ["Error"])
        service, = pick(self.public, "Http", kind="service", exact=True)
        self.assertIn("fn get(", LOOKUP["with_source"]([service])[0]["source"])
        run, = pick(self.public, "StreamPool.run")
        self.assertIn("SharedConnection", run["needs"])
        self.assertIn("std.tasks.Tasks", run["needs"])
        search, = self.find("discovery/search")
        self.assertIn("discovery_walks:14:py", search["differences"])

    def test_every_paginator_resolves_a_tested_arrow_call(self):
        frames = {r["id"]: r["pagination"]["projection"] for r in self.rows if r["pagination"]}
        self.assertEqual(len({f["example"] for f in frames.values()}), 41)
        for key, frame in frames.items():
            with self.subTest(operation=key):
                self.assertFalse(frame["projector"]["needs"])
                self.assertFalse(frame["stream"]["needs"])
                self.assertEqual(frame["stream"]["fails"], ["Error"])
                self.assertTrue(frame["ipc_call"].startswith(frame["stream"]["name"]))
                self.assertEqual(frame["ipc_call"].partition("(")[2], frame["call"].partition("(")[2])
                self.assertEqual(frame["projector"]["fails"], ["Error"])
                self.assertTrue(frame["model"]["name"].startswith("polymarket."))
        self.assertEqual(frames["discovery/listEvents"]["call"],
                         "polymarket_frames.to_arrow<polymarket.Event>(rows, end)?")
        self.assertEqual(frames["discovery/listEvents"]["ipc_call"],
                         "polymarket_frames.to_ipc<polymarket.Event>(rows, end)?")
        self.assertEqual(frames["perps-session/listEquityHistory"]["ipc_call"],
                         "polymarket_frames.performance_ipc(rows, .Equity, end)?")
        self.assertIn(".Directory", frames["rewards/listRewardMarkets"]["call"])
        self.assertIn(".Python", frames["discovery/listComboMarkets"]["call"])
        pnl, = LOOKUP["select_symbols"](self.public, "polymarket_frames.performance", exact=True)
        self.assertEqual(pnl["operations"], ["perps-session/listEquityHistory", "perps-session/listPnlHistory"])
        ipc, = LOOKUP["select_symbols"](self.public, "polymarket_frames.performance_ipc", exact=True)
        self.assertEqual(ipc["operations"], pnl["operations"])

    def test_projection_checks_reject_missing_traits_mismatched_types_and_bad_schemas(self):
        public, _, models = LOOKUP["symbols"]()
        rows = {r["operation"]: r for r in LOOKUP["table"]("frame-models.csv")}
        event = rows["discovery/listEvents"]
        equity = rows["perps-session/listEquityHistory"]
        invalid = [[event, event], [dict(event, model="Client")],
                   [dict(equity, model="Trade")], [dict(equity, variant="Other")]]
        mismatched = dict(public)
        name = "polymarket_frames.to_ipc"
        method, = public[name]
        mismatched[name] = [dict(method, sig=method["sig"].replace("std.bytes.Bytes", "str"))]
        with self.assertRaises(SystemExit):
            LOOKUP["projections"](mismatched, models, [event])
        for case in invalid:
            with self.subTest(case=case), self.assertRaises(SystemExit):
                LOOKUP["projections"](public, models, case)

    def test_paginated_operations_resolve_to_their_own_walk_and_methods(self):
        rows = [r for r in self.rows if r["pagination"]]
        self.assertEqual(len(rows), 41)
        for row in rows:
            with self.subTest(operation=row["id"]):
                details = row["pagination"]
                methods = details["methods"]
                self.assertEqual(methods["open"]["kind"], "fn")
                for action in ("next", "collect"):
                    self.assertEqual(methods[action]["name"], f'{details["owner"]}.{action}')
                if details["kind"] in {"perps", "fills", "earnings"}:
                    self.assertEqual(methods["cursor"]["name"], f'{details["owner"]}.cursor')
                    self.assertIn(details["owner"].split(".")[-1], methods["open"]["signature"])
                    private = row["id"].startswith("perps-session/")
                    for action in ("next", "collect"):
                        self.assertIn("PerpsReads" if private else "Http", methods[action]["needs"])
                    if details["kind"] == "perps":
                        self.assertEqual(details["cursor_type"], "polymarket.PerpsCursor")
                else:
                    for action in ("checkpoint", "resume"):
                        self.assertEqual(methods[action]["name"], f'{details["owner"]}.{action}')
                    self.assertFalse(methods["resume"]["needs"])
        trades, = self.find("list_perps_trades")
        self.assertEqual(trades["pagination"]["variant"], "Trades")
        self.assertEqual(trades["pagination"]["methods"]["resume"]["name"], "polymarket.PerpsCursor.parse")
        book, = self.find("fetchOrderBook")
        self.assertIsNone(book["pagination"])

    def test_checkpoint_helpers_lead_back_to_each_related_operation(self):
        pick = LOOKUP["select_symbols"]
        fn, = pick(self.public, "CommentPages.resume", exact=True)
        self.assertEqual(fn["operations"], ["discovery/listComments", "discovery/listCommentsByUserAddress"])
        scope, = pick(self.public, "PerpsCursor", exact=True)
        self.assertEqual(len(scope["operations"]), 10)
        wallet, = self.find("listWalletOpenOrders")
        ordinary, = self.find("listOpenOrders")
        self.assertNotEqual(wallet["pagination"]["python"], ordinary["pagination"]["python"])

    def test_value_references_match_native_enum_variants(self):
        self.assertEqual(len(self.values), 559)
        self.assertEqual(len({r["typescript"] for r in self.values}), 93)
        for r in self.values:
            self.assertEqual(r["blood"]["kind"], "enum")
            self.assertEqual(r["encoder"]["kind"], "fn")
            self.assertTrue(r["variants"])
            self.assertTrue(r["test"]["line"])
        for term in ("1000", "SocketCloseCode.NormalClosure", "WebSocketKnownCloseCode.NormalClosure"):
            row, = LOOKUP["select_values"](self.values, term, True)
            self.assertEqual(row["wire"], 1000)
            self.assertEqual(row["parser"]["name"], "polymarket.SocketCloseCode.parse")
        error, = LOOKUP["select_values"](self.values, "price_e6_not_positive")
        self.assertEqual(error["variants"], ["PriceE6NotPositive"])
        self.assertEqual(error["wire"], "PRICE_E6_NOT_POSITIVE")

    def test_values_retain_aliases_and_request_limits(self):
        def match(term):
            return LOOKUP["select_values"](self.values, term, True)
        alert, = match("liquidation_warning")
        self.assertEqual(alert["variants"], ["IsolatedWarning", "CrossWarning"])
        self.assertEqual(len(match("polymarket.PerpsNotice.Changed")), 3)
        no, = match("RfqSide.No")
        self.assertIn("require YES", no["note"])
        self.assertEqual(len(match("WalletKind.Safe")), 2)
        self.assertEqual(match("price_e6"), [])
        self.assertTrue(LOOKUP["select_values"](self.values, "price_e6"))

    def test_declaration_only_values_are_distinct_from_runtime_constants(self):
        declared = [r for r in self.values if r["origin"] == "declaration"]
        runtime = [r for r in self.values if r["origin"] == "runtime"]
        self.assertEqual(len(declared), 53)
        self.assertEqual(len(runtime), 506)
        for group in (declared, runtime):
            entry, = LOOKUP["select_values"](group, "COMBOSRFQ", True)
            self.assertEqual(entry["variants"], ["CombosRfq"])
            self.assertEqual(entry["blood"]["name"], "polymarket.SessionScope")
        step, = LOOKUP["select_values"](declared, "REGISTRY_PENDING", True)
        self.assertEqual(step["variants"], ["RegistryPending"])
        self.assertIn("only as a type", step["note"])
        self.assertEqual(step["parser"]["name"], "polymarket.AuthorizationStatus.parse")

    def test_stale_value_aliases_fail_the_catalog_check(self):
        row = {"typescript": "Kind", "aliases": "A=Old"}
        for constants in ({"A": 1}, {"B": 2}):
            with self.assertRaises(SystemExit):
                list(LOOKUP["native_variants"](row, constants, {"New": None}))

    def test_fixture_lookup_covers_all_operations_and_protocol_projections(self):
        rows = list(LOOKUP["fixture_catalog"]())
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(len(rows), len(by_id))
        self.assertEqual(len({r["suite"] for r in rows}), 78)
        self.assertEqual(sum(bool(r["expected"]) for r in rows), 50)
        self.assertEqual({(r["id"], owner) for r in rows for owner in r["operations"]},
                         {(key, op["id"]) for op in self.rows for key in op["cases"]})
        ledger = runpy.run_path(str(Path(__file__).with_name("evidence")))
        decisions = {key: value for row in rows for key, value in row["decisions"].items()}
        self.assertEqual(decisions, ledger["checked_decisions"]())
        for entry in rows:
            self.assertEqual(entry["id"], f'{entry["suite"]}:{entry["row"]}')
            self.assertEqual(entry["standalone_argv"][:3], ["blood", "--frozen", "run"])
            self.assertEqual(entry["source"], entry["standalone_argv"][-1].replace(
                "discover.", "examples/discover/").replace(".main", ".blood"))
            self.assertTrue(all(v["reference"] in entry["references"] for v in entry["decisions"].values()))
        self.assertEqual(by_id["abi:17"]["argv"], ["build/replays", "abi"])
        self.assertEqual(by_id["order:2"]["argv"], ["build/replays", "orders"])
        self.assertEqual(by_id["discovery:9"]["expected"], "fixtures/expected.txt")
        self.assertEqual(by_id["perps:7"]["standalone_argv"][-1], "discover.perps_vectors.main")
        self.assertEqual(by_id["gamma_queries:1"]["reference_cursors"], "build/gamma_queries-cursors.json")
        self.assertEqual(by_id["root_helpers:1"]["references"], ["ts"])

    def test_fixture_selector_is_one_based_and_reference_suffix_requires_a_difference(self):
        rows = list(LOOKUP["fixture_catalog"]())
        select = LOOKUP["select_fixtures"]
        self.assertEqual(len(select(rows, "streams")), 15)
        for term in ("streams:0", "streams:1:", "streams:01", "streams:16", "streams:11:py", "streams:11;bad"):
            self.assertEqual(select(rows, term), [])
        row, = select(rows, "streams:11:ts")
        self.assertEqual(select(rows, "streams:11"), [row])
        self.assertEqual(row["operations"], [])
        self.assertIsNone(row["argv"])
        self.assertEqual(row["standalone_argv"][-1], "discover.streams.main")
        self.assertEqual(row["decisions"]["streams:11:ts"]["category"], "precision")

    def test_fixture_one_and_incompatible_options_do_not_print_partial_json(self):
        for args in (["--one", "streams"], ["--one", "streams:0"], ["--context", "streams:11"],
                     ["--public-http"], ["--check"]):
            result = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("lookup")),
                                     "--fixture", "--json", *args], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"Traceback", result.stderr)

    def test_reverse_fixture_lookup_is_exact(self):
        for needle in ("market_failures:66", "market_failures:66:ts"):
            self.assertIn("data/fetchOrderBook", {r["id"] for r in self.find(needle)})
        self.assertEqual(self.find("gamma:0"), [])
        self.assertEqual(self.find("gamma:4:"), [])
        self.assertEqual(self.find("gamma:4;bad"), [])
        row, = self.find("discovery/listEvents")
        queries, = [r for r in row["replays"] if r["suite"] == "gamma_queries"]
        self.assertEqual(queries["argv"], ["build/replays", "gamma_queries"])
        self.assertEqual(queries["reference_cursors"], "build/gamma_queries-cursors.json")
        self.assertEqual(queries["standalone_argv"][-1], "discover.gamma_queries.main")

    def test_replays_cover_every_linked_comparison_row(self):
        self.assertEqual(len(LOOKUP["replay_catalog"]()), 77)
        suites = set()
        for row in self.rows:
            covered = set()
            for group in row["replays"]:
                suite = group["suite"]
                suites.add(suite)
                self.assertEqual(group["fixture"], f"fixtures/{suite}.json")
                self.assertEqual(group["output"], f"build/blood-{suite}.txt")
                covered.update(f"{suite}:{i}" for i in group["rows"])
            self.assertEqual(covered, set(row["cases"]))
        self.assertEqual(len(suites), 73)
        acceptance, = self.find("rfq_uncertain:1:ts")
        self.assertEqual(acceptance["id"], "rfq/acceptComboQuote")
        cases, = [g for g in acceptance["replays"] if g["suite"] == "rfq_uncertain"]
        self.assertEqual(cases["rows"], list(range(1, 36)))
        with self.assertRaises(SystemExit):
            list(LOOKUP["replay_calls"]({}, ["absent:1"]))

    def test_unknown_method(self):
        self.assertEqual(self.find("does-not-exist"), [])


if __name__ == "__main__":
    unittest.main()
