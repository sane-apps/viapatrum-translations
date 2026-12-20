#!/usr/bin/env python3
"""Model calls billed to subscription plans, not Workers AI credit (owner 2026-10-19:
"automate that ... make them self aware of usage limits in their various plans").

Plans called through their own CLIs so no per-token bill is involved:
  muse     Muse, through the Muse queue runner (scripts/muse_client.py). Model id "muse".
  claude   Claude Code headless (`claude -p`), no tools, no session. Model ids
           claude-sonnet-5-5, claude-haiku-5-5, claude-opus-5-5.
  codex    Codex CLI default model, ChatGPT plan login only. For plans-free recertification
           set PLANS_FREE_CHECKERS=claude-sonnet-5-5,codex (no paid fallback).
  grok     Grok Build headless (`grok --prompt-file`), no tools, the X subscription login:
           XAI_API_KEY is removed from its environment (per-use billing). Model ids
           grok-4.7 (low effort; replaces the refused build-fast since 12 Dec), grok-4.7-low-fast.
  agy      Antigravity CLI headless (`agy -p`), the owner's Google sign-in (added 2026-10-24;
           Gemini CLI's Google login ended 18 Jun 2026). Model ids "agy/<model>" from
           `agy models`: only names currently listed in AGY_MODELS are routable
           (the Claude 4.6 ids left `agy models` on 19 Nov 2026 and were removed). Paid AI-credit overages are
           off in the owner's account settings (confirmed 2026-10-24); agy drops unknown
           settings keys, so this is not checked from a file. `agy models` on 2026-11-11 also
           lists gemini-4-argon-{low,medium,high}, claude-sonnet-5-5-* and claude-opus-5-5-*.
  cursor   Cursor CLI headless (`cursor-agent -p --mode ask`), the owner's Cursor login (added
           2026-11-11, owner: "cursor also available"). Model ids "cursor/<model>". Only models
           the plan includes: on 2026-11-11 it refused GPT-5.5 and Claude Sonnet 5.5 ("not
           included in your weekly usage. Buy credits or switch to a Grok model") and answered on
           composer-2.5. Its Grok models draw on the X plan pool, so they stay out.

llm_bakeoff.vendor_call routes these ids here, so every work_pipeline call (draft,
check, repair, referee, readers) can run on the plans with no other change.

Limits are handled, not fought:
- When a plan says its usage window is spent, the reset time it names is recorded in
  outputs/plan-limits/state.json and every process waits for it, then carries on.
  Nothing is marked failed and no retry is spent. Muse: "Subscription quota exhausted.
  Your usage window resets at <ISO>". Claude: "You've hit your weekly limit · resets
  Oct 12 at 9pm (America/New_York)".
- Each plan keeps a soft budget per hour and per rolling day (PLAN_<PLAN>_CALLS_PER_HOUR /
  _PER_DAY; Claude 60 / 500, Muse 120 / 600, Grok 30 / 200), because the owner's own Claude
  Code, Muse Spark and Cursor use share these limits (Grok's pool is shared with Cursor).
  At most 3 Claude, 4 Muse and 2 Grok calls run at once across every lane. Cursor: 20 / 200,
  2 at once.
- A call waits at most PLAN_MAX_WAIT_S (default 6 h) for a window; past that it returns
  an error with "plan paused" in it and the caller decides.

Use chat_any([preferred, *approved_alternates], messages) for interchangeable text.
The supplied list is the job's permission and capability boundary. For example,
a job approved for Antigravity Gemini, Antigravity Sonnet and native Claude may
move between those three, using a separate quota for each. Pass independent_of
for judging work. Named chat calls never change family. Use direct=True to pin
the exact plan and settings. No metered key is part of automatic routing.

A second door is the same model on another subscription. Prefer it when the
primary is blocked, busy or low. PLAN_SPILL=0 disables substitution. Low
capacity is a preference, not a quota hold. If it is the only included option
we can still use it up to the configured limit. A refusal always stops the job.

Meters: a plan that can report its real usage writes ~/.sane/plan-usage/<plan>.json
({"at": epoch, "windows": {"five_hour": {"used_percentage": 42, "resets_at": epoch}, ...}}). Claude's comes
from the Claude Code status line (infra/SaneProcess/scripts/plan_usage_statusline.py), so it counts the
owner's own sessions too. Muse's comes from `muse usage --json` and Antigravity's from `agy usage --json`
(both found 2026-11-11; neither runs a model turn), read at most every PLAN_METER_REFRESH_S (10 min) by
whichever process calls next; Antigravity has one meter per model group (agy-gemini, agy-claude, agy-gpt-oss,
agy-argon). On Linux, Grok and Cursor support usage --json on the shared agent-host
binary. Read each CLI separately when its terminal panel is missing. A fresh plan
meter takes precedence over estimated hourly and daily call counts. If the meter
is missing or stale, keep the call-count fallback and provider pauses.

  python3 scripts/plan_calls.py status          # pauses + budget, one JSON line
  python3 scripts/plan_calls.py table           # the same in plain English, with meters and second doors
  python3 scripts/plan_calls.py route <model>   # which door would answer now
  python3 scripts/plan_calls.py meters          # read every plan's meter now
  python3 scripts/plan_calls.py pick <model> <model> ...   # the given lanes, most room first

Use available subscription capacity immediately. At exhaustion, try another included
route before waiting for the provider reset. Keep explicit pauses and safety checks.
  python3 scripts/plan_calls.py smoke [model]   # one tiny call per plan
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("PLAN_STATE", ROOT / "outputs" / "plan-limits" / "state.json"))
SLOTS = Path(os.environ.get("PLAN_SLOTS", "/tmp/plan-claude-slots"))
_HEADLESS = Path.home() / ".local/bin/claude-headless"  # wrapper with a long-lived login, where a machine has one
CLAUDE = os.environ.get("CLAUDE_BIN", str(_HEADLESS if _HEADLESS.exists() else Path.home() / ".local/bin/claude"))
NO_TOOLS = ["Bash", "Edit", "Write", "Read", "Glob", "Grep", "WebFetch", "WebSearch", "Agent", "NotebookEdit"]
CLAUDE_MODELS = {"claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"}
MUSE_MODEL = "muse"
# Named Muse models (`muse exec --list-models`, 20 Nov 2026; the owner upgraded the Muse plan on 19 Nov 2026 so that
# Wonder Full, Meta's strongest, is served). "muse" alone is the runner queue, which names no model and so runs the
# program's default (Spark 1.3) at PLAN_MUSE_EFFORT. A named model is "muse/<id>" or "muse/<id>@<effort>" and goes
# through muse_exec.py (same plan, same budgets, same topic screen). Until 20 Nov the router had no way to name one.
MUSE_PREFIX = "muse/"
MUSE_MODELS = {"muse-wonder-full-1.0", "muse-wonder-1.0", "muse-spark-1.3", "muse-ember-1.0", "muse-ember-1.1"}
MUSE_EFFORTS = {"minimal", "low", "medium", "high", "xhigh", "max"}
MUSE_NAMED_EFFORT = os.environ.get("PLAN_MUSE_NAMED_EFFORT", "high")   # Meta's own default for the Muse program
# Grok on the owner's X subscription login, never XAI_API_KEY (per-use billing; owner
# 2026-10-19). build-fast at low effort: 62 s a section and the best recall in the checker
# bench (outputs/checker-bench-20261019: 4 real catches no other checker made).
# 2026-12-12: grok-4.7-build-fast is refused on the cursor.com login ("Cannot use this model"; 243 failed
# calls since the 9 Dec provider switch). grok-4.7-low-fast is the stopgap for every live Grok role until
# the grok-4.7 bench decides. build-fast stays a known id so old ledger rows and trusted passes still read.
GROK_MODELS = {"grok-4.7-build-fast", "grok-4.7-low-fast", "grok-4.7"}
# Bench 12 Dec (outputs/checker-bench-20261111/run-grok47-20261212.log): prod14 real errors caught grok-4.7 11/12
# answered vs low-fast 7/12; legacy14 tied (2/2 known-bad, 1/2 clean flagged each). grok-4.7 is the lane model.
GROK_LANE_MODEL = "grok-4.7"
GROK = os.environ.get("GROK_BIN", str(Path.home() / ".grok/bin/grok"))
GROK_EFFORT = os.environ.get("PLAN_GROK_EFFORT", "low")
# Tools: an allowlist, not a deny list. Since agent-host 2.0.x the built-in tools are Shell, Execute,
# StrReplace, Write, Read, Glob, ... and on the cursor.com route --disallowed-tools with the old names
# removes nothing (12 Dec canary test: the lane read a file in its folder). --tools with one harmless
# tool leaves only that tool (canary test: "CANNOT"). An empty --tools keeps every tool, so never pass "".
GROK_TOOL_ALLOW = "AskQuestion"
# Grok loads project files (AGENTS.md and the like) from its cwd, so it runs in a private,
# empty, owner-only folder: a shared /tmp path could be pre-seeded with instructions.
GROK_CWD = Path(os.environ.get("PLAN_GROK_CWD") or Path.home() / ".cache" / "plan-grok-empty")
# Soft budgets per plan: the owner's own Claude Code and Muse Spark sessions share these
# plans' limits, so the lanes take a bounded slice, per hour and per rolling day.
BUDGETS = {
    "claude": (int(os.environ.get("PLAN_CLAUDE_CALLS_PER_HOUR", "50")),
               int(os.environ.get("PLAN_CLAUDE_CALLS_PER_DAY", "600"))),
    "muse": (int(os.environ.get("PLAN_MUSE_CALLS_PER_HOUR", "120")),
             int(os.environ.get("PLAN_MUSE_CALLS_PER_DAY", "600"))),
    # One weekly X-plan pool is shared with the owner's Cursor use: take a small slice.
    "grok": (int(os.environ.get("PLAN_GROK_CALLS_PER_HOUR", "30")),
             int(os.environ.get("PLAN_GROK_CALLS_PER_DAY", "200"))),
}
GROK_CONCURRENT = int(os.environ.get("PLAN_GROK_MAX_CONCURRENT", "2"))
# Antigravity: the plan quota refreshes every 5 h (weekly cap); limits are not published.
AGY = os.environ.get("AGY_BIN", str(Path.home() / ".local/bin/agy") if sys.platform.startswith("linux") else "/opt/homebrew/bin/agy")
AGY_PREFIX = "agy/"
AGY_MODELS = {# Dropped from agy: claude-*-4-6 (19 Nov 2026); gemini-3.8-flash-*, gemini-4-argon-*,
              # gpt-oss-120b-medium (model-watch 2 Dec 2026).
              # 12 Dec 2026 (owner go): Dec 9 agy Claude/GPT block lifted; live `agy usage --json` proves
              # `Claude and GPT models` (3p-weekly/3p-5h) is metered independently of Gemini Models (agy-claude vs agy-gemini).
              # 18 Dec 2026 (owner): never Carbon. Neon medium default; Neon high only if needed.
              "gemini-4-neon-low", "gemini-4-neon-medium", "gemini-4-neon-high", "gemini-4-neon-xhigh",
              "gemini-4-hydrogen-low", "gemini-4-hydrogen-medium", "gemini-4-hydrogen-high",
              "gemini-4-hydrogen-xhigh",
              "claude-opus-5-5-low", "claude-opus-5-5-medium", "claude-opus-5-5-high",
              "claude-sonnet-5-5-low", "claude-sonnet-5-5-medium", "claude-sonnet-5-5-high"}
AGY_CONCURRENT = int(os.environ.get("PLAN_AGY_MAX_CONCURRENT", "3"))
BANNED_MODEL = re.compile(r"gemini-4-carbon", re.I)
BANNED_WHY = ("Owner 18 Dec 2026: never use Gemini Carbon. Use agy/gemini-4-neon-medium by default and "
              "agy/gemini-4-neon-high only when a job needs it.")
AGY_PROMPT_MAX = int(os.environ.get("PLAN_AGY_PROMPT_MAX", "180000"))   # bytes; agy silently cuts at about 192,000 (19 Nov 2026)

# Gemini API key (paid tier on Google Developer Program credits, hard cap $45 a month in AI Studio; SaneProcess
# docs/GOOGLE_DRIVE_BACKUP.md). Owner, 19 Nov 2026: "default to the sub and not rely on the key until we hit limits".
# Only explicitly naming the key authorizes a guarded key call. Try the subscription
# first unless direct=True requests the exact API. Included calls never spill onto it.
GEMKEY_PREFIX = "gemini-api/"
GEMKEY_MODELS = {"gemini-3.8-flash"}
GEMKEY_SUB = {"gemini-api/gemini-3.8-flash": "agy/gemini-4-neon-medium"}
GEMKEY_ACCOUNT = "gemini:owner"
GEMKEY_ON = os.environ.get("PLAN_GEMKEY", "1") != "0"
GEMKEY_CONCURRENT = int(os.environ.get("PLAN_GEMKEY_MAX_CONCURRENT", "4"))
GEMKEY_BATCH = int(os.environ.get("PLAN_GEMKEY_BATCH", "50"))
GEMKEY_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
BUDGETS["gemkey"] = (int(os.environ.get("PLAN_GEMKEY_CALLS_PER_HOUR", "50")), GEMKEY_BATCH)

# Beelink SER8 (sane-local) local AMD 780M Vulkan GPU models ($0, 100% private, works from plain ssh).
# Measured 6-7 Dec 2026 (outputs/model-watch/sane-local-bench-2026-12-06.json, sane-local-coder-trial-2026-12-07.md):
#   qwen3-embedding:0.6b PASS (margin +0.398), qwen3-vl:8b PASS (3/3), gemma4:26b PASS (4/4, 33.6 tok/s),
#   inkling-2-mini:latest PASS (3/3 x 3 runs, ~15 tok/s — replaced qwen3-coder:30b which failed SemVer 2/3 runs; do not pull qwen3.8:27b).
LOCAL_PREFIX = "local/"
LOCAL_MODELS = {"gemma4:26b", "qwen3-vl:8b", "inkling-2-mini:latest"}
LOCAL_EMBED_MODEL = "qwen3-embedding:0.6b"
LOCAL_BLOCKLIST_PATH = Path.home() / "SaneApps" / "infra" / "SaneProcess" / "scripts" / "linux" / "sane_local_blocked_models.json"
LOCAL_BLOCKED_FALLBACK = {
    "qwen3.8:27b": "Deadlocks AMD 780M amdgpu driver in kernel D-state (drm_suballoc_new after BO_VA -12 ENOMEM); unkillable without reboot."
}


def local_blocked_reason(model: str, path: Path = LOCAL_BLOCKLIST_PATH) -> str:
    tag = (model or "").strip().lower()
    for prefix in ("local/", "ollama/"):
        if tag.startswith(prefix):
            tag = tag[len(prefix):]
    tag = tag.split("@", 1)[0]
    blocked = dict(LOCAL_BLOCKED_FALLBACK)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for k, meta in (data.get("blocked_models") or {}).items():
            blocked[k.strip().lower()] = (meta.get("reason") if isinstance(meta, dict) else str(meta)) or "blocked on sane-local GPU"
    except (OSError, ValueError):
        pass
    return blocked.get(tag, "")
LOCAL_CONCURRENT = int(os.environ.get("PLAN_LOCAL_MAX_CONCURRENT", "1"))
# Order: direct cable, home network, then the box's Tailscale address. The third is needed (6 Dec 2026): a Python
# started from a Mini agent session or a scheduled job gets "No route to host" on the first two (macOS blocks its
# local-network access; curl and plain ssh are not blocked), while the Tailscale address answers.
LOCAL_DEFAULT_URLS = ("http://10.77.0.2:11434", "http://sane-local.local:11434", "http://100.125.21.57:11434")
BUDGETS["local"] = (
    int(os.environ.get("PLAN_LOCAL_CALLS_PER_HOUR", "360")),
    int(os.environ.get("PLAN_LOCAL_CALLS_PER_DAY", "5000")),
)
# Headless agy still runs shell commands and fetches URLs (tested 2026-10-24), so every lane call denies every tool
# for that session only (`--settings`, never saved) and runs from an empty owner-only folder.
# 18 Nov 2026: lane calls used to run under a second HOME with its own sign-in. That sign-in broke (a 14-byte token
# file) and every call fell back to "interactive OAuth", opening Google sign-in tabs in the owner's Brave (13 piled
# up). Now lane calls use the owner's own agy sign-in (his keychain), which he keeps signed in, so there is no second
# sign-in to break. His keychain is reachable only from the Mini desktop session: run agy jobs under gui-run.sh.
AGY_HOME = Path(os.environ.get("PLAN_AGY_HOME") or Path.home() / ".cache" / "agy-lane-home")  # work folder + start lock
AGY_CWD = AGY_HOME / "work"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# The sandbox may not start `open` or `osascript`, so a lane call can never put a browser window in front of the owner.
# 21 Nov 2026: agy loads ~/.gemini/GEMINI.md (a link to our 14 KB agent rulebook, for people using agy by hand) into
# every call as rules it "MUST ALWAYS FOLLOW", ahead of the job's own prompt: about 3,800 extra tokens a call, and
# "Speak in plain English. Keep it short" on checker and judge work. The sandbox may not read the global rule files,
# so lane calls carry only the job's prompt (tested: the model quotes the rulebook without this, answers NO with it).
AGY_RULE_FILES = [Path.home() / ".gemini" / n for n in ("GEMINI.md", "AGENTS.md")] + \
    [Path.home() / ".gemini" / "config" / n for n in ("GEMINI.md", "AGENTS.md", "mcp_config.json")]


def _rule_paths() -> list[str]:
    out = []
    for f in AGY_RULE_FILES:
        out.append(str(f))
        if f.is_symlink() or f.exists():
            out.append(str(f.resolve()))
    return sorted(set(out))


AGY_SANDBOX = ('(version 1)(allow default)(deny process-exec (literal "/usr/bin/open"))'
               '(deny process-exec (literal "/usr/bin/osascript"))'
               '(deny file-read* ' + " ".join(f'(literal "{x}")' for x in _rule_paths()) + ')')
AGY_DENY_ALL = {"command(*)", "read_file(*)", "write_file(*)", "mcp(*)", "read_url(*)", "execute_url(*)"}
AGY_SETTINGS = json.dumps({"permissions": {"deny": sorted(AGY_DENY_ALL)}})
# Starts are spaced out so two calls never renew the sign-in and save it at the same moment. agy renews at start-up.
AGY_START_GAP_S = float(os.environ.get("PLAN_AGY_START_GAP_S", "6"))


def agy_wait_turn() -> None:
    """Space agy starts across every process on this Mac by at least AGY_START_GAP_S (a lock file and its time)."""
    if AGY_START_GAP_S <= 0:
        return
    import fcntl
    AGY_HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = AGY_HOME / ".last-start"
    with open(AGY_HOME / ".start.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            since = time.time() - stamp.stat().st_mtime
        except OSError:
            since = AGY_START_GAP_S
        if 0 <= since < AGY_START_GAP_S:
            time.sleep(AGY_START_GAP_S - since)
        stamp.touch()
        fcntl.flock(lk, fcntl.LOCK_UN)
def agy_cmd(args: list[str]) -> list[str] | None:
    """Every agy start goes through here: in the no-browser sandbox, every tool denied; None when sandbox-exec is
    missing (no call)."""
    if sys.platform.startswith("linux"):  # sane-local: no sandbox-exec; every agy tool is still denied by --settings
        return [AGY, "--settings", AGY_SETTINGS] + list(args)
    if not os.access(SANDBOX_EXEC, os.X_OK):
        return None
    return [SANDBOX_EXEC, "-p", AGY_SANDBOX, AGY, "--settings", AGY_SETTINGS] + list(args)


def agy_env() -> dict:
    env = {k: os.environ[k] for k in ("PATH", "USER", "LOGNAME", "LANG", "TMPDIR", "SHELL") if k in os.environ}
    env["HOME"] = str(Path.home())  # the owner's own sign-in
    return env
BUDGETS["agy"] = (int(os.environ.get("PLAN_AGY_CALLS_PER_HOUR", "60")),
                  int(os.environ.get("PLAN_AGY_CALLS_PER_DAY", "600")))
# Cursor: the weekly allowance is not published, and the owner's own Cursor work shares it, so a
# small slice. No paid credits: a model the plan does not include is refused, never bought.
CURSOR = os.environ.get("CURSOR_BIN", str(Path.home() / ".local/bin/cursor-agent"))
CURSOR_PREFIX = "cursor/"
CURSOR_MODELS = {"composer-2.5"}
CURSOR_CONCURRENT = int(os.environ.get("PLAN_CURSOR_MAX_CONCURRENT", "2"))
BUDGETS["cursor"] = (int(os.environ.get("PLAN_CURSOR_CALLS_PER_HOUR", "20")),
                     int(os.environ.get("PLAN_CURSOR_CALLS_PER_DAY", "200")))
# Lane folder, tested 2026-11-11: a workspace under HOME made Cursor load ~/AGENTS.md from a parent
# folder, so it lives in the per-user temp folder. Ask mode refused shell and file writes but still
# read any file by path, and its WebFetch tool exists; the project .cursor/cli.json below denies
# reads, writes, shell, MCP and fetches ("Permission denied" / "User Rejected" in the same test).
CURSOR_DIR = Path(os.environ.get("PLAN_CURSOR_DIR") or Path((os.confstr(65537) if sys.platform == "darwin" else "") or "/var/tmp") / "plan-cursor-lane")  # 65537: DARWIN_USER_TEMP_DIR
CURSOR_DENY_ALL = ["Read(**)", "Write(**)", "Shell(*)", "Mcp(*:*)", "WebFetch(*)"]
CODEX = os.environ.get("CODEX_BIN", str(Path.home() / ".npm-global/bin/codex"))
BUDGETS["codex"] = (int(os.environ.get("PLAN_CODEX_CALLS_PER_HOUR", "15")),
                    int(os.environ.get("PLAN_CODEX_CALLS_PER_DAY", "100")))
PLANS = ("muse", "claude", "grok", "agy", "cursor", "codex")
CLAUDE_CONCURRENT = int(os.environ.get("PLAN_CLAUDE_MAX_CONCURRENT", "3"))
# Muse jobs in flight across every lane; the runner itself works MUSE_WORKERS (2) at once,
# so this keeps its queue short and each call's wait bounded.
MUSE_CONCURRENT = int(os.environ.get("PLAN_MUSE_MAX_CONCURRENT", "8"))
MAX_WAIT_S = float(os.environ.get("PLAN_MAX_WAIT_S", str(6 * 3600)))
MUSE_EFFORT = os.environ.get("PLAN_MUSE_EFFORT", "medium")
CALL_TIMEOUT_S = int(os.environ.get("PLAN_CALL_TIMEOUT_S", "900"))
DEFAULT_PAUSE_S = 3600  # a limit message whose reset time cannot be read
PAUSED = "plan paused"

# ---- Provider safety (owner, 18 Nov 2026). Two lessons:
#  5 Nov 2026: the owner's Muse CLI account was restricted for "repeated policy violations" after one input (a
#   SARS-CoV-2 paper) came back blank 11 times and was resent. 12 Nov 2026: Gemini refused (prohibited_content) a
#   sermon where Job's children are killed (provider guard gemini:owner account-922).
#  1. SCREEN: inputs that look like a topic a provider has refused never go to that provider's lanes; the call fails
#     locally ("...; refusing") so the caller routes it to another family. Topic lists: provider_guard similarity.py.
#  2. QUARANTINE: an input a provider refused or answered with nothing is never sent to that provider again, and an
#     alert asks for the cause (read the input, name the trigger, add it to the topic lists with a test).
SCREEN_RISK = {"harm_to_children": ("agy/gemini", "gemini-api/", "muse"), "biomedical": ("muse",)}
REFUSAL = re.compile(r"prohibited[_ ]content|PROHIBITED_CONTENT|blocked by (?:the )?(?:safety|content)|safety (?:filter|block|system)"
                     r"|content (?:filter|policy)|usage polic(?:y|ies)|violat(?:es|ion of) (?:our|the) (?:policy|policies|terms)"
                     r"|finish_?reason\W+SAFETY|\bRECITATION\b", re.I)


def _family(model: str) -> str:
    # The key and agy Gemini share Google's filter: an input one refused is quarantined for both.
    return "agy/gemini" if model.startswith(("agy/gemini", GEMKEY_PREFIX)) else plan_of(model) or model


def _input_hash(system: str, user: str) -> str:
    import hashlib
    return hashlib.sha256((system or "").encode() + b"\x00" + (user or "").encode()).hexdigest()


def _quarantine_path() -> Path:
    return STATE.with_name("state-quarantine.json")  # beside state.json; the tests' fresh() clears state*


def _quarantined(family: str, h: str) -> dict | None:
    try:
        return json.loads(_quarantine_path().read_text()).get(f"{family}:{h}")
    except (OSError, ValueError):
        return None


def _quarantine(family: str, h: str, model: str, why: str, user: str) -> None:
    path = _quarantine_path()
    with open(str(path) + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            q = json.loads(path.read_text())
        except (OSError, ValueError):
            q = {}
        q[f"{family}:{h}"] = {"model": model, "why": why[:300], "at": _now().isoformat(), "words": len(user.split()),
                              "start": user[:160]}
        path.write_text(json.dumps(q, indent=1, ensure_ascii=False))
    if os.environ.get("PLAN_ALERTS", "1") == "1" and "PLAN_STATE" not in os.environ:
        alerts = Path.home() / "SaneApps/outputs/agent-alerts"
        try:
            (alerts / f"provider-refusal-{family.replace('/', '-')}-{h[:12]}.md").write_text(
                f"# {model} refused or blanked one input (quarantined for {family})\n\n{_now().isoformat()}\n\n"
                f"- What came back: {why[:300]}\n- Input fingerprint {h[:16]}, {len(user.split())} words, starting: {user[:160]!r}\n"
                "- It will not be sent to this provider again (plan_calls quarantine, outputs/plan-limits/state-quarantine.json).\n\n"
                "**To do (owner, 18 Nov 2026: find out why, so we are not blocked):** read the input locally (do not resend it), "
                "name the likely trigger, and add it to the provider guard's topic screen "
                "(SaneProcess scripts/provider_guard/similarity.py) and SCREEN_RISK in plan_calls.py, with a test.\n")
        except OSError:
            pass


def _screen(model: str, system: str, user: str) -> str | None:
    """Why this input must not go to this model's lane, or None."""
    fam = _family(model)
    h = _input_hash(system, user)
    q = _quarantined(fam, h)
    if not q and _family_id(model) == "claude":
        # Historical quarantines used "agy" for Antigravity Claude. A new
        # subscription cannot circumvent the same model's earlier refusal.
        q = _quarantined("agy" if fam == "claude" else "claude", h)
    if q:
        return f"this input was refused or blanked by {fam} on {q.get('at', '?')[:10]} ({q.get('why', '')[:80]}); never resent"
    risky = [t for t, fams in SCREEN_RISK.items() if fam in fams]
    if not risky:
        return None
    try:
        sys.path.insert(0, str(Path.home() / "SaneApps/infra/SaneProcess/scripts"))
        from provider_guard.similarity import topic_check
    except Exception:  # noqa: BLE001  without the screen, fail closed for the risky lanes
        return "the provider guard topic screen could not be loaded"
    tags = [t for t in topic_check(((system or "") + "\n" + (user or "")).encode()) if t in risky]
    return f"input looks like {', '.join(tags)} content, which {fam} has refused before; send it to another family" if tags else None


