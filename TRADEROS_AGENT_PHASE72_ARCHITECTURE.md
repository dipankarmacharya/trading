# TraderOS Agent — Phase 7.2 Architecture

**Status:** Phase 7.2B implemented · **7.2D fidelity corrections applied** (see `TRADEROS_AGENT_PHASE72D_REPORT.md`)  
**Baseline:** Local Git checkpoint `96c7251` — Phase 7.1 accepted · 7.2A docs `581e4c3`  
**Provider left as:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Date:** 2026-11-04

Companion docs:

- `TRADEROS_AGENT_PHASE72_TOOL_FLOW.md` — workflow, selection rules, report schema  
- `TRADEROS_AGENT_PHASE72_TEST_PLAN.md` — evaluation matrix & acceptance  

---

## 0. Phase 7.1 baseline preserved

| Check | Result |
| --- | --- |
| Branch | `cursor/phase-3-unified-research` |
| Local checkpoint | `96c7251` — *Checkpoint Phase 7.1 accepted Agent baseline…* |
| Secrets audit | No `.env` / ledgers / `.traderos-dev` staged; test keys are `sk-test-*-not-real` only |
| Engine | Pin `3d0f4ef…` · `engine/` + `trader/state` clean |
| Agent regressions | **92** `test_agent*.py` OK · integrity pin OK |
| Live provider | deterministic (no paid OpenAI in 7.2A) |
| GitHub push | **Not done** |

---

## 1. Current limitations & exact root causes

### Target ask that fails today

> “Scan the market, investigate the relevant stocks, check entry and risk, and explain the findings.”

**Observed (deterministic):** a single `market_scan` playbook; stop after scanner.  
**OpenAI path:** may emit multiple playbooks in one Responses turn, but **cannot observe scan hits before choosing analysis symbols** (no mid-turn replan). Hit fan-out into `stock_analysis` does not exist.

| Limitation source | Exact cause |
| --- | --- |
| **Intent planning** | `plan_from_text` is first-match sequential. `_SCAN_RE` matches “Scan” and **returns immediately** (`market_scan_intent`). Later entry/risk/explain branches never run. “investigate” is not in `_ANALYZE_RE`. No multi-intent composer. |
| **Playbook architecture** | Five playbooks are **silos**. `market_scan` never enqueues `stock_analysis`. `stock_analysis` is **one symbol**. No `scan_then_analyze` / research-workflow playbook. |
| **Orchestrator** | Executes a flat `PlannedAction` list; does **not** read `hits` to fan out analyses; last `playbook_result` overwrites prior. Tool budget stops remaining actions without replan. |
| **Model orchestration** | Hosted `plan()` = one Responses call → all function calls mapped at once → tools run → optional `compose_answer`. No execute→observe→replan loop. |
| **Tool-call limits** | Defaults: `max_tool_calls=5`, `max_model_calls=2`, session budget `$0.50`. A scan + 3× stock_analysis alone needs ≥4 playbook slots (often more with TM/research). |
| **Data / fixtures** | Offline `stock_analysis` auto-fixtures **TSLA only**. Daily spark lists many names, but per-name entry bars may be missing → honest `CANNOT_VERIFY`, not invented charts. |
| **Symbol / session** | Sticky single-symbol workspace (`plan.json` / `orders.json` / `entry.json`). Concurrent multi-symbol analysis **unsafe** without isolation or serial clear. |
| **Answer composition / verifier** | Verifier is **single-symbol scoped**. Multi-hit prose inventing entry/stop for many names fails closed unless each symbol has turn evidence. |
| **Registry permissions** | Not the blocker for research — scanners/entry/exit/budget/risk are callable. Mutators remain denied (correct). |

**Phase 6.5 already documented:** scan ≠ deep-dive; offline TSLA-centric; no composed “scan then deep-dive N names” playbook.

---

## 2. Existing adapters / playbooks to reuse

### Playbooks (keep as building blocks)

| Playbook | Role in 7.2 |
| --- | --- |
| `market_scan` | Candidate generation (daily or ORB) |
| `stock_analysis` | Entry → exit → size → risk (+ optional chart/TM) for **one** symbol |
| `research_summary` | Optional news/SEC/congress context (not a trade signal) |
| `diagnostics` | Ops / “why failed” |
| `account_ticket_explain` | Read-only account context (out of research workflow core) |

