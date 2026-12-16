#!/usr/bin/env python3
"""Air-side Fathers Watch notifier + status viewer.

Runs every 15 min on the Air via launchd (com.saneapps.fathers-watch-notify):
fetches the Mini watch status.json, compares alert ids against local
notified state, and posts a macOS notification ONLY on new problems and
recoveries. Silent when green and unchanged.

  fathers_watch_notify.py           # notify pass (launchd)
  fathers_watch_notify.py --status  # print one-line + detail summary

A status.json older than STALE_MIN means the Mini watch is unloaded or stuck
and cannot say so itself; that becomes the alert watch:stale (2026-10-06:
the watch was unloaded 06:15-12:20 and this notifier stayed silent).

Until 2026-10-06 this file lived only on the Air, untracked; the repo copy
is the source now.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

MINI_STATUS = "SaneApps/clients/translations/outputs/fathers-watch/status.json"
STATE = Path.home() / ".local/state/fathers_watch_notified.json"
STALE_MIN = 30  # the Mini watch runs every 15 min


def stale_alert(status: dict, now: datetime | None = None) -> dict | None:
    """watch:stale when status.json was written more than STALE_MIN ago."""
    try:
        at = datetime.fromisoformat(str(status.get("checked_at")))
    except ValueError:
        return {"id": "watch:stale", "severity": "fail", "text": "Mini watch status.json has no checked_at"}
    age_min = int(((now or datetime.now(timezone.utc)) - at).total_seconds() // 60)
    if age_min <= STALE_MIN:
        return None
    return {"id": "watch:stale", "severity": "fail",
            "text": f"Mini fathers-watch last ran {age_min} min ago: it is unloaded or stuck, so nothing is being watched"}


def fetch_status() -> tuple[dict | None, str]:
    try:
        raw = subprocess.check_output(
            ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
             "mini", f"cat {MINI_STATUS}"],
            text=True, timeout=60)
        return json.loads(raw), ""
    except subprocess.TimeoutExpired:
        return None, "ssh to mini timed out"
    except subprocess.CalledProcessError as exc:
        return None, f"ssh failed rc={exc.returncode}"
    except (OSError, ValueError) as exc:
        return None, str(exc)


AGENT_ALERT = Path.home() / "SaneApps" / "infra" / "scripts" / "send-internal-report.sh"
ALERT_DIR = Path.home() / "SaneApps" / "outputs" / "agent-alerts"


def alert_key(title: str) -> str:
    """The agent-alert file name send-internal-report.sh gives a title, without .md: our
    SANE_REPORT_KEY, then its own pass (lowercase, digits dropped, runs of non-letters to '-', 60 chars)."""
    key = "fathers-watch-" + re.sub(r"[^a-z]+", "-", title.lower()).strip("-")[:40]
    return re.sub(r"[^a-z]+", "-", re.sub(r"[0-9]", "", key)).strip("-")[:60]


def close_alerts(titles: list[str], why: str, alert_dir: Path | None = None, mini: bool = True) -> list[str]:
    """Move the agent alerts these titles raised to done/, here and (as <host>-<key>.md) on the Mini.
    Until 16 Dec 2026 a recovery only raised one more alert ("Fathers recovered") and left every
    WARN and FAIL file open: 17 sat in the Mini inbox, 13 of them already green."""
    alert_dir = alert_dir or ALERT_DIR
    stamp = datetime.now().strftime("%-d %b %Y, %-I:%M %p")
    line = f"\n- Closed {stamp} by fathers_watch_notify.py: {why}\n"
    closed = []
    host = re.sub(r"-+$", "", re.sub(r"[^a-z0-9]+", "-", os.uname().nodename.split(".")[0].lower()))
    for key in dict.fromkeys(alert_key(t) for t in titles):
        f = alert_dir / f"{key}.md"
        if f.is_file():
            (alert_dir / "done").mkdir(exist_ok=True)
            with f.open("a", encoding="utf-8") as fh:
                fh.write(line)
            f.rename(alert_dir / "done" / f.name)
            closed.append(f.name)
        if mini and "mini" not in host:
            name = f"{host}-{key}.md"
            script = (f'cd ~/SaneApps/outputs/agent-alerts 2>/dev/null && [ -f "{name}" ] && mkdir -p done && '
                      f'printf %s {shlex.quote(line)} >> "{name}" && mv "{name}" done/ && echo moved')
            try:
                r = subprocess.run(["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", "mini", script],
                                   capture_output=True, text=True, timeout=60)
                if "moved" in r.stdout:
                    closed.append(f"mini:{name}")
            except (OSError, subprocess.SubprocessError):
                pass
    return closed


def notify(title: str, body: str, alert: bool = True) -> None:
    """Pop-up on this Mac, and the same text as an agent alert on the Mini (owner 2026-10-24:
    pop-ups are fine "IF you see them and act on them"). alert=False: pop-up only."""
    full = body
    body = body.replace('"', "'")[:400]
    subprocess.run(["osascript", "-e",
                    f'display notification "{body}" with title "{title}" '
                    'sound name "Blow"'],
                   capture_output=True, timeout=30)
    if alert and AGENT_ALERT.is_file():
        key = "fathers-watch-" + re.sub(r"[^a-z]+", "-", title.lower()).strip("-")[:40]
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(full + "\n\nRaised by fathers_watch_notify.py (Air pop-up).\n")
        try:
            env = {k: v for k, v in os.environ.items() if k != "SANE_REPORT_KIND"}
            env["SANE_REPORT_KEY"] = key
            subprocess.run(["/bin/bash", str(AGENT_ALERT), f"Air pop-up: {title}", fh.name],
                           capture_output=True, timeout=60, env=env)
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            os.unlink(fh.name)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"notified": {}, "link_down_notified": False}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def one_line(status: dict) -> str:
    alerts = status.get("alerts", []) or []
    if not alerts:
        return f"GREEN checked={status.get('checked_at', '?')}"
    return ("RED " if status.get("overall") == "fail" else "YELLOW ") + "; ".join(
        f"{a['id']}: {a['text'][:100]}" for a in alerts)


def main() -> int:
    status, err = fetch_status()
    if "--status" in sys.argv:  # a viewer: no pop-up, no agent alert, no state change
        # 16 Dec 2026: a --status run on the Mini (no 'mini' ssh alias there) raised a false
        # "Mini unreachable" agent alert through the notify path below.
        if status is None:
            print(f"link down: {err}")
            return 1
        stale = stale_alert(status)
        if stale:
            status["alerts"] = [stale] + list(status.get("alerts") or [])
            status["overall"] = "fail"
        print(one_line(status))
        for name, c in (status.get("checks") or {}).items():
            print(f"  {name:10s} {c.get('state', '?'):4s} {c.get('detail', '')[:110]}")
        return 0
    state = load_state()
    if status is None:
        if not state.get("link_down_notified"):
            notify("Fathers Watch: Mini unreachable",
                   f"Cannot fetch Mini watch status ({err}). Lanes may be fine; the link is down.")
            state["link_down_notified"] = True
            save_state(state)
        print(f"link down: {err}")
        return 0
    if state.get("link_down_notified"):
        notify("Fathers Watch: Mini reachable again",
               "Watch link recovered.", alert=False)
        close_alerts(["Fathers Watch: Mini unreachable"], "the watch link recovered")
        state["link_down_notified"] = False
    stale = stale_alert(status)
    if stale:
        status["alerts"] = [stale] + list(status.get("alerts") or [])
        status["overall"] = "fail"
    notified: dict = state.get("notified", {})
    current = {a["id"]: a for a in (status.get("alerts") or [])}
    now = datetime.now(timezone.utc)
    for aid, a in current.items():
        # One banner used to be the only word, so alerts sat open for days
        # (ship:pending 5 days, held review 3, 2026-10-14). An alert that stays
        # open is repeated: a fail every 12 h, a warn every 24 h. The emailed
        # daily report lists every open alert too.
        every_h = 12 if a.get("severity") == "fail" else 24
        last = notified.get(aid)
        try:
            due = last is None or (now - datetime.fromisoformat(last)).total_seconds() >= every_h * 3600
        except ValueError:
            due = True
        if due:
            sev = "FAIL" if a.get("severity") == "fail" else "WARN"
            again = "" if last is None else f" (still open since {a.get('first_seen', '?')[:16].replace('T', ' ')} UTC)"
            notify(f"Fathers {sev}: {aid}", a.get("text", aid) + again)
            notified[aid] = now.isoformat()
    for aid in [k for k in notified if k not in current]:
        # Pop-up only: the open WARN/FAIL alert is closed instead of a new "recovered" alert being raised.
        notify("Fathers recovered", f"{aid} is green again.", alert=False)
        close_alerts([f"Fathers FAIL: {aid}", f"Fathers WARN: {aid}"], f"{aid} is green again")
        del notified[aid]
    state["notified"] = notified
    save_state(state)
    print(one_line(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
