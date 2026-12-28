"""Check the model lookup against real public declarations and malformed aliases."""
import json
from pathlib import Path
import runpy
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIELDS = runpy.run_path(str(ROOT / "scripts" / "fields"))
PYTHON = runpy.run_path(str(ROOT / "scripts" / "model_fields.py"))


class Models(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = FIELDS["declarations"]()
        rows = json.loads(subprocess.check_output([ROOT / "scripts/fields", "--python", "--json"]))
        cls.bindings = {(row["model"], row["source"]): row["targets"] for row in rows}
        assert len(rows) == len(cls.bindings)

    def test_inventory_and_command_vectors(self):
        names = {source for source, _ in self.bindings}
        self.assertEqual((len(names), len(self.bindings)), (209, 1659))
        index = runpy.run_path(str(ROOT / "scripts/lookup"))
        entries = list(index["python_exports"]())
        self.assertEqual({e["python"] for e in entries if e["fields_argv"]}, names)
        book, = index["select_python_exports"](entries, "OrderBook", exact=True)
        rows = json.loads(subprocess.check_output(book["fields_argv"], cwd=ROOT))
        self.assertEqual({r["model"] for r in rows}, {"OrderBook"})
        self.assertEqual({row["source"] for row in rows}, {
            "market", "condition_id", "asset_id", "token_id", "timestamp", "bids", "asks", "min_order_size",
            "tick_size", "neg_risk", "last_trade_price", "hash",
        })

    def test_wire_aliases_and_time_units(self):
        path = lambda key: self.bindings[key][0]["blood"]
        self.assertEqual(path(("OrderBook", "condition_id")), "Book.market")
        self.assertEqual(path(("OrderBook", "asset_id")), path(("OrderBook", "token_id")))
        self.assertEqual(path(("SignedOrder", "timestamp")), "@SignedOrder.record.result.timestamp_ms")
        self.assertEqual(path(("SignedOrder", "expiration")), "@SignedOrder.record.result.expiration_s")
        self.assertEqual(path(("Page", "total_count")), "Page.total_count")

    def test_variants_services_and_constants(self):
        self.assertEqual([x["blood"] for x in self.bindings["ComboQuoteResult", "rfq_id"]],
                         ["QuoteResult.Ready.rfq_id", "QuoteResult.Unavailable.rfq_id"])
        self.assertEqual([x["form"] for x in self.bindings["PerpsCredentials", "private_key"]],
                         ["service", "service"])
        self.assertEqual(self.bindings["PerpsChaseAccepted", "status"],
                         [{"blood": "ok", "form": "constant", "type": "str"}])
        self.assertEqual(self.bindings["PerpsBuilderEarningsPage", "next_cursor"][0]["blood"],
                         "BuilderEarningsPage.reported_cursor")

    def test_refuse_missing_obsolete_or_invented_targets(self):
        data = {"Book": {"kind": "model", "fields": ["market"]}}
        for value in ["other", "^Approval.missing", "@OrderAck.status:unknown", "@service:Signer2", "#none"]:
            with self.assertRaises(SystemExit):
                PYTHON["resolve"](self.models, data, {"Book": "Book"}, {"Book": {"market": value}})
        with self.assertRaisesRegex(SystemExit, "Stale"):
            PYTHON["resolve"](self.models, data, {"Book": "Book"}, {"Book": {"old": "market"}})
        with self.assertRaisesRegex(SystemExit, "Unknown"):
            PYTHON["resolve"](self.models, data, {}, {})


if __name__ == "__main__":
    unittest.main()
