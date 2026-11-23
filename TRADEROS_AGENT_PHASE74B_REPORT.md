# TraderOS Agent — Phase 7.4B Report

**Composite natural-language planning and beginner UX**  
**Date:** 2026-11-05  
**Provider left:** `TRADEROS_AGENT_LLM_PROVIDER=deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Paid OpenAI:** none  
**Next stage (not started):** Phase 7.4C QA (independent)

---

## 1. Root cause of composite routing gaps

Pre-7.4B intent routing used **first-matching keyword winners** (`plan_from_text`). A multi-domain ask such as “Analyze TSLA with news and risk” could resolve to a single playbook (often `research_summary` via bare `news` / `check`), silently dropping analysis or risk accounting.

Related gaps:

- Ticket / paper-broker NL often fell through to unsupported/ambiguous responds.
- Time Machine “latest results” vs “run a fresh simulation” were weakly distinguished.
- Alert create/reset could degrade to `alerts_list` instead of an explicit refuse.
- The trusted `market_research_workflow` path already handled scan→analyze→risk well; the gap was **cross-domain** composition, not that workflow itself.

---

## 2. Composite plan schema

Backend-owned Pydantic models in `apps/api/app/agent/composite.py`:

| Type | Role |
| --- | --- |
| `CompositeStep` | `step_id`, `intent`, `tool_or_playbook`, `symbol`, `data_mode`, `depends_on`, `status`, `evidence_refs`, `skip_reason`, `params`, `reuse` |
| `CompositeResearchPlan` | `plan_id`, `requested_tasks`, `symbols`, `data_mode`, `steps`, `max_operations` (≤5), `notes` |

**Statuses:** `PLANNED` · `COMPLETED` · `SKIPPED` · `CANNOT_VERIFY` · `FAILED`

A step is marked `COMPLETED` only after a trusted tool/playbook record succeeds (or an explicit reuse/satisfied_by rule). Dependency order is validated before `plan_to_actions`.

Returned on `AgentTurnResponse.composite_plan` for GUI inspection.

---

## 3. Changed files

| Path | Change |
| --- | --- |
| `apps/api/app/agent/composite.py` | **New** — detect tasks, build plan, actions, post-exec update, beginner header |
| `apps/api/app/agent/orchestrator.py` | Composite preempt (after memory / current-entry gate); header survives verifier; composite turns force unverified desk badge |
| `apps/api/app/agent/llm/hosted.py` | System instruction note: backend composite may preempt; no new unrestricted tools |
| `apps/api/tests/test_agent_phase74b.py` | **New** — 30 mandatory cases |
| `apps/web/src/components/agent/AgentCompositePlanCard.tsx` | **New** — beginner task-accounting card |
| `apps/web/src/components/agent/AgentMessageList.tsx` | Render composite card |
| `apps/web/src/lib/api/types.ts` | `composite_plan` on `AgentTurn` |
| `apps/web/src/lib/agent/prompts.ts` | Suggested prompts: TSLA+news+risk, TM latest, ticket explain |
| `TRADEROS_AGENT_PHASE74B_REPORT.md` | This report |

**Not modified:** Day Trader Skill algorithms, broker ledgers, trading strategies.

---

## 4. Actual orchestration flow

```
User message
  → ResearchMemory follow-up? (unchanged preempt)
  → Current-entry vs offline gate? (unchanged)
  → try_composite_plan()  # backend multi-task plan
       • detect_requested_tasks (all domains, not first-match)
       • build_composite_plan (deps, budgets, CANNOT_VERIFY gaps)
       • plan_to_actions → allowlisted playbooks/tools only
  → else provider.plan (deterministic / hosted)
  → execute actions in order (existing tool budget)
  → update_plan_after_execution
  → narrate_composite_header + tool narrations
  → AnswerVerifier (composite header re-applied if structured fallback)
  → composite_plan on response
