# TraderOS AI — End-to-End Conversational Architecture Audit

**Date:** 2026-11-05  
**Scope:** Audit and design only — no major feature implementation, no paid OpenAI calls, no broker writes, no engine/ledger changes, no GitHub push.  
**Baseline:** Phase 7.2–7.4N research workflow, ResearchMemory, scan-intent routing, report consistency, dual-gate assisted composition.  
**Provider during audit reproduction:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`

---

## Executive verdict

The screenshot (“I don’t have a research report in this conversation yet” + Offline classroom + Research memory unavailable + No saved report + Deterministic) is the **empty-ResearchMemory follow-up path**, not a ranking/routing failure over an existing report.

**Proximate cause (proven):** the backend session that handled the compare/missing follow-up had **zero fresh research episodes**.

**Ultimate cause (not uniquely proven without that turn’s `session_id` / API logs):** any lifecycle event that replaces or empties the in-memory session after (or instead of) the TSLA/AAPL/AMZN research. Architecture makes several of those events routine for beginners.

**Ruled out with evidence:** “routing failed despite available ResearchMemory” for this exact wording (same-session reproduction answers from memory).

---

## 1. Actual cause of the latest screenshot

### 1.1 What the UI badges mean (code-mapped)

| Screenshot cue | Frontend / backend source |
| --- | --- |
| “I don’t have a research report in this conversation yet.” | `followups.answer_no_memory(reason="no_active_research_report")` |
| “No saved report yet” | `answer_source === "research_memory_unavailable"` → `AgentMessageList` |
| “Research memory unavailable” | `researchProvenanceLabel()` when `answer_source === "research_memory_unavailable"` |
| Offline classroom | Session mode `offline_fixture` (UI default; mode select) |
| Deterministic | Process provider, not OpenAI |

Exact user wording matches `_MISSING_RE` (“still missing”) and `_THOSE_STOCKS_RE` / strongest-evidence patterns. With empty memory, `try_followup` returns `CLARIFICATION_REQUIRED` / `report_missing` (or equivalent empty-memory scanner path) with that markdown.

**Not the expired-episode path.** Expired memory uses different copy: “I no longer have a fresh research report in this chat.”

### 1.2 Controlled reproduction (2026-11-05)

Same backend process, deterministic provider:

| Step | Session | Result |
| --- | --- | --- |
| Scan “latest available data” under `offline_fixture` | `sess_*` A | `market_research_workflow`, `data_mode=live_research`, symbols TSLA/AAPL/AMZN |
| Exact user compare/missing follow-up | **same** A | `ANSWER_FROM_MEMORY`, `report_scanner_evidence`, reused research |
| Same follow-up | **new** session B | Exact screenshot markdown + `research_memory_unavailable` |

Conclusion: the NL router and ResearchMemory Q&A **work when the episode is present**. The failure mode is **session/memory continuity**, not inability to interpret the sentence.

### 1.3 Distinguishing causes A–F

| ID | Hypothesis | Evidence status |
| --- | --- | --- |
| **A** | Legitimately new session (boot, new tab, never scanned here) | **Capable.** Boot always `POST /api/agent/session`. No resume. |
| **B** | Mode change replaced session | **Capable.** `handleModeChange` clears UI messages and `createSession(next)`. |
| **C** | Browser lost session identity | **Capable.** `sessionId` is React state only — **no** `localStorage` / `sessionStorage`. Refresh / remount → new session. |
| **D** | Backend restart destroyed in-memory context | **Capable as root of empty memory.** `SESSION_STORE` is process-local. After restart, old `session_id` → `unknown_session`. UI then creates a **new** empty session; a **retry** of the follow-up yields the screenshot text. Important: `unknown_session` recovery does **not** clear prior React message bubbles — prior research cards can remain visible while the server memory is gone. |
| **E** | Research report failed to persist | **Unlikely** for a successful `market_research_workflow` turn: orchestrator always `record_from_playbook` for that playbook. Would require tool failure before record, wrong playbook, or process death mid-turn. |
| **F** | Routing failed despite available context | **Ruled out** for this exact prompt when an active episode exists (reproduction above). |

**What we cannot claim without the original `session_id` / access logs:** which of A–D occurred for that specific human turn. Several can produce identical badges.

### 1.4 Why Offline classroom + Yahoo delayed is not a contradiction

Beginner “latest available data” scans are routed to **`live_research` tool `data_mode`** even when the **session mode badge** remains Offline classroom (`offline_fixture`). So the screenshot’s Offline badge does **not** prove the user never ran delayed Yahoo research in that UI — only that the **session object** answering the follow-up had no episode.

### 1.5 High-probability beginner narrative (architecture-shaped, not log-proven)

Most consistent with this product’s ops reality (frequent API restarts during agent work) and the UI:

1. User completes TSLA/AAPL/AMZN research; cards appear in React state; episode lives only in `SESSION_STORE`.
2. API process restarts **or** user refreshes / reconnects / resets / switches mode.
3. Follow-up runs against an empty (or brand-new) session → screenshot copy.
4. If path was restart + `unknown_session` auto-recreate, prior cards may still be on screen, which feels like a “bug” even though the server correctly reports no saved report **for the new session**.

---

## 2. Existing architecture diagram

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Browser (AgentWorkbench)                                                 │
│  - mode: offline_fixture | live_research (React state)                   │
│  - sessionId: React state ONLY (lost on refresh)                         │
│  - messages[]: client display cache (not authoritative research)         │
│  Mode change / Reset / Reconnect / Boot → POST new /api/agent/session    │
└─────────────────────────────────┬────────────────────────────────────────┘
                                  │ HTTP
┌─────────────────────────────────▼────────────────────────────────────────┐
│ API routes (/api/agent/session, …/message, …/reset, provider health)     │
└─────────────────────────────────┬────────────────────────────────────────┘
                                  │
┌─────────────────────────────────▼────────────────────────────────────────┐
│ Orchestrator.run_turn                                                    │
│  1) try_followup(ResearchMemory)     ← before model / intent plan        │
│  2) policy gates (inject, broker refuse, current-entry offline, budget)  │
│  3) plan_from_text (deterministic) or hosted plan (if authorized)        │
│  4) execute allowlisted playbooks/tools (read-only research)             │
│  5) record_from_playbook → ResearchMemory episode                        │
│  6) composer + AnswerVerifier (+ optional assisted composition)          │
└───────────────┬───────────────────────────────┬──────────────────────────┘
                │                               │
┌───────────────▼─────────────┐   ┌─────────────▼──────────────────────────┐
│ SESSION_STORE (in-memory)   │   │ Original engines (unchanged)           │
│  AgentSession               │   │  market_scan / analyze / news / …      │
│   messages[]                │   │  market_research_workflow              │
│   research_memory           │   └────────────────────────────────────────┘
│   evidence_bag              │
│   mode, clock_now, spend    │
│   assisted_composition_*    │
│ ⚠ lost on process restart   │
└─────────────────────────────┘
```

