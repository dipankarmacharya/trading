# TraderOS Agent — Phase 7.4A Development Roadmap

**Companion to:** `TRADEROS_AGENT_PHASE74_CAPABILITY_AUDIT.md`  
**Date:** 2026-11-05  
**Constraint:** Incremental stages · no rebuild of working 7.2–7.3 workflow/memory · no new trading strategies · no brokerage writes · no automatic paid OpenAI  

**Recommended next implementation stage:** **7.4B — Composite research planning + beginner clarity** (zero paid API by default)

---

## Priority principles

1. High-value capability gaps (composite NL → correct tool graphs)  
2. Evidence-grounded conversational flexibility (memory + optional compose)  
3. Original-tool coverage (honest NL paths for all 11 skills’ *research* surfaces)  
4. Current-data correctness (never weaken CANNOT_VERIFY)  
5. Simple beginner experience  
6. Cost and performance control  

Avoid micro-phases that only rename existing features.

---

## Stage map (proposed)

| Stage | Goal | Paid OpenAI? |
| --- | --- | --- |
| **7.4B** | Composite intent planner + NL coverage fixes + UX clarity strips | **No** (deterministic + unit/browser) |
| **7.4C** | Extend ResearchMemory to news/analyst/congress/ticket digests + follow-ups | **No** |
| **7.4D** | Optional hybrid compose for evidence digests (mock + separately authorized live) | Mock free; live needs **explicit auth** |
| **7.4E** | Live-research beginner path (gated) + Time Machine run exposure | Live needs **explicit auth** + data-mode discipline |
| Later | Only if needed: deeper chart/narrative UX; never agent order execution | TBD |

---

## Stage 7.4B — Composite research planning + beginner clarity *(recommended next)*

### Goal
Make multi-domain English (“analyze X with news and risk”, “scan then headlines for the picks”) route to **sequenced allowlisted playbooks/tools**, not a single keyword winner — without weakening safety gates.

### Changes needed
- Introduce a small **deterministic multi-step plan builder** (ordered list of PlannedActions) for known composites; keep hard cap (e.g. ≤3 steps).  
- Fix intent priority: analysis/workflow keywords must not lose to bare `news` when both present.  
- Expand ticket/broker-status NL → `account_ticket_explain`.  
- Map “run / fresh Time Machine” → `timemachine_run` (read/research); keep latest for “show latest TM”.  
- “Add/reset alert” → explicit **refuse** (not silent `alerts_list`).  
- UI: one-line provenance strip (tools run / reused report / no scan); unsupported → capability chips.

### Dependencies
- Existing playbooks + adapters (no new engines)  
- Orchestrator already executes action lists  

### Risk
- Medium: over-eager multi-step could increase latency; mitigate with caps and no broker steps  

### Acceptance criteria
- Unit matrix of ≥15 composite phrases routes correctly (no paid API)  
- “Analyze AAPL with news and risk” runs analysis-capable path + optional news — not news-only  
- “Scan then check news for the winners” does not skip scan when scan requested  
- Alert-add refused; ticket phrases resolve; TM run vs latest distinguished  
- All prior Agent tests remain green; zero ledger/engine hash drift  
- Follow-up memory + CANNOT_VERIFY regressions from 7.3 still pass  

### Without paid API
Entire stage.

### Separate paid authorization
Only if validating hosted planner still selects composites — **optional**, not required for 7.4B accept.

---

## Stage 7.4C — ResearchMemory for non-workflow research

### Goal
Let beginners ask follow-ups after news / congress / ticket explain the same way they do after scan→analyze.

### Changes needed
- Record sanitized episodes for `research_summary` and `account_ticket_explain` (and optionally diagnostics flags).  
- Follow-up intents: “what did the 8-K say?”, “any congress overlap with these symbols?” grounded in episode only.  
- Never promote news/congress to trade signals; verifier rules unchanged.

### Dependencies
- 7.4B helpful but not strictly required  

### Risk
- Low–medium: memory bloat / cross-contamination — keep session TTL and symbol binding  

### Acceptance criteria
- News then “summarize those headlines” → memory, **0** tool rerun  
- Expired/missing episode → clarification / CANNOT_VERIFY as appropriate  
- No invented catalysts or dollar amounts beyond tool envelopes  

