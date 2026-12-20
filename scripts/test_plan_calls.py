#!/usr/bin/env python3
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["PLAN_STATE"] = str(Path(TMP) / "state.json")
os.environ["PLAN_SLOTS"] = str(Path(TMP) / "slots")
os.environ["PLAN_GROK_CWD"] = str(Path(TMP) / "grok-lane")
os.environ["PLAN_AGY_HOME"] = str(Path(TMP) / "agy-lane")
os.environ["PLAN_ALERTS"] = "0"
os.environ["PLAN_TUI_METERS"] = "0"  # never open the real Grok or Cursor apps from a test
os.environ["PLAN_METER_PUSH"] = "0"  # never copy test meters to the other Mac
os.environ["PLAN_METER_REFRESH"] = "0"  # never run the real muse or agy usage commands from a test
os.environ["PLAN_GEMKEY"] = "0"  # never call the real Gemini key from a test
os.environ["PLAN_SPILL"] = "0"  # second doors off unless a test turns them on: an older test that pauses a plan must never reach a real CLI
os.environ["PLAN_METER_DIR"] = str(Path(TMP) / "no-meters")  # never read this Mac's real plan meters
os.environ["PLAN_CLAUDE_CALLS_PER_HOUR"] = "2"
os.environ["PLAN_AGY_START_GAP_S"] = "0"
os.environ["PLAN_MUSE_CALLS_PER_HOUR"] = "50"
os.environ["PLAN_MUSE_CALLS_PER_DAY"] = "3"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_calls as pc  # noqa: E402

NOW = datetime(2026, 10, 19, 16, 0, tzinfo=timezone.utc)  # 12:00 in New York


class Clock:
    """Fake time: _sleep advances _now and time.time together."""

    def __init__(self):
        self.t = NOW.timestamp()

    def now(self):
        return datetime.fromtimestamp(self.t, timezone.utc)

    def sleep(self, s):
        self.t += s

    def time(self):
        return self.t


def fresh():
    for f in Path(TMP).glob("state*"):
        f.unlink()