# The same model on another plan. Own subscription first; see "Second doors" at the top.
# 12 Dec 2026 (owner go): Dec 9 block lifted. agy Claude/GPT (`agy-claude`) is an independent weekly/5h pool
# separate from Gemini (`agy-gemini`), bounded by PLAN_HOLD_PCT.
DOORS = {"claude-opus-5-5": ("agy/claude-opus-5-5-medium",),
         "claude-sonnet-5-5": ("agy/claude-sonnet-5-5-medium",)}
for _lvl in ("low", "medium", "high"):
    DOORS[f"agy/claude-opus-5-5-{_lvl}"] = ("claude-opus-5-5",)
    DOORS[f"agy/claude-sonnet-5-5-{_lvl}"] = ("claude-sonnet-5-5",)
SPILL = os.environ.get("PLAN_SPILL", "1") != "0"
SPILL_AFTER_S = float(os.environ.get("PLAN_SPILL_AFTER_S", "300"))
METER_DIR = Path(os.environ.get("PLAN_METER_DIR") or Path.home() / ".sane" / "plan-usage")
TIGHT_PCT = float(os.environ.get("PLAN_TIGHT_PCT", "100"))
LOW_PCT = float(os.environ.get("PLAN_LOW_PCT", "80"))  # preference only, not a hard hold
AGY_NAMES = {"agy-gemini": "gemini", "agy-claude": "claude", "agy-gpt-oss": "claude"}
AGY_REFRESH_S = float(os.environ.get("PLAN_AGY_REFRESH_S", "120"))


def _epoch(value) -> float:
    if isinstance(value, str) and "T" in value:
        value = datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    if isinstance(value, bool):
        raise ValueError("boolean timestamp")
    epoch = float(value or 0)
    if not 0 <= epoch <= 253402300799:
        raise ValueError("invalid timestamp")
    return epoch


def _reading(key: str, now: datetime) -> tuple[dict, str]:
    """Newest valid per-pool reading. Stale full windows still protect real quota holds."""
    paths = [METER_DIR / f"{key}.json"]
    if key in AGY_NAMES:
        paths.append(METER_DIR.parent / "route" / "agy-usage.json")
    latest, stamps, health = {}, {}, "missing"
    for path in paths:
        try:
            raw = json.loads(path.read_text())
            if path == paths[0]:
                windows = raw["windows"]
            else:
                windows = raw.get("pools", {}).get(AGY_NAMES[key])
                if not windows:
                    continue
            at = _epoch(windows.get("_at", raw.get("at")))
            if at > now.timestamp():
                raise ValueError("future reading")
            out = {}
            for name, w in windows.items():
                if name == "_at":
                    continue
                pct, reset = float(w["used_percentage"]), _epoch(w.get("resets_at"))
                if isinstance(w["used_percentage"], bool) or not 0 <= pct <= 100:
                    raise ValueError("invalid usage")
                if not reset or reset > now.timestamp():
                    out[name] = {"used_percentage": pct, "resets_at": reset}
            if not out:
                if not latest:
                    health = "expired"
                continue
            # Newer weekly data must not erase a live five-hour hold omitted
            # from a partial response. On ties prefer the stricter reading.
            for window, data in out.items():
                if (window not in stamps or at > stamps[window] or
                        (at == stamps[window] and data["used_percentage"] > latest[window]["used_percentage"])):
                    latest[window], stamps[window] = data, at
        except FileNotFoundError:
            continue
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            if not latest:
                health = "invalid"
    if latest:
        at = latest["_at"] = min(stamps.values())
        health = "fresh" if 0 < at and now.timestamp() - at <= METER_FRESH_S else "stale"
    return latest, health


def meter(plan: str, now: datetime | None = None) -> dict:
    return _reading(plan, now or _now())[0]


WINDOW_S = {"five_hour": 5 * 3600.0, "seven_day": 7 * 86400.0}
SPARE_MARGIN = float(os.environ.get("PLAN_SPARE_MARGIN", "15"))       # points under an even pace
SPARE_MAX_USED = float(os.environ.get("PLAN_SPARE_MAX_USED", "60"))
SPARE_DAY_FACTOR = float(os.environ.get("PLAN_SPARE_DAY_FACTOR", "1.5"))
METER_FRESH_S = 6 * 3600.0


def spare(plan: str, now: datetime | None = None) -> bool:
    """True when a fresh meter shows every known window of the plan well under an even pace: used at least
    PLAN_SPARE_MARGIN points below the share of the window that has passed, and under PLAN_SPARE_MAX_USED.
    Then the plan would end its window with usage left over, so background work may take more (budgets())."""
    now = now or _now()
    m = meter(plan, now)
    if not m or "_at" not in m or not 0 <= now.timestamp() - m["_at"] <= METER_FRESH_S:
        return False
    known = [(k, w) for k, w in m.items() if k in WINDOW_S and w["resets_at"]]
    if not known:
        return False
    for k, w in known:
        passed = 100.0 * (1 - (w["resets_at"] - now.timestamp()) / WINDOW_S[k])
        if w["used_percentage"] >= SPARE_MAX_USED or w["used_percentage"] > passed - SPARE_MARGIN:
            return False
    return True


def meter_keys(name: str) -> list[str]:
    """Meter files that govern a model (or a plan name). Antigravity meters are per model group, and Gemini 4
    Argon has a weekly limit of its own on top of the Gemini group's."""
    plan = plan_of(name)
    if plan == "agy":
        key = (pause_key(name) or "agy").replace("/", "-")
        return ["agy-argon", key] if "argon" in name else [key]
    if (plan or name) in ("grok", "cursor") and shared_agent_host():
        return ["grok", "cursor"]
    return [plan or name]


def tight(name: str, now: datetime | None = None) -> bool:
    """True when a live meter window that governs this model (or plan) is at or over PLAN_TIGHT_PCT."""
    return any(w["used_percentage"] >= TIGHT_PCT for key in meter_keys(name)
               for k, w in meter(key, now).items() if k != "_at")


HOLD = os.environ.get("PLAN_HOLD", "1") != "0"
HOLD_PCT = float(os.environ.get("PLAN_HOLD_PCT", "100"))
HOLD_RECHECK_S = 1800.0   # a nearly full window that names no reset time is read again after this long
HOLD_MAX_WAIT_S = float(os.environ.get("PLAN_HOLD_MAX_WAIT_S", "300"))  # never sleep hours on a moving meter hold


def hold_until(name: str, now: datetime | None = None) -> datetime | None:
    """Latest reset of a full window or an explicit background reservation."""
    if not HOLD:
        return None
    now = now or _now()
    resets = []
    for key in meter_keys(name):
        for k, w in meter(key, now).items():
            if k == "_at":
                continue
            if w["used_percentage"] >= HOLD_PCT:
                resets.append(w["resets_at"] or now.timestamp() + HOLD_RECHECK_S)
    if os.environ.get("PLAN_RESPECT_BG_HOLD") == "1" and "agy-gemini" in meter_keys(name):
        bg_path = Path(os.environ.get("PLAN_AGY_GEMINI_BG_HOLD_FILE") or (Path.home() / ".sane" / "agy-gemini-bg-hold.json"))
        try:
            bg = json.loads(bg_path.read_text(encoding="utf-8"))
            until = float(bg.get("until") or 0)
            if until > now.timestamp():
                resets.append(until)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return datetime.fromtimestamp(max(resets), timezone.utc) if resets else None


