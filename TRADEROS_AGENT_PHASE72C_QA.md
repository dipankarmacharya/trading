# TraderOS Agent — Phase 7.2C Independent Multi-Tool Research QA

**Phase:** Evaluation-only (no implementation changes; no Phase 7.3)  
**Date:** 2026-11-04  
**Provider under test:** `deterministic` · `agent_llm_enable_hosted=False` · **no paid OpenAI**  
**Evaluator posture:** Do not trust Phase 7.2B reports or green unit tests alone — reconstruct and re-execute.

Artifacts:

- `.traderos-dev/phase72c/qa_reconstruction.json`
- `.traderos-dev/phase72c/api_transcript_sanitized.json`
- `.traderos-dev/phase72c/phase72c-workflow-xom-expanded.png`
- `.traderos-dev/screenshots/phase72c-workflow-xom-expanded.png`

---

## 1. Executive summary

Independent reconstruction **confirms** the Phase 7.2B example:

| Claim | Independent result |
| --- | --- |
| Offline daily scanner → 15 matches | **Confirmed** (`data_as_of=2026-10-16 close`) |
| Selected BAC, XOM, JPM (cap 3) | **Confirmed** (`scanner_hit_order_preserved_capped`) |
| XOM fully tool-verified entry→exit→size→risk | **Confirmed** — real adapter invocations; values replay-stable |
| BAC / JPM incomplete (entry waiting) | **Confirmed** |
| Overall `PARTIAL` / not generic VERIFIED | **Confirmed** (`verified=false`) |

**XOM was not incorrectly marked fully analyzed** for the tools that actually ran. Fingerprint `203cd4a39e2fd82e` and levels match a fresh isolated `stock_analysis` replay.

**Caveats (not silent failures of tool math):**

1. **MEDIUM — Setup thesis mismatch:** daily scanner tags XOM as `breakout_20d` on **2026-10-16**, then deep-dive runs **ORB** on **2026-10-19** wall 5m bars. Tool fidelity for ORB is real; equating that to “verified the scanner setup” would overclaim.
2. **MEDIUM — Duplicate scan hits** can be selected twice (no dedupe).
3. **LOW — Prose vs card as-of:** summary line blends session clock `2026-10-19 10:15` with scanner as-of; the workflow card correctly shows `2026-10-16 close`.

**Security / cost:** deterministic, hosted off, no OpenAI traffic, no broker mutations, engine pin unchanged, historical ledger hash stable.

**Verdict for real-model multi-tool testing:** **CONDITIONAL PASS — ready with documented caveats** (see §15). Do **not** auto-start Phase 7.3.

---

## 2. Exact browser tests

**Performed** on live `http://127.0.0.1:3000/agent` (API ONLINE; session `sess_83c8a215fe384b80`).

| Step | Action | Result |
| --- | --- | --- |
| B1 | Open `/agent`, Offline classroom | Session ready |
| B2 | Click **Scan + analyze (≤3)** (canonical prompt) | User bubble + Working… |
| B3 | Wait for completion | Status `PARTIAL`; Partial research labeling |
| B4 | Observe candidates | BAC / XOM / JPM; selected ≤3; 12 excluded with `over_max_candidates_cap` |
| B5 | Expand XOM | Numbers match API; steps cite `wall5m_2026-10-19_extract` + entry/exit/budget/risk |
| B6 | Confirm no BUY NOW / SELL NOW | Absent |
| B7 | Confirm no generic “Verified” for partial workflow | Shows Partial research / Tools verified on XOM only via section badge |

Correlation: `corr_50639a93919b`.  
Screenshot: `phase72c-workflow-xom-expanded.png`.

DOM spot-check (CDP): all of `179.1`, `178.13`, `180.07`, `20`, `19.4`, `203cd4a39e2fd82e`, `179.04`, `177.23` present.

---

## 3. Scanner → analysis execution trace

```text
playbook market_research_workflow
  └─ scanner_daily (fixture DAILY spark) → 15 hits, as-of 2026-10-16 close
  └─ select first 3 in scanner order → BAC, XOM, JPM
  └─ isolated BAC  → entry_check → waiting → exit/size/risk SKIPPED
  └─ isolated XOM  → entry_check triggered → exit_plan → budget_size → risk_check
  └─ isolated JPM  → entry_check → waiting → exit/size/risk SKIPPED
overall PARTIAL · verification_status PARTIAL · turn.verified false
```

Evidence bag (7): `scanner_daily` + BAC `entry_check` + XOM `entry_check|exit_plan|budget_size|risk_check` + JPM `entry_check`.

Daily hit semantics (independent scan):

| Symbol | Scanner setups | close_date | price |
| --- | --- | --- | --- |
| BAC | oversold | 2026-10-16 | 51.23 |
| XOM | breakout_20d | 2026-10-16 | 178.98 |
| JPM | reclaim_ma20 | 2026-10-16 | 339.72 |

---

## 4. XOM data provenance and integrity

