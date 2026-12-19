#!/bin/bash
# Re-certification lanes for Via Patrum (owner 2026-10-02: re-check every work
# against the source; keep the site up; real progress overnight).
# launchd: com.saneapps.fathers-recert, every 30 min. Idempotent: refreshes
# smoked model receipts when older than 3 h (gate TTL is 4 h), then starts any
# lane that is not running. Each lane is one `work_pipeline.py queue` process.
set -u
# launchd PATH has no Node: npx (wrangler deploy of the status site) lives here.
export PATH="/opt/homebrew/opt/node@24/bin:/opt/homebrew/bin:$PATH"
ROOT="$HOME/SaneApps/clients/translations"
GATE="$HOME/SaneApps/infra/SaneProcess/scripts/llm_api_research_gate.rb"
RECEIPTS="$HOME/SaneApps/infra/SaneProcess/outputs/llm-api-research"
OUT="$ROOT/outputs/work-pipeline"
LOCK="/tmp/fathers-recert.lock"
mkdir -p "$OUT"
# One tick at a time. The lock directory holds "<pid> <start epoch>", so a
# lock left by a killed run is taken over, and a live one is reported (BUSY,
# exit 75) instead of passing as a quiet, healthy run. Network-bound: this job
# does not take the site's outputs/build.lock, so it keeps running during builds.
if ! mkdir "$LOCK" 2>/dev/null; then
  read -r opid ostart 2>/dev/null < "$LOCK/pid"
  if [ -n "${opid:-}" ] && kill -0 "$opid" 2>/dev/null; then
    echo "$(date +%T) BUSY: tick pid $opid has run $(( ($(date +%s) - ${ostart:-$(date +%s)}) / 60 )) min; exit 75"
    exit 75
  fi
  echo "$(date +%T) lock left by pid ${opid:-?}, which is not running; taking it"
  rm -f "$LOCK/pid"; rmdir "$LOCK" 2>/dev/null
  mkdir "$LOCK" 2>/dev/null || { echo "$(date +%T) BUSY: another tick took the lock first; exit 75"; exit 75; }
fi
echo "$$ $(date +%s)" > "$LOCK/pid"
trap 'rm -f "$LOCK/pid"; rmdir "$LOCK" 2>/dev/null' EXIT
cd "$ROOT" || exit 1
# Pause switch (owner 2026-10-05, quality audit): while outputs/work-pipeline/
# lanes.paused exists, no lane is started. Running lanes still finish their
# current work and exit on lanes.restart (never kill a lane).
set -a; source "$HOME/.config/nv/env" >/dev/null 2>&1; set +a
[ -n "${CLOUDFLARE_API_TOKEN:-}" ] || { echo "$(date +%T) no Cloudflare token"; exit 2; }
# Daily spending cap (owner 2026-10-14: "no chance of credits burning"). Over
# the cap it writes a "budget:" lanes.paused and touches lanes.restart; the next
# UTC day it lifts its own pause. An owner pause is never lifted here.
timeout 120 python3 scripts/spend_guard.py gate-lanes | sed "s/^/$(date +%T) /"
if [ -f "$OUT/lanes.paused" ]; then echo "$(date +%T) lanes paused ($(head -1 "$OUT/lanes.paused"))"; exit 0; fi
if [ "$(python3 -c 'import json;print(json.load(open("outputs/spend/today.json")).get("state"))' 2>/dev/null)" != ok ]; then
  echo "$(date +%T) spend unread; no lanes start this tick"; exit 0
fi
# fresh()/refresh() and KW live in receipt_refresh.sh (shared with the beliefs job).
source "$ROOT/scripts/receipt_refresh.sh" || { echo "$(date +%T) receipt_refresh.sh missing"; exit 1; }
# The scout writes promoted_drafter.json when a new model wins the bakeoff.
# A lane that is already running keeps the id it imported. This refresh is
# for the next start only.
DEFAULT_DRAFTER="@cf/deepseek-ai/deepseek-v4.1-flash-1017"
DRAFTER="$(python3 -c 'import sys; sys.path.insert(0, "'"$HOME"'/SaneApps/infra/SaneProcess/scripts/automation"); from cf_capability_scout import resolve_drafter; print(resolve_drafter())')" || DRAFTER=""
if [ -z "${DRAFTER:-}" ]; then
  DRAFTER="$DEFAULT_DRAFTER"
  echo "$(date +%T) drafter pointer unread; using $DRAFTER"