```

**Preserved:** `market_research_workflow` for pure scan→analyze→risk (composite does **not** steal `workflow` or `workflow+risk` only).

---

## 5. Tool execution evidence

Measured via `tools_executed` + `composite_plan.steps` (not keyword matching in prose).

Examples (deterministic / offline fixture):

| Ask | Tools / playbooks | Plan accounting |
| --- | --- | --- |
| Analyze TSLA with news and risk | `stock_analysis`, `research_summary` | analyze · news · risk → COMPLETED |
| Scan… + relevant news | `market_research_workflow`, `research_summary` (or reuse + news) | workflow · news |
| Latest Time Machine | `timemachine_latest` | timemachine_latest |
| Simulated ticket (no change) | `account_ticket_explain` | ticket |
| Approve/submit order | `policy_refuse` | no broker write tools |

Classroom TSLA numbers remain engine-authoritative (entry `364.18`, stop `358.32`, target `370.04`, shares `8`, risk `46.88`, fingerprint `c38dc9bf3e621b26`).

---

## 6. No-silent-omission testing

`tests.test_agent_phase74b` (30 cases) asserts:

- Every requested intent appears in `composite_plan.steps`
- Markdown includes **Composite research plan** task table
- Gaps → `verified=False` / PARTIAL (no false desk VERIFIED for composite)
- Analyze+news+risk cannot resolve to news-only tools
- Alert mutate accounted as `SKIPPED` with reason while other tasks still run

---

## 7. Time Machine and ticket coverage

| NL | Mapping | Notes |
| --- | --- | --- |
| Explain latest TM / simulation results / limitations | `timemachine_latest` | Optional symbol; no automatic expensive rerun |
| Run / fresh Time Machine | `timemachine_run` | Explicit run language only |
| Explain ticket / stop-loss / simulated ticket status | `account_ticket_explain` | Read-only; approve/submit/cancel/fill blocked |
| Add/reset/delete alerts | `SKIPPED` + refuse respond | Not silent `alerts_list` |

---

## 8. ResearchMemory integration

- Composite runs **after** memory follow-ups and live-eligibility memory answers.
- Compatible workflow episodes → `reuse=True` / `SKIPPED` with report id (no automatic rescan unless rescan language).
- Explicit ticker overrides and pronoun ambiguity → `CANNOT_VERIFY` rather than inventing symbols.
- Scanner vs analysis thesis separation unchanged inside `market_research_workflow`.
- Cross-session isolation covered by test 29.

---

## 9. Browser testing

**Surface:** `http://127.0.0.1:3000/agent` (live GUI).  
**API:** deterministic, hosted=false (restarted for 7.4B code).

| Prompt | Result |
| --- | --- |
| Analyze TSLA… news and risk… simply | Composite card: analyze/news/risk COMPLETED; evidence drawer 2 tools · 5 evidence; classroom numbers; no false trade approval |
| Scan… up to three… + relevant news | workflow SKIPPED (reused report) + news COMPLETED; unavailable/reuse visible |
| Explain latest Time Machine results | timemachine_latest COMPLETED; simulation disclaimer |
| Explain simulated ticket without changing it | account_ticket_explain COMPLETED; read-only note |

Screenshots: `.traderos-dev/phase74b/screenshots/`.

No critical frontend console blockers observed during the E2E pass.

---

## 10. Numerical and safety checks

- Offline `stock_analysis` no longer passes `offline=True` (boolean); playbook resolves TSLA fixture path as before.
- Invented dollar guarantees rejected by verifier / tests.
- Forbidden brokerage → `policy_refuse` only.
- Composite turns force `verified=False` (research accounting, not desk VERIFIED).
- Historical vs current entry conflict still backend-gated.
- Engine tree hash / ledger bytes unchanged by Agent turns (tests assert production historical ledger bytes; Phase 7.4B tearDown).

---

## 11. Regression totals

| Suite | Result |
| --- | --- |
| Phase 7.4B (`test_agent_phase74b`) | **30 OK** |
| All Agent tests (`test_agent*.py`) | **212 OK** |
| Full API (`unittest discover -s tests`) | **394 OK** (skipped=1) |
| Day Trader Skill engine (`discover -s tests`) | **315 OK** |
| Frontend typecheck | **OK** |
| ESLint (`next lint`) | **OK** (pre-existing SymbolPicker a11y warning only) |
| Frontend helper tests | **OK** (incl. broker ledger race + agent helpers) |
| Production build | **OK** |
| Engine integrity / ledger | Pin + historical_simulation broker hash stable in Agent tests |

Provider env for this phase: **deterministic / hosted=false** (no paid calls).

---

## 12. Remaining limitations

1. **Hosted OpenAI composite selection** — mocked preempt tests only; **not** proven live gpt-6-luna composite planning.
2. Pure **workflow+risk** stays on `market_research_workflow` (by design) — no composite header on that path.
3. News after reused workflow may still bind a single symbol; richer multi-symbol news digests are **7.4C**.
4. Compare across symbols is accounted but often `SKIPPED` toward ResearchMemory follow-ups — not a full dual-analysis engine.
5. Offline classroom stock_analysis without an explicit offline path remains **TSLA-only** (honest `CANNOT_VERIFY` for other tickers).
6. Composite operation budget ≤5; excess steps `SKIPPED` with reason.

---

## 13. Readiness for independent Phase 7.4C QA

**Ready for 7.4C** (ResearchMemory for news/analyst/ticket digests) with the following acceptance posture:

- Composite planning is backend-authoritative and tested.
- No silent multi-task omission for the audited phrase matrix.
- Workflow memory path still green.
- Engine / brokerage write surface unchanged.

**Do not** start 7.4C automatically from this report; schedule independently.

---

*End of Phase 7.4B report.*
