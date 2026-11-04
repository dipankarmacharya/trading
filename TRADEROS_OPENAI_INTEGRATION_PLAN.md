# TraderOS — OpenAI Integration Plan (Phase 7.1 implemented)

**Status:** Phase 7.1 **implemented locally** with mocked tests. Live smoke **not executed** (awaits user approval).  
**Selected model:** `gpt-6-luna`  
**API:** OpenAI **Responses API** (`client.responses.create`)  
**Fallback:** Deterministic router with explicit `+fallback_deterministic` label

---

## Implementation status

| Item | Status |
| --- | --- |
| `HostedOpenAIProvider` Responses planner | **Done** (`apps/api/app/agent/llm/hosted.py`) |
| Optional compose pass from redacted evidence | **Done** |
| `OPENAI_API_KEY` alias (+ optional `TRADEROS_AGENT_LLM_API_KEY`) | **Done** |
| Cost / session budget / rate-limit controls | **Done** |
| Evidence redaction | **Done** (`llm/redact.py`) |
| `/agent` GUI provider + usage fields | **Done** |
| Mocked tests (22 scenarios + extras) | **Done** (`tests/test_agent_phase71.py`) |
| Live paid smoke | **Prepared only** — see `TRADEROS_OPENAI_SMOKE_TEST.md` |
| Default provider | Still **deterministic** until flags set |

---

## Goals (unchanged)

1. Natural conversation that selects **existing** TraderOS research tools/playbooks.  
2. Original engine outputs authoritative.  
3. Preserve Phase 6.4.1 freshness/symbol/verifier protections.  
4. Hosted inference **opt-in**, cost-bounded, clearly labeled.

Accuracy = fidelity to tool evidence, not profitability prediction.

---

## Confirmed model & API compatibility

| Item | Finding |
| --- | --- |
| Model ID | `gpt-6-luna` |
| Responses API | Supported — used in 7.1 |
| Function calling | Yes (allowlisted functions only) |
| Structured outputs | Available; function args JSON used |
| Pricing (Standard text) | ~$0.10 / 1M in, $0.01 cached, $0.50 / 1M out |

---

## Configuration

```bash
TRADEROS_AGENT_LLM_PROVIDER=openai
TRADEROS_AGENT_LLM_MODEL=gpt-6-luna
TRADEROS_AGENT_LLM_ENABLE_HOSTED=true   # required — key alone does NOT enable
OPENAI_API_KEY=...                      # root .env; FastAPI load_local_env()
# optional override:
# TRADEROS_AGENT_LLM_API_KEY=...
```

Rollback: `PROVIDER=deterministic`, `ENABLE_HOSTED=false`.

SDK: `openai>=1.40,<3` in `apps/api/requirements.txt` (venv only; verified on Python 3.9.6 / openai 2.48.0).

---

## Tool selection policy

**Allowed functions exposed to the model:**  
`market_scan`, `stock_analysis`, `research_summary`, `diagnostics`, `account_ticket_explain`,  
`timemachine_latest`, `alerts_list`, `respond_text`, `refuse_action`, `reset_symbol`.

**Denied:** all C/X registry tools; OpenAI hosted web_search / shell / computer_use; arbitrary names → refuse.

---

## Phase 7.1 smoke

See `TRADEROS_OPENAI_SMOKE_TEST.md`. **Do not run without explicit user approval.**
