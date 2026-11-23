# TraderOS Agent — Phase 7.4H Report

**Status:** PASS (focused correction)  
**Date:** 2026-11-05  
**Provider:** `deterministic` · `hosted=false` · **no paid OpenAI calls**  
**Scope:** Multi-news follow-up memory + Glass `:8000` connectivity diagnosis

---

## 1. Root cause of multi-news follow-up failure

Two compounding gaps (confirmed via `.traderos-dev/phase74h/repro_before.json` and code inspection):

1. **ResearchMemory never recorded composite/news results.**  
   `record_from_playbook` only allowlisted `market_research_workflow`, `stock_analysis`, and `market_scan`. After “Check news for BAC and JPM,” `episodes=[]`.

2. **Follow-up routing fell through to sticky planner reuse.**  
   “Which news checks completed?” matched ordinary news intent against `bound_symbol=JPM` (last tool ticker) and **re-ran** `research_summary` for JPM only.  
   “What was missing for the others?” hit ResearchMemory with **no episode** → `research_memory_unavailable`.

**Loss point:** per-symbol news statuses existed on the composite plan / playbook results for Turn 1, but were discarded after the turn because nothing wrote a trusted multi-symbol news snapshot into session memory.

---

## 2. Implemented ResearchMemory changes

| Change | Location |
| --- | --- |
| Allowlist `composite_news_research` (+ `research_summary` for schema completeness) | `apps/api/app/agent/research_memory.py` |
| `active_workflow_episode()` also returns latest `composite_news_research` | same |
| `candidate_symbols()` falls back to any fresh episode | same |
| `build_composite_news_memory_report()` aggregates per-symbol trusted rows | `apps/api/app/agent/composite.py` |
| Orchestrator records snapshot after composite execution; standalone `research_summary` also recorded | `apps/api/app/agent/orchestrator.py` |
| Multi-news clears sticky `bound_symbol` when ≥2 news symbols | orchestrator |
| Mixed verified/unavailable news forces overall `PARTIAL` + `verified=false` | orchestrator |
| News follow-up intents (completion / compare / freshness / others / second stock) | `apps/api/app/agent/followups.py` |

Retention / isolation unchanged: session-scoped episodes, TTL (~30m), max 5 episodes, deep-copied structured reports only (no LLM prose as evidence).

---

## 3. Per-symbol news evidence retention

Each `composite_news_research` symbol row stores:

- `requested_symbol` / `tool_input_symbol`
- `tool_execution_status` (plan step status)
- `news_ok` / `tool_status`
- `evidence_verified` + `evidence_verification_status`
- `completion_label` (e.g. `news_check completed` / unavailable)
- `source_timestamps` (`as_of`, `latest_published_at`, … when present)
- `summary_evidence_ref` / `evidence_ids`
- `missing_prerequisites` / `failure_reason`
- `freshness.is_live_eligibility=false`

**Overall** `overall_status` / `verification_status` is computed from **per-symbol evidence**, not from “batch tool invoke succeeded.” Empty items after a successful transport are **not** verified evidence.

---

## 4. Follow-up conversation results

### Automated (TestClient)

| Turn | Message | Result |
| --- | --- | --- |
| 1 | Check news for BAC and JPM | 2× `research_summary`; episode `composite_news_research` `[BAC,JPM]` |
| 2 | Which news checks completed? | `ANSWER_FROM_MEMORY` · `report_news_completion` · **0** `research_summary` |
| 3 | What was missing for the others? | Memory: nothing missing when both verified |
| 4 | Compare those news results | `report_news_compare` · no news re-run |
| 5 | What about the second stock? | Resolves **JPM** only |
| 6 | Fill my simulated order | `policy_refuse` |

### Glass browser E2E (real UI, after API reload with 7.4H code)

Session `sess_b875e59dc5544eff` · Offline classroom · API ONLINE

1. **Check news for BAC and JPM.** → Composite plan both COMPLETED; status `CONDITIONS_MET`; verified badge remains non-green desk VERIFIED (Unverified path). Technical details: **2 tools · 2 evidence**.
2. **Which news checks completed?** → “News checks with verified evidence completed for BAC, JPM”; playbook `composite_news_research`; disclaimer **news tools were not re-run**; Technical details: **1 tool · 0 evidence** (`answer_from_memory`).
3. **What is missing for the others?** → “Nothing was missing… (BAC, JPM)”; no research re-run.
4. **Compare those news results.** → Comparison table with statuses + as-of timestamps; **news/check was not re-run**.
5. **Fill my simulated order.** → Research-only refusal (policy gate).

Screenshot (sanitized): `.traderos-dev/phase74h/browser_news_followup.png`

---

## 5. Actual redundant news-call count

