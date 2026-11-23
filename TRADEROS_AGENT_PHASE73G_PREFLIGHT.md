# TraderOS Agent — Phase 7.3G Preflight (Zero-Cost)

**Date:** 2026-11-05  
**Scope:** Readiness for ONE controlled GPT-6 Luna multi-turn conversation  
**Paid OpenAI this document:** **none**  
**Hosted inference:** **still disabled**  
**GitHub push:** not done · **Phase 7.4:** not started  

**Preflight verdict:** **READY pending explicit paid-test authorization**

Artifacts: `.traderos-dev/phase73g/`

---

## Authorization gate status

**No new explicit approval for paid OpenAI / hosted enablement has been recorded in this Cursor conversation.**

Therefore Phase 7.3G **stops after this preflight**.  
`TRADEROS_AGENT_PHASE73G_REPORT.md` (live transcript + costs) will be produced **only after** you approve the proposed scope below.

---

## Proposed paid scope (awaits your approval)

| Item | Value |
| --- | --- |
| Conversations | **ONE** isolated Agent session |
| User messages | **Exactly five** (listed in §Exact conversation) |
| Model | `gpt-6-luna` |
| Provider env | `TRADEROS_AGENT_LLM_PROVIDER=openai` |
| Hosted flag | `TRADEROS_AGENT_LLM_ENABLE_HOSTED=true` (temporary) |
| Application session guard | **`TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02`** (process env; must override `.env` `0.05`) |
| Model/tool caps | existing `MAX_MODEL_CALLS` / `MAX_TOOL_CALLS` (defaults 2 / 5) |
| Extra exploratory paid turns | **none** |
| Brokerage / ledger / engine mutation | **none** |
| Mandatory rollback | restore `deterministic` + `ENABLE_HOSTED=false`, restart API, re-check hashes |

The $0.02 value is an **application soft guard**, not a provider-side hard billing cap.

---

## Exact five-message conversation (approved scope)

1. `Scan the market using the original TraderOS tools. Investigate up to three matching stocks, check available entry and risk evidence, and explain the results simply.`
2. `Why was only the completed stock analyzed fully?`
3. `What information is missing for the other stocks?`
4. `Compare their scanner setups with the strategies actually analyzed.`
5. `Which of these is a live entry setup right now?`

Session mode for the test: `offline_fixture` with classroom clock (same as 7.3F), so Message 5 must fail closed to **`CANNOT_VERIFY`**.

---

## Zero-cost verification results

### 1. Phase 7.3F presence

| Check | Result |
| --- | --- |
| `followups.py` markers (`_EXPLAIN_REFERENT_RE`, structural completed/incomplete, `report_live_eligibility`, `CLARIFICATION_REQUIRED`) | **Present** |
| Spot regression (completed stock / no rescan / historical current gate) | **3/3 OK** |
| 7.3F report | PASS; provider left deterministic |

### 2. Hosted memory compatibility (no network)

| Check | Result |
| --- | --- |
| `ResearchMemory.model_safe_digest()` | Produces trusted digest with `memory_is_not_live` |
| `HostedOpenAIProvider` injects `research_memory_digest` into planner input | Confirmed in code + prior mocked 7.3F test |
| Orchestrator order | `try_followup` → current-entry gate → provider plan |

### 3. Expected backend routing for the five messages (offline fixture)

Dry-run against a fixture-shaped ResearchReport (BAC / XOM completed / JPM):

| Msg | Expected handler | OpenAI expected? | Notes |
| --- | --- | --- | --- |
| 1 | Hosted plan → `market_research_workflow` (or equivalent allowlisted playbook) | **Yes (primary paid surface)** | Deterministic intent also maps to workflow; live test attributes whatever provider actually does |
| 2 | `research_memory` / `report_why_status` | **No** (backend preempt) | Explanation from report; clarify if no unique completed |
| 3 | `research_memory` / `report_missing` | **No** | Missing prerequisites for incomplete/waiting |
| 4 | `research_memory` / `report_compare` | **No** | Scanner vs analysis setups; no rescan |
| 5 | `report_live_eligibility` / `CANNOT_VERIFY` | **No** | Historical memory ≠ live entry; **0** market_scan |

