# TraderOS Beginner UX & Market-Data Clarity Audit

**Date:** 2026-11-05  
**Scope:** Everyday conversational research answers on `/agent` after the BAC/XOM/JPM screenshot failure mode.  
**Constraints honored:** No paid OpenAI requests · no brokerage writes · no Day Trader Skill / engine algorithm edits · no GitHub push · stop after this report.

---

## 1. Actual data-source findings

### 1.1 Offline classroom path (what the screenshot used)

| Path | Source | Last as-of | Freshness label | Notes |
| --- | --- | --- | --- | --- |
| Daily scanner | `engine/day-trader-skill/tests/fixtures/trader-scanner/daily-spark-2026-10-19.json` via playbook `market_scan` / tool `scanner_daily` | **2026-10-16 close** | **HISTORICAL** | Report `scan.source = daily_spark_fixture`. Filename says 10-19; spark contents are **Oct 16 close** observations. |
| Per-symbol analysis | Isolated temp trader workspaces + offline 5m extracts (`wall5m_2026-10-19_extract` class charts) | Analysis clock **2026-10-19 10:15** | HISTORICAL | Default analysis setup remains **ORB** (unchanged methodology). |
| Session default | Agent `mode=offline_fixture`, `clock_now=2026-10-19 10:15` | Classroom reel | HISTORICAL | Deterministic provider; hosted LLM disabled. |

**Timezone / session language:** Equities as-of strings use US regular-session close wording (`YYYY-MM-DD close`). Wall-clock analysis uses the classroom reel time `2026-10-19 10:15` (US equity session framing / ET classroom convention). No claim of exchange-official timestamps beyond what the original tools emit.

**Why Oct 16 / Oct 19 appear together**

1. Offline market-research sessions pin the classroom clock to **2026-10-19 10:15**.
2. The daily spark fixture returns scanner hits whose `close_date` / data_as_of are **2026-10-16 close**.
3. Downstream stock analysis therefore evaluates **ORB on the 10-19 reel** against scanner theses dated **10-16** → trusted `DIFFERENT_SETUP` / `scanner_thesis_confirmed=false` for BAC, XOM, JPM.

**BAC / XOM / JPM fixture reproduction (verified)**

| Symbol | Scanner setup (10-16) | Analysis setup (10-19) | Relationship | Thesis confirmed | Analysis | Risk |
| --- | --- | --- | --- | --- | --- | --- |
| BAC | `oversold` | `orb` | DIFFERENT_SETUP | false | PARTIAL (`entry_not_triggered`) | no risk result |
| XOM | `breakout_20d` | `orb` | DIFFERENT_SETUP | false | COMPLETED (ORB tools finished) | `risk_all_pass=true` (paper only) |
| JPM | `reclaim_ma20` | `orb` | DIFFERENT_SETUP | false | PARTIAL (`entry_not_triggered`) | no risk result |

Selection rule: `scanner_unique_symbol_order_preserved_capped` (first 3 unique scan-order symbols — **not** a ranked recommendation).

Scanner matches: **15** unique. Original scanner theses independently confirmed: **0**.

### 1.2 Live research path (existing Yahoo delayed — no new vendor)

| Path | Source | Observed as-of (audit run) | Evidence freshness | UX label after fix |
| --- | --- | --- | --- | --- |
| `data_mode=live_research` daily scan | Original `scanner_daily` → Yahoo | **2026-11-04 close** | `source_type=yahoo_delayed`, `freshness_class=delayed` | **DELAYED** |

- Live collection **is operational** for the existing Yahoo-delayed scanner (HTTP 200 on Yahoo spark connectivity probe during full API suite).
- Prior bug: any `live_research` scan with an as-of timestamp was labeled **CURRENT**. That overstated freshness. Labels now prefer evidence `freshness_class` / `source_type` and default live Yahoo scans to **DELAYED**.
- Completeness: delayed close snapshots; not NBBO / real-time eligibility. Still research-only; still not trade approval.
- No new paid market-data vendor added.

### 1.3 Verifiability rules

- Historical fixture calculations must **never** be narrated as present-day trade eligibility (verifier + summary wording updated to avoid `live market` substrings that falsely tripped mode-mismatch while still forbidding live claims).
- ORB tool-chain completion ≠ confirmation of a different daily scanner setup (unchanged Phase 7.2D invariant; now surfaced plainly for beginners).

---

## 2. Implemented UX improvements

### Backend

- **Concise** default chat summary for `market_research_workflow` (no `####` dumps, no fingerprints in main chat).
- **Beginner** voice when the user asks to explain like a new trader / beginner / ELI5 / plain English.
- **Technical** summary stored separately (`summary_markdown_technical`) for expandable audit.
- Trusted `data_freshness_label`: `CURRENT` | `DELAYED` | `HISTORICAL`.
- Explicit unranked disclaimer when selection is scan-order / cap.
- Orchestrator: do **not** replace a research-workflow draft with ORB explain-entry fallback when the user says “explain … risks” inside a scan request (was the BAC/XOM/JPM screenshot failure mode).

### Frontend (`/agent`)

- `HISTORICAL` / `DELAYED` / `CURRENT` badges from trusted report provenance.
- `AgentResearchWorkflowCard`: research summary meta + candidate cards; partial / unverified banners; expandable per-symbol details; technical codes/fingerprints/tool steps collapsed; full technical narrative toggle.
- Main chat keeps short beginner/concise markdown; structured cards carry the interactive evidence surface.

### Guardrails preserved

