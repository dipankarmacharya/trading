# TraderOS — OpenAI Cost Controls (Phase 7.1)

**Status:** Implemented in settings + orchestrator + `HostedOpenAIProvider`.  
**Note:** Local `SESSION_BUDGET_USD` is an **application soft guard**, not a guaranteed OpenAI account hard cap.

**Model:** `gpt-6-luna`  
**List prices (advisory defaults):** Input $0.10/1M, cached $0.01/1M, output $0.50/1M.

---

## Controls

| Variable | Default | Role |
| --- | --- | --- |
| `TRADEROS_AGENT_LLM_MODEL` | `gpt-6-luna` | Configurable model ID |
| `TRADEROS_AGENT_LLM_MAX_MODEL_CALLS` | `2` | Responses rounds per user message |
| `TRADEROS_AGENT_LLM_MAX_TOOL_CALLS` | `5` | Orchestrator tool ceiling |
| `TRADEROS_AGENT_LLM_MAX_INPUT_TOKENS` | `8000` | Digest truncation guard |
| `TRADEROS_AGENT_LLM_MAX_OUTPUT_TOKENS` | `2048` | `max_output_tokens` |
| `TRADEROS_AGENT_LLM_TIMEOUT_SEC` | `60` | Per-request timeout |
| `TRADEROS_AGENT_LLM_RATE_LIMIT_RETRIES` | `2` | Bounded 429 retries |
| `TRADEROS_AGENT_LLM_RATE_LIMIT_BACKOFF_SEC` | `2` | Backoff base |
| `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD` | `0.50` | Soft stop; then labeled fallback |
| `TRADEROS_AGENT_LLM_PRICE_*_PER_M` | luna list | Estimated USD from usage |

Turn response includes `usage: { input_tokens, output_tokens, cached_input_tokens, model_calls, estimated_cost_usd }`.  
Session accumulates `estimated_spend_usd` (cleared on chat reset).

---

## Loop bounds

No unrestricted autonomous tool loops:

1. Plan (call 1) → execute ≤ `MAX_TOOL_CALLS`  
2. Optional compose (call 2)  
3. Stop

429 → limited retries → `ProviderUnavailableError` → deterministic fallback.  
Timeouts / auth / access denied → same fallback path (no silent OpenAI branding).

---

## Smoke exposure

See `TRADEROS_OPENAI_SMOKE_TEST.md`: ≤5 calls, session budget `$0.05`, expected **≪ $0.01**.  
Requires explicit user approval before any paid request.
