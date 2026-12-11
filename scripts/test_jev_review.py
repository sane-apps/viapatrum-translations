#!/usr/bin/env python3
"""Offline regressions for typed-decision routing (SubQ Snap default, TypeSafe direct, gated CF override)."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jev_review as jr


ANSWERS = {"answers": {"v": {"type": "choice", "choice": "a", "confidence": 0.9}}}


class FakeResp:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.payload


class JevRoutingTests(unittest.TestCase):
    def setUp(self):  # routing only; the spend gate has test_jev_review_spend_gate.py
        gate = patch.object(jr, "_spend_gate")
        gate.start()
        self.addCleanup(gate.stop)
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        ledger = patch.object(jr, "SUBQ_STAMP_LEDGER", Path(self._tmp.name) / "stamps.jsonl")
        ledger.start()
        self.addCleanup(ledger.stop)
        jr._stamped.clear()
        self.addCleanup(jr._stamped.clear)

    def test_retired_snap_id_is_refused_before_any_call_and_never_falls_back(self):
        calls = []

        def fake_open(req, timeout=None):
            calls.append(req.full_url)
            return FakeResp(ANSWERS)

        env = {"SUBQ_API_KEY": "sq", "TYPESAFE_API_KEY": "ts"}
        for retired in ("subq-snap-1.2", "subq-snap-1.1", "subq-snap-preview"):
            with patch.object(jr.urllib.request, "urlopen", fake_open), \
                 patch.dict("os.environ", env, clear=False):
                with self.assertRaises(jr.SubQModelRefused):
                    jr.jev({"s": 1}, {"v": {}}, model=retired)
        self.assertEqual(calls, [])

    def test_uncalibrated_snap_id_is_refused(self):
        with self.assertRaises(jr.SubQModelRefused):
            jr.subq_check_model("subq-snap-1.4")
        self.assertEqual(jr.subq_check_model("subq-snap-1.3"), "subq-snap-1.3")

    def test_stamp_writes_one_ledger_row_per_model_and_refuses_mismatch(self):
        def fake_open(req, timeout=None):
            return FakeResp(dict(ANSWERS, model="subq-snap-1.3"))

        env = {"SUBQ_API_KEY": "sq"}
        with patch.object(jr.urllib.request, "urlopen", fake_open), \
             patch.dict("os.environ", env, clear=False):
            jr.jev({"s": 1}, {"v": {}})
            jr.jev({"s": 2}, {"v": {}})
        rows = [json.loads(l) for l in jr.SUBQ_STAMP_LEDGER.read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["requested"], "subq-snap-1.3")
        self.assertEqual(rows[0]["returned"], "subq-snap-1.3")
        self.assertIn("snap1.3-recal-2026-12-11", rows[0]["calibration"])
        self.assertFalse(rows[0]["served_visible"])
        with self.assertRaises(jr.SubQModelRefused):
            jr._subq_stamp("subq-snap-1.3", {"model": "subq-snap-1.4", "answers": {}})

    def test_subq_snap_is_default_and_serializes_dict_state(self):
        seen = {}

        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode())
            return FakeResp(dict(ANSWERS, model="subq-snap-1.3", usage={"prompt_tokens": 120}))

        env = {"SUBQ_API_KEY": "sq", "CF_TOKEN": "cf", "CLOUDFLARE_ACCOUNT_ID": "acct"}
        with patch.object(jr.urllib.request, "urlopen", fake_open), \
             patch.dict("os.environ", env, clear=False):
            out = jr.jev({"s": 1}, {"v": {}})
        self.assertEqual(seen["url"], "https://api.subq.ai/v1/systemone")
        self.assertEqual(seen["body"]["model"], "subq-snap-1.3")
        self.assertIsInstance(seen["body"]["state"], str)
        self.assertEqual(json.loads(seen["body"]["state"]), {"s": 1})
        self.assertEqual(out["answers"], ANSWERS["answers"])
        self.assertEqual(out["usage"]["input_tokens"], 120)
        self.assertEqual(jr.bar("hold", "subq-snap-1.3"), 0.85)

    def test_subq_failure_falls_back_to_typesafe_never_cf_clef(self):
        calls = []

        def fake_open(req, timeout=None):
            calls.append(req.full_url)
            if "subq.ai" in req.full_url:
                raise RuntimeError("subq-down")
            return FakeResp(ANSWERS)

        env = {"SUBQ_API_KEY": "sq", "CF_TOKEN": "cf", "CLOUDFLARE_ACCOUNT_ID": "acct",
               "TYPESAFE_API_KEY": "ts"}
        with patch.object(jr.urllib.request, "urlopen", fake_open), \
             patch.dict("os.environ", env, clear=False):
            jr._fallback_noted = True
            try:
                out = jr.jev({"s": 1}, {"v": {}})
            finally:
                jr._fallback_noted = False
        self.assertEqual(len(calls), 2)
        self.assertIn("api.subq.ai", calls[0])
        self.assertIn("api.typesafe.ai", calls[1])
        self.assertFalse(any("cloudflare" in u for u in calls))
        self.assertEqual(out, ANSWERS)

    def test_explicit_cf_override_unwraps_result(self):
        seen = {}

        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode())
            return FakeResp({"result": dict(ANSWERS, model="jev-1.13.0"), "success": True})

        env = {"CF_TOKEN": "cf", "CLOUDFLARE_ACCOUNT_ID": "acct"}
        with patch.object(jr.urllib.request, "urlopen", fake_open), \
             patch.dict("os.environ", env, clear=False):
            out = jr.jev({"s": 1}, {"v": {}}, model="@cf/cloudflare/clef")
        self.assertIn("/ai/run", seen["url"])
        self.assertEqual(seen["body"]["model"], "@cf/cloudflare/clef")
        self.assertEqual(out["answers"], ANSWERS["answers"])

    def test_cf_gateway_double_wrap_unwraps(self):
        gateway = {"state": "Completed",
                   "result": dict(ANSWERS, model="jev-1.13.0"),
                   "gatewayMetadata": {"keySource": "Unified"}}

        def fake_open(req, timeout=None):
            return FakeResp({"result": gateway, "success": True,
                             "errors": [], "messages": []})

        env = {"CF_TOKEN": "cf", "CLOUDFLARE_ACCOUNT_ID": "acct"}
        with patch.object(jr.urllib.request, "urlopen", fake_open), \
             patch.dict("os.environ", env, clear=False):
            out = jr.jev({"s": 1}, {"v": {}}, model="@cf/cloudflare/clef")
        self.assertEqual(out["answers"], ANSWERS["answers"])

    def test_no_creds_raises(self):
        env = {"SUBQ_API_KEY": "", "CF_TOKEN": "", "CLOUDFLARE_API_TOKEN": "",
               "TYPESAFE_API_KEY": ""}
        with patch.dict("os.environ", env, clear=False):
            with self.assertRaises(RuntimeError):
                jr.jev({"s": 1}, {"v": {}})


if __name__ == "__main__":
    unittest.main()
