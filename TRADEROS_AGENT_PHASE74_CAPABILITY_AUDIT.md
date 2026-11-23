# TraderOS Agent — Phase 7.4A Capability Audit

**Audit date:** 2026-11-05  
**Scope:** Code-verified inventory after accepted Phase 7.3 (incl. 7.3G live gpt-6-luna five-message test)  
**Method:** Inspect orchestrator, ResearchMemory, OpenAI adapter, playbooks, registry, adapters, GUI, engine skills — not report claims alone  
**Provider under audit:** `deterministic` · hosted **disabled**  
**Paid OpenAI this phase:** **none**  
**Ledger / engine mutations:** **none** · **GitHub push:** none · **Implementation:** none  

**Long-term goal under evaluation:**  
A beginner-friendly research assistant that understands natural instructions, operates original Day Trader Skill tools, investigates stocks, discusses evidence, and explains results accurately without requiring the user to operate every screen.

---

## 1. Phase 7.3 baseline (confirmed in code + 7.3G)

| Capability | Status |
| --- | --- |
| `market_research_workflow` (scan → ≤3 unique → isolated analysis) | **Implemented** + live-verified (7.3G M1) |
| ResearchMemory session episodes + follow-up Q&A | **Implemented** + live-verified (7.3G M2–M4) |
| Bare pronouns / structural refs (7.3F) | **Implemented** (unit + browser) |
| Live-eligibility fail-closed (`CANNOT_VERIFY`) | **Implemented** + live-verified (7.3G M5) |
| Zero unnecessary follow-up scanner reruns | **Confirmed** in 7.3G |
| AnswerVerifier + DIFFERENT_SETUP / no false thesis confirm | **Implemented** |
| Hosted OpenAI Responses planning (opt-in) | **Implemented**; default off; 7.3G used **1** Responses call |
| Deterministic rollback after hosted window | **Confirmed** |
| Brokerage mutation via Agent | **Prohibited** (registry C/X + intent refuse) |

Current listener (post-7.3G): `deterministic` / `intent-router-v1`. Agent suite rechecked this audit: **182 OK**.

---

## 2. Confirmed implemented capabilities

### Research execution (trusted backend)

- Daily / ORB market scan via original scanner adapters  
- Single-symbol ORB chain: entry → exit → budget → risk (`stock_analysis`)  
- Multi-symbol capped workflow with isolation workspaces  
- News / SEC analyst / congress research summary playbook  
- Time Machine latest (and run adapter exists)  
- Alerts list / clock (read)  
- Diagnostics (health, workspace, tools, history)  
- Read-only tickets / mock account / journal explain playbook  

### Conversation / safety

- Deterministic intent router + hosted planner (allowlisted playbooks/tools)  
- ResearchMemory reuse for report Q&A, compare, missing, why-completed, structural refs  
- Current vs historical gates (`CANNOT_VERIFY`)  
- Forbidden-action refuse (approve/submit/cancel/fill/ledger reset/shell)  
- Soft session spend guard + model/tool call caps (when hosted enabled)  
- Beginner GUI: suggested prompts, workflow card, evidence panel, follow-up chips  

### What the Agent is *not*

- Not a discretionary trading brain or scoring model  
- Not an order router  
- Not a replacement for every dedicated UI page (charts/planner still richer elsewhere)  
- Not “fully autonomous multi-domain research” for arbitrary English combinations (see §4–5)

---

## 3. Full original 11-tool coverage matrix

Legend: **App** = skill present in engine/API health · **Reg** = agent registry · **Call** = callable adapter · **PB/WF** = used inside a playbook/workflow · **NL** = reachable via deterministic NL (or hosted allowlist) · **Test** = covered by agent/API tests (mocked/offline; not claiming live Yahoo for all) · **Notes**

