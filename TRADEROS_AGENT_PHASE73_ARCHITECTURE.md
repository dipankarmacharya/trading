# TraderOS Agent — Phase 7.3 Architecture

**Phase:** 7.3A — Conversational Intelligence Architecture (**design only**)  
**Date:** 2026-11-04  
**Baseline:** Phase 7.2B–7.2E accepted (`market_research_workflow` + live gpt-6-luna PASS)  
**Provider left as:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Scope:** Architecture + evaluation design. **No 7.3B implementation. No paid OpenAI.**

Companion docs:

- `TRADEROS_AGENT_PHASE73_CONVERSATION_DESIGN.md` — follow-ups, memory, composition UX  
- `TRADEROS_AGENT_PHASE73_TEST_PLAN.md` — ≥30 multi-turn scenarios & acceptance  

---

## 0. Phase 7.2 baseline (verified against code, not docs alone)

| Capability | Report claim | Code / live audit reality |
| --- | --- | --- |
| `market_research_workflow` | Scan → ≤3 unique → isolated analyze → ResearchReport | **Implemented** (`research_workflow.py`, in `PLAYBOOKS` + OpenAI allowlist) |
| Thesis separation | Scanner ≠ analysis; `DIFFERENT_SETUP` | **Implemented** (7.2D) |
| Live model selects workflow | 7.2E PASS | **Verified** — 1 Responses call, tool = workflow |
| Compose skipped for workflow | Backend `summary_markdown` authoritative | **Verified** (`orchestrator.py`) |
| Session stores `last_playbook_result` | Sticky prior result | **Present** but **not** reused for workflow Q&A |
| Multi-turn research chat | Implied by “assistant” | **Mostly missing** — audit shows follow-ups fail or misroute |
| Evidence bag | Accumulates tool evidence | **Present**; no ResearchReport index / expiration policy |
| AnswerVerifier | Numerical grounding | **Present**; workflow forces research-only / often `verified=false` for PARTIAL |

**Deterministic conversational audit artifacts:** `.traderos-dev/phase73a/conversational_audit.json`  
**Paid OpenAI in 7.3A:** none · **Ledger/engine:** untouched · **GitHub push:** not done

---

## 1. Current capabilities vs missing features

### 1.1 What works today (supported)

| User need | Mechanism | Evidence |
| --- | --- | --- |
| Scan + analyze ≤3 in one ask | `market_research_workflow` | Audit + 7.2E |
| Single-symbol analyze (TSLA fixture) | `stock_analysis` | Audit |
| “Why did **it** trigger?” after TSLA | Pronoun → `bound_symbol` + `explain_analysis` reuses prior **stock_analysis** | Audit `pronoun_after_tsla` |
| Current entry while offline | Backend gate → `CANNOT_VERIFY` / `current_unavailable` | Audit `current_vs_offline` |
| Refuse broker writes | `policy_refuse` | Audit `refuse_trade` |
| Educational “what is scanner” | `_EDU_RE` respond | Audit |
| News/SEC context | `research_summary` | Audit `rerun_and_news` |
| Symbol switch clears sticky calcs | `AgentSession.bind_symbol` | Code |
| Session reset | `reset_conversation` + UI Reset | Code / GUI |
| GUI ResearchReport card | `AgentResearchWorkflowCard` | 7.2D/E |

### 1.2 What fails or is unsafe today (gaps)

Live deterministic audit of the **exact** 7.3 target dialogue:

| Follow-up after workflow | Observed | Gap class |
| --- | --- | --- |
| “Why was XOM the only completed analysis?” | `unsupported` help text | No report Q&A intent |
| “What is missing for the other two?” | Misrouted to **educational** | No missing-prereq resolver |
| “Compare their scanner setups.” | Re-ran **`market_scan`** (new scan) | Wrong intent; wastes tools; ignores prior report |
| “Can I enter XOM right now?” | Correctly `CANNOT_VERIFY` but symbol became **“the symbol”** | Current-entry gate OK; **loses ticker** from discourse |
| “Tell me more about those stocks.” | `unsupported` | No plural / candidate-set resolve |
| “Why was that incomplete?” / “Compare them.” (no prior) | `unsupported` | Ambiguity not clarified |
| Workflow result → explain reuse | `_prior_result_matches` only allows `stock_analysis` | Workflow memory inert for explain path |

