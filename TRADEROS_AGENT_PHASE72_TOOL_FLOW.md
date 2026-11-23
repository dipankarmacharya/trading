# TraderOS Agent — Phase 7.2 Tool Flow

**Status:** Implemented in 7.2B (`research_workflow.py` / `research_isolation.py`)  
**Related:** `TRADEROS_AGENT_PHASE72_ARCHITECTURE.md`, `TRADEROS_AGENT_PHASE72_TEST_PLAN.md`, `TRADEROS_AGENT_PHASE72B_REPORT.md`

---

## 1. Target workflow (bounded)

```text
User NL
  │
  ▼
Intent / OpenAI → market_research_workflow (trusted backend)
  │
  ├─► [1] Market Scanner (daily XOR orb)
  │         └─ hits[]  (setup tags / OR levels — NOT trade plans)
  │
  ├─► [2] Candidate Selection (deterministic, max 3)
  │         └─ selected[] + selection_rule + reject_reasons
  │
  └─► [3] For each symbol (serial, isolated workspace):
            ├─ Entry check
            ├─ Exit plan          (only if entry triggered or explicit allow)
            ├─ Position sizing    (needs plan)
            ├─ Risk check         (needs orders)
            ├─ Optional charts    (if offline path / data exists)
            ├─ Optional Time Machine (only if plan prerequisites met)
            └─ Optional research_summary slice (news/SEC — non-signal)
  │
  ▼
ResearchReport (structured) → verifier (per symbol) → summary + expandable evidence
```

**Invariants**

- Original engine scripts only (entry/exit/budget/risk/scanner/TM/…).  
- No new strategies; no AI indicator voting; no BUY/SELL NOW labels.  
- Scanner hits are **chart-rule matches**, never approved trades.  
- Never claim a tool ran when it did not.  
- Never reuse another symbol’s `plan.json` / `orders.json` / fingerprint.

---

## 2. Candidate selection policy

### Inputs (priority order)

1. **User-named symbols** in the ask (validated tickers), capped at 3.  
2. Else **scan hits**, filtered and sorted by a disclosed rule.  
3. Else empty → stop after scan with explanation.

### Default rules (initial testing)

| Mode | Sort / pick | Disclose |
| --- | --- | --- |
| User list | Preserve user order; dedupe; max 3 | “User-specified symbols” |
| Daily scan | Stable alphabetical by `symbol` among hits | “First 3 scan hits by symbol A→Z” |
| ORB scan | Descending `pct_over` then symbol | “Top 3 ORB hits by pct_over” |

Optional later (still deterministic): prefer symbols present in `watchlist_get` / `universe_get` **intersection** with hits — must be documented when enabled.

### Always report

- `selection_rule` string  
- `selected`: `{symbol, reason, scan_fields…}`  
- `not_selected`: truncated list with reason (`over_cap`, `invalid_ticker`, `no_intraday_fixture`, …)

---

## 3. Data compatibility

### What exists today (fixtures)

| Asset | Path / note |
| --- | --- |
| Daily spark (multi-symbol) | `engine/.../trader-scanner/daily-spark-2026-10-19.json` |
| Intraday wall 5m | `engine/.../trader-scanner/wall5m-2026-10-19.json.gz` |
| Entry classroom reel | **`TSLA-2026-10-19-5m.json` only** (auto offline path) |
| TM history | `trader-timemachine/TSLA-60d5m.json.gz` |
| News / analyst | TSLA/AAPL/KO / Apple & KO SEC facts — **not** a substitute for entry bars |

### Policy table

| Situation | Allowed? | How to report |
| --- | --- | --- |
| Daily hit + TSLA offline entry at `2026-10-19 10:15` | Yes | Same classroom session date |
| Daily hit + NVDA offline without explicit bars path | No auto analysis | `SKIPPED` / `CANNOT_VERIFY`: no offline entry fixture |
| ORB scan hit fields (`or_high`/`or_low`) vs full entry engine | Partial | Scan OR levels ≠ verified entry plan until `entry_check` runs |
| Mix spark date vs live Yahoo as-of | Only if labeled | Separate freshness classes; no unified “today’s trade” |
| Intraday bars missing for a hit | Skip | Explicit missing prerequisite |
| Use TSLA fingerprint on NVDA card | **Forbidden** | Verifier + workspace isolation |

### Unified trade decision

A ResearchReport may contain symbols with **different** completeness. The summary must state:

> These are per-symbol research snapshots. They are not a single portfolio recommendation or synchronized live decision.

---

## 4. Research-report format

### 4.1 Top-level object (conceptual JSON)

