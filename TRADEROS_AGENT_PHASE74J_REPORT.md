# TraderOS Agent — Phase 7.4J Report

**Verdict: `PASS`**  
**Date:** 2026-11-05  
**Live OpenAI Responses calls:** **0**  
**Provider during verification:** `deterministic` · `hosted=false` · assisted composition **disabled** (default)

---

## 1. Exact root cause of missing JPM comparison (Phase 7.4I M4)

**Drop locus: ticker reference resolution + comparison construction — not evidence retention, not GUI.**

From Phase 7.4I Message 4 (“Compare the news findings for BAC and JPM…”):

| Stage | JPM present? | Finding |
| --- | --- | --- |
| Evidence retention (ResearchMemory episode) | **Yes** | Both BAC and JPM sections existed in `composite_news_research` |
| Memory retrieval | **Yes** | Same episode reused; no news re-run |
| Ticker reference resolution | **No (bug)** | Multi-ticker compare used first-ticker / discourse-focus resolution (`resolve_reference` / first extract), so named **BAC and JPM** could shrink to **BAC only**; structural “those” after a missing-info follow-up could shrink to focus (**JPM only**) |
| Comparison construction | **No (bug)** | Table built only for the resolved symbol list |
| Final response formatting | Follow-on | Markdown omitted the missing requested row |
| GUI rendering | Innocent | UI rendered whatever markdown/API returned |

**Fixes:**

1. `extract_all_known_symbols` + `resolve_news_compare_symbols` — every **explicit** named ticker stays in scope (never first-only).
2. Structural compares (“those / these / differences”) use the **full** episode `selected_symbols`, not discourse focus.
3. `build_news_compare_accounting` / `answer_news_compare` — emit a **row for every requested symbol**, including unavailable / missing-from-report, with honest `PARTIAL` / `CANNOT_VERIFY` and `verified=false` when incomplete.

---

## 2. Files changed

| File | Change |
| --- | --- |
| `apps/api/app/agent/followups.py` | Multi-symbol compare resolve; accounting; statuses; missing-info / differences intents |
| `apps/api/app/agent/assisted_composition.py` | **New** — optional digest → model draft → structural gate (default off) |
| `apps/api/app/agent/orchestrator.py` | Wire accounting onto turns; optional assisted hook (gated) |
| `apps/api/tests/test_agent_phase74j.py` | **New** — required tests 1–22 |
| `apps/web/src/lib/api/types.ts` | `news_compare_accounting`, `symbols` on `AgentTurn` |

No original Day Trader Skill algorithm files modified. No ledger writes.

---

## 3. Complete requested-symbol accounting

For every news comparison, `build_news_compare_accounting` retains:

- `requested_symbols` (ordered, de-duped)
- Per-row: tool status, evidence verification, timestamps, missing reason, `in_report`
- Counts + `comparison_status` / `comparison_complete` / `verified`
- Overall report status + report id

API `AgentTurnResponse` now exposes `news_compare_accounting` and `symbols`.

---

## 4. Partial-comparison behavior

| Case | Rows | Overall | `verified` |
| --- | --- | --- | --- |
| All requested verified | All retained | `COMPLETED` | `true` |
| Mix verified / unavailable | All retained | `PARTIAL` | `false` |
| None verified | All retained | `CANNOT_VERIFY` | `false` |
| Requested ticker absent from episode | Placeholder row (`in_report=false`) | `PARTIAL` or `CANNOT_VERIFY` | `false` |

Successful tool execution alone does **not** imply a fully verified multi-symbol comparison when any requested symbol lacks usable evidence.

---

## 5. Actual browser results

**Interface:** real `/agent` (Glass) · Offline classroom · session `sess_a5564fc32dff460b`  
**API:** deterministic, hosted=false, assisted=false  
**Artifacts:** `.traderos-dev/phase74j/api_transcript.json`, `screenshots/01_compare_bac_jpm_both_rows.png`

| # | User message | Result |
| --- | --- | --- |
| 1 | Check news for BAC and JPM. | Composite: BAC + JPM `research_summary` COMPLETED · `model_calls=0` |
| 2 | Compare those news findings. | **Both** `| BAC |` and `| JPM |` rows · status `COMPLETED` · memory reuse · no news re-run |
| 3 | Which stock had missing information? | Honest: none missing (both verified in this fixture run) |
| 4 | Explain the differences simply. | Compare table again with **BAC and JPM** retained |