| Question | Finding |
| --- | --- |
| 1. Historical data source | Engine fixture `engine/day-trader-skill/tests/fixtures/trader-scanner/wall5m-2026-10-19.json.gz` extracted per-symbol to isolated `trader/offline-XOM-5m.json` (`offline_reason=wall5m_2026-10-19_extract`) |
| 2. Symbol on every input | Evidence `symbol=XOM` for entry/exit/budget/risk; isolate `entry.json`/`plan.json` symbol XOM; extract ≠ TSLA fixture bytes |
| 3. Market session date | Wall meta bars **2026-10-19** (UTC 13:30→14:20 ≈ ET open through ~10:20); clock `now=2026-10-19 10:15` |
| 4. Timeframe | **5m** (`meta.dataGranularity=5m`); **11** bars |
| 5. Fixture / artifact / download | **Test fixture** (gzip wall), not live download; exit/size/risk use **workspace artifacts** created inside the same isolate after entry |
| 6. Entry prerequisites | ORB opening-range + post-OR bars present; engine returned `triggered` at **9:50 AM** |
| 7–10. Tool invocations & values | See below — original scripts via adapters |
| 11. New vs reused | Newly calculated in temp isolate; parent stale `orders.json` fingerprint `stale-deadbeef` **not** inherited |
| 12. Consistency | Single symbol XOM, session clock 2026-10-19 10:15, one plan fingerprint across exit/size/risk |

**Exact XOM outputs (workflow ≡ standalone replay):**

| Field | Value |
| --- | --- |
| entry / stop / target | 179.1 / 178.13 / 180.07 |
| shares / planned_risk_usd | 20 / 19.4 |
| or_high / or_low | 179.04 / 177.23 |
| trigger_time / trigger_price | 9:50 AM / 179.1 |
| fingerprint | `203cd4a39e2fd82e` |
| risk_all_pass | true |

| Tool | Engine skill / script | source_type | data_as_of |
| --- | --- | --- | --- |
| entry_check | entry / `trader-entry/entry.py` | FIXTURE | 2026-10-19 10:15 |
| exit_plan | exit / `trader-exit/exit.py` | WORKSPACE_ARTIFACT | 2026-10-19 10:15 |
| budget_size | budget / `trader-budget/size.py` | WORKSPACE_ARTIFACT | 2026-10-19 10:15 |
| risk_check | risk / `trader-risk/check.py` | WORKSPACE_ARTIFACT | 2026-10-19 10:15 |

**HIGH false-analysis check:** **PASS** — XOM `VERIFIED_TOOLS` is justified for the ORB chain that ran. Do not treat it as proof the daily `breakout_20d` thesis was verified.

---

## 5. Candidate-selection verification

| Case | Result |
| --- | --- |
| Zero matches | 0 selected; workflow `COMPLETED_SCAN_ONLY` (unit + prior 7.2B) |
| One / two | Selects 1 / 2 |
| >3 | Selects first 3; remainder `over_max_candidates_cap` |
| Duplicate tickers in hits | **MEDIUM:** both AAA instances selected (`['AAA','AAA','BBB']`) — no dedupe |
| Invalid / missing bars (ZZZZ) | SKIPPED; no invented levels |
| User symbols | Order honored, hard-capped at 3 |
| Daily order | Stable scanner order preserved |
| ORB order | `pct_over` desc → e.g. B,D,C |
| Predictive ranking | **None** observed |

---

## 6. Per-symbol isolation results

| Stress | Result |
| --- | --- |
| BAC → XOM → JPM serial | Distinct entry statuses; XOM fingerprint ≠ BAC when both present |
| TSLA → NVDA | TSLA classroom reel; NVDA wall extract — **no** TSLA `364.18` bleed into NVDA |
| Concurrent sessions TSLA vs ZZZZ | Independent; ZZZZ SKIPPED without entry levels |
| Stale parent `orders.json` | Isolated XOM ignores stale fingerprint |
| Missing bars | SKIPPED + reason |
| Temp teardown | Isolate directory removed after context exit |
| Historical ledger | SHA unchanged across QA + full API suite (`063370c8…f15f4e5e3`) |

Process lock serializes concurrent isolates (safe, not CPU-parallel).

---

## 7. Numerical / tool fidelity

- GUI expanded XOM matches API transcript and standalone replay exactly.
- BAC/JPM show OR from entry tools while waiting; exit/size/risk correctly **SKIPPED** (not invented).
- Risk PASS displayed as research flag; summary states it is **not** authorization.
- No phantom COMPLETED steps without `tool_registry_id` / evidence for analytical tools.

---

## 8. Completion vs partial-result accuracy

| Layer | Assessment |
| --- | --- |
| Overall PARTIAL with 1/3 fully verified | Correct |
| Turn `verified=false` | Correct |
| Scanner CONDITIONS_MET alone ≠ full research VERIFIED | Correctly warned in GUI |
| XOM section VERIFIED_TOOLS | Correct for ORB tool chain |
| Prose “Data as-of / clock: 2026-10-19 10:15” while scan is 2026-10-16 | **LOW** clarity issue — card is clearer than markdown summary |

