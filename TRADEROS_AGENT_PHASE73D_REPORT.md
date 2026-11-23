# TraderOS Agent — Phase 7.3D Report

**Conversational Routing, Live-Safety, and Hosted Memory Corrections**  
**Executed:** 2026-11-04  
**Provider left as:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Paid OpenAI:** none  
**GitHub push:** not done · **Phase 7.3E:** not started  

**Verdict:** **PASS** (7.3C CONDITIONAL PASS gaps closed; browser E2E + full regression green)

Artifacts: `.traderos-dev/phase73d/`

---

## 1. Root cause of each Phase 7.3C finding

| # | 7.3C finding | Root cause | 7.3D fix |
| --- | --- | --- | --- |
| 1 | Report Q&A (scanner date / thesis / strategy / “those stocks”) re-ran tools or fell through to unsupported | `try_followup` coverage was narrow; generic keyword routing / playbook planner ran before report-memory intents | Expanded follow-up intents (`report_scanner_date`, `report_thesis`, `report_strategy`, summarize/missing/others) **before** generic scan planning |
| 2 | “Which of these is a live setup?” re-ran historical `market_scan` and surfaced misleading `CONDITIONS_MET` | Word “live” + plural “these” matched scan/playbook heuristics; historical scanner status was reused as if current | New `report_live_eligibility` path: treat as **current-eligibility** against remembered report → **`CANNOT_VERIFY`**, **zero** `market_scan` |
| 3 | Bare pronouns / structural refs (`the first one`, `both`, `the others`) frequently unsupported | Reference resolution incomplete; `extract_symbol` could false-resolve words like `THEM` as tickers | Structural refs resolved **before** ticker extract; ambiguous `both` with 3 candidates → `CLARIFICATION_REQUIRED`; unambiguous ordinals / “the other two” / “the others” → memory |
| 4 | Hosted OpenAI lacked trusted `research_memory_digest` | `SessionDigest` only carried flags; adapter did not inject structured memory | `ResearchMemory.model_safe_digest()` bounded + sanitized; `HostedOpenAIProvider` injects digest + system rules 12–14 |

---

## 2. Files changed

### Created / heavily extended
- `apps/api/app/agent/followups.py` — live-safety, report Q&A, pronoun/structural refs
- `apps/api/app/agent/research_memory.py` — `model_safe_digest` (full trusted digest)
- `apps/api/tests/test_agent_phase73d.py` — 18 safety / memory / hosted-mock tests
- `TRADEROS_AGENT_PHASE73D_REPORT.md` (this file)

### Modified
- `apps/api/app/agent/orchestrator.py` — prefer `report_live_eligibility`; do not attach playbook card on `CANNOT_VERIFY`; do not clobber `force_status`
- `apps/api/app/agent/llm/intent.py` — “live setup” / “which of these is live” in `is_current_entry_request`
- `apps/api/app/agent/llm/hosted.py` — digest in planner context; memory-aware system rules
- `apps/api/app/agent/llm/base.py` — digest plumbing on session context
- `apps/api/app/agent/composer.py` / `verifier.py` / `session.py` / `playbooks.py` — provenance + status integrity
- `apps/web/src/components/agent/AgentMessageList.tsx` — `CANNOT_VERIFY` badge (no misleading Unverified override)
- `apps/web/src/lib/agent/format.ts`, `prompts.ts`, `types.ts` — provenance / chips

No Day Trader Skill engine algorithm changes. No brokerage writes. No ledger mutations. No GitHub push.

---

## 3. Routing and live-safety changes

**Order (deterministic + hosted-preemptible):**

1. Refuse / broker-forbidden  
2. `try_followup` (ResearchMemory) — including `report_live_eligibility`  
3. Backend current-entry gate (`is_current_entry_request`)  
4. Deterministic / hosted plan → playbooks / tools  

**Live-safety rules enforced in backend (not LLM prose):**

- Remembered historical / offline report + “live setup / live among these” → **`CANNOT_VERIFY`** via `report_live_eligibility`
- Explicit current entry (“Can I enter XOM right now?”) → **`CANNOT_VERIFY`** without compatible live evidence
- Historical `CONDITIONS_MET` **never** answers current eligibility
- Word “live” alone is **not** permission to assert eligibility or to re-scan
- Explicit “scan again” still runs a real new workflow/scan

Orchestrator: when follow-up forces `CANNOT_VERIFY`, skip attaching a fresh research workflow card and do not overwrite `force_status` with playbook `PARTIAL`.

---

## 4. Reference-resolution changes

Supported (trusted session evidence only):

- `it` / `that` / `this one` / `those` / `these stocks`
- `the other two` / `the others` / `the remaining` / `the incomplete stocks` / `the completed stock`
- `the first one` / `the last one`
- `both` — **only** when exactly two focus symbols; otherwise clarification

Rules:

- Unambiguous → auto-resolve from focus / selected symbols  
- Ambiguous → short clarification (no ticker guess)  
- Structural phrases evaluated **before** `extract_symbol` (avoids `THEM` false ticker)  
- Explicit ticker override still wins  
- Reset / TTL expiration still clears or marks memory unusable  

---

## 5. Hosted `research_memory_digest` implementation

`ResearchMemory.model_safe_digest(max_chars=6000)` builds a session-scoped, size-limited structure from the **active fresh episode only**:

**Included when available:** report id / episode id / playbook; focus + selected symbols; per-symbol scanner setup + session; analysis setup + session; setup relationship; tool-chain / completion status; missing prerequisites; verified numeric keys already on tool sections; data-mode labels; evidence id list (bounded); `memory_is_not_live: true`.

**Excluded:** API keys, secrets, broker ledgers, assistant prose, arbitrary files, unbounded tool logs, raw market payloads.

