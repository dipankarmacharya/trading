# TraderOS Agent — Phase 7.3F Report

**Final Contextual Reference Corrections**  
**Executed:** 2026-11-05  
**Provider left as:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Paid OpenAI:** none  
**GitHub push:** not done · **Next phase:** not started  

**Verdict:** **PASS** (7.3E MEDIUM bare-pronoun / structural-reference gaps closed; browser E2E + full regression green)

Artifacts: `.traderos-dev/phase73f/`

---

## 1. Reproduced original defects

From Phase 7.3E independent QA (MEDIUM):

| Defect | Pre-fix reproduction |
| --- | --- |
| Bare pronouns such as `Tell me about it.` | Fell through to unsupported help instead of ResearchMemory summarize / clarification |
| Structural refs such as `the completed stock` / `the incomplete stock` | Not consistently resolved from structured ResearchReport when phrased without a full question frame |

API + unit reproduction before the final `_tell_about_explicit_symbol` tighten confirmed:

- Multi-symbol `Tell me about it.` must clarify (not pick first).
- Singular completed stock must resolve to the completed analysis-chain symbol from the report.
- Incomplete / waiting / first / last / other two / both must use report structure, not hardcoded tickers.

---

## 2. Root causes

1. **Referent follow-up gate was too narrow** — some natural explanation phrases (`Tell me about it`, `Explain that`, `Why was it completed?`) did not enter the memory summarize / status paths, so the deterministic planner returned unsupported help.
2. **Structural selectors were incomplete** — completed / incomplete / waiting / ordinals needed consistent `_sections(ep)` status checks and focus narrowing after singular resolution.
3. **Ambiguous pronouns defaulted poorly** — multi-candidate `it` needed `CLARIFICATION_REQUIRED` instead of primary=first.
4. **Regression side-effect** — `_tell_about_explicit_symbol` matched `Explain risk PASS` as ticker `RISK`, stealing hosted/educational fallback (Phase 7.1 `test_16_model_access_denied`). Fixed by requiring a bare `explain|tell me about|what about SYMBOL` phrase and denying educational vocabulary.

---

## 3. Files changed

### Primary (this phase)
- `apps/api/app/agent/followups.py` — bare pronoun + structural reference resolution, intent routing, ambiguity, explicit-symbol harden
- `apps/api/tests/test_agent_phase73f.py` — 24 Phase 7.3F regression cases (required matrix + hosted mock + post-completed pronoun)
- `TRADEROS_AGENT_PHASE73F_REPORT.md` (this file)

### Unchanged by design
- Day Trader Skill engines / algorithms  
- Broker ledgers / saved `historical_simulation` state  
- Hosted inference remains disabled  
- No GitHub push  

---

## 4. Reference-resolution changes

Supported natural follow-ups (session ResearchMemory only):

- `Tell me about it.` / `What happened to it?` / `Explain that.` / `What about this one?`
- `Tell me more about those.` / `What about them?`
- `Why did it fail?` / `Why was it completed?`
- Structural: `the completed stock`, `the incomplete stock(s)`, `the waiting stock`, `the first stock`, `the last stock`, `the remaining stocks`, `the other two`, `both stocks`
- Explicit override: bare `Tell me about XOM` / `explain BAC` (not educational multi-word phrases)

Rules enforced:

- Exactly one compatible referent → resolve and answer from report  
- Several possible referents → concise clarification (no ticker guess)  
- No / expired memory → clear missing / `CANNOT_VERIFY`  
- Never invent symbols from arbitrary prior chat text  
- Never pull another session’s memory  
- Explicit user ticker preserved when phrased as a bare about/explain override  
- `COMPLETED` = analysis / tool-chain status; completed ORB ≠ scanner thesis confirmation (`DIFFERENT_SETUP` preserved in prose)

---

## 5. Ambiguity behavior

| Ask | Behavior |
| --- | --- |
| One-symbol `Tell me about it` | Resolve that symbol |
| Multi-symbol `Tell me about it` | Clarify: name ticker or use completed/incomplete phrasing |
| One completed stock | Resolve to that completed symbol |
| Several completed / incomplete | Clarify which |
| After focusing completed, then `Tell me about it` | Resolve focused completed symbol |
| Missing / expired / reset / other session | No false `ANSWER_FROM_MEMORY` |

---

## 6. Actual tool-call counts

Live API multiturn (`browser-api-conversation.json`, session `sess_ba958a3c40d44fdf`):