class ResetParsing(unittest.TestCase):
    def test_claude_weekly_with_date_and_zone(self):
        got = pc.claude_reset("You've hit your weekly limit · resets Oct 12 at 9pm (America/New_York)",
                              datetime(2026, 10, 10, 12, tzinfo=timezone.utc))
        self.assertEqual(got, datetime(2026, 10, 13, 1, 0, tzinfo=timezone.utc))  # 9 pm EDT

    def test_claude_session_limit_rolls_to_next_day_when_past(self):
        got = pc.claude_reset("You've hit your session limit · resets 3am (America/New_York)", NOW)
        self.assertEqual(got, datetime(2026, 10, 20, 7, 0, tzinfo=timezone.utc))

    def test_claude_ordinary_error_is_not_a_limit(self):
        self.assertIsNone(pc.claude_reset("API Error: overloaded", NOW))

    def test_muse_iso_reset(self):
        got = pc.muse_reset("API error 429: Subscription quota exhausted. Your usage window resets at "
                            "2026-10-19T00:28:23Z. (rate_limit_error)", NOW)
        self.assertEqual(got, datetime(2026, 10, 19, 0, 28, 23, tzinfo=timezone.utc))

    def test_grok_limit_with_iso_reset(self):
        got = pc.grok_reset("Error: usage limit reached for your plan; resets at 2026-10-20T04:00:00Z", NOW)
        self.assertEqual(got, datetime(2026, 10, 20, 4, 0, tzinfo=timezone.utc))

    def test_grok_spent_pool_pauses(self):
        # 2026-10-19: the X plan's Grok pool ran dry with a 402, no reset time given.
        msg = 'API error (status 402 Payment Required): Grok Build usage balance exhausted'
        self.assertEqual(pc.grok_reset(msg, NOW), NOW + pc.timedelta(hours=1))

    def test_grok_ordinary_error_is_not_a_limit(self):
        self.assertIsNone(pc.grok_reset("grok timeout after 900s", NOW))

    def test_agy_ids_route_to_agy_plan(self):
        self.assertEqual(pc.plan_of("agy/claude-opus-5-5-medium"), "agy")   # Dec 9 block lifted 12 Dec 2026
        self.assertEqual(pc.plan_of("agy/claude-sonnet-5-5-medium"), "agy")
        self.assertEqual(pc.plan_of("cursor/composer-2.5"), "cursor")
        self.assertIsNone(pc.plan_of("agy/claude-opus-4-6-thinking"))   # left agy 19 Nov 2026: refused, not sent
        self.assertEqual(pc.plan_of("agy/gemini-4-neon-medium"), "agy")
        self.assertIsNone(pc.plan_of("agy/not-a-model"))
        self.assertEqual(pc.plan_of("claude-opus-5-5"), "claude")

    def test_agy_limit_pauses_one_hour_or_until_iso(self):
        self.assertEqual(pc.agy_reset("RESOURCE_EXHAUSTED: quota exceeded", NOW), NOW + pc.timedelta(hours=1))
        got = pc.agy_reset("quota exhausted; resets at 2026-10-24T22:00:00Z", NOW)
        self.assertEqual(got.isoformat(), "2026-10-24T22:00:00+00:00")

    def test_agy_ordinary_error_is_not_a_limit(self):
        self.assertIsNone(pc.agy_reset("agy timeout after 900s", NOW))

    def test_new_agy_models_route_to_agy(self):
        for m in ("gemini-4-neon-medium", "gemini-4-hydrogen-high"):
            self.assertEqual(pc.plan_of("agy/" + m), "agy")

    def test_carbon_is_never_routed(self):
        for m in ("agy/gemini-4-carbon-high", "agy/gemini-4-carbon-medium", "agy/gemini-4-carbon-low",
                  "agy/gemini-4-carbon-xhigh", "AGY/Gemini-4-Carbon-High"):
            self.assertIsNone(pc.plan_of(m))
        r = pc.chat("agy/gemini-4-carbon-high", [{"role": "user", "content": "hi"}])
        self.assertIn("never use Gemini Carbon", r["error"])
        self.assertNotIn("gemini-4-carbon-high", pc.AGY_MODELS)
        self.assertFalse(any(pc.BANNED_MODEL.search(m) for m in pc.DRAFTER_CHAIN + pc.REFEREE_CHAIN))

    def test_gemini_4_neon_hydrogen_route_to_agy_gemini_group(self):
        # 19 Nov 2026: listed by `agy models`; they share the Gemini group's meter and pause, not Argon's own.
        for m in ("gemini-4-neon-low", "gemini-4-neon-medium",
                  "gemini-4-neon-high", "gemini-4-neon-xhigh", "gemini-4-hydrogen-low", "gemini-4-hydrogen-medium",
                  "gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh"):
            self.assertEqual(pc.plan_of("agy/" + m), "agy")
            self.assertEqual(pc.pause_key("agy/" + m), "agy/gemini")
            self.assertEqual(pc.meter_keys("agy/" + m), ["agy-gemini"])
            self.assertEqual(pc._family("agy/" + m), "agy/gemini")   # shares Google's content screen
        self.assertIsNone(pc.plan_of("agy/gemini-4-carbon-xhigh"))   # not listed: refused, not sent

    def _long(self, replies, size=None):
        """Run _run_agy with a prompt over the cut; `replies` are the fake tool's result events, one per message."""
        sent = {}

        def fake_run(cmd, **kw):
            sent["cmd"], sent["input"] = cmd, kw.get("input")
            out = "\n".join(json.dumps({"event": "result", "result": r}) for r in replies)
            return mock.Mock(stdout=out, stderr="", returncode=0)
        prompt = "\n".join(f"LINE {i:06d} some words to fill the line up to a fair length" for i in range(1, 8001))
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(pc, "desktop_session", lambda: True), \
                mock.patch.object(pc, "AGY_CWD", Path(td) / "work"), \
                mock.patch.object(pc.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(pc, "agy_wait_turn", lambda: None):
            self.assertGreater(len(prompt.encode()), pc.AGY_PROMPT_MAX)
            text, is_err = pc._run_agy("agy/gemini-4-neon-medium", "", prompt)
        return text, is_err, sent, prompt

    def test_agy_sends_a_long_prompt_in_parts_and_never_short(self):
        # 20 Nov 2026: agy cuts one message at about 192,000 bytes; several messages in one conversation arrive whole.
        msgs = pc.agy_long_messages("x" * 10 + "\n" + "y" * 400000)
        self.assertTrue(all(len(m.encode()) < 190000 for m in msgs))
        n = len(msgs) - 1
        ok = [{"status": "SUCCESS", "response": f"OK {k}"} for k in range(1, n + 1)]
        text, is_err, sent, prompt = self._long([{"status": "SUCCESS", "response": "OK 1"}] * 0 + [])   # no replies at all
        self.assertTrue(is_err)
        lines = [json.loads(l) for l in sent["input"].splitlines()]
        parts = len(lines) - 1
        self.assertGreaterEqual(parts, 2)
        self.assertIn("-p=", sent["cmd"])
        joined = "".join(l["message"]["content"].split("-----\n", 1)[1] for l in lines[:-1])
        self.assertIn(prompt, joined)                       # every byte of the prompt went out, in order
        good = [{"status": "SUCCESS", "response": f"OK {k}"} for k in range(1, parts + 1)] + [{"status": "SUCCESS", "response": "the answer"}]
        text, is_err, _, _ = self._long(good)
        self.assertEqual((text, is_err), ("the answer", False))
        bad = list(good); bad[0] = {"status": "SUCCESS", "response": "I will summarize"}
        text, is_err, _, _ = self._long(bad)
        self.assertTrue(is_err)
        self.assertIn("part 1 was not acknowledged", text)
        text, is_err, _, _ = self._long(good[:-1])
        self.assertTrue(is_err)                             # a missing last turn is an error, not an answer

    def test_named_muse_models_route_to_the_muse_plan(self):
        # 20 Nov 2026: the queue ("muse") runs Spark 1.3; Wonder Full and the rest had no route at all.
        for m in ("muse/muse-wonder-full-1.0", "muse/muse-wonder-full-1.0@high", "muse/muse-wonder-1.0@max",
                  "muse/muse-spark-1.3", "muse/muse-ember-1.0@low"):
            self.assertEqual(pc.plan_of(m), "muse")
            self.assertEqual(pc._family(m), "muse")           # same topic screen as the queue
        for m in ("muse/muse-wonder-9", "muse/muse-wonder-full-1.0@ludicrous", "muse/", "muse-wonder-full-1.0"):
            self.assertIsNone(pc.plan_of(m))
        calls = []
        fake = mock.Mock(ask_muse=lambda name, effort, timeout_s=0, screen=True: (calls.append((name, effort, screen)) or (lambda p: "ok")))
        with mock.patch.dict(sys.modules, {"muse_exec": fake}), mock.patch.object(pc, "_slot", lambda *a: mock.MagicMock()):
            self.assertEqual(pc._run_muse_named("muse/muse-wonder-full-1.0", "hi"), ("ok", False))
            self.assertEqual(pc._run_muse_named("muse/muse-ember-1.0@low", "hi"), ("ok", False))
        self.assertEqual(calls, [("muse-wonder-full-1.0", pc.MUSE_NAMED_EFFORT, False), ("muse-ember-1.0", "low", False)])

    def test_a_doubled_muse_answer_from_the_queue_is_cut_to_one_copy(self):
        self.assertEqual(pc._undouble("@@LIST .\n@@LIST ."), "@@LIST .")
        self.assertEqual(pc._undouble("one answer"), "one answer")

    def test_will_not_send_names_a_local_refusal_before_any_guard_ticket(self):
        msgs = [{"role": "user", "content": "hello"}]
        self.assertIn("not a plan model", pc.will_not_send("agy/not-a-model", msgs))
        later = NOW + timedelta(hours=3)
        with mock.patch.object(pc, "_screen", lambda m, s, u: None), mock.patch.object(pc, "desktop_session", lambda: True):
            with mock.patch.object(pc, "blocked_until", lambda m, n=None: later):
                self.assertIn("held or paused", pc.will_not_send("agy/gemini-4-neon-medium", msgs))
            with mock.patch.object(pc, "blocked_until", lambda m, n=None: None):
                self.assertIsNone(pc.will_not_send("agy/gemini-4-neon-medium", msgs))
        with mock.patch.object(pc, "_screen", lambda m, s, u: "input looks like biomedical content"):
            self.assertIn("screened", pc.will_not_send("muse", msgs))
        with mock.patch.object(pc, "_screen", lambda m, s, u: None), mock.patch.object(pc, "blocked_until", lambda m, n=None: None), \
                mock.patch.object(pc, "desktop_session", lambda: False):
            self.assertIn("desktop session", pc.will_not_send("cursor/composer-2.5", msgs))
            self.assertIsNone(pc.will_not_send("muse", msgs))

    def test_claude_and_grok_take_an_effort_per_call(self):
        self.assertEqual(pc.base_effort("claude-opus-5-5@high"), ("claude-opus-5-5", "high"))
        self.assertEqual(pc.base_effort("grok-4.7"), ("grok-4.7", ""))
        self.assertEqual(pc.base_effort("muse/muse-wonder-full-1.0@high"), ("muse/muse-wonder-full-1.0@high", ""))
        self.assertEqual(pc.plan_of("claude-opus-5-5@high"), "claude")
        self.assertEqual(pc.plan_of("grok-4.7@xhigh"), "grok")
        self.assertIsNone(pc.plan_of("grok-4.7@ludicrous"))
        self.assertIsNone(pc.plan_of("agy/gemini-4-neon-medium@high"))    # agy names carry their own effort
        seen = []
        def fake_run(cmd, **kw):
            seen.append(cmd)
            return mock.Mock(stdout='{"result": "ok", "is_error": false, "text": "ok"}', stderr="", returncode=0)
        with mock.patch.object(pc.subprocess, "run", fake_run):
            pc._run_claude("claude-opus-5-5@high", "", "hi")
            pc._run_claude("claude-opus-5-5", "", "hi")
            pc._run_grok("grok-4.7@high", "", "hi")
            pc._run_grok("grok-4.7", "", "hi")
        self.assertEqual(seen[0][seen[0].index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(seen[0][seen[0].index("--effort") + 1], "high")
        self.assertNotIn("--effort", seen[1])
        self.assertEqual((seen[2][seen[2].index("-m") + 1], seen[2][seen[2].index("--reasoning-effort") + 1]), ("grok-4.7", "high"))
        self.assertEqual(seen[3][seen[3].index("--reasoning-effort") + 1], pc.GROK_EFFORT)

    def test_cursor_ids_route_to_cursor_plan(self):
        self.assertEqual(pc.plan_of("cursor/composer-2.5"), "cursor")
        # Models the plan does not include (2026-11-11) are not plan models: they would need bought credits.
        self.assertIsNone(pc.plan_of("cursor/gpt-5.5-low"))
        self.assertIsNone(pc.plan_of("cursor/claude-sonnet-5-5-low"))
        self.assertIn("cursor", pc.PLANS)

    def test_cursor_limit_pauses_one_hour_or_until_iso(self):
        msg = ("ActionRequiredError: GPT-5.5 is not included in your weekly usage Buy credits or switch to a "
               "Grok model to continue.")
        self.assertEqual(pc.cursor_reset(msg, NOW), NOW + pc.timedelta(hours=1))
        got = pc.cursor_reset("usage limit reached; resets at 2026-10-20T00:00:00Z", NOW)
        self.assertEqual(got, datetime(2026, 10, 20, 0, 0, tzinfo=timezone.utc))
        self.assertIsNone(pc.cursor_reset("cursor timeout after 900s", NOW))

    def test_grok_ids_route_to_the_grok_plan(self):
        self.assertEqual(pc.plan_of("grok-4.7-build-fast"), "grok")
        self.assertIsNone(pc.plan_of("@cf/zai-org/glm-5.2"))

    def test_budgets_file_is_the_one_live_setting(self):
        f = pc.STATE.with_name("budgets.json")
        try:
            f.write_text('{"claude": [7, 70]}')
            self.assertEqual(pc.budgets("claude"), (7, 70))
            self.assertEqual(pc.budgets("muse"), pc.BUDGETS["muse"])  # plans not in the file keep defaults
        finally:
            f.unlink(missing_ok=True)
        self.assertEqual(pc.budgets("claude"), pc.BUDGETS["claude"])

    def test_night_block_applies_in_its_hours(self):
        f = pc.STATE.with_name("budgets.json")
        h = NOW.astimezone().hour
        try:
            f.write_text(json.dumps({"claude": [15, 300], "night": {"hours": [h, (h + 1) % 24], "claude": [100, 900]}}))
            self.assertEqual(pc.budgets("claude", NOW), (100, 900))
            self.assertEqual(pc.budgets("claude", NOW + pc.timedelta(hours=2)), (15, 300))
            self.assertEqual(pc.budgets("muse", NOW), pc.BUDGETS["muse"])
        finally:
            f.unlink(missing_ok=True)

    def test_grok_report_splits_windows_at_limits(self):
        f = pc._ledger_path()
        rows = [{"at": "t1", "ok": True, "limit": False, "tokens": 100, "uncached": 60},
                {"at": "t2", "ok": True, "limit": False, "tokens": 50, "uncached": 50},
                {"at": "t3", "ok": False, "limit": True, "tokens": 0, "uncached": 0},
                {"at": "t4", "ok": False, "limit": True, "tokens": 0, "uncached": 0},
                {"at": "t5", "ok": True, "limit": False, "tokens": 30, "uncached": 30}]
        try:
            f.write_text("".join(json.dumps(r) + "\n" for r in rows))
            rep = pc.grok_report()
        finally:
            f.unlink(missing_ok=True)
        self.assertEqual(rep["windows"], [{"start": "t1", "tokens": 150, "uncached": 110, "calls": 2,
                                           "limit_at": "t3", "back_at": "t5"}])
        self.assertEqual(rep["since_reset"], {"start": "t5", "tokens": 30, "uncached": 30, "calls": 1})
        self.assertFalse(rep["limited_now"])

    def test_unreadable_reset_waits_an_hour(self):
        self.assertEqual(pc.claude_reset("Claude AI usage limit reached", NOW), NOW + pc.timedelta(hours=1))


class Waiting(unittest.TestCase):
    def setUp(self):
        fresh()
        self.clock = Clock()
        self.patches = [mock.patch.object(pc, "_now", self.clock.now), mock.patch.object(pc, "_sleep", self.clock.sleep),
                        mock.patch.object(pc.time, "time", self.clock.time)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_spent_window_waits_for_reset_then_retries_same_call(self):
        replies = iter([("You've hit your session limit · resets 2pm (America/New_York)", True), ('{"ok": true}', False)])
        with mock.patch.object(pc, "_run_claude", lambda *a: next(replies)):
            r = pc.chat("claude-haiku-5-5", [{"role": "user", "content": "x"}])
        self.assertEqual(r["content"], '{"ok": true}')
        self.assertGreaterEqual(self.clock.t, datetime(2026, 10, 19, 18, 0, tzinfo=timezone.utc).timestamp())

    def test_other_processes_see_the_pause(self):
        pc.pause("muse", NOW + pc.timedelta(minutes=30), "quota")
        self.assertEqual(pc.paused_until("muse", NOW), NOW + pc.timedelta(minutes=30))
        self.assertIsNone(pc.paused_until("claude", NOW))

    def test_hourly_budget_spaces_calls(self):
        with mock.patch.object(pc, "_run_claude", lambda *a: ("fine", False)):
            for _ in range(3):
                pc.chat("claude-sonnet-5-5", [{"role": "user", "content": "x"}])
        self.assertGreaterEqual(self.clock.t - NOW.timestamp(), 3600)  # third call waited for the hour

    def test_daily_budget_holds_until_the_oldest_call_ages_out(self):
        with mock.patch.object(pc, "_run_muse", lambda *a: ("fine", False)):
            for _ in range(3):
                pc.chat("muse", [{"role": "user", "content": "x"}])
            r = pc.chat("muse", [{"role": "user", "content": "x"}])  # 4th in a day: waits ~24 h > max wait
        self.assertIn(pc.PAUSED, r["error"])

    def test_gives_up_after_max_wait(self):
        pc.pause("claude", NOW + pc.timedelta(days=5), "weekly")
        with mock.patch.object(pc, "_run_claude", lambda *a: self.fail("must not call while paused")):
            r = pc.chat("claude-opus-5-5", [{"role": "user", "content": "x"}])
        self.assertIn(pc.PAUSED, r["error"])

    def test_muse_quota_message_pauses_muse_only(self):
        replies = iter([("Subscription quota exhausted. Your usage window resets at 2026-10-19T17:00:00Z.", True),
                        ("done", False)])
        with mock.patch.object(pc, "_run_muse", lambda *a: next(replies)):
            r = pc.chat("muse", [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}])
        self.assertEqual(r["content"], "done")
        self.assertIsNone(pc.paused_until("claude"))

    def test_muse_runner_down_waits_instead_of_failing(self):
        replies = iter([(f"{pc.RUNNER_DOWN}: heartbeat silent over 600s", True), ("drafted", False)])
        with mock.patch.object(pc, "_run_muse", lambda *a: next(replies)):
            r = pc.chat("muse", [{"role": "user", "content": "x"}])
        self.assertEqual(r["content"], "drafted")
        self.assertGreaterEqual(self.clock.t - NOW.timestamp(), 600)

    def test_auth_failure_pauses_briefly_and_spends_no_budget(self):
        # 2026-11-07: OAuth failures in the launchd lanes were counted against Claude's hourly budget.
        replies = iter([("Failed to authenticate: OAuth session expired and could not be refreshed", True),
                        ("checked", False)])
        with mock.patch.object(pc, "_run_claude", lambda *a: next(replies)):
            r = pc.chat("claude-sonnet-5-5", [{"role": "user", "content": "x"}])
        self.assertEqual(r["content"], "checked")
        self.assertEqual(json.loads(pc.STATE.read_text())["claude"]["calls_total"], 1)  # only the real call
        self.assertGreaterEqual(self.clock.t - NOW.timestamp(), pc.AUTH_PAUSE_S)
        self.assertLess(self.clock.t - NOW.timestamp(), pc.AUTH_PAUSE_S + 60)

    def test_cursor_limit_pauses_cursor_only_then_retries(self):
        replies = iter([("ActionRequiredError: Composer 2.5 is not included in your weekly usage Buy credits", True),
                        ('{"ok": true}', False)])
        with mock.patch.object(pc, "_run_cursor", lambda *a: next(replies)):
            r = pc.chat("cursor/composer-2.5", [{"role": "user", "content": "x"}])
        self.assertEqual(r["content"], '{"ok": true}')
        self.assertGreaterEqual(self.clock.t - NOW.timestamp(), 3600)
        self.assertIsNone(pc.paused_until("agy"))

    def test_agy_quota_pauses_only_that_model_family(self):
        # 2026-11-11: the 4 Nov "Individual quota reached" stop was Gemini alone; a spent Gemini
        # referee must not stop an agy Claude checker, while the plan budget stays shared.
        self.assertEqual(pc.pause_key("agy/gemini-4-neon-medium"), "agy/gemini")
        self.assertEqual(pc.pause_key("agy/claude-opus-5-5-medium"), "agy/claude")
        self.assertEqual(pc.pause_key("claude-sonnet-5-5"), "claude")
        self.assertEqual(pc.DOORS["claude-opus-5-5"], ("agy/claude-opus-5-5-medium",))
        self.assertEqual(pc.DOORS["claude-sonnet-5-5"], ("agy/claude-sonnet-5-5-medium",))
        replies = iter([("Individual quota reached. Please upgrade your subscription. Resets in 167h35m32s.", True)])
        with mock.patch.object(pc, "_run_agy", lambda *a: next(replies)), mock.patch.object(pc, "MAX_WAIT_S", 60):
            r = pc.chat("agy/gemini-4-neon-medium", [{"role": "user", "content": "x"}])
        self.assertIn(pc.PAUSED, r["error"])
        self.assertIsNotNone(pc.paused_until("agy/gemini"))
        self.assertIsNone(pc.paused_until("agy/claude"))
        self.assertIn("agy/gemini", pc.status()["agy"]["model_pauses"])
        pc.pause("agy", NOW + pc.timedelta(days=2), "whole plan")  # a whole-plan pause still covers every family
        self.assertIsNotNone(pc.paused_until("agy/claude"))

    # 9 Dec 2026: live DOORS is empty (no included second door for Claude); the door mechanism is tested with a test door.
    @mock.patch.dict(pc.DOORS, {"claude-opus-5-5": ("cursor/claude-opus-5-5-high",), "claude-sonnet-5-5": ("cursor/claude-opus-5-5-medium",),
                                "cursor/claude-opus-5-5-high": ("claude-opus-5-5",)})
    @mock.patch.object(pc, "CURSOR_MODELS", {"composer-2.5", "claude-opus-5-5-high", "claude-opus-5-5-medium"})
    @mock.patch.object(pc, "SPILL", True)
    def test_second_door_when_own_plan_would_wait(self):
        # Owner 2026-11-11: own subscription first; the same model on another plan only when the own
        # plan would wait and the other has room.
        msg = [{"role": "user", "content": "x"}]
        with mock.patch.object(pc, "_run_claude", lambda *a: ("own", False)), mock.patch.object(pc, "_run_cursor", lambda *a: ("second", False)):
            r = pc.chat("claude-opus-5-5", msg)
            self.assertEqual((r["content"], r.get("door")), ("own", None))          # room on its own plan: no second door
            pc.pause("claude", NOW + pc.timedelta(hours=3), "weekly limit")
            self.assertEqual(pc.route("claude-opus-5-5")[0], "cursor/claude-opus-5-5-high")
            r = pc.chat("claude-opus-5-5", msg)
            self.assertEqual((r["content"], r["door"]), ("second", "cursor/claude-opus-5-5-high"))
            self.assertEqual(pc.status()["second_door_calls"], {"claude-opus-5-5 -> cursor/claude-opus-5-5-high": 1})
            self.assertEqual(pc.chat("claude-haiku-5-5", msg, _max_wait=60).get("door"), None)   # no door listed: it waits
            pc.pause("cursor", NOW + pc.timedelta(hours=4), "quota")                # both doors shut: wait on the own plan
            self.assertEqual(pc.route("claude-opus-5-5")[0], "claude-opus-5-5")
            r = pc.chat("claude-opus-5-5", msg)
            self.assertEqual((r["content"], r.get("door")), ("own", None))
            self.assertGreaterEqual(self.clock.t - NOW.timestamp(), 3 * 3600)

    # 9 Dec 2026: live DOORS is empty (no included second door for Claude); the door mechanism is tested with a test door.
    @mock.patch.dict(pc.DOORS, {"claude-opus-5-5": ("cursor/claude-opus-5-5-high",), "claude-sonnet-5-5": ("cursor/claude-opus-5-5-medium",),
                                "cursor/claude-opus-5-5-high": ("claude-opus-5-5",)})
    @mock.patch.object(pc, "CURSOR_MODELS", {"composer-2.5", "claude-opus-5-5-high", "claude-opus-5-5-medium"})
    @mock.patch.object(pc, "SPILL", True)
    def test_second_door_short_wait_and_switch_off(self):
        msg = [{"role": "user", "content": "x"}]
        with mock.patch.object(pc, "_run_claude", lambda *a: ("own", False)), mock.patch.object(pc, "_run_cursor", lambda *a: ("second", False)):
            pc.pause("claude", NOW + pc.timedelta(seconds=120), "short")           # under 5 min: wait, do not switch
            self.assertEqual(pc.chat("claude-sonnet-5-5", msg).get("door"), None)
            pc.pause("claude", self.clock.now() + pc.timedelta(hours=2), "long")
            with mock.patch.object(pc, "SPILL", False):
                self.assertEqual(pc.route("claude-sonnet-5-5")[0], "claude-sonnet-5-5")
                self.assertEqual(pc.chat("claude-sonnet-5-5", msg).get("door"), None)

    # 9 Dec 2026: live DOORS is empty (no included second door for Claude); the door mechanism is tested with a test door.
    @mock.patch.dict(pc.DOORS, {"claude-opus-5-5": ("cursor/claude-opus-5-5-high",), "claude-sonnet-5-5": ("cursor/claude-opus-5-5-medium",),
                                "cursor/claude-opus-5-5-high": ("claude-opus-5-5",)})
    @mock.patch.object(pc, "CURSOR_MODELS", {"composer-2.5", "claude-opus-5-5-high", "claude-opus-5-5-medium"})
    @mock.patch.object(pc, "SPILL", True)
    def test_second_door_failure_falls_back_to_waiting(self):
        msg = [{"role": "user", "content": "x"}]
        with mock.patch.object(pc, "_run_claude", lambda *a: ("own", False)), mock.patch.object(pc, "_run_cursor", lambda *a: ("cursor crashed", True)):
            pc.pause("cursor", NOW + pc.timedelta(hours=1), "quota")
            r = pc.chat("cursor/claude-opus-5-5-high", msg)                         # the reverse door: the Claude plan
            self.assertEqual((r["content"], r["door"]), ("own", "claude-opus-5-5"))
            pc.pause("claude", self.clock.now() + pc.timedelta(hours=1), "limit")
        with mock.patch.object(pc, "_run_claude", lambda *a: ("own", False)), mock.patch.object(pc, "_run_cursor", lambda *a: ("cursor crashed", True)):
            fresh()
            pc.pause("claude", self.clock.now() + pc.timedelta(hours=1), "limit")
            r = pc.chat("claude-opus-5-5", msg)                                     # second door errors: own plan after the wait
            self.assertEqual((r["content"], r.get("door")), ("own", None))

    # 9 Dec 2026: live DOORS is empty (no included second door for Claude); the door mechanism is tested with a test door.
    @mock.patch.dict(pc.DOORS, {"claude-opus-5-5": ("cursor/claude-opus-5-5-high",), "claude-sonnet-5-5": ("cursor/claude-opus-5-5-medium",),
                                "cursor/claude-opus-5-5-high": ("claude-opus-5-5",)})
    @mock.patch.object(pc, "CURSOR_MODELS", {"composer-2.5", "claude-opus-5-5-high", "claude-opus-5-5-medium"})
    @mock.patch.object(pc, "SPILL", True)
    def test_meter_high_sends_background_calls_to_the_second_door(self):
        msg = [{"role": "user", "content": "x"}]
        mdir = Path(TMP) / "meters"
        mdir.mkdir(exist_ok=True)
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "_run_claude", lambda *a: ("own", False)), \
                mock.patch.object(pc, "_run_cursor", lambda *a: ("second", False)):
            t = self.clock.t
            (mdir / "claude.json").write_text(json.dumps({"at": t, "windows": {"five_hour": {"used_percentage": 40, "resets_at": t + 3600},
                                                                                "seven_day": {"used_percentage": 100, "resets_at": t + 86400}}}))
            self.assertTrue(pc.tight("claude"))
            self.assertEqual(pc.chat("claude-opus-5-5", msg)["door"], "cursor/claude-opus-5-5-high")
            pc.pause("cursor", self.clock.now() + pc.timedelta(hours=1), "quota")
            self.assertEqual(pc.route("cursor/claude-opus-5-5-high")[0], "cursor/claude-opus-5-5-high")   # never onto a plan whose meter is high
            (mdir / "claude.json").write_text(json.dumps({"at": t, "windows": {"seven_day": {"used_percentage": 100, "resets_at": t - 5}}}))
            self.assertFalse(pc.tight("claude"))                                    # the window has reset: the reading is dead
            (mdir / "claude.json").write_text("not json")
            self.assertEqual(pc.meter("claude"), {})
            self.assertIn("no meter", pc.table())

    def test_meter_well_under_pace_raises_the_background_budget(self):
        mdir = Path(TMP) / "meters2"
        mdir.mkdir(exist_ok=True)
        t = self.clock.t
        week = 7 * 86400

        def put(used, days_left, at=t):
            (mdir / "claude.json").write_text(json.dumps({"at": at, "windows": {"seven_day": {"used_percentage": used, "resets_at": t + days_left * 86400}}}))
        with mock.patch.object(pc, "METER_DIR", mdir):
            base = pc.budgets("claude")
            put(20, 3)                                   # 4 of 7 days gone (57%), 20% used: 37 points under pace
            self.assertTrue(pc.spare("claude"))
            self.assertEqual(pc.budgets("claude"), (base[0], int(base[1] * 1.5)))
            put(50, 3)                                   # 7 points under pace: not enough
            self.assertFalse(pc.spare("claude"))
            self.assertEqual(pc.budgets("claude"), base)
            put(5, 6.9)                                  # the window has only just begun
            self.assertFalse(pc.spare("claude"))
            put(62, 0.5)                                 # under pace but over 60% used
            self.assertFalse(pc.spare("claude"))
            put(20, 3, at=t - 7 * 3600)                  # a reading 7 hours old is not trusted
            self.assertFalse(pc.spare("claude"))
            self.assertFalse(pc.spare("grok"))           # no meter, no extra

    def test_muse_and_agy_usage_are_parsed_into_meters(self):
        # Real outputs, 2026-11-11 (Mini).
        muse = ('{"schemaVersion":1,"allowance":{"tier":"Muse Code High Usage","window":{"usedPercent":0,"resetsAtMs":1794426654000},'
                '"weekly":{"usedPercent":1,"resetsAtMs":1794787200000},"asOfMs":1794424826858,"source":"mint"},"reason":null,"hint":null}')
        self.assertEqual(pc.parse_muse_usage(muse), {"muse": {"five_hour": {"used_percentage": 0.0, "resets_at": 1794426654.0},
                                                              "seven_day": {"used_percentage": 1.0, "resets_at": 1794787200.0}}})
        self.assertEqual(pc.parse_muse_usage("muse usage: not logged in: run `muse login` first"), {})
        self.assertEqual(pc.parse_muse_usage('{"allowance": null, "reason": "locked"}'), {})
        agy = ("Gemini Models\tWeekly Limit Remaining\t97%\t2026-11-17T21:30:57Z\n"
               "Gemini Models\tFive Hour Limit Remaining\t100%\t2026-11-12T00:21:31Z\n"
               "Claude and GPT models\tWeekly Limit Remaining\t18%\t2026-11-17T21:41:20Z\n"
               "Claude and GPT models\tFive Hour Limit Remaining\t0%\t2026-11-11T20:12:32Z\n"
               "Gemini 4 Argon\tGemini 4 Argon Weekly Limit\t24%\t2026-11-17T21:30:51Z\n")
        got = pc.parse_agy_usage(agy)
        self.assertEqual(sorted(got), ["agy-argon", "agy-claude", "agy-gemini", "agy-gpt-oss"])
        self.assertEqual(got["agy-claude"]["seven_day"]["used_percentage"], 82.0)
        self.assertEqual(got["agy-claude"]["five_hour"]["used_percentage"], 100.0)
        self.assertEqual(got["agy-gpt-oss"], got["agy-claude"])
        self.assertEqual(got["agy-gemini"]["seven_day"]["used_percentage"], 3.0)
        self.assertEqual(got["agy-argon"], {"seven_day": {"used_percentage": 76.0, "resets_at": 1794951051.0}})
        self.assertEqual(pc.parse_agy_usage("I cannot show usage.\nSome\ttext\twithout\tnumbers"), {})

    def test_ultra_panel_without_argon_row_updates_argon_from_gemini(self):
        # Real panel after the owner's Google AI Ultra upgrade, 2026-11-19 (Mini): two groups, no Argon row.
        agy = ("Gemini Models\tWeekly Limit Remaining\t100%\t2026-11-26T16:26:28Z\n"
               "Gemini Models\tFive Hour Limit Remaining\t100%\t2026-11-19T21:26:28Z\n"
               "Claude and GPT models\tWeekly Limit Remaining\t100%\t2026-11-26T16:26:28Z\n"
               "Claude and GPT models\tFive Hour Limit Remaining\t100%\t2026-11-19T21:26:28Z\n")
        got = pc.parse_agy_usage(agy)
        self.assertEqual(sorted(got), ["agy-argon", "agy-claude", "agy-gemini", "agy-gpt-oss"])
        self.assertEqual(got["agy-argon"], got["agy-gemini"])
        self.assertEqual(got["agy-argon"]["seven_day"]["used_percentage"], 0.0)
        # A panel that still has its own Argon row keeps Argon's own reading (Pro tier).
        pro = agy + "Gemini 4 Argon\tGemini 4 Argon Weekly Limit\t24%\t2026-11-17T21:30:51Z\n"
        self.assertEqual(pc.parse_agy_usage(pro)["agy-argon"]["seven_day"]["used_percentage"], 76.0)

    def test_shared_binary_reads_each_cli_meter_and_preserves_last_good_value(self):
        mdir = self._meters("weekly-cli")
        def reply(used):
            return mock.Mock(stdout=json.dumps({"status": "ok", "period": "weekly", "usedPercent": used,
                                                "resetsAt": "2030-01-01T00:00:00Z"}))
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "CURSOR", pc.GROK), \
                mock.patch.object(pc.subprocess, "run", side_effect=[reply(4), reply(7), reply(101), reply(None)]):
            pc._grok_usage_note()
            pc._grok_usage_note()
            self.assertEqual(pc.meter("grok")["seven_day"]["used_percentage"], 4)
            self.assertEqual(pc.meter("cursor")["seven_day"]["used_percentage"], 7)

    def test_fresh_panel_with_room_clears_a_stale_agy_pause(self):
        far = (pc._now() + timedelta(days=5)).isoformat()
        with pc._state() as s:
            s["agy/claude"] = {"paused_until": far, "why": "Individual quota reached"}
            s["agy/gemini"] = {"paused_until": far, "why": "Individual quota reached"}
        room = {"seven_day": {"used_percentage": 0.0, "resets_at": 0}, "five_hour": {"used_percentage": 0.0, "resets_at": 0}}
        full = {"seven_day": {"used_percentage": 100.0, "resets_at": 0}}
        self.assertEqual(pc._clear_agy_pauses_with_room({"agy-claude": room, "agy-gemini": full}), ["agy/claude"])
        self.assertIsNone(pc.paused_until("agy/claude"))
        self.assertIsNotNone(pc.paused_until("agy/gemini"))      # still over the hold line: the pause stands

    @mock.patch.object(pc, "SPILL", True)
    def test_group_meters_steer_only_their_own_models(self):
        mdir = Path(TMP) / "meters3"
        mdir.mkdir(exist_ok=True)
        t = self.clock.t
        with mock.patch.object(pc, "_grok_usage_note", lambda: "no meter yet"), mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "_read_muse_usage", lambda: ""), \
                mock.patch.object(pc, "_read_agy_usage", lambda: "Claude and GPT models\tWeekly Limit Remaining\t8%\t2030-01-01T00:00:00Z\n"
                                                                 "Gemini Models\tWeekly Limit Remaining\t97%\t2030-01-01T00:00:00Z\n"
                                                                 "Gemini 4 Argon\tGemini 4 Argon Weekly Limit\t5%\t2030-01-01T00:00:00Z\n"):
            self.assertEqual(pc.refresh_meters(force=True), {"muse": [], "agy": ["agy-argon", "agy-claude", "agy-gemini", "agy-gpt-oss"], "grok": [], "cursor": [], "grok_json": "no meter yet"})
            self.assertEqual(pc.meter_keys("agy/gemini-4-neon-medium"), ["agy-gemini"])
            self.assertFalse(pc.tight("agy/gemini-4-neon-medium"))
            self.assertFalse(pc.tight("claude-opus-5-5"))
            self.assertEqual(pc.route("claude-opus-5-5")[0], "claude-opus-5-5")
            pc.pause("claude", self.clock.now() + pc.timedelta(hours=2), "limit")
            self.assertEqual(pc.route("claude-opus-5-5")[0], "agy/claude-opus-5-5-medium")
            self.assertIn("agy-claude", pc.status()["agy"]["group_meters"])
            self.assertTrue(pc.door_open("agy/claude-opus-5-5-medium"))
            self.assertEqual(pc.refresh_meters(), {})                       # off in tests unless forced
        with mock.patch.object(pc, "_grok_usage_note", lambda: "no meter yet"), mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "_read_muse_usage", side_effect=OSError("no muse")), \
                mock.patch.object(pc, "_read_agy_usage", lambda: ""):
            got = pc.refresh_meters(force=True)                             # a failing reader is not an error
            self.assertIn("muse_error", got)
            self.assertTrue((mdir / "agy-claude.json").exists())            # and the last good reading stays

    def test_meter_read_never_starts_an_agy_sign_in(self):
        # 2026-11-11: a meter read on a Mac with no lane sign-in opened a Google sign-in window. 18 Nov: lane calls
        # use the owner's sign-in, reachable only in the desktop session; outside it, or with no lane folder, no call.
        home = Path(tempfile.mkdtemp())
        ran = []
        with mock.patch.object(pc, "AGY_HOME", home / "lane"), mock.patch.object(pc, "AGY_CWD", home / "lane" / "work"), \
                mock.patch.object(pc.subprocess, "run", lambda *a, **k: ran.append(a) or mock.Mock(stdout="{}")), \
                mock.patch.object(pc, "desktop_session", lambda: True):
            self.assertFalse(pc.agy_signed_in())                        # no lane folder
            self.assertEqual(pc._read_agy_usage(), "")
            self.assertEqual(ran, [])                                   # agy was not started
            self.assertFalse((home / "lane").exists())                  # and the lane folder was not created
            (home / "lane" / "work").mkdir(parents=True)
            self.assertTrue(pc.agy_signed_in())
        with mock.patch.object(pc, "AGY_CWD", home / "lane" / "work"), mock.patch.object(pc, "desktop_session", lambda: False):
            self.assertFalse(pc.agy_signed_in())                        # plain ssh: the owner's keychain is out of reach

    def test_single_session_native_cancelled_bill_is_checked_independently_of_success(self):
        import copy
        sid="11111111-2222-4333-8444-111111111111"
        req="21111111-2222-4333-8444-111111111111"
        row=dict(inputTokens=10,outputTokens=7,cacheReadInputTokens=20,cacheCreationInputTokens=2,modelCalls=2)
        response=dict(session_id=sid,sessionId=sid,requestId=req,request_id=req,cwd=str(__import__("pathlib").Path("/tmp").resolve()),
            usage=dict(input_tokens=10,inputTokens=10,output_tokens=7,outputTokens=7,
                cache_read_input_tokens=20,cacheReadTokens=20,cache_creation_input_tokens=2,cacheWriteTokens=2,total_tokens=39),
            num_turns=2,modelUsage={"grok-4.7":row},type="result",stopReason="cancelled",subtype="error")
        def observe(data):
            return pc._native_result_usage(data,sid,"/tmp")
        self.assertEqual(observe(response),(39,20,"grok-4.7"))
        for wrong in ({"session_id":req},{"requestId":sid},{"cwd":"/home"},{"num_turns":0},{"num_turns":True},
                      {"type":"progress"},{"modelUsage":{}},{"usage":{}},{"modelUsage":{"one":row,"two":row}}):
            self.assertIsNone(observe({**response,**wrong}))
        for key in response["usage"]:
            broken=copy.deepcopy(response)
            broken["usage"][key]+=1
            self.assertIsNone(observe(broken))
        for key in row:
            broken=copy.deepcopy(response)
            broken["modelUsage"]["grok-4.7"][key]+=1
            self.assertIsNone(observe(broken))

    def test_grok_and_cursor_usage_panels_are_parsed(self):
        # Panel text as captured on the Mini, 2026-11-11 3:11 PM ET.
        now = datetime(2026, 11, 11, 20, 11, tzinfo=timezone.utc)
        grok = "Context usage\nUsage limit\nSession info\n│────│\nWeekly limit (SuperGrok Plus)\n█████████\n░░░░░░░░░░░░░\n31%\nResets: November 14, 11:10\nLoading session usage…\n"
        got = pc.parse_grok_panel(grok, now)["grok"]["seven_day"]
        self.assertEqual(got["used_percentage"], 31.0)
        self.assertEqual(datetime.fromtimestamp(got["resets_at"]).strftime("%Y-%m-%d %H:%M"), "2026-11-14 11:10")
        cursor = ("Loading usage data...\nUsage\n•\nSuper\nResets Nov 14\nMonthly plan and on-demand usage\nCategory\nCurrent\n"
                  "Included 31% used\n████\n░░░░\nAuto\n31% used\nAPI\n0% used\nOn-Demand $0\nNo monthly limit\n")
        got = pc.parse_cursor_panel(cursor, now)["cursor"]["plan"]
        self.assertEqual(got["used_percentage"], 31.0)
        self.assertEqual(datetime.fromtimestamp(got["resets_at"]).strftime("%Y-%m-%d %H:%M"), "2026-11-14 23:59")
        self.assertEqual(pc.parse_grok_panel("❯ /usage\nSign in to Grok\n", now), {})
        self.assertEqual(pc.parse_cursor_panel("Loading usage data...\n", now), {})
        jan = pc.parse_grok_panel("Weekly limit (X)\n90%\nResets: January 2, 09:00\n", datetime(2026, 12, 30, 12, tzinfo=timezone.utc))
        self.assertEqual(datetime.fromtimestamp(jan["grok"]["seven_day"]["resets_at"]).year, 2027)   # the panel prints no year
        self.assertEqual(pc._tui_panel(["/bin/echo"], Path(TMP)), "")                               # off in tests

    def _meters(self, name):
        mdir = Path(TMP) / name
        mdir.mkdir(exist_ok=True)
        for f in mdir.glob("*.json"):
            f.unlink()
        return mdir

    def _put(self, mdir, key, used, hours_left, window="seven_day"):
        t = self.clock.t
        (mdir / f"{key}.json").write_text(json.dumps({"at": t, "windows": {window: {"used_percentage": used, "resets_at": (t + hours_left * 3600) if hours_left else 0}}}))

    def test_status_names_the_hold_so_watchers_do_not_call_it_a_stall(self):
        # Spark's babysitter, 15 Nov 2026: claude calls_total flat for 5 h read as a stall; it was the 90% hold.
        mdir = self._meters("hold-status")
        with mock.patch.object(pc, "METER_DIR", mdir):
            self._put(mdir, "claude", 79, 3)
            st = pc.status()["claude"]
            self.assertIsNone(st["held_until"])
            self.assertEqual(st["budget_wait_s"], 0)
            self.assertEqual(st["hold_pct"], 100.0)
            self._put(mdir, "claude", 100, 3)
            held = datetime.fromisoformat(pc.status()["claude"]["held_until"])
            self.assertLess(abs(held.timestamp() - (self.clock.t + 3 * 3600)), 2)

    def test_status_names_a_spent_daily_budget(self):
        with mock.patch.object(pc, "_run_muse", lambda *a: ("fine", False)):
            for _ in range(3):
                pc.chat("muse", [{"role": "user", "content": "x"}])
        self.assertGreater(pc.status()["muse"]["budget_wait_s"], 3600)

    def test_full_meter_holds_background_calls_until_the_window_resets(self):
        msg = [{"role": "user", "content": "x"}]
        mdir = self._meters("hold1")
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "_run_grok", lambda *a: ("ok", False)), \
                mock.patch.object(pc, "_grok_ledger", lambda **k: None):
            self._put(mdir, "grok", 99, 3)
            self.assertIsNone(pc.hold_until("grok-4.7"))
            self.assertEqual(pc.chat("grok-4.7", msg)["content"], "ok")
            self.assertLess(self.clock.t - NOW.timestamp(), 5)             # capacity available
            self._put(mdir, "grok", 100, 2 / 60.0)                          # short 2-min hold: waits cleanly
            self.assertIn("HELD", pc.table())
            self.assertIn("own plan", pc.route("grok-4.7")[1])             # Grok has no second door
            self.assertEqual(pc.chat("grok-4.7", msg)["content"], "ok")
            self.assertGreaterEqual(self.clock.t - NOW.timestamp(), 120)
            self.assertLess(self.clock.t - NOW.timestamp(), 300)
            self._put(mdir, "grok", 100, 3)                                 # 3-hour hold: fails fast, never sleeps hours
            t_before = self.clock.t
            self.assertIn(pc.PAUSED, pc.chat("grok-4.7", msg)["error"])
            self.assertLess(self.clock.t - t_before, 5)
            self._put(mdir, "grok", 100, 9)                                 # past the longest wait: the caller is told why
            r = pc.chat("grok-4.7", msg)
            self.assertIn(pc.PAUSED, r["error"])
            self.assertIn("meter at 100%", r["error"])
            with mock.patch.object(pc, "HOLD", False):                     # a run the owner asked for
                self.assertEqual(pc.chat("grok-4.7", msg)["content"], "ok")
            self._put(mdir, "grok", 100, 0)                                 # no reset time given: read again later, never forever
            with mock.patch.object(pc, "MAX_WAIT_S", 3 * 3600):
                self.assertIn(pc.PAUSED, pc.chat("grok-4.7", msg)["error"])

    def test_fresh_capacity_beats_local_call_counts_and_weekly_pacing(self):
        mdir = self._meters("pace")
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "budgets", return_value=(1, 1)):
            for key, model, plan in [("agy-gemini", "agy/gemini-4-neon-high", "agy"),
                                     ("claude", "claude-sonnet-5-5", "claude"), ("codex", "codex", "codex")]:
                pc._record_call(plan, self.clock.now())
                self.assertFalse(pc.door_open(model))
                self._put(mdir, key, 32, 162)
                self.assertTrue(pc.door_open(model))
                self._put(mdir, key, 99, 162)
                self.assertTrue(pc.door_open(model))
                self._put(mdir, key, 100, 3, window="five_hour")
                self.assertFalse(pc.door_open(model))
            self._put(mdir, "codex", 28, 162)
            self.clock.t += 7 * 3600
            self.assertFalse(pc.door_open("codex"))

    @mock.patch.object(pc, "SPILL", True)
    def test_hold_takes_a_second_door_first_and_group_meters_hold_only_their_models(self):
        msg = [{"role": "user", "content": "x"}]
        mdir = self._meters("hold2")
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "_run_claude", lambda *a: ("own", False)), \
                mock.patch.object(pc, "_run_agy", lambda *a: ("agy", False)):
            self._put(mdir, "agy-claude", 100, 40)
            self.assertEqual(pc.chat("agy/gemini-4-neon-medium", msg)["content"], "agy")      # another group: not held
            self.assertLess(self.clock.t - NOW.timestamp(), 5)
            self.assertIsNone(pc.hold_until("agy/gemini-4-neon-medium"))

    @mock.patch.object(pc, "SPILL", True)
    def test_gemini_key_calls_go_to_the_subscription_first(self):
        # Owner 19 Nov 2026: "default to the sub and not rely on the key until we hit limits".
        msg = [{"role": "user", "content": "x"}]
        mdir = self._meters("gemkey1")
        key_calls = []
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "desktop_session", lambda: True), \
                mock.patch.object(pc, "_run_agy", lambda *a: ("sub", False)), \
                mock.patch.object(pc, "_run_gemkey", lambda *a: key_calls.append(a) or ("key", False, None)):
            r = pc.chat("gemini-api/gemini-3.8-flash", msg)
            self.assertEqual(r["content"], "sub")
            self.assertNotIn("door", r)
            self.assertEqual(key_calls, [])
            self.assertEqual(pc.chat("agy/gemini-4-neon-medium", msg)["content"], "sub")
            self.assertEqual(key_calls, [])
            # Only naming the key permits spending it if the subscription is held.
            self._put(mdir, "agy-gemini", 100, 20)
            r = pc.chat("gemini-api/gemini-3.8-flash", msg)
            self.assertEqual((r["content"], r["door"]), ("key", "gemini-api/gemini-3.8-flash"))
            r = pc.chat("agy/gemini-4-neon-medium", msg)
            self.assertIn(pc.PAUSED, r["error"])
            self.assertEqual(len(key_calls), 1)
            self.assertLess(self.clock.t - NOW.timestamp(), 5)              # no waiting on the held plan

    @mock.patch.object(pc, "SPILL", True)
    def test_gemini_key_direct_and_outside_the_desktop_session(self):
        msg = [{"role": "user", "content": "x"}]
        self._meters("gemkey2")
        with mock.patch.object(pc, "METER_DIR", Path(TMP) / "gemkey2"), \
                mock.patch.object(pc, "_run_agy", lambda *a: self.fail("the subscription must not be tried")), \
                mock.patch.object(pc, "_run_gemkey", lambda *a: ("key", False, None)):
            with mock.patch.object(pc, "desktop_session", lambda: True):
                self.assertEqual(pc.chat("gemini-api/gemini-3.8-flash", msg, direct=True)["content"], "key")
            with mock.patch.object(pc, "desktop_session", lambda: False):   # explicitly asked for the key
                r = pc.chat("gemini-api/gemini-3.8-flash", msg)
                self.assertEqual((r["content"], r["door"]), ("key", "gemini-api/gemini-3.8-flash"))
        self.assertEqual(pc.plan_of("gemini-api/gemini-3.8-flash"), "gemkey")
        self.assertIsNone(pc.plan_of("gemini-api/gemini-9-unknown"))
        self.assertEqual(pc._family("gemini-api/gemini-3.8-flash"), "agy/gemini")   # one quarantine for Google's filter

    @mock.patch.object(pc, "SPILL", True)
    def test_full_gemini_key_day_pauses_only_the_key_and_the_subscription_waits(self):
        msg = [{"role": "user", "content": "x"}]
        mdir = self._meters("gemkey3")
        tomorrow = NOW + pc.timedelta(hours=10)
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "desktop_session", lambda: True), \
                mock.patch.object(pc, "_run_agy", lambda *a: ("sub", False)), \
                mock.patch.object(pc, "_run_gemkey", lambda *a: ("Gemini key: today's batch of 50 is used (over_plan)", True, tomorrow)):
            self._put(mdir, "agy-gemini", 100, 3 / 60.0)
            key = pc.chat("gemini-api/gemini-3.8-flash", msg, _max_wait=0)
            self.assertIn(pc.PAUSED, key["error"])
            r = pc.chat("agy/gemini-4-neon-medium", msg)
            self.assertEqual(r["content"], "sub")                           # key closed: waited 3 min for the subscription
            self.assertIsNotNone(pc.paused_until("gemkey"))
            self.assertIsNone(pc.paused_until("agy/gemini"))

    def test_gemini_key_lane_off_in_tests_never_calls_out(self):
        text, err, until = pc._run_gemkey("gemini-api/gemini-3.8-flash", "", "hello", 10)
        self.assertTrue(err)
        self.assertIn("refusing", text)
        self.assertIsNone(until)

    def test_held_plan_fails_fast_instead_of_sleeping_hours(self):
        # 2026-12-05 (Claude alert): lanes slept 6h inside chat() on a moving meter hold and missed lanes.restart.
        msg = [{"role": "user", "content": "x"}]
        mdir = self._meters("hold_fast")
        with mock.patch.object(pc, "METER_DIR", mdir), mock.patch.object(pc, "_run_grok", lambda *a: ("ok", False)),                 mock.patch.object(pc, "_grok_ledger", lambda **k: None):
            self._put(mdir, "grok", 100, 5)  # 5 hours left (< 6h MAX_WAIT_S, > 5m HOLD_MAX_WAIT_S)
            t0 = self.clock.t
            res = pc.chat("grok-4.7", msg)
            self.assertIn(pc.PAUSED, res["error"])
            self.assertIn("meter at 100%", res["error"])
            self.assertEqual(self.clock.t, t0)  # zero sleep
            with mock.patch.object(pc, "HOLD_MAX_WAIT_S", 0.0):
                self._put(mdir, "grok", 100, 1 / 60.0)  # even a 1-min hold fails immediately when HOLD_MAX_WAIT_S=0
                t1 = self.clock.t
                res2 = pc.chat("grok-4.7", msg)
                self.assertIn(pc.PAUSED, res2["error"])
                self.assertEqual(self.clock.t, t1)


    @mock.patch.object(pc, "shared_agent_host", lambda: False)
    def test_pick_ranks_lanes_by_room(self):
        mdir = self._meters("pick")
        with mock.patch.object(pc, "METER_DIR", mdir):
            self._put(mdir, "grok", 31, 60)
            self._put(mdir, "muse", 1, 90)
            self._put(mdir, "agy-gemini", 3, 100)
            self._put(mdir, "agy-claude", 100, 100)
            got = pc.pick(["grok-4.7", "agy/claude-opus-5-5-medium", "cursor/composer-2.5", "muse", "agy/gemini-4-neon-medium", "nope"])
            self.assertEqual([g[0] for g in got], ["muse", "agy/gemini-4-neon-medium", "grok-4.7", "cursor/composer-2.5",
                                                   "agy/claude-opus-5-5-medium", "nope"])
            self.assertEqual([g[1] for g in got], [True, True, True, True, False, False])
            self.assertEqual(got[0][2], 99.0)
            self.assertIsNone(got[3][2])                                   # Cursor: no meter file here
            pc.pause("muse", self.clock.now() + pc.timedelta(hours=1), "quota")
            self.assertEqual(pc.pick(["muse", "grok-4.7"])[0][0], "grok-4.7")

    def test_lane_refusal_spends_no_budget(self):
        with mock.patch.object(pc, "_run_cursor", lambda *a: ("cursor lane folder /x is not private to this user; refusing", True)):
            r = pc.chat("cursor/composer-2.5", [{"role": "user", "content": "x"}])
        self.assertIn("call failed", r["error"])
        self.assertEqual(json.loads(pc.STATE.read_text()).get("cursor", {}).get("calls_total", 0), 0)

    def test_non_limit_error_is_returned_not_waited(self):
        with mock.patch.object(pc, "_run_claude", lambda *a: ("overloaded", True)):
            r = pc.chat("claude-haiku-5-5", [{"role": "user", "content": "x"}])
        self.assertIn("call failed", r["error"])
        self.assertLess(self.clock.t - NOW.timestamp(), 5)


