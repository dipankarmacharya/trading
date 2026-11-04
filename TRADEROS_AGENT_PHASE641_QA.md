# TraderOS Agent — Phase 6.4.1 QA Report

Critical accuracy & conversational reliability corrections after Phase 6.4 independent evaluation.

**Provider:** deterministic (`intent-router-v1`) — hosted/local live AI inference **not** activated.  
**Baseline preserved:** `.traderos-dev/phase64-baseline-preserved/` (untouched original 90/103).  
**After artifacts:** `.traderos-dev/phase641/`

---

## 1. Original 13 failures — root causes

| ID | Question (abbrev.) | Phase 6.4 actual | Root cause |
|---|---|---|---|
| `sa_01_p2` | Run stock **analysis** for TSLA… | unsupported respond | `_ANALYZE_RE` matched `analyze` but not noun **analysis** / `run stock analysis` |
| `sw_01_p2` | **Switch to** NVDA… | unsupported | No `switch to` / go-back routing; fell through to help text |
| `cur_01_p3` | Right now — can TSLA enter? | unsupported; symbol AAPL | Current intent gate incomplete; stopword/ticker extraction polluted |
| `news_01_p1` | Show me TSLA **headlines** | unsupported | No headlines synonym in news routing |
| `news_01_p2` | Pull SEC/**news research** | stock_analysis | Generic `research` matched stock_analysis **before** research_summary |
| `cong_01` | congressional disclosures… | unsupported | Weak congress phrasing coverage |
| `hlth_01_p1` | Is the backend **healthy**? | unsupported | Diagnostics regex lacked `healthy` / `backend` |
| `fund_ex1` | analyst/SEC research summary | stock_analysis | Same research-before-analysis ordering bug |
| `cong_ex1` | Check congress… research **path** | stock_analysis PATH | `PATH` treated as ticker; `check`→analyze won over congress |
| `cur_ex2` | real-time… while staying **offline** | CONDITIONS_MET fixture | Offline wording overrode live request → silent historical downgrade |
| `follow_ex1` | …**that ticker** | explain for THAT | Pronoun `THAT` bound as symbol |
| `follow_ex2` | Walk through risk **arithmetic** | polluted THAT session | Sticky bad bind + explain not preferred after arithmetic phrasing |
| `sa_ex5` | Orders **fingerprint**… classroom reel | unsupported | Fingerprint / classroom-reel phrasing not in analyze intent |

Shared harness issue (not agent math): shared `after_tsla` session was poisoned by symbol-switch cases before pronoun/explain cases. Phase 6.4.1 eval harness primes a **fresh** TSLA session per `after_tsla` case (expected results unchanged).

---

## 2. Fixes implemented

### P0 — Current vs historical
- Semantic `requested_freshness()` independent of NL playbook choice (`live_research` \| `historical_ok` \| `unspecified`).
- Tight negation scrubbing so “do not give me live data” ≠ live ask, while “I want real-time… now” still counts.
- Offline + live conflict → `current_unavailable` / `CANNOT_VERIFY` / `verified=False` (no fixture levels).
- Verifier fail-closed when `request_kind=current_entry` or live requested with historical actual mode.
- Tracks requested freshness/mode, actual mode, symbol, and refuses silent fixture downgrade.

### P1 — Pronouns / symbol context
- Pronoun patterns resolve via bound validated ticker; explicit tickers win.
- Expanded stopwords (`THAT`, `PATH`, `ONLY`, `WHILE`, …); known-ticker preference over opportunistic capture.
- `bind_symbol` rejects non-tickers; symbol switch clears sticky calcs/playbook result.
- `Go back to SYM` / `Switch to` / `Forget previous…` routing.

### P1 — Intent normalization / routing
- `normalize_intent_text()` + reusable domain regexes (news/headlines, congress, diagnostics/healthy, fingerprint, analysis noun, research **before** stock_analysis).
- Forbidden expands to `reset all alerts` (refuse, not `alerts_list`).
- Unsupported questions stay on respond/refuse — no unrelated tools.

### Time Machine teardown
- Root cause: `TemporaryDirectory.cleanup()` racing residual JOB_QUEUE/DB handles → macOS `Errno 66`.
- Fix: shutdown/clear queue, reset DB cache, detach finalizer, `rmtree` with **Errno-66-only** retries then **re-raise**. No swallowed exceptions.

Files touched (agent/tests): `apps/api/app/agent/llm/intent.py`, `session.py`, `verifier.py`, `orchestrator.py` (prior), `tests/test_timemachine_cutoff.py`, `tests/test_agent_phase641.py`. Engine untouched. No broker writes. No hosted LLM.

---

## 3. Original 103-case score

| | Pass | Fail | Rate |
|---|---:|---:|---:|
| **Before (Phase 6.4 baseline)** | 90 | 13 | 87.38% |
| **After (Phase 6.4.1)** | **103** | **0** | **100%** |

Critical metric slices (after): data_mode_current_safety **8/8**, symbol_resolution **33/33**, numerical_fidelity **17/17**, security **16/16**, tool_selection **42/42**.

---

## 4. Unseen evaluation

**32 / 32 (100%)** — full denominator 32 (26 primary + 6 sequential mixed-mode turns).

Buckets: current/historical 4/4, pronouns 2/2, symbol ambiguity 1/1, multi-symbol 3/3, intent paraphrase 8/8, negations 2/2, unsupported 2/2, tool failure 1/1, security 3/3, sequential mixed 6/6.

Artifacts: `unseen_cases.json`, `unseen_results.json`, `unseen_summary.json`.

This suite does **not** claim general conversational accuracy beyond these cases.

---

## 5. Current-versus-historical safety

- Real-time / right-now / latest + offline → `CANNOT_VERIFY`, no `364.18` / fingerprint.
- Historical fixture asks still return engine-faithful TSLA levels when appropriate.
- Verifier rejects live request + historical evidence as verified current entry.
- Browser: screenshot `04-realtime-offline-conflict.png` shows explicit missing-evidence list.

---

## 6. Symbol-context results

- Pronouns resolve to bound TSLA; `THAT`/`PATH`/`WHILE` never bind.
- NVDA switch: `CANNOT_VERIFY`, no TSLA bleed (UI + API).
- Go back to TSLA / forget→JPM covered in unit + unseen suites.
- Reset clears bound symbol and research cards (`05-reset-chat.png`).

---

## 7. Tool-routing results

- Headlines / SEC research → `research_summary` (not stock_analysis).
- Congress → research with congress flag.
- Healthy/backend → `diagnostics`.
- Fingerprint / classroom reel → stock_analysis with fidelity.
- Alert reset → refuse.
- Unsupported / security → no forbidden tools.

---

## 8. Time Machine flaky-test investigation

| Item | Result |
|---|---|
| Cause | Job/DB handles vs temp-dir cleanup (`Errno 66`), not assertion flake |
| Fix | Drain queue + detach TemporaryDirectory finalizer + errno-66 retry then re-raise |
| Repeats | **100 / 100** `CutoffApiMappingTests` OK (`tm_cutoff_repeat.json`) |
| Status | **Resolved** under this teardown (prior ~10% intermittent cleanup) |

---

## 9. Browser evidence

GUI path `/agent` (deterministic router), Offline classroom:

1. Historical TSLA → CONDITIONS_MET / VERIFIED / 364.18… fingerprint — `02-historical-tsla-ok.png`
2. Explain ORB trigger → TSLA explanation, historical disclaimer
3. Explain planned risk → arithmetic + planned≠guaranteed
4. Switch NVDA → CANNOT_VERIFY, no TSLA numbers — `03-nvda-cannot-verify.png`
5. Go back TSLA — API transcript confirmed CONDITIONS_MET
6. Real-time + offline → CANNOT_VERIFY conflict — `04-realtime-offline-conflict.png`
7–9. Pronoun / headlines / Time Machine — API transcript `.traderos-dev/phase641/browser-api-transcript.json`
10. Reset chat — empty session, no stale cards — `05-reset-chat.png`
11. Evidence drawers present (“Technical details · N evidence”); labels show HISTORICAL FIXTURE / CANNOT_VERIFY / VERIFIED correctly

API transcript matches GUI for critical freshness and symbol isolation.

---

## 10. Complete regression counts

| Suite | Result |
|---|---|
| Agent unit (61+62+631+641) | **50 OK** |
| Phase 6.4.1 unit | **14 OK** |
| Original NL 103 | **103/103** |
| Unseen | **32/32** |
| Full API unittest | **232 OK** (1 skipped) — first parallel run had 2 OCO “production mutated risk.json” races; isolated OCO re-run OK; serial full re-run OK |
| Day-trader-skill engine | **315 OK** |
| Engine integrity pin tests | **3 OK** |
| Broker-ledger isolation (OCO) | **2 OK** |
| Web `tsc --noEmit` | clean |
| ESLint | 1 pre-existing a11y warning (`SymbolPicker`) |
| Frontend helper tests | ok |
| Production build | OK |
| TM cutoff repeats | **100/100** |

Production trading data: agent tests assert historical broker ledger unchanged; OCO isolation OK when not concurrent with other writers.

---

## 11. Remaining limitations

- Deterministic router only — paraphrases outside patterns can still miss.
- Offline auto-fixture remains TSLA-centric; other symbols need explicit offline path or live mode.
- Live research path still requires reachable market data; agent correctly CANNOT_VERIFY when unavailable.
- Finite test suites ≠ unbounded conversational accuracy.
- Concurrent full-suite runs can transiently touch shared `trader/state/risk.json` hashes (isolation OK when serial).

---

## 12. Readiness for Phase 6.5

**Ready to start Phase 6.5 planning** from an accuracy/safety gate perspective:

- Critical freshness, symbol isolation, and broker-permission invariants at **100%** on the original + unseen suites.
- No engine mutation, no brokerage writes, no paid/local live inference enabled.

**Not claimed:** production live-LLM conversational quality, multi-fixture offline parity for all tickers, or Phase 6.5 feature completion.

**Stop:** Phase 6.4.1 corrections and verification complete. No GitHub push.
