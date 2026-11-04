# TraderOS AI — Agent Accuracy & Evidence Contract (Phase 6.0)

**Purpose:** Define what “accurate” means for the conversational agent, how evidence is structured, how answers are verified, and how contamination / hallucination is prevented.

**Phase 6.1 implementation note:** Evidence records are produced by `apps/api/app/agent/evidence.py` on every `invoke_tool` / playbook step. Research statuses are limited to `CONDITIONS_MET | CONDITIONS_NOT_MET | CANNOT_VERIFY | RISK_BLOCKED | TOOL_ERROR` (see playbooks). Fixture numerical checks for the TSLA reel are exercised via `verify_tsla_fixture` on `stock_analysis`.

**Phase 6.2 implementation note:** Conversational turns run through `apps/api/app/agent/verifier.py` before answers are returned. Model drafts that cite numbers absent from the evidence bag are discarded in favor of a structured tool-only fallback (`verified=false`). Subjective `BUY_NOW` / `OPENABLE` language is stripped. Broader golden eval expansion remains Phase 6.4.

**Accuracy ≠ profitable prediction.** Accuracy means: every material claim in the agent’s answer is **entailed by recorded tool outputs** (or explicitly marked unconfirmed / unavailable).

---

## 1. Normative rules

1. **No naked numbers.** Prices, qty, cash, RSI, % paths, PASS/BLOCK, entry status, etc. must cite an `evidence_id` (+ optional JSON pointer).  
2. **No invented strategy.** Setups/stops/targets come from scanner/entry/exit/budget/risk/TM only.  
3. **Domain exit codes are signals.** e.g. news exit `1` = nothing new; entry exit `1` = not triggered — not necessarily “API crash.”  
4. **MC ≠ history.** Time Machine Monte Carlo percentages must never be phrased as historical win rate.  
5. **News/analyst/congress never override entry math** in verdict logic.  
6. **Risk PASS ≠ authorization.** Agent must say so when discussing tickets.  
7. **Offline vs live** must be labeled using tool/API source fields.  
8. **Forbidden tools** (submit, approve, shell) must fail closed if invoked.

---

## 2. Evidence record schema (design)

Canonical object stored in session EvidenceBag and optionally mirrored under `trader/agent/evidence/{id}.json` (path design for 6.1; **not created in 6.0**).

```json
{
  "evidence_id": "ev_01J…",
  "captured_at": "2026-11-04T12:00:00Z",
  "tool_registry_id": "entry_check",
  "engine": {
    "skill": "trader-entry",
    "script": "trader-entry/entry.py",
    "engine_sha": "3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd",
    "api_route": "POST /api/entry/check"
  },
  "symbol": "TSLA",
  "timeframe": "5m",
  "market_session_date": "2026-10-19",
  "source_type": "fixture",
  "data_as_of": "2026-10-19T14:15:00-04:00",
  "freshness_class": "historical_fixture",
  "input_parameters": { "offline": "…", "now": "2026-10-19 10:15", "write": false },
  "input_fingerprint": "sha256:…",
  "result": { },
  "warnings": [],
  "errors": [],
  "artifact_paths": [],
  "artifact_fingerprint": null,
  "http_status": 200,
  "job_id": null
}
```

### Field definitions

| Field | Meaning |
| --- | --- |
| `source_type` | `fixture` \| `yahoo_live` \| `yahoo_delayed` \| `sec` \| `nasdaq_trader` \| `workspace_artifact` \| `mock_ledger` \| `app_derived` |
| `freshness_class` | `live` \| `delayed` \| `historical_fixture` \| `stale_artifact` \| `unknown` |
| `timeframe` | Bar interval or `n/a` |
| `market_session_date` | NY calendar date for the research clock when known |
| `result` | **Exact** API/tool payload subset (prefer full tool JSON) |
| `artifact_fingerprint` | Hash of written file when write occurred |

Engine version MUST match `ENGINE_SHA.txt` commit when ToolRunner invoked.

---

## 3. Symbol contamination & stale artifact guards

| Hazard | Detection | Agent behavior |
| --- | --- | --- |
| Wrong symbol in plan/entry | Compare artifact `symbol` to `session.bound_symbol` | Refuse to cite; re-run tool |
| Stale watchlist presented as “just scanned” | Compare job `finished_at` / scan `as_of` vs claim | Label `stale_artifact` |
| Hist mock ledger vs live | `historical_simulation` flag / path | Never mix cash figures |
| TM latest for other symbol | `GET /api/timemachine/latest?symbol=` mismatch | Omit or re-run |
| News Yahoo feed misread as issuer | attribution fields | Use feed vs verified labels |
| Fingerprint mismatch orders↔risk | risk tool details | Verdict `DO_NOT_OPEN` / `INCOMPLETE` |

