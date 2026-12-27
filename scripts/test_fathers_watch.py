#!/usr/bin/env python3
"""Tests for scripts/fathers_watch.py (the one Fathers monitor). Offline:
launchctl, the broker, ps and lsof are mocked; all paths live in a temp dir."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fathers_watch as W  # noqa: E402

HELD = "com.saneapps.fathers-held-review"
BROKER = "com.saneapps.cf-batch-broker"


def hhmmss(ago_s: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(time.time() - ago_s))


class WatchTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.la, self.logs, self.wp = root / "LaunchAgents", root / "Logs", root / "repo/outputs/work-pipeline"
        self.site, self.out = root / "site", root / "repo/outputs/fathers-watch"
        for d in (self.la, self.logs, self.wp, self.site / "outputs/e2e", self.out, root / "repo/scripts"):
            d.mkdir(parents=True)
        for name in ("fathers-recert", "fathers-beliefs", "fathers-held-review", "fathers-watch"):
            (self.la / f"com.saneapps.{name}.plist").write_text("x")
        (self.la / f"{BROKER}.plist").write_text("x")
        (self.la / "com.saneapps.fathers-overnight-quota.plist.disabled").write_text("x")
        (self.la / "com.saneapps.fathers-e2e.plist.bak-20260928").write_text("x")
        (root / "repo/scripts/run-recert-lanes.sh").write_text(
            "for n in 1 2; do lane C$n --x; done\nfor n in 1; do lane E$n --y; done\n")
        (self.site / "outputs/e2e/LATEST.json").write_text(json.dumps({"rc": 0, "live_works": 3}))
        self.states = {"com.saneapps.fathers-recert": ("-", "0"), "com.saneapps.fathers-beliefs": ("-", "0"),
                       HELD: ("-", "0"), BROKER: ("4242", "-15")}
        self.launchctl = mock.MagicMock(side_effect=lambda: self.states)
        patches = {"LA": self.la, "LOGS": self.logs, "WP": self.wp, "SITE": self.site, "REPO": root / "repo",
                   "OUT": self.out, "STATUS": self.out / "status.json", "ALERTS_LOG": self.out / "alerts.log",
                   "RUN_LOCK": self.out / "watch.lock", "launchctl_states": self.launchctl,
                   "broker_stats": lambda: {"errors": 0}, "ship_ps": lambda: "", "ship_lock_holders": lambda: [],
                   "shelf_ps": lambda: "",
                   # job_health and the broker restart look at the real machine; stub them.
                   "_job_health": lambda args: {"issues": [], "jobs": [{"job": "daily-report"}]},
                   "broker_runs_old_code": lambda: False,
                   "queue_runners": lambda: [],
                   # plan pauses come from the live plan_calls state; tests start with none.
                   "plan_status": lambda: {}, "grok_probe": lambda: None}
        for k, v in patches.items():
            p = mock.patch.object(W, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        W.PRIOR = {}

    def write_queue(self, rows: dict):
        (self.wp / "queue.json").write_text(json.dumps(rows))


class JobsTests(WatchTestBase):
    @mock.patch.object(W, "ONLINUX", True)
    def test_recert_skip_needs_recent_focus_evidence(self):
        label = "com.saneapps.fathers-recert"
        self.states[label] = ("-", "-")
        log = self.logs / "fathers-recert.out.log"
        self.write_queue({"book": {"result": "held", "at": "2020-01-01T00:00:00"}})
        checks = [W.check_lanes, W.check_progress, W.check_certified, W.check_recert]

        def states():
            return [check()[0] for check in checks]

        stalled = ["fail", "warn", "warn", "warn"]
        self.assertEqual(states(), stalled)
        log.write_text(f"{hhmmss(9000)} tick\nBrownsville focus recert hold\n")
        self.assertEqual(states(), ["ok"] * 4)
        self.states[label] = ("-", "1")
        self.assertEqual(states(), stalled)
        self.states[label] = ("-", "-")
        os.utime(log, (time.time() - 5400,) * 2)
        self.assertEqual(states(), stalled)
        log.write_text("Brownsville focus recert hold\nBrownsville focus recert original\n")
        self.assertEqual(states(), stalled)
        log.write_text(f"{hhmmss(120)} status site deploy FAILED\nBrownsville focus recert hold\n")
        self.assertEqual(W.check_recert()[0], "warn")

    @mock.patch.object(W, "ONLINUX", True)
    def test_recert_hold_survives_a_reboot(self):
        """2026-12-23: the 4:51 AM reboot cleared systemd's skip record, so a held recert read as
        "no recert lane running" and popped up on the Air until the first tick 25 min later."""
        self.states["com.saneapps.fathers-recert"] = ("-", "0")  # not run since boot
        log = self.logs / "fathers-recert.out.log"
        log.write_text("Brownsville focus recert hold\n")
        now = time.time()

        def held(boot_ago, log_ago):
            os.utime(log, (now - log_ago,) * 2)
            with mock.patch.object(W, "boot_time", return_value=now - boot_ago):
                return W.recert_held()

        self.assertTrue(held(18 * 60, 47 * 60))  # the real gap: last tick 29 min before boot
        self.assertFalse(held(50 * 60, 60 * 60))  # the first tick is overdue
        self.assertFalse(held(18 * 60, 90 * 60))  # ticks had already stopped before the reboot
        self.assertFalse(held(18 * 60, 5 * 60))   # it ran since boot and was not skipped
        self.states["com.saneapps.fathers-recert"] = ("-", "1")
        self.assertFalse(held(18 * 60, 47 * 60))  # failed since boot
        self.states["com.saneapps.fathers-recert"] = ("-", "0")
        log.write_text("Brownsville focus recert original\n")
        self.assertFalse(held(18 * 60, 47 * 60))

    def test_empty_linux_job_list_cannot_pass(self):
        self.states.clear()
        self.states[W.WATCH_LABEL] = ("-", "0")
        with mock.patch.object(W, "ONLINUX", True):
            self.assertEqual(W.check_jobs()[0], "warn")
            self.states[HELD] = ("-", "-")
            state, text, info = W.check_jobs()
            self.assertEqual(state, "ok")
            self.assertIn("1 skipped", text)
            self.assertEqual(info["skipped"], [HELD])
            self.states[HELD] = ("-", "1")
            self.assertEqual(W.check_jobs()[0], "warn")

    @mock.patch.object(W, "ONLINUX", False)
    def test_live_jobs_from_plists_skip_retired_backup_and_self(self):
        self.assertEqual(W.live_jobs(), ["com.saneapps.fathers-beliefs", HELD,
                                         "com.saneapps.fathers-recert", BROKER])

    def test_retired_overnight_checks_are_skipped(self):
        self.assertTrue(W.overnight_retired())
        for fn in (W.check_burn, W.check_quota, W.check_holds):
            self.assertEqual(fn()[0], "ok", fn.__name__)

    def test_held_review_exit_3_is_its_own_fail(self):
        self.states[HELD] = ("-", "3")
        self.assertEqual(W.check_jobs()[0], "ok")  # running broker's old -15 and exit 3 not double-counted
        state, detail, _ = W.check_held_review()
        self.assertEqual(state, "fail")
        self.assertIn("Claude not signed in", detail)

    @mock.patch.object(W, "ONLINUX", False)
    def test_missing_and_failed_jobs(self):
        del self.states["com.saneapps.fathers-recert"]
        self.assertEqual(W.check_jobs()[0], "fail")
        self.states["com.saneapps.fathers-recert"] = ("-", "1")
        self.assertEqual(W.check_jobs()[:2], ("warn", "nonzero last exit: fathers-recert=1"))


class LogCheckTests(WatchTestBase):
    def test_beliefs_failed_step_in_last_run_only(self):
        log = self.logs / "fathers-beliefs.log"
        log.write_text("03:30:00 index\n03:35:33 grade\nBLOCKED: receipt expired\n03:35:34 grade FAILED\n03:35:34 report\n")
        state, detail, _ = W.check_beliefs()
        self.assertEqual(state, "warn")
        self.assertIn("grade FAILED", detail)
        with log.open("a") as fh:
            fh.write("03:30:01 receipt refreshed kimi\n03:30:02 index\n03:31:00 grade\n03:32:00 report\n")
        self.assertEqual(W.check_beliefs()[0], "ok")
        with log.open("a") as fh:
            fh.write("03:30:01 receipt FAILED kimi\n03:30:02 index\n03:31:00 grade FAILED: receipt refresh failed\n")
        self.assertEqual(W.check_beliefs()[0], "warn")

    def test_recert_receipt_needs_two_failures_in_a_row(self):
        log = self.logs / "fathers-recert.out.log"
        log.write_text(f"{hhmmss(3600)} receipt FAILED kimi\n{hhmmss(1800)} receipt refreshed kimi\n"
                       f"{hhmmss(60)} status site unchanged, skip deploy\n")
        self.assertEqual(W.check_recert()[0], "ok")
        log.write_text(f"{hhmmss(3600)} receipt FAILED kimi\n{hhmmss(1800)} receipt FAILED kimi\n"
                       f"{hhmmss(60)} status site deploy FAILED\n")
        state, detail, _ = W.check_recert()
        self.assertEqual(state, "warn")
        self.assertIn("receipt FAILED twice in a row: kimi", detail)
        self.assertIn("status site deploy FAILED", detail)

    def test_redraft_loop_in_latest_run(self):
        d = self.wp / "book-a"
        d.mkdir()
        loop = "".join(f"10:0{i}:00 1: source changed since it passed; redrafting\n" for i in range(3))
        (d / "run.log").write_text("09:00:00 start: 4 sections\n" + loop + "11:00:00 start: 4 sections\n")
        self.assertEqual(W.check_redraft()[0], "ok")  # loop was in an older run
        with (d / "run.log").open("a") as fh:
            fh.write(loop)
        state, detail, _ = W.check_redraft()
        self.assertEqual(state, "warn")
        self.assertIn("book-a (1 sections, up to x3)", detail)


class QueueTests(WatchTestBase):
    def test_certified_floor_and_pause(self):
        old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 8 * 3600))
        new = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 600))
        self.write_queue({"a": {"result": "certified", "at": old}})
        self.assertEqual(W.check_certified()[0], "warn")
        self.assertEqual(W.check_progress()[0], "warn")
        (self.wp / "lanes.paused").write_text("owner")
        self.assertEqual(W.check_certified()[0], "ok")
        self.assertEqual(W.check_lanes()[0], "ok")
        (self.wp / "lanes.paused").unlink()
        self.write_queue({"a": {"result": "certified", "at": new}})
        self.assertEqual(W.check_certified()[0], "ok")
        self.assertEqual(W.check_progress()[0], "ok")

    def test_idle_lanes_under_the_finish_list_are_not_a_stall(self):
        """2026-10-18: with finish_only.json on every lane ends "nothing to
        start"; no-finish and few-certified fired for days with nothing broken."""
        old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 30 * 3600))
        self.write_queue({"a": {"result": "held", "at": old}})
        (self.wp / "finish_only.json").write_text("{}")
        for n in ("C1", "C2"):
            (self.wp / f"lane-{n}.pid").write_text("999999")
            (self.wp / f"lane{n}.out").write_text("queue: nothing to start in this lane (every book in range is certified, parked or taken)\n")
        # Two of three idle: still a stall.
        self.assertEqual(W.check_progress()[0], "warn")
        self.assertEqual(W.check_certified()[0], "warn")
        (self.wp / "lane-E1.pid").write_text("999999")
        (self.wp / "laneE1.out").write_text("queue: nothing to start in this lane\n")
        self.assertEqual(W.check_progress()[0], "ok")
        self.assertIn("finish list on", W.check_certified()[1])
        # A lane that is alive and not finishing keeps the alert.
        (self.wp / "lane-E1.pid").write_text(str(os.getpid()))
        self.assertEqual(W.check_progress()[0], "warn")

    def test_lane_waiting_for_a_site_build_is_not_down(self):
        """2026-11-09: a ship empties dist/works, lanes exit "until dist/works
        is back", and lanes:down fired on six ships with nothing broken."""
        line = "queue: /x/dist/works is missing; exiting until dist/works is back\n"
        for n in ("A1", "B1"):
            (self.wp / f"lane-{n}.pid").write_text("999999")
            (self.wp / f"lane{n}.out").write_text(line)
        with mock.patch.object(W, "expected_lanes", return_value=2), \
                mock.patch.object(W, "lanes_paused", return_value=False):
            with mock.patch.object(W, "site_build_running", return_value=True):
                self.assertEqual(W.check_lanes()[0], "ok")
            # No build running: dist/works really is gone, keep the alert.
            with mock.patch.object(W, "site_build_running", return_value=False):
                self.assertEqual(W.check_lanes()[0], "fail")

    def test_lanes_count_from_runner(self):
        self.assertEqual(W.expected_lanes(), 3)
        (self.wp / "lane-C1.pid").write_text(str(os.getpid()))
        self.assertEqual(W.check_lanes()[:2], ("warn", "only 1/3 lanes alive"))

    def test_lane_count_follows_the_profile(self):
        """2026-11-07: plans-free starts A1 and B1 only; the count expected 5 and warned."""
        (self.wp.parent.parent / "scripts/run-recert-lanes.sh").write_text(
            'if [ "$PROFILE" = plans ]; then\n  x\nelse\n  y\nfi\n'
            'if [ "$PROFILE" != plans-free ]; then\n'
            "for n in 1 2; do lane C$n --x; done\n"
            'if [ -f z ]; then\n  w\nfi\n'
            "for n in 1; do lane E$n --y; done\nfi\n"
            "for n in 1; do lane A$n --a; done\nfor n in 1; do lane B$n --b; done\n"
            '[ "$PROFILE" != plans-free ] && for n in 1; do lane D$n --d; done\n')
        self.assertEqual(W.expected_lanes(), 6)  # no profile file: plans, every lane
        (self.wp / "lane-profile").write_text("plans-free\n")
        self.assertEqual(W.expected_lanes(), 2)
        for name in ("A1", "B1"):
            (self.wp / f"lane-{name}.pid").write_text(str(os.getpid()))
        self.assertEqual(W.check_lanes()[:2], ("ok", "2/2 lanes alive"))

    def test_plans_free_counts_its_finish_list_lane(self):
        """2026-11-09: plans-free also starts C1 for the unpublished works on the finish
        list. The guard inside lane() that keeps it off without a list is not a lane."""
        (self.wp.parent.parent / "scripts/run-recert-lanes.sh").write_text(
            'lane() {\n  case " $* " in *" --unpublished "*)\n'
            '    [ "$PROFILE" = plans-free ] && [ ! -f "$OUT/finish_only.json" ] && { return 0; } ;;\n'
            '  esac\n}\n'
            'if [ "$PROFILE" != plans-free ]; then\n'
            "for n in 1 2; do lane C$n --x; done\nfor n in 1; do lane E$n --y; done\nfi\n"
            '[ "$PROFILE" = plans-free ] && for n in 1; do lane C$n --x; done\n'
            "for n in 1; do lane A$n --a; done\nfor n in 1; do lane B$n --b; done\n"
            '[ "$PROFILE" != plans-free ] && for n in 1; do lane D$n --d; done\n')
        self.assertEqual(W.expected_lanes(), 6)  # plans: C1, C2, E1, A1, B1, D1
        (self.wp / "lane-profile").write_text("plans-free\n")
        self.assertEqual(W.expected_lanes(), 3)  # C1, A1, B1

    def test_lanes_started_one_per_line_are_counted(self):
        """2026-12-23: the runner starts `lane A1` and `lane C2` without a loop; the count fell back to 6."""
        (self.wp.parent.parent / "scripts/run-recert-lanes.sh").write_text(
            'lane() {\n  local name="$1"\n}\n# lane that is not running\n'
            "lane A1 --limit 3\nlane C2 --unpublished --limit 3\n")
        self.assertEqual(W.expected_lanes(), 2)


