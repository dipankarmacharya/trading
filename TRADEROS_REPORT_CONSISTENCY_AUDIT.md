# TraderOS Report Consistency Audit

**Date:** 2026-11-05  
**Exact ask:**  
`Scan the market using the latest available data. Explain when the data was recorded, which stocks matched the scanner, why they were selected, which original-tool checks completed, and what is still missing. Explain everything as if I'm new to trading.`

**Constraints honored:** No paid OpenAI · no trading writes · no engine algorithm edits · no GitHub push · stop after this report.

---

## 1. Root causes

| Symptom | Cause |
| --- | --- |
| Narrative **8** vs card **7** | Not a random bug: scanner tool returned **8** raw hits including **BRK.B**. Agent selection only accepts plain A–Z tickers (≤5), so **BRK.B** was dropped → **7** eligible / unique. Narrative used `scan.hit_count` (raw); card used `counts.total_matches` (eligible). |
| Phantom **2026-10-19** ORB evaluation | On live SKIPPED paths, `_analyze_symbol_isolated` defaulted `now` to the classroom clock and still attached `analysis_setup=orb` + `DIFFERENT_SETUP` thesis text claiming a separate evaluation ran. |
| Analysis clock **Unavailable** while narrative implied analysis | Live runs correctly had `clock_now=None`, but thesis prose invented analysis session dates. |
| Technical codes / Markdown in cards | Card surface showed `SKIPPED`, `DIFFERENT_SETUP`, and raw `**…**` markers from `thesis_plain_english`. |
| BAC / trade-entry suggestions | Beginner next-step hard-coded “Explain BAC…”. Workflow turns with `status=CANNOT_VERIFY` fell into generic follow-up chips (“Historical TSLA” / entry asks) instead of report-derived chips. |

Scanner outputs were **not** altered to force 8=7. Counts are now labeled from one canonical `display_counts` / `report_count_snapshot`.

---

## 2. Exact scanner counts and meanings

Observed on the delayed Yahoo path (as-of **2026-11-04 close**):

| Metric | Meaning | Value |
| --- | --- | --- |
| `raw_scanner_hits` | Hits returned by original `scanner_daily` | **8** |
| `eligible_setup_hits` / `total_matches` | Hits kept after A–Z ticker normalization | **7** |
| `unique_eligible_symbols` | Unique eligible tickers | **7** |
| `dropped_ineligible_hits` | Scanner hits excluded from selection only | **BRK.B** (1) |
| `duplicate_hit_count` | Extra hits collapsed onto same ticker | **0** |
| `selected` | Cap-3 scan-order examples | **3** (TSLA, AAPL, AMZN) |
| `tool_chains_completed` | Entry→exit→size→risk completed | **0** |
| `scanner_theses_confirmed` | SAME_SETUP + confirmed | **0** |
| `skipped` | Deeper analysis not run | **3** |

Narrative and card both present **raw 8** and **eligible/unique 7**, with BRK.B called out.

---

## 3. Actual tool calls and skipped steps

For **TSLA / AAPL / AMZN** on this delayed live report:

| Step | Status | Truth |
| --- | --- | --- |
| Daily scanner | Ran | Yahoo delayed close |
| Data compatibility | **SKIPPED** | `live_or_unspecified_mode_no_auto_fixture` — no compatible recent intraday chart |
| ORB entry | **Not called** | |
| Exit planning | **Not called** | |
| Position sizing | **Not called** | |
| Risk checks | **Not called** | |
| Historical fixture reuse | **None** | No classroom chart substituted |

After fix: `analysis_setup` / `analysis_session_date` are cleared on SKIPPED; `setup_relationship=CANNOT_VERIFY`; thesis states tools were **not** run.

---

## 4. Before / after beginner response

### Before (broken)

- “Found **8** chart-pattern matches” while card showed **7 / 7**.
- Cards claimed a separate **orb** evaluation on **2026-10-19** despite SKIPPED.
- Next step mentioned **BAC**; follow-ups could offer entry / Historical TSLA unrelated to the report.

### After (deterministic)

```text
Bottom line: The scanner returned 8 chart-pattern hits. After keeping only
supported tickers, that is 7 unique symbols. I looked more closely at 3 of
them. 0 still match the scanner's original reason after a separate check.

What data is this? Delayed path (as-of 2026-11-04 close).

TSLA / AAPL / AMZN: matched scanner patterns on 2026-11-04; no compatible
recent analysis chart → no entry/exit/sizing/risk tools ran; original pattern
not independently confirmed.

Next step: e.g. “What’s missing for TSLA?”
```

Card: Raw scanner hits **8** · Eligible/unique **7 / 7** · Analysis clock **Not run (no compatible recent chart)** · badges **Additional analysis not run**.

---

## 5. Browser proof

Fresh `/agent` session, exact user question:

- DELAYED · newly calculated · `model_calls=0`
- Narrative and card agree on **8** raw / **7** unique
- TSLA, AAPL, AMZN preserved; no phantom Oct 19 in the answer body
- Follow-ups: “What’s missing for TSLA?”, compare setups, freshness, why analysis wasn’t completed — **no BAC**, **no enter-completed**
- Static starter grid may still mention classroom Oct 19 (global prompts), not the turn answer

Artifacts:

- `.traderos-dev/report-consistency/screenshots/report-consistency-beginner-latest.png`
- `.traderos-dev/report-consistency/api-trace.json`

---

## 6. Regression counts

| Suite | Result |
| --- | --- |
| `tests.test_agent_report_consistency` | **3** passed |
| All `test_agent*.py` | **362** passed |
| Full `apps/api` `test_*.py` | **544** passed (**1** skipped) |
| Frontend typecheck | Clean |
| Engine tree | Unchanged |
| Broker / hist ledger | Unchanged by research path |
| Hosted OpenAI | Disabled on acceptance turn |

---

## 7. Remaining limitations

1. Live delayed **scan** works; deeper ORB analysis still needs compatible recent intraday charts (otherwise honest SKIPPED).
2. Dotted tickers like **BRK.B** remain scanner-visible but selection-ineligible until a separately reviewed ticker-normalization change.
3. Global “Suggested questions” tiles still advertise classroom TSLA fixture copy; turn-level **Try next** chips are report-derived.
4. True CURRENT / realtime analysis feeds still require approved vendors.

---

## Change index

- `apps/api/app/agent/research_workflow.py` — canonical counts, SKIPPED truthfulness, plain-language theses/summaries
- `apps/web/src/components/agent/AgentResearchWorkflowCard.tsx` — labeled counts, plain badges, strip markdown
- `apps/web/src/lib/agent/prompts.ts` + `AgentMessageList.tsx` — report-aware follow-ups
- `apps/api/tests/test_agent_report_consistency.py`

**Stop.** No GitHub push.
