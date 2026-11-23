# TraderOS Agent — Phase 7.4N Report

**Final verdict: `PASS`**  
**Date:** 2026-11-05  
**OpenAI Responses calls:** **0** (mocks / deterministic only)  
**Paid spend:** **$0.00**  

---

## 1. Root cause of the second paid call (Phase 7.4M)

| Layer | Finding |
| --- | --- |
| Assisted composition | Arm was correctly consumed after the authorized explanation (`remaining=0`). |
| Failure mode | The follow-up disarm-ack message (“Acknowledge disarm only.”) did **not** match ResearchMemory / composite paths, so the orchestrator fell through to **`provider.plan()`**. |
| Permission confusion | **Assisted-composition authorization ≠ general hosted planning authorization.** Consuming the arm closed composition only; hosted OpenAI planning remained available while `ENABLE_HOSTED=true`. |
| Budget | Session spend stayed under `$0.02`, so the monetary guard did **not** stop the unauthorized call. |

Conclusion: call-count authorization must cover **all** billable Responses paths in the assisted restricted window, not only `compose_answer`.

---

## 2. Authorization scope design

### Process flags (distinct permissions)

| Flag | Role |
| --- | --- |
| `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION` | Master switch for assisted composition ops window |
| `TRADEROS_AGENT_LLM_ALLOW_SESSION_ARM` + `ASSISTED_ARM_SECRET` | Server-authorized per-session arm (header required) |
| `TRADEROS_AGENT_LLM_ALLOW_HOSTED_PLANNING` | Explicit opt-in for **general** hosted `plan()` |
| Session budget USD | Separate defense — **not** a substitute for call-count auth |

### Restricted mode (7.4N)

When assisted composition is **enabled** and `ALLOW_HOSTED_PLANNING` is **not** set:

1. General hosted `plan()` is **denied** (orchestrator uses deterministic planner; `HostedOpenAIProvider.plan` also raises `hosted_planning_not_authorized`).
2. The only billable Responses path is **armed** assisted `compose_answer`.
3. Authorization is **consumed atomically before** Responses dispatch (`try_consume_assisted_composition_authorization` under a lock).
4. Compose uses `rate_limit_retries=0` so timeouts cannot multiply calls.
5. Re-arm after consume → `assisted_arm_already_consumed`; concurrent arms → at most one slot.
6. Untrusted prompt text / body flag alone cannot create authorization (secret + flags unchanged).

Observable: `/api/agent/provider` → `assisted_composition.hosted_planning_allowed`.

---

## 3. Exact call-count guarantees (mocked HTTP)

| # | Scenario | Result |
| --- | --- | --- |
| 1 | Research prep | 0 compose / 0 plan |
| 2 | Unarmed compare | 0 / 0 |
| 3 | One authorized explanation | **exactly 1** compose |
| 4 | Post-success disarm ack | **0** additional (74M regression) |
| 5 | Ordinary follow-up after consume | 0 additional |
| 6 | Concurrent duplicate arms | ≤ 1 compose |
| 7 | Timeout / no retry | 1 attempt; re-arm rejected |
| 8 | Wrong-session isolation | other session unarmed |
| 9 | Replayed arm | `assisted_arm_already_consumed` |
| 10 | Missing/wrong secret | rejected |
| 11 | General hosted planner bypass | blocked (`HOSTED_PLANNING_BLOCKED`) |
| 12 | Session budget exhaustion | `session_budget_exceeded` on real hosted compose |
| 13 | Bad model draft | structural reject → backend fallback |
| 14 | Broker mutation | refused without model call |
| 15 | Rollback env | all paid paths disabled |
| 16 | Usage attribution | `composition_model_calls=1`, attempts=1, arm cleared |

Suite: `tests/test_agent_phase74n.py` — **16/16 OK**.

---

## 4. Concurrent / replay / timeout

- **Concurrent:** lock around consume; 4 parallel armed explains → ≤ 1 compose.
- **Replay:** second `arm_assisted_composition=true` after consume → arm rejected (no compose).
- **Timeout:** compose exception after consume; window stays closed; no retry Responses.

---

## 5. Browser observations (`/agent`, deterministic)

Session `sess_00dd1521e3904bb0` · Offline classroom:

| Step | UI / evidence |
| --- | --- |
| Check news BAC+JPM | Composite plan COMPLETED both symbols; Technical details: `calls=0 composition=0 (no paid model authorization this turn)` |
| Compare | BAC+JPM `VERIFIED_EVIDENCE`; ResearchMemory; no news re-run |
| Explain simply | Same report reused; `calls=0 composition=0 (no paid model authorization this turn)` |

No unrequested paid-model activity. Status does **not** claim an additional authorized model call.

Artifacts: `.traderos-dev/phase74n/browser_session_meta.json`, `browser_api_transcript.json`.

---

## 6. Regression counts

| Suite | Result |
| --- | --- |
| Phase 7.4N + 7.4L + 7.4J | **59 OK** |
| Full Agent (`test_agent*.py`) | **349 OK** |
| Full API (`test_*.py`) | **531 OK** (1 skipped) |
| Day Trader Skill | **315 OK** |
| Web `tsc --noEmit` | **pass** |
| Web `npm run lint` | **pass** (existing SymbolPicker a11y warning only) |
| Web helpers | **pass** |
| Web build | **pass** |

Minor test isolation hardening: Phase 7.1 / 7.1C setUp clears assisted env so leaked shell flags cannot force planning-block during general hosted mocks.

---

## 7. Engine / ledger integrity

| Asset | Value |
| --- | --- |
| Engine tree SHA-256 | `6bac4da85dde17a6a3e40bb7b23b856ab37240a1ba26caf7f4737c2f55b2116a` |
| Historical sim `broker.json` | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` |
| `/api/health` `engine_sha` | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` |

No broker writes. No original algorithm changes. No ledger modifications. No GitHub push.

---

## 8. Remaining risks

1. **`ALLOW_HOSTED_PLANNING=true` re-opens general paid planning** while assisted is also enabled — ops must treat that as a separate approval.
2. Application session budget remains an estimate, not a provider hard cap.
3. In-memory sessions still die on API restart.
4. Multi-user session ownership is still localhost capability (`session_id` + ops secret).
5. Disarm remains a body flag on `/message`; safe now because planning is blocked in restricted mode, but a dedicated zero-inference disarm endpoint would be cleaner.

---

## 9. Runtime left state

| Setting | Value |
| --- | --- |
| Provider | `deterministic` |
| Hosted | `false` |
| Assisted | `false` |
| Session arm | `false` |
| `hosted_planning_allowed` | `true` (assisted off → planning gate inactive) |
| Keepalive | `127.0.0.1:8000` healthy |

---

## 10. Readiness for ordinary local UX testing

**Ready** for ordinary local deterministic / classroom UX testing.

Any future paid assisted explanation still requires **new explicit approval**, process flags, arm secret, and the one-call envelope above.

---

## Stop

Phase 7.4N complete. No next phase started. No paid OpenAI requests. No GitHub push.