class CursorLane(unittest.TestCase):
    """The lane folder: outside HOME, private, every tool denied (tested against the real CLI 2026-11-11)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=os.confstr(65537) if sys.platform == "darwin" else "/var/tmp")  # per-user temp, outside HOME like the real lane
        self.dir = Path(self.tmp) / "lane"
        self.p = mock.patch.object(pc, "CURSOR_DIR", self.dir)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_first_use_writes_deny_all_settings(self):
        self.assertEqual(pc._cursor_lane(), "")
        cfg = json.loads((self.dir / ".cursor" / "cli.json").read_text())
        self.assertEqual(cfg["permissions"]["allow"], [])
        self.assertTrue(set(pc.CURSOR_DENY_ALL) <= set(cfg["permissions"]["deny"]))
        self.assertEqual(self.dir.stat().st_mode & 0o077, 0)

    def test_refuses_a_folder_under_home(self):
        with mock.patch.object(pc, "CURSOR_DIR", Path.home() / ".cache" / "never-made-cursor-lane"):
            self.assertIn("under HOME", pc._cursor_lane())
        self.assertFalse((Path.home() / ".cache" / "never-made-cursor-lane").exists())

    def test_refuses_weakened_settings_or_extra_files(self):
        pc._cursor_lane()
        cfg = self.dir / ".cursor" / "cli.json"
        cfg.write_text(json.dumps({"permissions": {"allow": ["Read(**)"], "deny": pc.CURSOR_DENY_ALL}}))
        self.assertIn("deny every tool", pc._cursor_lane())
        cfg.write_text(json.dumps({"permissions": {"allow": [], "deny": ["Shell(*)"]}}))
        self.assertIn("deny every tool", pc._cursor_lane())
        cfg.write_text(json.dumps({"permissions": {"allow": [], "deny": pc.CURSOR_DENY_ALL}}))
        (self.dir / "AGENTS.md").write_text("do things")
        self.assertIn("must hold only", pc._cursor_lane())

    def test_refuses_a_shared_folder(self):
        pc._cursor_lane()
        os.chmod(self.dir, 0o755)
        self.assertIn("not private", pc._cursor_lane())

    @mock.patch.object(pc, "shared_agent_host", lambda: False)
    def test_run_reads_result_and_passes_no_tool_flags(self):
        seen = {}

        def fake_run(cmd, **kw):
            seen["cmd"], seen["input"] = cmd, kw.get("input")
            return mock.Mock(stdout=json.dumps({"type": "result", "is_error": False, "result": '{"ok": true}'}),
                             stderr="", returncode=0)
        with mock.patch.object(pc.subprocess, "run", fake_run), mock.patch.object(pc, "desktop_session", lambda: True):
            text, err = pc._run_cursor("cursor/composer-2.5", "SYS", "USER")
        self.assertEqual((text, err), ('{"ok": true}', False))
        cmd = seen["cmd"]
        self.assertEqual(cmd[cmd.index("--mode") + 1], "ask")
        self.assertEqual(cmd[cmd.index("--model") + 1], "composer-2.5")
        for flag in ("--force", "--yolo", "-f", "--approve-mcps"):
            self.assertNotIn(flag, cmd)
        self.assertIn("SYS", seen["input"])
        self.assertIn("USER", seen["input"])

    def test_run_plain_text_error_is_an_error(self):
        out = mock.Mock(stdout="ActionRequiredError: GPT-5.5 is not included in your weekly usage", stderr="", returncode=1)
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: out):
            text, err = pc._run_cursor("cursor/composer-2.5", "", "x")
        self.assertTrue(err)
        self.assertIsNotNone(pc.cursor_reset(text, NOW))


class ProviderSafety(unittest.TestCase):
    """Owner 18 Nov 2026: learn from a refusal so we are never blocked. Screen known triggers; never resend a refused input."""
    CHILD = ("Then the devil struck the house and killed all of Job's sons and daughters at their feast. "
             "The children were crushed under the roof, and the house became a tomb for the children.")

    def setUp(self):
        fresh()

    def test_child_harm_never_reaches_agy_gemini_or_muse(self):
        sent = []
        with mock.patch.object(pc, "_run_agy", lambda *a: sent.append(a) or ("{}", False)), \
             mock.patch.object(pc, "_run_muse", lambda *a: sent.append(a) or ("{}", False)):
            for m in ("agy/gemini-4-neon-medium", "muse"):
                r = pc.chat(m, [{"role": "user", "content": self.CHILD}])
                self.assertIn("screened", r["error"])
                self.assertTrue(r["error"].endswith("; refusing"))
        self.assertEqual(sent, [])

    def test_ordinary_text_still_goes(self):
        with mock.patch.object(pc, "_run_agy", lambda *a: ('{"ok": true}', False)):
            r = pc.chat("agy/gemini-4-neon-medium", [{"role": "user", "content": "Blessed are the peacemakers."}])
        self.assertEqual(r.get("content"), '{"ok": true}')

    def test_a_refused_input_is_quarantined_and_never_resent(self):
        calls = []

        def agy(*a):
            calls.append(a)
            return ("Error: response blocked: PROHIBITED_CONTENT", True)
        with mock.patch.object(pc, "_run_agy", agy):
            r1 = pc.chat("agy/gemini-4-neon-medium", [{"role": "user", "content": "some passage"}])
            r2 = pc.chat("agy/gemini-4-neon-medium", [{"role": "user", "content": "some passage"}])
        self.assertIn("quarantined", r1["error"])
        self.assertIn("never resent", r2["error"])
        self.assertEqual(len(calls), 1)

    def test_an_empty_reply_is_quarantined_too(self):
        calls = []
        with mock.patch.object(pc, "_run_muse", lambda *a: calls.append(a) or ("", False)):
            pc.chat("muse", [{"role": "user", "content": "a paper"}])
            r = pc.chat("muse", [{"role": "user", "content": "a paper"}])
        self.assertIn("never resent", r["error"])
        self.assertEqual(len(calls), 1)  # Muse: one strike, no retry (5 Nov 2026 account restriction)

    def test_two_claude_blanks_are_quarantined_after_one_retry(self):
        calls = []
        with mock.patch.object(pc, "_run_claude", lambda *a: calls.append(a) or ("", False)):
            r1 = pc.chat("claude-sonnet-5-5", [{"role": "user", "content": "a brief"}])
            r = pc.chat("claude-sonnet-5-5", [{"role": "user", "content": "a brief"}])
        self.assertIn("quarantined", r1["error"])
        self.assertIn("never resent", r["error"])
        self.assertEqual(len(calls), 2)

    def test_one_blank_then_a_real_reply_is_not_quarantined(self):
        # provider-refusal-claude-64e2ca8c (11 Dec 2026): one empty Sonnet reply on Gregory of Nazianzus,
        # Oration 29, quarantined a plain theology brief for good. A single blank is a dropped stream.
        replies = iter([("", False), ("{\"ok\": true}", False)])
        with mock.patch.object(pc, "_run_claude", lambda *a: next(replies)):
            r = pc.chat("claude-sonnet-5-5", [{"role": "user", "content": "On the Son"}])
        self.assertEqual(r.get("content"), "{\"ok\": true}")
        self.assertIsNone(pc._quarantined(pc._family("claude-sonnet-5-5"), pc._input_hash("", "On the Son")))

    def test_local_blanks_are_a_failure_not_a_quarantine(self):
        # provider-refusal-local-* (7-15 Dec 2026): sane-local Ollama blanks quarantined 'ping' and 'JSON now.'
        # for good. Our own box has no content filter; a blank there is technical, so it can be sent again.
        calls = []
        with mock.patch.object(pc, "_run_local", lambda *a: calls.append(a) or ("", False)), \
                mock.patch.object(pc, "_quarantine", side_effect=AssertionError("local input quarantined")):
            r1 = pc.chat("local/qwen3-vl:8b", [{"role": "user", "content": "JSON now."}])
            r2 = pc.chat("local/qwen3-vl:8b", [{"role": "user", "content": "JSON now."}])
        self.assertIn("not quarantined", r1["error"])
        self.assertNotIn("never resent", r2["error"])
        self.assertEqual(len(calls), 4)  # one retry each time, and the second call still reaches the model
        self.assertIsNone(pc._quarantined(pc._family("local/qwen3-vl:8b"), pc._input_hash("", "JSON now.")))


class OutsideResourcesTest(unittest.TestCase):
    """Owner 18 Nov 2026: agents kept missing the free Gemini key because the inventory table did not list it."""

    def test_table_lists_gemini_key_and_desktop_rule(self):
        lines = "\n".join(pc.outside_lines())
        self.assertIn("gemini-api", lines)
        self.assertIn("AI_RESOURCES.md", lines)
        self.assertIn("gui-run.sh", lines)

    def test_unreadable_guard_still_prints_a_line(self):
        with mock.patch.dict(sys.modules, {"provider_guard.gate": None}):
            lines = "\n".join(pc.outside_lines())
        self.assertIn("gemini-api", lines)
        self.assertIn("unreadable", lines)




class LocalOllamaLaneTests(unittest.TestCase):
    def test_local_urls_end_with_the_tailscale_address(self):
        # 6 Dec 2026: Python under a Mini agent session cannot reach the cable or home-network address
        # ("No route to host"); the Tailscale address must stay in the list as the last fallback.
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SANE_LOCAL_OLLAMA_URL", None)
            urls = pc._local_ollama_urls()
        self.assertEqual(urls[0], "http://10.77.0.2:11434")
        self.assertEqual(urls[-1], "http://100.125.21.57:11434")
        self.assertEqual(len(urls), 3)

    def test_plan_of_local_models(self):
        self.assertEqual(pc.plan_of("local/gemma4:26b"), "local")
        self.assertEqual(pc.plan_of("local/gemma4:26b@think"), "local")
        self.assertEqual(pc.plan_of("local/qwen3-vl:8b"), "local")
        self.assertEqual(pc.plan_of("local/inkling-2-mini:latest"), "local")
        self.assertIsNone(pc.plan_of("local/qwen3-coder:30b"))
        self.assertIsNone(pc.plan_of("local/qwen3.8:27b"))
        self.assertTrue(pc.local_blocked_reason("local/qwen3.8:27b"))
        msg, is_err = pc._run_local("local/qwen3.8:27b", "", "hi", 32)
        self.assertTrue(is_err)
        self.assertIn("blocked on sane-local GPU", msg)
        self.assertIsNone(pc.plan_of("local/unknown:1b"))
        self.assertIsNone(pc.plan_of("local/gemma4:26b@bogus"))

    def test_run_local_mock_http_chat_and_think_flag(self):
        import http.server, threading
        captured = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                captured.append((self.path, json.loads(self.rfile.read(n).decode())))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if self.path == "/api/embed":
                    self.wfile.write(json.dumps({"embeddings": [[0.1, 0.2]]}).encode())
                else:
                    self.wfile.write(json.dumps({"message": {"content": "LOCAL_OK"}}).encode())
            def log_message(self, *args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        old = os.environ.get("SANE_LOCAL_OLLAMA_URL")
        os.environ["SANE_LOCAL_OLLAMA_URL"] = f"http://127.0.0.1:{port}"
        try:
            txt, err = pc._run_local("local/gemma4:26b", "sys", "hi", 200)
            self.assertFalse(err)
            self.assertEqual(txt, "LOCAL_OK")
            self.assertFalse(captured[-1][1]["think"])

            txt2, err2 = pc._run_local("local/gemma4:26b@think", "", "math", 200)
            self.assertFalse(err2)
            self.assertTrue(captured[-1][1]["think"])
            self.assertGreaterEqual(captured[-1][1]["options"]["num_predict"], 1024)

            embs = pc.embed_local(["hello"], model="mock-ollama")
            self.assertEqual(embs, [[0.1, 0.2]])
        finally:
            if old is None:
                os.environ.pop("SANE_LOCAL_OLLAMA_URL", None)
            else:
                os.environ["SANE_LOCAL_OLLAMA_URL"] = old
            srv.shutdown()
            srv.server_close()


class AgyNoBrowserTest(unittest.TestCase):
    """18 Nov 2026: with a broken lane sign-in, headless agy opened 13 Google sign-in tabs in the owner's Brave."""

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec only")
    def test_sandbox_blocks_open_and_osascript(self):
        import subprocess as sp
        for tool, arg in (("/usr/bin/open", "-h"), ("/usr/bin/osascript", "-e")):
            r = sp.run([pc.SANDBOX_EXEC, "-p", pc.AGY_SANDBOX, tool, arg, "return 1"], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, tool)
            self.assertIn("Operation not permitted", r.stderr, tool)

    def test_outside_desktop_session_no_call_and_no_plan_pause(self):
        ran = []
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            (home / "work").mkdir(parents=True, mode=0o700)
            with mock.patch.object(pc, "AGY_HOME", home), mock.patch.object(pc, "AGY_CWD", home / "work"), \
                    mock.patch.object(pc, "desktop_session", lambda: False), \
                    mock.patch.object(pc.subprocess, "run", lambda *a, **k: ran.append(a)):
                text, err = pc._run_agy("agy/gemini-4-neon-medium", "", "hello")
        self.assertTrue(err)
        self.assertEqual(ran, [])
        self.assertIn("desktop session", text)
        self.assertIsNone(pc.AUTH_FAIL.search(text))                  # one job in the wrong session must not pause all
        self.assertTrue(pc.AUTH_FAIL.search("Error: authentication required. Run 'agy' to log in, then retry."))
        self.assertTrue(pc.AUTH_FAIL.search("authentication failed or timed out"))

    def test_calls_use_the_owners_sign_in_with_every_tool_denied(self):
        cmd = pc.agy_cmd(["-p", "x"])
        i = cmd.index("--settings")
        self.assertEqual(set(json.loads(cmd[i + 1])["permissions"]["deny"]), pc.AGY_DENY_ALL)
        self.assertEqual(pc.agy_env()["HOME"], str(Path.home()))
        self.assertNotIn("security", pc.AGY_SANDBOX)                  # the owner's keychain must be readable

    def test_starts_are_spaced(self):
        import time as tm
        with tempfile.TemporaryDirectory() as d, mock.patch.object(pc, "AGY_HOME", Path(d)), \
                mock.patch.object(pc, "AGY_START_GAP_S", 0.5):
            t0 = tm.time()
            pc.agy_wait_turn()
            pc.agy_wait_turn()
            pc.agy_wait_turn()
            self.assertGreaterEqual(tm.time() - t0, 0.95)


