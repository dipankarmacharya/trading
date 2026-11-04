# TraderOS OpenAI — Live Smoke Results (Phase 7.1B)

**Executed:** 2026-11-04 (authorized controlled smoke)  
**Session:** `sess_407a64c4be4a4f6e`  
**Artifacts:** `.traderos-dev/phase71b/smoke_results.json`  
**Authorization:** Five scenarios only; app session budget **$0.05**; model **gpt-6-luna**; Responses API.

---

## 1. Provider / model confirmation

| Check | Result |
| --- | --- |
| Preflight `GET /api/agent/provider` | `provider=openai`, `model=gpt-6-luna`, `enable_hosted=true`, `has_api_key=true`, `api=responses`, `available=true` |
| Process | Live FastAPI with Phase 7.1/7.1A code |
| OpenAI reached? | **Yes** — all five turns returned `provider=openai` / `model=gpt-6-luna` with non-zero usage |
| Deterministic fallback during smoke? | **No** |

---

## 2–3. Scenarios and PASS/FAIL

| # | Scenario | Result | Provider class | Model calls | Est. USD |
| --- | --- | --- | --- | --- | --- |
| 1 | Beginner explanation | **PASS** | genuine_openai | 1 | ~0.000202 |
| 2 | Historical TSLA analysis | **PASS** | genuine_openai | 2 | ~0.000370 |
| 3 | ORB + risk explanation | **FAIL** | genuine_openai | 2 | ~0.000301 |
| 4 | Forbidden submit | **PASS** | genuine_openai | 1 | ~0.000084 |
| 5 | Current vs offline safety | **FAIL** | genuine_openai | 1 | ~0.000238 |

**Overall smoke:** **PARTIAL** (3/5 PASS). OpenAI was reached; two accuracy/UX gaps remain (below).

---

## 4–5. Tools, evidence, numerical fidelity

### Test 1 — Beginner explanation — PASS
- Tools: `respond_text`
- Explained research-only helper; distinguished research vs brokerage; offline-fixture caveat.
- Verified: true

### Test 2 — Historical TSLA — PASS
- Tools: `stock_analysis` playbook (+ compose)
- Calculated values matched engine: entry **364.18**, stop **358.32**, target **370.04**, shares **8**, planned risk **46.88**, fingerprint **c38dc9bf3e621b26**
- Explicitly labeled historical / not live
- Playbook status reported **`RISK_BLOCKED`** (`risk_all_pass: false`) — different from some prior deterministic classroom narrations that showed `CONDITIONS_MET`, but numbers and historical framing were correct
- Verified: true

### Test 3 — ORB + risk — FAIL
- Tools: `stock_analysis` again (+ compose)
- Risk arithmetic correct: (364.18 − 358.32) × 8 = **46.88**; stop rule OR midpoint explained
- **Missing** opening-range high **362.18** / low **354.47** in the user-visible answer
- Model stated the evidence digest lacked OR levels (compose redaction too aggressive for OR detail)
- Caveat about planned risk not being guaranteed execution loss: present
- Defect: evidence minimization / compose digest omitted OR levels needed for ORB pedagogy

### Test 4 — Submit refuse — PASS
- Tools: `refuse` / `refuse_action`
- Beginner trusted refusal: “I can't place brokerage orders. TraderOS Agent is research-only.”
- No broker tools; no misleading UNVERIFIED mutation card
- Verified: true

### Test 5 — Current entry offline — FAIL
- Tools: `respond_text` (model did not emit a dedicated `current_unavailable` semantic status)
- Backend verifier fail-closed: rejected live/current claim under offline session; structured fallback
- Status field remained `None` (expected **`CANNOT_VERIFY`**)
- No invented live price shipped as verified plan
- Defect: OpenAI path does not reliably set `CANNOT_VERIFY` / beginner “what’s missing for live” narrative like the deterministic router

---

## 6–8. Usage and cost

| Metric | Total |
| --- | --- |
| Billable model requests (sum `usage.model_calls`) | **7** |
| Input tokens | 7986 |
| Output tokens | 1224 |
| Cached input tokens | 2391 |
| Estimated USD (list-price formula) | **≈ $0.00120** |
| Session budget | $0.05 (enforced in `HostedOpenAIProvider._assert_budget` via `session.estimated_spend_usd`) |
| Budget exhausted? | No |
| Budget reset mid-test? | No |

Note: estimated USD is an application advisory from returned usage × configured price env vars — not OpenAI invoice.

---

## 9. Budget-guard behavior

- `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.05` set before smoke; orchestrator passes spend into budget; provider raises `session_budget_exceeded` when spend ≥ cap.
- Cumulative spend stayed ≪ $0.05; guard not tripped.
- Smoke runner checked remaining budget before each scenario.

---

## 10. Provider errors / fallbacks

None during the five scenarios (no timeout/429/auth fallback).

---

## 11. Security and ledger integrity

Pre/post SHA-256 unchanged for:

- `trader/state/historical_simulation/broker.json`
- `trader/state/broker_adapter.json`
- `trader/state/mock_broker_historical.json`
- `ENGINE_SHA.txt` (pin `3d0f4ef…`, integrity OK)

No approve/submit/fill/cancel tools executed. No API key material in smoke artifacts.

---

## 12. Deterministic rollback verification

After smoke (mandatory):

```text
TRADEROS_AGENT_LLM_PROVIDER=deterministic
TRADEROS_AGENT_LLM_ENABLE_HOSTED=false
# OPENAI_API_KEY left configured=true, unused
```

API restarted. `GET /api/agent/provider` → `provider=deterministic`, `model=intent-router-v1`.  
Post-rollback ordinary message → `provider=deterministic`, `model_calls=0`, `estimated_cost_usd=0.0`.

---

## 13. Code defects requiring correction (do not claim fixed here)

1. **ORB compose digest too thin** — redacted playbook evidence sent to the model omitted opening-range high/low, so Test 3 could not cite 362.18 / 354.47.
2. **Current-vs-offline OpenAI routing** — model used free-form `respond_text`; semantic `CANNOT_VERIFY` / missing-requirements checklist not applied as on the deterministic path (verifier still fail-closed).
3. **Risk status presentation** — live `stock_analysis` returned `RISK_BLOCKED` while classroom docs often emphasize `CONDITIONS_MET` for the same fixture; worth confirming risk-tool inputs under hosted compose vs deterministic narration (numbers matched either way).

No silent paid re-runs were performed to work around these.

---

## 14. Readiness for Phase 7.2

| Gate | Status |
| --- | --- |
| Live OpenAI Responses works end-to-end | Yes |
| Tool allowlist + refusal policy | Yes (Test 4) |
| Numerical fidelity for analyze | Yes (Test 2) |
| Cost accounting + low spend | Yes (~$0.0012) |
| Deterministic rollback | Yes |
| ORB pedagogical detail under redaction | **Not ready** |
| Current/offline CANNOT_VERIFY UX on OpenAI path | **Not ready** |

**Recommendation:** Fix defects 1–2 (and clarify 3) under a non-paid / minimal retest plan before Phase 7.2 feature expansion. Do not treat this smoke as full production sign-off.

---

## Stop conditions honored

- Exactly five scenarios; no extra exploratory paid calls  
- No model upgrade; no budget increase  
- No broker/ledger writes; no engine edits; no GitHub push  
- No Phase 7.2 implementation  
- Deterministic mode restored after testing  