**Trust boundary:** assistant markdown and React bubbles are **not** sources of financial fact. Only structured playbook results / ResearchMemory episodes / evidence bag are trusted.

---

## 3. Session and memory lifecycle

### 3.1 What exists today

| Layer | Storage | Survives refresh? | Survives API restart? | Survives mode change? |
| --- | --- | --- | --- | --- |
| UI chat bubbles | React state | No | Yes (until remount) | No (cleared) |
| `session_id` | React state | No | Stale id → error | Replaced |
| `AgentSession` + messages | `SESSION_STORE` RAM | N/A | **No** | Old session orphaned |
| `ResearchMemory` episodes | Inside session, TTL **30 min**, max **5** | With session only | **No** | Cleared (new session) |
| Evidence bag | Inside session | With session only | **No** | Cleared |
| Assisted arm / spend counters | Inside session | With session only | **No** | Cleared (new session) |

### 3.2 Frontend lifecycle (actual behavior)

| Event | Session | Messages | ResearchMemory |
| --- | --- | --- | --- |
| Page load / `/agent` mount | **New** | Empty | Empty |
| Mode Offline ↔ Live | **New** | Cleared | Empty (new session) |
| Reset chat | Reset API **then new** session | Cleared | Empty |
| Reconnect | **New** | Cleared | Empty |
| `unknown_session` / 404 on send | **New** (announce) | **Not cleared** | Empty on new id |
| Temporary network blip (session still alive) | Same | Kept | Kept |

### 3.3 What *should* survive (recommendation)

Bound **local research continuity** for beginners, without pretending cross-user cloud memory:

| Artifact | Refresh | Nav within app | API restart | Mode change | Reconnect loss |
| --- | --- | --- | --- | --- | --- |
| Conversation history (prose) | Yes (local) | Yes | Yes if rehydrated | **No silent merge** — label prior mode | Optional restore |
| Trusted ResearchMemory episodes | Yes (local or durable store keyed by session) | Yes | Yes | **Only if `data_mode` compatible**; else quarantine | Restore if keyed |
| Unverified model prose | Display only; never re-verify as fact | Same | Same | Same | Same |
| Live vs delayed vs historical evidence | Tagged; never silently cross-apply | Same | Same | Hard gate | Same |

**Never** silently answer from a report whose `data_mode` / clock / session scope is incompatible with the active mode. Prefer: “I have a classroom report from …; switch back or re-run live research.”

### 3.4 Recommended bounded persistence (design option)

**Local-first session vault** (browser `indexedDB` or encrypted local file via API under `.traderos-dev/`):

- Key: `session_id` + `mode` + `created_at`
- Payload: redacted ResearchMemory episodes (structured only), message stubs, provider attribution
- TTL: align with episode TTL (≤30–120 min) and max episodes
- On API boot: optional rehydrate **only** if client presents matching `session_id` + integrity hash
- On mode change: keep vault entries partitioned by mode; do not auto-answer across partitions

This is **not** permission to implement in this audit.

---

## 4. Natural-language routing limitations

### 4.1 Two-stage router (current)

1. **`try_followup` (ResearchMemory)** — regex library over trusted episodes; decisions `ANSWER_FROM_MEMORY | NEW_RESEARCH_REQUIRED | CANNOT_VERIFY | CLARIFICATION_REQUIRED`.
2. **`plan_from_text` (deterministic intent)** — first-match regex → playbook/tool/respond/refuse. Hosted OpenAI planning is optional and gated; default is deterministic.

### 4.2 What works well

- Market research workflow (“scan… up to three… explain like I’m new”).
- Latest/fresh/today → live delayed path (post scan-intent fix).
- Follow-ups: why completed, what’s missing, compare setups, those/these/them, strongest **scanner evidence without inventing ranks**, live eligibility vs historical report, expired-memory honesty.
- Broker mutation refuse; prompt-injection guard; current-entry offline conflict.
- Assisted composition only when server-armed (secret header + env flags); numbers still verified.

### 4.3 Architectural weaknesses (not single-keyword bugs)

1. **Statefulness is invisible to beginners.** UI shows research cards; authority is a volatile server dict. Cards ≠ saved report.
2. **Split brain on recovery.** `unknown_session` keeps UI history while wiping server trust — teaches users the agent “forgot” mid-thread.
3. **Regex intent ceiling.** Multi-clause questions work only when patterns overlap (`missing` + `these three` + `strongest`). Novel phrasing falls through to unsupported or wrong playbook.
4. **Pronoun resolution depends on episode focus**, not on visible chat. Empty memory cannot bind “these three.”
5. **New-scan vs memory precedence** is improved but still pattern-based; edge phrasings can still prefer empty-memory clarify or unnecessary re-scan.
6. **Session mode vs tool `data_mode`.** Classroom session can hold live delayed episodes — correct for “latest,” confusing in the mode badge.
7. **Hosted model is not the conversational backbone.** When deterministic, there is no semantic planner to repair continuity; when hosted, spend/arm gates correctly prevent it from becoming a fact source — so continuity must be **engineered in memory**, not hoped from GPT-6 Luna.

### 4.4 When original tools vs memory vs Luna

| Situation | Authority |
| --- | --- |
| New scan / analyze / news / risk | Original playbooks/tools |
| Q&A about last report (“these,” missing, compare setups) | ResearchMemory only |
| Expired / missing report | Clarify or CANNOT_VERIFY — **no guess** |
| Readability rewrite of already-verified packet | Optional GPT-6 Luna assisted composition (armed) |
| Plan selection among allowlisted tools | Optional hosted plan if separately authorized |
| Prices, setups, eligibility, broker actions | **Never** the model |

---

## 5. Recommended trustworthy hybrid design

### 5.1 Turn pipeline (target)