class JobHealthTests(WatchTestBase):
    """2026-10-14: every launchd job on both machines is checked (job_health.py)."""

    def test_a_job_problem_is_an_alert_and_a_clean_run_is_not(self):
        issue = {"host": "mini", "job": "daily-report", "text": "has not run for 3.0 days (its schedule allows 26 h)"}
        with mock.patch.object(W, "_job_health", lambda args: {"issues": [issue], "jobs": [{}]}):
            state, text, _ = W.check_jobs_mini()
        self.assertEqual(state, "fail")
        self.assertIn("daily-report: has not run for 3.0 days", text)
        self.assertEqual(W.check_jobs_air()[0], "ok")

    def test_offline_air_is_unknown_without_new_alert(self):
        with mock.patch.object(W, "_job_health", lambda args: None):
            self.assertEqual(W.check_jobs_air()[0], "unknown")
            self.assertEqual(W.check_jobs_mini()[0], "warn")
        self.assertEqual(W._jobs_result({}, "Mini")[0], "warn")
        self.assertEqual(W._jobs_result({"issues": [], "jobs": []}, "Mini")[0], "warn")

    def test_linux_checks_mini_backup_exit_without_suppression(self):
        issue = {"job": "fathers-audio-backup", "text": "last run failed (exit 1)"}
        def health(args):
            return {"jobs": [{"job": issue["job"]}], "issues": [] if "--skip-exit-prefix" in args else [issue]}
        with mock.patch.object(W, "ONLINUX", True), mock.patch.object(W, "_job_health", side_effect=health) as call:
            state, text, _ = W.check_jobs_mini()
            self.assertEqual(state, "fail")
            self.assertIn(issue["job"], text)
            call.assert_called_once_with(["--host", "mini"])
        with mock.patch.object(W, "ONLINUX", False), mock.patch.object(W, "_job_health", side_effect=health):
            self.assertEqual(W.check_jobs_mini()[0], "ok")

    def test_unreachable_machine_cannot_clear_failure_or_replay_repairs(self):
        for name in ("air", "mini"):
            W.PRIOR = {"checks": {"jobs_" + name: {"state": "fail", "detail": "previous failure",
                       "info": {"issues": [{"job": "x", "text": "not loaded"}]}}}}
            state, text, info = W._jobs_result(None, name.title())
            self.assertEqual(state, "fail")
            self.assertIn("previous failure", text)
            self.assertNotIn("issues", info)
            W.PRIOR = {"checks": {"jobs_" + name: {"state": state, "info": info, "detail": text}}}
            self.assertEqual(W._jobs_result(None, name.title())[1], text)
            self.assertEqual(W._jobs_result({"issues": [], "jobs": [{}]}, name.title())[0], "ok")

    def test_unwrapped_job_is_wrapped_by_self_heal(self):
        calls, heals = [], []
        results = {"jobs_mini": {"info": {"issues": [{"job": "x", "text": "runs without job-run.sh, so ..."}]}},
                   "burn": {"state": "ok"}, "logos_lock": {"state": "ok"}}
        with mock.patch.object(W, "_job_health", lambda args: calls.append(args) or {"issues": []}):
            W.heal_jobs(results, heals)
        self.assertTrue(calls and "--wrap" in calls[0])
        self.assertEqual(heals, ["wrapped unwrapped jobs"])

    def _not_loaded(self, disabled_out):
        heals, boots = [], []
        results = {"jobs_mini": {"info": {"issues": [
            {"job": "cf-batch-broker", "text": "not loaded (launchctl bootstrap it)"},
            {"job": "daily-report", "text": "not loaded (launchctl bootstrap it)"}]}}}

        def fake_run(cmd, **kw):
            if cmd[:2] == ["launchctl", "print-disabled"]:
                return mock.Mock(stdout=disabled_out, returncode=0)
            boots.append(cmd)
            return mock.Mock(returncode=0, stdout="")
        with mock.patch.object(W.subprocess, "run", fake_run):
            W.heal_jobs(results, heals)
        return heals, boots

    def test_a_disabled_job_is_never_loaded_back(self):
        out = 'disabled services = {\n\t\t"com.saneapps.cf-batch-broker" => disabled\n\t\t"com.x.y" => enabled\n}\n'
        heals, boots = self._not_loaded(out)
        self.assertEqual(len(boots), 1)
        self.assertIn("com.saneapps.daily-report.plist", boots[0][-1])
        self.assertIn("left cf-batch-broker unloaded: disabled with launchctl (an owner pause)", heals)

    def test_an_enabled_not_loaded_job_is_still_loaded(self):
        heals, boots = self._not_loaded('disabled services = {\n\t\t"com.saneapps.cf-batch-broker" => enabled\n}\n')
        self.assertEqual(len(boots), 2)