| # | Day Trader Skill | App | Reg | Call | PB/WF | NL path | Verified in agent tests | Agent gaps / restrictions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | **trader-scanner** | Y | `scanner_daily`, `scanner_orb`, history/universe/watchlist | Y | `market_scan`, `market_research_workflow` | Strong (“scan…”, workflow phrasing) | Strong (6.1–7.3, 7.3G) | ORB scan less prominent in NL than daily |
| 2 | **trader-entry** | Y | `entry_check` | Y | `stock_analysis`, workflow | Via analysis / workflow | Strong | Offline fixture path strongly TSLA-wired for bare offline analysis |
| 3 | **trader-exit** | Y | `exit_plan`, `plan_get` | Y | `stock_analysis`, workflow | Via analysis (not standalone NL “plan my exits”) | Strong | Standalone exit NL weak |
| 4 | **trader-budget** | Y | `budget_size` | Y | `stock_analysis`, workflow | Via analysis | Strong | Standalone sizing NL weak |
| 5 | **trader-risk** | Y | `risk_check` | Y | `stock_analysis`, workflow | Explain-risk educational + analysis | Strong | `risk_config_mutate` **denied** |
| 6 | **trader-timemachine** | Y | `timemachine_run`, `timemachine_latest` | Y | Optional in analysis/workflow | NL often → **`timemachine_latest` only** | Partial | “Fresh backtest/run” still maps to latest; hosted allowlist = latest only |
| 7 | **trader-news** | Y | `news_check`, `news_latest` | Y | `research_summary` | Headlines / news keywords | Good | Combined “scan + news” often misroutes to summary only |
| 8 | **trader-analyst** | Y | `analyst_research`, `analyst_latest` | Y | `research_summary` | Via research_summary (with news) | Good | Rarely requested alone in suggested UX |
| 9 | **trader-pelosi** (congress) | Y | `congress_research`, `congress_latest` | Y | `research_summary` (include_congress) | Congress/Pelosi keywords | Good | Not in ResearchMemory episodes |
| 10 | **trader-alerts** | Y | `alerts_list`, `alerts_clock` | Y (read) | Direct tool | “list alerts” | Partial | **Add/from_plan/reset** C_SENSITIVE denied; “add alert” may still hit `alerts_list` (read) instead of clear refuse |
| 11 | **trader-broker** | Y | status / mock account / journal / tickets preview/show | Y (read) | `account_ticket_explain` | Ticket/journal/account phrases | Partial | All approve/submit/cancel/fill/simulate **denied**; some ticket phrasings still `unsupported` |

**Registry totals (code):** 51 registered · **32 callable** · **19 denied** (C_SENSITIVE / X_FORBIDDEN).  
**All 11 original skills are represented** in the registry. Representation ≠ full NL autonomy.

**Hosted OpenAI allowlist (narrower than callable set):**  
Playbooks: `market_scan`, `stock_analysis`, `research_summary`, `diagnostics`, `account_ticket_explain`, `market_research_workflow`.  
Direct tools: `timemachine_latest`, `alerts_list` only.

---

## 4. Missing capabilities (honest)

1. **Composite NL orchestration** — “scan then news for winners”, “analyze AAPL with news and risk” currently collapse to a *single* intent (`research_summary` observed), not a sequenced multi-playbook plan.  
2. **ResearchMemory coverage** — episodes only for `market_research_workflow` / `stock_analysis` / `market_scan`. News/analyst/congress/diagnostics/tickets answers are not first-class memory follow-ups.  
3. **Time Machine run vs latest** — NL + hosted favor `timemachine_latest`; fresh `timemachine_run` under-exposed.  
4. **Standalone exit/budget/risk NL** — available only inside analysis chains.  
5. **Alerts mutation** — correctly blocked; refusal UX for “add/reset alerts” not always explicit.  
6. **Ticket NL brittleness** — “Explain my paper account and tickets” works; “What tickets do I have?” / “Show paper broker status” can fall through to unsupported.  
7. **Offline multi-symbol fixtures** — classroom offline stock_analysis without explicit offline path still TSLA-centric.  
8. **Model-assisted composition** — `compose_answer` exists but 7.3G used engine/memory drafts; beginner prose quality still largely deterministic templates.  
9. **Cross-session / long-horizon memory** — session-scoped only (by design).  
10. **Live current-market research** — gates exist; full live multi-turn quality beyond CANNOT_VERIFY not productized as a beginner path.

