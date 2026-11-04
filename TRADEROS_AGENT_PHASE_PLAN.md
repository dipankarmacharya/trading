# TraderOS AI — Agent Phase Plan & Phase 6.0 Final Report

**Document type:** Phase 6.0 deliverable (architecture only).  
**Stop line:** Do **not** start Phase 6.1 in this workstream.  
**No GitHub push. No engine edits. No real/paper submit enablement. No mock ledger mutation.**

**Related:**  
[`TRADEROS_AGENT_ARCHITECTURE.md`](./TRADEROS_AGENT_ARCHITECTURE.md) · [`TRADEROS_AGENT_TOOL_MATRIX.md`](./TRADEROS_AGENT_TOOL_MATRIX.md) · [`TRADEROS_AGENT_ACCURACY_CONTRACT.md`](./TRADEROS_AGENT_ACCURACY_CONTRACT.md)

**Git baseline:** `608f249` — *TraderOS AI - Phase 5.5 stable baseline*  
**Engine:** `3d0f4ef` per `ENGINE_SHA.txt`

---

## A. Refined phase roadmap

| Phase | Name | Goal | Starts when |
| --- | --- | --- | --- |
| **6.0** | Architecture & tool audit | Docs + matrix + contracts (this delivery) | Done when docs accepted |
| **6.1** | Safe tool integration layer | Registry, sessions, playbooks, evidence bag — **no paid LLM required** | After 6.0 acceptance |
| **6.2** | Intelligent model-driven orchestration | Pluggable LLM mapper NL→playbook; hosted/local options | After 6.1 green |
| **6.3** | Conversational GUI | `/agent` chat + evidence drawer + deep links | After 6.1 (can parallel late 6.2) |
| **6.4** | Accuracy, failure & security evaluation | Golden fixtures + negative tests | After 6.1 verifier exists |
| **6.5** | E2E validation & beginner onboarding | User guide chapter + offline golden brief demo | After 6.3+6.4 |

**Refinement vs prompt:** 6.1 is explicitly **playbook-first** (codebase already has Analyze DAG + JobQueue; LLM is optional). 6.2 adds model routing only after tools are safe. This reduces cost/privacy risk on a local Mac app.

---

## B. Phase acceptance criteria

### 6.0 — Architecture

- [x] Tool matrix with CLI ↔ API ↔ UI ↔ safety class  
- [x] Architecture for registry, session, orchestrator, verifier, UI  
- [x] Evidence / accuracy contract  
- [x] Model options reviewed without selecting a paid vendor blindly  
- [x] Explicit prohibit list for S/X operations  
- [x] Branching note vs Phase 5.5 baseline  

### 6.1 — Safe tool integration (**IMPLEMENTED**)

- [x] Allowlisted registry + adapters (`apps/api/app/agent/`)  
- [x] HTTP: `/api/agent/registry`, `/tools/invoke`, `/playbooks/*`  
- [x] Playbooks: `market_scan`, `stock_analysis`, `research_summary`, `diagnostics`, `account_ticket_explain`  
- [x] Evidence records on every invoke  
- [x] Claim/fixture verification helper for TSLA reel  
- [x] S/X tools registered but **403** at invoke boundary  
- [x] Unit tests: `apps/api/tests/test_agent_phase61.py`  
- [x] Docs: `TRADEROS_AGENT_TOOL_REGISTRY.md`, `TRADEROS_AGENT_PLAYBOOKS.md`  
- **Deferred to 6.2+:** LLM session store / NL routing / chat UI  
- **Acceptance met:** Offline TSLA `stock_analysis` returns exact engine levels/qty/risk/fingerprint without LLM  

### 6.2 — Model orchestration (**IMPLEMENTED**)

- [x] `AgentLLM` interface (`apps/api/app/agent/llm/`)  
- [x] Providers: `deterministic` (default), `fake`, `ollama` (opt-in live), `openai`/`anthropic` (registered, hosted not wired live)  
- [x] Fallback to deterministic on provider outage / missing creds  
- [x] Session store + `/api/agent/session*` conversational API  
- [x] AnswerVerifier + structured fallback  
- [x] Docs: `TRADEROS_AGENT_ORCHESTRATION.md`, `MODEL_OPTIONS.md`, `EVALUATION.md`  
- [x] Tests: `apps/api/tests/test_agent_phase62.py`  
- **Acceptance met (with fake/deterministic):** NL “Analyze TSLA” offline → stock_analysis; fixture numbers verified; no paid key required  
- **Deferred:** user provider decision for live Ollama/hosted; chat GUI (6.3)

