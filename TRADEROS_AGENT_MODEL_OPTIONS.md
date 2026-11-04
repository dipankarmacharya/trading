# TraderOS Agent — Model Options (Phase 7.1)

**Paid inference stays opt-in.** Default provider is still **deterministic** (`intent-router-v1`).  
Cursor subscription does **not** cover TraderOS agent inference.

Phase 7.1 wires **OpenAI Responses API** with model **`gpt-6-luna`**. Hosted calls require an explicit enable flag — having `OPENAI_API_KEY` in `.env` alone does **not** activate paid traffic.

---

## Supported provider IDs

| `TRADEROS_AGENT_LLM_PROVIDER` | Cost | Privacy | Status in 7.1 |
| --- | --- | --- | --- |
| `deterministic` (**default**) | $0 | Full (no model) | **Live** — keyword/intent → playbooks |
| `fake` | $0 | Full | **Live** — scripted eval harness |
| `ollama` | $0 infra | Full (local) | Adapter ready; disabled until `TRADEROS_AGENT_LLM_ENABLE_LIVE=true` |
| `openai` | Usage-based | Redacted digests leave machine | **Implemented** (Responses API); disabled until `ENABLE_HOSTED=true` |
| `anthropic` | Usage-based | Data leaves machine | Stub only (not wired) |

---

## A. Deterministic router (recommended default / rollback)

```bash
TRADEROS_AGENT_LLM_PROVIDER=deterministic
# or unset the variable and restart the API
TRADEROS_AGENT_LLM_ENABLE_HOSTED=false
```

- Zero cost, private, classroom/eval fidelity.
- Automatic **labeled** fallback when OpenAI is unavailable (`openai+fallback_deterministic`).

---

## B. Local — Ollama

Unchanged from Phase 6.2: `PROVIDER=ollama` + `ENABLE_LIVE=true`.

---

## C. Hosted OpenAI (Phase 7.1)

| Item | Value |
| --- | --- |
| API | OpenAI **Responses** (`client.responses.create`) |
| Default model | `gpt-6-luna` (override with `TRADEROS_AGENT_LLM_MODEL`) |
| Key | `OPENAI_API_KEY` in gitignored root `.env` **or** `TRADEROS_AGENT_LLM_API_KEY` (override). **One key is enough.** |
| Enable | `TRADEROS_AGENT_LLM_PROVIDER=openai` **and** `TRADEROS_AGENT_LLM_ENABLE_HOSTED=true` |
| Tools | Allowlisted playbooks + `timemachine_latest` / `alerts_list` only — no OpenAI hosted shell/web_search |
| Authority | Original engine numbers; AnswerVerifier + Phase 6.4.1 freshness/symbol guards |
| Fallback | Deterministic router with prominent UI/markdown label |

### Enable (local API process)

```bash
# root .env (gitignored) — already may contain OPENAI_API_KEY
TRADEROS_AGENT_LLM_PROVIDER=openai
TRADEROS_AGENT_LLM_MODEL=gpt-6-luna
TRADEROS_AGENT_LLM_ENABLE_HOSTED=true
```

Restart the FastAPI process after changing env (`python -m app` loads `.env` via `load_local_env()`).

### Rollback

```bash
TRADEROS_AGENT_LLM_PROVIDER=deterministic
TRADEROS_AGENT_LLM_ENABLE_HOSTED=false
```

---

## Environment reference (7.1)

```bash
TRADEROS_AGENT_LLM_PROVIDER=deterministic   # or fake|ollama|openai|anthropic
TRADEROS_AGENT_LLM_MODEL=gpt-6-luna
TRADEROS_AGENT_LLM_BASE_URL=                # openai default https://api.openai.com/v1
OPENAI_API_KEY=                             # preferred; server-side only
TRADEROS_AGENT_LLM_API_KEY=                 # optional override of OPENAI_API_KEY
TRADEROS_AGENT_LLM_ENABLE_LIVE=false        # ollama HTTP
TRADEROS_AGENT_LLM_ENABLE_HOSTED=false      # paid OpenAI — must be true to call
TRADEROS_AGENT_LLM_MAX_TOOL_CALLS=5
TRADEROS_AGENT_LLM_MAX_MODEL_CALLS=2
TRADEROS_AGENT_LLM_MAX_TOKENS=2048
TRADEROS_AGENT_LLM_MAX_INPUT_TOKENS=8000
TRADEROS_AGENT_LLM_MAX_OUTPUT_TOKENS=2048
TRADEROS_AGENT_LLM_TIMEOUT_SEC=60
TRADEROS_AGENT_LLM_RATE_LIMIT_RETRIES=2
TRADEROS_AGENT_LLM_RATE_LIMIT_BACKOFF_SEC=2
TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.50  # local guard, not a provider hard cap
TRADEROS_AGENT_LLM_PRICE_INPUT_PER_M=0.10
TRADEROS_AGENT_LLM_PRICE_CACHED_INPUT_PER_M=0.01
TRADEROS_AGENT_LLM_PRICE_OUTPUT_PER_M=0.50
```

See `TRADEROS_OPENAI_COST_CONTROLS.md` and `TRADEROS_OPENAI_SECURITY.md`.

---

## Live smoke (requires explicit user approval)

Do **not** run paid requests until approved. Procedure: `TRADEROS_OPENAI_SMOKE_TEST.md` (≤5 Responses calls).