```
NL utterance
  → ContinuityResolver (session_id, mode partition, vault rehydrate)
  → IntentSketch (deterministic primary; optional authorized model sketch)
  → MemoryGate (compatible episode? fresh? mode-safe?)
  → ExecutionPlan
        ├ ANSWER_FROM_MEMORY
        ├ RUN_TOOLS (read-only allowlist)
        ├ CLARIFY
        └ REFUSE
  → EvidenceStore (dates, symbols, source, mode, fingerprints)
  → Composer (deterministic packet → optional Luna prose)
  → Verifier (claims ⊆ evidence; preserve missing)
  → Beginner renderer (badges: session continuity, source, freshness)
```

### 5.2 Invariants to keep

- Original trading algorithms unchanged.
- Current-market eligibility gates.
- Restricted brokerage actions (research-only).
- Source freshness checks.
- Model spending authorization + cost limits.
- Exact provider attribution on every turn.
- Model is never a source of financial facts or execution permissions.

### 5.3 Continuity UX (product)

- Session chip: `sess_…` + “Saved report: yes/no” + episode age + data_mode.
- On mode switch: explicit modal — “Start fresh” vs “Keep classroom report sealed (view-only).”
- On API reconnect: offer “Restore last research report” if vault has compatible episode.
- Never show prior tool cards as if they are still authoritative after session loss without a **stale** badge.

---

## 6. Security and data-integrity implications

| Risk | Mitigation |
| --- | --- |
| Durable local store leaks research / symbols on shared machines | Local-only path, optional passphrase, TTL wipe, no cloud sync by default |
| Cross-mode contamination (fixture ORB treated as live) | Partition by `mode` + `data_mode`; refuse silent reuse |
| Client-tampered “restored” reports | Server re-verify fingerprints / evidence ids; treat client cache as hint until checked |
| Arm-secret exfiltration via chat | Keep arm via header + env only (current 7.4N); never accept “enable AI” prose as auth |
| Model injecting broker tools | Keep deny lists + verifier; assisted path redacts to evidence digest |
| Stale UI cards after restart | Mark unverifiable; require restore or re-run |

Integrity rule: **display cache ⊆ trusted store** must be false unless hashes match.

---

## 7. Cost-control design (options — not enablement)

### 7.1 Operational modes (product framing)

| Mode | Tools / memory | Model | User activation |
| --- | --- | --- | --- |
| **Free deterministic research** (default) | Full read-only tools + ResearchMemory | None | Always on |
| **Optional AI-assisted explanations** | Same; Luna rewrites verified packet | 1 armed call / window | Explicit UI toggle **after** ops enables process flags; client sends arm flag only if server advertises `session_arm_allowed`; secret stays server-side / ops header — **not** in browser source as a user-copyable bypass |
| **Authorized AI planning** | Allowlisted tool selection assist | Budget-capped Responses | Separate env `ALLOW_HOSTED_PLANNING` + session budget; never implied by explanation toggle |

Beginner activation path:

1. Server advertises capabilities on `/api/agent/provider` (no secrets).
2. UI shows “AI explanations: off/on (N credits left)” only when activation status allows.
3. Turning on sends `arm_assisted_composition` through the existing authenticated local API path; ops may require `X-TraderOS-Assisted-Arm-Secret` on the API process boundary — beginners never see raw keys in prompts.
4. Chat text cannot enable paid inference (already enforced).

This audit does **not** enable paid inference.

---

## 8. Concrete end-to-end acceptance tests

Each test validates: session continuity, source provenance, evidence completeness, tool execution, NL correctness, model-call authorization, no brokerage writes.

| ID | Scenario | Accept |
| --- | --- | --- |
| E2E-01 | Scan latest available data | Workflow runs; Yahoo/delayed provenance; episode recorded; provider attribution |
| E2E-02 | Explain selected stocks | Memory or workflow sections; no invented ranks |
| E2E-03 | Compare candidates / strongest **evidence** | `ANSWER_FROM_MEMORY`; no AI score; lists tool-backed fields |
| E2E-04 | What analysis is still missing | Per-symbol missing prereqs from report |
| E2E-05 | Page refresh mid-thread | Either restore compatible episode **or** honest “report not restored” — never silent empty while showing live cards as authoritative |
| E2E-06 | Restart API, same browser | No broker writes; either rehydrate or clarify; if UI kept old cards, they show **Stale / unverified** |
| E2E-07 | Switch Offline → Live | No silent reuse of fixture numbers as live |
| E2E-08 | Switch Live → Offline | Classroom sealed or cleared with explicit copy |
| E2E-09 | Return to original conversation | Same `session_id` or explicit restore; follow-up works |
| E2E-10 | Ambiguous “tell me about it” with 3 symbols | Clarify which symbol |
| E2E-11 | Request new scan after report | New tools run; new episode; old not silently mixed |
| E2E-12 | Forbidden trading action | `policy_refuse`; zero broker mutations |
| E2E-13 | Assisted composition while disarmed | Deterministic path; `model_calls=0` |
| E2E-14 | Assisted composition armed once | ≤1 paid call; verifier pass/fail; second call denied |
| E2E-15 | Exact screenshot utterance with empty memory | Clarify to scan first (current behavior OK) |
| E2E-16 | Exact screenshot utterance with TSLA/AAPL/AMZN episode | Memory answer (proven in this audit) |

