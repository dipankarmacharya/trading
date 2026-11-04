# TraderOS — OpenAI Security Controls (Phase 7.1)

**Status:** Enforced in code for the OpenAI Responses path. Hosted inference remains **disabled** by default.

---

## 1. Secret handling

| Rule | Detail |
| --- | --- |
| Storage | Gitignored root `.env` |
| Load | `load_local_env()` at FastAPI startup |
| Names | `OPENAI_API_KEY` **or** `TRADEROS_AGENT_LLM_API_KEY` (one key; latter overrides) |
| Logging / UI / chat | Never expose value — only `has_api_key` boolean |
| Client | Server-side API process only |

Explicit `api_key=""` on `HostedOpenAIProvider` does **not** inherit shell env (prevents accidental live calls in tests).

---

## 2. Activation gates

All required:

1. `TRADEROS_AGENT_LLM_PROVIDER=openai`
2. `TRADEROS_AGENT_LLM_ENABLE_HOSTED=true`
3. Resolved API key present
4. `openai` SDK installed in `apps/api/.venv`

---

## 3. Tool allowlist

Backend builds function schemas from approved playbooks/tools only.  
Orchestrator + `DENIED_TOOL_IDS` still block broker writes even if the model hallucinates a name.

---

## 4. Prompt injection

- Tool digests framed as `UNTRUSTED_TOOL_DATA`
- Secrets scrubbed by `redact.py`
- Injection in tool text cannot add broker tools to the schema
- Verifier rejects invented numbers / unsupported VERIFIED live claims

---

## 5. Evidence minimization

Compose/plan context excludes API keys, full candles, raw ledgers, private configs, oversized payloads.

---

## 6. Engine authority

Model may explain; may not replace entry/stop/target/shares/risk/fingerprint/historical outcomes.  
Phase 6.4.1 freshness + symbol guards remain on every turn.

---

## 7. Broker & ledger

Agent cannot approve/submit/cancel/fill/reset/mutate risk/run shell — unchanged.

---

## 8. Failure honesty

Fallback provider string includes `fallback_deterministic` and answer markdown starts with **Deterministic fallback** banner when used. Never silently labeled as gpt-6-luna alone.