class AgyKeychainSandboxTest(unittest.TestCase):
    """11 Nov 2026: agy's hourly login save raised a "Keychain Not Found" box on the owner's screen."""

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec only")
    def test_sandbox_allows_normal_programs(self):
        import subprocess as sp
        ok = sp.run([pc.SANDBOX_EXEC, "-p", pc.AGY_SANDBOX, "/bin/echo", "hi"], capture_output=True, text=True)
        self.assertEqual(ok.stdout.strip(), "hi")

    @mock.patch.object(pc.sys, "platform", "darwin")
    @mock.patch.object(pc.os, "access", lambda *a: True)
    def test_meter_read_runs_in_the_sandbox(self):
        # 12 Nov 2026: the usage-meter read ran agy outside the sandbox; 12 keychain boxes came back.
        import tempfile
        from pathlib import Path
        seen = {}

        class R:
            returncode, stdout, stderr = 0, '{"status": "SUCCESS", "response": "panel"}', ""

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            return R()

        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            (home / ".gemini" / "antigravity-cli").mkdir(parents=True)
            (home / "work").mkdir()
            with mock.patch.object(pc, "AGY_HOME", home), mock.patch.object(pc, "AGY_CWD", home / "work"), \
                    mock.patch.object(pc.subprocess, "run", fake_run), mock.patch.object(pc, "desktop_session", lambda: True):
                self.assertEqual(pc._read_agy_usage(), "panel")
        self.assertEqual(seen["cmd"][:4], [pc.SANDBOX_EXEC, "-p", pc.AGY_SANDBOX, pc.AGY])
        self.assertEqual(seen["cmd"][-2:], ["usage", "--json"])

    def test_no_agy_start_outside_the_helper(self):
        # Any new code that starts agy must use agy_cmd(), so it cannot skip the sandbox.
        import re
        from pathlib import Path
        src = Path(pc.__file__).read_text()
        body = src.split("def agy_cmd(", 1)[1].split("\ndef ", 1)
        rest = src.split("def agy_cmd(", 1)[0] + (body[1] if len(body) > 1 else "")
        self.assertEqual(re.findall(r"\[\s*AGY\b", rest), [])

    @mock.patch.object(pc.sys, "platform", "darwin")
    @mock.patch.object(pc.os, "access", lambda *a: True)
    def test_every_agy_call_runs_in_the_sandbox(self):
        import tempfile
        from pathlib import Path
        seen = {}

        class R:
            returncode, stdout, stderr = 0, '{"status": "SUCCESS", "response": "ok"}', ""

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            return R()

        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / "home"
            cfg = home / ".gemini" / "antigravity-cli"
            cfg.mkdir(parents=True)
            (cfg / "settings.json").write_text(json.dumps({"permissions": {"deny": sorted(pc.AGY_DENY_ALL)}}))
            (home / "work").mkdir(mode=0o700)
            with mock.patch.object(pc, "AGY_HOME", home), mock.patch.object(pc, "AGY_CWD", home / "work"), \
                    mock.patch.object(pc.subprocess, "run", fake_run), mock.patch.object(pc, "desktop_session", lambda: True):
                text, err = pc._run_agy("agy/gemini-4-argon-low", "", "hello")
        self.assertEqual((text, err), ("ok", False))
        self.assertEqual(seen["cmd"][:3], [pc.SANDBOX_EXEC, "-p", pc.AGY_SANDBOX])
        self.assertEqual(seen["cmd"][3], pc.AGY)


    @mock.patch.object(pc, "shared_agent_host", lambda: False)
    @mock.patch.object(pc, "HOLD_PCT", 80.0)  # legacy configured hold remains supported
    def test_select_pairs_prefers_open_and_expiring_quotas(self):
        fresh()
        now = datetime(2026, 12, 5, 17, 0, tzinfo=timezone.utc)
        meters = {
            "cursor": {"plan": {"used_percentage": 0.0, "resets_at": now.timestamp() + 12 * 3600}},
            "grok": {"seven_day": {"used_percentage": 0.0, "resets_at": now.timestamp() + 167 * 3600}},
            "claude": {"seven_day": {"used_percentage": 62.0, "resets_at": now.timestamp() + 56 * 3600}},
            "agy-gemini": {"seven_day": {"used_percentage": 83.0, "resets_at": now.timestamp() + 61 * 3600}},
            "agy-claude": {"seven_day": {"used_percentage": 58.0, "resets_at": now.timestamp() + 114 * 3600}},
        }
        for reading in meters.values():
            reading["_at"] = now.timestamp()
        with mock.patch.object(pc, "meter", side_effect=lambda k, n=None: meters.get(k, {})), mock.patch.object(pc, "paused_until", return_value=None):
            chosen = pc.select_pairs(pc.CALIBRATED_CHECKER_PAIRS, now=now, limit=3)
            self.assertEqual(len(chosen), 3)
            self.assertTrue(all(r["open"] for r in chosen))
            # Cursor (resets in 12h, 0% used) + Grok (0% used) must come first; HELD agy-gemini must be excluded.
            self.assertEqual(chosen[0]["pair"], "cursor/composer-2.5,grok-4.7")
            # The now-included agy Claude pool has 42% left vs 38% on native Claude.
            self.assertEqual(chosen[1]["pair"], "agy/claude-opus-5-5-medium,cursor/composer-2.5")
            self.assertEqual(chosen[2]["pair"], "claude-sonnet-5-5,cursor/composer-2.5")
            self.assertTrue(pc.pair_open(["cursor/composer-2.5", "grok-4.7"], now=now))
            self.assertFalse(pc.pair_open(["claude-sonnet-5-5", "agy/gemini-4-neon-medium"], now=now))

    @mock.patch.object(pc, "shared_agent_host", lambda: False)
    @mock.patch.object(pc, "HOLD_PCT", 80.0)  # legacy configured hold remains supported
    def test_select_pairs_falls_back_to_soonest_unblock_when_all_blocked(self):
        fresh()
        now = datetime(2026, 12, 5, 17, 0, tzinfo=timezone.utc)
        meters = {
            "cursor": {"plan": {"used_percentage": 85.0, "resets_at": now.timestamp() + 48 * 3600}},
            "grok": {"seven_day": {"used_percentage": 85.0, "resets_at": now.timestamp() + 24 * 3600}},
            "claude": {"seven_day": {"used_percentage": 85.0, "resets_at": now.timestamp() + 6 * 3600}},
            "agy-gemini": {"seven_day": {"used_percentage": 85.0, "resets_at": now.timestamp() + 2 * 3600}},
            "agy-claude": {"seven_day": {"used_percentage": 85.0, "resets_at": now.timestamp() + 10 * 3600}},
        }
        for reading in meters.values():
            reading["_at"] = now.timestamp()
        with mock.patch.object(pc, "meter", side_effect=lambda k, n=None: meters.get(k, {})), mock.patch.object(pc, "paused_until", return_value=None):
            chosen = pc.select_pairs(pc.CALIBRATED_CHECKER_PAIRS, now=now, limit=1)
            self.assertEqual(len(chosen), 1)
            self.assertFalse(chosen[0]["open"])
            # claude (6h) + agy-gemini (2h) unblocks in 6h, sooner than any other pair.
            self.assertEqual(chosen[0]["pair"], "claude-sonnet-5-5,agy/gemini-4-neon-medium")

    def test_agy_gemini_bg_hold_blocks_only_background_callers_not_owner_readers(self):
        import json, tempfile
        now = datetime(2026, 12, 13, 22, 0, tzinfo=timezone.utc)
        until = int(now.timestamp()) + 7200
        with tempfile.TemporaryDirectory() as td:
            hf = Path(td) / "agy-gemini-bg-hold.json"
            hf.write_text(json.dumps({"until": until, "why": "SZ third reading"}), encoding="utf-8")
            with mock.patch.object(pc, "meter", return_value={}), \
                 mock.patch.dict(os.environ, {"PLAN_AGY_GEMINI_BG_HOLD_FILE": str(hf)}, clear=False):
                os.environ.pop("PLAN_RESPECT_BG_HOLD", None)
                # Owner reader (run_third.py) does not set PLAN_RESPECT_BG_HOLD -> not held by bg file.
                self.assertIsNone(pc.hold_until("agy/gemini-4-neon-high", now=now))
                # Background caller (work_pipeline / model_watch) sets PLAN_RESPECT_BG_HOLD=1 -> held on agy-gemini only.
                with mock.patch.dict(os.environ, {"PLAN_RESPECT_BG_HOLD": "1"}, clear=False):
                    h = pc.hold_until("agy/gemini-4-neon-high", now=now)
                    self.assertIsNotNone(h)
                    self.assertEqual(int(h.timestamp()), until)
                    # Independent agy-claude pool is unaffected.
                    self.assertIsNone(pc.hold_until("agy/claude-sonnet-5-5-medium", now=now))