class AlertLogTests(WatchTestBase):
    def run_main(self):
        W.PRIOR = {}
        # An empty job list: these tests must not depend on which jobs are paused today.
        with mock.patch("builtins.print"), mock.patch.object(W, "JOBS_REGISTRY", self.out / "no-jobs.json"):
            self.assertEqual(W.main(), 0)
        return json.loads((self.out / "status.json").read_text())

    def test_sleeping_air_does_not_page_or_claim_a_clean_result(self):
        with mock.patch.dict(W.CHECKS, {"jobs_air": lambda: ("unknown", "offline", {})}):
            status = self.run_main()
        self.assertNotIn("jobs:air", {a["id"] for a in status["alerts"]})
        self.assertEqual(status["checks"]["jobs_air"]["state"], "unknown")

    def test_alerts_log_only_on_state_change_and_schema_kept(self):
        self.states[HELD] = ("-", "3")
        st = self.run_main()
        self.assertEqual(set(st), {"checked_at", "overall", "checks", "alerts", "acknowledged", "heals", "healed_burn_hung"})
        self.assertEqual(st["overall"], "fail")
        ids = {a["id"] for a in st["alerts"]}
        self.assertIn("held-review:claude", ids)
        self.assertNotIn("quota:stale", ids)
        first = (self.out / "alerts.log").read_text()
        self.assertIn("fail held-review:claude", first)
        self.run_main()
        self.assertEqual((self.out / "alerts.log").read_text(), first)  # same state: no new lines
        self.states[HELD] = ("-", "0")
        self.run_main()
        self.assertIn("cleared held-review:claude", (self.out / "alerts.log").read_text())