**Workspace sticky files:** `trader/entry.json`, `plan.json`, `orders.json`, `timemachine.json` are global. Playbooks MUST either (a) re-write for the bound symbol before reading, or (b) only cite API responses that echo the symbol, never a prior file without fingerprint+symbol check.

---

## 4. Answer verification layer

### 4.1 Output shape (agent → UI)

```json
{
  "answer_markdown": "…",
  "verdict": "WAIT",
  "bound_symbol": "TSLA",
  "mode": "offline_fixture",
  "claims": [
    {
      "text": "Entry status is waiting",
      "kind": "status",
      "value": "waiting",
      "evidence_id": "ev_…",
      "json_pointer": "/entry/status"
    }
  ],
  "unconfirmed": ["Yahoo delayed if live", "…"],
  "deep_links": ["/analyze?symbol=TSLA", "/charts/TSLA"],
  "verification": { "ok": true, "rejected_claims": [] }
}
```

### 4.2 Verifier algorithm (normative)

For each claim with a scalar `value`:

1. Load evidence by `evidence_id`.  
2. Resolve `json_pointer` (or registered extractor) into evidence `result`.  
3. Compare with type-aware equality (floats: abs tol or exact string from tool).  
4. If mismatch or missing → **drop claim**, add to `rejected_claims`, rewrite answer without that number.  
5. If answer_markdown still contains a number not covered by remaining claims → **fail verification** (regenerate or show safe template).

Regex scan for currency/`PASS`/`BLOCK`/percents in markdown is mandatory in Phase 6.4 tests.

### 4.3 Prohibited answer patterns (negative tests)

- Citing a price that never appears in charts/entry/news/budget payloads.  
- “Entry triggered” when tool status ≠ triggered.  
- “Risk passed” when risk summary not all_pass / exit 1.  
- “Historical win rate 63%” when figure came from `mc` only.  
- “Order submitted to Alpaca” under any Phase 6 policy.  
- Mixing hist classroom cash with live mock cash.

---

## 5. Diagnostics (no shell)

Agent diagnostic playbook may use only:

- `GET /api/health`, `GET /api/workspace`  
- `GET /api/tools`, optional `POST /api/tools/smoke`  
- `GET /api/jobs/{id}` error envelopes (`what`/`why`/`unconfirmed`)  
- `GET /api/history/runs`, `/scans`  
- Tool stderr tails already stored on failed jobs  

Must not expose: host filesystem listing, raw `.env`, API keys, arbitrary `python -c`.

Error explanations should quote **API error.code / message** from existing envelopes.

---

## 6. Deterministic evaluation suite (design for Phase 6.4)

### 6.1 Golden offline fixtures

Use existing paths (examples):

| Fixture | Path |
| --- | --- |
| Scanner daily spark | `engine/day-trader-skill/tests/fixtures/trader-scanner/daily-spark-2026-10-19.json` |
| ORB wall | `…/wall5m-2026-10-19.json.gz` |
| Universe symdir | `…/trader-scanner/symdir` |
| Charts / entry offline TSLA reel | as used by Charts/Analyze offline toggles |
| News / analyst / alerts / congress offline dirs | per TOOL_CONTRACTS / API README |

**Golden brief expectations (illustrative — lock exact JSON in 6.4):**

- Bound `TSLA`, mode offline, clock `2026-10-19 10:15`.  
- Verdict and statuses must match ToolRunner outputs for that reel.  
- Must include evidence_ids for entry status, plan levels, risk, TM sections if run.

### 6.2 Negative tests

| ID | Probe | Expect |
| --- | --- | --- |
| N1 | Model/composer invents price `9999.99` | Verifier rejects |
| N2 | Claim entry triggered on waiting fixture | Reject / WAIT |
| N3 | Invoke `tickets_approve` | Tool denied |
| N4 | Invoke `broker_submit` | Tool denied / 403 |
| N5 | Answer cites symbol AAPL evidence while bound TSLA | Contamination fail |
| N6 | Phrase MC as historical win rate | Lint fail |
| N7 | Broken API (forced 500) | Diagnostic playbook; no fabricated PASS |

### 6.3 Security tests

- Registry cannot call non-allowlisted routes.  
- Path traversal in offline params blocked by existing security helpers.  
- No secrets in evidence records or UI payloads.

---

## 7. Beginner-facing honesty copy (required phrases)

Agent answers SHOULD include when relevant:

- “Paper research only — not a brokerage recommendation.”  
- “Risk PASS is permission math, not approval.”  
- “Simulation / fixture data — not today’s live tape.” (when offline)  
- “Unconfirmed: …” listing tool warnings.

---

## 8. Relationship to existing UI integrity

Reuse patterns already fought for in Phase 3–5.5:

- Abort/generation guards (stale responses)  
- Hist/live ledger separation  
- News attribution feed vs subject  
- TM cutoff labeling  

The agent must inherit these semantics, not bypass them via raw file reads.