### Without paid API
Yes (deterministic + mocks).

### Separate paid authorization
Optional hosted digest check only.

---

## Stage 7.4D — Hybrid model-assisted explanation (safe compose)

### Goal
Improve beginner clarity of *already verified* evidence using gpt-6-luna compose, without letting the model own facts.

### Changes needed
- Enable compose only when `answer_source` is tool/playbook/memory and digest is present.  
- Forbid compose on `CANNOT_VERIFY` / policy refuse (backend text only).  
- Expand AnswerVerifier for compose-specific failure modes.  
- Feature flag; default off in local deterministic keepalive.

### Dependencies
- Stable digests from 7.3 / 7.4C  
- Cost controls from 7.1  

### Risk
- Medium: hallucination in prose — mitigate with verifier fail-closed + deterministic fallback  

### Acceptance criteria
- Mocked compose: numbers must match evidence fingerprint set  
- Contradictory model numbers → structured fallback  
- Live compose (if authorized): ≤ configured session budget; rollback deterministic  

### Without paid API
Mocks + verifier unit tests.

### Separate paid authorization
**Required** for any live compose evaluation (propose ≤`$0.02`, ≤N messages, like 7.3G).

---

## Stage 7.4E — Live-research beginner path + Time Machine honesty

### Goal
A clear, safe path for “current market research” that never confuses classroom fixtures with live eligibility; expose TM run when asked.

### Changes needed
- Productized live mode onboarding copy + forced CANNOT_VERIFY when evidence insufficient.  
- NL + hosted allowlist: `timemachine_run` under research constraints.  
- Optional: include news after live scan only via 7.4B sequencer.

### Dependencies
- 7.4B; strong 7.3 live-safety  

### Risk
- High if rushed: false current eligibility — keep backend gates authoritative  

### Acceptance criteria
- Offline “enter now” still CANNOT_VERIFY  
- Live session without fresh bars still CANNOT_VERIFY  
- TM “run” vs “latest” behavioral tests  
- No broker writes  

### Without paid API
Offline/live-gate unit tests; fixture TM.

### Separate paid authorization
Any hosted live multi-turn demo.

---

## Explicitly out of scope (do not schedule as Agent “intelligence”)

- Agent-driven approve / submit / cancel / fill / ledger reset  
- AI setup scoring or new signal strategies  
- Replacing dedicated Charts / Planner screens wholesale  
- Raising default paid budgets in `.env` without per-test authorization  

---

## Recommended improvements (summary)

1. **Composite deterministic plans** (7.4B) — highest leverage for “assistant not menu.”  
2. **Memory for news/congress/tickets** (7.4C) — conversational continuity.  
3. **Provenance UX strip** (7.4B) — beginner trust.  
4. **Optional verified compose** (7.4D) — wording quality under hard gates.  
5. **Live path polish** (7.4E) — only after B/C solid.

---

## User-experience priorities

| Priority | Item | Stage |
| --- | --- | --- |
| P0 | Tools-used / reused-report / historical strip | 7.4B |
| P0 | Fix misleading composite NL routes | 7.4B |
| P1 | Better unsupported → capability chips | 7.4B |
| P1 | Memory follow-ups after news/congress | 7.4C |
| P2 | Clearer refuse copy for alerts/broker writes | 7.4B |
| P2 | Optional Luna compose for dense reports | 7.4D |

---

## Model vs backend (roadmap rule)

- **Backend owns:** tool selection enforcement, execution, numbers, CANNOT_VERIFY, memory truth, verifier.  
- **Model may own:** playbook *choice among allowlist* (when hosted), and *wording* of verified digests (when compose enabled).  
- **Model must never own:** eligibility override, invented execution, setup/date merging, brokerage side effects.

---

## Next stage recommendation

**Implement 7.4B next** (composite planning + NL/UX fixes), fully testable without paid OpenAI, preserving Phase 7.3 workflow/memory/safety.

Do **not** auto-start 7.4B in this phase.

---

## Stop

Phase 7.4A roadmap complete. Provider remains deterministic; hosted inference disabled; no GitHub push.
