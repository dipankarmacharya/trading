# TraderOS Agent — Phase 7.3B Report

**Trusted Research Memory and Natural Follow-ups**  
**Executed:** 2026-11-04  
**Provider left as:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Paid OpenAI:** none  
**GitHub push:** not done · **Phase 7.3C:** not started  

**Verdict:** **PASS** (deterministic implementation + browser E2E + full regression)

---

## 1. ResearchMemory implementation

New module `apps/api/app/agent/research_memory.py`:

| Object | Role |
| --- | --- |
| `ResearchEpisode` | Immutable deep-copied snapshot of a playbook result (`market_research_workflow` / `stock_analysis` / `market_scan`) |
| `DiscourseFocus` | `focus_symbols[]`, optional `primary_symbol`, `last_episode_id` |
| `ResearchMemory` | Session-owned episode list + focus; `record_from_playbook`, `active_episode`, `model_safe_digest` |

Episode fields include: `report_id`, `evidence_ids`, `selected_symbols`, scanner/analysis setups (inside report sections), dates/modes, selection, calculated values, fingerprints, missing prerequisites, completion/verification statuses, tool warnings.

**Authority rule:** only structured tool/playbook JSON is stored — never assistant prose.

---

## 2. Files created / modified

### Created
- `apps/api/app/agent/research_memory.py`
- `apps/api/app/agent/followups.py`
- `apps/api/tests/test_agent_phase73b.py`
- `TRADEROS_AGENT_PHASE73B_REPORT.md` (this file)
- Artifacts under `.traderos-dev/phase73b/`

### Modified
- `apps/api/app/agent/session.py` — `research_memory` field; cleared on reset
- `apps/api/app/agent/llm/base.py` — `SessionDigest.research_memory_digest` (flags only)
- `apps/api/app/agent/llm/intent.py` — `candidate_symbols` on `extract_symbol`; current-entry gate symbol resolution; BAC/XOM desk tickers
- `apps/api/app/agent/orchestrator.py` — memory follow-up pre-plan; episode recording; provenance fields; hardened symbol loops
- `apps/api/app/agent/verifier.py` — non-dict symbol section guard
- `apps/web/src/lib/api/types.ts` — provenance fields on `AgentTurn`
- `apps/web/src/lib/agent/format.ts` — `researchProvenanceLabel`; workflow card gating for follow-ups
- `apps/web/src/lib/agent/prompts.ts` — follow-up chips after workflow / report Q&A
- `apps/web/src/components/agent/AgentMessageList.tsx` — “From saved report” / reuse badges

---

## 3. Session & evidence retention rules

| Rule | Value |
| --- | --- |
| Ownership | Per `AgentSession` only (in-memory `SESSION_STORE`) |
| Max episodes / session | **5** (`MAX_EPISODES_PER_SESSION`) |
| TTL | **30 minutes** (`DEFAULT_EPISODE_TTL_SEC`) |
| Max evidence ids / episode | **64** |
| Reset | `reset_conversation()` clears memory + evidence bag |
| Isolation | Separate sessions never share episodes |
| Multiple reports | Most-recent **fresh** workflow episode wins for follow-ups |
| Expired | Follow-ups return `CANNOT_VERIFY` + “no longer have a fresh research report” — **no invented memory** |
| Model-visible digest | Flags only (no prices, no broker secrets) |

---

## 4. Follow-up intents

| Intent | Example | Decision |
| --- | --- | --- |
| `report_why_status` | Why was only XOM completed? | `ANSWER_FROM_MEMORY` |
| `report_missing` | What’s missing for the other two? | `ANSWER_FROM_MEMORY` |
| `report_compare` | Compare their scanner setups. | `ANSWER_FROM_MEMORY` (**no** `market_scan`) |
| `report_summarize_focus` | Tell me more about those stocks. | `ANSWER_FROM_MEMORY` |
| Current entry | Can I enter XOM right now? | `CANNOT_VERIFY` (backend gate; ticker preserved) |
| Explicit re-scan | Scan … again | Normal planner → new workflow tools |

Provider for memory turns: `research_memory` / `followup-v1` (not OpenAI).

---

## 5. Reference / pronoun resolution

`followups.resolve_reference` handles:

- Explicit tickers (including episode candidates)
- `those stocks` / `them`
- `the other two` → selected − completed
- `the completed one` → unique COMPLETED symbol
- `the first one`
- `it` / `that stock` → primary, bound, single focus, or **clarify** if ambiguous

Ambiguity → `CLARIFICATION_REQUIRED` (no guessing).

---

## 6. Tools called vs reused

| Turn | Tools |
| --- | --- |
| Initial scan+analyze | `market_research_workflow` (real tools) |
| Why completed / missing / compare / those | `respond` / `answer_from_memory` only |
| Current entry offline | `respond` / `current_unavailable` |

Provenance fields: `memory_decision`, `answer_source`, `reused_research`, `research_episode_id`, `research_report_id`.

---

## 7. Browser multi-turn results

Session `sess_d9830d661f834f4b` on `/agent` (offline classroom):

1. “Scan the market and investigate up to three matching stocks.” → BAC / XOM / JPM ResearchReport (`PARTIAL`); chips include “Why only one completed?”  
2. Why completed → `ANSWER_FROM_MEMORY` / `respond:answer_from_memory`; bottom line Only **XOM** finished; **0** scanner re-runs  
3. What’s missing for the other two → BAC/JPM `entry_not_triggered`; DIFFERENT_SETUP reminders  
4. Compare setups → table oversold / breakout_20d / reclaim_ma20; market_scan not re-run  
5. “Can I enter XOM right now?” → `CANNOT_VERIFY` / `backend_policy` naming **XOM**

Screenshots:
- `.traderos-dev/phase73b/phase73b-followup-why-completed.png`
- `.traderos-dev/phase73b/phase73b-current-entry-xom.png`

API transcript: `.traderos-dev/phase73b/api_multiturn_transcript.json`

---

## 8. Numerical & thesis fidelity

For XOM (when selected — fixture run):

| Field | Observed |
| --- | --- |
| Scanner | `breakout_20d` @ 2026-10-16 |
| Analysis | `orb` @ 2026-10-19 |
| Relationship | `DIFFERENT_SETUP` |
| Completion | ORB tool chain completed ≠ scanner confirmation |

Follow-up answers preserve dates and relationship; do not invent entry numbers for waiting symbols.

---

## 9. Session isolation

Test `test_session_isolation`: workflow in session A; “Why was only XOM completed?” in session B → **not** `ANSWER_FROM_MEMORY`.

---

## 10. Current-market safeguards

- Offline + current-entry language → backend gate before tools  
- Symbol resolved from message / memory candidates (fixes “the symbol”)  
- Historical CONDITIONS_MET never presented as live clearance  

---

## 11. Full regression counts

| Suite | Result |
| --- | --- |
| Phase 7.3B tests | **16** OK |
| All Agent tests (`test_agent*.py`) | **140** OK |
| Full API tests | **322** OK (**1** skipped — live Yahoo probe) |
| Original Day Trader Skill | **315** OK |
| Engine integrity pin | OK (`3d0f4ef…`) |
| Frontend `tsc --noEmit` | OK (empty errors) |
| Frontend lint | OK with **1** pre-existing a11y warning (`SymbolPicker`) |
| Production build | OK (`/agent` 10.4 kB) |
| Hist ledger SHA-256 | unchanged `063370c8…f15f4e5e3` |
| Other ledger hashes | unchanged |
| Hosted inference | still **disabled** |

No failures suppressed.

---

## 12. Known limitations

- Memory is process-local (lost on API restart) — by design for 7.3B.  
- Hosted OpenAI does not yet *compose* follow-ups (digest flags ready; critical logic stays backend).  
- Not every one of the 43 Phase 7.3A scenarios has a dedicated unit test yet; core M/C/R/S blocks covered in `test_agent_phase73b.py` + browser.  
- “Compare them.” without an active report still falls through to clarify/unsupported (safe).  
- GUI “Unverified” badge can still appear on CANNOT_VERIFY current-entry turns (status badge is authoritative).

---

## 13. Readiness for Phase 7.3C

**Ready for Phase 7.3C evaluation design/execution** (independent QA of conversational memory), when requested.

Not started automatically. No paid model eval required for 7.3B acceptance.