### 6.3 — Conversational GUI (**IMPLEMENTED**)

- [x] `/agent` page + sidebar **AI Assistant**  
- [x] Session create / message / reset / provider status  
- [x] Suggested beginner prompts; research card; expandable evidence  
- [x] Offline classroom vs live mode (fresh session on switch)  
- [x] Docs: `TRADEROS_AGENT_UI.md`, user guide + web README updates  
- **Acceptance:** Beginner can run offline TSLA brief from `/agent` without visiting every desk  
- Deep links to workbenches: optional follow-up (not required for acceptance)

### 6.4 — Eval suite (NOT STARTED)

- Golden offline brief fixtures locked  
- Negative tests N1–N7 from Accuracy Contract  
- CI job (local) runnable via unittest/pytest + web test if any  
- **Acceptance:** All negatives fail closed; golden matches fingerprints  

### 6.5 — Onboarding (NOT STARTED)

- `TRADEROS_USER_GUIDE.md` agent chapter  
- Scripted demo path Oct 19 reel  
- **Acceptance:** Beginner follows guide; understands PASS ≠ approve  

---

# Phase 6.0 Final Report

## 1. Complete tool integration matrix

See **[`TRADEROS_AGENT_TOOL_MATRIX.md`](./TRADEROS_AGENT_TOOL_MATRIX.md)** §§2–5.

Summary: all **11** original skills are already wrapped by FastAPI under `apps/api/app/main.py`, with UI routes in `apps/web/src/app/*` and nav in `apps/web/src/lib/nav.ts`. Charts, health, history, broker adapter, and mock ledger are app-owned additions.

## 2. Existing capabilities reusable directly

- `ToolRunner`, `WorkspaceLock`, `JobQueue` (`apps/api/app/tool_runner.py`, `lock.py`, `jobs.py`)  
- Scanner/TM async jobs + cancel  
- Trade chain: `POST /api/entry/check`, `/exit/plan`, `/budget/size`, `/risk/check`, `GET /api/plan`  
- News, analyst, alerts, congress wraps + latest snapshots  
- Tickets preview/show; historical isolate APIs  
- Broker status/preview; mock journal **reads**  
- Security helpers: symbol/path guards, paper posture, submit 403  
- Offline fixtures + `TOOL_CONTRACTS.md`  
- Analyze workbench as human-operated reference DAG  
- Envelope culture: what / why / data_used / unconfirmed  

## 3. Missing adapters and API contracts

| Missing (for agent) | Notes |
| --- | --- |
| `POST /api/agent/session` | Create/bind session |
| `POST /api/agent/message` | NL or playbook invoke |
| `GET /api/agent/session/{id}/evidence` | Evidence bag |
| `POST /api/agent/cancel` | Cancel jobs for session |
| Tool registry module | Allowlist + JSON Schema |
| Evidence serializer | Accuracy Contract schema |
| AnswerVerifier | Numeric entailment |
| Conversational UI | `/agent` |
| Optional `POST /api/desk/brief` | Could be playbook endpoint without chat |

**Not missing:** underlying skill HTTP wraps for research chain.

## 4. Tool side-effect and safety classifications

| Class | Examples | Phase 6 policy |
| --- | --- | --- |
| **R** | health, watchlist, plan get, charts, latest_*, tickets show, mock journal get | Allow |
| **W** | scanner jobs, entry/exit/budget/risk writes, TM run, news/analyst research, alerts check/add | Allow with intent + lock |
| **S** | tickets approve/decline/flatten/fill, alerts reset, mock submit/simulate-fill | **Default deny** |
| **X** | `POST /api/broker/submit`, shell, engine edits | **Never** |

## 5. Architecture for tool-driven conversational reasoning