fi
# Lane profile (owner 2026-10-19: translation off Workers AI credit). "plans" (the default
# when $OUT/lane-profile is missing): Muse drafts and repairs, Claude Sonnet + Grok (or Muse) check,
# Kimi + GLM read (Workers AI), no paid fallback. scripts/plan_calls.py waits out a spent usage window on
# either plan and paces Claude (hourly budget, 3 calls at once). Bench and reader
# calibration: outputs/checker-bench-20261019, outputs/plan-limits. Write "workers-ai"
# to $OUT/lane-profile to go back to the Workers AI drafter and checkers below.
PROFILE="$(head -1 "$OUT/lane-profile" 2>/dev/null | tr -d '[:space:]')"
PROFILE="${PROFILE:-plans}"
echo "$(date +%T) lane profile: $PROFILE ($(python3 scripts/plan_calls.py status 2>/dev/null))"
# "plans-free" (owner 2026-11-06: "Free lanes", $0, smallest works first): subscription plans and
# free NVIDIA only. No Workers AI (any @cf/ id is refused while ~/.sane/CLOUDFLARE_AI_OFF exists),
# Muse drafts since 2026-11-11 (its 2026-11-05 restriction was cleared 9 Nov), no paid fallback, no Cloudflare web search for intros.
# Families: Nemotron Ultra on free NVIDIA NIM drafts and repairs (drafter bench 2026-11-06,
# outputs/drafter-bench-20261106: 10 of 10 blind drafts gate-clean, 6 of 10 passed both checkers
# within one repair, against 3 of 10 October DeepSeek passes the same pair found clean). Antigravity
# Gemini cannot carry drafting (its weekly quota ran out after about 35 calls on 4 Nov), so it
# referees, a third family; while it is paused, disputed findings get no ruling and the section
# waits for the held review. Claude Sonnet + Grok build-fast check (the 2026-10-19 bench pair); the
# readers and their bar come from outputs/plan-limits/FREE_READER_CALIBRATION_20261106.md.
# work_pipeline refuses to start when the drafter shares a family with a checker or the referee.
# While a plan drafter is paused, lanes take only works whose sections all passed.
# Override any role with PLANS_FREE_DRAFTER / _CHECKERS / _READERS / _REFEREE / _FOLLOW_MIN / _FOLLOW_AVG.
if [ "$PROFILE" = plans-free ]; then
  # Owner 2026-11-11 ("go ahead with muse"): Muse drafts and repairs. Nemotron Ultra on NVIDIA NIM began
  # answering with garbled text that morning (recert smoke: HTTP 200, "Use。 3 Centro性 ofNA"), so no lane
  # could draft; Muse is a fourth family (checkers Claude + Grok, referee Gemini via agy). The Muse runner
  # was turned back on for this (jobs.json muse-runner). Set PLANS_FREE_DRAFTER=nvidia/... to go back.
  # 2026-12-08 (owner: cancel Muse Code): Gemini (agy) drafts; Muse is out of every live role.
  # 2026-12-18 (owner): never Carbon; Neon medium default; work must not stall when one plan is spent.
  SEL_DRAFTER="" SEL_CHECKERS="" SEL_READERS="" SEL_REFEREE="" SEL_NOTE=""
  _roles="$(timeout 120 python3 scripts/plan_calls.py select-roles --env 2>/dev/null | grep -E '^SEL_[A-Z]+=')" && eval "$_roles"
  echo "$(date +%T) roles: drafter ${SEL_DRAFTER:-?} | checkers ${SEL_CHECKERS:-?} | readers ${SEL_READERS:-?} | referee ${SEL_REFEREE:-none} (${SEL_NOTE:-select-roles unread})"
  export WP_DRAFTER="${PLANS_FREE_DRAFTER:-${SEL_DRAFTER:-agy/gemini-4-neon-medium}}"
  case "$WP_DRAFTER" in *gemini-4-carbon*) echo "$(date +%T) refused Carbon drafter; using Neon medium"; export WP_DRAFTER=agy/gemini-4-neon-medium ;; esac
  export WP_JUDGES="${PLANS_FREE_READERS:-claude-sonnet-5-5,nvidia/nemotron-3-ultra-550b-a55b}"  # 2026-12-08: Gemini weekly meter 76% and held; free NIM reads (dry run A: both scored)
  [ -z "${PLANS_FREE_READERS:-}" ] && [ -n "${SEL_READERS:-}" ] && export WP_JUDGES="$SEL_READERS"
  # Calibration 2026-11-06 (13 books Kimi + GLM had scored): Sonnet gave 3-4 to all 10 they passed and
  # 2 to all 3 they failed; Grok build-fast 3 to 9 of 10 passed, 2 to all 3 failed. So the live bar
  # (no reader below 3) keeps its meaning on this pair. The mean bar (used only with WP_READ_EDITS=1)
  # is 3.0 on their scale: the pair's means on passed books run 2.5-3.5, on failed books 2.0.
  export WP_FOLLOW_MIN="${PLANS_FREE_FOLLOW_MIN:-3}" WP_FOLLOW_AVG="${PLANS_FREE_FOLLOW_AVG:-3.0}"
  export WP_REFEREE="${PLANS_FREE_REFEREE:-${SEL_REFEREE:-grok-4.7}}"  # 2026-12-08: not Gemini (drafter), Claude or Nemotron (checkers). 2026-12-12: grok-4.7 (bench winner over low-fast); build-fast is refused on the cursor.com login
  export WP_FALLBACK="" WP_WEBSEARCH=0
  # Respect time-bounded background agy-gemini holds (e.g. reserving Gemini for owner SZ third readings).
  export PLAN_RESPECT_BG_HOLD="${PLAN_RESPECT_BG_HOLD:-1}"
  # Published works: staged passes from the old Workers AI pair are re-checked by this pair, never
  # redrafted (a 2026-11-06 probe found a real agency error in one October Kimi + GLM pass).
  export WP_RECHECK_PASSES=1
  DRAFTER="$WP_DRAFTER"
  # An NVIDIA drafter (PLANS_FREE_DRAFTER=nvidia/...) needs its own smoked "translate" receipt.
  case "$WP_DRAFTER" in nvidia/*) NOTES="work_pipeline drafter via llm_bakeoff.vendor_call" \
    refresh "$WP_DRAFTER" translate '{"reasoning_effort":"none"}' nvidia "$WP_DRAFTER" ;; esac
elif [ "$PROFILE" = plans ]; then
  # The reader bar was set on Kimi + GLM-5.2, both gone on 20 Nov 2026; Qwen 3.8 + Gemma 4 stand in
# until someone scores them as readers. Sonnet + Haiku read the same
  # books 0.5 and 1 point lower and failed every book Kimi + GLM had passed (reader calibration
  # 2026-10-19, outputs/plan-limits/reader-runs.jsonl). One whole-work read per reader costs
  # about $0.07 for the pair, and it keeps Claude free for checking and the held review.
  export WP_DRAFTER=agy/gemini-4-neon-medium WP_JUDGES=@cf/qwen/qwen3.8-27b,@cf/google/gemma-4-26b-a4b-it WP_FALLBACK=""
  for m in @cf/qwen/qwen3.8-27b @cf/google/gemma-4-26b-a4b-it; do refresh "$m" translation-qa; done
  DRAFTER=agy/gemini-4-neon-medium  # 2026-12-18 owner: never Carbon
else
  refresh "$DRAFTER" translate
  for m in @cf/qwen/qwen3.8-27b @cf/google/gemma-4-26b-a4b-it; do refresh "$m" translation-qa; done
  refresh @cf/openai/gpt-oss-120b translation-qa '{}'
fi
# Checker pairs rotate across lanes (2026-10-03). Workers AI caps paid-access
# models (GLM-5.x, Kimi, DeepSeek) at about 20 requests/min per model, and
# open models such as GPT-OSS-120B at 300/min. GLM-5.2 shared by all lanes
# drew 516 failed-after-retries 429s. So GPT-OSS (bench: GLM-level recall,
# fewer false alarms) is in every pair and the paid checkers each take a
# third. llm_bakeoff.rate_acquire paces every call under the caps, so lanes
# wait for a slot instead of getting throttled.
# GLM-5.3 out (spend audit 2026-10-03): never benched as a checker, the defect
# bench rejected it, 27% of its billed calls returned nothing (~\$70/day), and a
# failed call fell back to an unbenched model or counted a finding as confirmed.
# GPT-OSS out (quality audit 2026-10-05, docs/QUALITY_AUDIT_20261005.md): it
# raised the false finding or voted down the true one in 13 of 24 traced errors.
# Kimi + GLM-5.2 were the benched pair; both stop answering on 20 Nov 2026. Qwen 3.8 +
# Gemma 4 replace them. Defect bench 7 Nov 2026 (outputs/cf-model-retirement-20261120/bench):
# Qwen 3.8 caught 11 of 12 seeded defects, Gemma 4 8, the pair 11. No reader calibration
# yet: score the pair as readers before these lanes certify anything.
PAIRS=("@cf/qwen/qwen3.8-27b,@cf/google/gemma-4-26b-a4b-it")
# Plans checkers: Sonnet (precise) + Grok build-fast on the X plan login (best recall in the
# 2026-10-19 bench, 62 s a section). A finding counts only when both agree or the other
# upholds it, so Grok's nitpicks are filtered and Sonnet's misses are covered. Haiku stays a
# reader (WP_JUDGES above): its scores are the calibrated pair.
# Sonnet + Muse: Muse caught 48% of real errors on the 2026-10-19 checker bench
# (outputs/checker-bench-plans), Sonnet 43%; Sonnet covers Muse checking its own drafts.
# Grok is off the checker pair for good: one afternoon of section checks used about 3.4M tokens
# and emptied the X plan's Grok Build pool, which the owner's own Grok, Grokbot and Cursor work
# shares. Its small pool is kept for short calls (a referee candidate), capped in budgets.json.
[ "$PROFILE" = plans ] && PAIRS=("claude-sonnet-5-5,nvidia/nemotron-3-ultra-550b-a55b")
# 2026-11-24 non-Claude benched pairs added so lanes never deadlock when Claude hits daily/weekly caps.
# Checker bench (outputs/checker-bench-20261111/REPORT.md):
#   agy/gemini-4-neon-medium + cursor/composer-2.5: 4/4 known-bad, 1/10 clean (beats Sonnet+Grok 3/4, 2/10)
#   agy/gemini-4-neon-medium + grok-4.7-build-fast: 4/4 known-bad
# Reader calibration (2026-11-24, outputs/plan-limits/reader-runs.jsonl, bar min>=3):
#   agy/gemini-4-neon-medium + cursor/composer-2.5: 9/9 agreement with Kimi+GLM (0 false passes, 0 false fails)
#   agy/gemini-4-neon-medium + grok-4.7-build-fast: 8/9 agreement (0 false passes, 1 false fail)
# Each lane gets a 4th independent model family as referee (drafter=muse).
READERS=()
REFEREES=()
# 2026-11-26: keep zero-Grok pairs first (Claude+Composer, Gemini+Composer with Claude referee) so lanes
# keep certifying across all buckets when Grok hits its 600/day budget, and non-Gemini lanes clear
# harm_to_children-screened works (e.g. hesychius-homilia-ii-lazarum).
# 2026-11-27: Cursor (83%) and Grok (82%) hit their 80% stops until Saturday while Claude (11% wk),
# agy-gemini (35% wk) and Muse (11% wk) are wide open. Switch active pairs to calibrated zero-Cursor,
# zero-Grok pairs (Claude + Gemini, Nemotron 3 Ultra referee; reader calibration outputs/plan-limits/reader-runs.jsonl:
# claude-sonnet-5-5 + agy/gemini-4-neon-medium has 13/13 = 100% agreement with Kimi+GLM, 0 false passes, 0 false fails).
# Keep all prior Cursor/Grok calibrated pairs in PEER_LIST so existing passes are trusted and never re-checked.
# 2026-12-08: fixed zero-Muse, zero-Cursor, zero-Gemini checker pair (the drafter is Gemini, so no Gemini checker;
# Cursor cannot run on sane-local; Grok is only the referee). Set PLANS_FREE_CHECKERS="" ... to return to dynamic pairs
# (not advised while the drafter is Gemini: family_problems would refuse a Gemini pair).
if [ "$PROFILE" = plans-free ]; then PLANS_FREE_CHECKERS="${PLANS_FREE_CHECKERS-${SEL_CHECKERS:-claude-sonnet-5-5,nvidia/nemotron-3-ultra-550b-a55b}}"; fi
if [ "$PROFILE" = plans-free ] && [ -n "${WP_DRAFTER:-}" ] && [ -n "${PLANS_FREE_CHECKERS:-}" ]; then
  if ! python3 scripts/plan_calls.py select-roles --fits "$WP_DRAFTER" "$PLANS_FREE_CHECKERS" "${WP_REFEREE:-}"; then
    echo "$(date +%T) pinned checkers/referee do not fit drafter $WP_DRAFTER; using selected ${SEL_CHECKERS:-?} / ${SEL_REFEREE:-?}"
    PLANS_FREE_CHECKERS="${SEL_CHECKERS:-$PLANS_FREE_CHECKERS}"
    export WP_REFEREE="${SEL_REFEREE:-$WP_REFEREE}"
  fi
fi
if [ "$PROFILE" = plans-free ]; then
  if [ -n "${PLANS_FREE_CHECKERS:-}" ]; then
    PAIRS=("$PLANS_FREE_CHECKERS")
  else
    # 2026-12-05 (agy): Dynamic pair selection from live plan_calls.py meters on every 30-min
    # tick so reset/expiring quotas (Cursor, Grok, Claude, agy) never sit idle or stall on HELD plans.
    PAIRS=()
    while IFS= read -r _p; do [ -n "$_p" ] && PAIRS+=("$_p"); done < <(python3 scripts/plan_calls.py select-pairs --checkers 2>/dev/null)
    if [ "${#PAIRS[@]}" -eq 0 ]; then
      PAIRS=(
        "cursor/composer-2.5,grok-4.7"
        "claude-sonnet-5-5,cursor/composer-2.5"
        "claude-sonnet-5-5,grok-4.7"
      )
    fi
    if [ -z "${PLANS_FREE_READERS:-}" ]; then
      READERS=()
      while IFS= read -r _r; do [ -n "$_r" ] && READERS+=("$_r"); done < <(python3 scripts/plan_calls.py select-pairs --readers 2>/dev/null)
      if [ "${#READERS[@]}" -eq 0 ]; then
        READERS=("${PAIRS[@]}")
      fi
    fi
    if [ -z "${PLANS_FREE_REFEREE:-}" ]; then
      REFEREES=(
        "nvidia/nemotron-3-ultra-550b-a55b"
        "nvidia/nemotron-3-ultra-550b-a55b"
        "nvidia/nemotron-3-ultra-550b-a55b"
      )
    fi
    echo "$(date +%T) auto-selected pairs: ${PAIRS[*]} | readers: ${READERS[*]}"
  fi
fi
# A pass any calibrated pair gave is trusted and never re-checked by another (work_pipeline.PEER_PAIRS).
PEER_LIST=("${PAIRS[@]}")
[ "$PROFILE" = plans-free ] && PEER_LIST+=(
  "cursor/composer-2.5,grok-4.7-build-fast"
  "claude-sonnet-5-5,cursor/composer-2.5"
  "claude-sonnet-5-5,grok-4.7-build-fast"
  "agy/gemini-4-neon-medium,cursor/composer-2.5"
  "agy/gemini-4-neon-medium,grok-4.7-build-fast"
  "agy/claude-opus-5-5-medium,cursor/composer-2.5"
  "claude-sonnet-5-5,agy/gemini-4-neon-medium"
  "agy/claude-opus-5-5-medium,agy/gemini-4-neon-medium"
  # 2026-12-12: the build-fast pairs above stay so their passes stay trusted; grok-4.7 is the live model
  # (low-fast was the stand-in for about an hour that morning; its pairs stay trusted too).
  "cursor/composer-2.5,grok-4.7-low-fast"
  "claude-sonnet-5-5,grok-4.7-low-fast"
  "agy/gemini-4-neon-medium,grok-4.7-low-fast"
  "cursor/composer-2.5,grok-4.7"
  "claude-sonnet-5-5,grok-4.7"
  "agy/gemini-4-neon-medium,grok-4.7"
)
WP_PEER_PAIRS="$(IFS=';'; echo "${PEER_LIST[*]}")"; export WP_PEER_PAIRS
NLANE=0
# NVIDIA referee (third family): same 3 h rule, NIM provider. Purpose-aware
# since the beliefs job also smokes a doctrine-grade Nemotron receipt nightly.
NOTES="work_pipeline referee via llm_bakeoff.vendor_call" refresh nvidia/nemotron-3-ultra-550b-a55b \
  translation-qa '{"reasoning_effort":"none"}' nvidia nemotron-3-ultra
# Re-gate held sections offline each tick (no LLM): gate fixes release false
# holds once no lane is on the book (2026-10-03 stall fixes).
timeout 300 python3 scripts/regate_held.py >> "$OUT/regate.log" 2>&1 || true

lane() {  # name args...
  local name="$1"; shift
  local pidf="$OUT/lane-$name.pid"
  # Pairs go by lane position, not by how many lanes started this tick (2026-11-11: a lane that
  # restarted alone always drew PAIRS[0], so a second pair would almost never run).
  local i=$NLANE; NLANE=$((NLANE + 1))
  local ck="${PAIRS[$((i % ${#PAIRS[@]}))]}" rd="${WP_JUDGES:-}" rf="${WP_REFEREE:-}"
  [ "${#READERS[@]}" -gt 0 ] && rd="${READERS[$((i % ${#READERS[@]}))]}"
  [ "${#REFEREES[@]}" -gt 0 ] && rf="${REFEREES[$((i % ${#REFEREES[@]}))]}"
  local pairf="$OUT/lane-$name.pair"
  if [ -f "$pidf" ] && kill -0 "$(cat "$pidf")" 2>/dev/null; then
    # Self-heal: if a running lane's pair is now HELD/paused while our newly selected pair is open,
    # request a graceful between-book restart so the lane rotates onto open quota automatically.
    if [ "$PROFILE" = plans-free ] && [ -f "$pairf" ]; then
      local cur_pair; cur_pair="$(cat "$pairf" 2>/dev/null)"
      if [ -n "$cur_pair" ] && ! python3 scripts/plan_calls.py select-pairs --is-open "$cur_pair" >/dev/null 2>&1; then
        if python3 scripts/plan_calls.py select-pairs --is-open "$ck" >/dev/null 2>&1; then
          touch "$OUT/lanes.restart"
          echo "$(date +%T) lane $name pair $cur_pair now held; queued graceful restart -> $ck"
        fi
      fi
    fi
    return 0
  fi
  # plans-free takes unpublished works only from the finish list (owner 2026-11-09: finish
  # certifying the pending commentaries). Without finish_only.json that lane stays off, so
  # lifting the list never starts brand-new translation.
  case " $* " in *" --unpublished "*)
    [ "$PROFILE" = plans-free ] && [ ! -f "$OUT/finish_only.json" ] && { echo "$(date +%T) lane $name off: no finish list"; return 0; } ;;
  esac
  env ${rd:+"WP_JUDGES=$rd"} ${rf:+"WP_REFEREE=$rf"} WP_CHECKERS="$ck" PLAN_HOLD_MAX_WAIT_S="${PLAN_HOLD_MAX_WAIT_S:-600}" WORK_PIPELINE_WORKERS=8 nohup nice -n 10 python3 scripts/work_pipeline.py queue "$@" >> "$OUT/lane$name.out" 2>&1 &
  echo $! > "$pidf"
  echo "$ck" > "$pairf"
  echo "$(date +%T) lane $name started pid $! checkers $ck readers ${rd:-default} referee ${rf:-default}"
}
# Cost was not a constraint (owner 2026-10-02, CF grant); since 2026-10-14 the
# daily cap in spend_guard.py bounds it (above). Work is
# network-bound (Workers AI calls), so lanes cost little CPU. Lanes skip a book
# another lane holds (queue.json) and certified books.
# Phase one (owner 2026-10-03): untranslated early works first, then the
# translated ones. Untranslated get 8 lanes (E covers works over 20k words,
# which had no lane before); re-checks of live works get 7. Every lane takes
# the earliest writer first (work_pipeline.queue).
# Owner 2026-10-03 evening: spend cut from 15 lanes to 6 (~$600/day of credits
# bought 45 small certifications). One lane per size/state group, two for small
# unpublished works; reopened books go first (work_pipeline.queue).
# plans-free (2026-11-06): published works, smallest first, two lanes (plus C1 below). Plan budgets and
# slots (plan_calls.py: Claude 3, Grok 2 at once) bind long before lanes do, and new works wait.
if [ "$PROFILE" != plans-free ]; then
for n in 1 2; do lane C$n --unpublished --limit 500 --max-words 20000; done
for n in 1; do lane E$n --unpublished --limit 500 --min-words 20000; done
for n in 1; do lane A$n --limit 500 --max-words 2000; done
for n in 1; do lane B$n --limit 500 --min-words 2000 --max-words 20000; done
for n in 1; do lane D$n --limit 500 --min-words 20000; done
fi
# plans-free (2026-11-26): 5 lanes across all eligible buckets; A1, C2 and D1 run zero-Grok calibrated pairs
# (Claude+Composer, Gemini+Composer) while C1 and B1 run Grok pairs whenever Grok has room.
if [ "$PROFILE" = plans-free ]; then
for n in 1; do lane A$n --limit 500 --max-words 20000; done
for n in 2; do lane C$n --unpublished --limit 500 --max-words 20000; done
for n in 1; do lane E$n --unpublished --limit 500 --min-words 20000; done
for n in 1; do lane B$n --unpublished --limit 500 --max-words 20000; done
for n in 1; do lane D$n --unpublished --limit 500 --max-words 20000; done
for n in 1 3; do lane C$n --unpublished --limit 500 --max-words 20000; done
fi

# Owner status site (private Pages project viapatrum-status behind Cloudflare
# Access, owner email only): rebuild from the audit log each tick, deploy only
# when the content changed (2026-10-06: every tick re-uploaded ~430 files).
# The build time sits in index.html inside <span data-built>, left out of the hash.
if nice -n 10 timeout 600 python3 scripts/status_site.py >> "$OUT/status-site.log" 2>&1; then
  SITE_SHA=$(cd outputs/status-site && find . -type f | LC_ALL=C sort | while read -r f; do
    echo "$f"; sed 's/<span data-built>[^<]*<\/span>//' "$f"; done | shasum -a 256 | cut -d' ' -f1)
  if [ -n "$SITE_SHA" ] && [ "$SITE_SHA" = "$(cat "$OUT/status-site.deployed.sha256" 2>/dev/null)" ]; then
    echo "$(date +%T) status site unchanged, skip deploy"
  elif timeout 300 npx --yes wrangler@4 pages deploy outputs/status-site --project-name viapatrum-status \
    --branch main --commit-dirty=true >> "$OUT/status-site.log" 2>&1; then
    echo "$SITE_SHA" > "$OUT/status-site.deployed.sha256"
    echo "$(date +%T) status site deployed"
  else
    echo "$(date +%T) status site deploy FAILED"
  fi
fi
