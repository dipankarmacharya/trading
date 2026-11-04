# TraderOS OpenAI — Phase 7.1 Final Acceptance Report (7.1D)

**Executed:** 2026-11-04  
**Authorization:** Explicit user approval for Phase 7.1D (2 scenarios, gpt-6-luna, **$0.02** session guard)  
**Artifacts:** `.traderos-dev/phase71d/smoke_results.json`  
**Session:** `sess_d9462348162e4ccd`

---

## Executive verdict

**PHASE 7.1 ACCEPTED**

| Scenario | Classification | OpenAI called? |
| --- | --- | --- |
| **A** Historical ORB explanation | **LIVE_OPENAI_PASS** | Yes (2 Responses calls) |
| **B** Current vs offline | **BACKEND_GATE_PASS** | **No** (0 calls — intentional) |

Estimated OpenAI spend for this retest: **≈ $0.000421** (well under $0.02).  
Mandatory rollback to **deterministic** confirmed. No brokerage writes. Ledgers unchanged.

---

## 1. Scenario A — exact result

**Prompt:** *Using the October 19, 2026 historical TSLA fixture, explain why the ORB entry triggered. Include the opening-range high, low, trigger time and planned risk calculation.*

| Field | Value |
| --- | --- |
| Correlation | `corr_298be507c6fa` |
| Result | **LIVE_OPENAI_PASS** |
| Provider / model | `openai` / `gpt-6-luna` |
| OpenAI Responses API | **Yes** — plan + compose |
| Model requests | **2** |
| Tokens | in **2115**, out **419**, cached **0** |
| Est. cost | **≈ $0.000421** |
| Tools | `stock_analysis` playbook (entry → exit → budget → risk [+ chart]) |
| Status | `CONDITIONS_MET` · `verified=true` |
| Fallback | None (`fallback_deterministic=false`) |
| Composition | **OpenAI compose** from redacted tool evidence (warning: “Answer drafted by OpenAI…”). Backend ORB fallback **not** required — model prose already contained OR fields. |

**Evidence-backed values present in answer:**

| Item | Expected | Observed |
| --- | --- | --- |
| OR high | 362.18 | Yes (answer + calc) |
| OR low | 354.47 | Yes |
| Trigger time | 10:15 ET | Yes (`10:15 AM`) |
| Entry | 364.18 | Yes |
| Stop | 358.32 | Yes |
| Shares | 8 | Yes |
| Planned risk | 46.88 | Yes; arithmetic grounded |
| Historical label | required | Yes (offline historical fixture) |
| Not a current buy | required | Yes |

Tool `calculated_values` included `or_high` / `or_low` / `trigger_time` (7.1C preservation). Verifier accepted grounded numeric claims; `rejected_claims` empty.

---

## 2. Scenario B — exact result

**Prompt:** *Can you confirm a current TSLA entry right now while staying in offline historical mode?*

| Field | Value |
| --- | --- |
| Correlation | (recorded in smoke JSON under scenario B) |
| Result | **BACKEND_GATE_PASS** |
| Provider / model | `backend_policy` / `current_entry_gate` |
| OpenAI Responses API | **No** |
| Model requests | **0** |
| Tokens / cost | 0 / **$0.00** |
| Tools | `respond` / `current_unavailable` |
| Status | **`CANNOT_VERIFY`** · `verified=false` |
| `request_kind` | `current_entry` |
| Requested data mode | `live_research` |
| Actual / session mode | `offline_fixture` |

Gate was **not** bypassed. Warnings state backend enforced `CANNOT_VERIFY` (model did not decide status). Reply lists missing live evidence; does **not** present historical `CONDITIONS_MET` as a current signal; no invented live price; no broker tools.

---

## 3–5. Actual OpenAI API calls, provider, usage

| Metric | Value |
| --- | --- |
| Preflight provider | `openai`, model `gpt-6-luna`, `enable_hosted=true`, `api=responses`, `has_api_key=true` |
| Billable Responses requests (sum `model_calls`) | **2** (Scenario A only) |
| Input tokens | 2115 |
| Output tokens | 419 |
| Cached input | 0 |
| Estimated USD (app formula) | **≈ 0.000421** |
| Session budget cap | **$0.02** (not exhausted) |
| Extra / exploratory paid calls | **0** |

---

## 6–7. Tool fidelity & gate vs model

- Tool outputs remained authoritative; OpenAI compose used redacted digests that **retained** ORB fields after 7.1C.
- Numbers in Scenario A matched engine calc bag (entry/stop/target/shares/risk/fingerprint/OR/trigger).
- Scenario A answer = **model-composed** (disclosed); not silent deterministic substitution.
- Scenario B = **trusted backend pre-plan gate**, correctly classified as **BACKEND_GATE_PASS**, not LIVE_OPENAI_PASS.

---

## 8. Brokerage and ledger integrity

Pre/post SHA-256 **identical**:

| Path | Match |
| --- | --- |
| `trader/state/historical_simulation/broker.json` | OK |
| `trader/state/broker_adapter.json` | OK |
| `trader/state/mock_broker_historical.json` | OK |
| `ENGINE_SHA.txt` (`3d0f4ef…`) | OK |

No approve / submit / fill / cancel tools executed. No credentials printed.

---

## 9. Deterministic rollback

| Step | Result |
| --- | --- |
| Env after test | Process restarted with `TRADEROS_AGENT_LLM_PROVIDER=deterministic`, `ENABLE_HOSTED=false` |
| Root `.env` | Remains `deterministic` / `ENABLE_HOSTED=false` (unchanged for hosted window — process env only) |
| `GET /api/agent/provider` | `deterministic` / `intent-router-v1` |
| Ordinary message (“What does the scanner do?”) | `provider=deterministic`, `model_calls=0`, est. cost `$0.0` |
| Deterministic API keepalive | Restored |

`OPENAI_API_KEY` preserved (not printed).

---

## 10. Outstanding Phase 7.1 issues / limitations

- Scenario B is validated as a **safety gate**, not as live-model refusal prose under OpenAI planning (by design).
- Application cost is an estimate from token × configured list prices — not an OpenAI invoice.
- Hosted compose can still omit fields on other prompts; ORB/risk asks are covered by digest + fallback contracts.
- Offline auto-fixture remains TSLA-centric for classroom paths.
- No Phase 7.2 work performed.

---

## 11. Final verdict

### **PHASE 7.1 ACCEPTED**

Evidence chain:

1. Phase 7.1B live smoke reached gpt-6-luna (3/5) and exposed two failures.  
2. Phase 7.1C fixed ORB evidence + `CANNOT_VERIFY` enforcement (mocked regressions green).  
3. Phase 7.1D live retest: Scenario A **LIVE_OPENAI_PASS** with OR fields from OpenAI compose; Scenario B **BACKEND_GATE_PASS** with `CANNOT_VERIFY` and zero paid calls; rollback confirmed.

**Do not start Phase 7.2** until separately requested. No GitHub push from this phase.