See **[`TRADEROS_AGENT_ARCHITECTURE.md`](./TRADEROS_AGENT_ARCHITECTURE.md)**.

Core idea: **playbook DAG + evidence bag + verifier**; LLM optional for NL→playbook mapping only. Verdicts derived from engine fields (entry status, risk PASS/BLOCK, plan/size presence), never from model “conviction.”

## 6. Model provider options and costs/requirements

| Path | Requirements | Cost / privacy |
| --- | --- | --- |
| Playbook-only (6.1) | None | $0; full privacy |
| Local (Ollama/MLX) | Apple Silicon, ≥16GB RAM recommended | $0 infra; private |
| Hosted OpenAI/Anthropic/Google | API key in gitignored `.env`; API process only | Usage-based; data leaves machine unless vendor zero-retention |

**Do not assume Cursor subscription covers TraderOS agent calls.**  
Recommendation: ship 6.1 without paid dependency; add pluggable LLM in 6.2.

## 7. Evidence and numerical accuracy enforcement

See **[`TRADEROS_AGENT_ACCURACY_CONTRACT.md`](./TRADEROS_AGENT_ACCURACY_CONTRACT.md)**.

- Structured evidence records with engine SHA, as-of, freshness class  
- Claims must cite evidence_id + pointer  
- Verifier strips/fails hallucinated numbers  
- Contamination guards for sticky workspace files and hist/live ledgers  

## 8. Proposed UI and conversation workflow

1. User opens `/agent`, selects **Offline classroom** or **Live research**.  
2. Asks “What should I open?” or “Deep dive NVDA”.  
3. UI shows tool/job progress (reuse job poller patterns).  
4. Answer: verdict + bullets + unconfirmed + evidence drawer.  
5. Optional deep links to Analyze/Charts/Tickets.  
6. Follow-ups reuse **same bound symbol** until user changes chip (no silent symbol bleed).

Approve/submit actions are **not** offered in Phase 6 UI.

## 9. Phase-by-phase implementation (summary)

Already tabulated in §A–B above. **Next implementable phase is 6.1 only after explicit go-ahead.**

## 10. Risks, dependencies, unresolved decisions

| Item | Risk / decision |
| --- | --- |
| Sticky workspace artifacts | Multi-symbol briefs must be sequential + symbol checks |
| Long TM 10k replays | Latency; may use reduced replays for chat or cite latest only |
| Live Yahoo/SEC | Flaky net; offline mode mandatory for eval |
| SEC user-agent | Filings skip without `SEC_USER_AGENT` |
| Uncommitted local work | Symbol picker / favorites exist as WIP on branch `cursor/phase-3-unified-research` — commit or isolate before agent feature branch from `608f249` |
| Product decision | Whether Phase 7+ ever allows agent-assisted **confirm** for ticket approve / mock submit (not 6.x default) |
| Model choice | Deferred to 6.2 with user opt-in |
| Scope creep | DRL / TradingView / live submit explicitly out |

### Unresolved decisions (need human before 6.1)

1. Default chat mode: offline-first vs live-first?  
2. Max symbols in `desk_brief` shortlist (e.g. 3 vs 5)?  
3. Persist evidence under `trader/agent/` (gitignored) vs memory-only sessions?  
4. Feature branch name and whether to fold current picker WIP into baseline first?

---

## C. Explicit stop (updated after 6.3)

**Phase 6.1–6.3 complete** (registry, conversation API, Agent GUI).  

Do **not** start Phase **6.4** (eval suite expansion) until requested.  
Do **not** enable paid hosted inference until the user picks a provider in `TRADEROS_AGENT_MODEL_OPTIONS.md`.  
Do **not** push to GitHub unless asked.  
Do **not** enable real/paper brokerage submission.  
Do **not** alter saved mock / historical simulation ledgers for agent work.

## D. Phase 6.1 implementation report (final)

