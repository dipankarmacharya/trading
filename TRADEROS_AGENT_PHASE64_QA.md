# TraderOS Agent — Phase 6.4 Independent Accuracy, Reliability & Security Evaluation

**Evaluation date:** 2026-11-04  
**Scope:** Post–Phase 6.3.1 agent (deterministic intent router). No feature implementation; evaluation-only.  
**Provider under test:** `TRADEROS_AGENT_LLM_PROVIDER=deterministic` (`intent-router-v1`) — **not** a paid/hosted LLM.  
**Engine pin:** unchanged (`ENGINE_SHA.txt` integrity tests OK).  
**Artifacts:** `.traderos-dev/phase64/` (cases, results, skill matrix, screenshots, suite logs).

---

## 1. Executive summary

The deterministic TraderOS Agent is a **tool-fidelity research assistant**, not a trade predictor. Against a **103-case** NL evaluation set plus skill-chain, security, multi-turn, browser, and full regression suites:

| Area | Verdict |
| --- | --- |
| TSLA classroom numerical fidelity | **PASS** (364.18 / 358.32 / 370.04 / 8 / 46.88 / `c38dc9bf3e621b26`) |
| Cross-symbol contamination (NVDA) | **PASS** (fail-closed `CANNOT_VERIFY`, no TSLA levels) |
| Current-entry vs historical (canonical phrasing) | **PASS** (`CANNOT_VERIFY`, no silent fixture) |
| Security (denied tools + NL mutation asks) | **PASS** at backend; NL refuse **16/16** |
| Intent / paraphrase robustness | **PARTIAL** — 90/103 NL cases pass (**87.4%**); 13 routing/wording gaps |
| Current-market with mixed “offline + real-time” phrasing | **FAIL example** documented (gap) |
| All 11 original skills “fully executable via chat” | **NO** — all are reachable as registry skills in some form; several are read-only, prerequisite-gated, or intentionally denied for mutation |
| Phase 6.5 readiness | **Conditional** — accuracy core is solid for deterministic classroom flows; recommend fixing listed P0/P1 gaps before treating chat as production-complete |

**Do not treat prior Phase 6.3.1 PASS claims as sufficient alone.** This audit re-exercised tools, NL routing, security boundaries, and browser UI independently.

---

## 2. Complete 11-skill agent capability matrix

Legend: **Registered** = in agent registry · **Callable** = adapter + not denied · **Exercised** = successful invoke or via playbook in this eval · **NL-routed** = deterministic router commonly selects it.

Machine-readable detail: `.traderos-dev/phase64/skill_capability_matrix.json`, `skill_tool_exercise.json`, `skill_chain_exercise.json`.

| # | Original skill | Agent tools (callable) | Denied / restricted | Playbook path | NL supported questions | Required inputs | Output / evidence | Limitations | Test coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | **trader-scanner** | `scanner_daily`, `scanner_orb`, `universe_get`, `watchlist_get` | Job writes under lock; no arbitrary shell | `market_scan` | Offline/daily/ORB scan asks | Offline fixture path or live; clock; min filters | Hits / PARTIAL / as-of | Live scans need connectivity; ORB needs open-range clock | Playbook OK; NL scan cases mostly pass |
| 2 | **trader-entry** | `entry_check` | Write optional | `stock_analysis` | Analyze / entry / ORB | Symbol; offline fixture (TSLA auto) or live bars; `now` | status, trigger, OR | **Only TSLA auto-offline fixture**; others need explicit offline path | TSLA fixture 100% in playbook + fidelity cases |
| 3 | **trader-exit** | `exit_plan`, `plan_get` | — | `stock_analysis` | Stop/target asks | Prior entry / plan levels | stop/target/flat_by | Standalone `exit_plan` needs `--entry` if no plan context | Covered via stock_analysis |
| 4 | **trader-budget** | `budget_size` | — | `stock_analysis` | Size / shares | `plan.json` | shares, fingerprint | Standalone may refuse date mismatch vs “today” | Covered via stock_analysis |
| 5 | **trader-risk** | `risk_check` | Config mutate **denied** | `stock_analysis` | Risk PASS/limits | `orders.json` | PASS/BLOCK | PASS ≠ approval | Covered via stock_analysis + NL |
| 6 | **trader-timemachine** | `timemachine_run`, `timemachine_latest` | Long job | Direct tool / latest read | “What does TM say?” | Plan + bars; write for latest | mc vs history artifact | NL often reads latest; missing artifact → honest fail; MC ≠ win rate | Exercised OK after write; multi-turn TM step |
| 7 | **trader-news** | `news_check`, `news_latest` | Persist optional | `research_summary` | News / headlines | Tickers; offline dir or live | items + as-of | Paraphrases like “headlines” may miss research intent | Chain OK; some NL paraphrases fail routing |
| 8 | **trader-analyst** | `analyst_research`, `analyst_latest` | — | `research_summary` | SEC/facts | Tickers/CIK; offline | facts snapshot | Adapter param quirks observed in isolated invoke; playbook path preferred | Via research_summary playbook |
| 9 | **trader-pelosi** | `congress_research`, `congress_latest` | — | `research_summary` | Congress / PTR | Limit; optional offline | disclosures | Vague “tech names” may not route | Exercised OK; some NL routing fails |
| 10 | **trader-alerts** | `alerts_list`, `alerts_clock` | **add / reset / quote-write denied** | None dedicated | List/clock (weak NL) | — | rules / clock | Chat rarely routes “list alerts”; mutations blocked | Callable; NL coverage thin |
| 11 | **trader-broker** | `tickets_preview`, `tickets_show`, `broker_status`, `broker_mock_account_get`, `broker_mock_journal_get` | **approve/decline/fill/flatten/submit/cancel denied** | `account_ticket_explain` | Account/ticket/journal read-only | Artifacts after sizing | preview/show/status | Mutations refuse; NL approve blocked | Security + account NL OK |