def blocked_until(model: str, now: datetime | None = None) -> datetime | None:
    """The later of the plan's own "limit reached" pause and the meter hold."""
    now = now or _now()
    key = "muse/runner" if model == MUSE_MODEL else pause_key(model) or model
    times = [t for t in (paused_until(key, now), hold_until(model, now)) if t]
    return max(times) if times else None


def headroom(model: str, now: datetime | None = None) -> float | None:
    """Share of the tightest live meter window still unused (0 to 100), or None when the plan has no meter."""
    now = now or _now()
    readings = [meter(key, now) for key in meter_keys(model)]
    used = [w["used_percentage"] for m in readings if 0 <= now.timestamp() - m.get("_at", 0) <= METER_FRESH_S
            for k, w in m.items() if k != "_at"]
    return 100.0 - max(used) if used else None


def shared_agent_host() -> bool:
    """Blink uses one included account and CLI for both Composer and Grok."""
    if not sys.platform.startswith("linux"):
        return False
    path = Path(CURSOR).resolve()
    return (path.name == "agent-host" or path.name.startswith("agent-host-")) and path == Path(GROK).resolve()


def _pool(plan: str) -> str:
    return "grok" if plan == "cursor" and shared_agent_host() else plan


def _capacity(plan: str) -> int:
    if plan in ("cursor", "grok") and shared_agent_host():
        return min(CURSOR_CONCURRENT, GROK_CONCURRENT)
    return {"cursor": CURSOR_CONCURRENT, "grok": GROK_CONCURRENT, "claude": CLAUDE_CONCURRENT,
            "codex": 1, "muse": MUSE_CONCURRENT, "agy": AGY_CONCURRENT,
            "gemkey": GEMKEY_CONCURRENT, "local": LOCAL_CONCURRENT}[plan]


