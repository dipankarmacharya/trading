# TraderOS Scan Intent Routing Report

**Date:** 2026-11-05  
**Exact failing ask:** `Scan the market using the latest available data, and clearly tell me how recent it is.`  
**Constraints honored:** No paid OpenAI · no brokerage writes · no engine algorithm edits · no GitHub push · stop after this report.

---

## 1. Root cause

**First incorrect decision:** `try_followup()` in `apps/api/app/agent/followups.py` (before the deterministic planner).

Reproduction on an empty session returned:

| Field | Bad value |
| --- | --- |
| `provider` | `research_memory` |
| `request_kind` | `report_summarize_focus` |
| `answer_source` | `research_memory_unavailable` |
| Answer | “I don’t have a research report in this conversation yet.” |
| Tools | `answer_from_memory` only (0 evidence) |

**Why that match fired**

1. `_SCAN_AGAIN_RE` only recognized “scan again / fresh scan / refresh …” — **not** “Scan the market … latest available data”.
2. Later, `referent_followup` treated the ask as a saved-report question because:
   - `_IT_PRONOUN_RE` matched **`it`** in “how recent **it** is”
   - `_REPORT_QUESTION_RE` matched **`tell`** in “**tell** me how recent”
3. With **no** episode, that branch returned `CLARIFICATION_REQUIRED` / empty-memory copy — never reaching `market_scan` / `market_research_workflow`.

Secondary issue (would have bitten next): even after planner routing, “latest” asks still risked **classroom `now` reinjection** from an `offline_fixture` session clock, which could pin live runs to the Oct 19 reel. That is also fixed.

---

## 2. Routing correction

### Precedence

1. **Explicit new execution** (`scan the market`, `latest available data`, `fresh scan`, `refresh`, `find stocks worth researching`, `scan and explain…`) → `try_followup` returns **`None`** → normal planner runs tools.
2. **Prior-report questions** (`explain my previous market scan`, `stocks you selected earlier`) stay on ResearchMemory (empty → clear “no report yet”).
3. Pure pronoun / “tell me about those” follow-ups still reuse memory when a report exists.

### Intent / data mode

- `requested_freshness == live_research` on scan/workflow → `data_mode=live_research` (never silent `offline_fixture`).
- Orchestrator no longer injects session `clock_now` into live_research playbooks.
- Workflow/scan clocks for live runs omit classroom defaults.
- “Find stocks worth researching” / “analyze latest available market data” map to `market_research_workflow`.
- Market-level “latest data” asks are **not** treated as single-symbol `current_entry` conflicts.

### UX labels

- Failed empty-memory lookups no longer show a fake **HISTORICAL** / “From saved report” chrome; they show **No saved report yet** when that path is intentional.
- Successful latest scans label **DELAYED** from Yahoo evidence (not CURRENT).

---

## 3. Source compatibility findings

| Source | Compatible with original daily scanner? | Notes |
| --- | --- | --- |
| Classroom `daily-spark` fixture | Yes (offline only) | As-of **2026-10-16 close**; analysis reel **2026-10-19 10:15**. |
| Yahoo delayed (existing) | **Yes** for `scanner_daily` | Observed as-of **2026-11-04 close**; `freshness_class=delayed`; `source_type=yahoo_delayed`. |
| Paid realtime NBBO | Not integrated | No new vendor added. |

**Latest-data path:** original scanner **does** evaluate filter rules on delayed Yahoo. Results are research hits only — **not** current trade eligibility.

**Downstream ORB analysis** on a live scan may still **SKIP** when isolated analysis lacks a compatible intraday chart for that symbol/session (seen in browser: TSLA/AAPL/AMZN `SKIPPED`). The **scan itself** still ran on delayed Yahoo with honest DELAYED labeling. That analysis gap is a remaining limitation, not a silent fixture swap for the scanner.

---

## 4. Exact new-session browser result

**Session:** new `/agent` chat after Reset (empty ResearchMemory).  
**Mode UI:** Offline classroom (session mode) — ask still forced **live_research** data mode.  
**Question:** exact user sentence above.

**Observed**

- Primary outcome is **not** “I don’t have a research report”.
- Provider path: newly calculated `market_research_workflow`.
- Badges: **DELAYED**, Partial / unverified research; **Newly calculated**.
- Scanner as-of: **2026-11-04 close**; source `scanner`; matches **7**.
- Candidates examined: 3 (scan-order, unranked).
- `model_calls = 0`.

Artifacts:

- Screenshot: `.traderos-dev/scan-intent/screenshots/scan-intent-latest-data-desktop.png`
- Sanitized API trace: `.traderos-dev/scan-intent/api-trace-latest-scan.json`

---

## 5. Freshness labels and timestamps (latest ask)

| Field | Value |
| --- | --- |
| Requested data mode | `live_research` |
| Actual data mode | `live_research` |
| UX label | **DELAYED** |
| Scanner observation | **2026-11-04 close** |
| Scanner source | `scanner` (Yahoo delayed) |
| Analysis clock | `n/a` when no classroom clock is pinned |
| Known delay | End-of-day / Yahoo delayed; not NBBO |
| Scanner conditions evaluated | Yes (original `scanner_daily`) |
| Current trading eligibility | **No** |

---

## 6. Test counts

| Suite | Result |
| --- | --- |
| `tests.test_agent_scan_intent_routing` | **5** passed |
| All `test_agent*.py` | **359** passed |
| Full `apps/api` `test_*.py` | **541** passed (**1** skipped) |
| Frontend `typecheck` | Clean |
| Engine tree | **Unchanged** (`git diff -- engine/` empty) |
| Hosted OpenAI | Disabled; `model_calls=0` on acceptance turn |
| Broker / hist ledger | Unchanged by agent research path |

---

## 7. Remaining limitations

1. Live Yahoo scan works; **per-symbol ORB analysis** may SKIP without a compatible live/intraday chart — candidacy cards can show SKIPPED even after a successful delayed scan.
2. Session UI can still say “Offline classroom” while a latest-data ask overrides playbook `data_mode` to live_research (trace fields are authoritative).
3. True **CURRENT** / realtime feeds remain unavailable without a separately approved vendor.
4. Pronoun-heavy follow-ups without scan verbs still require an existing report (by design).

---

## Change index

- `apps/api/app/agent/followups.py` — new-scan precedence vs empty memory / “it”+“tell me”
- `apps/api/app/agent/llm/intent.py` — live_research for latest scans; worth-researching → workflow
- `apps/api/app/agent/orchestrator.py` — no classroom clock on live_research playbooks
- `apps/api/app/agent/research_workflow.py` — live clocks; scan_now handling
- `apps/api/app/agent/playbooks.py` / `composer.py` — scan freshness fields + narration
- `apps/web/src/lib/agent/format.ts` / `AgentMessageList.tsx` — no fake HISTORICAL on empty memory
- `apps/api/tests/test_agent_scan_intent_routing.py` — new-session matrix + exact sentence

**Stop.** No GitHub push.
