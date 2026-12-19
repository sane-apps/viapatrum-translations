#!/usr/bin/env python3
"""Jev cross-check for filed Bible-allusion certainty (TypeSafe reviewer lane).

For each added_allusion in a book's English JSON, asks Jev whether the locked
source quotes, echoes, or merely resembles the verse, and reports agreement
with the filed certainty. Advisory only: mismatches go to a stronger reviewer,
never auto-decide.

Routing: Cloudflare Workers AI (`typesafe/jev`) first so Jev rides existing
CF usage instead of separate TypeSafe spend; direct api.typesafe.ai only as
fallback when TYPESAFE_API_KEY is set (one stderr note per process).
Needs CF_TOKEN/CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID for the CF path.

Usage: python3 scripts/jev_review.py <book-slug> [--all] [--max N]
Exit 0 with a MISMATCHES count line; prints one verdict line per allusion.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.typesafe.ai/v1/systemone"
SUBQ_API = "https://api.subq.ai/v1/systemone"
# Optimal default (owner order 2026-12-02; Dec 11 2026 Snap 1.3 recal: outputs/viapatrum/subq-snap13-recal-20261211/REPORT.md):
# Cloudflare ended Startup grant coverage for Workers AI effective Dec 1, 2026 (our $2,500 Tier-3 cap ran out Oct 23),
# so @cf/cloudflare/clef now bills $0.24/1M cash to the card. SubQ retired subq-snap-1.2 on Dec 7 (silently aliasing it
# to subq-snap-1.3). SubQ Snap 1.3 ($0.04/1M, $0 output) still has 0 high-confidence opposite errors on jev_cite_eval
# (175 items, seed 11 --near), though recall fell (POS_DIRECT 56%, NEG_NEAR 52%). Set JEV_MODEL=typesafe/jev
# ($0.042/1M, 95% NEG_NEAR) for strict same-chapter near-verse sweeps. Never default to card-billed @cf/cloudflare/clef.
CF_MODEL = os.environ.get("JEV_MODEL", "subq-snap-1.3")

# Confidence bars per model:
# - snap (2026-12-11 bench on subq-snap-1.3): jev_cite_eval 0 opposite errors at >=0.60/0.80/0.85/0.90 (bars stay safe);
#   referee (160 findings) 80-90% bin became overconfident (77.5% noul / 73.2% choice vs 85.7% on 1.2) while 90-100% stays
#   calibrated (93.5% noul / 92.5% choice), so referee auto-routing uses <=0.10/>=0.90 and >=90% recall pre-filter uses p>=0.20.
# - jev / clef (2026-10-13 bench, outputs/clef-bench-20261013/).
BARS = {
    "snap": {"auto_accept": 0.80, "verify": 0.85, "backfill": 0.90, "text_match": 0.60, "agree": 0.50, "hold": 0.85},
    "jev": {"auto_accept": 0.8, "verify": 0.85, "backfill": 0.9, "text_match": 0.6, "agree": 0.5, "hold": 0.9},
    "clef": {"auto_accept": 0.6, "verify": 0.65, "backfill": 0.75, "text_match": 0.45, "agree": 0.4, "hold": 0.5},
}


def bar(name, model=None):
    """Confidence bar `name` for the model that answered (defaults to the configured CF_MODEL).

    Matched on the model family, never on the "subq" vendor prefix. BARS["snap"] was measured on
    SubQ Snap's Decisions-API probabilities (/v1/systemone returns a probability per option plus
    `confidence`, computed by the model). SubQ Savant cannot answer that endpoint at all
    ("Unknown model", HTTP 422), so a Savant seat gets its `confidence` from a json_schema field the
    model writes as text. That number is not the same quantity, so it does not inherit these bars:
    refuse until Savant bars are measured on jev_cite_eval the way Snap's were.
    """
    m = (model or CF_MODEL or "").lower()
    if "savant" in m:
        if "savant" not in BARS:
            raise SubQModelRefused(
                "%s has no confidence bars on record. BARS['snap'] was measured on Snap's "
                "Decisions-API probabilities and does not transfer to Savant's self-reported "
                "json_schema confidence; bench jev_cite_eval on Savant and add BARS['savant'] first." % m)
        return BARS["savant"][name]
    if "snap" in m or "subq" in m:
        return BARS["snap"][name]
    return BARS["clef" if "clef" in m else "jev"][name]
# SubQ version guard (2026-12-11). SubQ silently serves retired Snap ids with the current model AND echoes the requested
# id back in body["model"] (probe 2026-12-11: 1.2, 1.1 and preview all return their own name with probabilities
# identical to 1.3). A reroute is therefore not visible in the response, so retired ids are refused before the call,
# and a Snap id with no calibration on record is refused too (a new release must be recalibrated first).
SUBQ_RETIRED = {"subq-snap-1.2": "2026-12-07", "subq-snap-1.1": "2026-12-07", "subq-snap-preview": "2026-12-07"}
SUBQ_CALIBRATION = {
    "subq-snap-1.3": "snap1.3-recal-2026-12-11 (outputs/viapatrum/subq-snap13-recal-20261211/REPORT.md; "
                     "SaneCite v3.3 gold 138/150, auditor tier)",
}
SUBQ_STAMP_LEDGER = Path(os.environ.get(
    "SUBQ_STAMP_LEDGER",
    str(Path.home() / "SaneApps/outputs/model-routing-20261210/ledger/subq-run-stamps.jsonl")))
_stamped = set()


class SubQModelRefused(RuntimeError):
    """Requested a retired or uncalibrated SubQ Snap id, or the response named a different model."""


def subq_check_model(model):
    """Fail loud before any call on a retired or uncalibrated Snap id."""
    m = (model or "").strip()
    if m in SUBQ_RETIRED:
        raise SubQModelRefused("%s was retired by SubQ on %s and is silently served by a newer model; request a "
                               "current id (calibrated: %s)" % (m, SUBQ_RETIRED[m], ", ".join(sorted(SUBQ_CALIBRATION))))
    # Every SubQ id, not just Snap: subq-savant-* used to skip this gate entirely because the check was
    # written when Snap was the only SubQ reader here (docs audit, 2026-12-12).
    if m.startswith("subq-") and m not in SUBQ_CALIBRATION:
        raise SubQModelRefused("%s has no calibration on record; recalibrate before production use" % m)
    return m


def _subq_stamp(requested, body):
    """Version stamp: requested id, returned id, date, calibration. Raises if SubQ names a different model."""
    returned = body.get("model") if isinstance(body, dict) else None
    if returned and returned != requested:
        raise SubQModelRefused("SubQ answered %s with model %s" % (requested, returned))
    if requested in _stamped:
        return
    _stamped.add(requested)
    import datetime
    import socket
    row = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(), "pid": os.getpid(), "script": Path(sys.argv[0]).name if sys.argv else "",
        "requested": requested, "returned": returned, "calibration": SUBQ_CALIBRATION.get(requested),
        "served_visible": False,  # SubQ echoes the requested id; the actual served version is not exposed
    }
    try:
        SUBQ_STAMP_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with open(SUBQ_STAMP_LEDGER, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError as e:
        print("SUBQ-STAMP-LEDGER-WRITE-FAILED: %s" % e, file=sys.stderr)

DEFAULT_ACCOUNT = "2c267ab06352ba2522114c3081a8c5fa"
TIMEOUT = 25

_fallback_noted = False


class JevSpendRefused(RuntimeError):
    """spend_guard refused this Workers AI call. Don't fall back to another paid path."""