def slot_load(plan: str) -> tuple[int, int]:
    """Sample the real shared file locks without waiting. _slot still arbitrates races."""
    busy, capacity = 0, _capacity(plan)
    for i in range(capacity):
        try:
            with open(SLOTS / f"{_pool(plan)}-{i}.lock", "rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except FileNotFoundError:
            continue
        except OSError:
            busy += 1
    return busy, capacity


def _family_id(model: str) -> str:
    # Model independence is distinct from billing. Composer and Grok are different
    # families on a shared allowance. Direct and Antigravity Claude are one family.
    name = model.lower()
    if "codex" in name or re.search(r"(?:^|/)gpt-\d", name):
        return "codex"
    return next((f for f in ("claude", "gemini", "grok", "composer", "muse", "gemma", "qwen")
                 if f in name), name.split("@")[0])


def _low(room: float | None) -> bool:
    return room is not None and room <= 100 - min(LOW_PCT, TIGHT_PCT)


def pick(models: list, now: datetime | None = None) -> list:
    """Eligible first, avoiding full slots and depleted pools. Unknown room is not a full tank."""
    now = now or _now()
    rows = []
    for i, model in enumerate(models):
        plan = plan_of(model)
        if not plan or plan == "gemkey":
            note = "explicit key only" if plan else "not a plan model"
            rows.append(((2, i), (model, False, None, note)))
            continue
        until, room = _effective_block(model, now), headroom(model, now)
        busy, cap = slot_load(plan)
        if until:
            note = "waits until " + _clock(until.timestamp())
        elif busy >= cap:
            note = f"busy ({busy}/{cap})"
        elif room is None:
            note = "no fresh meter, call cap applies"
        else:
            note = "low remaining usage" if _low(room) else "room now"
        ready = not until and busy < cap
        key = (int(not ready), _low(room), busy / max(1, cap), -(50.0 if room is None else room), i)
        rows.append((key, (model, ready, room, note)))
    return [r for _, r in sorted(rows)]


# 2026-12-12: GROK_LANE_MODEL (grok-4.7, benched 12 Dec on legacy14 + prod14) stands in for the refused build-fast.
CALIBRATED_CHECKER_PAIRS = (
    ("cursor/composer-2.5", GROK_LANE_MODEL),
    ("claude-sonnet-5-5", "cursor/composer-2.5"),
    ("claude-sonnet-5-5", GROK_LANE_MODEL),
    ("agy/gemini-4-neon-medium", "cursor/composer-2.5"),
    ("agy/gemini-4-neon-medium", GROK_LANE_MODEL),
    ("agy/claude-opus-5-5-medium", "cursor/composer-2.5"),
    ("claude-sonnet-5-5", "agy/gemini-4-neon-medium"),
    ("agy/claude-opus-5-5-medium", "agy/gemini-4-neon-medium"),
)

CALIBRATED_READER_PAIRS = (
    ("claude-sonnet-5-5", "cursor/composer-2.5"),
    ("cursor/composer-2.5", GROK_LANE_MODEL),
    ("claude-sonnet-5-5", GROK_LANE_MODEL),
    ("agy/gemini-4-neon-medium", "cursor/composer-2.5"),
    ("agy/gemini-4-neon-medium", GROK_LANE_MODEL),
    ("claude-sonnet-5-5", "agy/gemini-4-neon-medium"),
)


def _reset_hours(model: str, now: datetime | None = None) -> float:
    """Hours until the tightest live meter window for this model resets, or 9999.0 if unknown."""
    now = now or _now()
    now_ts = now.timestamp()
    hs = []
    for key in meter_keys(model):
        for k, w in meter(key, now).items():
            if k == "_at":
                continue
            r = w.get("resets_at") or 0.0
            if r > now_ts:
                hs.append((r - now_ts) / 3600.0)
    return min(hs) if hs else 9999.0


def _effective_block(model: str, now: datetime) -> datetime | None:
    """Latest unblock time considering both meter holds/pauses AND soft hourly/daily budget caps."""
    plan = plan_of(model)
    if plan is None:
        return None
    b = blocked_until(model, now)
    bw = 0.0 if plan == "local" else _budget_wait(plan, now, model)
    if bw > 0:
        bu = now + timedelta(seconds=bw)
        return bu if b is None or bu > b else b
    return b


def _pair_load(pair) -> tuple[bool, float]:
    """Require an independent family per role and enough simultaneous slots per pool."""
    if len(pair) < 2 or len({_family_id(m) for m in pair}) != len(pair):
        return False, 1.0
    slots = {}
    for model in pair:
        plan = plan_of(model)
        if not plan or plan == "gemkey":
            return False, 1.0
        pool = _pool(plan)
        slots[pool] = slots.get(pool, 0) + 1
    load = 0.0
    for pool, need in slots.items():
        busy, cap = slot_load(pool)
        if busy + need > cap:
            return False, 1.0
        load = max(load, busy / cap)
    return True, load


def pair_open(pair: tuple[str, str] | list[str], now: datetime | None = None) -> bool:
    now = now or _now()
    return _pair_load(pair)[0] and all(_effective_block(m, now) is None for m in pair)


def select_pairs(candidates: tuple[tuple[str, str], ...] = CALIBRATED_CHECKER_PAIRS,
                 now: datetime | None = None, limit: int = 3, *, independent_of=()) -> list[dict]:
    """Choose calibrated pairs automatically from live plan availability so quotas never sit idle after resets.
    Prefer unoccupied, healthy pools, then expiring allowances within 24 h, then highest
    average remaining meter headroom. If every calibrated pair is blocked, returns the soonest-to-unblock pairs."""
    now = now or _now()
    open_rows, blocked_rows = [], []
    excluded = {_family_id(m) for m in ([independent_of] if isinstance(independent_of, str) else independent_of)}
    for idx, pair in enumerate(candidates):
        a, b = pair
        if (any(plan_of(m) in (None, "gemkey") for m in pair) or _family_id(a) == _family_id(b)
                or any(_family_id(m) in excluded for m in pair)):
            continue
        space, load = _pair_load(pair)
        ba, bb = _effective_block(a, now), _effective_block(b, now)
        ra = headroom(a, now)
        rb = headroom(b, now)
        avg_room = ((50.0 if ra is None else ra) + (50.0 if rb is None else rb)) / 2.0
        min_reset_h = min(_reset_hours(a, now), _reset_hours(b, now))
        both_open = space and ba is None and bb is None
        entry = {
            "pair": f"{a},{b}",
            "models": [a, b],
            "open": both_open,
            "busy": not space,
            "low": _low(ra) or _low(rb),
            "avg_room": round(avg_room, 1),
            "min_reset_hours": round(min_reset_h, 2) if min_reset_h < 9000 else None,
            "unblock_at": max(t.isoformat() for t in (ba, bb) if t) if (ba or bb) else None,
        }
        if both_open:
            expiring_soon = 0 if min_reset_h <= 24.0 else 1
            open_rows.append(((entry["low"], load, expiring_soon, -avg_room, min_reset_h, idx), entry))
        else:
            unblock_ts = max(t.timestamp() for t in (ba, bb) if t) if (ba or bb) else float("inf")
            blocked_rows.append(((unblock_ts if space else float("inf"), -avg_room, idx), entry))
    if open_rows:
        open_rows.sort(key=lambda x: x[0])
        return [e for _, e in open_rows[:limit]]
    blocked_rows.sort(key=lambda x: x[0])
    return [e for _, e in blocked_rows[:limit]]


# Roles that never stall (owner 18 Dec 2026). Neon medium first; then Antigravity Claude, the Claude plan,
# then free Nemotron. Cursor cannot run on Linux. Codex is a last referee: 15/hour stalled checkers on 15 Dec.
NEMOTRON = "nvidia/nemotron-3-ultra-550b-a55b"
DRAFTER_CHAIN = ("agy/gemini-4-neon-medium", "agy/claude-opus-5-5-medium", "claude-opus-5-5", NEMOTRON)
ROLE_CHECKER_PAIRS = (
    ("claude-sonnet-5-5", GROK_LANE_MODEL),
    ("claude-sonnet-5-5", NEMOTRON),
    (GROK_LANE_MODEL, NEMOTRON),
    ("codex", NEMOTRON),
    ("claude-sonnet-5-5", "codex"),
    ("agy/gemini-4-neon-medium", GROK_LANE_MODEL),
    ("agy/gemini-4-neon-medium", NEMOTRON),
    ("agy/claude-opus-5-5-medium", NEMOTRON),
) + CALIBRATED_CHECKER_PAIRS
ROLE_READER_PAIRS = (("claude-sonnet-5-5", NEMOTRON),) + CALIBRATED_READER_PAIRS
REFEREE_CHAIN = (NEMOTRON, GROK_LANE_MODEL, "codex", "agy/gemini-4-neon-medium",
                 "agy/claude-opus-5-5-medium", "claude-opus-5-5")
_ROLE_FAMILIES = ("gpt-oss", "deepseek", "kimi", "glm", "llama", "mistral", "gemma", "nemotron", "qwen", "muse",
                  "claude", "grok", "gemini", "composer")


def role_family(model: str) -> str:
    """Same answer as work_pipeline._drafter_family."""
    low = (model or "").lower()
    if "codex" in low or re.search(r"(?:^|/)gpt-\d", low):
        return "codex"
    for name in _ROLE_FAMILIES:
        if name in low:
            return name
    return low.rsplit("/", 1)[-1]


RECEIPTS_DIR = Path(os.environ.get("LLM_RECEIPTS_DIR") or Path.home() / "SaneApps/infra/SaneProcess/outputs/llm-api-research")


def nim_receipt_live(model: str, now: datetime) -> bool:
    """A free NIM model is open only while a smoked receipt for it is unexpired. 20 Dec 2026: NVIDIA marked
    Nemotron DEGRADED (HTTP 400), the smoke failed every tick, yet it was picked as checker and all 7 lanes died."""
    slug = model.replace("/", "_").replace("@", "_")
    for f in sorted(RECEIPTS_DIR.glob(f"*-nvidia-{slug}.json"), reverse=True)[:5]:
        try:
            exp = datetime.fromisoformat(json.loads(f.read_text())["expires_at"].replace("Z", "+00:00"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if exp > now:
            return True
    return False


def lane_usable(model: str, now: datetime | None = None) -> bool:
    now = now or _now()
    if not model or BANNED_MODEL.search(model):
        return False
    if model.startswith(CURSOR_PREFIX) and sys.platform.startswith("linux"):
        return False
    if model.startswith("nvidia/"):
        return nim_receipt_live(model, now)
    return plan_of(model) is not None and _effective_block(model, now) is None and not tight(model, now)


def roles_fit(drafter: str, checkers: str, referee: str) -> bool:
    parts = [p.strip() for p in (checkers or "").split(",") if p.strip()]
    if not drafter or len(parts) != 2 or not referee:
        return False
    fams = [role_family(m) for m in (drafter, *parts, referee)]
    return len(set(fams)) == 4 and not BANNED_MODEL.search(",".join((drafter, checkers, referee)))


def _open_pairs(pairs, exclude: set, now: datetime) -> list[str]:
    usable = [p for p in pairs if role_family(p[0]) != role_family(p[1])
              and not ({role_family(p[0]), role_family(p[1])} & exclude)]
    open_ = [p for p in usable if lane_usable(p[0], now) and lane_usable(p[1], now)]
    seen, out = set(), []
    for a, b in open_:
        key = f"{a},{b}"
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def select_roles(now: datetime | None = None) -> dict:
    now = now or _now()
    for drafter in DRAFTER_CHAIN:
        if not lane_usable(drafter, now):
            continue
        fam = role_family(drafter)
        checkers = _open_pairs(ROLE_CHECKER_PAIRS, {fam}, now)
        if not checkers:
            continue
        taken = {fam, *(role_family(m) for m in checkers[0].split(","))}
        allowed = [r for r in REFEREE_CHAIN if role_family(r) not in taken and not BANNED_MODEL.search(r)]
        referee = next((r for r in allowed if lane_usable(r, now)), "")
        readers = _open_pairs(ROLE_READER_PAIRS, set(), now)
        pick_ref = referee or (allowed[0] if allowed else "")
        if pick_ref and not roles_fit(drafter, checkers[0], pick_ref):
            continue
        return {"drafter": drafter, "checkers": checkers[0], "readers": readers[0] if readers else "",
                "referee": pick_ref,
                "note": "all open" if referee else "no referee open now: disputes get no ruling until one is"}
    return {"drafter": DRAFTER_CHAIN[0], "checkers": "claude-sonnet-5-5," + GROK_LANE_MODEL, "readers": "",
            "referee": NEMOTRON, "note": "nothing open now: lanes wait on their own plans"}


METER_REFRESH_S = float(os.environ.get("PLAN_METER_REFRESH_S", "600"))
MUSE_BIN = os.environ.get("MUSE_BIN", str(Path.home() / ".local/bin/muse"))
AGY_GROUPS = (("gemini 4 argon", ("agy-argon",)), ("claude", ("agy-claude", "agy-gpt-oss")), ("gemini", ("agy-gemini",)))


def _put_meter(key: str, windows: dict, now: float) -> None:
    METER_DIR.mkdir(parents=True, exist_ok=True)
    tmp = METER_DIR / f"{key}.json.tmp{os.getpid()}"
    tmp.write_text(json.dumps({"at": now, "windows": windows, "source": "plan_calls"}))
    tmp.replace(METER_DIR / f"{key}.json")


def parse_muse_usage(text: str) -> dict:
    """{"muse": windows} from `muse usage --json`: allowance.window (the short window) and allowance.weekly, each
    with usedPercent and resetsAtMs. {} when it is not signed in or the shape is not this one."""
    try:
        al = json.loads(text)["allowance"]
        out = {}
        for src, name in (("window", "five_hour"), ("weekly", "seven_day")):
            if isinstance(al.get(src), dict):
                out[name] = {"used_percentage": float(al[src]["usedPercent"]), "resets_at": float(al[src].get("resetsAtMs") or 0) / 1000}
        return {"muse": out} if out else {}
    except (ValueError, TypeError, KeyError, AttributeError):
        return {}


def parse_agy_usage(text: str) -> dict:
    """{meter key: windows} from the `/usage` panel agy prints headless, one tab-separated row per limit:
    "Claude and GPT models<TAB>Weekly Limit Remaining<TAB>18%<TAB>2026-11-17T21:41:20Z". Remaining becomes used."""
    if text.lstrip().startswith("{"):
        # Structured usage has full precision. 0 remaining means spent. A null
        # reset on a fresh 5h bucket is valid. Never turn a partial failure into 100% room.
        try:
            blob = json.loads(text)
            if blob.get("num_turns") or blob.get("status") != "SUCCESS":
                return {}
            groups = blob["command"]["data"]["groups"]
            parsed = {}
            for group in groups:
                label = group["name"].lower()
                keys = next((keys for group_name, keys in AGY_GROUPS if group_name in label), ())
                for bucket in group["buckets"]:
                    name = (bucket.get("window") or bucket["id"]).lower()
                    win = "seven_day" if "week" in name else "five_hour" if "5h" in name or "five" in name else None
                    if not keys or not win:
                        continue
                    remaining = bucket["remaining_fraction"]
                    if isinstance(remaining, bool) or not 0 <= float(remaining) <= 1:
                        return {}
                    used = (1 - float(remaining)) * 100
                    for key in keys:
                        parsed.setdefault(key, {})[win] = {"used_percentage": used, "resets_at": _epoch(bucket.get("reset_time"))}
            if "agy-gemini" in parsed:
                parsed.setdefault("agy-argon", dict(parsed["agy-gemini"]))
            return parsed
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            return {}
    out: dict = {}
    argon_row = False
    for row in text.splitlines():
        cells = [c.strip() for c in row.split("\t")]
        if len(cells) < 4 or not cells[2].endswith("%"):
            continue
        try:
            used = 100.0 - float(cells[2].rstrip("%"))
            reset = datetime.fromisoformat(cells[3].replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        label = cells[1].lower()
        window = "five_hour" if "five hour" in label else "seven_day" if "week" in label else None
        keys = next((k for g, k in AGY_GROUPS if g in cells[0].lower()), None)
        if window and keys and 0 <= used <= 100:
            for k in keys:
                out.setdefault(k, {})[window] = {"used_percentage": used, "resets_at": reset}
            argon_row = argon_row or keys == ("agy-argon",)
    # Google AI Ultra (owner upgrade, 19 Nov 2026): the panel has no Argon row; Argon shares the Gemini group's
    # limits. Without this the agy-argon file kept its last Pro-tier reading and held Argon for days.
    if "agy-gemini" in out and not argon_row:
        out["agy-argon"] = json.loads(json.dumps(out["agy-gemini"]))
    return out


TUI_REFRESH_S = float(os.environ.get("PLAN_TUI_METER_REFRESH_S", "1800"))
GROK_TUI = os.environ.get("GROK_TUI_BIN", str(Path.home() / ".local/bin/grok"))


def _next_date(month: str, day: int, hour: int, minute: int, now: datetime) -> float:
    """Epoch of the next local "Nov 14, 11:10" at or after yesterday (the panels print no year)."""
    local = now.astimezone()
    d = local.replace(month=MONTHS[month[:3].title()], day=day, hour=hour, minute=minute, second=0, microsecond=0)
    if d < local - timedelta(days=1):
        d = d.replace(year=d.year + 1)
    return d.timestamp()


def parse_grok_panel(text: str, now: datetime | None = None) -> dict:
    """{"grok": windows} from Grok Build's /usage panel, "Usage limit" tab:
    "Weekly limit (SuperGrok Plus)" ... "31%" ... "Resets: November 14, 11:10". The figure is the share used."""
    now = now or _now()
    m = re.search(r"Weekly limit[^\n]*\n(?:[^\n]*\n){0,4}?\s*(\d{1,3})%", text)
    r = re.search(r"Resets:\s*([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{1,2}):(\d\d)", text)
    if not m or not 0 <= int(m.group(1)) <= 100:
        return {}
    try:
        reset = _next_date(r.group(1), int(r.group(2)), int(r.group(3)), int(r.group(4)), now) if r else 0.0
    except (KeyError, ValueError):
        reset = 0.0
    return {"grok": {"seven_day": {"used_percentage": float(m.group(1)), "resets_at": reset}}}


def parse_cursor_panel(text: str, now: datetime | None = None) -> dict:
    """{"cursor": windows} from cursor-agent's /usage panel: "Resets Nov 14" ... "Included 31% used". The panel
    gives no hour, so the reset is taken as the end of that day."""
    now = now or _now()
    m = re.search(r"Included\s+(\d{1,3})%\s+used", text)
    r = re.search(r"Resets\s+([A-Z][a-z]{2})\s+(\d{1,2})\b", text)
    if not m or not 0 <= int(m.group(1)) <= 100:
        return {}
    try:
        reset = _next_date(r.group(1), int(r.group(2)), 23, 59, now) if r else 0.0
    except (KeyError, ValueError):
        reset = 0.0
    return {"cursor": {"plan": {"used_percentage": float(m.group(1)), "resets_at": reset}}}


def _tui_panel(cmd: list, cwd: Path) -> str:
    """What the app's /usage panel showed, or "" (scripts/tui_usage.py does the typing)."""
    if os.environ.get("PLAN_TUI_METERS", "1") == "0":
        return ""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "panel.txt"
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("tui_usage.py")), str(out), "--", *cmd],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, cwd=str(cwd))
        if r.returncode != 0:   # a missing or broken reader must show up in `plan_calls.py meters`, not read as "no meter"
            raise RuntimeError("tui_usage.py exit %d: %s" % (r.returncode, (r.stderr or r.stdout).strip()[-120:]))
        text = out.read_text(errors="replace") if out.exists() else ""
    return text.split("##### panel", 1)[1] if "##### panel" in text else ""


def _read_grok_panel() -> str:
    cwd = STATE.with_name("meter-cwd")   # one fixed, empty folder, so Grok asks to trust it once
    cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
    return _tui_panel([GROK_TUI], cwd)


def _read_cursor_panel() -> str:
    if _cursor_lane():                   # same private, deny-all folder as the Cursor lane; a refusal reads nothing
        return ""
    return _tui_panel([CURSOR], CURSOR_DIR)


def _read_muse_usage() -> str:
    r = subprocess.run([MUSE_BIN, "usage", "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=45)
    return r.stdout


def desktop_session() -> bool:
    """True inside the Mini desktop session (launchd "Aqua"), where the owner's keychain and so his agy sign-in are
    reachable. From plain ssh or nohup it is "Background" and agy answers "authentication required"."""
    if sys.platform.startswith("linux"):  # sane-local has no Aqua session; agy is signed in for this user
        return True
    try:
        r = subprocess.run(["/bin/launchctl", "managername"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() == "Aqua"
    except (OSError, subprocess.SubprocessError):
        return False


def agy_signed_in() -> bool:
    """agy may be called: the desktop session (the owner's sign-in) and the lane work folder exist."""
    return AGY_CWD.is_dir() and desktop_session()


def _read_agy_usage() -> str:
    # 2026-11-11: on the Air, which has no lane sign-in, this call made agy create the lane home and open a Google
    # sign-in window in front of the owner. A meter read must never start a sign-in or create the lane: no token, no call.
    if not agy_signed_in():
        return ""
    env = agy_env()
    cmd = agy_cmd(["usage", "--json"])
    if cmd is None:
        return ""
    agy_wait_turn()
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=20, cwd=str(AGY_CWD), env=env)
    d = json.loads(r.stdout)
    if r.returncode != 0 or d.get("num_turns"):
        return ""
    if "command" in d:
        return r.stdout
    # Legacy clients return the tab-separated panel.
    return str(d.get("response") or "") if d.get("status") == "SUCCESS" and not d.get("num_turns") else ""


def refresh_meters(force: bool = False) -> dict:
    """Read the Muse and Antigravity meters when the last try is older than PLAN_METER_REFRESH_S. One process at a
    time; a reader that fails leaves the old file alone. Returns {source: keys written}. PLAN_METER_REFRESH=0: off."""
    if os.environ.get("PLAN_METER_REFRESH", "1") == "0" and not force:
        return {}
    METER_DIR.mkdir(parents=True, exist_ok=True)
    mark = METER_DIR / ".refresh"
    now = time.time()
    agy_mark = METER_DIR / ".refresh-agy"
    def due(stamp, interval):
        return force or not stamp.exists() or not 0 <= now - stamp.stat().st_mtime < interval
    regular = due(mark, METER_REFRESH_S)
    if not regular and not due(agy_mark, AGY_REFRESH_S):
        return {}
    done: dict = {}
    with open(METER_DIR / ".refresh.lock", "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {}
        if regular:
            mark.write_text(str(now))
        for src, read, parse in (("agy", _read_agy_usage, parse_agy_usage), ("muse", _read_muse_usage, parse_muse_usage)):
            if src == "muse" and not regular:
                continue
            if src == "agy":
                if not due(agy_mark, AGY_REFRESH_S):
                    continue
                agy_mark.write_text(str(now))
            try:
                found = parse(read())
            except Exception as e:  # noqa: BLE001 - a meter is advice; a missing CLI or a locked keychain is not an error here
                found = {}
                done[src + "_error"] = f"{type(e).__name__}: {e}"[:160]
            for key, windows in found.items():
                _put_meter(key, windows, now)
            done[src] = sorted(found)
            if src == "agy" and found:
                cleared = _clear_agy_pauses_with_room(found)
                if cleared:
                    done["agy_pauses_cleared"] = cleared
        tui_mark = METER_DIR / ".refresh-tui"
        if force or not tui_mark.exists() or now - tui_mark.stat().st_mtime >= TUI_REFRESH_S:
            tui_mark.write_text(str(now))
            for src, read, parse in (("grok", _read_grok_panel, parse_grok_panel), ("cursor", _read_cursor_panel, parse_cursor_panel)):
                try:
                    found = parse(read())
                except Exception as e:  # noqa: BLE001
                    found = {}
                    done[src + "_error"] = f"{type(e).__name__}: {e}"[:160]
                for key, windows in found.items():
                    _put_meter(key, windows, now)
                done[src] = sorted(found)
            if not done.get("grok") or not done.get("cursor"):
                done["grok_json"] = _grok_usage_note()
    _share_meters([k for src in ("muse", "agy", "grok", "cursor") for k in done.get(src, [])])
    return done


def _clear_agy_pauses_with_room(found: dict) -> list:
    """Drop an agy group's "limit reached" pause when a fresh panel shows every window of that group under
    PLAN_HOLD_PCT. The panel is Google's own count; the pause was our guess from an error message. After the owner's
    Ultra upgrade (19 Nov 2026) the panel read 100% left while agy/claude stayed paused for five more days."""
    now = _now()
    cleared = []
    with _state() as s:
        for group in ("gemini", "claude", "gpt-oss"):
            windows = found.get("agy-" + group) or {}
            entry = s.get("agy/" + group)
            if not windows or not isinstance(entry, dict) or not entry.get("paused_until"):
                continue
            if datetime.fromisoformat(entry["paused_until"]) <= now:
                continue
            if not AGY_LIMIT.search(str(entry.get("why", ""))) or entry.get("manual"):
                continue  # a usage panel cannot lift a human or login hold
            if {"seven_day", "five_hour"} <= set(windows) and all(w["used_percentage"] < HOLD_PCT for w in windows.values()):
                entry["paused_until"] = None
                entry["why"] = "cleared " + now.isoformat(timespec="seconds") + ": Google usage panel shows room"
                cleared.append("agy/" + group)
    return cleared


def _share_meters(keys: list) -> None:
    """Send fresh meter files to the other Mac so both hold the same picture (owner 2026-11-11: "make sure mini
    and air have the same setup"). Detached, 5-second connect limit, never an error. PLAN_METER_PUSH=0: off."""
    keys = [k for k in keys if re.fullmatch(r"[a-z0-9-]+", k)]
    if not keys or os.environ.get("PLAN_METER_PUSH", "1") == "0":
        return
    import socket
    other = os.environ.get("PLAN_METER_PUSH_HOST") or ("Stephans-MacBook-Air.local" if "mini" in socket.gethostname().lower() else "mini")
    files = " ".join(f"{k}.json" for k in keys)
    try:
        subprocess.Popen(["/bin/sh", "-c", f'cd "$1" && tar -cf - {files} | ssh -o BatchMode=yes -o ConnectTimeout=5 "$2" '
                          '"mkdir -p .sane/plan-usage && tar -C .sane/plan-usage -xf -"', "share", str(METER_DIR), other],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def _grok_usage_note() -> str:
    """Read each CLI's own weekly meter. On Linux cursor-agent also supports usage --json."""
    updated = []
    for key, exe in (("grok", GROK), ("cursor", CURSOR)):
        if key == "cursor" and Path(CURSOR).resolve() != Path(GROK).resolve():
            continue
        try:
            r = subprocess.run([exe, "usage", "--json"], stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=30, check=True,
                               env={k: v for k, v in os.environ.items()
                                    if k not in ("XAI_API_KEY", "GROK_API_KEY", "CURSOR_API_KEY")})
            data = json.loads(r.stdout)
            if data.get("status") != "ok" or data.get("period") != "weekly" or data.get("partialFailure"):
                continue
            used = float(data["usedPercent"])
            reset = datetime.fromisoformat(data["resetsAt"].replace("Z", "+00:00")).timestamp()
            now = time.time()
            if not 0 <= used <= 100 or reset <= now:
                continue
            _put_meter(key, {"seven_day": {"used_percentage": used, "resets_at": reset}}, now)
            if key == "grok":
                (METER_DIR / "grok.raw.json").write_text(r.stdout)
            updated.append(key)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return "weekly meter updated: " + ", ".join(updated) if updated else "no meter yet"


def door_open(model: str, now: datetime | None = None) -> bool:
    """A door that would answer now: known, not paused, inside its soft budget, meter not high."""
    now = now or _now()
    plan = plan_of(model)
    if not plan or plan == "gemkey" or _effective_block(model, now) or tight(model, now):
        return False
    busy, cap = slot_load(plan)
    return busy < cap


def route(model: str, now: datetime | None = None) -> tuple[str, str]:
    """(door, why) without sending a prompt. Match the dispatcher's slot and quota checks."""
    now = now or _now()
    plan = plan_of(model)
    if plan is None:
        if BANNED_MODEL.search(model or ""):
            return model, BANNED_WHY
        return model, "not a plan model"
    if plan == "gemkey" and SPILL and model in GEMKEY_SUB:
        sub = GEMKEY_SUB[model]
        if door_open(sub, now):
            return sub, "subscription first on explicit key request"
    until = _effective_block(model, now)
    wait = (until - now).total_seconds() if until else 0.0
    busy, cap = slot_load(plan)
    room = headroom(model, now)
    why = (f"its plan would wait {wait:.0f} s" if wait else f"all {busy} slots busy" if busy >= cap
           else "its plan is nearly spent" if _low(room) or tight(model, now) else "")
    if SPILL and (wait >= SPILL_AFTER_S or busy >= cap or _low(room) or tight(model, now)):
        for alt in DOORS.get(model, ()):
            if door_open(alt, now) and (wait or busy >= cap or not _low(headroom(alt, now))):
                return alt, why
    return model, "own plan" + (f" ({why})" if why else "")


TRANSIENT = re.compile(r"\b(?:50[0234]|overloaded|timeout|timed out|service unavailable|busy|crashed|"
                       r"temporarily unavailable|connection (?:timed out|refused|reset)|model not found)\b", re.I)


def _retryable(result: dict) -> bool:
    """Retry only operational failures. Unknown errors and all refusals stop."""
    error = str(result.get("error") or "")
    if (error.endswith("; refusing") or REFUSAL.search(error)
            or re.search(r"\b(?:quarantined|policy|denied|not authorized|refusal|refused this input)\b", error, re.I)):
        return False
    return error.startswith(PAUSED) or bool(TRANSIENT.search(error))


def _second_door(model: str, messages: list, max_tokens, wait: float, tried: set) -> dict | None:
    """Answer through another plan's door to the same model, or None to keep waiting on the own plan."""
    if not SPILL or not DOORS.get(model):
        return None
    busy, cap = slot_load(plan_of(model))
    forced = wait >= SPILL_AFTER_S or busy >= cap
    if not (forced or tight(model) or _low(headroom(model))):
        return None
    for alt in DOORS.get(model, ()):
        if alt in tried or not door_open(alt) or (not forced and _low(headroom(alt))):
            continue
        tried.add(alt)
        print(f"plan_calls: {model} would wait {wait:.0f} s; second door {alt}", file=sys.stderr, flush=True)
        r = chat(alt, messages, max_tokens, _spill=False, _max_wait=0, direct=True)
        if "error" in r and not _retryable(r):
            return r
        if "content" in r:
            r["door"] = alt
            with _state() as s:
                d = s.setdefault("second_door", {})
                d[f"{model} -> {alt}"] = int(d.get(f"{model} -> {alt}", 0)) + 1
            return r
    return None


def is_plan_model(model: str) -> bool:
    return plan_of(model) is not None


EFFORTS = {"low", "medium", "high", "xhigh", "max"}   # `claude --effort` and `grok --reasoning-effort` (their help, 20 Nov 2026)


def base_effort(model: str) -> tuple[str, str]:
    """("claude-opus-5-5", "high") from "claude-opus-5-5@high"; ("grok-4.7", "") when no effort is named.
    Claude and Grok models take "@<effort>" since 20 Nov 2026. Before that every Grok call ran at low effort
    (measured best for one job, the section checker, on 19 Oct) and every Claude call at the program's default,
    whatever the job. Pick effort per job: low for sorting and short checks, high for judging and long reasoning."""
    m = (model or "").strip()
    name, _, effort = m.partition("@")
    return (name, effort) if name in CLAUDE_MODELS | GROK_MODELS else (m, "")


def plan_of(model: str) -> str | None:
    m = (model or "").strip()
    if BANNED_MODEL.search(m):
        return None  # owner 18 Dec 2026: never Carbon
    name, effort = base_effort(m)
    if effort:
        if effort not in EFFORTS:
            return None
        m = name
    if m == "codex":
        return "codex"
    if m == MUSE_MODEL:
        return "muse"
    if m.startswith(MUSE_PREFIX):
        name, _, effort = m[len(MUSE_PREFIX):].partition("@")
        return "muse" if name in MUSE_MODELS and (not effort or effort in MUSE_EFFORTS) else None
    if m in CLAUDE_MODELS:
        return "claude"
    if m in GROK_MODELS:
        return "grok"
    if m.startswith(AGY_PREFIX) and m[len(AGY_PREFIX):] in AGY_MODELS:
        return "agy"
    if m.startswith(CURSOR_PREFIX) and m[len(CURSOR_PREFIX):] in CURSOR_MODELS:
        return "cursor"
    if m.startswith(GEMKEY_PREFIX) and m[len(GEMKEY_PREFIX):] in GEMKEY_MODELS:
        return "gemkey"
    if m.startswith(LOCAL_PREFIX):
        lname, _, lmode = m[len(LOCAL_PREFIX):].partition("@")
        if local_blocked_reason(lname):
            return None
        if lname in LOCAL_MODELS and lmode in ("", "think"):
            return "local"
    return None


# ---------------------------------------------------------------- limit messages

MUSE_LIMIT = re.compile(r"quota exhausted|usage window resets", re.I)
# Grok's wording was not seen yet: match the usual limit phrases and read any reset time.
GROK_LIMIT = re.compile(r"usage limit|rate limit|quota|limit reached|exceeded your|too many requests|\b429\b|balance exhausted|payment required|\b402\b", re.I)
ISO_TIME = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))")
MUSE_RESET = re.compile(r"resets at (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)")
CLAUDE_LIMIT = re.compile(r"hit your (?:\w+ )?limit|usage limit reached|limit reached", re.I)
CLAUDE_RESET = re.compile(
    r"resets\s+(?:(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})\s+at\s+)?"
    r"(?P<hour>\d{1,2})(?::(?P<min>\d\d))?\s*(?P<ampm>am|pm)"
    r"(?:\s*\((?P<tz>[A-Za-z_]+/[A-Za-z_]+)\))?", re.I)
MONTHS = {m: i for i, m in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                                      "Nov", "Dec"), 1)}


def muse_reset(text: str, now: datetime) -> datetime | None:
    """Reset time from a Muse quota message, or None when it is not one."""
    if not MUSE_LIMIT.search(text or ""):
        return None
    m = MUSE_RESET.search(text)
    if m:
        return datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return now + timedelta(seconds=DEFAULT_PAUSE_S)


def grok_reset(text: str, now: datetime) -> datetime | None:
    """Reset time from a Grok limit message, or None when it is not one."""
    if not GROK_LIMIT.search(text or ""):
        return None
    m = ISO_TIME.search(text)
    if m:
        return datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
    return claude_reset("limit reached " + text, now)  # "resets 3pm (zone)" style, else +1 h


def claude_reset(text: str, now: datetime) -> datetime | None:
    """Reset time from a Claude limit message, or None when it is not one.

    "resets 3pm (America/New_York)" is the next 3 pm there; "resets Oct 12 at 9pm (...)"
    names the day. An epoch after "|" (older CLI wording) is used as is."""
    text = text or ""
    if not CLAUDE_LIMIT.search(text):
        return None
    epoch = re.search(r"\|(\d{10})\b", text)
    if epoch:
        return datetime.fromtimestamp(int(epoch.group(1)), timezone.utc)
    m = CLAUDE_RESET.search(text)
    if not m:
        return now + timedelta(seconds=DEFAULT_PAUSE_S)
    tz = ZoneInfo(m.group("tz") or "America/New_York")
    local_now = now.astimezone(tz)
    hour = int(m.group("hour")) % 12 + (12 if m.group("ampm").lower() == "pm" else 0)
    minute = int(m.group("min") or 0)
    if m.group("mon"):
        when = local_now.replace(month=MONTHS[m.group("mon").title()], day=int(m.group("day")),
                                 hour=hour, minute=minute, second=0, microsecond=0)
        if when < local_now - timedelta(days=1):  # "Jan 2" read in late December
            when = when.replace(year=when.year + 1)
    else:
        when = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if when <= local_now:
            when += timedelta(days=1)
    return when.astimezone(timezone.utc)


# ---------------------------------------------------------------- shared state

@contextmanager
def _state():
    """Read-modify-write the shared state under an exclusive lock."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE.with_suffix(".lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            data = json.loads(STATE.read_text()) if STATE.exists() else {}
        except ValueError:
            data = {}
        yield data
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1))
        tmp.replace(STATE)


def pause(plan: str, until: datetime, why: str) -> None:
    with _state() as s:
        cur = s.get(plan, {}).get("paused_until")
        if not cur or cur < until.isoformat():
            s.setdefault(plan, {}).update(paused_until=until.isoformat(timespec="seconds"),
                                          why=why[:300], since=_now().isoformat(timespec="seconds"))


def pause_key(model: str) -> str | None:
    """Where a spent window is recorded. Antigravity quotas are per model family: the 29 Oct and
    4 Nov "Individual quota reached" stops were gemini-3.8-flash-high alone (agy lane logs), so a
    spent Gemini referee must not stop an agy Claude checker, or the reverse (2026-11-11). Budgets
    stay per plan."""
    plan = plan_of(model)
    if plan == "agy":
        name = model[len(AGY_PREFIX):]
        return "agy/" + next((g for g in ("gemini", "claude", "gpt-oss") if g in name), name)
    return plan


def paused_until(plan: str, now: datetime | None = None) -> datetime | None:
    """Live pause for a plan, or for a pause_key ("agy/claude"), which a pause of its whole plan also covers."""
    now = now or _now()
    keys = [plan] + ([plan.split("/", 1)[0]] if "/" in plan else [])
    if plan in ("cursor", "grok") and shared_agent_host():
        keys = ["grok", "cursor"]
    with _state() as s:
        raws = [s.get(k, {}).get("paused_until") for k in keys]
    live = [u for u in (datetime.fromisoformat(r) for r in raws if r) if u > now]
    return max(live) if live else None


def budgets(plan: str, now: datetime | None = None) -> tuple[int, int]:
    """(per hour, per day) for a plan. budgets.json, when present, is the one live setting every
    process reads on each call: per-process caps let a job with a higher cap starve the others
    (2026-10-19, twice). Without the file, the env/defaults in BUDGETS apply.

    A "night" block ({"hours": [22, 8], "claude": [100, 900]}) applies between those local hours,
    so background work takes most of a plan while the owner is not using it (owner 2026-10-19:
    "muse and grok do most of this work so claude is free to be my main on other projects")."""
    spare_now = spare(plan, now)
    try:
        cfg = json.loads(STATE.with_name("budgets.json").read_text())
        night = cfg.get("night") or {}
        hours = night.get("hours")
        if isinstance(hours, list) and len(hours) == 2 and plan in night:
            h, (a, b) = (now or datetime.now(timezone.utc)).astimezone().hour, hours
            if spare_now or ((a <= h < b) if a < b else (h >= a or h < b)):
                cfg = night
        v = cfg.get(plan)
        if isinstance(v, list) and len(v) == 2:
            return _with_spare(int(v[0]), int(v[1]), spare_now)
    except (OSError, ValueError, TypeError):
        pass
    return _with_spare(*BUDGETS[plan], spare_now)


def _with_spare(per_hour: int, per_day: int, spare_now: bool) -> tuple[int, int]:
    """A plan whose own meter shows usage going spare (spare()): the night rate all day, and half as much again
    per day (owner 2026-11-11: "no need to leave usage on teh table")."""
    return (per_hour, int(per_day * SPARE_DAY_FACTOR)) if spare_now else (per_hour, per_day)


def _budget_wait(plan: str, now: datetime, model: str | None = None) -> float:
    """For metered subscriptions, fall back to call counts without a fresh reading."""
    if plan in ("claude", "codex", "cursor", "agy", "grok"):
        keys = meter_keys(model or plan)
        if all(0 <= now.timestamp() - meter(key, now).get("_at", 0) <= METER_FRESH_S for key in keys):
            return 0.0
    per_hour, per_day = budgets(plan, now)
    t = now.timestamp()
    with _state() as s:
        c = s.setdefault(plan, {})
        day = [x for x in c.get("calls", []) if x > t - 86400]
        c["calls"] = day
        if plan in ("cursor", "grok") and shared_agent_host():
            other = "cursor" if plan == "grok" else "grok"
            day = sorted(day + [x for x in s.get(other, {}).get("calls", []) if x > t - 86400])
        hour = [x for x in day if x > t - 3600]
        if per_hour <= 0 or per_day <= 0:
            return 86400.0
        if len(hour) >= per_hour:
            return max(1.0, hour[0] + 3600 - t)
        if len(day) >= per_day:
            return max(1.0, day[0] + 86400 - t)
        return 0.0


def _record_call(plan: str, now: datetime) -> None:
    """Count a call against the budget only once the plan actually ran it: a call that
    never reached the plan (runner down, local timeout) must not spend budget
    (2026-10-19: 120 'runner not alive' failures used up Muse's hour)."""
    with _state() as s:
        c = s.setdefault(plan, {})
        t = now.timestamp()
        c["calls"] = [x for x in c.get("calls", []) if x > t - 86400] + [t]
        c["calls_total"] = int(c.get("calls_total", 0)) + 1


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


SLOT_NOTICE_S = 10.0


class _SlotTimeout(TimeoutError):
    """Raised by _slot() when all slots stay busy past the caller's deadline."""


@contextmanager
def _slot(name: str, n: int, deadline: float | None = None):
    """At most n calls of this plan in flight across every lane (file-lock slots)."""
    if name in ("cursor", "grok") and shared_agent_host():
        n, name = min(n, _capacity(name)), _pool(name)
    if os.environ.get("PLAN_PARENT_SLOT") == name:
        deadline = time.time()  # another free slot is OK, never queue behind our caller
    SLOTS.mkdir(parents=True, exist_ok=True)
    start = time.time()
    noticed = False
    while True:
        for i in range(n):
            fh = open(SLOTS / f"{name}-{i}.lock", "w")
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fh.close()
                continue
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
                fh.close()
            return
        now = time.time()
        if deadline is not None and now >= deadline:
            raise _SlotTimeout(f"{name} slot busy ({n}/{n})")
        if not noticed and now - start >= SLOT_NOTICE_S:
            print(f"plan_calls: waiting for {name} slot, {n}/{n} busy", file=sys.stderr, flush=True)
            noticed = True
        step = 2.0 if deadline is None else min(2.0, deadline - now)
        _sleep(step)


# ---------------------------------------------------------------- calls

def _split(messages: list) -> tuple[str, str]:
    system = "\n\n".join(m["content"] for m in messages if m.get("role") == "system")
    user = "\n\n".join(m["content"] for m in messages if m.get("role") != "system")
    return system, user


def _run_codex(system: str, user: str) -> tuple[str, bool]:
    """One blind check. Keep the text off argv and CLI diagnostics out of the verdict."""
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_BASE_URL",
                "OPENAI_API_BASE", "CODEX_THREAD_ID"):
        env.pop(key, None)
    cli = [CODEX, "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"']
    prompt = f"Use only the text below. Do not use tools.\n\n{system}\n\n---\n\n{user}"
    try:
        with tempfile.TemporaryDirectory(prefix="plan-codex-") as cwd:
            login = subprocess.run([*cli, "login", "status"], cwd=cwd, env=env, timeout=20,
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True)
            if login.returncode or "Logged in using ChatGPT" not in login.stdout + login.stderr:
                return "Codex requires a ChatGPT plan login; refusing", True
            answer = Path(cwd) / "answer"
            cmd = [*cli, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
                   "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
                   "-c", 'web_search="disabled"', "--output-last-message", str(answer), "-"]
            result = subprocess.run(cmd, cwd=cwd, env=env, input=prompt, timeout=CALL_TIMEOUT_S,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            if result.returncode:
                if re.search(r"usage limit|rate limit|too many requests|quota exceeded", result.stderr, re.I):
                    return "Codex usage limit", True
                if AUTH_FAIL.search(result.stderr):
                    return "Codex authentication failed", True
                return f"Codex exited {result.returncode}", True
            return answer.read_text(encoding="utf-8").strip() if answer.exists() else "", False
    except subprocess.TimeoutExpired:
        return "Codex timed out", True
    except (OSError, UnicodeError) as exc:
        return f"Codex unavailable ({type(exc).__name__}); refusing", True


def _run_claude(model: str, system: str, user: str) -> tuple[str, bool]:
    """(text, is_error) from one `claude -p` call."""
    model, effort = base_effort(model)
    # --safe-mode (its help, 21 Nov 2026): no CLAUDE.md, AGENTS.md, skills, plugins or hooks; sign-in, model and
    # permissions as normal. Without it every call carried ~/.claude/CLAUDE.md, ~/AGENTS.md and the project's
    # AGENTS.md (the model named all three, 21 Nov). --bare also drops them but cannot use the plan sign-in.
    cmd = [CLAUDE, "-p", "--safe-mode", "--model", model, "--output-format", "json", "--no-session-persistence",
           "--disallowedTools", *NO_TOOLS]
    if effort:
        cmd += ["--effort", effort]
    if system:
        cmd += ["--system-prompt", system]
    try:
        r = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=CALL_TIMEOUT_S,
                           cwd=str(ROOT / "outputs"), env={k: v for k, v in os.environ.items() if k not in
                               ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                                "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")})
    except subprocess.TimeoutExpired:
        return f"claude timeout after {CALL_TIMEOUT_S}s", True
    out = r.stdout.strip()
    if out.startswith("{"):
        try:
            env = json.loads(out)
            return str(env.get("result") or ""), bool(env.get("is_error"))
        except ValueError:
            pass
    return (out or r.stderr.strip())[:2000], r.returncode != 0


RUNNER_DOWN_S = 600  # heartbeat silent this long = runner really down, not just busy
RUNNER_DOWN = "muse runner down"
# A login that failed never reached the plan: pause briefly, spend no budget (2026-11-07: about
# 25 "OAuth session expired and could not be refreshed" failures used up Claude's 15/h).
AUTH_FAIL = re.compile(r"failed to authenticate|oauth session expired|could not be refreshed|\bnot logged in\b"
                       r"|authentication (?:failed|required|interrupted)", re.I)
AUTH_PAUSE_S = 300


def _runner_heartbeat_age() -> float:
    from muse_runner import queue_dir
    hb = queue_dir() / "heartbeat"
    return time.time() - hb.stat().st_mtime if hb.exists() else float("inf")


# 21 Nov 2026: a headless Grok call loaded ~/.claude/Claude.md, Grok's saved memory, 119 skills, 9 plugins, the 13
# MCP servers in ~/.grok/config.toml, and our agent-inbox hook, whose Stop step handed the model the inbox and a
# second turn ("I will not work those six inbox notes...", 227 s for a two-line answer). Grok's own switches (its
# docs: 05-configuration "Harness compatibility", 13-memory, 07-mcp-servers) turn them off for lane calls only.
GROK_LANE_ENV = {"GROK_MEMORY": "0", "AGENT_COMMS_OFF": "1",
                 **{f"GROK_{v}_{k}_ENABLED": "0" for v in ("CLAUDE", "CURSOR")
                    for k in ("AGENTS", "RULES", "SKILLS", "MCPS", "HOOKS")}}
GROK_LANE_PLUGINS = ["cloudflare", "code-review", "context7", "feature-dev", "frontend-design", "hookify",
                     "security-guidance", "swift-lsp", "serena"]
GROK_PLUGIN_MCPS = ["cloudflare-docs", "context7"]


def grok_lane_config(user_cfg: Path | None = None) -> str:
    """The lane folder's .grok/config.toml: every MCP server off, every plugin off. A project entry needs a transport
    to be valid, so /usr/bin/false stands in (never run while enabled = false)."""
    import tomllib
    user_cfg = user_cfg or Path.home() / ".grok" / "config.toml"
    try:
        names = list((tomllib.loads(user_cfg.read_text()).get("mcp_servers") or {}))
    except (OSError, ValueError):
        names = []
    lines = ["# Written by plan_calls.grok_lane_config (lane calls only). Every MCP server and plugin is off here.", ""]
    for n in sorted(set(names + GROK_PLUGIN_MCPS)):
        lines += [f'[mcp_servers."{n}"]', 'command = "/usr/bin/false"', "enabled = false", ""]
    lines += ["[plugins]", "disabled = [" + ", ".join(f'"{x}"' for x in GROK_LANE_PLUGINS) + "]", ""]
    return "\n".join(lines)


def _grok_lane_folder() -> None:
    cfg = GROK_CWD / ".grok" / "config.toml"
    text = grok_lane_config()
    if not cfg.exists() or cfg.read_text() != text:
        cfg.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        cfg.write_text(text)


def _run_grok(model: str, system: str, user: str, *, composer: bool = False) -> tuple[str, bool]:
    """(text, is_error) from one headless Grok call on the subscription login."""
    GROK_CWD.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = GROK_CWD.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        return f"grok cwd {GROK_CWD} is not a private folder owned by this user; refusing", True
    _grok_lane_folder()
    env = {k: v for k, v in os.environ.items() if k not in ("XAI_API_KEY", "GROK_API_KEY", "CURSOR_API_KEY")}
    env.update(GROK_LANE_ENV)
    pf = GROK_CWD / f"prompt-{os.getpid()}-{time.time_ns()}.txt"
    fd = os.open(pf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(user)
    model, effort = base_effort(model)
    import uuid
    expected_id = str(uuid.uuid4())
    exe = CURSOR if composer else GROK
    cmd = [exe, "--session-id", expected_id, "--prompt-file", str(pf), "-m", model,
           "--output-format", "json", "--disable-web-search", "--tools", GROK_TOOL_ALLOW]
    if composer:
        cmd.extend(["--permission-mode", "plan"])
    else:
        cmd.extend(["--reasoning-effort", effort or GROK_EFFORT])
    if system:
        cmd += ["--system-prompt-override", system]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=CALL_TIMEOUT_S, cwd=str(GROK_CWD), env=env)
    except subprocess.TimeoutExpired:
        return f"grok timeout after {CALL_TIMEOUT_S}s", True
    finally:
        pf.unlink(missing_ok=True)
    out = r.stdout.strip()
    env_out = {}
    if out.startswith("{"):
        try:
            env_out = json.loads(out)
        except ValueError:
            env_out = {}
    _GROK_USAGE.last = _grok_usage(env_out, t0, expected_id, exe)
    if env_out:
        text = str(env_out.get("text") or env_out.get("result") or "")
        return (text or str(env_out)[:2000]), (r.returncode != 0 or bool(env_out.get("is_error")) or not text)
    return (out or r.stderr.strip())[:2000], True


AGY_LIMIT = re.compile(r"quota|rate limit|usage limit|limit reached|exhausted|resource_exhausted|\b429\b|"
                       r"credits", re.I)


def agy_reset(text: str, now: datetime) -> datetime | None:
    """Reset time for a spent Antigravity quota: an ISO time when given, else +1 h."""
    if not AGY_LIMIT.search(text or ""):
        return None
    m = ISO_TIME.search(text)
    if m:
        try:
            return datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
        except ValueError:
            pass
    # "Resets in 0s" / "Resets in 5m30s" is a short per-model window, not a spent plan (2026-10-29: it was read as +1 h)
    rel = re.search(r"[Rr]esets in\s+(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?", text)
    if rel and any(rel.groups()):
        h, mi, se = (int(x or 0) for x in rel.groups())
        return now + timedelta(seconds=max(30, h * 3600 + mi * 60 + se))
    return now + timedelta(seconds=DEFAULT_PAUSE_S)


def _run_agy(model: str, system: str, user: str) -> tuple[str, bool]:
    """(text, is_error) from one headless Antigravity call. Exit codes are not trusted:
    only status SUCCESS with a non-empty response counts."""
    if not desktop_session():
        # Not an auth failure (no plan pause): another job in the desktop session may still use agy.
        return "agy needs the Mini desktop session for the owner's sign-in (run the job under gui-run.sh); refusing", True
    AGY_CWD.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = AGY_CWD.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077 or any(AGY_CWD.iterdir()):
        return f"agy cwd {AGY_CWD} is not a private, empty folder owned by this user; refusing", True
    # search_web cannot be denied by a permission rule (agy 1.4.7 rejects the action name);
    # it only sends a query to Google. Shell, files, URLs and MCP are denied in settings.
    rule = "Answer only from the text in this prompt. Do not use any tools, search, or browse."
    body = f"{system}\n\n---\n\n{user}" if system else user
    prompt = f"{rule}\n\n{body}"
    if len(prompt.encode()) > AGY_PROMPT_MAX:
        # 19 Nov 2026: agy passed the model only about the first 192,000 bytes of a 336,000 to 563,000 byte prompt,
        # with no warning (five SaneCite second readings were made on cut-off material; the readers said so). The cut
        # is per message, not per conversation: 20 Nov 2026, a 400,000-byte text sent as several messages on standard
        # input (agy's documented stream-json mode) was read whole (first line, last line and a planted word found).
        # So a long prompt goes in parts, each under the cut, in one conversation; it is never sent short.
        return _run_agy_long(model, prompt)
    cmd = agy_cmd(["-p", prompt, "--model", model[len(AGY_PREFIX):], "--output-format", "json",
                   "--print-timeout", f"{CALL_TIMEOUT_S}s"])
    if cmd is None:
        return f"{SANDBOX_EXEC} missing: agy would raise keychain boxes on the owner's screen; refusing", True
    try:
        env = agy_env()
        agy_wait_turn()
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=CALL_TIMEOUT_S + 60, cwd=str(AGY_CWD), env=env)
    except subprocess.TimeoutExpired:
        return f"agy timeout after {CALL_TIMEOUT_S}s", True
    out = r.stdout.strip()
    if out.startswith("{"):
        try:
            env = json.loads(out)
            text = str(env.get("response") or "")
            if env.get("status") == "SUCCESS" and text.strip():
                return text, False
            return (str(env.get("error") or env.get("status") or "") + " " + text)[:2000].strip() or out[:2000], True
        except ValueError:
            pass
    return (out or r.stderr.strip() or f"agy exit {r.returncode} with no output")[:2000], True


AGY_PART_BYTES = int(os.environ.get("PLAN_AGY_PART_BYTES", "150000"))
AGY_LONG_MAX = int(os.environ.get("PLAN_AGY_LONG_MAX", "1500000"))   # bytes; about a third of the model's stated context


def agy_long_messages(prompt: str) -> list[str]:
    """A long prompt as several messages for one agy conversation: each part under the per-message cut, split at a
    line break where there is one, each asking only for "OK <k>", then one message asking for the answer."""
    parts, rest = [], prompt
    while rest:
        if len(rest.encode()) <= AGY_PART_BYTES:
            parts.append(rest)
            break
        cut = len(rest.encode()[:AGY_PART_BYTES].decode("utf-8", "ignore"))
        nl = rest.rfind("\n", cut // 2, cut)
        cut = nl + 1 if nl > 0 else cut
        parts.append(rest[:cut])
        rest = rest[cut:]
    n = len(parts)
    msgs = [f"This request is long, so it comes in {n} parts. This is part {k} of {n}. Do not act on it yet and do not use "
            f"any tools; reply with exactly: OK {k}\n\n----- PART {k} OF {n} -----\n{part}" for k, part in enumerate(parts, 1)]
    msgs.append(f"That was all {n} parts. Put them together in order as one request and now answer it in full, following the "
                "instructions it gives. Answer only from that text. Do not use any tools, search, or browse.")
    return msgs


def _run_agy_long(model: str, prompt: str) -> tuple[str, bool]:
    """(text, is_error) for a prompt over AGY_PROMPT_MAX: sent as several messages on standard input (stream-json).
    Every part must be acknowledged with its own "OK k"; otherwise the answer is an error, never a guess."""
    size = len(prompt.encode())
    if size > AGY_LONG_MAX:
        return f"agy prompt too long even in parts: {size} bytes, over {AGY_LONG_MAX}", True
    msgs = agy_long_messages(prompt)
    stdin = "".join(json.dumps({"event": "user", "message": {"content": m}}) + "\n" for m in msgs)
    cmd = agy_cmd(["--model", model[len(AGY_PREFIX):], "--input-format", "stream-json", "--output-format", "stream-json",
                   "--print-timeout", f"{CALL_TIMEOUT_S}s", "-p="])
    if cmd is None:
        return f"{SANDBOX_EXEC} missing: agy would raise keychain boxes on the owner's screen; refusing", True
    try:
        agy_wait_turn()
        r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=CALL_TIMEOUT_S + 120,
                           cwd=str(AGY_CWD), env=agy_env())
    except subprocess.TimeoutExpired:
        return f"agy timeout after {CALL_TIMEOUT_S}s", True
    results = []
    for line in (r.stdout or "").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("event") == "result":
            results.append(e.get("result") or {})
    if len(results) != len(msgs):
        return (f"agy long prompt: {len(results)} turns answered of {len(msgs)} sent; " + (r.stderr or "").strip()[-600:])[:2000], True
    for k, res in enumerate(results[:-1], 1):
        if res.get("status") != "SUCCESS" or f"OK {k}" not in str(res.get("response") or ""):
            return f"agy long prompt: part {k} was not acknowledged ({res.get('status')}: {str(res.get('response') or res.get('error'))[:300]})", True
    last = results[-1]
    text = str(last.get("response") or "")
    if last.get("status") == "SUCCESS" and text.strip():
        return text, False
    return (str(last.get("error") or last.get("status") or "") + " " + text)[:2000].strip() or "agy long prompt: empty answer", True


# "ActionRequiredError: GPT-5.5 is not included in your weekly usage Buy credits or switch to a Grok
# model to continue." (2026-11-11). Credits are never bought: the plan waits, then the caller decides.
CURSOR_LIMIT = re.compile(r"not included in your (?:weekly )?usage|usage limit|rate limit|limit reached|quota|"
                          r"too many requests|\b429\b|buy credits|out of (?:usage|credits)", re.I)


def cursor_reset(text: str, now: datetime) -> datetime | None:
    """Reset time for a spent Cursor allowance: an ISO time when given, else +1 h."""
    if not CURSOR_LIMIT.search(text or ""):
        return None
    m = ISO_TIME.search(text)
    if m:
        try:
            return datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
        except ValueError:
            pass
    return now + timedelta(seconds=DEFAULT_PAUSE_S)


def _cursor_lane() -> str:
    """Check (and on first use make) the Cursor lane folder; '' when it is safe to run in."""
    d = CURSOR_DIR
    if str(d.resolve()).startswith(str(Path.home().resolve()) + os.sep):
        return f"cursor lane folder {d} is under HOME (Cursor would load ~/AGENTS.md); refusing"
    d.parent.mkdir(parents=True, exist_ok=True)
    d.mkdir(mode=0o700, exist_ok=True)
    (d / ".cursor").mkdir(mode=0o700, exist_ok=True)
    for p in (d, d / ".cursor"):
        st = p.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            return f"cursor lane folder {p} is not private to this user; refusing"
    cfg_path = d / ".cursor" / "cli.json"
    if not cfg_path.exists():
        fd = os.open(cfg_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"permissions": {"allow": [], "deny": CURSOR_DENY_ALL}}, fh)
    try:
        perms = json.loads(cfg_path.read_text()).get("permissions") or {}
    except (OSError, ValueError):
        perms = {}
    if perms.get("allow") or not set(CURSOR_DENY_ALL) <= set(perms.get("deny") or []):
        return "cursor lane settings must deny every tool and allow none; refusing"
    if {p.name for p in d.iterdir()} != {".cursor"} or {p.name for p in (d / ".cursor").iterdir()} != {"cli.json"}:
        return f"cursor lane folder {d} must hold only .cursor/cli.json; refusing"
    return ""


