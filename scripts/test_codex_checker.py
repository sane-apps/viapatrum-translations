"""Offline check of the subscription route through the two-family section checker."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _testenv  # noqa: F401
import plan_calls as pc
import work_pipeline as wp

PAIR = ["claude-sonnet-5-5", "codex"]
REPLY = json.dumps({"findings": [{"class": "negation", "quote": "He speaks the truth",
                                 "source_quote": "Non dicit verum", "why": "Missing negative"}]})


class CodexChecker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cli = root / "codex"
        cli.write_text('''#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
assert not any(k in os.environ for k in ("OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY"))
assert 'forced_login_method="chatgpt"' in args
if args[-2:] == ["login", "status"]:
    print(os.environ["TEST_LOGIN"], file=sys.stderr)
    sys.exit(0)
assert "exec" in args and "--ephemeral" in args and args[-1] == "-"
assert args[args.index("--sandbox")+1] == "read-only"
assert "Non dicit verum" in sys.stdin.read()
print("diagnostic, never a verdict")
if os.environ["TEST_REPLY"] == "limit":
    sys.exit("usage limit reached")
Path(args[args.index("--output-last-message")+1]).write_text(os.environ["TEST_REPLY"])
''')
        cli.chmod(0o700)
        self.enterContext(mock.patch.dict(os.environ, OPENAI_API_KEY="dummy", CODEX_API_KEY="dummy",
                                         PLAN_ALERTS="0", PLAN_METER_REFRESH="0",
                                         TEST_LOGIN="Logged in using ChatGPT", TEST_REPLY=REPLY))
        self.enterContext(mock.patch.multiple(pc, STATE=root / "state.json", SLOTS=root / "slots",
                                             METER_DIR=root, CODEX=str(cli), SPILL=False,
                                             _run_claude=mock.Mock(return_value=(REPLY, False))))
        self.enterContext(mock.patch.multiple(wp, CHECKERS=PAIR, FALLBACK="", REFEREES=["grok-4.7"],
                                             DRAFTER="agy/gemini-4-neon-medium"))
        self.enterContext(mock.patch("llm_bakeoff._vendor_call_raw", side_effect=AssertionError("paid route")))

    def test_section_requires_both_verdicts(self):
        self.assertTrue(pc.is_plan_model("codex"))
        self.assertTrue(pc.pair_open(PAIR))
        self.assertEqual(wp.family_problems(), [])
        result = wp.check_section({"id": "1", "source": ["Non dicit verum"]}, ["He speaks the truth"], {}, "Latin")
        self.assertEqual(result["confirmed"][0]["agreed_by"], PAIR)
        self.assertEqual(pc.status()["codex"]["calls_total"], 1)

    def test_direct_pair_has_no_paid_default_fallback(self):
        env = dict(os.environ, WP_CHECKERS=",".join(PAIR))
        env.pop("WP_FALLBACK", None)
        result = subprocess.check_output(
            [sys.executable, "-c", "import _testenv, work_pipeline as w; print(repr(w.FALLBACK))"],
            cwd=Path(__file__).resolve().parent, env=env, text=True)
        self.assertEqual(result.strip(), "''")

    def test_family_collisions(self):
        for pair in (["codex", "codex"], ["codex", "cursor/gpt-5.5"], ["claude-sonnet-5-5", "claude-haiku-5-5"]):
            with self.subTest(pair=pair), mock.patch.object(wp, "CHECKERS", pair):
                self.assertTrue(wp.family_problems())
        with mock.patch.object(wp, "DRAFTER", "codex"):
            self.assertTrue(wp.family_problems())
        with mock.patch.object(wp, "REFEREES", ["codex"]):
            self.assertTrue(wp.family_problems())

    def check_codex(self):
        return pc.chat("codex", [{"role": "user", "content": "Non dicit verum"}], _max_wait=0)

    def test_key_login_refused_before_execution(self):
        os.environ["TEST_LOGIN"] = "Logged in using an API key"
        self.assertIn("requires a ChatGPT plan login", self.check_codex()["error"])
        self.assertEqual(pc.status()["codex"]["calls_total"], 0)

    def test_limit_pauses_only_codex(self):
        os.environ["TEST_REPLY"] = "limit"
        self.assertIn(pc.PAUSED, self.check_codex()["error"])
        self.assertFalse(pc.pair_open(PAIR))
        self.assertIsNone(pc.paused_until("claude"))

    def test_empty_final_answer_cannot_pass(self):
        os.environ["TEST_REPLY"] = ""
        self.assertIn("quarantined", self.check_codex()["error"])
        self.assertIn("screened", self.check_codex()["error"])


if __name__ == "__main__":
    unittest.main()