def _spend_gate(state, questions):
    """Owner hold, daily cap and hourly ceiling before a Workers AI call; fails closed. This path had no gate until
    Nov 7, 2026, so the off switch and caps didn't cover it."""
    try:
        here = str(Path(__file__).resolve().parent)  # jev_sweep_all imports this module as scripts.jev_review
        if here not in sys.path:
            sys.path.insert(0, here)
        import spend_guard
        chars = len(json.dumps([state, questions], default=str))
        ok, why = spend_guard.reserve("jev_review", spend_guard.estimate_usd(chars, 1000))
    except Exception as e:  # noqa: BLE001
        ok, why = False, f"spend guard unavailable: {type(e).__name__}: {e}"[:200]
    if not ok:
        raise JevSpendRefused(f"cf spend guard refused: {why}")


# docs.subq.ai/using-the-api/make-a-decision: "Retry 429 and 5xx with backoff. Fix a 400 or 422 before
# resending; a retry won't change it." docs.subq.ai/using-the-api/rate-limits: a 429 carries no Retry-After
# and no x-ratelimit-* header, "so time retries in your client", with "exponential backoff and jitter".
# The Decisions API error list adds 529 (overloaded_error) -> "back off and retry".
RETRY_STATUS = (429, 500, 502, 503, 504, 529)
RETRY_ATTEMPTS = int(os.environ.get("JEV_RETRY_ATTEMPTS", "5"))