def _run_cursor(model: str, system: str, user: str) -> tuple[str, bool]:
    """(text, is_error) from one headless Cursor call in ask mode, every tool denied, prompt on stdin."""
    why = _cursor_lane()
    if why:
        return why, True
    if shared_agent_host():
        if model != "cursor/composer-2.5":
            return "not an included Composer model on this agent-host; refusing", True
        return _run_grok(model[len(CURSOR_PREFIX):], system, user, composer=True)
    rule = "Answer only from the text in this prompt. Do not use any tools, search, or browse."
    body = f"{system}\n\n---\n\n{user}" if system else user
    cmd = [CURSOR, "-p", "--output-format", "json", "--mode", "ask", "--sandbox", "enabled", "--trust",
           "--model", model[len(CURSOR_PREFIX):], "--workspace", str(CURSOR_DIR)]
    try:
        r = subprocess.run(cmd, input=f"{rule}\n\n{body}", capture_output=True, text=True, timeout=CALL_TIMEOUT_S,
                           cwd=str(CURSOR_DIR), env={k: v for k, v in os.environ.items()
                                                     if k not in ("CURSOR_API_KEY", "GROK_API_KEY", "XAI_API_KEY")})
    except subprocess.TimeoutExpired:
        return f"cursor timeout after {CALL_TIMEOUT_S}s", True
    out = r.stdout.strip()
    if out.startswith("{"):
        try:
            env = json.loads(out)
            text = str(env.get("result") or "")
            if not env.get("is_error") and text.strip():
                return text, False
            return (text or out)[:2000], True
        except ValueError:
            pass
    return (out or r.stderr.strip() or f"cursor exit {r.returncode} with no output")[:2000], True