Day Trader Skill logic · setup/session consistency · ResearchMemory · composite planning · AnswerVerifier · denied brokerage mutations · paid-call authorization · provider defaults (`deterministic`, hosted off) · ledger/engine integrity (no engine file edits).

---

## 3. Before / after (BAC / XOM / JPM fixture)

### Before (screenshot failure mode)

- Verbose / technical main chat; raw Markdown heading markers (`#### BAC`-style dumps).
- Fingerprints and internal codes in the primary answer.
- ORB explain-entry fallback could overwrite the multi-symbol research summary when the prompt said “explain … risks”.
- Easy to misread scan order as a ranked “deserve further research” list.
- Easy to misread completed XOM ORB + risk PASS as confirming the Oct 16 `breakout_20d` scanner thesis.

### After (deterministic beginner voice)

```text
Bottom line: 15 chart-pattern matches; looked at 3; 0 still match the
scanner’s original reason after a separate check. Not a buy/sell recommendation.

What data is this? Historical classroom data (as-of 2026-10-16 close).
Not today’s prices; not present-day trade eligibility.

Why these stocks? Scanner order — homework examples, not a top-picks list.

BAC / XOM / JPM: each states DIFFERENT_SETUP, thesis unconfirmed;
BAC/JPM partial (entry_not_triggered); XOM ORB tools completed with
paper risk pass only.

Next step: stay historical or ask about one ticker; do not treat as trade readiness.
```

Full after samples: `.traderos-dev/beginner-ux/after-beginner.md`, `after-technical.md`.

---

## 4. Browser screenshots

Saved under `.traderos-dev/beginner-ux/screenshots/`:

| File | What it shows |
| --- | --- |
| `beginner-ux-desktop-summary.png` | Offline classroom beginner answer + Research candidates card (HISTORICAL, 15/15, theses 0, BAC/XOM/JPM). |
| `beginner-ux-desktop-technical.png` | Candidate detail + expanded technical narrative (fingerprints/codes only here). |
| `beginner-ux-mobile-summary.png` | Narrow viewport readability of beginner prose. |

Browser check: `/agent`, Offline classroom, deterministic API, beginner scan prompt — badges HISTORICAL / Partial research; no raw `####`; model_calls = 0.

---

## 5. Test counts and failures

| Suite | Result |
| --- | --- |
| `tests.test_agent_beginner_ux` | **5** tests, **0** failures |
| All `test_agent*.py` | **354** tests, **0** failures |
| Full `apps/api` `test_*.py` | **536** tests, **0** failures (**1** skipped) |
| Frontend `next lint` | Pre-existing SymbolPicker a11y warning only |
| Frontend `tsc --noEmit` / `typecheck` | Clean exit |
| Engine algorithm tree | **Not modified** (integrity pin `3d0f4ef` / content tree unchanged by this work) |
| Broker / historical ledger | No writes from agent research path (`allow_broker_submit=false`; hist broker fingerprint stable across beginner tests) |
| OpenAI / hosted | Provider `deterministic`, `agent_llm_enable_hosted=false`; beginner turns `model_calls=0` |

---

## 6. Remaining limitations

1. Offline daily spark **filename** (10-19) vs **observation date** (10-16 close) remains easy to confuse without reading `data_as_of` — UX now labels HISTORICAL + as-of explicitly, but the fixture naming debt remains.
2. Default deeper analysis setup is still **ORB**, so daily scanner theses other than ORB will continue to show `DIFFERENT_SETUP` until a separately reviewed methodology change.
3. Live Yahoo path is **delayed close**, not true current/realtime. Label is DELAYED; there is still no first-class paid realtime feed (by design / approval gate).
4. Beginner one-liners can still feel long when `thesis_plain_english` already narrates DIFFERENT_SETUP (card + prose overlap is intentional for auditability; further shortening is optional polish).
5. `explain … risk` intent regex remains broad for single-symbol ORB teaching; workflow protection is orchestrator-gated rather than regex-narrowed globally.

---

## 7. Prioritized recommendation for fresh-data readiness

1. **P0 — Provenance honesty (done in this pass):** Never upgrade delayed Yahoo / fixture evidence to CURRENT; always show as-of + HISTORICAL/DELAYED/CURRENT on `/agent`.
2. **P1 — Product copy for Live research:** When mode is Live, default banner: “Yahoo delayed close — not NBBO / not trade eligibility,” with last successful as-of and connectivity warning if Yahoo fails.
3. **P1 — Fixture naming hygiene (docs/ops only):** Document that `daily-spark-2026-10-19.json` carries **2026-10-16 close** hits; optional rename/alias in a non-engine packaging layer after review (do not silently rewrite classroom hashes).
4. **P2 — Same-setup research option (requires separate strategy review):** Optional analysis setup that matches the scanner hit’s setup token when charts exist — only after an explicit methodology proposal; do **not** change ORB defaults in this stream.
5. **P3 — Paid realtime (approval required):** Only after product approval for a vendor, budget, and verification contract; keep deterministic offline classroom as the default teaching path.

---

## Change index (this work)

- `apps/api/app/agent/research_workflow.py` — concise/beginner/technical summaries, freshness labels, beginner intent.
- `apps/api/app/agent/orchestrator.py` — skip ORB explain fallback over research workflow drafts.
- `apps/web/src/components/agent/AgentResearchWorkflowCard.tsx` (+ message list / format freshness badges) — candidate cards & technical expanders.
- `apps/api/tests/test_agent_beginner_ux.py` — beginner, concise, fixture dates, delayed≠current, technical audit split.

**Stop.** No GitHub push. Deterministic / hosted-off remains the default for this environment.