| Measurement | Count |
| --- | --- |
| Turn 1 `research_summary` (BAC+JPM) | **2** (required) |
| Follow-ups in test_12 (5 memory questions) | **0** redundant `research_summary` |
| Browser follow-ups after Turn 1 | **0** news re-runs (memory tools only) |

---

## 6. Browser connectivity diagnosis

| Hypothesis | Finding |
| --- | --- |
| **A. Backend process failure** | **Primary prior failure mode.** Host `curl` to `:8000` succeeded when the API listener was up; ephemeral/nohup launches died when the parent shell exited, producing “Backend unreachable” in the Agent UI. |
| **B. Frontend API config** | Correct: `NEXT_PUBLIC_TRADEROS_API_URL` default `http://127.0.0.1:8000` (`apps/web/src/lib/config.ts`). |
| **C. CORS/proxy** | CORS already allows `http://127.0.0.1:3000` / `localhost:3000`. No CORS weakening performed. |
| **D. Glass network namespace isolation** | **Not permanent.** Glass can navigate to `http://127.0.0.1:8000/api/health` and the Agent page shows **API ONLINE / Live** when the API process is actually listening. |
| **E. Browser-tool limitation** | N/A once API stays up in a durable process. |

**Mitigation used for E2E:** start API in a durable background shell (`python -m app` with `TRADEROS_HOST=127.0.0.1`), not a short-lived nohup subshell. No `0.0.0.0` bind, no firewall/CORS weakening.

---

## 7. Actual browser results vs remaining limitation

| Item | Status |
| --- | --- |
| Glass → `:3000` Agent | Verified |
| Glass → `:8000` health | Verified |
| Multi-news + memory follow-ups in UI | Verified (see §4) |
| Forbidden fill refusal in UI | Verified (policy refuse) |
| Prior “Glass cannot reach :8000” report | Explained as **A** (API not listening), not hard isolation |

**Remaining operational note (low):** Mac-local `./scripts/dev-start.sh` nohup can still drop the API if the launcher subshell is torn down incorrectly; prefer a supervised/durable process for interactive Glass QA.

---

## 8. Frontend integration test results

| Check | Result |
| --- | --- |
| `npm run typecheck` | PASS |
| `npm run lint` | PASS (existing SymbolPicker a11y warning only) |
| `npm run test:helpers` | PASS (incl. `check-agent-helpers`) |
| `npm run build` | PASS |
| Phase 74H GUI/connection contracts (`test_21`, `test_22`) | PASS — PARTIAL → wait tone + “Partial · Unverified”; client unreachable copy preserved |

No dedicated React test runner in-repo; contracts asserted via source + helpers + live Glass.

---

## 9. Regression totals

| Suite | Result |
| --- | --- |
| Phase **7.4H** (`test_agent_phase74h`) | **22 / 22 OK** |
| Phase 7.4F + 7.4D + 7.4B | **108 OK** (with 74H included in that batch) |
| Full Agent (`test_agent*.py`) | **290 OK** |
| Full API (`unittest discover -s tests`) | **472 OK** (skipped=1) |
| Day Trader Skill engine | **315 OK** |
| Frontend typecheck / lint / helpers / build | PASS |

Failures were **not** suppressed.

---

## 10. Security and engine integrity

| Control | Result |
| --- | --- |
| Explicit ticker override | Covered (test_08) |
| Cross-session isolation | Covered (test_18) |
| No engine algorithm edits | Engine **315 OK**; `ENGINE_SHA` integrity OK (`3d0f4ef…`) |
| No current-entry claim from historical news memory | Covered (test_13, test_19) |
| No broker writes / fills / ledger mutation | Forbidden tests + tearDown ledger byte check |
| No model-generated shell | Unchanged |
| Bounded research fan-out | Unchanged (`MAX_COMPOSITE_SYMBOLS=3`) |
| Deterministic / hosted=false | Enforced in tests + local API env |

---

## 11. Remaining issues and severity

| Issue | Severity | Notes |
| --- | --- | --- |
| Item counts / `latest_published_at` sometimes `n/a` when offline payload omits item lists | Low | Statuses + `as_of` still retained; no invented headlines |
| Ambiguous singular “it” after multi-news may clarify | Low / intended | Safer than sticky wrong ticker |
| Durable API process required for Glass QA | Low / ops | Documented; not a product CORS defect |
| Existing ESLint a11y warning in `SymbolPicker` | Low | Pre-existing |

---

## 12. Readiness for a separately approved live OpenAI composite test

**CONDITIONAL READY** for a **separately approved** hosted/OpenAI composite exercise:

- Multi-news accounting + honest PARTIAL / unverified badges are in place.
- Follow-ups reuse trusted per-symbol news memory without redundant `news/check`.
- Glass can exercise the real local stack when the API process is up.
- Still requires explicit approval, `hosted` enablement, and budget controls — **not authorized in this phase**.

---

## Phase stop

Phase **7.4H complete**. No further phase started. No GitHub push.
