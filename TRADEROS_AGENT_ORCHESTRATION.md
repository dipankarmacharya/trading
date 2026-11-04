# TraderOS Agent — Orchestration (Phase 7.1)

**Status:** Conversational API + provider-neutral planner + OpenAI Responses adapter (opt-in).  
**GUI:** `/agent` (Phase 6.3+). **Paid inference:** disabled until `TRADEROS_AGENT_LLM_ENABLE_HOSTED=true`.

## Architecture

```
User message
    → SessionCtx (bound_symbol, mode, evidence bag, estimated_spend_usd)
    → AgentLLM.plan()   [deterministic | fake | ollama* | openai* | anthropic†]
    → Schema-validated PlannedAction[]  (allowlist enforced)
    → Execute allowlisted playbook/tool via Phase 6.1 registry
    → Optional OpenAI compose_answer() from redacted evidence (≤ max_model_calls)
    → AnswerVerifier (numbers ↔ evidence; Phase 6.4.1 freshness/symbol)
    → Beginner-safe answer_markdown + usage + provider labels
```

\*Live Ollama/OpenAI require explicit enable flags — see `TRADEROS_AGENT_MODEL_OPTIONS.md`.  
†Anthropic remains a stub.

On `ProviderUnavailableError` (missing key, auth, rate limit, outage, session budget, hosted disabled):  
orchestrator uses **DeterministicProvider** and sets  
`provider="{name}+fallback_deterministic"` plus a visible **Deterministic fallback** banner.

## HTTP API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/agent/provider` | Provider health (boolean `has_api_key` only — no secrets) |
| `POST` | `/api/agent/session` | Create session (`mode`, `clock_now`, `bound_symbol`) |
| `GET` | `/api/agent/session/{id}` | Snapshot |
| `GET` | `/api/agent/session/{id}/evidence` | Evidence bag |
| `POST` | `/api/agent/session/{id}/message` | User question / follow-up |
| `POST` | `/api/agent/session/{id}/reset` | Clear messages + symbol + evidence + spend |
| `POST` | `/api/agent/session/{id}/cancel` | Mark cancel |

Turn payload includes `usage`, `research_only`, `fallback_deterministic` (Phase 7.1).

## Code map

| Module | Role |
| --- | --- |
| `apps/api/app/agent/llm/hosted.py` | OpenAI Responses planner + compose |
| `apps/api/app/agent/llm/redact.py` | Minimize/scrub tool digests before egress |
| `apps/api/app/agent/llm/__init__.py` | Factory; `OPENAI_API_KEY` alias |
| `apps/api/app/agent/session.py` | Sessions + anti-bleed + spend accumulator |
| `apps/api/app/agent/orchestrator.py` | Plan → execute → compose → verify |
| `apps/api/app/agent/verifier.py` | Numerical entailment + structured fallback |
| `apps/api/app/agent/composer.py` | Local narration when compose skipped |

## OpenAI tool loop (bounded)

1. **Model call 1:** Responses + function tools (playbooks / NL tools / respond / refuse).  
2. Orchestrator executes allowlisted actions only (`max_tool_calls`).  
3. **Model call 2 (optional):** `compose_answer` with redacted evidence digest.  
4. Stop — no unbounded while-loop. `max_model_calls` default **2**.

Unsupported function names → refuse action (never execute). Broker write tools never appear in the schema and remain denied at the registry boundary.

## Intent coverage

Unchanged from Phase 6.2/6.5 for the deterministic path. OpenAI may paraphrase routing but cannot expand permissions.

## Context rules

- Bound symbol sticky until reset or explicit new symbol.
- Symbol switch clears prior `calculated_values`.
- `offline_fixture` never presented as live current setup (6.4.1).
- Session spend estimate stops further hosted calls when `SESSION_BUDGET_USD` reached (local guard).

## Evidence verification

Engine outputs remain authoritative. Model prose that invents numbers is rejected or replaced with structured fallback (`verified=false`).

## Safety

Forbidden tools stay denied in `permissions.py` / `DENIED_TOOL_IDS`.  
See `TRADEROS_OPENAI_SECURITY.md`.