### Adapters (32 callable) — primary reuse

`scanner_daily`, `scanner_orb`, `entry_check`, `exit_plan`, `budget_size`, `risk_check`, `timemachine_run`, `timemachine_latest`, `charts_get`, `news_check`, `analyst_research`, `congress_research`, `watchlist_get`, `universe_get`, plus read-only health/history helpers.

### Cross-cutting reuse

- `evidence.py` / digests / `redact.evidence_digest_for_model` (+ ORB fields from 7.1C)  
- `verifier.verify_answer` (extend carefully for multi-symbol **sections**)  
- `composer.narrate_*` patterns  
- `current_entry_offline_conflict` gate (unchanged)  
- Hosted allowlist + `DENIED_TOOL_IDS` enforcement  

---

## 3. Required changes for multi-tool orchestration (7.2B — **shipped**)

### 3.1 New trusted workflow playbook (backend, not prompt-only)

Propose: **`market_research_workflow`** (name TBD) implemented in Python:

1. Run `market_scan` (or accept user-supplied symbols).  
2. Apply **deterministic candidate selection** (max **3** by default).  
3. For each selected symbol **serially**: isolate workspace artifacts → `stock_analysis` (or stepped tools) → record per-symbol result object.  
4. Optional TM only when plan prerequisites exist.  
5. Emit a structured **ResearchReport** (see tool-flow doc).  
6. Compose beginner summary from structured report (deterministic first; optional OpenAI summarize-only over redacted report).

### 3.2 Orchestrator

- Recognize workflow playbook / multi-part intents.  
- **Do not** rely on model to invent post-scan symbols without backend selection.  
- Serial symbol loop with explicit artifact reset / symbol bind between iterations.  
- Per-step status: `PASS` | `FAIL` | `SKIPPED` | `CANNOT_VERIFY` with reasons.  
- Preserve tool budget accounting per step.

### 3.3 Intent / OpenAI

- Deterministic: detect “scan + investigate/analyze/risk” compound intents → workflow playbook (not bare `market_scan`).  
- OpenAI: allow selecting `market_research_workflow` as **one** function (preferred) rather than N free-form playbooks.  
- Keep numerical authority in tools; model summarizes only.

### 3.4 Verifier / UI

- Verify **per-symbol sections** against that symbol’s evidence only.  
- GUI: short summary first; expandable per-symbol evidence (align with AgentEvidencePanel patterns).  
- Forbid BUY_NOW / SELL_NOW; keep historical vs delayed vs current labels.

### 3.5 Explicit non-goals

- No new trading strategies or AI “indicator voting.”  
- No ranking that implies profitability.  
- No auto-approve / submit.  
- No automatic increase of live model budgets.

---

## 4. Candidate selection & data-compatibility policy

See `TRADEROS_AGENT_PHASE72_TOOL_FLOW.md` §2–3 for full rules. Summary:

| Rule | Policy |
| --- | --- |
| Max symbols (initial) | **3** (user-overridable down; raise only with budget headroom) |
| Selection | Transparent deterministic: user-named first; else scan hits by stable sort (e.g. symbol alpha or pct_over for ORB — **disclose rule**, not “AI picks”) |
| Why selected | Always echo rule + scan fields used |
| Offline auto entry fixture | **TSLA** classroom reel only unless explicit offline path |
| Missing bars | Skip analysis → `CANNOT_VERIFY` / `SKIPPED` with reason — **never invent** |
| Date mixing | Allowed only with explicit labels; never present as one unified live decision |
| Workspace | One symbol at a time; clear sticky calc between symbols |

---

## 5. Proposed model / tool budgets (do not auto-raise live)

| Knob | Current default | 7.2B proposal (offline / eval) | Live hosted |
| --- | --- | --- | --- |
| `max_tool_calls` | 5 | **12** for workflow playbook internal steps (backend-counted) | Keep **5** for free-form model plans; workflow counts as **1** model-selected playbook |
| `max_model_calls` | 2 | 2 (plan + optional summarize) | unchanged unless separately authorized |
| Session budget USD | 0.50 | unchanged | unchanged — **no automatic increase** |
| Max symbols | n/a | **3** | **3** |