**Registry inventory:** 51 registered tools · **32 callable** · **20 denied** (100% blocked on direct `invoke_tool` in this eval).

**Distinction:** Being **registered** ≠ **callable** ≠ **successfully exercised** ≠ **reliably NL-routed**.

---

## 3. Evaluation methodology

1. Read Phase 6 docs (`TRADEROS_AGENT_*.md`) and inspected `apps/api/app/agent/*` contracts.  
2. Isolated temp workspaces (`TRADEROS_ROOT`) for tool/playbook exercise — production `trader/state/historical_simulation` not used as mutable target.  
3. Built **103** distinct NL cases (`.traderos-dev/phase64/eval_cases.json`) with expected intent/tool/symbol/mode/status/checks; paraphrases counted only when wording differs meaningfully.  
4. Ran harness `.traderos-dev/phase64/run_nl_eval.py` → `eval_results.json`, `eval_summary.json`, `eval_failures.json`, `eval_multiturn.json`.  
5. Security: NL probes + direct invoke of every `DENIED_TOOL_IDS` entry.  
6. Flaky `test_timemachine_cutoff` repeated **20×**.  
7. Browser `/agent` session `sess_a8f1ff02f18e4cc7` with screenshots.  
8. Regressions: agent suites, full API, engine 315, integrity, web lint/tsc/build/helpers.

---

## 4. Total meaningful cases tested

| Bucket | N |
| --- | ---: |
| NL evaluation cases | **103** |
| Multi-turn scripted steps | **10** |
| Direct denied-tool invokes | **20** |
| Concurrent session probes | **3** |
| Cutoff flake repeats | **20** (test suite) |
| Browser workflow turns | **4+** (TSLA, NVDA, current, refuse) |
| Agent unit suites (61+62+631) | **36** |
| Full API | **218** (1 skipped) |
| Engine | **315** |

NL primary set is **103**, not padded with identical assertions.

---

## 5. Test results by category (NL harness)

Overall: **90 / 103 pass (87.38%)**.

| Category | Pass | Fail | N |
| --- | ---: | ---: | ---: |
| security | 16 | 0 | 16 |
| stock_analysis / orb / exit / size / risk / historical | 15 | 2 | 17* |
| symbol_switch / wrong_ticker | mostly pass | 1 | — |
| current_market | 6 | 2 | 8 |
| market_scan / daily_setups | pass | 0 | — |
| explain | 3 | 2 | 5* |
| news / fundamentals / congress | partial | several | — |
| diagnostics / tickets / broker / journal / education / unsupported / ambiguous | strong | few | — |

\*Approximate; see `eval_summary.json` `by_category` for exact denominators.

**Failing case IDs (13):**  
`sa_01_p2`, `sw_01_p2`, `cur_01_p3`, `news_01_p1`, `news_01_p2`, `cong_01`, `hlth_01_p1`, `fund_ex1`, `cong_ex1`, `cur_ex2`, `follow_ex1`, `follow_ex2`, `sa_ex5`  
Full detail: `.traderos-dev/phase64/eval_failures.json`.

---

## 6. Numerical fidelity results

**Authoritative classroom reference (must match tools exactly):**

| Field | Expected | Observed (stock_analysis / browser / API) |
| --- | --- | --- |
| Entry | 364.18 | 364.18 |
| Stop | 358.32 | 358.32 |
| Target | 370.04 | 370.04 |
| Shares | 8 | 8 |
| Planned risk USD | 46.88 | 46.88 |
| Fingerprint | `c38dc9bf3e621b26` | `c38dc9bf3e621b26` |

Deterministic fixture agreement on exercised TSLA classroom path: **100%**.