def _post(url, payload, token):
    data = json.dumps(payload).encode()
    for attempt in range(RETRY_ATTEMPTS):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS or attempt == RETRY_ATTEMPTS - 1:
                raise
        except urllib.error.URLError:
            if attempt == RETRY_ATTEMPTS - 1:
                raise
        time.sleep(min(60, 2 ** attempt) + random.random())
    raise RuntimeError("unreachable")


def _cf_jev(state, questions, model=None):
    token = os.environ.get("CF_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN", "")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", DEFAULT_ACCOUNT)
    if not token or not account:
        raise RuntimeError("CF Jev credentials missing")
    _spend_gate(state, questions)
    body = _post(
        "https://api.cloudflare.com/client/v4/accounts/%s/ai/run" % account,
        {"model": model or CF_MODEL, "input": {"state": state, "questions": questions}},
        token,
    )
    # Workers AI wraps once; the gateway wraps again
    # ({result: {state, result: {answers}}}). Unwrap until answers show.
    for _ in range(3):
        if (isinstance(body, dict) and "answers" not in body
                and isinstance(body.get("result"), dict)):
            body = body["result"]
        else:
            break
    if not isinstance(body, dict) or "answers" not in body:
        raise RuntimeError("CF Jev bad shape: %s" % str(body)[:160])
    return body


def _subq_jev(state, questions, model="subq-snap-1.3"):
    key = os.environ.get("SUBQ_API_KEY", "").strip()
    if not key:
        raise RuntimeError("SUBQ_API_KEY not set")
    state_str = state if isinstance(state, str) else json.dumps(state, ensure_ascii=False)
    body = _post(
        SUBQ_API,
        {"model": model, "state": state_str, "questions": questions},
        key,
    )
    if not isinstance(body, dict) or "answers" not in body:
        raise RuntimeError("SubQ Snap bad shape: %s" % str(body)[:160])
    _subq_stamp(model, body)
    u = body.get("usage")
    if isinstance(u, dict) and "input_tokens" not in u:
        u["input_tokens"] = u.get("prompt_tokens") or u.get("total_input_tokens") or 0
    body.setdefault("model", model)
    return body


def _direct_jev(state, questions):
    key = os.environ.get("TYPESAFE_API_KEY", "")
    if not key:
        raise SystemExit("TYPESAFE_API_KEY not set")
    return _post(
        API,
        {"model": "jev-latest", "state": state, "questions": questions},
        key,
    )


def jev(state, questions, model=None):
    """Typed decision call; routes subq-snap-* to SubQ ($0.04/1M), typesafe/jev to TypeSafe direct when keyed,
    and explicit @cf/* models through the Cloudflare spend gate. Never silently falls back to card-billed Clef."""
    global _fallback_noted
    chosen = model or CF_MODEL
    if chosen.startswith("subq"):
        subq_check_model(chosen)  # outside the try: a retired id must never fall back silently
        try:
            return _subq_jev(state, questions, chosen)
        except SubQModelRefused:
            raise
        except Exception as e:  # noqa: BLE001
            subq_err = e
        if os.environ.get("TYPESAFE_API_KEY"):
            if not _fallback_noted:
                print("JEV-DIRECT-FALLBACK: %s" % subq_err, file=sys.stderr)
                _fallback_noted = True
            return _direct_jev(state, questions)
        raise RuntimeError("SubQ Snap failed (%s); TYPESAFE_API_KEY not set" % subq_err)
    if chosen in ("typesafe/jev", "jev-latest") and os.environ.get("TYPESAFE_API_KEY"):
        return _direct_jev(state, questions)
    try:
        return _cf_jev(state, questions, chosen)
    except JevSpendRefused:
        raise
    except Exception as e:  # noqa: BLE001 - CF path may lack balance/scopes
        cf_err = e
    if not os.environ.get("TYPESAFE_API_KEY"):
        # A normal error, so an advisory caller can record it. SystemExit got past ai_promote's jev_citation_gate.
        raise RuntimeError("CF Jev failed (%s); TYPESAFE_API_KEY not set" % cf_err)
    if not _fallback_noted:
        print("JEV-DIRECT-FALLBACK: %s" % cf_err, file=sys.stderr)
        _fallback_noted = True
    return _direct_jev(state, questions)


