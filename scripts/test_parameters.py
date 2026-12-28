"""Verify Python name, overload and argument resolution without loading the upstream SDK."""
import ast
import json
from pathlib import Path
import runpy
import subprocess
import unittest

SCRIPT = Path(__file__).with_name("parameters")
API = runpy.run_path(str(SCRIPT))


class Parameters(unittest.TestCase):
    def test_signature_does_not_evaluate_defaults(self):
        node = ast.parse("def f(cls, value, /, optional=None, *items, name, key=unknown(), **kwargs): pass").body[0]
        self.assertEqual(API["signature"](node), "value / optional? *items name key? **kwargs")
        shapes = ["value / optional? *items name key? **kwargs", "* name extra?"]
        self.assertEqual(API["names"](shapes), ["extra", "items", "key", "kwargs", "name", "optional", "value"])

    def test_rejects_missing_ambiguous_stale_and_nonpublic_targets(self):
        rows = {("client", "f"): ("group/f", "go")}
        shapes = {"group/f": {"* x": ["AsyncPublicClient"]}}
        rules = {"operations": {"group/f": {"request": "Q"}}, "aliases": {}}
        models = {"Q": {"x": "str"}}
        def resolve(extra, ts, defs=shapes):
            return API["mappings"](rows, defs, extra, {"group/f": ts}, rules, models)
        with self.assertRaises(ValueError):
            resolve({}, {}, {})
        with self.assertRaises(ValueError):
            resolve({}, {})
        with self.assertRaises(ValueError):
            resolve({}, {"request": "x", "options": "x"})
        with self.assertRaises(ValueError):
            resolve({"group/f": {"gone": "Q:x"}}, {"request": "x"})
        with self.assertRaises(SystemExit):
            resolve({"group/f": {"x": "Q:hidden"}}, {})

    def test_operation_lookup_reports_alternate_entry_points_and_providers(self):
        result = subprocess.check_output([SCRIPT, "--json"], text=True)
        data = {r["operation"]: r for r in json.loads(result)}
        self.assertEqual(len(data), 192)
        self.assertEqual(sum(len(r["parameters"]) for r in data.values()), 598)
        self.assertEqual(data["base/PublicClient"]["parameters"]["logger"]["blood"], "@service.HttpObserver")
        self.assertEqual(data["base/beginAuthentication"]["parameters"]["private_key"]["blood"], "@service.WalletSigner")
        self.assertEqual(data["perps/fetchPerpsFees"]["parameters"]["instrument_id"]["blood"], "@instrument_fees.id")
        self.assertEqual(data["account/listActivity"]["parameters"]["start"]["blood"], "ActivityQuery.filter.window.Range.start_s")
        self.assertEqual(data["data/fetchOrderBook"]["parameters"]["token_id"]["type"], "AssetId")
        self.assertEqual(data["rfq/waitForComboFill"]["parameters"]["timeout"]["blood"], "@wait_for_combo_fill.timeout_ms")
        self.assertIn("perps-session/close", data)
        self.assertIn("rfq-session/close", data)
        self.assertEqual(data["perps-session/close"]["parameters"], {})


if __name__ == "__main__":
    unittest.main()