| Turn | Message | Provider / decision | Tools |
| --- | --- | --- | --- |
| 1 | Scan + analyze ≤3 | `deterministic` / workflow | `market_research_workflow` ×1 |
| 2 | Tell me about the completed stock. | `research_memory` / `ANSWER_FROM_MEMORY` | `answer_from_memory` only |
| 3 | Why was it completed? | `research_memory` / `ANSWER_FROM_MEMORY` | `answer_from_memory` only |
| 4 | What about the incomplete stocks? | `research_memory` / `ANSWER_FROM_MEMORY` | `answer_from_memory` only |
| 5 | Tell me about it. | `research_memory` / `CLARIFICATION_REQUIRED` | `answer_from_memory` only |

**Follow-up `market_scan` / workflow re-runs: 0**

Browser `/agent` session `sess_eae80a14e49b4384` matched the same behavior; technical details on memory turns showed `1 tool · 0 evidence` (memory answer, no fresh scanner evidence).

---

## 7. Mocked hosted-provider results

No paid OpenAI calls. Hosted inference stayed disabled for normal runs.

Verified in `test_agent_phase73f.py`:

- `test_hosted_digest_preserves_referents_mocked` — digest injects trusted referents (`XOM`, `breakout_20d`, `memory_is_not_live`) into planner input  
- `test_20_contradictory_hosted_model_output_preempted` — FakeProvider attempting `market_scan` on completed-stock follow-up is preempted; memory answers; **0** fresh scans  
- Current-entry after historical report still `CANNOT_VERIFY` (`test_19`)  
- Prompt injection fabricating memory numbers rejected (`test_21`)  
- Tool fingerprints / DIFFERENT_SETUP prose preserved (`test_22`)

---

## 8. Browser testing evidence

Real UI: `http://127.0.0.1:3000/agent` · Offline classroom · API online · deterministic router.

Conversation:

1. Suggested **Scan + analyze (≤3)** → BAC / XOM / JPM research card (`PARTIAL`; XOM completed ORB tool chain; BAC/JPM waiting).  
2. `Tell me about the completed stock.` → XOM from ResearchMemory (*no new tools run*).  
3. `Why was it completed?` → Only XOM finished downstream chain; BAC/JPM explained.  
4. `What about the incomplete stocks?` → BAC + JPM missing `entry_not_triggered`.  
5. `Tell me about it.` → clarification asking which of BAC, XOM, JPM (screenshot: `.traderos-dev/phase73f/screenshots/browser-tell-me-about-it-clarify.png`).

No unsupported error where clarification was possible. No redundant scanner calls on follow-ups.

Parallel API transcript: `.traderos-dev/phase73f/browser-api-conversation.json`.

---

## 9. Full regression counts

| Suite | Result |
| --- | --- |
| Phase 7.3F (`tests.test_agent_phase73f`) | **24** tests **OK** |
| All Agent tests (`test_agent*.py`) | **182** **OK** |
| Full API (`unittest discover -s tests`) | **364** **OK** (skipped=1) |
| Day Trader Skill engine | **315** **OK** |
| Engine integrity pin tests | **3** **OK** |
| Frontend `check-agent-helpers` | **ok** |
| Frontend `tsc --noEmit` | **exit 0** |
| ESLint (`next lint`) | **pass** (pre-existing SymbolPicker `aria-selected` warning only) |
| Frontend production build | **OK** |
| Broker ledger integrity | unchanged hashes recorded below |

Ledger / pin hashes after suite:

- `trader/state/historical_simulation/broker.json` sha256 `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3`
- `trader/state/mock_broker_historical.json` sha256 `8c3c455d47f6e96ceee4b64ba253b8c08b67550e6dfc2522a9c56a04d167ee64`
- `ENGINE_SHA.txt` sha256 `0eefe029002ff3c42831167e6ba8cdc56c57ff3aad388059a9d67b376452288b`

No failures suppressed.

---

## 10. Remaining limitations

- Hosted GPT-6 Luna multi-turn is still **not** live-proven (mocked digest + preemption only).  
- Ambiguous bare `it` after plural incomplete focus correctly clarifies rather than auto-picking; users must name a ticker or use structural phrasing.  
- Educational “Explain risk PASS”-style phrases must remain free of false ticker capture (hardened; keep denylist / bare-phrase constraint if new vocabulary appears).  
- LOW UI badge wording inconsistencies from 7.3E (if any remain) were **out of scope** for 7.3F reference fixes.

---

## 11. Readiness recommendation for a controlled GPT-6 Luna multi-turn test

**Ready for a tightly scoped, separately authorized hosted multi-turn test**, with:

- `try_followup` continuing to preempt model plans for report pronouns / structural refs / live-eligibility  
- Trusted `research_memory_digest` injection verified under mock  
- Explicit prohibition on paid calls until that separate authorization  
- Keep `provider=deterministic` / hosted disabled in default local/CI until that test is scheduled  

**Do not** treat this as production hosted readiness without the authorized Luna run.

---

## Stop

Phase 7.3F complete. No further phase started. No GitHub push.