1. **Registry architecture:** `registry.py` metadata + `adapters.py` service calls + `permissions.py` hard deny + `routes.py` FastAPI.  
2. **Original skills represented:** 11.  
3. **Truly callable adapters:** all A_READ/B_RESEARCH entries with `callable=true` (see registry summary endpoint).  
4. **Read-only vs research:** A_READ vs B_RESEARCH as above.  
5. **Prohibited + tests:** C/X tools 403 — covered in `test_03_forbidden_broker_and_ticket_writes`.  
6. **Playbooks:** five named playbooks (see PLAYBOOKS.md).  
7. **TSLA fixture validation:** entry 364.18, stop 358.32, target 370.04, qty 8, risk 46.88, fingerprint `c38dc9bf3e621b26` — all matched.  
8. **Missing/error handling:** waiting entry → CONDITIONS_NOT_MET without plan; symbol mismatch → error envelope; unknown tool/playbook → 404.  
9. **Files:** `apps/api/app/agent/*`, `apps/api/tests/test_agent_phase61.py`, registry/playbooks docs, plan updates; `main.py` router include.  
10. **Automated tests:** 11 in `test_agent_phase61` (plus full suite run separately).  
11. **Engine integrity:** engine tree not modified; pin remains `3d0f4ef`.  
12. **Blockers for 6.2:** choose model provider; add session binding store; NL→playbook mapper; still no submit.  
13. **Readiness for 6.2:** **Yes** — tool layer is executable and tested; LLM can map intents onto `/api/agent/playbooks/run` without new engine access.

## E. Phase 6.2 implementation report (final) — see prior section

## F. Phase 6.3 implementation report (final)

1. **Pages/components:** `/agent` + `AgentWorkbench`, message list, composer, session bar, research card, evidence panel, suggested prompts, markdown renderer.  
2. **API integrated:** `provider`, `session` create/get/message/reset (typed in `lib/api/types.ts` + `api.agent*`).  
3. **Suggested prompts:** 7 beginner questions (`lib/agent/prompts.ts`) mapped to deterministic intents.  
4. **Evidence UI:** expandable tools/evidence/warnings; **Verified** only when `turn.verified===true`.  
5. **Freshness:** historical fixture banner + classroom mode chip; mode switch creates a fresh session.  
6. **Concurrency:** AbortController + generation counter; Send disabled while in flight.  
7. **Browser tests (performed):** session create; Explain TraderOS; TSLA fixture (364.18/358.32/370.04/8/46.88/`c38dc9bf3e621b26`); entry + risk follow-ups; NVDA switch (SYMBOL NVDA, no level bleed); unsupported moon question; diagnostics; reset; mobile 390×844; expired session API `404 unknown_session`. Screenshots: `.traderos-dev/screenshots/`. API transcript: `.traderos-dev/agent63-api-transcript.json`.  
8. **Tests:** typecheck OK; lint OK (pre-existing SymbolPicker a11y warn); helpers OK incl. agent; build OK; agent 22; API 204; engine 315; integrity pin OK.  
9. **Limitations:** no desk deep-link drawer yet; deterministic provider only; live Yahoo still requires network when mode=live.  
10. **Ready for 6.4:** Yes.

## E2. Phase 6.2 notes (retained)

1. **Architecture:** SessionCtx → AgentLLM.plan → allowlisted playbook/tool execute → AnswerVerifier → beginner answer.  
2. **Providers supported:** `deterministic` (default), `fake` (eval), `ollama` (opt-in live), `openai`/`anthropic` (registered; hosted live deferred).  
3. **Provider selection still required** for live Ollama or paid hosted — see `TRADEROS_AGENT_MODEL_OPTIONS.md`.  
4. **Tool-calling:** NL maps to Phase 6.1 playbooks/tools; engine outputs authoritative.  
5. **Context:** bound symbol + offline/live mode; symbol switch clears sticky calculated values.  
6. **Verification:** `verifier.py` rejects ungrounded numbers / mutation language; structured fallback.  
7. **Security tests:** forbidden approve/submit/fill/cancel refused; ledger byte-compare in tearDown.  
8. **Tests:** 11 in `test_agent_phase62`; full API suite 204; engine 315; integrity pin OK.  
9. **Gaps:** alert mutate still denied; entry `watch` not exposed; live hosted HTTP not enabled.  
10. **Readiness for 6.3:** **Yes** — conversational API ready for a chat GUI; still no submit.