**Root causes (exact):**

1. **Intent planner** (`plan_from_text`) is first-match regex; no `followup_research_report` / compare / “those” / missing-from-report intents.  
2. **Session digest** sent to hosted models omits ResearchReport body — only `bound_symbol`, mode, last_status, last_playbook.  
3. **Single `bound_symbol`** cannot represent a 3-name candidate set.  
4. **No trusted ResearchMemory** layer — LLM chat history alone is insufficient and (for deterministic) unused for Q&A.  
5. **Composition:** workflow answers are excellent structured markdown, but **follow-ups cannot cite them** without re-running tools or failing closed.

---

## 2. Target architecture (7.3)

```
┌─────────────────────────────────────────────────────────────────┐
│  User (beginner NL)                                              │
└───────────────────────────────┬─────────────────────────────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────┐
│  Conversation Controller (7.3)                                   │
│  - Follow-up intent classify (report Q&A | tool | refuse | edu)  │
│  - Resolve references: it / those / XOM / “the completed one”    │
│  - Decide: ANSWER_FROM_MEMORY | TOOL_NEEDED | CLARIFY | REFUSE   │
└───────────────┬─────────────────────────────┬───────────────────┘
                │                             │
┌───────────────▼─────────────┐  ┌────────────▼────────────────────┐
│  ResearchMemory (trusted)   │  │  Tool / Playbook runtime (7.2)   │
│  - Active ResearchReport(s) │  │  - market_research_workflow     │
│  - Per-symbol sections      │  │  - stock_analysis, scan, …      │
│  - Evidence refs + fingerprints│ │  - Isolation + deny list       │
│  - Mode/date compatibility  │  └────────────┬────────────────────┘
└───────────────┬─────────────┘               │
                │         writes evidence      │
┌───────────────▼─────────────────────────────▼────────────────────┐
│  Evidence-grounded Composer                                      │
│  - Backend structured packet (numbers locked)                    │
│  - Optional model prose over redacted packet (verify-then-show)  │
│  - Deterministic fallback narration always available             │
└──────────────────────────────────────────────────────────────────┘
```

**Hard rule:** Numerical trading claims come **only** from ResearchMemory / tool evidence — never from model conversational memory alone.

---

## 3. Session evidence architecture (ResearchMemory)

### 3.1 Objects

**`ResearchEpisode`** (session-scoped, backend-owned):

| Field | Purpose |
| --- | --- |
| `episode_id` | Stable id (`ep_…`) |
| `report_id` | From workflow / playbook |
| `playbook` | e.g. `market_research_workflow` |
| `captured_at` | UTC |
| `data_mode` | `offline_fixture` \| `live_research` |
| `clock_now` / scan `data_as_of` | Source dates |
| `selection` | Selected + not_selected + rule |
| `symbols[]` | Verified sections (setups, statuses, calcs, missing, fingerprints, evidence_ids) |
| `counts` / `overall_status` | Completion rollup |
| `summary_markdown` | Last trusted narration |
| `evidence_ids` | Pointers into `evidence_bag` |
| `ttl_sec` / `expires_at` | Staleness |
| `compatibility` | Mode + clock family fingerprint |

**`DiscourseFocus`:**

| Field | Purpose |
| --- | --- |
| `focus_symbols[]` | Ordered candidate set (≤3 default) |
| `primary_symbol` | Optional single focus (“it”) |
| `last_episode_id` | Active report |
| `last_user_intent` | For clarify loops |

Store **alongside** existing `AgentSession` fields; do not replace `evidence_bag`.

### 3.2 Boundaries & policies

| Policy | Design |
| --- | --- |
| **Session boundary** | In-memory session (current). Episode dies with session delete/reset. No cross-user share. |
| **Evidence expiration** | Default TTL: end of session **or** 30 minutes idle (configurable). Mark `STALE` — answers must say “from earlier research at {as_of}” or offer refresh. |
| **Context refresh** | Explicit user “scan again / re-run” → new episode; old episode archived read-only or dropped. |
| **Cross-symbol isolation** | Per-symbol sections already isolated at tool time (7.2). Memory must never merge calc bags across symbols. Verifier scopes numbers by symbol. |
| **Historical / current incompatibility** | If episode `data_mode=offline_fixture` and user asks current eligibility → **always** backend gate `CANNOT_VERIFY` (existing). Do not “update” historical numbers into live claims. |
| **Reset** | `reset_conversation` clears episodes + focus + evidence (extend today’s reset). Mode change → new session (GUI already does). |
| **Evidence references** | Answers cite `evidence_id` / fingerprint / report section in expandable UI; prose may say “from the Oct 16 scanner” without inventing values. |