Browser E2E: **available** and executed (not claimed without Glass).

---

## 6. Model-assisted explanation architecture

```
Trusted backend execution / ResearchMemory
  → Structured verified evidence digest (AssistedCompositionDigest)
  → Optional model compose (HostedOpenAIProvider.compose_answer)  [FLAG OFF]
  → Structural validate_assisted_explanation
  → Accepted rewrite OR deterministic backend markdown
  → Existing AnswerVerifier
```

**Flag:** `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION` (default **false**).  
Does not bypass composite planner, ResearchMemory, forbidden-action gates, or numerical verifier.  
Prohibited broker mutations remain blocked with **no** model involvement.

Model may improve readability/organization only. Must not invent numbers/headlines/tickers/eligibility, omit required symbols, merge sessions, or override `CANNOT_VERIFY` / setup semantics.

---

## 7. Mocked hosted composition results

No paid OpenAI calls. Unit mocks only:

| Scenario | Outcome |
| --- | --- |
| Flag disabled | Backend draft retained (`assisted_composition_disabled`) |
| Valid draft naming BAC+JPM | Accepted when `enabled=True` in unit test |
| Timeout / `model_draft=None` | Fallback |
| Budget exhaustion (`max_model_calls` already spent) | `compose_answer` returns `None` without network |

---

## 8. Verifier rejection and fallback behavior

Structural gate rejects (then backend fallback):

- Omitted required symbol (e.g. JPM)
- Invented headline language
- Substituted/extra ticker (e.g. NVDA)
- Invented current eligibility / buy-now
- Invented/altered risk PASS language on news compares
- Unsupported date tokens vs digest

Prompt instructions are **not** the sole safeguard.

---

## 9. Full regression counts

| Suite | Result |
| --- | --- |
| Phase 7.4J (`test_agent_phase74j`) | **22/22 OK** |
| Phase 7.4H/F/D/B batch | **108/108 OK** |
| Full Agent `test_agent*.py` | **312/312 OK** (264.4s) |
| Full API `unittest discover -s tests` | **494 OK** (skipped=1) |
| Day Trader Skill `tests/` | **315/315 OK** (56.2s) |
| Engine integrity pin (`test_phase54_audit`) | **OK** |
| Frontend `tsc --noEmit` | **exit 0** |
| Frontend `next lint` | **exit 0** (pre-existing SymbolPicker aria warning only) |
| Frontend `npm run build` | **exit 0** (compiled successfully) |
| Frontend `npm run test:helpers` | **PASS** (all check-*-helpers scripts) |
| Engine tree SHA-256 | `8c4a3dbf40d642afad353f0688b1f137dd23fd344b79723cbad30d6fbeeff010` (unchanged) |
| Historical sim broker ledger | `063370c8d28451a8153469e08125db9dbe6fb5ee783e0e627ae1804f15f4e5e3` (unchanged) |
| ENGINE_SHA commit | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` |

---

## 10. Security and data-integrity results

- `provider=deterministic`, `ENABLE_HOSTED=false`, assisted flag off  
- OpenAI Responses: **0**  
- Forbidden broker fill still refused without model  
- No engine algorithm edits; ledger bytes unchanged  
- ResearchMemory isolation across sessions verified in tests  
- No cross-symbol headline/risk inheritance in compare accounting  

---

## 11. Remaining limitations

- Assisted composition is **mock-ready only**; not enabled in production.
- Structural symbol detection is conservative (stop-word list); rare English tokens could still false-positive if bolded as tickers.
- Fixture news may leave `item_count` / latest published as `n/a` in compare table when those fields are not populated on the episode section — statuses/timestamps remain authoritative.
- Live hosted GPT-6 Luna explanation quality is **not** validated in this phase (by design).

---

## 12. Readiness for a separately authorized real-model explanation test

**Architecture ready; live evaluation not authorized here.**

A future approved test would need:

1. Explicit enable of hosted + `TRADEROS_AGENT_LLM_ENABLE_ASSISTED_COMPOSITION`
2. Hard session budget + zero exploratory calls
3. Preconditions: completed/partial **read-only** research digests only
4. Assert structural gate rejects bad drafts; measure acceptance rate on good ones
5. Keep composite/memory/policy preemption mandatory

Until that separate approval: keep assisted composition **disabled**.

---

## Stop

Phase **7.4J complete**. No GitHub push. No further phase started. No paid OpenAI requests.
