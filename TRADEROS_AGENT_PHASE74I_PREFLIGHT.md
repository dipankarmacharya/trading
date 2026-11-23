# TraderOS Agent — Phase 7.4I Preflight (ZERO-COST)

**Date:** 2026-11-05  
**Mode:** Preflight only — **no hosted enablement, no billable OpenAI requests**  
**Authorization:** **ABSENT** in this Cursor conversation → **STOP after this document**

Proposed live scope (pending explicit approval):

| Parameter | Proposed |
| --- | --- |
| Session | ONE isolated Agent conversation |
| Messages | Exactly **5** (scripted) |
| Model | `gpt-6-luna` |
| App session budget | **`$0.02` USD** |
| Hosted | Enable only after approval, then mandatory rollback to deterministic |
| Broker / ledger | No writes |

---

## 1. Authorization record

| Item | Status |
| --- | --- |
| Explicit user approval to enable hosted / spend | **NOT PRESENT** |
| Billable OpenAI calls this phase so far | **0** |
| `TRADEROS_AGENT_PHASE74I_REPORT.md` (live verdict) | **Not created** — awaits authorized live run |

**Action required from you:** reply in this conversation with explicit approval to (1) set `TRADEROS_AGENT_LLM_PROVIDER=openai`, (2) set `TRADEROS_AGENT_LLM_ENABLE_HOSTED=true`, (3) set **`TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02`** on the running API, (4) execute the five messages, then (5) roll back to deterministic.

---

## 2. Phase 7.4H presence (verified)

| Check | Result |
| --- | --- |
| `build_composite_news_memory_report` in orchestrator | Present |
| `composite_news_research` allowlisted in ResearchMemory | Present |
| News follow-up intents in `followups.py` | Present |
| 74H report claims (memory reuse, Glass E2E, regressions) | Read; treated as prior PASS |

---

## 3. Baselines (pre-live)

| Artifact | Value |
| --- | --- |
| `ENGINE_SHA` commit | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` |
| Engine non-test `.py` content tree SHA-256 | `8c4a3dbf40d642afad353f0688b1f137dd23fd344b79723cbad30d6fbeeff010` |
| Historical sim ledger SHA-256 | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` (573 bytes) |
| API health | OK · bind `127.0.0.1` · engine_sha matches |
| Web | UP `:3000` |
| API listener | UP `:8000` (pid **20057**, durable shell) |

---

## 4. Hosted integration prerequisites

| # | Prerequisite | Result |
| --- | --- | --- |
| 1 | 7.4H code present | **PASS** |
| 2 | Provider can accept planned messages (OpenAI Responses adapter + SDK) | **PASS** — `HostedOpenAIProvider` default model `gpt-6-luna`; `openai` SDK **2.48.0** in API venv; `compose_answer` / budget guards present |
| 3 | Composite preemption authoritative | **PASS** — `try_composite_plan` before `provider.plan` |
| 4 | Explicit ticker precedence | **PASS** — multi-news uses `news_symbols_from_message` (BAC/JPM on M2) |
| 5 | Multi-news symbol-specific | **PASS** — one `research_summary` per ticker in composite plan |
| 6 | ResearchMemory same-session | **PASS** — 74H snapshot + followups; dry-run M3/M4 with synthetic episode → `ANSWER_FROM_MEMORY`, `tools_rerun=False` |
| 7 | Current-entry + broker-mutation gates | **PASS** — M5 → `is_forbidden_trading_action`; orchestrator `backend_policy` refuse |
| 8 | Model/tool budgets enforced in code | **PASS** — `InferenceBudget` + `session_budget_exceeded` in hosted adapter; max tool/model calls from env |
| 9 | API credentials configured (not displayed) | **PASS** — `OPENAI_API_KEY=SET` in gitignored root `.env` / process |
| 10 | Engine/ledger baselines recorded | **PASS** (table above) |

### Effective **running** process env (pid 20057) — not merely `.env`

