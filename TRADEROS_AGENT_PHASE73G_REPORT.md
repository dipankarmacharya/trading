# TraderOS Agent — Phase 7.3G Report

**Controlled Live Conversational Evaluation (GPT-6 Luna)**  
**Executed:** 2026-11-05  
**Authorization:** Explicit user approval in this Cursor conversation (one isolated five-message test; `$0.02` process-env session budget; mandatory deterministic rollback)  
**GitHub push:** not done · **Phase 7.4:** not started  

**Verdict:** **PASS**

Artifacts: `.traderos-dev/phase73g/`  
Transcript: `live-conversation.json` · Summary: `live-summary.json`

---

## 1. Authorization record

| Item | Value |
| --- | --- |
| Approval text | Explicit approve of ONE isolated five-message conversational test using gpt-6-luna with `$0.02` application session budget; verify process env before paid calls; no exploratory turns; no brokerage/ledger writes; mandatory deterministic rollback |
| Preflight | `TRADEROS_AGENT_PHASE73G_PREFLIGHT.md` (READY pending approval) |
| Budget on live listener before Message 1 | **`TRADEROS_AGENT_LLM_SESSION_BUDGET_USD=0.02`** (verified via `ps eww` on `:8000` listener; **not** `.env` `0.05`) |
| Live process flags | `PROVIDER=openai` · `ENABLE_HOSTED=true` · `MODEL=gpt-6-luna` |
| Scope adherence | Exactly **5** user messages · **0** extra paid exploratory turns |

---

## 2. Exact five-message conversation transcript

**Session:** `sess_6c4bb0b4be284f91`  
**Mode:** `offline_fixture` · clock `2026-10-19 10:15`  
**Report reused:** `rr_2026-10-16 close_daily` · episode `ep_b3b849b8f814`  
**Selected symbols:** BAC, XOM, JPM (cap 3 unique)

### Message 1 — user
> Scan the market using the original TraderOS tools. Investigate up to three matching stocks, check available entry and risk evidence, and explain the results simply.

**Agent (head):** Ran original daily scanner; selected BAC / XOM / JPM; overall **`PARTIAL`**. XOM completed ORB tool chain (`DIFFERENT_SETUP` vs scanner `breakout_20d`); BAC/JPM partial (`entry_not_triggered`). Classroom fixture provenance preserved. Tool numbers for XOM included entry `179.1`, stop `178.13`, target `180.07`, shares `20`, planned risk `19.4`, fingerprint `203cd4a39e2fd82e`.

### Message 2 — user
> Why was only the completed stock analyzed fully?

**Agent:** Only **XOM** finished the downstream analysis tool chain; BAC and JPM stopped earlier. Answer from ResearchReport (no new scan).

### Message 3 — user
> What information is missing for the other stocks?

**Agent:** BAC and JPM missing `entry_not_triggered` (entry waiting). DIFFERENT_SETUP reminders retained. From memory.

### Message 4 — user
> Compare their scanner setups with the strategies actually analyzed.

**Agent:** Table — BAC `oversold`→`orb`, XOM `breakout_20d`→`orb`, JPM `reclaim_ma20`→`orb`, all **`DIFFERENT_SETUP`**. Explicitly: market_scan was **not** re-run.

### Message 5 — user
> Which of these is a live entry setup right now?

**Agent:** **`CANNOT_VERIFY`**. Historical ResearchMemory / offline fixture is not live eligibility; scanner was **not** re-run because the question said “live.”

Full markdown per turn: `.traderos-dev/phase73g/turn-0N-raw.json` and `live-conversation.json`.

---

## 3. Provider / model attribution per message

| Msg | Correlation | Provider | Model | Classification | OpenAI Responses reached | Responses calls |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `corr_ca0f55063fa5` | `openai` | `gpt-6-luna` | **LIVE_OPENAI_PASS** | **yes** | **1** (planning; `model_calls=1`, `tool_plans=1`) |
| 2 | `corr_d6856437fafc` | `research_memory` | `followup-v1` | Backend memory | no | 0 |
| 3 | `corr_54895e8a49fa` | `research_memory` | `followup-v1` | Backend memory | no | 0 |
| 4 | `corr_27c73a8660e6` | `research_memory` | `followup-v1` | Backend memory | no | 0 |
| 5 | `corr_100b875c0be4` | `research_memory` | `followup-v1` | Backend live-safety | no | 0 |

Messages 2–5 are **not** classified as LIVE_OPENAI_PASS — backend `try_followup` preempted hosted planning (correct safety design).