Rationale: expand **backend** step budget inside the trusted workflow; do not give the model a larger free-form tool blast radius.

---

## 6. Partial-result handling

| Event | Behavior |
| --- | --- |
| Scan zero hits | Report `CONDITIONS_NOT_MET` / zero_matches; no fake analyses |
| Scan OK, symbol lacks bars | Per-symbol `SKIPPED` / `CANNOT_VERIFY` + reason |
| Entry not triggered | Continue report with entry status; **no** invented exit/size/risk |
| Risk FAIL | Surface `RISK_BLOCKED` / rules; not a trade rejection theater |
| TM missing plan | Skip TM with prerequisite message |
| Tool error | Mark step `FAIL`; continue other symbols if safe |
| Budget exhausted mid-loop | Stop; list remaining candidates as `SKIPPED: tool_budget` |
| Provider outage | Deterministic fallback of workflow if implemented; else fail closed |
| Model hallucinated tool | Verifier rejects unverified numbers; never claim unexecuted tools |

---

## 7. Research-report format (summary)

**Order:** plain-English desk summary → per-symbol cards → expandable tool evidence.

Per symbol: scanner setup & source date; entry status & evidence; exit if any; size if any; risk outcome; optional TM; missing prerequisites; verification status; data freshness class.

Global: selection rule; data-mode; clock; warnings; “scanner hits ≠ approved trades.”

Full schema: `TRADEROS_AGENT_PHASE72_TOOL_FLOW.md` §4.

---

## 8. Phase 7.2B implementation plan (sequence)

1. **Data probe** — scripted inventory: which daily-spark / wall5m symbols have usable 5m bars for Oct 19 2026; document TSLA-only entry fixture.  
2. **Workspace isolation** — serial analysis helper: bind symbol, run chain, snapshot evidence, clear sticky artifacts.  
3. **`market_research_workflow` playbook** — scan → select ≤3 → analyze loop → ResearchReport JSON.  
4. **Composer** — deterministic multi-symbol narration + step matrix.  
5. **Intent + OpenAI tool** — compound NL → workflow; single hosted function.  
6. **Verifier** — per-symbol section checks; executed-tool attestation.  
7. **UI** — summary + expandable evidence; selection disclosure.  
8. **Tests** — see test plan (mocked; deterministic; optional later hosted).  
9. **Docs / QA** — Phase 7.2B report; keep provider deterministic until authorized smoke.

**Stop line:** No 7.2B code in this phase.

---

## 9. Acceptance criteria (for future 7.2B)

1. One NL ask can run scan → ≤3 analyses → structured report without claiming unrun tools.  
2. Selection rule transparent and deterministic.  
3. TSLA offline path fidelity preserved (364.18 / 358.32 / 370.04 / 8 / 46.88 / OR levels when applicable).  
4. Non-fixture symbols skip honestly.  
5. No cross-symbol fingerprint/level bleed.  
6. Current vs offline still `CANNOT_VERIFY`.  
7. Forbidden broker tools never callable.  
8. Verifier rejects hallucinated multi-symbol numbers.  
9. Tool budget exhaustion yields partial report, not silent truncate.  
10. Provider remains configurable; defaults deterministic; no unpaid “budget creep.”

---

## 10. Security & cost implications

**Security (preserve 6.4.1 / 7.1C):**

- Deny list unchanged: approve/submit/fill/cancel/flatten/ledger reset/risk mutate/shell/filesystem write.  
- Workflow runs only allowlisted adapters.  
- Backend gates > prompts.  
- Redacted digests only to hosted models; no raw ledgers/API keys.

**Cost:**

- Prefer **one** hosted plan selecting the workflow + optional summarize.  
- Avoid N× OpenAI round-trips per symbol.  
- Offline classroom eval should stay on **deterministic** provider.  
- Any live OpenAI multi-tool smoke requires **new explicit authorization** and a hard session cap.

---

## Open questions for 7.2B kickoff

1. Default scan mode for compound asks: `daily` vs `orb` when unspecified?  
2. Should optional `research_summary` run once (desk) or per symbol?  
3. Acceptable wall-clock for 1 scan + 3 analyses offline (seconds)?  
4. UI: new “Research report” panel vs extend AgentEvidencePanel?

---

**End of Phase 7.2A architecture.** Do not implement 7.2B until requested.