_GROK_USAGE = threading.local()
GROK_SESSIONS = Path.home() / ".grok" / "sessions"


def _native_result_usage(data, expected_id, cwd):
    """Single-session CLI result. Even a cancelled run can have real metered turns."""
    if not isinstance(data,dict) or data.get("type") != "result":
        return None
    if not isinstance(expected_id,str) or not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",expected_id):
        return None
    # All four IDs are populated in the native v2 terminal result.
    if not (data.get("session_id")==data.get("sessionId")==expected_id
            and data.get("requestId")==data.get("request_id")
            and isinstance(data.get("requestId"),str)
            and re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",data["requestId"])
            and data.get("cwd")==str(Path(cwd).resolve())
            and type(data.get("num_turns")) is int and data["num_turns"] > 0):
        return None
    models, usage = data.get("modelUsage"), data.get("usage")
    if not isinstance(models,dict) or len(models)!=1 or not isinstance(usage,dict):
        return None
    model,row = next(iter(models.items()))
    if not (isinstance(model,str) and model.strip() and isinstance(row,dict)
            and type(row.get("modelCalls")) is int and row["modelCalls"]==data["num_turns"]):
        return None
    cost = 0
    for snake,alias,per_model in (
        ("input_tokens","inputTokens","inputTokens"),
        ("output_tokens","outputTokens","outputTokens"),
        ("cache_read_input_tokens","cacheReadTokens","cacheReadInputTokens"),
        ("cache_creation_input_tokens","cacheWriteTokens","cacheCreationInputTokens"),
    ):
        values=(usage.get(snake),usage.get(alias),row.get(per_model))
        if not all(type(v) is int and v>=0 for v in values) or len(set(values))!=1:
            return None
        cost += values[0]
    if type(usage.get("total_tokens")) is not int or cost<=0 or cost!=usage["total_tokens"]:
        return None
    return cost, usage["cache_read_input_tokens"], model


def _grok_usage(env_out: dict, t0: float, expected_id: str, exe: str) -> dict:
    """Bind accounting to this call. agent-host may store the session in its service."""
    empty = {"tokens": None, "uncached": None}
    if not isinstance(env_out, dict) or not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", expected_id):
        return empty
    ids = {env_out[k] for k in ("session_id","sessionId") if isinstance(env_out.get(k),str)}
    if ids != {expected_id}:
        return empty
    path = GROK_SESSIONS / str(GROK_CWD.resolve()).replace("/", "%2F") / expected_id / "usage.json"
    try:
        if path.is_symlink() or path.parent.is_symlink():
            return empty
        if path.is_file():
            if path.stat().st_mtime < t0 - 1:
                return empty
            record = json.loads(path.read_text())
        elif (observed := _native_result_usage(env_out,expected_id,GROK_CWD)) is not None:
            total,cached,_=observed
            return {"tokens":total,"uncached":total-cached}
        else:
            env = {k:v for k,v in os.environ.items() if k not in ("XAI_API_KEY","GROK_API_KEY","CURSOR_API_KEY")}
            proc = subprocess.run([exe,"usage",expected_id], capture_output=True, text=True,
                                  timeout=10, stdin=subprocess.DEVNULL, env=env)
            if proc.returncode:
                return empty
            record = json.loads(proc.stdout)
            updated = datetime.fromisoformat(str(record["updatedAt"]).replace("Z","+00:00"))
            if not updated.tzinfo or not t0-1 <= updated.timestamp() <= time.time()+5:
                return empty
        if record["sessionId"] != expected_id:
            return empty
        u = record["session"]
        total, cached = u.get("totalTokens"), u.get("cachedReadTokens",0)
        if type(total) is int and type(cached) is int and total > 0 and 0 <= cached <= total:
            return {"tokens":total,"uncached":total-cached}
    except (OSError, TypeError, ValueError, AttributeError, KeyError, OverflowError, subprocess.SubprocessError):
        pass
    return empty


def _ledger_path() -> Path:
    return STATE.with_name("grok-ledger.jsonl")


def _grok_ledger(ok: bool, limit: bool) -> None:
    u = getattr(_GROK_USAGE, "last", None) or {}
    row = {"at": _now().isoformat(timespec="seconds"), "ok": ok, "limit": limit,
           "tokens": u.get("tokens"), "uncached": u.get("uncached")}
    try:
        with _ledger_path().open("a") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        pass


def grok_report() -> dict:
    """What the ledger says about the X plan's Grok Build pool (owner 2026-10-19: "figure out
    those limits and plan around them"): tokens spent in each window before a limit, when each
    limit lifted, and use since the last reset."""
    try:
        rows = [json.loads(l) for l in _ledger_path().read_text().splitlines() if l.strip()]
    except OSError:
        rows = []
    windows, cur, limited = [], {"start": rows[0]["at"] if rows else None, "tokens": 0, "uncached": 0, "calls": 0}, False
    for r in rows:
        if r.get("limit"):
            if not limited:
                windows.append({**cur, "limit_at": r["at"]})
                limited = True
            continue
        if r.get("ok"):
            if limited:
                windows[-1]["back_at"] = r["at"]
                cur = {"start": r["at"], "tokens": 0, "uncached": 0, "calls": 0}
                limited = False
            cur["tokens"] += r.get("tokens") or 0
            cur["uncached"] += r.get("uncached") or 0
            cur["calls"] += 1
    return {"windows": windows, "since_reset": None if limited else cur, "limited_now": limited}