class AcknowledgedTests(AlertLogTests):
    def test_acknowledged_alert_leaves_the_alert_list_until_its_date(self):
        self.states[HELD] = ("-", "3")
        (self.out / "acknowledged.json").write_text(json.dumps(
            {"held-review:claude": {"until": "2999-01-01", "why": "owner deciding"},
             "x:old": {"until": "2000-01-01", "why": "expired"}}))
        st = self.run_main()
        self.assertNotIn("held-review:claude", {a["id"] for a in st["alerts"]})
        self.assertEqual(st["acknowledged"][0]["id"], "held-review:claude")
        self.assertIn("owner deciding", st["acknowledged"][0]["why"])
        (self.out / "acknowledged.json").write_text(json.dumps(
            {"held-review:claude": {"until": "2000-01-01", "why": "expired"}}))
        self.assertIn("held-review:claude", {a["id"] for a in self.run_main()["alerts"]})


class SelfAndJobTruthTests(WatchTestBase):
    """P1a 2026-10-06: the watch reports its own gaps, dead broker flushers,
    a later held-review success, BUSY lock ticks and the auto ship's state."""

    def test_live_watch_lock_exits_75_and_dead_one_is_taken_and_reported(self):
        lock = self.out / "watch.lock"
        lock.mkdir()
        (lock / "pid").write_text(f"{os.getpid()} {int(time.time())}\n")
        with mock.patch("builtins.print"), \
                mock.patch.object(W.autoship, "pid_command", lambda pid: "python fathers_watch.py"):
            self.assertEqual(W.main(), 75)
        self.assertTrue(lock.exists())
        (lock / "pid").unlink()  # old-style empty lock left by a killed pass
        with mock.patch("builtins.print"):
            self.assertEqual(W.main(), 0)
        self.assertFalse(lock.exists())
        st = json.loads((self.out / "status.json").read_text())
        self.assertEqual(st["checks"]["watch"]["state"], "warn")
        self.assertIn("took over a watch lock", st["checks"]["watch"]["detail"])
        self.assertIn("watch:gap", {a["id"] for a in st["alerts"]})

    def test_watch_lock_pid_reused_or_too_old_is_taken(self):
        lock = self.out / "watch.lock"
        for cmd, start in (("/usr/libexec/somed", int(time.time())),
                           ("python fathers_watch.py", int(time.time()) - W.WATCH_HARD_LIMIT_S - 60)):
            lock.mkdir()
            (lock / "pid").write_text(f"{os.getpid()} {start}\n")
            with mock.patch("builtins.print"), \
                    mock.patch.object(W.autoship, "pid_command", lambda pid, c=cmd: c):
                self.assertEqual(W.main(), 0)
            self.assertFalse(lock.exists())

    def test_newer_launchd_exit_beats_an_older_logged_success(self):
        self.states[HELD] = ("-", "75")  # BUSY run wrote no "held review exit" line
        (self.logs / "fathers-held-review.out.log").write_text("2026-10-04 12:21:54 held review exit 0\n")
        state, detail, _ = W.check_held_review()
        self.assertEqual(state, "warn")
        self.assertIn("exit 75", detail)

    def test_drain_silent_two_runs_warns(self):
        log = self.logs / "fathers-audio-next.out.log"
        log.write_text("2026-10-06T08:18:33-04:00 audio drain: nothing left to read\n")
        os.utime(log, (time.time() - 20 * 60,) * 2)
        self.assertEqual(W.check_audio()[0], "ok")
        os.utime(log, (time.time() - 35 * 60,) * 2)
        state, detail, _ = W.check_audio()
        self.assertEqual(state, "warn")
        self.assertIn("silent 35 min", detail)

    def test_spent_daily_budget_is_a_pause_not_a_stall(self):
        # 10 Nov 2026: the drain stopped because NARRATION_USD_PER_DAY was spent, by design, and the watch called it
        # "rendered nothing for 90 min" every day. A spent budget is a pause; real failures still warn.
        (self.site / "outputs/audio").mkdir(parents=True)
        status = self.site / "outputs/audio/drain-status.json"
        log = self.logs / "fathers-audio-next.out.log"
        W.PRIOR = {"checks": {"audio": {"info": {"rendered": 0, "audio_t": time.time() - 3 * 3600}}}}
        spent = ("2026-11-10T22:15:23-05:00 audio drain: today's narration budget is spent ($6.19 of $5.00, "
                 "NARRATION_USD_PER_DAY); resumes tomorrow\n")
        status.write_text(json.dumps({"backlog": 571, "counts": {"stale_current_voice": 571, "failures": 0}}))
        # as written live: the budget line, then that run's summary line with the same time stamp
        log.write_text(spent + "2026-11-10T22:15:23-05:00 audio drain: 0 stale works re-read, 0 new audiobooks\n")
        state, detail, info = W.check_audio()
        self.assertEqual(state, "ok", detail)
        self.assertIn("budget", detail)
        self.assertIn("571", detail)
        self.assertTrue(info.get("budget_spent"))
        # failures still warn while paused
        status.write_text(json.dumps({"backlog": 571, "counts": {"stale_current_voice": 571, "failures": 2}}))
        state, detail, _ = W.check_audio()
        self.assertEqual(state, "warn")
        self.assertIn("2 audio items failing", detail)
        self.assertNotIn("rendered nothing", detail)
        # an older "spent" line followed by a normal run is not a pause: the stall check is back
        status.write_text(json.dumps({"backlog": 571, "counts": {"stale_current_voice": 571, "failures": 0}}))
        log.write_text(spent + "2026-11-11T00:15:00-05:00 audio drain: 0 stale works re-read, 0 new audiobooks\n")
        state, detail, _ = W.check_audio()
        self.assertEqual(state, "warn")
        self.assertIn("rendered nothing for 90 min", detail)

    def test_audio_drift_has_its_own_alert_and_counts_last_ship_only(self):
        (self.site / "outputs/audio").mkdir(parents=True)
        (self.site / "outputs/audio/drain-status.json").write_text(json.dumps(
            {"backlog": 0, "counts": {}, "waiting": {"sentence_drift": 72}}))
        (self.logs / "fathers-ship-auto.log").write_text(
            "2026-10-06 12:41:34 + scripts/ship.sh\nskip a s1: audio does not match the page\n"
            "2026-10-06 13:38:18 + scripts/ship.sh\nskip b s1: audio does not match the page\n"
            "skip b s1: audio does not match the page\nskip c s2: sentence drift\n")
        state, detail, info = W.check_audio_drift()
        self.assertEqual(state, "warn")
        self.assertEqual(info["ship_mismatch"], 2)
        self.assertIn("72 sections wait because the recording does not match the page", detail)
        self.assertEqual(W.ALERTS["audio_drift"], "audio:drift")
        (self.site / "outputs/audio/drain-status.json").write_text(json.dumps({"waiting": {"sentence_drift": 0}}))
        (self.logs / "fathers-ship-auto.log").write_text("2026-10-06 13:38:18 + scripts/ship.sh\nok\n")
        self.assertEqual(W.check_audio_drift()[0], "ok")

    def test_gap_since_previous_pass_is_reported_once(self):
        W.PRIOR = {"checked_at": "2026-01-01T00:00:00+00:00"}
        state, detail, _ = W.check_watch()
        self.assertEqual(state, "warn")
        self.assertIn("watch was silent", detail)
        W.PRIOR = {"checked_at": W.now_iso()}
        self.assertEqual(W.check_watch()[0], "ok")

    def test_broker_queue_with_no_batch_in_flight_is_a_dead_flusher(self):
        stats = {"errors": 0, "models": {"@cf/moonshotai/kimi-k2.6": {
            "queued": 321, "oldest_queued_s": 56348.0, "pending_batches": 0}}}
        with mock.patch.object(W, "broker_stats", lambda: stats):
            state, detail, _ = W.check_broker()
        self.assertEqual(state, "warn")
        self.assertIn("kimi-k2.6 321 queued 15.7 h", detail)
        stats["models"]["@cf/moonshotai/kimi-k2.6"]["pending_batches"] = 1
        with mock.patch.object(W, "broker_stats", lambda: stats):
            self.assertEqual(W.check_broker()[0], "ok")

    def test_later_held_review_success_clears_launchd_exit_3(self):
        self.states[HELD] = ("-", "3")
        log = self.logs / "fathers-held-review.out.log"
        log.write_text("2026-10-04 04:30:25 held review exit 3\n")
        self.assertEqual(W.check_held_review()[0], "fail")
        log.write_text("2026-10-04 04:30:25 held review exit 3\n2026-10-04 12:21:54 held review exit 0\nmanual run exit 0\n")
        self.assertEqual(W.check_held_review()[0], "ok")

    def test_busy_lock_lines_do_not_count_as_ticks(self):
        log = self.logs / "fathers-recert.out.log"
        log.write_text(f"{hhmmss(3 * 3600)} lane C1 started pid 1\n{hhmmss(60)} BUSY: tick pid 9 has run 170 min; exit 75\n")
        state, detail, _ = W.check_recert()
        self.assertEqual(state, "warn")
        self.assertIn("silent", detail)

    def test_beliefs_crash_without_failed_line_is_reported(self):
        (self.logs / "fathers-beliefs.log").write_text(
            "03:30:00 index\n03:35:00 search\nTraceback (most recent call last):\n  File x\n")
        state, detail, _ = W.check_beliefs()
        self.assertEqual(state, "warn")
        self.assertIn("search crashed", detail)

    def test_ship_auto_recomputes_and_reports_shelf_and_exit(self):
        sa = W.REPO / "outputs/ship-auto"
        sa.mkdir(parents=True)
        now = {"text": "t2", "audio": "a", "library": "l"}
        base = {"shipped": {"text": "t1", "audio": "a", "library": "l"},
                "last_run": {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "exit": 0, "why": "shipped"}}
        (sa / "state.json").write_text(json.dumps(base))
        with mock.patch.object(W.autoship, "inputs", lambda: now):
            state, detail, info = W.check_ship_auto()
            self.assertEqual(state, "ok")
            self.assertIn("text changed since the last auto ship", detail)
            base["shelf_pending"] = {"since": base["last_run"]["at"], "done": ["ebooks"], "error": "audiobooks rc=1"}
            base["last_run"].update(exit=3, why="downloads shelf: audiobooks rc=1")
            (sa / "state.json").write_text(json.dumps(base))
            state, detail, _ = W.check_ship_auto()
            self.assertEqual(state, "warn")
            self.assertIn("last auto ship exit 3", detail)
            self.assertIn("downloads shelf refresh failed (audiobooks rc=1)", detail)
            # 9 Nov 2026: a ship that verified AFTER the failed run means the failure is over (last_run is only
            # rewritten when the newer run ends, and its shelf step can take hours).
            base.pop("shelf_pending")
            base["last_run"] = {"at": "2026-11-09T11:54:39", "exit": 1, "why": "ship did not verify"}
            base["last_ship"] = {"at": "2026-11-09T13:19:21", "rc": 0, "verified": True}
            (sa / "state.json").write_text(json.dumps(base))
            with mock.patch.object(W.time, "time", lambda: W.local_ts("2026-11-09T15:00:00")):
                state, detail, _ = W.check_ship_auto()
                self.assertEqual(state, "ok", detail)
                base["last_ship"] = {"at": "2026-11-09T10:00:00", "rc": 0, "verified": True}  # older ship: still a warning
                (sa / "state.json").write_text(json.dumps(base))
                state, detail, _ = W.check_ship_auto()
                self.assertEqual(state, "warn")
                self.assertIn("last auto ship exit 1", detail)

    def test_e2e_names_failed_line_and_log(self):
        (self.site / "outputs/e2e/LATEST.json").write_text(json.dumps(
            {"rc": 1, "failed": "BLOCKED: browser check failed", "log": "outputs/e2e/last-run.log", "tail": "x"}))
        state, detail, _ = W.check_e2e()
        self.assertEqual(state, "fail")
        self.assertIn("BLOCKED: browser check failed (log outputs/e2e/last-run.log)", detail)


