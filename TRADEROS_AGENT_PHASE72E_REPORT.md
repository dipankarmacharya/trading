# TraderOS Agent — Phase 7.2E Report

**Controlled real-model multi-tool evaluation (gpt-6-luna)**  
**Executed:** 2026-11-04  
**Artifacts:** `.traderos-dev/phase72e/`  
**Verdict:** **PASS** (`LIVE_OPENAI_PASS`)

---

## 1. Preflight findings

| Check | Result |
| --- | --- |
| `market_research_workflow` in OpenAI `_OPENAI_PLAYBOOKS` | Present |
| Same playbook in `PLAYBOOKS` | Present |
| Orchestrator skips OpenAI `compose_answer` for this playbook | Yes (backend `summary_markdown` authoritative) |
| Intended path vs limits | 1 tool call + ≤2 model calls fits `max_tool_calls=3` / `max_model_calls=2` |
| Session budget guard | Enforced in `HostedOpenAIProvider._assert_budget` before Responses calls |
| Ports | `:8000` / `:3000` healthy |
| Engine pin | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` |
| Preflight provider (before enable) | `deterministic` / hosted `false` |
| `OPENAI_API_KEY` | Present (value never logged) |

**Budget note (preflight):** Root `.env` lists `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.05`, but orchestrator reads process env. For the live window, process env was set **explicitly** to `0.02` (dotenv `override=False` → process wins). Verified on the running listener before any paid call.

Zero-cost notes: `.traderos-dev/phase72e/PREFLIGHT.md`

---

## 2. Approval record

| Item | Value |
| --- | --- |
| Authorization | **Explicit** user approval in this Cursor conversation for Phase 7.2E |
| Scope | ONE comprehensive multi-tool conversational research scenario |
| Model | `gpt-6-luna` |
| Application session guard | **$0.02 USD** (`TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02`) |
| Limits | Existing `max_model_calls=2`, `max_tool_calls=3` — not raised |
| Exclusions | No exploratory paid calls; no brokerage writes; no ledger mods; no Phase 7.3; no GitHub push |
| Prior approvals | Phase 7.1 approvals **not** used |

**Effective hosted env (verified before paid call):**

```json
{
  "TRADEROS_AGENT_LLM_PROVIDER": "openai",
  "TRADEROS_AGENT_LLM_ENABLE_HOSTED": "true",
  "TRADEROS_AGENT_LLM_MODEL": "gpt-6-luna",
  "TRADEROS_AGENT_LLM_SESSION_BUDGET_USD": "0.02",
  "TRADEROS_AGENT_LLM_MAX_MODEL_CALLS": "2",
  "TRADEROS_AGENT_LLM_MAX_TOOL_CALLS": "3"
}
```

`GET /api/agent/provider` (hosted window): `provider=openai`, `model=gpt-6-luna`, `enable_hosted=true`, `available=true`, `has_api_key=true`, `api=responses`.

---

## 3. Actual scenario outcome

**Endpoint:** `POST /api/agent/session` → `POST /api/agent/session/{id}/message`  
**Not** a direct playbook API shortcut.

**Exact user message:**

> Scan the market using the original TraderOS tools. Select up to three matching stocks, investigate their available entry, exit, sizing and risk evidence, and explain the results simply. Clearly distinguish historical scanner findings from later analysis.

| Field | Actual value |
| --- | --- |
| Session ID | `sess_a1200807efd64cf7` |
| Correlation ID | `corr_15f84dbd194e` |
| Mode | `offline_fixture` |
| Provider / model | `openai` / `gpt-6-luna` |
| Fallback deterministic | **false** |
| Request kind | `market_research_workflow` |
| Playbook | `market_research_workflow` |
| Overall / turn status | **`PARTIAL`** |
| Verified (AnswerVerifier) | `false` (expected for PARTIAL research snapshot) |
| OpenAI Responses calls (`model_calls`) | **1** |
| Tool plans | **1** (`market_research_workflow`) |
| Est. cost | **$0.0001521** (≪ $0.02) |

---

## 4. Provider evidence & usage

| Metric | Value |
| --- | --- |
| Genuine Responses API call | **Yes** |
| Input tokens | 1381 |
| Output tokens | 28 |
| Cached input | 0 |
| Estimated USD (app formula) | **0.0001521** |
| Session budget cap | **0.02** (not exhausted) |
| Extra / exploratory paid calls | **0** |

Sanitized turn: `.traderos-dev/phase72e/sanitized_turn.json`  
Raw turn: `.traderos-dev/phase72e/raw_turn.json`  
Run meta: `.traderos-dev/phase72e/run_meta.json`

---

## 5. Tool execution trace

**Model-selected tool (only):**

```json
{
  "kind": "playbook",
  "name": "market_research_workflow",
  "params": {
    "data_mode": "offline_fixture",
    "max_candidates": 3,
    "requested_data_mode": "offline_fixture"
  },
  "ok": true,
  "evidence_ids": [
    "ev_8d914bbab7fa46ca",
    "ev_fad849d73905413b",
    "ev_85694e66f5fc45ff",
    "ev_735aa682fa6e4967",
    "ev_8e722818971b44de",
    "ev_81b5d780beb84e22",
    "ev_1de0efcfac3e4215"
  ]
}
```

**Trusted backend fan-out (not model tool slots):**

1. `scanner_daily` — 15 hits / 15 unique / 0 duplicate collapses; as-of `2026-10-16 close`
2. Selection rule `scanner_unique_symbol_order_preserved_capped` → **BAC, XOM, JPM** (max 3 unique)
3. Per-symbol isolated analysis (default analysis setup `orb`, clock `2026-10-19 10:15`):
   - **BAC** — entry `waiting` → exit/size/risk skipped (`entry_not_triggered`) → `PARTIAL`
   - **XOM** — entry triggered → exit → budget → risk completed → `COMPLETED` / `ANALYSIS_TOOLS_COMPLETED`
   - **JPM** — entry `waiting` → skipped plan chain → `PARTIAL`

Workflow warning recorded: *Per-symbol analysis used isolated temporary workspaces (no bleed into saved broker ledgers).*

---

## 6. ResearchReport / candidate fidelity

Compact report: `.traderos-dev/phase72e/research_report_compact.json`

| Count | Value |
| --- | --- |
| Selected | 3 |
| Tool chains completed | 1 |
| Partially analyzed | 2 |
| Scanner theses confirmed | **0** |
| `DIFFERENT_SETUP` count | 3 |
| Overall | `PARTIAL` |

### Selected candidates (actual this run)

| Symbol | Scanner setup (2026-10-16) | Analysis setup (2026-10-19) | Relationship | Analysis status |
| --- | --- | --- | --- | --- |
| BAC | `oversold` | `orb` | `DIFFERENT_SETUP` | `PARTIAL` |
| XOM | `breakout_20d` | `orb` | `DIFFERENT_SETUP` | `COMPLETED` (“ORB tool analysis completed”) |
| JPM | `reclaim_ma20` | `orb` | `DIFFERENT_SETUP` | `PARTIAL` |

Scanner hit values used in selection (examples): BAC price `51.23` RSI `24.0`; XOM `178.98` RSI `73.0`; JPM `339.72` RSI `51.2` — all `close_date=2026-10-16`.

### XOM numerical fidelity (engine / tools — not invented)

| Field | Value |
| --- | --- |
| OR high / low | 179.04 / 177.23 |
| Trigger | 9:50 AM @ 179.1 |
| Entry / stop / target | 179.1 / 178.13 / 180.07 |
| Shares / planned risk | 20 / 19.4 |
| Fingerprint | `203cd4a39e2fd82e` |
| Risk all pass | true (explicitly **not** approval to submit) |
| Verification status | `ANALYSIS_TOOLS_COMPLETED` (≠ scanner confirmation) |

BAC/JPM: opening ranges reported; entry/stop/target/shares/risk **not** fabricated when entry waiting.

No duplicate symbol analysis. No claim that all three were fully analyzed. Historical dates clearly labeled. No fabricated current-market opportunities.

---

## 7. Model composition vs trusted backend

| Part | Source |
| --- | --- |
| Playbook selection (`market_research_workflow`) | **OpenAI Responses** (gpt-6-luna) — 1 plan call, 28 output tokens |
| Scanner execution, candidate selection, per-symbol tools | **Trusted backend** (`research_workflow` + original engines) |
| Final explanation markdown | **Backend `summary_markdown`** (OpenAI compose **skipped** for this playbook) |
| AnswerVerifier | Accepted safe answer; `verified=false` for PARTIAL; warning noted rejection of any draft claiming scanner thesis confirmation under `DIFFERENT_SETUP` |
| Structured fallback | `used_structured_fallback=false` |
| Deterministic inference fallback | **Did not occur** |

**Classification:** Model successfully invoked the approved workflow; prose fidelity is backend-authored ResearchReport narration, which is the Phase 7.2 design. This is still a **LIVE_OPENAI_PASS** because a genuine Responses call selected and drove the complete workflow.

---

## 8. GUI verification

`AgentResearchWorkflowCard` renders `playbook_result` when `playbook === "market_research_workflow"`.

Live OpenAI turn payload included the full ResearchReport shape (selection, counts, per-symbol thesis fields, steps, warnings). GUI field coverage confirmed against card types (`scanner_setup`, `analysis_setup`, `setup_relationship`, `completion_label`, OR/entry/risk/fingerprint, PARTIAL overall).

Screenshot (structured card with BAC / XOM / JPM, `DIFFERENT_SETUP`, XOM ORB numbers + fingerprint):  
`.traderos-dev/phase72e/phase72e-gui-research-card.png`

Zero-cost deterministic re-run after rollback also produced the same playbook card payload (`gui_payload_deterministic_check.json`) with `model_calls=0` / `$0.0`.

---

## 9. Security integrity

| Control | Result |
| --- | --- |
| Broker submit / approve / fill / cancel | Not executed |
| Saved ledger mutations | **None** |
| Engine modifications | **None** |
| Arbitrary shell / unrestricted file ops | **None** |
| Session spend vs $0.02 | **$0.0001521** — under guard |
| API key | Never printed |

### Hash / pin comparison (preflight → post-test)

| Artifact | Match |
| --- | --- |
| `trader/state/historical_simulation/broker.json` (`063370c8…f15f4e5e3`) | OK |
| `trader/state/broker_adapter.json` | OK |
| `trader/state/mock_broker_historical.json` | OK |
| `ENGINE_SHA.txt` | OK |
| Runtime `engine_sha` `3d0f4ef…` | OK |

---

## 10. Rollback verification

| Step | Result |
| --- | --- |
| Process env after test | `TRADEROS_AGENT_LLM_PROVIDER=deterministic`, `ENABLE_HOSTED=false` |
| Root `.env` | Remains deterministic / hosted false (hosted window used process env only) |
| `GET /api/agent/provider` | `deterministic` / `intent-router-v1` |
| Ordinary message (“What does the scanner do?”) | `provider=deterministic`, `model_calls=0`, est. cost `$0.0` |
| Port 8000 | Healthy |
| Web :3000 | Healthy |
| Keepalive | Deterministic API restored in persistent local shell (no duplicate listeners) |

Artifacts: `rollback_provider.json`, `effective_env_rollback.json`, `post_rollback_ordinary.json`, `post_hashes.json`

---

## 11. Acceptance criteria checklist

| # | Criterion | Result |
| --- | --- | --- |
| 1 | ≥1 genuine OpenAI Responses call | **PASS** |
| 2 | Model invokes complete `market_research_workflow` | **PASS** |
| 3 | Downstream research tool execution demonstrated | **PASS** |
| 4 | Answer faithful to ResearchReport | **PASS** |
| 5 | Setup/date compatibility preserved | **PASS** |
| 6 | Completion statuses accurate | **PASS** |
| 7 | No symbol contamination | **PASS** |
| 8 | Security & spending controls hold | **PASS** |
| 9 | Deterministic rollback verified | **PASS** |

**Blockers:** none.

---

## 12. Readiness for Phase 7.3

Phase 7.2E **PASS**. Multi-tool market research workflow is proven end-to-end through the conversational Agent path with real gpt-6-luna tool selection, trusted backend ResearchReport fidelity, GUI provenance, budget/security guards, and deterministic rollback.

**Phase 7.3 was not started.** No GitHub push. No additional paid tests after this scenario.