---

## 5. Conversational intelligence audit

| Area | Assessment | Primary mechanism |
| --- | --- | --- |
| Natural instructions (known playbooks) | **Good** for scan/analyze/workflow/news/diagnostics | Deterministic intent + hosted allowlist |
| Multi-step single utterance | **Weak** when domains combine | One primary intent wins |
| Follow-ups on research reports | **Strong** (7.3F/G) | ResearchMemory `try_followup` **before** model |
| Context-dependent tool selection | **Mixed** — excellent after workflow; rigid before | Backend memory vs keyword router |
| Comparisons | **Good** for remembered report; weak cold “compare A vs B” | Memory compare vs scan intent |
| Numerical explanations | **Safe** — templates + verifier | Backend composer / AnswerVerifier |
| Unsupported questions | **Partial** — help text; sometimes wrong playbook | Intent fallthrough |
| Refresh / rescan | **Supported** (“scan again”) | Explicit patterns return `None` from followup |
| Historical/current | **Strong** fail-closed | Backend gates |
| Ambiguity / clarification | **Good** for multi-symbol pronouns/structural | Followups |
| Provider failure | **Fallback to deterministic** | Hosted error paths (unit-tested) |

### Where it still feels like a menu / router

- Suggested prompts dominate discovery; free-form English outside those shapes is uneven.  
- Keyword priority (news/congress before analysis) can steal “analyze X with news”.  
- Cold comparisons and ticket phrasings expose router edges.  
- Hosted model is constrained to the same playbook menu — flexibility is in *wording*, not in inventing new tool graphs (correct for safety; limiting for “assistant” feel).

### Responsibility split (must stay explicit)

| Layer | Role |
| --- | --- |
| OpenAI Responses (when enabled) | Plan playbook/tool choice; optional compose wording |
| Deterministic intent | Default planner; always available fallback |
| Trusted backend tools/playbooks | All numbers, statuses, fingerprints |
| ResearchMemory + followups | Report Q&A without re-execution |
| Backend gates | Current-entry / offline conflicts → `CANNOT_VERIFY` |
| AnswerVerifier | Reject invented numbers / false thesis / forbidden claims |
| Deterministic composer | Authoritative narration templates |

---

## 6. Research completeness (combinations)

| Request pattern | Today | Gap | Cost note | Work |
| --- | --- | --- | --- | --- |
| Scan + analyze ≤3 + entry/risk | **Supported** workflow | — | 1 hosted plan + heavy local tools | Maintain |
| Follow-ups on that report | **Supported** memory | — | Usually **$0** OpenAI | Maintain |
| Scan + news on selected | **Missing orchestration** | Misroutes to news-only | Would need sequenced PB | New planner stage |
| Analysis + news + SEC | Partial (summary vs analysis exclusive) | Hybrid playbook or staged plan | Extra tool latency | Medium |
| Analysis + Time Machine run | Optional flag in analysis; NL weak | Expose `timemachine_run` safely | Local CPU | Small–medium |
| Congress + symbol research | Congress summary path | Memory + symbol binding | Low | Small |
| Alerts read | Supported | Mutation blocked (OK) | — | Clarify refuse |
| Tickets / broker read-only | Playbook exists | NL coverage | — | Intent expand |
| Live entry now | **CANNOT_VERIFY** offline | Live mode product path | Paid + live data risk | Separate gated stage |
| Alerts write / broker write | **Prohibited** | Must stay prohibited | — | No change |

No new trading strategies or AI scores should be introduced to “fill” these gaps.

---

## 7. Model-assisted explanations — recommendation

| Approach | Pros | Cons |
| --- | --- | --- |
| A. Deterministic summary only | Safest, free, reproducible | Can feel stiff / menu-like |
| B. Model prose from raw tools | Flexible | High hallucination risk |
| C. **Hybrid per-intent composition** (recommended) | Clarity where needed; verifier remains hard gate | Needs sanitized digests + paid auth for live tune |