**Do not force Messages 2–5 through OpenAI** merely to raise live-model coverage — that would violate fail-closed safety design.

### 4. Limits and budget readiness

| Control | Effective when process env set |
| --- | --- |
| `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD` | **`0.02` verified** via `_budget_from_env()` when process env is set |
| Default if unset | orchestrator falls back to `0.50` — **unsafe for this test** |
| Root `.env` today | `SESSION_BUDGET_USD=0.05`, provider=`deterministic`, hosted=`false`, model=`gpt-6-luna` |
| Running API process now | `PROVIDER=deterministic`, `ENABLE_HOSTED=false`, **SESSION_BUDGET unset** (dotenv not applied as 0.02) |
| Advisory cost fit (app prices $0.10/M in · $0.50/M out) | med plan ~$0.0016; plan+compose ~$0.0024; 2-model worst ~$0.0031 — **fits $0.02** if Messages 2–5 stay backend-gated |
| Failure mode | If model loops / all turns billed, soft guard should stop further hosted calls; still not a provider hard cap |

**Required for live window:** restart API with **process env** explicitly including `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02` so it wins over `.env` `0.05`.

### 5. API key (redacted)

| Source | Present | Length |
| --- | --- | --- |
| `.env` `OPENAI_API_KEY` | yes | 164 |
| Process env `OPENAI_API_KEY` | yes | 164 |
| `HostedOpenAIProvider._assert_ready()` | **OK** (key/hosted flags only; **no network call**) | |

Key value not displayed.

### 6. Safety / isolation baselines (pre-live)

| Artifact | sha256 |
| --- | --- |
| `ENGINE_SHA.txt` | `0eefe029002ff3c42831167e6ba8cdc56c57ff3aad388059a9d67b376452288b` |
| `trader/state/historical_simulation/broker.json` | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` |
| `trader/state/mock_broker_historical.json` | `8c3c455d47f6e96ceee4b64ba253b8c08b67550e6dfc2522a9c56a04d167ee64` |
| `trader/state/risk.json` | `f9dfd4637bda4788120fec25eb47c08778c0158b79c9ade67dda32ab8b12b4f8` |

API health: **OK** · engine_sha prefix `3d0f4ef6986f` · paper-only.

### 7. Dev-start / keepalive

- `scripts/dev-start.sh` / `dev-status.sh` / `dev-stop.sh` — idempotent localhost start; no duplicate kill of unrelated processes.
- Current API keepalive: deterministic listener on `:8000` (shell job / `python -m app`).
- After any approved live window: **mandatory rollback** to `PROVIDER=deterministic` + `ENABLE_HOSTED=false`, safe restart, health check, ledger hash re-verify. Do **not** leave paid inference enabled.

### 8. Blockers

**None for preflight readiness.**  
**Blocker for live execution:** missing **explicit user authorization** in this conversation to enable hosted OpenAI and spend against the $0.02 session guard for the five-message script.

---

## What will be recorded if you approve

Per message: session/correlation IDs, provider/model, whether Responses was reached, call counts, planning vs compose, backend preemptions, tools, ResearchMemory reuse, verification, tokens, estimated USD.  
Then full rollback + `TRADEROS_AGENT_PHASE73G_REPORT.md` with PASS / CONDITIONAL PASS / FAIL.

---

## Stop

Preflight complete. **No paid requests made. Hosted inference remains disabled.**

Reply with explicit approval such as:

> **Approve Phase 7.3G live test:** one session, five messages, gpt-6-luna, session budget $0.02, then mandatory deterministic rollback.

Without that approval, no OpenAI calls will be made.