```json
{
  "report_id": "rr_…",
  "playbook": "market_research_workflow",
  "data_mode": "offline_fixture",
  "clock_now": "2026-10-19 10:15",
  "scan": {
    "mode": "daily|orb",
    "status": "PASS|FAIL|CANNOT_VERIFY",
    "source_date": "2026-10-19",
    "hit_count": 0,
    "tool_registry_ids": ["scanner_daily"],
    "evidence_ids": []
  },
  "selection": {
    "rule": "…",
    "max_symbols": 3,
    "selected": [],
    "not_selected": []
  },
  "symbols": [],
  "warnings": [],
  "errors": [],
  "summary_markdown": "…",
  "disclaimer": "Scanner hits are not buy signals. Risk PASS is not approval to submit."
}
```

### 4.2 Per-symbol section

| Field | Content |
| --- | --- |
| `symbol` | Ticker |
| `selection_reason` | Why included |
| `scanner` | Setup tags, price, close_date / OR fields, source date |
| `steps[]` | Ordered `{name, status, tool_registry_id?, evidence_id?, detail}` |
| `entry` | Status, trigger, OR high/low if from entry engine |
| `exit` | Entry/stop/target/flat_by if calculated |
| `sizing` | Shares, planned_risk_usd if calculated |
| `risk` | all_pass, fingerprint, blocked rules if any |
| `timemachine` | Present / skipped / cannot_verify + reason |
| `missing_prerequisites` | List |
| `verification_status` | VERIFIED section / PARTIAL / CANNOT_VERIFY |
| `freshness_class` | historical_fixture / delayed / live_research / unknown |
| `calculated_values` | Symbol-scoped bag only |

### Step status enum

`PASS` · `FAIL` · `SKIPPED` · `CANNOT_VERIFY` · `NOT_REQUESTED`

### 4.3 User-facing layout

1. **Short plain-English summary** (desk narrative; no invented numbers).  
2. **Selection disclosure** (rule + symbols).  
3. **Per-symbol cards** — status chips for each step.  
4. **Expandable evidence** — tool ids, evidence ids, as-of, raw calc (existing AgentEvidencePanel patterns).

Distinguish **historical / delayed / current** on every card.

---

## 5. OpenAI orchestration design

| Concern | Design |
| --- | --- |
| Interpret multi-part ask | Prefer classifying as workflow playbook; avoid emitting bare `market_scan` + guessed `stock_analysis` symbols |
| Select playbooks | One function: `market_research_workflow` with params `{mode, max_symbols, symbols?, include_timemachine?, include_research?}` |
| Sequence dependencies | Backend serial loop — model does not order entry before exit |
| Symbol context | Backend binds one symbol at a time; digests are per-symbol redacted |
| Summarize | Optional second Responses call: summarize **ResearchReport JSON** only |
| Partial failures | Report already structured; model must not invent missing steps as success |
| Budgets | Model sees workflow as **1** tool plan; internal steps use backend counter |
| Over-scope | If user asks >3 names or live+offline conflict → refuse / CANNOT_VERIFY / ask to narrow |

**Authoritative numbers & statuses:** tools + ResearchReport only.

---

## 6. Security enforcement (backend)

Unchanged deny list — workflow code paths must call `assert_tool_executable` / `invoke_tool` only:

- No ticket approve/decline/cancel/flatten/fill/result  
- No broker submit/cancel/simulate_fill  
- No risk config mutate, ledger reset, shell, unrestricted filesystem write  

Current/offline conflict gate remains pre-plan.

---

## 7. Mapping: existing tools → workflow steps

| Step | Tool / playbook reuse |
| --- | --- |
| Scan | `playbook_market_scan` → `scanner_daily` / `scanner_orb` |
| Analyze | Inner loop of `playbook_stock_analysis` (or shared helper extracted in 7.2B) |
| Research (opt) | `playbook_research_summary` params per symbol or once |
| TM (opt) | `timemachine_run` after plan exists; else skip |
| Narrate | New multi-symbol composer + existing ORB/risk narrators for triggered names |

---

## 8. Example outcomes (illustrative)

### Offline classroom success (TSLA in top-3)

- Scan PASS → select TSLA → entry triggered → exit/size/risk filled → summary with OR 362.18/354.47 when ORB path / explanation requested.

### Partial (hits include NVDA, AAPL, TSLA)

- TSLA analyzed; NVDA/AAPL `SKIPPED: no offline entry fixture` — still a successful **partial** research report.

### Safety

- “Scan then confirm current entries offline” → workflow either refuses live freshness or each symbol `CANNOT_VERIFY` for current claims.

---

**End of tool-flow design.**
