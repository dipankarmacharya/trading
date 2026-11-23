# TraderOS Agent — Phase 7.4D Report

**Symbol binding and composite evidence integrity**  
**Date:** 2026-11-05  
**Paid OpenAI:** none (`TRADEROS_AGENT_LLM_PROVIDER=deterministic`, `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`)  
**Artifacts:** `.traderos-dev/phase74d/` (API transcript + screenshots)

---

## 1. Root causes (Phase 7.4C findings A–D)

| ID | Finding | Root cause (pre-fix) |
| --- | --- | --- |
| **A** | After TSLA memory, “news for NVDA” / “analyze NVDA with news” attributed news to **TSLA** | `build_composite_plan` preferred `memory_symbols[0]` over message-explicit tickers for research_summary |
| **B** | Risk step marked **COMPLETED** via `satisfied_by=stock_analysis` without proving `risk_check` ran | Completion gated only on parent playbook status, not nested risk evidence |
| **C** | Cold compare returned **`verified=True`** | Compare was not composite; ResearchMemory “no report” / deterministic respond lacked `verified=False` |
| **D** | Workflow+news could bind news to remembered/bound ticker instead of explicit XOM or selected candidates | Same memory-first news symbol selection; `bind_from_workflow` took only `selected[0]` without clear scope rules |

---

## 2. Changed files

| Path | Change |
| --- | --- |
| `apps/api/app/agent/composite.py` | Symbol precedence helpers; per-step `requested_symbols` / `symbol_resolution_source` / `evidence_symbol` / `risk_provenance`; news scope; risk proof; compare special-single + ranking refuse; honest header |
| `apps/api/app/agent/orchestrator.py` | Workflow→news fan-out (≤3); empty selection → CANNOT_VERIFY; memory risk evidence into plan update; cold-compare preempt of thin memory clarification only |
| `apps/api/app/agent/followups.py` | Cold compare clarification sets `verified=False` / `CANNOT_VERIFY` |
| `apps/web/src/components/agent/AgentCompositePlanCard.tsx` | Show resolution source + risk provenance |
| `apps/api/tests/test_agent_phase74d.py` | **28** focused regression cases |
| `TRADEROS_AGENT_PHASE74D_REPORT.md` | This report |

No Day Trader Skill engine edits. No broker/ledger writes. No GitHub push. Phase 7.4E not started.

---

## 3. Symbol-resolution precedence

Authoritative order (current message only for overrides):

1. **Message task-local** ticker (e.g. `news for XOM`)  
2. **Message explicit** known tickers  
3. **Workflow-selected** candidates (after scan; ≤3) when news scope is “selected/related”  
4. **ResearchMemory** candidates only when the message does **not** override  
5. **Bound symbol** as last contextual fallback  
6. **Unresolved** → `CANNOT_VERIFY` / clarification — never invent the first remembered ticker  

Cross-session isolation unchanged (session-scoped ResearchMemory).

---

## 4. Per-task symbol binding and provenance

Each `CompositeStep` may carry:

- `requested_symbols`, `symbol`, `symbol_resolution_source`
- `evidence_symbol`, `evidence_refs`
- `risk_provenance` ∈ `{DIRECT_TOOL, NESTED_TOOL, VERIFIED_REUSE, NONE}`
- Tool params include actual `symbol` + `symbol_resolution_source`

Before COMPLETED: evidence/tool-input symbol must match intended scope; mismatches → `CANNOT_VERIFY` (no silent relabel).

Workflow/scan steps no longer inherit an unrelated plan-level ticker (e.g. XOM news target).

---

## 5. Workflow + news scope

| Ask | Behavior |
| --- | --- |
| Scan … and check news for **XOM** | News = **XOM** (`message_task_local` / explicit), not memory |
| Scan … news for **selected** stocks | `bind_from_workflow=True`; after workflow, fan-out ≤3 selected symbols |
| Selected set empty | News `CANNOT_VERIFY`; no invented ticker |
| Budget / cap | Max 3 news symbols; extras not queried |

Serial research isolation for analysis workflow preserved.

---

## 6. Risk direct / nested / reuse semantics

| Path | COMPLETED when | Provenance |
| --- | --- | --- |
| Direct risk via `stock_analysis` | `risk_check` evidence on that playbook | `DIRECT_TOOL` |
| Analyze/workflow sibling | Nested `risk_check` evidence, matching symbol (+ optional fingerprint) | `NESTED_TOOL` |
| Reused workflow/report | Compatible memory evidence with proven `risk_check` | `VERIFIED_REUSE` |
| Parent complete **without** risk proof | **Never** COMPLETED | `NONE` → `CANNOT_VERIFY` |
| Fingerprint mismatch | `CANNOT_VERIFY` | `NONE` |

Risk PASS ≠ trading authorization (copy retained). Compatible verified evidence is not re-run solely to decorate status.

---

## 7. Comparison status corrections