def _local_midnight(now: datetime) -> datetime:
    local = now.astimezone()
    return (local + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)


def _run_gemkey(model: str, system: str, user: str, max_tokens: int | None) -> tuple[str, bool, datetime | None]:
    """(text, is_error, pause the key until) from one Gemini API call through the provider guard. The guard decides
    whether the call may go at all; a full daily batch or an account stop pauses the key lane, never the subscription."""
    if not GEMKEY_ON:
        return "the Gemini key lane is off (PLAN_GEMKEY=0); refusing", True, None
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return "GEMINI_API_KEY is not loaded (source ~/.config/nv/env first); refusing", True, None
    import urllib.error
    import urllib.request
    sys.path.insert(0, str(Path.home() / "SaneApps/infra/SaneProcess/scripts"))
    from provider_guard import Denied, Gate, LedgerError, Reply, Wait
    now = _now()
    run = "plan-calls-gemkey-" + now.astimezone().strftime("%Y-%m-%d")
    name = model[len(GEMKEY_PREFIX):]
    try:
        gate = Gate(GEMKEY_ACCOUNT)
        gate.open_batch(run, planned=GEMKEY_BATCH, max_parallel=GEMKEY_CONCURRENT)
        body_text = f"{system}\n\n---\n\n{user}" if system else user
        ticket = gate.reserve(body_text.encode(), "pc-" + _input_hash(system, user)[:16], setting=f"plan-calls/{name}", run=run)
    except Wait as w:
        return f"Gemini key: provider guard says wait ({w.code})", True, now + timedelta(seconds=max(30.0, float(w.retry_after or 30)))
    except Denied as d:
        code = getattr(d, "code", "")
        if code in ("over_plan", "no_batch"):
            return f"Gemini key: today's batch of {GEMKEY_BATCH} is used ({code})", True, _local_midnight(now)
        if code in ("stopped", "account_stopped"):
            return f"Gemini key: provider guard stop ({d}); only the owner clears it", True, now + timedelta(hours=6)
        return f"Gemini key: provider guard refused this input ({code}: {str(d)[:160]}); refusing", True, None
    except LedgerError as e:
        return f"Gemini key: provider guard ledger unreadable ({e}); refusing", True, now + timedelta(hours=1)
    body = {"contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"maxOutputTokens": int(max_tokens or 8192)}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    req = urllib.request.Request(GEMKEY_URL.format(name), data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=CALL_TIMEOUT_S) as r:
            reply = Reply(http_status=r.status, body=json.load(r), headers=dict(r.headers), seconds=time.time() - t)
    except urllib.error.HTTPError as e:
        try:
            b = json.loads(e.read().decode() or "{}")
        except ValueError:
            b = None
        reply = Reply(http_status=e.code, body=b, headers=dict(e.headers), seconds=time.time() - t)
    except Exception as e:  # noqa: BLE001  network or timeout: the guard records it as technical
        reply = Reply(timed_out=True, stderr=f"{type(e).__name__}: {str(e)[:200]}", seconds=time.time() - t)
    res = gate.settle(ticket, reply)
    if res.cls == "ok":
        return res.text or "", False, None
    if res.cls == "blank":
        return "", False, None                      # chat() quarantines a blank
    if res.cls in ("refusal", "refused", "policy"):
        return f"prohibited_content (Gemini key, provider guard: {res.cause})", True, None
    if getattr(res, "account_stopped", False) or getattr(res, "run_stopped", False):
        return f"Gemini key: provider guard stopped after technical errors ({res.cause})", True, now + timedelta(hours=6)
    wait = float(res.retry_after or 60)
    return f"Gemini key: {res.cls} {res.cause}", True, (now + timedelta(seconds=wait)) if res.may_retry else None


LOCAL_EMBED_DEFAULT_URLS = ("http://10.77.0.2:11435", "http://100.125.21.57:11435")
_LOCAL_LAST_URL: str | None = None
_LOCAL_EMBED_LAST_URL: str | None = None


def _local_ollama_urls() -> list[str]:
    env_url = (os.environ.get("SANE_LOCAL_OLLAMA_URL") or "").strip().rstrip("/")
    urls = []
    for u in (env_url, _LOCAL_LAST_URL, *LOCAL_DEFAULT_URLS):
        if u and u not in urls:
            urls.append(u)
    return urls


def _local_embed_urls() -> list[str]:
    env_url = (os.environ.get("SANE_LOCAL_EMBED_URL") or "").strip().rstrip("/")
    urls = []
    for u in (env_url, _LOCAL_EMBED_LAST_URL, *LOCAL_EMBED_DEFAULT_URLS):
        if u and u not in urls:
            urls.append(u)
    return urls


def _local_num_ctx(system: str, user: str, num_predict: int) -> int:
    """Size KV cache to the prompt instead of reserving 16k on every tiny call (4x smaller KV on short prompts)."""
    est = (len(system) + len(user)) // 3 + num_predict
    if est <= 3500:
        return 4096
    if est <= 7500:
        return 8192
    return 16384


def _run_local(model: str, system: str, user: str, max_tokens: int | None) -> tuple[str, bool]:
    """Call Beelink SER8 (sane-local) Ollama over direct Gigabit cable (10.77.0.2:11434, Tailscale fallback).
    Supports optional @think suffix (e.g. local/gemma4:26b@think); defaults to think=False for fast JSON/text."""
    global _LOCAL_LAST_URL
    import urllib.error
    import urllib.request
    raw = model[len(LOCAL_PREFIX):]
    tag, _, mode = raw.partition("@")
    blocked_why = local_blocked_reason(tag)
    if blocked_why:
        return f"local model {tag} blocked on sane-local GPU: {blocked_why}", True
    think = mode == "think"
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": user})
    num_predict = int(max_tokens or (1536 if think else 1024))
    if think and num_predict < 1024:
        num_predict = 1024
    num_ctx = _local_num_ctx(system, user, num_predict)
    body = {
        "model": tag,
        "messages": msgs,
        "stream": False,
        "think": think,
        "options": {"temperature": 0, "num_predict": num_predict, "num_ctx": num_ctx},
    }
    data = json.dumps(body).encode("utf-8")
    last_err = "no local Ollama URL reachable"
    for base in _local_ollama_urls():
        req = urllib.request.Request(
            f"{base}/api/chat",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=CALL_TIMEOUT_S) as r:
                d = json.loads(r.read().decode("utf-8"))
            _LOCAL_LAST_URL = base
            content = ((d.get("message") or {}).get("content") or "").strip()
            return content, False
        except Exception as e:  # noqa: BLE001
            last_err = f"{base}: {type(e).__name__}: {str(e)[:160]}"
    return f"local Ollama error ({last_err})", True


def embed_local(texts: list[str], model: str = LOCAL_EMBED_MODEL, timeout: float = 30.0) -> list[list[float]]:
    """Generate 1024-dim local embeddings on sane-local ($0, private).
    Prefers the dedicated CPU llama-server sidecar (:11435) so embeddings never evict 18-19 GB GPU LLMs,
    falling back to Ollama /api/embed (:11434) if the sidecar is unavailable."""
    global _LOCAL_LAST_URL, _LOCAL_EMBED_LAST_URL
    import urllib.request
    last_err: Exception | None = None
    # 1. Try CPU-only sidecar (:11435, OpenAI /v1/embeddings) when using default embedding model
    if model == LOCAL_EMBED_MODEL:
        sidecar_data = json.dumps({"model": model, "input": texts}).encode("utf-8")
        for base in _local_embed_urls():
            req = urllib.request.Request(
                f"{base}/v1/embeddings",
                data=sidecar_data,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=min(timeout, 10.0)) as r:
                    d = json.loads(r.read().decode("utf-8"))
                rows = sorted(d["data"], key=lambda x: x.get("index", 0))
                _LOCAL_EMBED_LAST_URL = base
                return [list(row["embedding"]) for row in rows]
            except Exception as e:  # noqa: BLE001
                last_err = e
    # 2. Fallback to Ollama /api/embed (:11434)
    data = json.dumps({"model": model, "input": texts, "options": {"num_ctx": 2048}}).encode("utf-8")
    for base in _local_ollama_urls():
        req = urllib.request.Request(
            f"{base}/api/embed",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read().decode("utf-8"))
            _LOCAL_LAST_URL = base
            return list(d["embeddings"])
        except Exception as e:  # noqa: BLE001
            last_err = e
    raise RuntimeError(f"embed_local failed: {last_err}")


def _run_muse(prompt: str, deadline: float | None = None) -> tuple[str, bool]:
    """One Muse job through the runner queue. A busy runner is waited on, never failed:
    the call waits up to an hour for its queued job (MUSE_WORKERS run at once)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from muse_client import submit, wait
    if _runner_heartbeat_age() > RUNNER_DOWN_S:
        return f"{RUNNER_DOWN}: heartbeat silent over {RUNNER_DOWN_S}s", True
    with _slot("muse", MUSE_CONCURRENT, deadline):
        jid = submit(prompt, effort=MUSE_EFFORT, timeout=CALL_TIMEOUT_S, tag="plan")
        res = wait(jid, timeout=CALL_TIMEOUT_S + 3600, require_runner=False)
    err = str(res.get("error") or "")
    if err:
        return (err + " " + str(res.get("stderr_tail") or ""))[:2000], True
    return _undouble(str(res.get("answer") or "")), False


def _undouble(text: str) -> str:
    """Muse models often send a short answer twice in one turn and the program prints both (20 Nov 2026). An answer
    that is exactly the same text twice is cut to one copy; anything else is returned untouched."""
    from muse_exec import undouble
    return undouble(text)


def _run_muse_named(model: str, prompt: str, deadline: float | None = None) -> tuple[str, bool]:
    """(text, is_error) from one call to a named Muse model ("muse/<id>[@effort]") through muse_exec.py."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import muse_exec
    name, _, effort = model[len(MUSE_PREFIX):].partition("@")
    try:
        with _slot("muse", MUSE_CONCURRENT, deadline):
            return muse_exec.ask_muse(name, effort or MUSE_NAMED_EFFORT, timeout_s=CALL_TIMEOUT_S, screen=False)(prompt), False
    except _SlotTimeout:
        raise
    except Exception as e:  # noqa: BLE001  muse_exec raises on every failure; the router reports it as an error reply
        return str(e)[:2000], True


def will_not_send(model: str, messages: list) -> str | None:
    """Why chat() would answer with a refusal made on this Mac, sending nothing, or None when it would send.
    For callers that wrap chat() in the provider guard: ask this BEFORE reserving a guard ticket. A local refusal
    ("plan paused", "screened", "not a plan model") handed to the guard as if the provider had said it is filed as an
    unrecognised reply and the input is set aside (19 Nov 2026: one SaneCite text on agy:owner; and four real Muse
    answers were filed as blank the same evening for a like reason). Nothing here calls a model."""
    if plan_of(model) is None:
        if BANNED_MODEL.search(model or ""):
            return f"refused: {model}. {BANNED_WHY}"
        return f"not a plan model: {model}"
    system, user = _split(messages)
    why = _screen(model, system, user)
    if why:
        return f"screened: {why}"
    until = blocked_until(model, _now())
    if until:
        return f"plan held or paused until {until.isoformat()}"
    if plan_of(model) in ("agy", "claude", "cursor") and not desktop_session():
        return "needs the Mini desktop session (run the job under gui-run.sh)"
    return None


def chat(model: str, messages: list, max_tokens: int | None = None, _spill: bool = True,
         _max_wait: float | None = None, direct: bool = False) -> dict:
    """vendor_call-shaped result: {"content", "ms"} or {"error", "ms"}; "door" names another plan's
    door when that one answered.

    Try another eligible route to the same model before waiting. Return PAUSED
    if the wait exceeds the configured deadline."""
    plan = plan_of(model)
    if plan is None:
        if BANNED_MODEL.search(model or ""):
            return {"error": f"refused: {model}. {BANNED_WHY}", "ms": 0}
        return {"error": f"not a plan model: {model}", "ms": 0}
    _spill = bool(_spill and SPILL and not direct)
    if plan == "gemkey" and _spill and model in GEMKEY_SUB:
        # Only the caller that named the key can spend its existing guarded allowance.
        if desktop_session():
            sub = chat(GEMKEY_SUB[model], messages, max_tokens, _spill=False, _max_wait=0, direct=True)
            if "content" in sub:
                return {**sub, "answered_by": GEMKEY_SUB[model]}
            if not str(sub.get("error", "")).startswith(PAUSED):
                return sub
        result = chat(model, messages, max_tokens, _spill=False, _max_wait=_max_wait, direct=True)
        return {**result, "door": model} if "content" in result else result
    system, user = _split(messages)
    why = _screen(model, system, user)
    if why:
        return {"error": f"screened: {why}; refusing", "ms": 0}
    key = pause_key(model)
    t0 = time.time()
    deadline = t0 + (MAX_WAIT_S if _max_wait is None else _max_wait)
    tried: set = set()
    # One blank from Claude, Grok, Cursor, agy or a local model is usually a dropped stream, not a refusal
    # (provider-refusal-claude-64e2ca8c, 15 Dec 2026: a plain Gregory of Nazianzus brief). Muse blanks stay
    # one-strike: its account was restricted after a blanked input was resent (5 Nov 2026).
    blank_retries = 0 if plan == "muse" else 1
    refresh_meters()
    if _spill and DOORS.get(model):
        r = _second_door(model, messages, max_tokens, 0.0, tried)
        if r:
            return r
    while True:
        now = _now()
        until = blocked_until(model, now)
        if until:
            wait = (until - now).total_seconds() + 30
            r = _second_door(model, messages, max_tokens, wait, tried) if _spill else None
            if r:
                return r
            is_hold = not paused_until("muse/runner" if model == MUSE_MODEL else key, now)
            if (is_hold and wait > HOLD_MAX_WAIT_S) or time.time() + wait > deadline:
                why = "" if not is_hold else f" (meter at {HOLD_PCT:.0f}% or more, or active reservation)"
                return {"error": f"{PAUSED}: {key} until {until.isoformat()}{why}", "ms": int((time.time() - t0) * 1000)}
            _sleep(wait)
            continue
        wait = _budget_wait(plan, now, model)
        if wait:
            r = _second_door(model, messages, max_tokens, wait, tried) if _spill else None
            if r:
                return r
            if (HOLD_MAX_WAIT_S <= 0 and wait > 0) or time.time() + wait > deadline:
                return {"error": f"{PAUSED}: {plan} budget", "ms": int((time.time() - t0) * 1000)}
            _sleep(wait)
            continue
        try:
            if plan == "claude":
                with _slot("claude", CLAUDE_CONCURRENT, deadline):
                    text, is_err = _run_claude(model, system, user)
                reset = claude_reset(text, _now()) if is_err else None
            elif plan == "codex":
                with _slot("codex", 1, deadline):
                    text, is_err = _run_codex(system, user)
                reset = _now() + timedelta(seconds=DEFAULT_PAUSE_S) if is_err and text == "Codex usage limit" else None
            elif plan == "grok":
                with _slot("grok", GROK_CONCURRENT, deadline):
                    text, is_err = _run_grok(model, system, user)
                reset = grok_reset(text, _now()) if is_err else None
                _grok_ledger(ok=not is_err, limit=bool(reset))
            elif plan == "agy":
                with _slot("agy", AGY_CONCURRENT, deadline):
                    text, is_err = _run_agy(model, system, user)
                reset = agy_reset(text, _now()) if is_err and "refusing" not in text else None
            elif plan == "cursor":
                with _slot("cursor", CURSOR_CONCURRENT, deadline):
                    text, is_err = _run_cursor(model, system, user)
                reset = cursor_reset(text, _now()) if is_err and "refusing" not in text else None
            elif plan == "gemkey":
                with _slot("gemkey", GEMKEY_CONCURRENT, deadline):
                    text, is_err, reset = _run_gemkey(model, system, user, max_tokens)
            elif plan == "local":
                with _slot("local", LOCAL_CONCURRENT, deadline):
                    text, is_err = _run_local(model, system, user, max_tokens)
                reset = None
            else:
                prompt = f"{system}\n\n---\n\n{user}" if system else user
                text, is_err = (_run_muse_named(model, prompt, deadline) if model.startswith(MUSE_PREFIX)
                                else _run_muse(prompt, deadline))
                reset = muse_reset(text, _now()) if is_err else None
                if is_err and text.startswith(RUNNER_DOWN):  # launchd restarts it; wait, don't fail
                    reset = _now() + timedelta(minutes=10)
        except _SlotTimeout as exc:
            r = _second_door(model, messages, max_tokens, float("inf"), tried) if _spill else None
            return r or {"error": f"{PAUSED}: {exc}", "ms": int((time.time() - t0) * 1000)}
        except FileNotFoundError:
            # A missing executable is local and recoverable, no provider accepted this call.
            return {"error": f"{PAUSED}: {plan} unavailable", "ms": int((time.time() - t0) * 1000)}
        auth = is_err and bool(AUTH_FAIL.search(text))
        if auth:
            reset = _now() + timedelta(seconds=AUTH_PAUSE_S)
        refused_locally = is_err and text.endswith("; refusing")  # lane folder check: the plan never ran it
        if not (is_err and text.startswith(RUNNER_DOWN)) and not auth and not refused_locally:
            _record_call(plan, _now())  # soft budget: concurrent callers may overshoot by a few
        if is_err and (REFUSAL.search(text or "") or refused_locally):
            reset = None  # policy and safety errors always take precedence over retries
        if reset:
            if reset <= _now():
                reset = _now() + timedelta(seconds=60)
            pause_target = "muse/runner" if text.startswith(RUNNER_DOWN) and model == MUSE_MODEL else plan if auth else key
            pause(pause_target, reset, text)  # a dead queue does not block named Muse CLI models
            if _max_wait == 0:
                return {"error": f"{PAUSED}: {pause_target} until {reset.isoformat()}",
                        "ms": int((time.time() - t0) * 1000)}
            print(f"plan_calls: {pause_target} {'login failed' if auth else 'usage window spent'}; waiting until "
                  f"{reset.isoformat()}", file=sys.stderr, flush=True)
            continue
        ms = int((time.time() - t0) * 1000)
        blank = not is_err and not (text or "").strip()
        if blank and blank_retries > 0:  # retry once before treating a blank as a refusal
            blank_retries -= 1
            print(f"plan_calls: {model} returned an empty reply; retrying once before quarantine", file=sys.stderr, flush=True)
            continue
        # Our own Ollama box has no account to protect and no content filter, so a blank there is a technical
        # failure (model loading, RAM pressure, a reply spent on thinking), never a refusal. 7-15 Dec 2026 it
        # quarantined 'ping', 'JSON now.' and 'God is love' for good (provider-refusal-local-*), each with an
        # alert asking for a trigger that did not exist.
        if blank and plan == "local":
            return {"error": f"{plan} call failed: {model} returned an empty reply twice (not quarantined: local model)",
                    "ms": ms}
        if (is_err and REFUSAL.search(text or "")) or blank:
            _quarantine(_family(model), _input_hash(system, user), model, text or "empty reply", user)
            return {"error": f"{plan} refused or blanked this input; quarantined, never resent: {(text or 'empty reply')[:200]}; refusing", "ms": ms}
        if is_err:
            error = {"error": f"{plan} call failed: {text[:300]}", "ms": ms}
            if _spill and _retryable(error):
                return _second_door(model, messages, max_tokens, float("inf"), tried) or error
            return error
        return {"content": text, "ms": ms}


def chat_any(models: list[str] | tuple[str, ...], messages: list, max_tokens: int | None = None,
             *, independent_of=()) -> dict:
    """One bounded pass over the job's approved, interchangeable text models.

    The first model is normal. Prefer a different included pool on the same
    plan when it has room, then independent plans ranked by load and usage.
    No new provider is implied by membership in a subscription. Named judges
    should continue to use chat(..., direct=True). No metered keys or mixing
    private local prompts with external providers.
    """
    if not isinstance(models, (list, tuple)) or not models or any(not isinstance(m, str) for m in models):
        return {"error": "expected an explicit list of approved text models; refusing", "ms": 0}
    plans = {plan_of(m) for m in models}
    if None in plans or "gemkey" in plans or ("local" in plans and len(plans) > 1):
        return {"error": "unknown, metered or mixed private and hosted routes; refusing", "ms": 0}
    excluded = {_family_id(m) for m in ([independent_of] if isinstance(independent_of, str) else independent_of)}
    approved = [m for m in dict.fromkeys(models if SPILL else models[:1]) if _family_id(m) not in excluded]
    if not approved:
        return {"error": "no approved independent family; refusing", "ms": 0}
    started = time.time()
    primary = models[0]
    system, user = _split(messages)
    if primary in approved:
        why = _screen(primary, system, user)
        if why:
            return {"error": f"screened: {why}; refusing", "ms": 0}
    refresh_meters()
    ranked = pick(approved)
    def rank(row):
        model, _, room, _ = row
        busy, cap = slot_load(plan_of(model))
        # Prefer the usual agent until it is busy, low or has no current
        # reading. A stable sort retains pick's order between equal peers.
        return (_low(room), room is None, busy * 2 >= cap, model != primary,
                plan_of(model) != plan_of(primary))
    attempts = []
    for model, ready, _, note in sorted(ranked, key=rank):
        if not ready:
            attempts.append({"model": model, "skip": note})
            continue
        if plan_of(model) in ("agy", "claude", "cursor") and not desktop_session():
            attempts.append({"model": model, "skip": "desktop unavailable"})
            continue
        result = chat(model, messages, max_tokens, _spill=False, _max_wait=0, direct=True)
        attempts.append({"model": model, "result": "answered" if "content" in result else
                         "unavailable" if _retryable(result) else "stopped"})
        if "content" in result or not _retryable(result):
            result.update(attempts=attempts, ms=int((time.time() - started) * 1000))
            if "content" in result:
                result["answered_by"] = model
                if model != primary:
                    result["door"] = model
            return result
    return {"error": f"{PAUSED}: no approved text model available", "attempts": attempts,
            "ms": int((time.time() - started) * 1000)}


def probe(plan: str = "grok") -> str:
    """One tiny call, only while the ledger says the Grok pool is spent and its pause has run
    out, so the hour it comes back is recorded (fathers_watch runs this every 15 min). Never
    waits: a spent pool just re-pauses."""
    global MAX_WAIT_S
    if plan != "grok" or not grok_report()["limited_now"]:
        return "not limited"
    if paused_until(plan):
        return f"paused until {paused_until(plan).isoformat()}"
    old, MAX_WAIT_S = MAX_WAIT_S, 0
    try:
        r = chat(GROK_LANE_MODEL, [{"role": "user", "content": 'Reply with exactly: {"ok": true}'}])
    finally:
        MAX_WAIT_S = old
    return "back" if r.get("content") else f"still limited: {str(r.get('error'))[:120]}"


def status() -> dict:
    now = _now()
    with _state() as s:
        snap = json.loads(json.dumps(s))
    out = {"at": now.isoformat(timespec="seconds")}
    for plan in PLANS:
        p = snap.get(plan, {})
        raw = p.get("paused_until")
        live = bool(raw) and datetime.fromisoformat(raw) > now
        calls = p.get("calls", [])
        out[plan] = {"paused_until": raw if live else None, "why": p.get("why") if live else None,
                     "calls_last_hour": sum(t > now.timestamp() - 3600 for t in calls),
                     "calls_last_day": sum(t > now.timestamp() - 86400 for t in calls),
                     "budget_hour_day": list(budgets(plan)), "calls_total": p.get("calls_total", 0)}
        groups = {k: v.get("paused_until") for k, v in snap.items() if k.startswith(plan + "/") and isinstance(v, dict)
                  and v.get("paused_until") and datetime.fromisoformat(v["paused_until"]) > now}
        if groups:
            out[plan]["model_pauses"] = groups  # e.g. agy/gemini spent while agy/claude still answers
        # Watchers read these before calling flat calls a stall (Spark's babysitter, 15 Nov 2026: claude calls_total
        # flat for 5 h was the 90% meter hold and the spent daily budget, not a fault).
        held = hold_until(plan, now)
        out[plan]["held_until"] = held.isoformat(timespec="seconds") if held else None
        out[plan]["hold_pct"] = HOLD_PCT
        out[plan]["budget_wait_s"] = round(_budget_wait(plan, now))
        m, reading = _reading(plan, now)
        out[plan]["meter_health"] = reading
        busy, capacity = slot_load(plan)
        out[plan]["slots"] = {"pool": _pool(plan), "busy": busy, "capacity": capacity}
        if m:
            out[plan]["meter"] = m
        try:
            names = sorted(f.stem for f in METER_DIR.glob(f"{plan}-*.json"))
        except OSError:
            names = []
        if plan == "agy":
            names = sorted(set(names) | set(AGY_NAMES))
        groups = {k: _reading(k, now) for k in names}
        if groups:
            out[plan]["group_meter_health"] = {k: h for k, (_, h) in groups.items()}
            out[plan]["group_meters"] = {k: v for k, (v, _) in groups.items() if v}
        if plan == "agy":
            live = ("agy-gemini", "agy-claude")
            states = {groups[k][1] for k in live}
            out[plan]["meter_health"] = next(iter(states)) if len(states) == 1 else "partial"
            holds = {k: hold_until(k, now) for k in live}
            out[plan]["group_held_until"] = {k: t.isoformat(timespec="seconds") if t else None
                                             for k, t in holds.items()}
            if all(holds.values()):
                out[plan]["held_until"] = min(holds.values()).isoformat(timespec="seconds")
    if snap.get("second_door"):
        out["second_door_calls"] = snap["second_door"]
    return out


def _clock(ts: float) -> str:
    d = datetime.fromtimestamp(ts, ZoneInfo("America/New_York"))
    day = "" if d.date() == datetime.now(ZoneInfo("America/New_York")).date() else d.strftime("%a ")
    return day + d.strftime("%I:%M %p").lstrip("0")


def table() -> str:
    """status() in plain English: one line per plan, then where each second door would send a call now."""
    now = _now()
    st = status()
    lines = ["Plans at " + _clock(now.timestamp()) + " ET"]
    for plan in PLANS:
        p = st[plan]
        hour, day = p["budget_hour_day"]
        over = _budget_wait(plan, now)
        held = datetime.fromisoformat(p["held_until"]) if p.get("held_until") else None
        if p["paused_until"]:
            state = "spent until " + _clock(datetime.fromisoformat(p["paused_until"]).timestamp())
        elif held:
            state = f"HELD until {_clock(held.timestamp())} (meter at {HOLD_PCT:.0f}% or more, or active reservation)"
        elif over:
            state = "at our own limit until " + _clock(now.timestamp() + over)
        else:
            state = "room now"
        slots = p["slots"]
        if state == "room now":
            if slots["busy"] >= slots["capacity"]:
                state = "all slots busy"
            elif plan == "agy":
                state = "see separate pools"
            elif p["meter_health"] != "fresh":
                state = f"{p['meter_health']} meter, call cap applies"
        bits = [f"{plan:7s} {state}", f"{slots['pool']} slots {slots['busy']}/{slots['capacity']} busy", f"{p['calls_last_hour']} of {hour} calls this hour, {p['calls_last_day']} of {day} today"]
        for k, w in sorted((p.get("meter") or {}).items()):
            if k != "_at":
                bits.append(f"plan meter {k.replace('_', ' ')} {w['used_percentage']:.0f}% used"
                            + (f", resets {_clock(w['resets_at'])}" if w["resets_at"] else ""))
        for g, m in sorted((p.get("group_meters") or {}).items()):
            bits.append(g + " " + p["group_meter_health"][g] + " " + ", ".join(f"{k.replace('_', ' ')} {w['used_percentage']:.0f}% used (resets {_clock(w['resets_at'])})"
                                            for k, w in sorted(m.items()) if k != "_at")
                        + (" HELD" if hold_until(g, now) else " HIGH" if tight(g, now) else ""))
        if p.get("group_meters") and not p.get("meter"):
            bits.append("meters read " + _clock(max(m["_at"] for m in p["group_meters"].values())))
        elif p.get("meter"):
            bits.append(f"meter read {_clock(p['meter']['_at'])}" + (" (HIGH: background calls take a second door)" if tight(plan, now)
                                                                    else " (well under pace: background budget raised)" if spare(plan, now) else ""))
        else:
            bits.append("no meter: this plan reports only when it is spent")
        for k, v in sorted((p.get("model_pauses") or {}).items()):
            bits.append(f"{k} spent until {_clock(datetime.fromisoformat(v).timestamp())}")
        lines.append("; ".join(bits))
    lines.append("Second doors (same model on another plan; used only when the own plan would wait or its meter is high):")
    for m in sorted(DOORS):
        door, why = route(m, now)
        lines.append(f"  {m:28s} -> {door}  ({why})")
    for k, v in sorted((st.get("second_door_calls") or {}).items()):
        lines.append(f"  answered through a second door so far: {k}: {v}")
    lines += outside_lines()
    return "\n".join(lines)


def outside_lines() -> list[str]:
    """Resources this file does not route, so a model-work inventory never misses them (owner 18 Nov 2026: "why I have
    to continually remind you what tools we have"). How to call each: SaneProcess docs/AI_RESOURCES.md."""
    out = ["Outside these plans (how to call each: ~/SaneApps/infra/SaneProcess/docs/AI_RESOURCES.md):"]
    try:
        sys.path.insert(0, str(Path.home() / "SaneApps/infra/SaneProcess/scripts"))
        from provider_guard.gate import Gate, build_state
        g = Gate("gemini:owner")
        stops = g.active_stops(build_state(g.ledger.read()))
        state = ("STOPPED by the provider guard (" + "; ".join(f"{x.get('stop_id')}: {str(x.get('why'))[:80]}" for x in stops)
                 + "); only the owner clears it, so ask him in one line") if stops else "room now"
    except Exception as e:  # noqa: BLE001  the table must still print
        state = f"guard state unreadable ({type(e).__name__})"
    out.append(f"  gemini-api  GEMINI_API_KEY (sane-env; paid tier on Google credits, hard cap $45 a month), model gemini-3.8-flash, every call through provider_guard "
               f"account gemini:owner: {state}. Explicit requests only. chat('gemini-api/gemini-3.8-flash') "
               f"tries the subscription first; direct=True only for exact settings")
    # Live Beelink SER8 (sane-local) local GPU check ($0, private, direct Gigabit cable)
    local_state = "offline"
    try:
        import urllib.request
        for base in _local_ollama_urls():
            try:
                with urllib.request.urlopen(f"{base}/api/tags", timeout=1.5) as r:
                    tags = [m.get("name", "") for m in json.loads(r.read().decode()).get("models", [])]
                local_state = f"online at {base} ({len(tags)} models: {', '.join(tags)})"
                break
            except Exception:
                continue
    except Exception:
        pass
    out.append(
        f"  local       Beelink SER8 AMD 780M GPU ($0, 100% private, works from plain ssh): {local_state}. "
        f"Verified 6-7 Dec 2026: chat('local/gemma4:26b' or 'local/gemma4:26b@think'), chat('local/qwen3-vl:8b'), "
        f"chat('local/inkling-2-mini:latest') [coding default, 3/3 x 3 runs, ~15 tok/s], embed_local() [qwen3-embedding:0.6b]."
    )
    out.append("  From ssh, claude, cursor and agy calls need the Mini desktop session: run the job under "
               "SaneProcess scripts/mini/gui-run.sh (an agy Gemini call outside it goes to the key). muse works from plain ssh or nohup.")
    return out


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "status":
        print(json.dumps(status()))
        return 0
    if cmd == "table":
        refresh_meters()
        print(table())
        return 0
    if cmd == "pick" and len(argv) > 2:
        refresh_meters()
        for m, is_open, room, note in pick(argv[2:]):
            print("%-30s %-9s %-22s %s" % (m, "open" if is_open else "waiting", "no meter" if room is None else "%.0f%% of its window left" % room, note))
        return 0
    if cmd == "select-roles":
        refresh_meters()
        roles = select_roles()
        if len(argv) > 2 and argv[2] == "--env":
            import shlex
            for k in ("drafter", "checkers", "readers", "referee", "note"):
                print(f"SEL_{k.upper()}={shlex.quote(roles[k])}")
        elif len(argv) > 2 and argv[2] == "--fits" and len(argv) > 5:
            return 0 if roles_fit(argv[3], argv[4], argv[5]) else 1
        else:
            print(json.dumps(roles, indent=2))
        return 0
    if cmd == "select-pairs":
        refresh_meters()
        mode = argv[2] if len(argv) > 2 else "--json"
        if mode == "--is-open" and len(argv) > 3:
            parts = [x.strip() for x in argv[3].split(",") if x.strip()]
            return 0 if (len(parts) >= 2 and pair_open(parts)) else 1
        checkers = select_pairs(CALIBRATED_CHECKER_PAIRS, limit=3)
        readers = select_pairs(CALIBRATED_READER_PAIRS, limit=3)
        if mode == "--checkers":
            for row in checkers:
                print(row["pair"])
            return 0
        if mode == "--readers":
            for row in readers:
                print(row["pair"])
            return 0
        print(json.dumps({"checkers": checkers, "readers": readers}, indent=2))
        return 0
    if cmd == "meters":
        print(json.dumps(refresh_meters(force=True)))
        return 0
    if cmd == "route" and len(argv) > 2:
        print("%s (%s)" % route(argv[2]))
        return 0
    if cmd == "probe":
        print(probe(argv[2] if len(argv) > 2 else "grok"))
        return 0
    if cmd == "grok-report":
        print(json.dumps(grok_report(), indent=1))
        return 0
    if cmd == "smoke":
        models = argv[2:] or [MUSE_MODEL, "claude-haiku-5-5"]
        ok = True
        for m in models:
            r = chat(m, [{"role": "user", "content": 'Reply with exactly this JSON and nothing else: {"ok": true}'}])
            good = '"ok": true' in (r.get("content") or "").replace('"ok":true', '"ok": true')
            ok &= good
            print(f"{m}: {'ok' if good else 'FAIL'} {r.get('ms')} ms {r.get('error', '')[:200]}")
        return 0 if ok else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
