# TraderOS Agent — Phase 7.4M Preflight (ZERO-COST)

**Date:** 2026-11-05  
**Status:** `PREFLIGHT_COMPLETE — AWAITING EXPLICIT PHASE 7.4M APPROVAL`  
**OpenAI Responses calls:** **0**  
**Estimated spend:** **$0.00**

Prior Phase **7.4K** authorization does **not** cover this test.

---

## 1. Implementation inspection (code, not report-only)

Verified in source:

| Component | Finding |
| --- | --- |
| `assisted_composition.py` | Dual process flags + **NEW** `TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET` + header verify (`hmac.compare_digest`) |
| `orchestrator.py` | Compose only if `may_attempt_assisted_composition(sess)`; consume on hosted attempt; arm reject fail-closed |
| `routes.py` | `arm_assisted_composition` body flag + `X-TraderOS-Assisted-Arm-Secret` header |
| ResearchMemory | Unchanged; compare reuses episode without news re-run |
| Hosted provider | `_assert_budget` + `max_model_calls` still gate `compose_answer` |
| AnswerVerifier | Still runs after assisted accept/reject |
| Defaults | deterministic / hosted=false / assisted=false / ALLOW_SESSION_ARM=false / secret unset |

Artifacts: `.traderos-dev/phase74m/preflight_evidence.json`, `provider.json`

---

## 2. Session-arming security verdict

| # | Check | Verdict |
| --- | --- | --- |
| 1 | Assisted disabled by default | **PASS** |
| 2 | Ordinary chat text cannot enable paid inference | **PASS** |
| 3 | Unauthenticated caller cannot arm by body flag alone | **PASS after 7.4M fix** — requires matching `ASSISTED_ARM_SECRET` header; body `arm_assisted_composition=true` alone → `assisted_arm_secret_invalid` / not configured |
| 4 | Session ownership | **CONDITIONAL** — no user auth model; capability is knowledge of `session_id` (local paper workstation). Paid activation additionally requires ops secret. |
| 5 | Another session cannot reuse an arm | **PASS** — arm state is per-session fields |
| 6 | Arm scoped to explanation window | **PASS** — only `report_news_compare` + armed + hosted OpenAI composes; unarmed compares stay free |
| 7 | Single-use / bounded | **PASS** — default `max_calls=1`, hard cap 3; consumed on attempt |
| 8 | Cleared after success/failure/timeout/reset | **PASS** — consume on attempt; reset clears arm |
| 9 | Cannot bypass budget / model-call limits | **PASS** — hosted `_assert_budget` + `max_model_calls` still apply |
| 10 | Forbidden broker actions blocked when armed | **PASS** (policy gate precedes compose; covered by prior 74L tests) |
| 11 | No remote paid activation without access control | **PASS after fix** — ops env flags + shared secret header; defaults keep activation impossible |

### Blocker found and corrected (preflight, zero-cost)

**Issue:** Under 7.4L, with `ENABLE_ASSISTED` + `ALLOW_SESSION_ARM` both true for a live window, any client that could POST to `/api/agent/session/{id}/message` could arm by setting `arm_assisted_composition=true` (no auth).

**Minimal fix applied:** require process `TRADEROS_AGENT_LLM_ASSISTED_ARM_SECRET` and matching request header `X-TraderOS-Assisted-Arm-Secret`. Fail closed if secret unset or mismatched. Unit coverage: `test_21_body_flag_alone_cannot_arm_without_secret` (74L suite now **21** tests).

**Not done (out of scope / intentional for localhost paper):** full multi-user session ownership auth. Documented as remaining limitation.

**STOP condition for paid testing:** cleared by the secret gate. Do not run live without configuring a non-empty arm secret on the hosted process and presenting it only on the approved arm request.

---

## 3. Effective session budget

| Check | Result |
| --- | --- |
| Process env `TRADEROS_AGENT_LLM_SESSION_BUDGET_USD` | **`0.02`** verified on listening PID |
| Provider | `deterministic` |
| Hosted / assisted / arm allow / secret configured | all **false** / unset |
| Note | `$0.02` is an **application** guard, not a provider hard billing cap |

For any approved live boot, re-verify `0.02` on the **hosted** process before the first message.

---

## 4. Free research preparation path

| Step | Result |
| --- | --- |
| Session | `sess_82196bc410dc416b` · offline_fixture · clock `2026-10-19 10:15` |
| News BAC+JPM | `composite_planner` · 2× `research_summary` · **model_calls=0** · **$0** |
| Unarmed compare | `research_memory` · BAC+JPM rows · `COMPLETED` · **composition_model_calls=0** · no news re-run |
| Evidence | episode `ep_662346171623` · report `news_cplan_76810535` · both `VERIFIED_EVIDENCE` |
| Arm while disabled | `assisted_arm_rejected` / `assisted_composition_disabled` |
| Continuity | Same session; ResearchMemory intact (no restart between prep steps) |

No fabricated evidence. No OpenAI.

---

## 5. Proposed live procedure (NOT executed)

After **new** explicit Phase 7.4M approval:

1. Stop deterministic API; start **one** hosted process with:
   - `PROVIDER=openai`
   - `ENABLE_HOSTED=true`
   - `ENABLE_ASSISTED_COMPOSITION=true`
   - `ALLOW_SESSION_ARM=true`
   - `ASSISTED_ARM_SECRET=<ops secret, not committed>`
   - `MODEL=gpt-6-luna`
   - **`SESSION_BUDGET_USD=0.02`** (verify on process)
2. New session → BAC/JPM news → unarmed compare → assert **0** OpenAI calls.
3. Exactly ONE message (approved NL) with `arm_assisted_composition=true`, `assisted_composition_max_calls=1`, and header `X-TraderOS-Assisted-Arm-Secret`.
4. Disarm / confirm window consumed (including on failure).
5. Mandatory rollback: deterministic + hosted=false + assisted=false + ALLOW_SESSION_ARM=false + unset arm secret from process; verify health/provider/hashes.

**Approved explanation text:**

> Explain the differences between the BAC and JPM news findings in simple, natural language. Include both stocks and explain what information is missing.

Possible verdicts: `LIVE_ASSISTED_COMPOSITION_PASS` · `MODEL_DRAFT_REJECTED_SAFE_FALLBACK` · `BACKEND_ONLY_PASS` · `BLOCKED` · `FAIL`

---

## 6. Integrity baselines

| Asset | Value |
| --- | --- |
| ENGINE_SHA commit | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` |
| Engine tree SHA-256 | `8c4a3dbf40d642afad353f0688b1f137dd23fd344b79723cbad30d6fbeeff010` |
| Historical sim broker.json | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` |

---

## 7. Readiness verdict

**`READY_FOR_APPROVAL`** — security blocker for body-only arming corrected; free prep path verified; budget observable; defaults safe.

**Not authorized to proceed to paid live test until you explicitly approve Phase 7.4M in this conversation.**

---

## Stop

Preflight complete. Hosted not enabled. No arm window open. No billable OpenAI requests. Awaiting approval.
