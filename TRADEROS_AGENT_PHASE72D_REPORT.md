# TraderOS Agent — Phase 7.2D Research Fidelity Corrections

**Status:** Complete  
**Date:** 2026-11-04  
**Provider:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**Paid OpenAI:** not used  
**GitHub push:** not done  
**Phase 7.3 / live model test:** not started  

Addresses Phase 7.2C MEDIUM findings:

1. Scanner thesis vs analysis thesis separation  
2. Duplicate ticker selection  

---

## 1. Root-cause fixes

| Finding | Root cause | Fix |
| --- | --- | --- |
| Setup thesis mismatch | Workflow always ran `stock_analysis` with `setup=orb` after daily spark hits, then labeled tool success like a unified “verified” research result | Explicit provenance fields + trusted `setup_relationship` (`SAME_SETUP` / `DIFFERENT_SETUP` / `CANNOT_VERIFY`). Tool completion uses `ANALYSIS_TOOLS_COMPLETED` + “ORB tool analysis completed”, never “scanner breakout confirmed” |
| Duplicate hits | `select_candidates` capped by hit rows, not unique tickers | Case-insensitive first-seen unique-symbol selection; retain all `scan_hits` / setups per symbol; analyze each selected ticker once |

Original Day Trader Skill algorithms unchanged.

---

## 2. Changed files

**Backend**

- `apps/api/app/agent/research_workflow.py` — dedupe, thesis fields, honest labels, summary  
- `apps/api/app/agent/orchestrator.py` — workflow stays `force_unverified` when theses unconfirmed / different setups  
- `apps/api/app/agent/verifier.py` — reject drafts claiming scanner confirmation under `DIFFERENT_SETUP`  
- `apps/api/tests/test_agent_phase72d.py` — new suite  
- `apps/api/tests/test_agent_phase72b.py` — selection rule name updates  

**Frontend**

- `apps/web/src/components/agent/AgentResearchWorkflowCard.tsx`  
- `apps/web/src/components/agent/AgentMessageList.tsx`  
- `apps/web/src/lib/agent/format.ts`  

**Docs / artifacts**

- `TRADEROS_AGENT_PHASE72D_REPORT.md`  
- `.traderos-dev/phase72d/*` (transcripts, screenshots, test logs)

---

## 3. Scanner / analysis thesis separation

Per-symbol ResearchReport fields (snake_case, project convention):

| Field | Example (XOM) |
| --- | --- |
| `scanner_setup` | `breakout_20d` |
| `scanner_session_date` | `2026-10-16` |
| `scanner_timeframe` | `daily` |
| `scanner_source` | `daily_spark_fixture` |
| `analysis_setup` | `orb` |
| `analysis_session_date` | `2026-10-19` |
| `analysis_timeframe` | `5m` |
| `analysis_source` | `wall5m_2026-10-19_extract` |
| `setup_relationship` | `DIFFERENT_SETUP` |
| `scanner_thesis_confirmed` | `false` |
| `completion_label` | `ORB tool analysis completed` |
| `verification_status` | `ANALYSIS_TOOLS_COMPLETED` |

`SAME_SETUP` requires overlapping setup-family tokens **and** matching session calendar dates. Matching symbol or a green ORB chain alone never yields `SAME_SETUP`.

Beginner copy (dynamic):

> XOM was selected because the scanner found a **breakout_20d** setup (session `2026-10-16`). Available data allowed a **separate** **orb** evaluation (session `2026-10-19`). That downstream tool result does **not**, by itself, confirm the original scanner **breakout_20d** setup.

---

## 4. Candidate-deduplication behavior

- Normalize tickers with `_normalize_ticker` (upper A–Z, ≤5).  
- First-seen unique order for daily; ORB sorts unique symbols by best `pct_over`.  
- Max **3 unique** symbols; hard cap still 3.  
- All setup hits for a symbol kept on `scan_hits` / `scanner_setups`.  
- Selection reports: `total_matches`, `unique_eligible_symbols`, `duplicate_hit_count`, `selected_unique_symbols`.  
- Workflow loop skips any second analysis for the same symbol.

---

## 5. Actual XOM result (post-fix)

| Item | Value |
| --- | --- |
| Selected unique | BAC, XOM, JPM |
| Relationship | `DIFFERENT_SETUP` |
| ORB levels | entry 179.1 · stop 178.13 · target 180.07 · shares 20 · risk 19.4 |
| Fingerprint | `203cd4a39e2fd82e` |
| Scanner thesis confirmed | **no** |
| Overall | `PARTIAL` · turn `verified=false` |
| Browser | `corr_8b5bab7e1e51` · badge **ORB tool analysis completed** · **Scanner ≠ analysis setup** |

---

## 6. New and total regression counts

| Suite | Result |
| --- | --- |
| Phase 7.2D `test_agent_phase72d` | **11** OK |
| Phase 7.2B `test_agent_phase72b` | **21** OK |
| All `test_agent*.py` | **124** OK |
| Full API tests | **306** OK (1 skipped) |
| Day Trader Skill | **315** OK |
| Engine integrity | **2** OK |
| typecheck / lint / helpers / build | OK (pre-existing SymbolPicker a11y warning) |

---

## 7. Browser validation

Live `/agent` after API reload with 7.2D code:

- ≤3 unique candidates  
- Separate scanner vs analysis session labels (`2026-10-16` vs `2026-10-19`)  
- `DIFFERENT_SETUP` badges; XOM “ORB tool analysis completed”  
- Partial research / no false scanner confirmation  
- Expandable evidence + thesis paragraph  
- Screenshot: `.traderos-dev/phase72d/phase72d-xom-different-setup.png`  
- Sanitized API: `.traderos-dev/phase72d/api_transcript_sanitized.json`

---

## 8. Engine and ledger integrity

- Engine pin unchanged (`3d0f4ef…`)  
- Historical simulation ledger hash unchanged across agent/API suites  
- Isolation lock + temp `TRADEROS_ROOT` retained  
- Hosted inference disabled; deterministic provider only  

---

## 9. Remaining limitations

- Default deep-dive setup remains **ORB** when daily spark hits are selected — now **labeled**, not silently equated.  
- `SAME_SETUP` path is rare offline until analysis setup/session align with scanner.  
- `scanner_thesis_confirmed` stays false unless a future path explicitly confirms same-setup evaluation (not inferred from tool PASS).  
- Hosted OpenAI multi-tool still unevaluated (by mandate).  

---

## 10. Readiness for controlled OpenAI multi-tool testing

**Ready for a tightly budgeted, authorized hosted trial**, provided:

1. Deterministic fallback remains mandatory.  
2. Summarizer is verified against `setup_relationship` / thesis fields (backend already rejects common false-confirm phrases).  
3. Evaluators score fidelity, not predicted PnL.  

**Do not auto-start Phase 7.3 or any paid OpenAI run.**

---

**End of Phase 7.2D report.**