**Recommended:** Keep planning + ResearchMemory backend-preempted. Expand **optional** `compose_answer` only for intents that already have trusted evidence digests (workflow result, stock_analysis, memory answers), with AnswerVerifier fail-closed and **no** ability to override `CANNOT_VERIFY`, invent tools, merge DIFFERENT_SETUP, or rebrand historical as current. Default local mode remains deterministic narration.

---

## 8. Operating constraints (Intel Mac / local)

| Constraint | Observation |
| --- | --- |
| Local tool latency | Workflow (scan + ≤3 analyses) is the heavy path; follow-ups are milliseconds |
| Hosted latency | 7.3G M1 ~7–8s including tools; pure model plan portion modest |
| Tokens / budget | 7.3G: 1597 in / 45 out / ~$0.00018; soft `$0.02` ample for single plan |
| ResearchMemory | Session TTL; not durable; digest size bounded for hosted |
| Timeouts | Hosted default ~60s; workflow can approach that under load |
| Keepalive | Managed API restart required after provider flips; `dev-start.sh` idempotent |
| Paid spend | Must stay opt-in; process env budget must override `.env` |

**This audit did not raise paid budgets or enable hosted inference.**

---

## 9. Beginner UX evaluation

| Question | Can a beginner tell? | Notes |
| --- | --- | --- |
| What was investigated? | **Mostly yes** | Workflow card + markdown |
| Which tools ran? | **Partial** | Buried in “Technical details” |
| Historical vs current? | **Yes** if badges/mode read | Classroom callouts present |
| Unverified / partial? | **Yes** | PARTIAL / CANNOT_VERIFY badges |
| Why partial? | **Yes** on workflow | Missing prerequisites listed |
| How to follow up? | **Yes** after workflow | Chips + 7.3 memory |
| What agent cannot do? | **Partial** | Stated in overview; not always on refuse edges |

**Focused UX improvements (not a redesign):**

1. Always show a one-line “Tools used / Reused report / No new scan” strip.  
2. Persist “Historical classroom — not live” on memory answers.  
3. Expand suggested prompts for tickets, Time Machine, congress (honest capabilities).  
4. On unsupported, offer 2–3 closest *capability* chips instead of dead-end help.  
5. Clarify alert-add → “I can list alerts; adding alerts is blocked for the agent.”

---

## 10. Security and numerical accuracy risks (residual)

| Risk | Severity | Mitigation today | Residual |
| --- | --- | --- | --- |
| Invented prices / fingerprints | High | Verifier + tool authority | Hosted compose must stay gated |
| Historical as live | High | Backend CANNOT_VERIFY | Live mode misuse |
| False scanner thesis confirm | High | DIFFERENT_SETUP rejection | Keep |
| Broker mutation | High | Deny list | Never expand without new phase |
| Wrong playbook from NL | Medium | Tests + followups | Composite intents |
| Cost overrun | Medium | Session soft guard | Not provider hard cap |
| Prompt injection via news/user | Medium | System rules + allowlist | Ongoing |

---

## 11. Verdict for the long-term goal

**Progress:** The Agent is a credible **research workflow + evidence discussion** assistant for the scan→analyze≤3 loop, with strong safety and memory follow-ups — proven in controlled live gpt-6-luna use.

**Gap vs goal:** It is **not yet** a general beginner assistant that fluidly combines all 11 skills from arbitrary natural language. Outside the workflow/memory island, behavior is still largely an **intent menu** over playbooks.

**Recommended next implementation stage:** see `TRADEROS_AGENT_PHASE74_ROADMAP.md` → **Stage 7.4B (proposed): Composite research planning + memory/UX polish** (no paid calls required for core delivery).

---

## Stop

Phase 7.4A audit only. No code changes. No paid OpenAI. Provider left deterministic / hosted disabled.
