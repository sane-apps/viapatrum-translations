#!/usr/bin/env python3
"""fathers_watch_notify: a check that goes green closes its own agent alerts (16 Dec 2026).

Before, a recovery raised one more alert ("Fathers recovered") and left every WARN/FAIL file open:
17 sat in the Mini inbox, 13 of them already green.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fathers_watch_notify as N  # noqa: E402

SENDER = Path.home() / "SaneApps" / "infra" / "scripts" / "send-internal-report.sh"


class AlertKeyTest(unittest.TestCase):
    def test_keys_match_the_files_seen_in_the_inbox(self):
        self.assertEqual(N.alert_key("Fathers WARN: audio:drain"), "fathers-watch-fathers-warn-audio-drain")
        self.assertEqual(N.alert_key("Fathers FAIL: jobs:mini"), "fathers-watch-fathers-fail-jobs-mini")
        self.assertEqual(N.alert_key("Fathers Watch: Mini unreachable"),
                         "fathers-watch-fathers-watch-mini-unreachable")

    @unittest.skipUnless(SENDER.is_file(), "send-internal-report.sh not on this machine")
    def test_keys_match_what_the_shell_sender_writes(self):
        for title in ("Fathers WARN: audio:drift", "Fathers FAIL: watch:stale", "Fathers WARN: pipeline:few-certified"):
            with tempfile.TemporaryDirectory() as d, tempfile.NamedTemporaryFile("w", suffix=".md") as body:
                body.write("x")
                body.flush()
                key = "fathers-watch-" + __import__("re").sub(r"[^a-z]+", "-", title.lower()).strip("-")[:40]
                env = {"PATH": "/usr/bin:/bin", "HOME": d, "SANE_AGENT_ALERT_DIR": d, "SANE_REPORT_KEY": key}
                subprocess.run(["/bin/bash", str(SENDER), f"Air pop-up: {title}", body.name, "alerts-only@example.invalid"],
                               env=env, capture_output=True, timeout=30, check=True)
                self.assertEqual([p.name for p in Path(d).glob("*.md")], [N.alert_key(title) + ".md"])


class RecoveryClosesAlertsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for name in ("fathers-watch-fathers-warn-audio-drain", "fathers-watch-fathers-fail-jobs-mini"):
            (self.dir / f"{name}.md").write_text("# Air pop-up\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_close_alerts_moves_the_file_to_done_with_a_line(self):
        closed = N.close_alerts(["Fathers FAIL: audio:drain", "Fathers WARN: audio:drain"], "audio:drain is green again",
                                alert_dir=self.dir, mini=False)
        self.assertEqual(closed, ["fathers-watch-fathers-warn-audio-drain.md"])
        done = self.dir / "done" / "fathers-watch-fathers-warn-audio-drain.md"
        self.assertIn("audio:drain is green again", done.read_text())
        self.assertTrue((self.dir / "fathers-watch-fathers-fail-jobs-mini.md").is_file())  # still open, not touched

    def test_a_recovery_closes_the_alert_and_raises_no_new_one(self):
        state_file = self.dir / "state.json"
        state_file.write_text(json.dumps({"notified": {"audio:drain": "2026-12-16T12:00:00+00:00",
                                                       "jobs:mini": "2026-12-16T12:00:00+00:00"},
                                          "link_down_notified": False}))
        status = {"checked_at": datetime.now(timezone.utc).isoformat(), "overall": "fail",
                  "alerts": [{"id": "jobs:mini", "severity": "fail", "text": "key-sync failed"}]}
        sent = []
        with mock.patch.object(N, "STATE", state_file), mock.patch.object(N, "ALERT_DIR", self.dir), \
                mock.patch.object(N, "fetch_status", return_value=(status, "")), \
                mock.patch.object(N, "subprocess") as sp, mock.patch.object(sys, "argv", ["fathers_watch_notify.py"]):
            sp.run.side_effect = lambda args, **kw: sent.append(args) or mock.Mock(stdout="")
            sp.SubprocessError = subprocess.SubprocessError
            self.assertEqual(N.main(), 0)
        self.assertTrue((self.dir / "done" / "fathers-watch-fathers-warn-audio-drain.md").is_file())
        self.assertTrue((self.dir / "fathers-watch-fathers-fail-jobs-mini.md").is_file())  # still failing
        self.assertFalse(any(str(N.AGENT_ALERT) in map(str, a) for a in sent), "a recovery raised a new agent alert")
        self.assertNotIn("audio:drain", json.loads(state_file.read_text())["notified"])


class StatusIsReadOnlyTest(unittest.TestCase):
    def test_status_with_the_link_down_raises_nothing_and_keeps_state(self):
        # 16 Dec 2026: --status on the Mini could not reach 'mini' and raised a false "Mini unreachable" alert.
        with tempfile.TemporaryDirectory() as d:
            state_file = Path(d) / "state.json"
            with mock.patch.object(N, "STATE", state_file), \
                    mock.patch.object(N, "fetch_status", return_value=(None, "ssh failed rc=255")), \
                    mock.patch.object(N, "notify", side_effect=AssertionError("--status raised a notification")), \
                    mock.patch.object(sys, "argv", ["fathers_watch_notify.py", "--status"]):
                self.assertEqual(N.main(), 1)
            self.assertFalse(state_file.exists())

    def test_status_with_open_alerts_prints_and_notifies_nobody(self):
        status = {"checked_at": datetime.now(timezone.utc).isoformat(), "overall": "fail",
                  "alerts": [{"id": "jobs:mini", "severity": "fail", "text": "key-sync failed"}], "checks": {}}
        with tempfile.TemporaryDirectory() as d:
            state_file = Path(d) / "state.json"
            with mock.patch.object(N, "STATE", state_file), mock.patch.object(N, "fetch_status", return_value=(status, "")), \
                    mock.patch.object(N, "notify", side_effect=AssertionError("--status raised a notification")), \
                    mock.patch.object(sys, "argv", ["fathers_watch_notify.py", "--status"]):
                self.assertEqual(N.main(), 0)
            self.assertFalse(state_file.exists())


if __name__ == "__main__":
    unittest.main()