class HeldJobs(unittest.TestCase):
    def test_check_of_a_job_marked_off_is_on_hold(self):
        import json as _json, tempfile as _tf
        with _tf.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            _json.dump({"mini": {"fathers-e2e": {"state": "off"}, "fathers-beliefs": {"state": "on"},
                                 "fathers-recert": {"state": "moved", "paused": "retired"}}}, fh)
        old = W.JOBS_REGISTRY
        try:
            W.JOBS_REGISTRY = Path(fh.name)
            self.assertTrue(W.job_off("fathers-e2e"))
            self.assertFalse(W.job_off("fathers-beliefs"))
            self.assertTrue(W.job_off(W.HELD_BY_JOB["lanes"]))  # 27 Dec 2026: "no recert lane running" on a retired job
            self.assertFalse(W.job_off("not-listed"))
            W.JOBS_REGISTRY = Path("/nonexistent/jobs.json")
            self.assertFalse(W.job_off("fathers-e2e"))  # unreadable registry keeps alerting
        finally:
            W.JOBS_REGISTRY = old



class PlanHolds(unittest.TestCase):
    def status(self, days):
        until = datetime.fromtimestamp(time.time() + days * 86400).isoformat()
        return {"muse": {"calls_last_day": 0, "paused_until": until}, "claude": {"calls_last_day": 3}, "grok": {}}

    def check(self, days):
        with mock.patch.object(W, "grok_probe"), mock.patch.object(W, "plan_status", return_value=self.status(days)):
            return W.check_plans()

    def test_weekly_limit_warns(self):
        self.assertEqual(self.check(5)[0], "warn")

    def test_short_pause_is_ok(self):
        self.assertEqual(self.check(0.5)[0], "ok")

    def test_owner_hold_is_ok_and_still_shown(self):
        level, summary, _ = self.check(365)
        self.assertEqual(level, "ok")
        self.assertIn("muse: 0 calls today, paused until", summary)



class StaleLaneTests(WatchTestBase):
    """14 Nov 2026: queue runners kept pre-fix plan_calls.py for days; the watch asks them to restart."""

    def code(self, mtime: float):
        for f in W.LANE_CODE:
            path = W.REPO / f
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
            os.utime(path, (mtime, mtime))

    def test_runner_older_than_lane_code_gets_restart_flag_once(self):
        now = time.time()
        self.code(now - 600)
        with mock.patch.object(W, "queue_runners", lambda: [(111, now - 7200), (222, now - 60)]):
            heals = []
            W.heal_lanes(heals)
            self.assertTrue((self.wp / "lanes.restart").exists())
            self.assertIn("111", heals[0])
            self.assertNotIn("222", heals[0])
            again = []
            W.heal_lanes(again)          # same code: not asked twice
            self.assertEqual(again, [])

    def test_current_runners_are_left_alone(self):
        now = time.time()
        self.code(now - 7200)
        with mock.patch.object(W, "queue_runners", lambda: [(111, now - 600)]):
            heals = []
            W.heal_lanes(heals)
        self.assertEqual(heals, [])
        self.assertFalse((self.wp / "lanes.restart").exists())


if __name__ == "__main__":
    unittest.main()