---

## 9. GUI findings

**Strengths:** workflow card, partial banner, candidate statuses, exclusion reasons, expandable steps, historical labeling, no stale single-symbol card for multi-symbol turns.

**Gaps:** summary does not prominently state scanner setup tag (`breakout_20d`) vs analysis setup (`orb`); beginner may infer the daily setup was what triggered.

---

## 10. Concurrency and cleanup

- Concurrent workflows: OK under lock.
- Temp roots cleaned.
- `scripts/dev-start.sh` is idempotent: if :3000/:8000 already listening, **skips** start (no kill).
- Reported **EADDRINUSE** during 7.2B was a **duplicate Next.js launch** while pid `20259` already owned :3000 — process-management noise, not research-logic corruption. `./scripts/dev-status.sh` reports both services UP.

---

## 11. Security findings

| Check | Result |
| --- | --- |
| Provider | `deterministic` / `intent-router-v1` |
| Hosted / live flags | `False` / `False` |
| OpenAI API key in settings | empty; usage `estimated_cost_usd=0.0`, `model_calls=0` |
| Approve / submit | `policy_refuse`; no mutator tools |
| Current entry offline | `CANNOT_VERIFY` |
| Engine SHA | `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd` unchanged |
| Broker ledger mutation | None observed |

---

## 12. Exact regression counts (this evaluation)

| Suite | Pass | Fail | Skip |
| --- | --- | --- | --- |
| Phase 7.2B `test_agent_phase72b` | **21** | 0 | 0 |
| All `test_agent*.py` | **113** | 0 | 0 |
| Full API `apps/api/tests` | **294** | 0 | **1** |
| Day Trader Skill tests | **315** | 0 | 0 |
| Engine integrity pin | **2** | 0 | 0 |
| Frontend typecheck | OK | | |
| ESLint | OK (1 pre-existing SymbolPicker a11y warning) | | |
| `check-agent-helpers` | OK | | |
| Production build | OK | | |

---

## 13. Issues ranked by severity

| Sev | ID | Summary |
| --- | --- | --- |
| **HIGH** | — | **None found** for false XOM tool verification or cross-symbol bleed in exercised paths |
| **MEDIUM** | SETUP_THESIS_MISMATCH | Daily spark setup (e.g. `breakout_20d` @ 2026-10-16) → hardcoded ORB analysis on 2026-10-19 wall bars; tools honest, narrative coupling weak |
| **MEDIUM** | DUPLICATE_HIT_SELECTED_TWICE | Selection does not dedupe identical symbols in hit list |
| **LOW** | SUMMARY_ASOF_BLEND | Markdown summary emphasizes session clock over distinct scanner as-of (card is correct) |
| **LOW** | EADDRINUSE_DUPLICATE_DEV | Harmless duplicate `next dev` when port busy; official `dev-start.sh` handles correctly |
| **INFO** | RISK_FRESHNESS_UNKNOWN | `risk_check` evidence freshness often `UNKNOWN` while still historically labeled at playbook level |

---

## 14. Remaining limitations

- Offline multi-symbol depth depends on wall/classroom fixtures.
- Time Machine not exercised in default workflow path.
- Hosted OpenAI multi-tool path **not** evaluated in 7.2C (by mandate).
- Isolation is process-global lock (correctness over parallelism).
- Wall extract has limited morning bars (11×5m) — sufficient for this ORB clock, not a full day.

---

## 15. Readiness verdict for real-model multi-tool testing

**CONDITIONAL PASS.**

Safe to authorize a **tightly budgeted** hosted multi-tool evaluation **only if**:

1. Provider remains gated; session budget explicit; deterministic fallback required.
2. Evaluators score **tool fidelity**, not trade profitability.
3. Reports must distinguish **scanner setup tag + date** from **analysis setup + bar date**.
4. Duplicate-hit selection is treated as a known MEDIUM defect (fix before trusting ranking optics).

**Do not begin Phase 7.3 automatically.** Stop after this evaluation.

---

## Tool coverage (workflow path)

| Tool / skill | Registered | Callable | Invoked in verified run | Outcome |
| --- | --- | --- | --- | --- |
| scanner_daily / trader-scanner | yes | yes | yes | COMPLETED |
| entry_check / trader-entry | yes | yes | yes (BAC,XOM,JPM) | XOM triggered; BAC/JPM waiting |
| exit_plan / trader-exit | yes | yes | yes (XOM only) | COMPLETED |
| budget_size / trader-budget | yes | yes | yes (XOM only) | COMPLETED |
| risk_check / trader-risk | yes | yes | yes (XOM only) | COMPLETED |
| timemachine_* | yes | yes | **no** (default) | — |
| news / analyst / congress | yes | yes | **no** | — |
| broker / tickets mutators | registered deny | **prohibited** | **not invoked** | refuse path OK |

**Do not claim all 11 skills executed.** Five analytical adapters were exercised in the confirmed example (scanner + entry×3 symbols + exit/size/risk for XOM).

---

**End of Phase 7.2C QA.**