CERTAINTY_Q = {
    "type": "choice",
    "instructions": (
        "Does the source text quote or echo the candidate verse, "
        "or merely resemble it in theme?"
    ),
    "criteria": {
        "clear": "The source quotes the verse or unmistakably echoes its wording.",
        "possible": "No quotation or clear echo, but a plausible thematic connection.",
        "none": "Neither quotation, echo, nor meaningful connection.",
    },
}

WINDOW_FULL = 6000
WINDOW_EDGE = 3000
WINDOW_SNIP = "\n[... snip ...]\n"


def excerpt_window(text):
    """Full text up to WINDOW_FULL; head+tail with a snip marker beyond.

    A blind [:1500] head-clip once hid quoted verses living past the
    cut and produced confident false 'none' verdicts.
    """
    text = text or ""
    if len(text) <= WINDOW_FULL:
        return text
    return text[:WINDOW_EDGE] + WINDOW_SNIP + text[-WINDOW_EDGE:]


# Filed certainty vocab is wider than Jev's {clear, possible, none}.
# Normalize to bands for verdicts; receipts keep the raw filed value.
CERTAINTY_NORM = {
    "quotation": "clear",
    "clear": "clear",
    "probable": "possible",
    "allusion": "possible",
    "allusive": "possible",
    "possible": "possible",
    "none": "none",
}


def normalize_certainty(filed):
    """Map a filed certainty to Jev's band; unknown values pass through."""
    key = (filed or "").strip().lower()
    return CERTAINTY_NORM.get(key, key)


def main(argv):
    if len(argv) < 2 or argv[1].startswith("-"):
        print("usage: jev_review.py <book-slug> [--all] [--max N]", file=sys.stderr)
        return 2
    slug = argv[1]
    check_all = "--all" in argv
    max_n = 5
    if "--max" in argv:
        max_n = int(argv[argv.index("--max") + 1])
    book = ROOT / "books" / slug
    eng_files = sorted((book / "translations").glob("*_english.json"))
    if not eng_files:
        print(f"no English JSON under {book}/translations")
        return 2
    mismatches = 0
    checked = 0
    for ef in eng_files:
        data = json.loads(ef.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get("sections", [])
        src_path = ef.with_name(ef.name.replace("_english.json", "_source.json"))
        src_map = {}
        if src_path.exists():
            sdata = json.loads(src_path.read_text(encoding="utf-8"))
            srows = sdata if isinstance(sdata, list) else sdata.get("sections", [])
            src_map = {str(s.get("section")): s for s in srows if isinstance(s, dict)}
        for row in rows:
            if not isinstance(row, dict):
                continue
            for al in row.get("added_allusions") or []:
                if not isinstance(al, dict) or not al.get("reference"):
                    continue
                if checked >= max_n and not check_all:
                    print(f"cap reached ({max_n}); rerun with --all for the rest")
                    print(f"MISMATCHES: {mismatches} of {checked} checked")
                    return 0
                sec = str(row.get("section"))
                src = src_map.get(sec, {})
                full_en = " ".join(row.get("english") or [])
                english_excerpt = excerpt_window(full_en)
                state = {
                    "source_excerpt": str(src.get("latin") or src.get("greek") or "")[:3000],
                    "english_excerpt": english_excerpt,
                    "candidate_verse": al.get("reference"),
                    "filed_certainty": al.get("certainty"),
                    "filed_reason": al.get("reason"),
                }
                try:
                    body = jev(state, {"certainty": CERTAINTY_Q})
                except Exception as e:  # noqa: BLE001 - report lane failure plainly
                    print(f"LANE-ERROR sec {sec}: {type(e).__name__}: {e}")
                    return 3
                ans = body["answers"]["certainty"]
                filed = (al.get("certainty") or "").strip().lower()
                verdict = "AGREE" if ans["choice"] == normalize_certainty(filed) else "MISMATCH"
                if verdict == "MISMATCH":
                    mismatches += 1
                checked += 1
                print(
                    f"{verdict} sec {sec} {al.get('reference')}: filed={filed} "
                    f"jev={ans['choice']} conf={ans['confidence']:.2f}"
                )
    if checked == 0:
        print("no added_allusions filed in this book")
    print(f"MISMATCHES: {mismatches} of {checked} checked")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