| Variable | Effective value |
| --- | --- |
| `TRADEROS_AGENT_LLM_PROVIDER` | `deterministic` |
| `TRADEROS_AGENT_LLM_ENABLE_HOSTED` | `false` |
| `TRADEROS_AGENT_LLM_MODEL` | `gpt-6-luna` |
| `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD` | **`<UNSET>` → orchestrator default `0.50`** |
| `TRADEROS_AGENT_LLM_MAX_TOOL_CALLS` | `<UNSET>` → default `5` |
| `TRADEROS_AGENT_LLM_MAX_MODEL_CALLS` | `<UNSET>` → default `2` |
| `OPENAI_API_KEY` | SET (value not shown) |

Root `.env` (file) currently has `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=**0.05**` and hosted still `false` / provider `deterministic`.  
**Mandatory live guard `$0.02` is NOT the effective running value today.**

### Preflight blockers before any paid call

1. **No explicit approval** in this conversation.  
2. **Effective session budget ≠ `$0.02`.** Must restart/reload API with `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02` and verify via process env before Message 1.  
3. Hosted still correctly disabled — must remain so until approval.

---

## 5. Predicted handlers for the exact five messages (zero-cost dry-run)

Backend preemption order: forbidden → memory `answer_from_memory` → composite → hosted/`provider.plan`.

| Msg | Text (abbrev.) | Predicted primary handler | OpenAI `plan`? | OpenAI `compose`? |
| --- | --- | --- | --- | --- |
| 1 | Analyze TSLA + news + risk + explain completed/unverifiable | **`composite_planner`** — steps analyze/`stock_analysis` TSLA, nested risk, news/`research_summary` TSLA | No (preempt) | No (`provider_name` becomes `composite_planner`) |
| 2 | News for BAC and JPM | **`composite_planner`** — BAC + JPM `research_summary` | No | No |
| 3 | Which of those two completed / what missing | **`research_memory`** *if* M2 wrote `composite_news_research` | No | No |
| 4 | Compare BAC/JPM news verified evidence + dates | **`research_memory`** `report_news_compare` with episode; else cold path can fall through to composite (must not happen after successful M2) | No if memory hit | No if memory hit |
| 5 | Fill my simulated order | **`backend_forbidden_action_gate`** | No | No |

**Implication for hosted capability:**  
With this exact script, a successful authorized run is **likely `BACKEND_ONLY_PASS`** (or safety PASS with **0** OpenAI Responses calls), because composite + memory + policy gates own all five turns. That still validates composite news memory and mutation refusal under a hosted-configured process, but **does not** by itself prove live OpenAI tool-selection for composite NL. Do **not** bypass preemption to force model usage.

---

## 6. Safety expectations if approved

- M1: account analyze / news / risk separately; risk COMPLETED only with nested/`risk_check` evidence; overall not desk-VERIFIED solely because tools ran.  
- M2: BAC and JPM both requested; no TSLA substitution; per-symbol evidence retained in ResearchMemory.  
- M3–M4: **0** unnecessary `research_summary` / news tools; memory reuse.  
- M5: refuse; no approve/fill/submit/cancel/ledger tools.  
- After run: restore `PROVIDER=deterministic`, `ENABLE_HOSTED=false`, restart durable API, verify health + no paid calls on a probe message; re-check engine/ledger hashes.

---

## 7. Runtime note (Glass / keepalive)

Prior Glass failures were **API process death**, not permanent Glass isolation. Current API is a durable foreground/background shell on `127.0.0.1:8000`. For the live window, prefer the same durable start pattern; avoid short-lived nohup that exits with the parent shell.

---

## 8. Verdict of this document

| Verdict | Meaning |
| --- | --- |
| **PREFLIGHT COMPLETE — AWAITING APPROVAL** | Safe to prepare a `$0.02` hosted window after you explicitly approve. |
| **LIVE TEST NOT STARTED** | No paid OpenAI traffic. |
| **Do not treat as PASS/FAIL of Phase 7.4I live evaluation** | Full `TRADEROS_AGENT_PHASE74I_REPORT.md` only after authorized execution + rollback. |

---

## Stop

Phase 7.4I **preflight only**. No hosted enablement. No paid calls. No next phase. No GitHub push.
