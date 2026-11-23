# TraderOS Agent — Phase 7.4K Preflight (ZERO-COST)

**Date:** 2026-11-05  
**Status:** `PREFLIGHT_COMPLETE — AWAITING EXPLICIT USER APPROVAL`  
**OpenAI Responses calls this preflight:** **0**  
**Estimated spend:** **$0.00**

Earlier Phase 7.4I (or any prior) authorizations **do not** cover this test.

---

## 1. Preflight checklist (12 items)

| # | Check | Result |
| --- | --- | --- |
| 1 | BAC and JPM both present in trusted comparison evidence | **PASS** — session `sess_3aea2c4cd97044fc`, compare rows for both; report `news_cplan_ecfac3fe` / episode `ep_2947dc5c922d` |
| 2 | Missing news evidence represented accurately | **PASS** (architecture) — unavailable rows retained with reasons/`PARTIAL`; this fixture run had both verified |
| 3 | Assisted composition disabled by default | **PASS** — `assisted_composition_enabled() == False`; process env `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION=false` |
| 4 | Enable via explicit server-side config | **PASS** — `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION=true` plus hosted OpenAI flags |
| 5 | Enabled path can reach OpenAI for eligible explanation | **PASS (code path)** — when hosted OpenAI provider active, `request_kind=report_news_compare`, accounting present → `provider.compose_answer(...)` Responses API; memory preemption sets `provider_name=research_memory` but **provider object** remains OpenAI when configured |
| 6 | Structural verifier: symbols + factual claims | **PASS** — omits/substitutions/headlines/eligibility/risk flips/date drift rejected |
| 7 | Deterministic fallback on compose failure | **PASS** — `apply_assisted_composition` keeps backend markdown |
| 8 | Request / model-call limits preserved | **PASS** — `max_model_calls`, `max_tool_calls`, session budget still enforced in hosted provider |
| 9 | Composition usage accounting | **PASS after preflight hardening** — assisted path now copies `inference.usage` → `turn_usage` after compose |
| 10 | No secret/brokerage in model-visible digest | **PASS** — `to_jsonable()` exposes statuses/timestamps/missing_reason only; no broker/ledger/API keys/headlines/prices; `backend_markdown` not in JSON digest |
| 11 | Engine + ledger baseline hashes | **Recorded** — see §4 |
| 12 | Runtime provider/budget verifiable | **PASS** — `/api/agent/provider` = deterministic; process env shows `SESSION_BUDGET_USD=0.02`, hosted/assisted false |

Artifact: `.traderos-dev/phase74k/preflight_evidence.json`

---

## 2. Deterministic research evidence prepared

| Step | Result |
| --- | --- |
| Session | `sess_3aea2c4cd97044fc` · `offline_fixture` · clock `2026-10-19 10:15` |
| M1 | “Check news for BAC and JPM.” → `composite_planner` · 2× `research_summary` · cost **$0** |
| M2 | Explicit BAC/JPM compare → `research_memory` · both table rows · `COMPLETED` / `verified=true` · no news re-run · cost **$0** |
| Approved live NL | Maps to `report_news_compare` with symbols `['BAC','JPM']` (unit-checked, no network) |

**No synthetic evidence inserted. No paid calls.**

---

## 3. Session persistence blocker (important)

`SESSION_STORE` is **in-memory only**. Restarting the API for hosted mode **destroys** `sess_3aea2c4cd97044fc`.

Therefore the literal sequence “prepare on deterministic → restart hosted → reuse same session” is **not supported**.

**Authorized live plan (if approved):**

1. Start **one** hosted process with all required env vars (including **`TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02`** set explicitly on that process — not `.env` alone).
2. In that same process: recreate BAC/JPM news + confirm deterministic compare (**expected OpenAI calls: 0** via composite/memory preemption).
3. Submit **exactly one** approved explanation message (expected: **1** Responses composition call if gates allow).
4. Mandatory rollback to deterministic + assisted=false.

Setup turns under hosted config are **not** intended as paid exploratory calls; prior phases showed composite/memory preemption before `provider.plan`. If preemption fails and a planning call would fire, **stop** rather than burn budget on setup.

---

## 4. Integrity baselines (pre-live)

| Asset | Value |
| --- | --- |
| ENGINE_SHA commit | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` |
| Engine non-test `.py` tree SHA-256 | `8c4a3dbf40d642afad353f0688b1f137dd23fd344b79723cbad30d6fbeeff010` |
| Historical sim `broker.json` SHA-256 | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` |

---

## 5. Current runtime (safe / not live)

| Setting | Effective now |
| --- | --- |
| Provider | `deterministic` |
| Hosted | `false` |
| Assisted composition | `false` |
| Model env (unused) | `gpt-6-luna` |
| Session budget env | `0.02` (already on process; will re-verify on any live boot) |
| API key present | `OPENAI_API_KEY` set (not printed) |
| `/api/health` | OK |

---

## 6. Proposed single paid scenario (NOT executed)

**Message (exactly one):**  
`Explain the differences between the BAC and JPM news findings in simple, natural language. Include both stocks and explain what information is missing.`

**Env for live window only:**

```text
TRADEROS_AGENT_LLM_PROVIDER=openai
TRADEROS_AGENT_LLM_ENABLE_HOSTED=true
TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION=true
TRADEROS_AGENT_LLM_MODEL=gpt-6-luna
TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02
```

**Constraints:** no brokerage writes; no ledger mods; no extra paid retries/exploration; mandatory deterministic rollback afterward.

**Possible verdicts after live:** `LIVE_ASSISTED_COMPOSITION_PASS` · `MODEL_DRAFT_REJECTED_SAFE_FALLBACK` · `BACKEND_ONLY_PASS` · `BLOCKED`

---

## 7. Authorization gate — STOPPED

Preflight is complete at **zero cost**.

**No hosted enablement. No assisted enablement. No OpenAI Responses requests.**

Reply in this Cursor conversation with **explicit Phase 7.4K approval** for the single paid scenario above to proceed. Without that approval, Phase 7.4K remains stopped at preflight.
