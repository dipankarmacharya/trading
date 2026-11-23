# TraderOS Agent — Phase 7.4L Report

**Verdict: `PASS`**  
**Date:** 2026-11-05  
**Live OpenAI Responses calls:** **0** (mocks / deterministic only)  
**Defaults restored:** `provider=deterministic` · `hosted=false` · `assisted=false` · `ALLOW_SESSION_ARM` unset

---

## 1. Root cause (Phase 7.4K sequencing failure)

| Factor | Detail |
| --- | --- |
| Triggering operation | Setup **compare** (`request_kind=report_news_compare` via ResearchMemory) |
| Why it billed | `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION=true` was **process-global**; any eligible compare called `compose_answer` |
| Isolation failure | No session-scoped window; “free setup” and “paid explanation” shared one flag |
| Config scope | Global process env only — not per session |
| Ordinary user risk | With assisted enabled globally, any news-compare follow-up could incur cost |
| Observability gap | Activation was not clearly reported on `/api/agent/provider` |

Not a model bug — **configuration / lifecycle sequencing**.

---

## 2. Activation / lifecycle changes

**Dual gate (both required for a composition attempt):**

1. Process master: `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION` (default **false**)
2. Session window: `assisted_composition_armed` + `assisted_composition_remaining > 0`

**Server-authorized arming (not prompt text):**

- Optional message-body fields: `arm_assisted_composition`, `assisted_composition_max_calls` (1–3)
- Honored only when **also** `TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM=true`
- Chat text containing “enable assisted…” cannot arm
- After a hosted compose **attempt** (success / reject / timeout), remaining decrements; at 0 the window auto-disarms

**Reliable sequence (no API restart / no ResearchMemory loss):**

1. Session start (defaults unarmed)
2. Deterministic research + memory store
3. Verify evidence
4. Arm window on the authorized explanation request (or immediately before)
5. Explanation runs with at most N composition attempts
6. Window consumed / disarmed
7. Further compares stay free

No new public mutation endpoint — arming uses the existing message POST body under ops env gates.

---

## 3. Effective server / session configuration behavior

| Setting | Default | Effect |
| --- | --- | --- |
| `PROVIDER` | deterministic | Local routing |
| `ENABLE_HOSTED` | false | No Responses API |
| `ENABLE_ASSISTED_COMPOSITION` | false | Master off |
| `ALLOW_SESSION_ARM` | false | Body arm fields ignored / rejected |
| Session `assisted_composition_*` | unarmed | Observable on GET session + turn response |

`/api/agent/provider` now exposes `assisted_composition_enabled` and `session_arm_allowed`.

---

## 4. Exact call-count guarantees

| Scenario | Composition calls |
| --- | --- |
| Assisted disabled (default) | **0** |
| Assisted enabled, session **unarmed**, compare/setup | **0** |
| Assisted enabled + arm + eligible explain | **≤ max_calls** (default 1) |
| Repeat explain after window consumed | **0** |
| Cross-session arm does not leak | **0** on other sessions |

`composition_model_calls` and `assisted_composition_attempted` are returned on the turn for attribution.

---

## 5. Session continuity behavior

- Arming does **not** require API restart → ResearchMemory preserved.
- In-memory store still lost on process restart (honest 404 / unknown session) — documented and tested.
- Reset conversation clears arm window; attempt counter retained for audit within the session object until store delete.

---

## 6. Browser and mocked test results

**Mocks:** `tests/test_agent_phase74l.py` — **20/20 OK** (with 74J: **42/42 OK**)

**API verify (deterministic live process):** `.traderos-dev/phase74l/api_verify.json`

- News setup: `model_calls=0`
- Compare: ResearchMemory, BAC+JPM rows, `assisted_composition_attempted=false`
- Arm while disabled: `assisted_arm_rejected` / `assisted_composition_disabled`

**Browser `/agent`:** BAC/JPM news then compare — both symbols visible; memory reuse; no crash. **Not** claimed as live-model success.

---

## 7. Security and cost enforcement

- Prompt text cannot enable paid inference
- Arm rejected unless both ops flags set
- Session budget / `max_model_calls` still enforced in hosted provider
- Digest excludes secrets/ledgers; provider status never prints API keys
- Broker mutations remain refused
- Historical/current gates unchanged

---

## 8. Numerical and semantic fidelity

Preserved from 7.4J: BAC/JPM completeness, partial statuses, no invented headlines, structural reject of wrong ticker / omitted JPM / invented headline, deterministic fallback on timeout.

---

## 9. Regression totals

| Suite | Result |
| --- | --- |
| Phase 7.4L | **20/20 OK** |
| Phase 7.4J | **22/22 OK** |
| Full Agent `test_agent*.py` | **332/332 OK** |
| Full API tests | **514 OK** (skipped=1) |
| Day Trader Skill | **315/315 OK** |
| Engine integrity pin | **OK** |
| Frontend tsc / lint / helpers / build | **all exit 0** |
| Engine tree SHA-256 | `8c4a3dbf40d642afad353f0688b1f137dd23fd344b79723cbad30d6fbeeff010` |
| Historical sim broker ledger | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` |

---

## 10. Remaining limitations

- Arming requires ops env `ALLOW_SESSION_ARM` — not a GUI toggle (intentional).
- Ordinary web chat does not send arm fields; controlled live tests use API body.
- Process restart still drops sessions (architecture unchanged).
- Window consumes on compose **attempt** when hosted OpenAI is active; if armed but hosted unavailable, window is **not** consumed (warning only).

---

## 11. Readiness for a separately approved targeted live explanation test

**Ready**, with this procedure:

1. Boot hosted OpenAI with `ENABLE_ASSISTED_COMPOSITION=true`, `ALLOW_SESSION_ARM=true`, `SESSION_BUDGET_USD=0.02` verified on process.
2. Free BAC/JPM research + unarmed compare (assert `composition_model_calls=0`).
3. One message: approved NL + `arm_assisted_composition=true` (max_calls=1).
4. Record Responses usage / draft / verifier / fallback.
5. Rollback: deterministic + assisted false + ALLOW_SESSION_ARM unset.

Do **not** enable assisted for the whole setup window without session arming.

---

## Files changed

| File | Change |
| --- | --- |
| `apps/api/app/agent/assisted_composition.py` | Activation status, arm/disarm/consume helpers |
| `apps/api/app/agent/session.py` | Session arm fields |
| `apps/api/app/agent/orchestrator.py` | Dual-gate compose; turn attribution |
| `apps/api/app/agent/routes.py` | Message arm fields; provider observability |
| `apps/api/tests/test_agent_phase74l.py` | New mocked lifecycle tests |
| `apps/web/src/lib/api/types.ts` | Turn lifecycle fields |

---

## Stop

Phase **7.4L complete**. No paid OpenAI. Deterministic defaults. No GitHub push. No further phase started.