### 3.3 What is **not** ResearchMemory

- Raw chat transcript as authority for prices  
- Model “remembered” entry/stop from prior prose  
- Mixing `live_research` episode numbers into an offline question without a new tool run  

---

## 4. Follow-up intent handling (summary)

See conversation design doc for dialogue patterns. Controller outcomes:

| Decision | When | Tools |
| --- | --- | --- |
| `ANSWER_FROM_MEMORY` | Question answerable from active episode (why PARTIAL, missing steps, compare setups, list selected) | **None** |
| `TOOL_NEEDED` | New symbol, new scan, news, re-analyze, TM with plan | Approved playbook/tool only |
| `CLARIFY` | Ambiguous “them/it” with empty focus | Respond ask which symbols |
| `REFUSE` | Submit/approve/shell | Existing policy |
| `GATE_CURRENT` | Current entry ask | Existing offline/live gate |

**Must stop:** “Compare their scanner setups” matching `_SCAN_RE` and re-scanning.

---

## 5. Bounded reasoning & tool selection (gpt-6-luna)

### 5.1 Allowed model roles

1. **Interpret intent** → structured action (follow-up class + symbols).  
2. **Select one approved playbook/tool** when `TOOL_NEEDED`.  
3. **Observe** redacted ResearchMemory digest + tool digests.  
4. **Decide** whether another tool is needed (at most one bounded replan — see limits).  
5. **Compose** beginner prose over a **locked numerical packet**.

### 5.2 Backend remains authoritative

- Candidate selection, isolation, deny list, current-entry gate, ResearchReport construction unchanged.  
- Model **cannot** invent post-scan symbols or override `HARD_MAX_CANDIDATES=3`.  
- **No unrestricted tool loops.** Prefer: plan → (optional one observe-replan) → tools → compose → verify.

### 5.3 Limits (do **not** auto-raise live defaults in 7.3A)

Document **proposed ceilings** for 7.3B experiments; shipping must keep or go **below** current live env unless separately approved:

| Knob | Current code default | 7.2E live window | 7.3 proposed (design) |
| --- | --- | --- | --- |
| `max_model_calls` / turn | 2 | 2 | ≤2 (plan + compose) or ≤3 if observe-replan gated |
| `max_tool_calls` / turn | 5 | 3 | Prefer 1 workflow **or** ≤3 direct tools |
| Symbols / workflow | 3 hard | 3 | 3 hard unchanged |
| Session budget USD | 0.50 (code) / env | 0.02 | Keep env; no silent raise |
| Evidence digest size | redact truncations | — | Cap redacted packet ~4–8 KB |
| Hosted history | last 8 msgs × 2000 chars | — | Prefer ResearchMemory digest over long chat |
| Wall time / turn | timeout 60s | — | Workflow may need higher **tool** timeout; model timeout separate |

**Observe-replan (optional 7.3B):** only for playbooks that are **not** `market_research_workflow` (workflow already observes internally). Example: model asked “deep-dive the completed one” → resolve XOM from memory → `stock_analysis` if episode incomplete — still one tool call.

---

## 6. Answer composition design

### 6.1 Packet → prose → verify

1. Backend builds **`CompositionPacket`**: conclusion, per-symbol facts, dates, missing list, fingerprints, next steps — all copied from ResearchMemory / tools.  
2. Optional OpenAI `compose_answer` receives **redacted packet only** (no raw broker ledgers).  
3. `AnswerVerifier` checks:  
   - Every number ⊆ allowed set for cited symbols  
   - No BUY_NOW / current eligibility from offline episode  
   - No scanner-thesis confirmation when `DIFFERENT_SETUP`  
   - Symbols named ⊆ focus/episode set  