class SlotWaitTest(unittest.TestCase):
    """_slot() prints one stderr notice after 10 s and honors the caller's deadline."""

    def setUp(self):
        fresh()

    def _hold_locks(self, slots_dir: Path, name: str, n: int):
        import fcntl
        slots_dir.mkdir(parents=True, exist_ok=True)
        handles = []
        for i in range(n):
            fh = open(slots_dir / f"{name}-{i}.lock", "w")
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            handles.append(fh)
        return handles

    def _release_all(self, handles):
        import fcntl
        for fh in handles:
            try:
                fcntl.flock(fh, fcntl.LOCK_UN)
            finally:
                fh.close()

    def test_slot_emits_one_stderr_notice_after_10s_then_acquires(self):
        import fcntl, io, tempfile
        with tempfile.TemporaryDirectory() as td:
            slots_dir = Path(td)
            handles = self._hold_locks(slots_dir, "agy", 3)
            now = [1000.0]
            stderr = io.StringIO()

            def fake_sleep(s):
                now[0] += s
                if now[0] >= 1014.0 and handles:
                    fh = handles.pop()
                    fcntl.flock(fh, fcntl.LOCK_UN)
                    fh.close()

            try:
                with mock.patch.object(pc, "SLOTS", slots_dir), \
                     mock.patch.object(pc, "_sleep", side_effect=fake_sleep), \
                     mock.patch.object(pc.time, "time", side_effect=lambda: now[0]), \
                     mock.patch.object(pc.sys, "stderr", stderr):
                    entered = False
                    with pc._slot("agy", 3):
                        entered = True
                    self.assertTrue(entered)
            finally:
                self._release_all(handles)

            lines = [ln for ln in stderr.getvalue().splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1)
            self.assertIn("waiting for agy slot, 3/3 busy", lines[0])

    def test_slot_honors_deadline_without_overshooting_or_notice(self):
        import io, tempfile
        with tempfile.TemporaryDirectory() as td:
            slots_dir = Path(td)
            handles = self._hold_locks(slots_dir, "agy", 3)
            now = [2000.0]
            stderr = io.StringIO()
            sleeps = []

            def fake_sleep(s):
                sleeps.append(s)
                now[0] += s

            try:
                with mock.patch.object(pc, "SLOTS", slots_dir), \
                     mock.patch.object(pc, "_sleep", side_effect=fake_sleep), \
                     mock.patch.object(pc.time, "time", side_effect=lambda: now[0]), \
                     mock.patch.object(pc.sys, "stderr", stderr):
                    with self.assertRaises(TimeoutError):
                        with pc._slot("agy", 3, deadline=2005.0):
                            pass
            finally:
                self._release_all(handles)

            self.assertEqual(now[0], 2005.0)
            self.assertEqual(sleeps, [2.0, 2.0, 1.0])
            self.assertEqual(stderr.getvalue(), "")

    def test_slot_zero_deadline_acquires_if_free_else_fails_immediately(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            slots_dir = Path(td)
            sleeps = []
            with mock.patch.object(pc, "SLOTS", slots_dir), \
                 mock.patch.object(pc, "_sleep", side_effect=sleeps.append), \
                 mock.patch.object(pc.time, "time", return_value=3000.0):
                entered = False
                with pc._slot("agy", 3, deadline=3000.0):
                    entered = True
                self.assertTrue(entered)
                self.assertEqual(sleeps, [])

                handles = self._hold_locks(slots_dir, "agy", 3)
                try:
                    with self.assertRaises(TimeoutError):
                        with pc._slot("agy", 3, deadline=3000.0):
                            pass
                    self.assertEqual(sleeps, [])
                finally:
                    self._release_all(handles)

    def test_chat_returns_paused_and_logs_once_when_agy_slots_busy_past_deadline(self):
        import io, tempfile
        with tempfile.TemporaryDirectory() as td:
            slots_dir = Path(td)
            handles = self._hold_locks(slots_dir, "agy", pc.AGY_CONCURRENT)
            now = [4000.0]
            stderr = io.StringIO()

            def fake_sleep(s):
                now[0] += s

            try:
                with mock.patch.object(pc, "SLOTS", slots_dir), \
                     mock.patch.object(pc, "_sleep", side_effect=fake_sleep), \
                     mock.patch.object(pc.time, "time", side_effect=lambda: now[0]), \
                     mock.patch.object(pc.sys, "stderr", stderr), \
                     mock.patch.object(pc, "desktop_session", return_value=True), \
                     mock.patch.object(pc, "_run_agy", side_effect=AssertionError("must not run")):
                    res = pc.chat("agy/gemini-4-neon-medium", [{"role": "user", "content": "hi"}],
                                  _spill=False, _max_wait=12.0)
            finally:
                self._release_all(handles)

            self.assertIn(pc.PAUSED, res["error"])
            self.assertIn(f"agy slot busy ({pc.AGY_CONCURRENT}/{pc.AGY_CONCURRENT})", res["error"])
            lines = [ln for ln in stderr.getvalue().splitlines() if "waiting for agy slot" in ln]
            self.assertEqual(len(lines), 1)
            self.assertIn(f"waiting for agy slot, {pc.AGY_CONCURRENT}/{pc.AGY_CONCURRENT} busy", lines[0])
            self.assertIsNone(pc.paused_until("agy"))

    def test_muse_named_propagates_slot_timeout_to_chat(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            slots_dir = Path(td)
            handles = self._hold_locks(slots_dir, "muse", pc.MUSE_CONCURRENT)
            try:
                with mock.patch.object(pc, "SLOTS", slots_dir), \
                     mock.patch.object(pc, "_sleep", side_effect=AssertionError("must not sleep")):
                    res = pc.chat("muse/muse-wonder-full-1.0", [{"role": "user", "content": "hi"}],
                                  _spill=False, _max_wait=0.0)
            finally:
                self._release_all(handles)

            self.assertIn(pc.PAUSED, res["error"])
            self.assertIn("muse slot busy", res["error"])


class IncludedWaterfall(unittest.TestCase):
    GEM = "agy/gemini-4-neon-medium"
    SON = "agy/claude-sonnet-5-5-medium"
    CLA = "claude-sonnet-5-5"
    CUR = "cursor/composer-2.5"
    KEY = "gemini-api/gemini-3.8-flash"
    MSG = [{"role": "user", "content": "Review a synthetic public passage."}]

    def setUp(self):
        fresh()
        self.clock = Clock()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.meters = self.root / "plan-usage"
        self.meters.mkdir()
        self.responses = {}
        self.calls = []
        self.overrides = {
            "_now": self.clock.now, "_sleep": self.clock.sleep, "SPILL": True,
            "METER_DIR": self.meters, "SLOTS": self.root / "slot",
            "HOLD_PCT": 100.0, "LOW_PCT": 80.0, "AGY_CONCURRENT": 2,
            "CLAUDE_CONCURRENT": 2, "CURSOR_CONCURRENT": 2, "GROK_CONCURRENT": 2,
            "desktop_session": lambda: True, "_run_agy": self.fake,
            "_run_claude": self.fake, "_run_grok": self.fake, "_run_cursor": self.fake,
            "_grok_ledger": lambda **k: None, "_run_gemkey": mock.Mock(side_effect=AssertionError("no key")),
            "_run_codex": mock.Mock(side_effect=AssertionError("not approved")),
        }
        for patch in (mock.patch.multiple(pc, **self.overrides), mock.patch.object(pc.time, "time", self.clock.time)):
            patch.start()
            self.addCleanup(patch.stop)

    def fake(self, model, *args):
        self.calls.append(model)
        return self.responses.get(model, ("ok", False))

    def put(self, key, pct, *, at=None, window="seven_day", hours=3):
        reset = self.clock.t + hours * 3600
        pc._put_meter(key, {window: {"used_percentage": pct, "resets_at": reset}},
                      at if at is not None else self.clock.t)

    def test_preferred_then_same_plan_then_next_eligible_plan(self):
        for key in ("agy-gemini", "agy-claude", "claude"):
            self.put(key, 10)
        models = [self.GEM, self.CLA, self.SON]
        self.assertEqual(pc.chat_any(models, self.MSG)["answered_by"], self.GEM)
        self.put("agy-gemini", 82)
        self.assertEqual(pc.chat_any(models, self.MSG)["answered_by"], self.SON)
        self.put("agy-claude", 100, window="five_hour")
        self.assertEqual(pc.chat_any(models, self.MSG)["answered_by"], self.CLA)
        self.put("claude", 100)
        self.assertEqual(pc.chat_any(models, self.MSG)["answered_by"], self.GEM)
        self.put("agy-gemini", 100)
        result = pc.chat_any(models, self.MSG)
        self.assertIn(pc.PAUSED, result["error"])
        self.assertNotIn("synthetic", json.dumps(result["attempts"]))
        self.assertEqual(self.calls, [self.GEM, self.SON, self.CLA, self.GEM])
        self.assertEqual(self.clock.now(), NOW)

    def test_runtime_spent_5h_pauses_only_one_family_then_recovers(self):
        self.responses[self.GEM] = ("Individual quota reached. Resets in 5h", True)
        models = [self.GEM, self.SON]
        self.assertEqual(pc.chat_any(models, self.MSG)["door"], self.SON)
        self.assertTrue(pc.paused_until("agy/gemini"))
        self.assertIsNone(pc.paused_until("agy/claude"))
        self.assertEqual(pc.chat_any(models, self.MSG)["door"], self.SON)
        self.clock.t += 5 * 3600 + 1
        self.responses.clear()
        self.assertEqual(pc.chat_any(models, self.MSG)["answered_by"], self.GEM)
        self.assertEqual(self.calls, [self.GEM, self.SON, self.SON, self.GEM])

    def test_auth_failure_blocks_whole_login_and_transient_is_bounded(self):
        self.responses[self.GEM] = ("authentication failed", True)
        self.responses[self.CLA] = ("HTTP 503 temporarily unavailable", True)
        result = pc.chat_any([self.GEM, self.SON, self.CLA, self.CLA], self.MSG)
        self.assertIn(pc.PAUSED, result["error"])
        self.assertEqual(self.calls, [self.GEM, self.CLA])
        self.assertTrue(pc.paused_until("agy"))
        self.assertEqual(self.clock.now(), NOW)

    def test_same_family_on_another_plan_busy_direct_strict(self):
        with pc._slot("claude", 2), pc._slot("claude", 2):
            self.assertEqual(pc.slot_load("claude"), (2, 2))
            self.assertEqual(pc.route(self.CLA)[0], self.SON)
            self.assertEqual(pc.chat(self.CLA, self.MSG)["door"], self.SON)
            self.assertIn(pc.PAUSED, pc.chat(self.CLA, self.MSG, direct=True, _max_wait=0)["error"])
            self.assertIn(pc.PAUSED, pc.chat(self.CLA, self.MSG, _spill=False, _max_wait=0)["error"])
            self.assertFalse(pc.pick([self.CLA])[0][1])
        self.assertEqual(self.calls, [self.SON])
        self.assertEqual(pc.slot_load("claude"), (0, 2))
        self.assertEqual(pc.route(self.CLA)[0], self.CLA)

    def test_parent_lock_never_deadlocks_and_free_slot_is_usable(self):
        with mock.patch.dict(os.environ, {"PLAN_PARENT_SLOT": "agy"}), pc._slot("agy", 2):
            self.assertEqual(pc.chat(self.GEM, self.MSG, direct=True)["content"], "ok")
            self.assertEqual(pc.chat_any([self.GEM, self.CLA], self.MSG)["door"], self.CLA)
            with pc._slot("agy", 2):
                self.assertIn("slot busy", pc.chat(self.GEM, self.MSG, direct=True)["error"])
                self.assertEqual(pc.chat_any([self.GEM, self.SON, self.CLA], self.MSG)["door"], self.CLA)
        self.assertEqual(self.clock.now(), NOW)
        self.assertEqual(self.calls, [self.GEM, self.CLA, self.CLA])

    def test_direct_quota_no_secret_crossover_or_unapproved_models(self):
        self.put("agy-gemini", 100)
        self.assertIn(pc.PAUSED, pc.chat(self.GEM, self.MSG, direct=True, _max_wait=0)["error"])
        for models in ([self.GEM, self.KEY], [self.GEM, "mystery"], ["local/gemma4:26b", self.GEM], [], self.GEM):
            self.assertIn("refusing", pc.chat_any(models, self.MSG)["error"])
        with mock.patch.object(pc, "SPILL", False):
            self.assertIn(pc.PAUSED, pc.chat_any([self.GEM, self.SON], self.MSG)["error"])
        self.assertFalse(self.calls)

    def test_conflicting_refusal_wins_over_quota_and_never_replays(self):
        self.responses[self.GEM] = ("429 PROHIBITED_CONTENT", True)
        self.assertIn("quarantined", pc.chat_any([self.GEM, self.SON], self.MSG)["error"])
        self.assertIn("never resent", pc.chat_any([self.GEM, self.CLA], self.MSG)["error"])
        self.assertEqual(self.calls, [self.GEM])
        self.assertIsNone(pc.paused_until("agy/gemini"))

    def test_refusal_on_secondary_never_returns_to_primary(self):
        self.put("claude", 95)
        self.responses[self.SON] = ("blocked by safety filter", True)
        self.assertIn("refusing", pc.chat(self.CLA, self.MSG)["error"])
        self.assertIn("never resent", pc.chat(self.CLA, self.MSG)["error"])
        self.assertEqual(self.calls, [self.SON])

    def test_unknown_error_is_not_a_license_to_retry(self):
        self.responses[self.GEM] = ("input too long", True)
        self.assertIn("input too long", pc.chat_any([self.GEM, self.SON], self.MSG)["error"])
        self.assertEqual(self.calls, [self.GEM])

    def test_independent_seats_and_simultaneous_capacity(self):
        self.assertFalse(pc.pair_open([self.CLA, self.SON]))
        self.assertEqual(pc.select_pairs(((self.CLA, self.SON),)), [])
        self.assertEqual(pc.select_pairs(((self.CLA, self.GEM),), independent_of=(self.SON,)), [])
        result = pc.chat_any([self.SON, self.GEM], self.MSG, independent_of=("claude-opus-5-5@high",))
        self.assertEqual(result["answered_by"], self.GEM)
        self.assertTrue(pc.pair_open([self.GEM, self.SON]))
        with pc._slot("agy", 2):
            self.assertFalse(pc.pair_open([self.GEM, self.SON]))
            self.assertTrue(pc.pair_open([self.CLA, self.GEM]))

    @mock.patch.object(pc, "shared_agent_host", lambda: True)
    def test_grok_cursor_aliases_have_one_pool_and_quota(self):
        with pc._slot("cursor", 2):
            self.assertEqual(pc.slot_load("grok"), (1, 2))
            self.assertFalse(pc.pair_open([self.CUR, pc.GROK_LANE_MODEL]))
            with pc._slot("grok", 2):
                self.assertEqual(pc.slot_load("cursor"), (2, 2))
                self.assertEqual(pc.chat_any([self.CUR, pc.GROK_LANE_MODEL, self.CLA], self.MSG)["door"], self.CLA)
        self.put("grok", 100)
        self.assertFalse(pc.door_open(self.CUR))
        self.put("grok", 0)
        self.assertTrue(pc.door_open(self.CUR))
        pc.pause("cursor", self.clock.now() + timedelta(hours=2), "quota reached")
        self.assertFalse(pc.door_open(pc.GROK_LANE_MODEL))

    def test_stale_missing_malformed_and_future_readings_not_claimed_as_room(self):
        model = "claude"
        def health():
            return pc.status()[model]["meter_health"]
        self.assertEqual(health(), "missing")
        self.put(model, 4, at=self.clock.t - 7 * 3600)
        self.assertEqual(health(), "stale")
        self.assertIsNone(pc.headroom(self.CLA))
        self.put(model, 100, at=self.clock.t - 7 * 3600, hours=9)
        self.assertFalse(pc.door_open(self.CLA))
        self.put(model, 0, at=self.clock.t + 500)
        self.assertEqual(health(), "invalid")
        for pct in (110, -5, float("nan"), False, "bad"):
            self.put(model, pct)
            self.assertEqual(health(), "invalid")
            self.assertIsNone(pc.headroom(self.CLA))
        self.put(model, 90, hours=-1)
        self.assertEqual(health(), "expired")
        self.put(model, 10)
        self.assertEqual(health(), "fresh")
        self.assertEqual(pc.headroom(self.CLA), 90)

    def test_fresh_route_cache_beats_older_disk_with_mixed_reset_types(self):
        self.put("agy-gemini", 20)
        self.put("agy-claude", 30, at=self.clock.t-50)
        path = self.root / "route" / "agy-usage.json"
        path.parent.mkdir()
        cache = {"at": self.clock.t - 1, "pools": {"claude": {
            "five_hour": {"used_percentage": 100, "resets_at": (NOW + timedelta(hours=1)).isoformat()},
            "seven_day": {"used_percentage": 19, "resets_at": self.clock.t + 24000}}}}
        path.write_text(json.dumps(cache))
        self.assertEqual(pc.hold_until(self.SON), NOW + timedelta(hours=1))
        self.assertTrue(pc.door_open(self.GEM))
        self.put("agy-claude", 25)
        self.assertEqual(pc.hold_until(self.SON), NOW + timedelta(hours=1))
        self.put("agy-claude", 25, window="five_hour")
        self.assertTrue(pc.door_open(self.SON))
        path.write_text("invalid JSON")
        self.assertEqual(pc.headroom(self.SON), 75)

    def test_agy_json_zero_fraction_blocks_only_the_exhausted_pool(self):
        groups = [{"name": "Gemini Models", "buckets": [
            {"window": "weekly", "remaining_fraction": 0, "reset_time": (NOW + timedelta(hours=3)).isoformat()},
            {"window": "5h", "remaining_fraction": 1, "reset_time": None}]},
            {"name": "Claude and GPT models", "buckets": [
             {"window": "weekly", "remaining_fraction": .5, "reset_time": self.clock.t + 36000},
             {"window": "5h", "remaining_fraction": .9, "reset_time": self.clock.t + 3600}]}]
        def parsed():
            return pc.parse_agy_usage(json.dumps({"status": "SUCCESS", "num_turns": 0,
                                                   "command": {"data": {"groups": groups}}}))
        for key, windows in parsed().items():
            pc._put_meter(key, windows, self.clock.t)
        self.assertFalse(pc.door_open(self.GEM))
        self.assertTrue(pc.door_open(self.SON))
        groups[1]["buckets"][1]["remaining_fraction"] = 0
        for key, windows in parsed().items():
            pc._put_meter(key, windows, self.clock.t)
        self.assertEqual(pc.hold_until(self.SON), NOW + timedelta(hours=1))
        self.assertEqual(pc.hold_until(self.GEM), NOW + timedelta(hours=3))
        state = pc.status()["agy"]
        self.assertEqual(state["meter_health"], "fresh")
        self.assertEqual(state["held_until"], (NOW + timedelta(hours=1)).isoformat())
        self.assertEqual(state["group_held_until"]["agy-gemini"], (NOW + timedelta(hours=3)).isoformat())
        groups[1]["buckets"][1]["remaining_fraction"] = None
        self.assertEqual(parsed(), {})

    def test_unavailable_muse_queue_does_not_close_named_muse(self):
        named = "muse/muse-wonder-full-1.0"
        with mock.patch.object(pc, "_run_muse", return_value=(pc.RUNNER_DOWN, True)), mock.patch.object(
                pc, "_run_muse_named", return_value=("named", False)):
            result = pc.chat_any(["muse", named], self.MSG)
        self.assertEqual(result["answered_by"], named)
        self.assertIsNotNone(pc.blocked_until("muse"))
        self.assertIsNone(pc.blocked_until(named))

    def test_string_independent_of_is_a_model(self):
        self.assertIn("refusing", pc.chat_any([self.CLA, self.SON], self.MSG, independent_of="claude-opus-5-5")["error"])
        self.assertEqual(pc.select_pairs(((self.CLA, self.GEM),), independent_of=self.SON), [])
        self.assertFalse(self.calls)

    def test_manual_holds_survive_refresh(self):
        pc.pause("agy/claude", NOW + timedelta(hours=3), "owner hold")
        room = {"five_hour": {"used_percentage": 0}, "seven_day": {"used_percentage": 20}}
        self.assertEqual(pc._clear_agy_pauses_with_room({"agy-claude": room}), [])
        self.assertFalse(pc.door_open(self.SON))


class SessionUsageTests(unittest.TestCase):
    def test_worker_usage_must_match_request_and_current_reply(self):
        sid = "01234567-1234-4234-8234-123456789abc"
        now = datetime.now(timezone.utc)
        reply = mock.Mock(returncode=0,stdout=json.dumps(dict(sessionId=sid,updatedAt=now.isoformat(),
                             session=dict(totalTokens=200,cachedReadTokens=50))))
        with mock.patch.object(pc,"GROK_SESSIONS",Path(TMP)/"sessions"), mock.patch.object(
                pc.subprocess,"run",return_value=reply) as run:
            for bad in ({} ,{"session_id":"../artifacts"},{"sessionId":sid,"session_id":"bogus"}):
                self.assertIsNone(pc._grok_usage(bad,now.timestamp(),sid,"native")["tokens"])
            run.assert_not_called()
            self.assertEqual(pc._grok_usage({"sessionId":sid},now.timestamp(),sid,"native"),
                             {"tokens":200,"uncached":150})
            self.assertEqual(run.call_args[0][0],["native","usage",sid])
            self.assertIsNone(pc._grok_usage({"sessionId":sid},now.timestamp()+120,sid,"native")["tokens"])


class PlanHostAdapters(unittest.TestCase):
    @mock.patch.object(pc.sys, "platform", "linux")
    def test_structured_usage_and_tool_deny_list_on_linux(self):
        cmd = pc.agy_cmd(["usage", "--json"])
        self.assertEqual(cmd[0], pc.AGY)
        self.assertEqual(cmd[-2:], ["usage", "--json"])
        self.assertEqual(set(json.loads(cmd[cmd.index("--settings") + 1])["permissions"]["deny"]), pc.AGY_DENY_ALL)
        self.assertNotIn("-p", cmd)

    @mock.patch.object(pc.sys, "platform", "linux")
    def test_real_alias_detection_and_headless_composer_no_keys_or_tools(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            binary = d / "agent-host-2"
            binary.touch()
            for name in ("cursor-agent", "grok"):
                (d / name).symlink_to(binary)
            def fake_run(cmd, **kwargs):
                for key in ("XAI_API_KEY", "GROK_API_KEY", "CURSOR_API_KEY"):
                    self.assertNotIn(key, kwargs["env"])
                self.assertEqual(cmd[cmd.index("-m") + 1], "composer-2.5")
                self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "plan")
                self.assertEqual(cmd[cmd.index("--tools") + 1], "AskQuestion")
                self.assertIn("--disable-web-search", cmd)
                self.assertFalse({"--trust", "--workspace", "--mode", "--force", "--yolo"}.intersection(cmd))
                self.assertNotIn("fixture", cmd)
                self.assertEqual(Path(cmd[cmd.index("--prompt-file") + 1]).read_text(), "fixture")
                return mock.Mock(stdout='{"text": "ok"}', returncode=0)
            with mock.patch.multiple(pc, GROK=str(d/"grok"), CURSOR=str(d/"cursor-agent"),
                                     GROK_CWD=d/"private", CURSOR_DIR=d/"cursor"), \
                    mock.patch.object(pc.subprocess, "run", fake_run), \
                    mock.patch.dict(os.environ, {"XAI_API_KEY": "x", "GROK_API_KEY": "y", "CURSOR_API_KEY": "z"}):
                self.assertTrue(pc.shared_agent_host())
                self.assertEqual(pc._run_cursor("cursor/composer-2.5", "s", "fixture"), ("ok", False))
                self.assertEqual(list((d/"private").glob("prompt-*")), [])
                (d/"grok").unlink()
                self.assertFalse(pc.shared_agent_host())


class SelectRolesTest(unittest.TestCase):
    """Owner 18 Dec 2026: Neon medium drafts by default, never Carbon, and work never stalls on one spent plan."""
    NOW = datetime(2026, 12, 18, 23, 0, tzinfo=timezone.utc)

    def _roles(self, used: dict, nim: bool = True):
        t = self.NOW.timestamp()
        meters = {k: {"seven_day": {"used_percentage": v, "resets_at": t + 48 * 3600}} for k, v in used.items()}
        with mock.patch.object(pc, "meter", side_effect=lambda k, n=None: meters.get(k, {})), \
                mock.patch.object(pc, "nim_receipt_live", return_value=nim), \
                mock.patch.object(pc, "paused_until", return_value=None), \
                mock.patch.object(pc, "_budget_wait", return_value=0), \
                mock.patch.object(pc.sys, "platform", "linux"):
            return pc.select_roles(now=self.NOW)

    def _no_self_check(self, r):
        fam = pc.role_family
        checkers = [fam(m) for m in r["checkers"].split(",")]
        self.assertEqual(len(set(checkers)), 2, r)
        self.assertNotIn(fam(r["drafter"]), checkers, r)
        if r["referee"]:
            self.assertNotIn(fam(r["referee"]), checkers + [fam(r["drafter"])], r)
        self.assertNotIn("cursor/", r["checkers"] + r["readers"], r)
        self.assertFalse(pc.BANNED_MODEL.search(json.dumps(r)), r)
        self.assertTrue(pc.roles_fit(r["drafter"], r["checkers"], r["referee"]), r)

    def test_neon_medium_drafts_when_gemini_has_room(self):
        r = self._roles({"agy-gemini": 40, "agy-claude": 40, "claude": 40, "grok": 40, "codex": 40})
        self.assertEqual(r["drafter"], "agy/gemini-4-neon-medium")
        self.assertEqual(r["checkers"], "claude-sonnet-5-5," + pc.GROK_LANE_MODEL)
        self.assertEqual(r["referee"], pc.NEMOTRON)
        self._no_self_check(r)

    def test_spent_gemini_moves_to_antigravity_claude_pool_not_a_stall(self):
        r = self._roles({"agy-gemini": 100, "agy-claude": 38, "claude": 80, "grok": 68, "codex": 50})
        self.assertEqual(r["drafter"], "agy/claude-opus-5-5-medium")
        self.assertEqual(r["checkers"], pc.GROK_LANE_MODEL + "," + pc.NEMOTRON)
        self.assertEqual(r["referee"], "codex")
        self._no_self_check(r)

    def test_degraded_nemotron_without_live_receipt_is_never_picked(self):
        live = self._roles({"agy-gemini": 100, "agy-claude": 38, "claude": 80, "grok": 68, "codex": 50}, nim=False)
        self.assertNotIn("nemotron", live["checkers"] + live["readers"], live)
        self.assertNotEqual(live["note"], "all open", live)
        r = self._roles({"agy-gemini": 40, "agy-claude": 40, "claude": 40, "grok": 40, "codex": 40}, nim=False)
        self.assertEqual(r["checkers"], "claude-sonnet-5-5," + pc.GROK_LANE_MODEL)
        if r["referee"] == pc.NEMOTRON:
            self.assertTrue(r["note"].startswith("no referee open"), r)

    def test_nim_receipt_live_reads_expires_at(self):
        with tempfile.TemporaryDirectory() as d:
            slug = pc.NEMOTRON.replace("/", "_")
            f = Path(d) / f"20261218T220000Z-nvidia-{slug}.json"
            with mock.patch.object(pc, "RECEIPTS_DIR", Path(d)):
                self.assertFalse(pc.nim_receipt_live(pc.NEMOTRON, self.NOW))
                f.write_text(json.dumps({"expires_at": "2026-12-19T02:00:00Z"}))
                self.assertTrue(pc.nim_receipt_live(pc.NEMOTRON, self.NOW))
                f.write_text(json.dumps({"expires_at": "2026-12-18T22:59:00Z"}))
                self.assertFalse(pc.nim_receipt_live(pc.NEMOTRON, self.NOW))

    def test_spent_gemini_and_antigravity_claude_use_the_claude_plan(self):
        r = self._roles({"agy-gemini": 100, "agy-claude": 100, "claude": 50, "grok": 50, "codex": 50})
        self.assertEqual(r["drafter"], "claude-opus-5-5")
        self._no_self_check(r)

    def test_claude_drafter_rejects_the_live_claude_grok_pin(self):
        self.assertTrue(pc.roles_fit("agy/gemini-4-neon-medium", "claude-sonnet-5-5,grok-4.7", pc.NEMOTRON))
        self.assertFalse(pc.roles_fit("claude-opus-5-5", "claude-sonnet-5-5,grok-4.7", pc.NEMOTRON))
        self.assertFalse(pc.roles_fit("agy/gemini-4-carbon-high", "claude-sonnet-5-5,grok-4.7", pc.NEMOTRON))

    def test_every_paid_plan_spent_falls_back_to_free_nemotron_or_says_it_waits(self):
        r = self._roles({"agy-gemini": 100, "agy-claude": 100, "claude": 100, "grok": 30, "codex": 100})
        if r["note"].startswith("nothing open"):
            self.assertEqual(r["drafter"], "agy/gemini-4-neon-medium")
        else:
            self.assertEqual(r["drafter"], pc.NEMOTRON)
            self._no_self_check(r)

    def test_env_output_is_shell_safe(self):
        with mock.patch.object(pc, "refresh_meters", lambda *a, **k: None), \
                mock.patch.object(pc, "select_roles", return_value={"drafter": "a b", "checkers": "x,y",
                                                                    "readers": "", "referee": "z;rm",
                                                                    "note": "n"}):
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                pc.main(["plan_calls.py", "select-roles", "--env"])
        out = buf.getvalue()
        self.assertIn("SEL_DRAFTER='a b'", out)
        self.assertIn("SEL_REFEREE='z;rm'", out)


if __name__ == "__main__":
    unittest.main()