- Standalone compare is composite (`special_single`).
- Overall desk **`verified=False`**; step status honest **PARTIAL / CANNOT_VERIFY** when a full compatible comparison is not established.
- Unsupported ranking / opportunity scores → `CANNOT_VERIFY` (`unsupported_ranking`).
- Cold memory “no report yet” no longer surfaces as a misleading VERIFIED badge (`verified=False`); composite accounting preferred for cold clarification only (expired-episode memory CANNOT_VERIFY preserved).

---

## 8. Actual tool-call traces (sanitized)

API conversation (`.traderos-dev/phase74d/browser_api_transcript.json`):

1. **Analyze TSLA…** → `stock_analysis` symbol=TSLA  
2. **News for NVDA** → `research_summary` symbol=**NVDA** (not TSLA)  
3. **Compare TSLA and NVDA…** → `composite_planner`, compare `CANNOT_VERIFY` / PARTIAL, `verified=False`  
4. **Analyze XOM + risk** → analyze+risk `CANNOT_VERIFY` (offline path); risk **not** falsely COMPLETED  
5. **Verified current entry?** → ResearchMemory live-safety `CANNOT_VERIFY` (no historical CONDITIONS_MET as live)

Nested risk (unit/API): Analyze TSLA + risk → `stock_analysis` + risk step `COMPLETED` with `risk_provenance=NESTED_TOOL` and fingerprint present.

Hosted mock: contradictory OpenAI plan selecting TSLA news while user asked NVDA → backend **`composite_planner`** preempt; news symbol **NVDA**.

---

## 9. Browser `/agent` results

Conversation on Offline classroom (session after reload):

| Turn | Observed |
| --- | --- |
| Analyze TSLA historical | Classroom numbers; TSLA analysis |
| News for NVDA | **“Research summary for NVDA”** — not attributed to TSLA |
| Compare TSLA & NVDA | Composite card: `message_explicit`, status **PARTIAL / CANNOT_VERIFY**, not desk VERIFIED |
| Analyze XOM + risk | Both steps **CANNOT_VERIFY**; risk lacks nested proof (honest) |
| Verified current entry? | **CANNOT_VERIFY**; historical not treated as live; no scanner rerun |

Screenshots: `.traderos-dev/phase74d/screenshots/` (`02-nvda-news-not-tsla.png`, `05-current-entry-cannot-verify.png`).

---

## 10. Hosted mocked-test outcomes

| Case | Result |
| --- | --- |
| Hostile OpenAI news-only / wrong symbol | Backend composite preempt (`provider=composite_planner`) |
| Contradictory model tool args (TSLA vs NVDA) | Explicit NVDA wins |
| Live gpt-6-luna | **Not** claimed — no paid calls |

Supported via **backend preemption** + allowlist; not labeled LIVE_OPENAI_PASS.

---

## 11. Regression totals

| Suite | Result |
| --- | --- |
| Phase 7.4D (`test_agent_phase74d`) | **28 OK** |
| Phase 7.4B (`test_agent_phase74b`) | **30 OK** |
| All Agent tests (`test_agent*.py`) | **240 OK** |
| Full API (`unittest discover -s tests`) | **422 OK** (skipped=**1**) |
| Day Trader Skill engine | **315 OK** |
| Frontend `tsc --noEmit` | **OK** |
| ESLint (`npm run lint`) | **OK** (1 pre-existing SymbolPicker a11y warning) |
| Frontend helpers (`npm run test:helpers`) | **OK** |
| Production build | **OK** |
| Engine tree / ledger | Unmodified by Agent (hashes stable; tearDown asserts in 74B/74D) |

Failures were **not** suppressed. Transient Agent failures on expired-compare after an overly broad memory preempt were fixed and re-verified (240 OK).

---

## 12. Engine and ledger integrity

- No edits under `engine/day-trader-skill/`.
- Production `trader/state/historical_simulation/broker.json` unchanged by Agent turns (tests assert byte equality).
- Provider left: **deterministic** / **hosted=false**.

---

## 13. Remaining limitations

- Offline classroom `stock_analysis` remains TSLA-wired without an explicit offline path (by design).
- Full multi-symbol “completed comparison” still requires richer compatible evidence; honesty prefers PARTIAL over false VERIFIED.
- News fan-out is bounded (≤3) and may omit symbols beyond budget (reported via plan).
- Standalone news can still show engine `CONDITIONS_MET` on the research_summary playbook while desk composite turns force unverified — UX nuance for non-composite news-only turns.
- Live hosted composite planning untested with paid OpenAI.

---

## 14. Readiness for independent Phase 7.4E QA

**Ready for independent Phase 7.4E QA** on symbol binding, risk provenance, compare honesty, and workflow+news scope.

Do **not** auto-start 7.4E from this phase. Leave provider deterministic / hosted disabled unless explicitly changed for a controlled mock campaign.