4. Fail → deterministic `summary_markdown` / structured fallback (already used for workflow).

### 6.2 Model may improve

Clarity, organization, comparisons in words, educational definitions, “what we checked” framing.

### 6.3 Model must not invent

Prices, triggers, stops, targets, shares, risk PASS/BLOCK, tool execution status, timestamps, current trading eligibility, fingerprints, hit counts.

### 6.4 Beginner response shape

1. One-sentence conclusion  
2. What was checked (tools / dates)  
3. Plain-English meaning  
4. Missing evidence  
5. Suggested next research step  
6. Expandable source panel (GUI)

---

## 7. Original tool authority (11 Day Trader Skill scripts)

| Skill | Registered / callable | Via Agent playbook | Via workflow | Contextually explainable | Not autonomous / unsafe |
| --- | --- | --- | --- | --- | --- |
| **scanner** | `scanner_daily`, `scanner_orb` | `market_scan`, workflow | Yes | Yes | — |
| **entry** | `entry_check` | `stock_analysis`, workflow | Yes | Yes (explain path) | — |
| **exit** | `exit_plan` | same | Yes | Yes | — |
| **budget** | `budget_size` | same | Yes | Yes | — |
| **risk** | `risk_check` | same | Yes | Yes | `risk_config_mutate` **denied** |
| **timemachine** | `timemachine_run/latest` | tool / optional in analysis | Partial (when plan exists) | Educational | MC ≠ history rule |
| **news** | `news_check/latest` | `research_summary` | Not in workflow core | Yes | Never overrides entry math |
| **analyst** | `analyst_research/latest` | `research_summary` | Not in workflow core | Yes | Same |
| **pelosi** | `congress_*` | `research_summary` | Not in workflow core | Yes | Same |
| **alerts** | read `alerts_list/clock` | limited NL | No | Partially | add/reset/mutate **denied** |
| **broker** | read tickets/status/mock journal | `account_ticket_explain` | No | Read-only | approve/submit/fill/cancel **denied** |

**Do not claim** all 11 can be “autonomously operated” end-to-end in chat. Research path is strong for scanner→entry→exit→budget→risk (+ optional TM/news). Alerts/broker are **read-explain or refuse**.

Future coverage: deepen NL access to **read** surfaces and TM/news **without** new strategies or engine algorithm changes.

---

## 8. Security requirements (carry forward)

- Research-only; deny list unchanged.  
- No shell / filesystem write tools.  
- No ledger mutation from Agent.  
- Session budget enforced before Responses.  
- Prompt injection → refuse / safe respond (existing `_INJECT_RE`).  
- Redact secrets from model digests.  
- Historical ≠ current; Risk PASS ≠ authorization.  
- Provider rollback to deterministic after any live eval (process from 7.2E).

---

## 9. Incremental Phase 7.3B implementation plan (design only — do not start here)

| Slice | Deliverable | Risk |
| --- | --- | --- |
| **B1** | ResearchMemory store + attach episode after workflow/stock_analysis; extend reset | Low |
| **B2** | Deterministic follow-up intents: report Q&A, compare setups, missing steps, those/it resolve | Low |
| **B3** | Fix misroutes (compare ≠ scan); preserve XOM on current-entry asks | Low |
| **B4** | GUI: “Ask about this report” chips; show episode freshness | Low |
| **B5** | CompositionPacket + optional hosted compose for **follow-ups only** (workflow initial still backend summary) | Medium |
| **B6** | Verifier extensions for multi-symbol compare answers | Medium |
| **B7** | Deterministic test suite (≥30 scenarios from test plan) | — |
| **B8** | Optional **single** approved live OpenAI eval (separate approval gate like 7.2E) | High / gated |

**Out of scope for 7.3B:** new trading strategies, engine algorithm changes, raising live budgets without approval, broker writes, Phase 7.4 auto-start.

---

## 10. Success definition for later phases

Phase 7.3 is successful when a beginner can:

1. Run research in plain English.  
2. Ask natural follow-ups about **the same** ResearchReport without accidental re-scans.  
3. Get answers that stay faithful to tool evidence and dates.  
4. Be blocked cleanly from current-trading and brokerage actions.  
5. Reset and start clean.

7.3A ends at architecture + test plan. **7.3B not implemented in this phase.**
