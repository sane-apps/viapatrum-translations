#!/usr/bin/env python3
"""Offline tests for spend_guard.py. No network.
Run: python3 scripts/test_spend_guard.py
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401  finds llm_vendor_gate under any HOME
import spend_guard as G  # noqa: E402

# The shared monthly neuron cap (workers_ai_cap.py) reads live Cloudflare usage; these tests cover the daily
# guard, so it is stubbed open here. MonthlyCap tests in test_spend_guard.py cover it.
REAL_MONTHLY_CAP = G.monthly_cap
G.monthly_cap = lambda caller="", est_neurons=0, reserve=False: (True, "stubbed")


def state_patches(d: Path) -> list:
    """Every file the guard reads or writes, and its reservation list, under d. The owner's real
    ~/.sane switch files and outputs/spend must not decide or receive anything in a test."""
    paths = {"SPEND": "spend", "TODAY": "spend/today.json", "CAP_FILE": "spend/cap.json",
             "ALLOW_CACHE": "spend/allow.json", "HOLD": "spend/hold", "PAUSED": "lanes.paused",
             "RESTART": "lanes.restart", "CF_AI_OFF": "CLOUDFLARE_AI_OFF", "CF_AI_ALLOW": "CLOUDFLARE_AI_ALLOW"}
    return [mock.patch.object(G, name, d / leaf) for name, leaf in paths.items()] + [
        mock.patch.object(G, "_reserved", [])]


class SpendGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = state_patches(d)
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def row(self, usd=None, error=None):
        usage = {"error": error} if error else {"neurons": 0, "usd": usd}
        return G.evaluate(usage, 150.0, "2026-10-14")

    def test_free_tier_is_not_billed(self):
        self.assertEqual(G.usd_of(10_000), 0)
        self.assertAlmostEqual(G.usd_of(1_010_000), 11.0)

    def test_over_cap_pauses_lanes_and_asks_them_to_exit(self):
        self.assertEqual(G.gate_lanes(self.row(151)), 1)
        self.assertTrue(G.PAUSED.read_text().startswith(G.BUDGET_TAG))
        self.assertTrue(G.RESTART.exists())

    def test_next_day_lifts_only_its_own_pause(self):
        G.gate_lanes(self.row(200))
        self.assertEqual(G.gate_lanes(self.row(3)), 0)
        self.assertFalse(G.PAUSED.exists())
        self.assertEqual(G.gate_lanes(self.row(100)), 0)
        G.PAUSED.write_text("owner: quality audit\n")
        self.assertEqual(G.gate_lanes(self.row(3)), 1)
        self.assertTrue(G.PAUSED.exists(), "an owner pause is never lifted by the budget")

    def test_lanes_stop_at_their_share_leaving_room_for_narration(self):
        self.assertEqual(G.gate_lanes(self.row(125)), 1)  # 125 >= 0.8 * 150
        self.assertTrue(G.PAUSED.exists())

    def test_unknown_usage_starts_nothing_but_pauses_nothing(self):
        self.assertEqual(G.gate_lanes(self.row(error="HTTP 500")), 1)
        self.assertFalse(G.PAUSED.exists())

    def test_cap_file_wins(self):
        G.SPEND.mkdir(parents=True, exist_ok=True)
        G.CAP_FILE.write_text('{"usd": 80}')
        self.assertEqual(G.cap_usd(), 80.0)

    def test_check_exit_codes(self):
        with mock.patch.object(G, "read_usage", return_value={"neurons": 0, "usd": 500.0}):
            self.assertEqual(G.main(["x", "check"]), G.OVER)
        with mock.patch.object(G, "read_usage", return_value={"error": "x"}):
            self.assertEqual(G.main(["x", "check"]), G.UNKNOWN)
        with mock.patch.object(G, "read_usage", return_value={"neurons": 0, "usd": 1.0}), \
                mock.patch.object(G, "read_hour_usage", return_value={"neurons": 0, "usd": 0.5}):
            self.assertEqual(G.main(["x", "check"]), G.OK)
        # under the daily cap but past the hourly ceiling (cap/12): check refuses too
        with mock.patch.object(G, "read_usage", return_value={"neurons": 0, "usd": 20.0}), \
                mock.patch.object(G, "read_hour_usage", return_value={"neurons": 0, "usd": 13.0}):
            self.assertEqual(G.main(["x", "check"]), G.OVER)



class PerCallGate(unittest.TestCase):
    """Broker batches and review calls are refused over the daily cap, over the
    hourly ceiling (cap/12) or with usage unknown, and allowed under them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = state_patches(d) + [mock.patch.dict("os.environ", {"FATHERS_DAILY_CAP_USD": "150"})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def usage(self, day, hour):
        def u(x):
            return {"error": "no token"} if x is None else {"neurons": 0, "usd": x}
        return [mock.patch.object(G, "read_usage", return_value=u(day)),
                mock.patch.object(G, "read_hour_usage", return_value=u(hour))]

    def gate(self, day, hour):
        ps = self.usage(day, hour)
        for p in ps:
            p.start()
        try:
            G.ALLOW_CACHE.unlink(missing_ok=True)
            return G.allow("test")
        finally:
            for p in ps:
                p.stop()

    def test_decide(self):
        self.assertTrue(self.gate(100, 5)[0])
        self.assertIn("daily cap", self.gate(182.42, 0)[1])
        self.assertFalse(self.gate(182.42, 0)[0])
        self.assertAlmostEqual(G.hourly_ceiling_usd(150), 12.5)
        ok, why = self.gate(40, 12.5)
        self.assertFalse(ok)
        self.assertIn("hourly ceiling", why)
        self.assertFalse(self.gate(None, 1)[0])
        self.assertFalse(self.gate(10, None)[0])

    def test_cache_is_reused_within_ttl(self):
        self.assertFalse(self.gate(200, 0)[0])
        with mock.patch.object(G, "read_usage", side_effect=AssertionError("queried")):
            self.assertFalse(G.allow("again")[0])

    def _broker_flush(self, day, hour):
        import cf_batch_broker as B
        ps = self.usage(day, hour) + [
            mock.patch.object(B, "_post", return_value=(200, {"result": {"request_id": "r1"}})),
            mock.patch.object(B.L, "rate_acquire", return_value=True),
            mock.patch.object(B, "_finish")]
        mocks = [p.start() for p in ps]
        try:
            B.queues.clear(); B.pending.clear()
            G.ALLOW_CACHE.unlink(missing_ok=True)
            B.queues["@cf/zai-org/glm-5.2"] = [{"payload": {"messages": []}, "t": 0}]
            self.assertTrue(B.flush_once("@cf/zai-org/glm-5.2"))
            return mocks[2], mocks[4]
        finally:
            for p in ps:
                p.stop()
            B.queues.clear(); B.pending.clear()

    def test_broker_refuses_over_cap(self):
        post, finish = self._broker_flush(182.42, 0)
        post.assert_not_called()
        self.assertIn("spend guard refused", finish.call_args.kwargs["error"])

    def test_broker_refuses_over_hourly_ceiling(self):
        post, finish = self._broker_flush(20, 13)
        post.assert_not_called()
        self.assertIn("hourly ceiling", finish.call_args.kwargs["error"])

    def test_broker_refuses_unknown_usage(self):
        post, _ = self._broker_flush(None, None)
        post.assert_not_called()

    def test_broker_allows_under(self):
        post, finish = self._broker_flush(20, 1)
        post.assert_called_once()
        finish.assert_not_called()

    def _review_call(self, day, hour):
        import dual_family_review as D
        ps = self.usage(day, hour) + [mock.patch.object(
            D, "_post", return_value=(200, {}, {"result": {"choices": [{"message": {"content": "ok"}}]}}))]
        mocks = [p.start() for p in ps]
        try:
            G.ALLOW_CACHE.unlink(missing_ok=True)
            try:
                res = D.call_cf("@cf/zai-org/glm-5.2", [{"role": "user", "content": "x"}], "k")
            except D.QuotaPause as e:
                res = e
            return res, mocks[2]
        finally:
            for p in ps:
                p.stop()

    def test_review_call_refused_over_cap_and_hourly(self):
        import dual_family_review as D
        for day, hour in ((182.42, 0), (20, 13), (None, None)):
            res, post = self._review_call(day, hour)
            self.assertIsInstance(res, D.QuotaPause)
            post.assert_not_called()

    def test_review_call_allowed_under(self):
        res, post = self._review_call(20, 1)
        self.assertEqual(res["text"], "ok")
        post.assert_called_once()


class HoldAndReservation(unittest.TestCase):
    """2026-10-16: owner hold, pre-call reservation (15 s cache), and every
    Workers AI path in this repo refusing without a request."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = state_patches(d) + [mock.patch.dict("os.environ", {"FATHERS_DAILY_CAP_USD": "150"})]
        for p in self.patches:
            p.start()
        (d / "spend").mkdir()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def usage(self, day, hour):
        return [mock.patch.object(G, "read_usage", return_value={"neurons": 0, "usd": day}),
                mock.patch.object(G, "read_hour_usage", return_value={"neurons": 0, "usd": hour})]

    def hold(self):
        G.HOLD.write_text("owner pause test")

    def test_cache_is_15_s(self):
        self.assertEqual(G.ALLOW_TTL_S, 15)

    def test_hold_refuses_everything_without_reading_usage(self):
        self.hold()
        with mock.patch.object(G, "read_usage", side_effect=AssertionError("read")):
            self.assertFalse(G.allow("t")[0])
            ok, why = G.reserve("t", 0.0)
            self.assertFalse(ok)
            self.assertIn("owner hold", why)
            with self.assertRaises(G.SpendRefused) as cm:
                G.gate("t", 0.0)
            self.assertTrue(str(cm.exception).startswith(G.REFUSED_TAG))
            with mock.patch("builtins.print"):
                self.assertEqual(G.main(["x", "check"]), G.OVER)
                self.assertEqual(G.main(["x", "allow"]), G.OVER)

    def _gate_lanes_under_hold(self, usage):
        """gate-lanes with the hold set and today.json holding the 2026-10-22 "ok" seen on 2026-11-07."""
        self.hold()
        G.TODAY.write_text('{"date": "2026-10-22", "cap_usd": 150.0, "at": "2026-10-22T00:22:07+00:00", '
                           '"neurons": 145, "usd": 0.0, "state": "ok"}')
        with mock.patch.object(G, "read_usage", return_value=usage) as r, mock.patch("builtins.print"):
            rc = G.main(["x", "gate-lanes"])
        self.assertEqual(r.call_count, 1)
        return rc, G.json.loads(G.TODAY.read_text())

    def test_hold_still_blocks_lanes_but_records_todays_reading(self):
        rc, row = self._gate_lanes_under_hold({"neurons": 1_010_000, "usd": 11.0})
        self.assertEqual(rc, 1)
        self.assertEqual(row["date"], G.datetime.now(G.timezone.utc).strftime("%Y-%m-%d"))
        self.assertEqual((row["usd"], row["state"]), (11.0, "ok"))
        self.assertFalse(G.PAUSED.exists())

    def test_hold_over_cap_records_over_but_touches_no_pause_file(self):
        rc, row = self._gate_lanes_under_hold({"neurons": 0, "usd": 200.0})
        self.assertEqual((rc, row["state"]), (1, "over"))
        self.assertFalse(G.PAUSED.exists())
        self.assertFalse(G.RESTART.exists())

    def test_hold_unreadable_usage_replaces_old_ok_with_todays_unknown(self):
        rc, row = self._gate_lanes_under_hold({"error": "no Cloudflare token in the environment"})
        self.assertEqual(rc, 1)
        self.assertEqual(row["date"], G.datetime.now(G.timezone.utc).strftime("%Y-%m-%d"))
        self.assertEqual(row["state"], "unknown")
        self.assertEqual(row["error"], "no Cloudflare token in the environment")

    def test_reservations_add_up_against_the_hourly_ceiling_and_expire(self):
        ps = self.usage(100.0, 10.0)
        for p in ps:
            p.start()
        try:
            self.assertTrue(G.reserve("a", 1.0, now=1000.0)[0])
            self.assertTrue(G.reserve("b", 1.0, now=1001.0)[0])
            ok, why = G.reserve("c", 1.0, now=1002.0)   # 10 + 2 reserved + 1 >= 12.50
            self.assertFalse(ok)
            self.assertIn("hourly ceiling", why)
            self.assertTrue(G.reserve("d", 1.0, now=1000.0 + G.RESERVE_WINDOW_S + 1)[0])
        finally:
            for p in ps:
                p.stop()

    def test_reservations_add_up_against_the_daily_cap(self):
        ps = self.usage(149.0, 0.0)
        for p in ps:
            p.start()
        try:
            self.assertTrue(G.reserve("a", 0.5, now=1.0)[0])
            ok, why = G.reserve("b", 0.6, now=2.0)
            self.assertFalse(ok)
            self.assertIn("daily cap", why)
        finally:
            for p in ps:
                p.stop()

    def test_released_ticket_makes_room_and_release_is_idempotent(self):
        """2026-11-20 audit: 11 small passages held $11.36 for 5 minutes, so a $3.51 one was refused
        although every one of them had failed without spending. A released hold no longer counts."""
        ps = self.usage(0.0, 0.0)
        for p in ps:
            p.start()
        try:
            with mock.patch("time.time", return_value=1000.0):  # fixed clock
                ticket = G.gate("cf_tts.passage", 11.36)
                self.assertEqual(ticket, (1000.0, 11.36))
                with self.assertRaises(G.SpendRefused) as cm:
                    G.gate("cf_tts.passage", 3.51)          # $11.36 + $3.51 reaches $12.50
                self.assertIn("$11.36 reserved", str(cm.exception))
                self.assertTrue(G.release(ticket))
                self.assertFalse(G.release(ticket))          # second release: no-op
                self.assertFalse(G.release(None))
                self.assertIsNotNone(G.gate("cf_tts.passage", 3.51))
                self.assertAlmostEqual(sum(u for _, u in G._reserved), 3.51)
        finally:
            for p in ps:
                p.stop()

    def test_release_takes_back_only_its_own_hold(self):
        ps = self.usage(0.0, 0.0)
        for p in ps:
            p.start()
        try:
            self.assertTrue(G.reserve("a", 1.0, now=1000.0)[0])
            a = G._reserved[-1]
            self.assertTrue(G.reserve("b", 1.0, now=1000.0)[0])   # same time and amount: a twin
            b = G._reserved[-1]
            self.assertTrue(G.release(b))
            self.assertEqual(len(G._reserved), 1)
            self.assertIs(G._reserved[0], a)
            # Pruning on the next reserve keeps the entries themselves, so a ticket still matches.
            self.assertTrue(G.reserve("c", 1.0, now=1001.0)[0])
            self.assertTrue(G.release(a))
        finally:
            for p in ps:
                p.stop()

    def test_refused_gate_holds_nothing_and_stub_gate_returns_none(self):
        ps = self.usage(0.0, 12.0)
        for p in ps:
            p.start()
        try:
            with self.assertRaises(G.SpendRefused):
                G.gate("t", 1.0)
            self.assertEqual(G._reserved, [])
        finally:
            for p in ps:
                p.stop()
        with mock.patch.object(G, "reserve", lambda caller, usd, now=None: (True, "test stub")):
            self.assertIsNone(G.gate("t", 1.0))

    def test_is_refusal(self):
        self.assertTrue(G.is_refusal(G.SpendRefused(G.REFUSED_TAG + " (x): hourly ceiling")))
        self.assertTrue(G.is_refusal(RuntimeError("spend guard refused (cf_tts.passage): guard unavailable")))
        self.assertTrue(G.is_refusal("spend guard refused (cf_tts.passage): daily cap"))
        self.assertFalse(G.is_refusal(RuntimeError("narrator job j1 failed: Deepgram HTTP 402")))

    def test_estimate(self):
        self.assertAlmostEqual(G.estimate_usd(4000, 1000), 0.001 + 0.004)
        self.assertAlmostEqual(G.estimate_usd(tts_chars=1000), 0.03)

    def test_llm_bakeoff_cf_call_refuses_without_a_request(self):
        import llm_bakeoff as LB
        self.hold()
        with mock.patch.object(LB.urllib.request, "urlopen", side_effect=AssertionError("network")):
            r = LB.cf_call("@cf/zai-org/glm-5.2", [{"role": "user", "content": "x"}], "tok", "acct")
        self.assertTrue(r["spend_refused"])
        self.assertIn(G.REFUSED_TAG, r["error"])

    def test_llm_bakeoff_broker_refusal_never_goes_direct(self):
        import llm_bakeoff as LB
        ps = self.usage(1.0, 0.0)
        for p in ps:
            p.start()
        try:
            LB._use_batch.on = True
            with mock.patch.object(LB, "batch_route", return_value=True), \
                    mock.patch.object(LB, "_broker_run", return_value={"error": "spend guard refused: over"}), \
                    mock.patch.object(LB.urllib.request, "urlopen", side_effect=AssertionError("direct")):
                r = LB.cf_call("@cf/moonshotai/kimi-k2.6", [{"role": "user", "content": "x"}], "tok", "acct")
        finally:
            LB._use_batch.on = False
            for p in ps:
                p.stop()
        self.assertTrue(r["spend_refused"])

    def test_work_pipeline_call_stops_at_the_first_refusal(self):
        import work_pipeline as WP
        calls = []
        def fake(*a, **k):
            calls.append(1)
            return {"error": "spend guard refused (x): owner hold", "spend_refused": True}
        with mock.patch.object(WP, "vendor_call", fake), mock.patch.object(WP.time, "sleep"), \
                mock.patch("sys.stderr"):
            self.assertIsNone(WP.call("@cf/zai-org/glm-5.2", "s", "u"))
        self.assertEqual(len(calls), 1)

    def test_dual_family_review_reserves_and_refuses_under_hold(self):
        import dual_family_review as D
        self.hold()
        with mock.patch.object(D, "_post", side_effect=AssertionError("network")):
            with self.assertRaises(D.QuotaPause):
                D.call_cf("@cf/zai-org/glm-5.2", [{"role": "user", "content": "x"}], "k")

    def test_broker_refuses_under_hold(self):
        import cf_batch_broker as B
        self.hold()
        with mock.patch.object(B, "_post", side_effect=AssertionError("network")), \
                mock.patch.object(B, "_finish") as fin, mock.patch.object(B, "_log"):
            B.queues["@cf/zai-org/glm-5.2"] = [{"payload": {"messages": []}, "t": 0}]
            try:
                self.assertTrue(B.flush_once("@cf/zai-org/glm-5.2"))
            finally:
                B.queues.clear()
        self.assertTrue(fin.call_args.kwargs["error"].startswith(G.REFUSED_TAG))

class StaleReadingIsAWarning(unittest.TestCase):
    """2026-11-07: the morning report printed a 2026-10-22 "ok" as current for two weeks."""
    NOW = G.datetime(2026, 11, 8, 11, 0, tzinfo=G.timezone.utc)
    OLD = {"date": "2026-10-22", "cap_usd": 150.0, "at": "2026-10-22T00:22:07+00:00", "neurons": 145,
           "usd": 0.0, "state": "ok"}
    FRESH = {"date": "2026-11-08", "cap_usd": 150.0, "at": "2026-11-08T10:50:00+00:00", "neurons": 0,
             "usd": 0.0, "state": "ok"}

    def test_old_date_is_stale_in_report_and_status(self):
        self.assertEqual(G.report_line(self.OLD, self.NOW),
                         "- **Workers AI spend reading is stale**: reading is for 2026-10-22, not today "
                         "(2026-11-08 UTC); last read 2026-10-22T00:22:07+00:00 said ok. "
                         "spend_guard.py gate-lanes has stopped recording")
        self.assertTrue(G.line(self.OLD, self.NOW).startswith("spend STALE (reading is for 2026-10-22"))
        self.assertNotIn("(ok)", G.report_line(self.OLD, self.NOW))

    def test_same_day_but_hours_old_is_stale(self):
        row = {**self.FRESH, "at": "2026-11-08T07:00:00+00:00"}
        self.assertIn("reading is 4 h old", G.report_line(row, self.NOW))

    def test_reading_just_before_utc_midnight_is_current(self):
        # 2026-11-13 7:00 PM ET report (00:00:08 UTC) called a 12-second-old reading stale.
        now = G.datetime(2026, 11, 14, 0, 0, 8, tzinfo=G.timezone.utc)
        row = {**self.FRESH, "date": "2026-11-13", "at": "2026-11-13T23:59:56+00:00"}
        self.assertEqual(G.stale_why(row, now), "")
        late = G.datetime(2026, 11, 14, 3, 0, 0, tzinfo=G.timezone.utc)
        self.assertIn("reading is for 2026-11-13, not today", G.stale_why(row, late))

    def test_fresh_ok_line_is_unchanged(self):
        self.assertEqual(G.report_line(self.FRESH, self.NOW),
                         "- Workers AI spend 2026-11-08 (UTC day): $0.00 of the $150 cap (ok)")
        self.assertEqual(G.line(self.FRESH, self.NOW), "spend 2026-11-08: $0.00 of $150 cap (ok)")

    def test_unknown_and_over_and_missing_are_warnings(self):
        unknown = {**self.FRESH, "state": "unknown", "error": "HTTP 502"}
        del unknown["usd"]
        self.assertEqual(G.report_line(unknown, self.NOW),
                         "- **Workers AI spend unknown** at 2026-11-08T10:50:00+00:00: HTTP 502")
        over = {**self.FRESH, "usd": 151.0, "state": "over"}
        self.assertEqual(G.report_line(over, self.NOW),
                         "- **Workers AI spend over cap** 2026-11-08 (UTC day): $151.00 of the $150 cap (over)")
        self.assertTrue(G.report_line(None, self.NOW).startswith("- **Workers AI spend: no reading**"))


class UsageReadRetries(unittest.TestCase):
    """2026-10-18: one GraphQL 502 refused a grade call and killed a 2 h
    beliefs grade. A failed read is retried; all attempts failing still refuses."""

    def test_transient_error_then_success(self):
        import spend_guard as G
        seq = iter([{"error": "HTTPError: HTTP Error 502: Bad Gateway"}, {"neurons": 5, "usd": 0.0}])
        with mock.patch.object(G, "_read_hour_usage_once", side_effect=lambda: next(seq)), \
                mock.patch("time.sleep") as sl:
            self.assertEqual(G.read_hour_usage(), {"neurons": 5, "usd": 0.0})
        self.assertEqual(sl.call_count, 1)

    def test_every_attempt_fails_still_unknown(self):
        import spend_guard as G
        err = {"error": "HTTPError: HTTP Error 502: Bad Gateway"}
        with mock.patch.object(G, "_read_usage_once", return_value=err) as r, mock.patch("time.sleep"):
            self.assertIn("error", G.read_usage())
        self.assertEqual(r.call_count, len(G.READ_RETRY_SLEEPS_S) + 1)

    def test_missing_token_is_not_retried(self):
        import spend_guard as G
        err = {"error": "no Cloudflare token in the environment"}
        with mock.patch.object(G, "_read_usage_once", return_value=err) as r, mock.patch("time.sleep") as sl:
            G.read_usage()
        self.assertEqual(r.call_count, 1)
        sl.assert_not_called()



class MonthlyCap(unittest.TestCase):
    """The shared monthly Workers AI neuron cap (15 Dec 2026) refuses every gate, named callers included."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.saved = (G.monthly_cap, G.CF_AI_OFF, G.CF_AI_ALLOW, G.HOLD)
        G.CF_AI_OFF, G.CF_AI_ALLOW, G.HOLD = d / "OFF", d / "ALLOW", d / "hold"
        self.calls = []

        def refuse(caller="", est_neurons=0, reserve=False):
            self.calls.append((caller, est_neurons, reserve))
            return False, "workers ai monthly cap refused (%s): over 200,000" % caller
        G.monthly_cap = refuse

    def tearDown(self):
        G.monthly_cap, G.CF_AI_OFF, G.CF_AI_ALLOW, G.HOLD = self.saved
        self.tmp.cleanup()

    def test_hold_reason_and_allow_refuse_over_the_monthly_cap(self):
        self.assertIn("monthly cap refused", G.hold_reason("cf_tts"))
        ok, why = G.allow("cf_tts")
        self.assertFalse(ok)
        self.assertIn("monthly cap refused", why)

    def test_owner_allow_star_does_not_lift_the_monthly_cap(self):
        G.CF_AI_OFF.write_text("off")
        G.CF_AI_ALLOW.write_text("*\tpermission granted\t2026-11-04\n")
        self.assertIn("monthly cap refused", G.hold_reason("cf_tts"))

    def test_gate_raises_spend_refused(self):
        with self.assertRaises(G.SpendRefused):
            G.gate("broker", 0.011)

    def test_reserve_passes_the_call_estimate_in_neurons(self):
        G.monthly_cap = lambda caller="", est_neurons=0, reserve=False: (
            self.calls.append((caller, est_neurons, reserve)) or (est_neurons < 500, "cap"))
        with mock.patch.object(G, "_status", return_value={"ok": True, "why": "", "day": 0, "hour": 0,
                                                           "cap": 150.0}):
            ok, _ = G.reserve("broker", 0.011)   # 1,000 neurons
            self.assertFalse(ok)
            ok, _ = G.reserve("broker", 0.0011)  # 100 neurons
            self.assertTrue(ok)
        self.assertIn(("broker", 1000.0, True), [(c, round(n, 3), r) for c, n, r in self.calls])

    def test_cap_module_unavailable_fails_closed(self):
        G.monthly_cap = REAL_MONTHLY_CAP
        with mock.patch.dict("sys.modules", {"workers_ai_cap": None}):
            ok, why = G.monthly_cap("x")
        self.assertFalse(ok)
        self.assertIn("unavailable", why)

if __name__ == "__main__":
    unittest.main()