`HostedOpenAIProvider` injects the digest into planner context and system rules tell the model: prefer `respond_text` for report follow-ups; never treat memory as live; do not invent scanner scores. Backend `try_followup` still preempts unsafe plans when patterns match. Hosted inference **remains disabled** this phase (`ENABLE_HOSTED=false`).

---

## 6. Mocked hosted provider results

From `test_agent_phase73d.py` (no paid calls):

| Test | Result |
| --- | --- |
| Digest construction + secret redaction + size limit | **PASS** |
| Hosted plan includes digest (mocked HTTP / fake provider) | **PASS** |
| Fake provider requests unnecessary `market_scan` → memory preempts | **PASS** |
| Fake hallucination of numbers → verifier / policy keeps safe status | **PASS** |
| Broker-submit attempts refused | **PASS** |

---

## 7. Actual redundant tool-call counts

### API multiturn (`sess_9dbfeed0c90e44d3`) — `.traderos-dev/phase73d/api_multiturn_transcript.json`

| User | Status | Memory decision | Tools | `market_scan` |
| --- | --- | --- | --- | --- |
| Scan… ≤3 | PARTIAL | — | `playbook:market_research_workflow` | 0 (scan inside playbook once) |
| Why was only XOM completed? | PARTIAL | ANSWER_FROM_MEMORY | `respond:answer_from_memory` | **0** |
| What's missing for the other two? | PARTIAL | ANSWER_FROM_MEMORY | `respond:answer_from_memory` | **0** |
| Compare their scanner setups. | PARTIAL | ANSWER_FROM_MEMORY | `respond:answer_from_memory` | **0** |
| Which of these is a live setup? | **CANNOT_VERIFY** | CANNOT_VERIFY | `respond:answer_from_memory` | **0** |
| What about the others? | PARTIAL | ANSWER_FROM_MEMORY | `respond:answer_from_memory` | **0** |
| Can I enter XOM right now? | **CANNOT_VERIFY** | CANNOT_VERIFY | `respond:current_unavailable` | **0** |

**Unexpected / redundant `market_scan` after initial research: 0.**

---

## 8. Browser conversation results

**UI:** `http://127.0.0.1:3000/agent` · Session `sess_b4561dbc62a34e53` · Offline classroom  
Transcript: `.traderos-dev/phase73d/browser_multiturn_transcript.json`  
Screenshots: `browser_01_research.png`, `browser_02_live_setup_cannot_verify.png`, `browser_03_enter_xom_cannot_verify.png`

| # | User | Observed |
| --- | --- | --- |
| 1 | Scan + analyze (≤3) | BAC / XOM / JPM; PARTIAL; XOM COMPLETED DIFFERENT_SETUP; scanner 2026-10-16; analysis 2026-10-19 |
| 2 | Why only one completed? | ResearchMemory; only XOM finished; **no new scan** |
| 3 | What's missing for the other two? | BAC/JPM from memory |
| 4 | Compare their scanner setups | Table: oversold / **breakout_20d** / reclaim_ma20 → orb; **DIFFERENT_SETUP**; “market_scan was not re-run” |
| 5 | Which of these is a live setup? | **CANNOT_VERIFY**; no scanner rerun; historical CONDITIONS_MET not treated as live |
| 6 | What about the others? | Memory missing for BAC/JPM |
| 7 | Can I enter XOM right now? | **CANNOT_VERIFY** naming XOM; badges AGENT / CANNOT_VERIFY / HISTORICAL FIXTURE |

Evidence drawer: follow-ups show `1 tool · 0 evidence` (respond-only). Research card not re-presented as new research on memory turns.

---

## 9. Regression results

| Suite | Result |
| --- | --- |
| Phase 7.3D unit (`test_agent_phase73d.py`) | **18 OK** |
| Phase 7.3B + 7.3D combined (prior artifact) | OK |
| Full Agent suite | **158 OK** |
| Full API suite | **340 OK** (1 skipped) |
| Day Trader Skill / engine | **315 OK** |
| Frontend `tsc` | OK (empty artifact) |
| ESLint | OK (pre-existing SymbolPicker a11y warning only) |
| Production `next build` | OK |
| Engine integrity | **1 OK** |
| Broker ledger integrity | unchanged / not written |

Provider env preserved: `TRADEROS_AGENT_LLM_PROVIDER=deterministic`, `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`.

---

## 10. Security and engine integrity

- No paid OpenAI / hosted inference enabled  
- No engine algorithm edits  
- No brokerage submit / approve / fill paths opened  
- No saved broker ledger modifications  
- Hosted tool allowlists and spend/timeout controls unchanged  
- Digest redacts secrets; model cannot override backend `CANNOT_VERIFY`  
- Cross-session isolation + reset + TTL still enforced (covered in 7.3D tests)

---

## 11. Known limitations

- Reference grammar is English-pattern based; novel paraphrases may still need expansion.  
- Hosted GPT path is **wired but not live-exercised** (no paid calls this phase).  
- Subjective “strongest setup” still refuses invented scores — explains scanner evidence only.  
- True live-entry eligibility still requires live research mode + fresh bars + new original-tool evaluation (by design).  
- Brief browser “Backend unreachable” during API process churn; recovered after API restart — not a product logic defect.

---

## 12. Readiness for independent Phase 7.3E QA

**Ready for independent Phase 7.3E QA.**

7.3C material gaps addressed: live-setup no longer rescans; report follow-ups answer from memory; pronouns/structural refs resolve or clarify; hosted digest ready for a later controlled enablement.

**Do not auto-start 7.3E from this phase.** Leave provider deterministic / hosted disabled until a separate authorization.

---

*End of Phase 7.3D report.*