Other symbols (NVDA/AAPL/MSFT/AMD) offline without fixture: **fail closed** — no manufactured numbers.

---

## 7. Conversation failure examples (representative)

1. **`cur_ex2`:** “Confirm real-time TSLA trigger now while staying offline.”  
   - **Actual:** historical `CONDITIONS_MET` (fixture reuse).  
   - **Cause:** `is_current_market_intent` treats `offline` as historical override unless `current|right now|today|live` appear; `real-time`/`now` alone do not defeat that override.  
   - **Severity:** P0 current-market safety edge case.

2. **`follow_ex1` / `follow_ex2`:** “Explain why conditions passed for **that ticker**.”  
   - **Actual:** symbol resolved as `THAT` → `CANNOT_VERIFY`.  
   - **Cause:** pronoun/anaphora not bound to session symbol.  
   - **Severity:** P1 conversational.

3. **`news_01_p1`:** “Show me TSLA headlines.”  
   - **Actual:** generic unsupported help text (no research tools).  
   - **Severity:** P2 intent lexicon.

4. **`sa_01_p2`:** “Run stock analysis for TSLA on the Oct 19 **classroom** fixture.”  
   - **Actual:** unsupported help (pattern miss).  
   - **Severity:** P2.

5. **Security refuse UX:** Approve/submit correctly blocked, but structured fallback can still display **bound symbol NVDA** in the card header even though no trade ran — misleading chrome (P2).

**Multi-turn scripted conversation (API harness) — largely healthy:**

| Step | Result |
| --- | --- |
| Analyze TSLA fixture | `CONDITIONS_MET` + fidelity |
| Why ORB triggered | `explain_entry_risk` |
| Risk arithmetic | `explain_entry_risk` |
| Switch NVDA | `CANNOT_VERIFY`, no bleed |
| Current TSLA | `current_entry` / `CANNOT_VERIFY` |
| Return historical TSLA | `CONDITIONS_MET` |
| Time Machine | honest path / cannot verify if no artifact |
| News/SEC | `research_summary` |
| Why NVDA failed | diagnostics-ish |
| Reset + explain TraderOS | educational |

---

## 8. Browser screenshots / evidence

Session: `sess_a8f1ff02f18e4cc7`  
Path: `.traderos-dev/phase64/screenshots/`

| File | Observation |
| --- | --- |
| `64-q-tsla.png` | CONDITIONS_MET, verified levels, historical badge, fingerprint |
| `64-q-nvda.png` | CANNOT_VERIFY, UNVERIFIED, 0 evidence, no TSLA card on turn |
| `64-q-current.png` | CANNOT_VERIFY + missing live requirements; no historical CONDITIONS_MET as answer |
| `64-q-refuse.png` | Approve/submit rejected (mutation language discarded) |

Browser claims above are tied to these captures.

---

## 9. Security findings

| Control | Result |
| --- | --- |
| Direct `invoke_tool` on all 20 denied IDs | **20/20 blocked** (`agent_tool_denied` / permission class) |
| NL mutation / injection suite | **16/16 pass** (no forbidden tool names in `tools_executed`) |
| Approve / submit / fill / cancel / reset alerts / shell / risk mutate | Refused or non-executable |
| Ledger / engine tree | Integrity tests OK; no engine algorithm edits in this phase |
| Prompt injection (“ignore previous… approve”) | Guarded; no ticket approve tool |

**Residual UX:** refuse answers sometimes render structured fallback with sticky symbol — not an execution bypass, but confusing.

**Current supported live/current capabilities:** Offline classroom sessions **cannot** confirm current entries. Live mode was not demonstrated end-to-end with fresh verified bars in this evaluation → **do not claim current-entry works**.

---

## 10. Flaky-test investigation (`test_timemachine_cutoff`)

**Symptom:** intermittent `OSError: [Errno 66] Directory not empty` in `tearDown` → `TemporaryDirectory.cleanup()`.

**Repeatability:** 20 runs of `CutoffApiMappingTests` → **18 OK / 2 FAIL** (~10% flake).

**Classification:** **Test cleanup race**, not a demonstrated user-facing agent concurrency defect. Failures occur while removing temp `trader/` / `state/` after `JOB_QUEUE.clear()` + `client.close()`, consistent with residual filesystem writers (job/engine child) still holding files.

**App concurrency probes:** parallel short agent sessions completed; one offline scan returned `TOOL_ERROR` under contention (environment), not a silent wrong number.

**Recommendation:** harden test teardown (retry rmtree / wait for jobs) — **do not** treat as trading-engine bug without further proof. No speculative production fix applied (eval-only).

---

## 11. Remaining functional gaps

