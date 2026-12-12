#!/usr/bin/env python3
"""Grok lane, 12 Dec 2026: build-fast is refused on the cursor.com login, and --disallowed-tools with the old
tool names removed nothing (a canary file in the lane folder was read). The lane now runs grok-4.7 (bench winner;
low-fast was the first stand-in) with a one-tool allowlist. Offline: the Grok binary is faked. Run: python3 scripts/test_grok_lane_tools.py"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plan_calls as pc  # noqa: E402


class GrokLaneTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cwd = Path(self.tmp.name) / "grok-lane"
        cwd.mkdir(mode=0o700)
        p = mock.patch.object(pc, "GROK_CWD", cwd)
        p.start()
        self.addCleanup(p.stop)
        self.cmds = []

    def fake_run(self, cmd, *a, **k):
        self.cmds.append(list(cmd))
        out = json.dumps({"text": '{"ok": true}', "result": '{"ok": true}', "usage": {}})
        return subprocess.CompletedProcess(cmd, 0, out, "")

    def test_call_uses_a_nonempty_allowlist_and_no_deny_list(self):
        with mock.patch.object(pc.subprocess, "run", self.fake_run):
            text, err = pc._run_grok(pc.GROK_LANE_MODEL, "", "hi")
        self.assertFalse(err)
        cmd = self.cmds[-1]
        self.assertIn("--tools", cmd)
        allow = cmd[cmd.index("--tools") + 1]
        self.assertTrue(allow.strip(), "an empty --tools keeps every tool")
        self.assertEqual(allow, "AskQuestion")
        for t in ("Shell", "Execute", "Read", "Write", "StrReplace", "Glob", "Grep"):
            self.assertNotIn(t, allow.split(","))
        self.assertNotIn("--disallowed-tools", cmd)
        self.assertEqual(cmd[cmd.index("-m") + 1], "grok-4.7")

    def test_low_fast_is_a_grok_plan_model(self):
        self.assertEqual(pc.plan_of("grok-4.7-low-fast"), "grok")
        self.assertEqual(pc.plan_of("grok-4.7-build-fast"), "grok")  # old ledger rows still read

    def test_live_pairs_use_the_stand_in(self):
        for pair in pc.CALIBRATED_CHECKER_PAIRS + pc.CALIBRATED_READER_PAIRS:
            self.assertNotIn("grok-4.7-build-fast", pair)

    def test_recert_lanes_default_referee_and_fallback_pairs(self):
        sh = (HERE / "run-recert-lanes.sh").read_text()
        self.assertIn('WP_REFEREE="${PLANS_FREE_REFEREE:-grok-4.7}"', sh)
        fallback = sh[sh.index("PAIRS=(\n        "): sh.index("    fi", sh.index("PAIRS=(\n        "))]
        self.assertNotIn("build-fast", fallback)
        self.assertIn('"claude-sonnet-5-5,grok-4.7"', fallback)
        peers = sh[sh.index("PEER_LIST+=("): sh.index("WP_PEER_PAIRS=")]
        self.assertIn("claude-sonnet-5-5,grok-4.7-build-fast", peers)  # passes it gave stay trusted
        self.assertIn("claude-sonnet-5-5,grok-4.7-low-fast", peers)
        self.assertIn('"claude-sonnet-5-5,grok-4.7"', peers)


if __name__ == "__main__":
    unittest.main()