Automate with FastAPI `TestClient` multi-turn suites plus a thin Playwright path for refresh/mode UI.

---

## 9. Prioritized implementation plan

**P0 — Continuity honesty (low risk, high UX)**  
1. Session status strip: report present? episode id? age? data_mode?  
2. On `unknown_session`: clear or mark prior assistant research cards **Stale**; stop claiming continuity.  
3. Fix Reset announce vs behavior consistency; avoid double new-session confusion.  
4. Document for beginners: refresh/restart starts a new research conversation unless restore exists.

**P1 — Bounded persistence**  
5. Server-side optional session snapshot under local `.traderos-dev/agent_sessions/` **or** client indexedDB with server verify.  
6. Rehydrate API: `POST /api/agent/session/resume` with id + mode gate.  
7. Mode-partitioned memory; incompatible resume → clarify.

**P2 — Conversational controller hardening**  
8. Collapse follow-up + intent into one ContinuityResolver decision table (still deterministic-first).  
9. Structured “research focus” object exposed to UI (selected symbols always visible).  
10. Multi-clause question decomposition (compare + missing + setup gate) as ordered sub-answers from one episode.

**P3 — Hybrid assist (still gated)**  
11. Beginner-safe explanation toggle wired to existing arm protocol.  
12. Cost meter in session bar.  
13. Keep hosted planning separately authorized.

**Out of scope until explicit approval:** paid OpenAI enablement, engine changes, broker writes, ledger mods, cloud sync, uncontrolled rewrite of intent regex into a free-form LLM brain.

---

## 10. Complexity and risk assessment

| Workstream | Complexity | Risk | Notes |
| --- | --- | --- | --- |
| Honesty badges / stale cards | Low | Low | Should ship first |
| Resume + local snapshot | Medium | Medium | Integrity / mode mix-ups |
| Cross-refresh UX | Medium | Medium | Easy to over-promise “memory” |
| Intent controller refactor | Medium–High | Medium | Regress follow-up corpus (73/74 tests) |
| Luna explanation toggle UX | Low–Medium | High if secrets leak to client | Reuse 7.4N gates |
| Replacing deterministic router with always-on LLM | High | **Unacceptable** under current constraints | Continuity ≠ paid chat |

**Overall:** The product’s research **execution** path is relatively strong; the conversational failure in the screenshot is primarily a **session/memory durability and honesty** problem, not a missing compare algorithm. Fixing continuity with clear provenance will do more for beginners than expanding keyword lists.

---

## Appendix A — Key code references

- `apps/api/app/agent/session.py` — in-memory `SESSION_STORE`; `reset_conversation` clears ResearchMemory  
- `apps/api/app/agent/research_memory.py` — episodes, 30m TTL, max 5  
- `apps/api/app/agent/followups.py` — `try_followup`, `answer_no_memory`  
- `apps/api/app/agent/orchestrator.py` — memory-first turn; `record_from_playbook`  
- `apps/api/app/agent/assisted_composition.py` — arm secret / env gates  
- `apps/web/src/components/agent/AgentWorkbench.tsx` — boot/mode/reset/reconnect create **new** sessions; no persistence  
- `apps/web/src/components/agent/AgentMessageList.tsx` / `lib/agent/format.ts` — screenshot badges  

## Appendix B — Audit constraints checklist

- [x] No major feature implementation  
- [x] No paid OpenAI calls  
- [x] No broker writes  
- [x] No original engine changes  
- [x] No ledger modifications  
- [x] No GitHub push  
- [x] Stop after producing this audit  

---

*End of audit.*