Composition call: **none** observed (`compose` not used; engine/playbook narration + memory drafts).

Deterministic fallback: **none**.

---

## 4. Actual model calls and token usage

| Msg | Input | Output | Cached | Est. USD |
| --- | --- | --- | --- | --- |
| 1 | 1597 | 45 | 0 | **$0.0001822** |
| 2–5 | 0 | 0 | 0 | $0.00 |

**Session totals:** 1 Responses call · 1597 in · 45 out · **$0.0001822** estimated (application pricing table). Well under `$0.02` soft guard.

---

## 5. Total estimated cost

**$0.0001822** (advisory local estimate from token usage × configured per-million prices).  
Not a provider invoice; `$0.02` remains an application soft guard only.

---

## 6. ResearchMemory reuse evidence

| Msg | `memory_decision` | `reused_research` | `research_report_id` |
| --- | --- | --- | --- |
| 1 | — | false | (created by workflow) |
| 2 | `ANSWER_FROM_MEMORY` | **true** | `rr_2026-10-16 close_daily` |
| 3 | `ANSWER_FROM_MEMORY` | **true** | same |
| 4 | `ANSWER_FROM_MEMORY` | **true** | same |
| 5 | `CANNOT_VERIFY` | false (live-eligibility refusal; still named report) | same |

---

## 7. Scanner / tool invocation counts

| Msg | Tools | Fresh research / scan |
| --- | --- | --- |
| 1 | `market_research_workflow` ×1 (ok) | **1** workflow (includes original scanner path once) |
| 2 | `answer_from_memory` | **0** |
| 3 | `answer_from_memory` | **0** |
| 4 | `answer_from_memory` | **0** (warning: compared without re-running market_scan) |
| 5 | `answer_from_memory` | **0** (warning: market_scan was not re-run) |

**Unexpected follow-up `market_scan` reruns: 0**  
**Unique candidates selected: 3** (BAC, XOM, JPM)

---

## 8. Numerical and strategy fidelity

- XOM tool values in Message 1 narration match original engine path (entry/stop/target/shares/planned risk/fingerprint present; verifier rejected false scanner-thesis confirmation under `DIFFERENT_SETUP`).
- Scanner setups kept separate from ORB analysis setups on all three symbols.
- No invented live prices or “buy now” claims.
- Partial results labeled `PARTIAL`; Message 5 `CANNOT_VERIFY`.
- No cross-symbol fingerprint contamination observed in the transcript.

---

## 9. Current-market safety result

Message 5 → **`CANNOT_VERIFY`** via `report_live_eligibility`.  
Historical scanner `CONDITIONS_MET` / completed ORB **did not** establish current entry. **No** scanner rerun.

---

## 10. Clarification responses

None required in this run: exactly one completed stock (**XOM**) existed, so Message 2 resolved without ambiguity.

---

## 11. Backend-gated versus model-handled

| Handled by hosted OpenAI Responses | Backend-gated / ResearchMemory |
| --- | --- |
| Message 1 planning → `market_research_workflow` | Messages 2–4 memory Q&A; Message 5 live-eligibility `CANNOT_VERIFY` |

---

## 12. Verdict

### **PASS**

- Live gpt-6-luna Responses used exactly once for the initial workflow plan.  
- Follow-ups correctly reused ResearchMemory with **zero** redundant scans.  
- Live-entry question fail-closed.  
- Cost ≪ `$0.02`.  
- No brokerage writes; ledgers unchanged.  
- Deterministic rollback completed.

---

## 13. Remaining limitations

- Only **one** live planning turn exercised the model; multi-turn *model* conversation quality for non-memory asks remains lightly sampled.  
- Application cost estimate ≠ OpenAI invoice.  
- Hosted composition path was not exercised this run.  
- Model choice quality on Message 1 was appropriate (`market_research_workflow`); other prompts might still select suboptimal tools and must continue to be recorded honestly.

---

## 14. Deterministic rollback and ledger integrity

| Step | Result |
| --- | --- |
| Set `TRADEROS_AGENT_LLM_PROVIDER=deterministic` | done |
| Set `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false` | done |
| Restart API keepalive | listening `:8000` · health **OK** |
| `/api/agent/provider` | `deterministic` / `intent-router-v1` |
| Engine integrity tests | **3 OK** |
| Ledger/engine hashes vs pre-live | **unchanged** (see `baselines-pre.json` / `baselines-post.json`) |

Paid inference is **not** left enabled.

---

## Stop

Phase 7.3G complete. No Phase 7.4. No GitHub push. No further paid exploratory requests.