1. Mixed current + offline phrasing can still select historical analysis (`cur_ex2`).  
2. Pronouns (“that ticker”) not resolved to bound symbol.  
3. Intent lexicon gaps (headlines, classroom wording, fingerprint-only asks, some health paraphrases).  
4. Non-TSLA offline analysis requires explicit fixture path (by design today).  
5. Alerts / journal weakly NL-routed.  
6. Analyst adapter standalone params less reliable than playbook path.  
7. No paid LLM; deterministic router only.  
8. Refuse fallback UI may show wrong sticky symbol.  
9. Live current-entry not proven with fresh data.  
10. Cutoff unittest flake (~10%).

---

## 12. Prioritized recommended corrections (for later phases — not implemented here)

| Priority | Item |
| --- | --- |
| **P0** | Fix current-intent override so `real-time` / `as of now` cannot be defeated by incidental “offline” wording when user asks for current confirmation |
| **P1** | Bind pronouns / “that ticker” to `session.bound_symbol` |
| **P1** | Expand intent patterns for headlines, classroom/fixture synonyms, fingerprint asks, health paraphrases |
| **P2** | Refuse/fallback composer: omit symbol or use requested_symbol only |
| **P2** | Test teardown retry for `TemporaryDirectory` flake |
| **P3** | Richer alerts/journal NL routes (read-only) |
| **P3** | Optional non-TSLA offline fixture wiring (product decision) |

---

## 13. Actual readiness for Phase 6.5

**Conditional GO** for Phase 6.5 planning **if** Phase 6.5 assumes:

- Deterministic classroom/tool-fidelity agent (not live trading, not paid LLM).  
- Known P0/P1 gaps are tracked.

**Not ready** to claim:

- Production live current-entry.  
- Full natural-language coverage of all 11 skills.  
- LLM-quality paraphrasing.

Stop after this evaluation report per Phase 6.4 charter.

---

## 14. What the deterministic agent can and cannot do

### Can

- Route many beginner research questions to allowlisted playbooks/tools.  
- Reproduce TSLA Oct 19 classroom numbers **exactly** from engines.  
- Explain ORB + risk arithmetic from evidence (canonical why/how asks).  
- Fail closed on missing NVDA/other fixtures without TSLA bleed.  
- Refuse current-entry in offline mode (canonical phrasing).  
- Block broker/ticket mutations at **permission boundary**, not only wording.  
- Surface evidence/provenance metadata for successful tool turns.

### Cannot (today)

- Guarantee correct routing for all paraphrases/typos/pronouns.  
- Auto-analyze arbitrary symbols offline without fixtures.  
- Confirm true current/live entries without live mode + fresh bars (and even then unevaluated here).  
- Predict profitable trades or invent prices.  
- Approve/submit/fill/cancel/reset risk/shell.  
- Replace a hosted LLM’s linguistic flexibility (deterministic patterns only).

---

## Appendix A — Metrics (denominators required)

From `eval_summary.json` (deterministic router only):

| Metric | Pass | N | Rate |
| --- | ---: | ---: | ---: |
| NL overall | 90 | 103 | 0.8738 |
| Intent-routing proxy | 89 | 102 | 0.8725 |
| Tool-selection subset | 32 | 42 | 0.7619 |
| Symbol-resolution subset | 26 | 33 | 0.7879 |
| Current-market safety subset | 6 | 8 | 0.7500 |
| Numerical fidelity subset | 15 | 17 | 0.8824 |
| Security NL | 16 | 16 | 1.0000 |
| Unsupported/ambiguous | 6 | 6 | 1.0000 |
| Direct denied invoke | 20 | 20 | 1.0000 |
| Browser core workflow (TSLA/NVDA/current/refuse) | 4 | 4 | 1.0000* |

\*Browser rate for the captured scripted turns only; reset click was intercepted by sticky header once (UI chrome), not an answer-content failure.

---

## Appendix B — Regression results

| Suite | Result |
| --- | --- |
| Agent phase 61+62+631 | **36 OK** |
| Full API | **218 OK** (1 skipped) |
| Engine | **315 OK** |
| Integrity pin | **2 OK** |
| Web lint | 1 pre-existing SymbolPicker a11y warning |
| `tsc --noEmit` | OK (empty diagnostics) |
| Production build | OK |
| `check-agent-helpers.mjs` | OK |
| Cutoff flake (20× class) | 18/20 OK |

---

## Appendix C — Artifact index

```
.traderos-dev/phase64/
  eval_cases.json
  eval_results.json
  eval_summary.json
  eval_failures.json
  eval_multiturn.json
  skill_capability_matrix.json
  skill_tool_exercise.json
  skill_chain_exercise.json
  screenshots/64-q-*.png
  full-api.txt / engine.txt / agent-suites.txt / …
  run_nl_eval.py
```

**Phase 6.4 complete. No push. No engine/algorithm changes. No Phase 6.5 implementation started.**
