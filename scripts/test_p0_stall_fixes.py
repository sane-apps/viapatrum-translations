#!/usr/bin/env python3
"""Regression tests for 7 Dec 2026 Via Patrum P0 stall & local-AI fixes."""
import json
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import os
_TEST_LIMITS_DIR = tempfile.TemporaryDirectory(prefix="p0-stall-test-")
os.environ.setdefault("PLAN_LIMITS_DIR", _TEST_LIMITS_DIR.name)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import muse_runner
import plan_calls
import ref_gate
import work_pipeline


class TestP0StallFixes(unittest.TestCase):
    def test_select_pairs_and_pair_open_respect_budget_wait(self):
        now = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
        with mock.patch.object(plan_calls, "blocked_until", return_value=None), \
             mock.patch.object(plan_calls, "_budget_wait", side_effect=lambda p, n: 3600.0 if p == "cursor" else 0.0), \
             mock.patch.object(plan_calls, "headroom", return_value=50.0), \
             mock.patch.object(plan_calls, "_reset_hours", return_value=48.0):
            self.assertFalse(plan_calls.pair_open(("agy/gemini-4-neon-medium", "cursor/composer-2.5"), now))
            self.assertTrue(plan_calls.pair_open(("agy/gemini-4-neon-medium", "grok-4.7-build-fast"), now))
            picked = plan_calls.select_pairs(
                (("agy/gemini-4-neon-medium", "cursor/composer-2.5"), ("agy/gemini-4-neon-medium", "grok-4.7-build-fast")),
                now=now, limit=2,
            )
            self.assertEqual(picked[0]["pair"], "agy/gemini-4-neon-medium,grok-4.7-build-fast")
            self.assertTrue(picked[0]["open"])

    def test_chat_does_not_sleep_past_hold_max_wait_on_budget_cap(self):
        now = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
        with mock.patch.object(plan_calls, "HOLD_MAX_WAIT_S", 0.0), \
             mock.patch.object(plan_calls, "refresh_meters"), \
             mock.patch.object(plan_calls, "desktop_session", return_value=True), \
             mock.patch.object(plan_calls, "tight", return_value=False), \
             mock.patch.object(plan_calls, "blocked_until", return_value=None), \
             mock.patch.object(plan_calls, "_budget_wait", return_value=7200.0), \
             mock.patch.object(plan_calls, "_second_door", return_value=None), \
             mock.patch.object(plan_calls, "_sleep", side_effect=AssertionError("must not sleep")):
            r = plan_calls.chat("cursor/composer-2.5", [{"role": "user", "content": "hi"}])
            self.assertIn("error", r)
            self.assertIn("budget", r["error"])

    def test_local_num_ctx_scales_with_prompt_size(self):
        self.assertEqual(plan_calls._local_num_ctx("sys", "short prompt", 512), 4096)
        self.assertEqual(plan_calls._local_num_ctx("sys", "x" * 15000, 1024), 8192)
        self.assertEqual(plan_calls._local_num_ctx("sys", "x" * 30000, 1024), 16384)

    def test_ref_gate_automatic_fallback_pair(self):
        secs = {"u01": ["In the beginning was the Word (John 1:1)."]}
        items, _ = ref_gate.items_for(secs)
        seen = []

        def fake_chat(model, messages):
            seen.append(model)
            if model == "claude-opus-5-5":
                return {"error": "plan paused: claude"}
            its = json.loads(messages[1]["content"].split("ITEMS:\n", 1)[1])
            return {"content": "\n".join(
                json.dumps({"id": it["id"], "verdict": "correct", "correct_ref": None, "confidence": 0.95})
                for it in its
            )}

        verdicts = ref_gate.judge(items, chat=fake_chat, model="claude-opus-5-5", fallback_pair=("fb-a", "fb-b"))
        self.assertIsNotNone(verdicts)
        self.assertEqual(seen[0], "claude-opus-5-5")
        self.assertEqual(set(seen[1:]), {"fb-a", "fb-b"})

    def test_check_section_runs_checkers_concurrently(self):
        started = []
        barrier = threading.Barrier(2, timeout=2.0)

        def fake_check_one(m, sec, english, brief, langname):
            started.append(m)
            barrier.wait()
            return []

        orig_checkers = work_pipeline.CHECKERS
        try:
            work_pipeline.CHECKERS = ["m1", "m2"]
            with mock.patch.object(work_pipeline, "check_one", side_effect=fake_check_one):
                out = work_pipeline.check_section({"id": "s1", "source": ["a"]}, ["a"], {}, "Greek")
            self.assertEqual(out["confirmed"], [])
            self.assertEqual(set(started), {"m1", "m2"})
        finally:
            work_pipeline.CHECKERS = orig_checkers

    def test_muse_runner_prunes_old_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            q = Path(td)
            d = muse_runner.dirs(q)
            old_f = d["out"] / "old.json"
            new_f = d["out"] / "new.json"
            old_f.write_text("{}")
            new_f.write_text("{}")
            old_ts = time.time() - 10 * 86400
            import os
            os.utime(old_f, (old_ts, old_ts))
            removed = muse_runner.prune_old_outputs(q, max_age_days=7.0)
            self.assertEqual(removed, 1)
            self.assertFalse(old_f.exists())
            self.assertTrue(new_f.exists())


if __name__ == "__main__":
    unittest.main()
