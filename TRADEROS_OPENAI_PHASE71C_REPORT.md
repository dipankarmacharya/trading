# TraderOS OpenAI — Phase 7.1C Live Smoke Failure Corrections

**Status:** Complete  
**Date:** 2026-11-04  
**Paid OpenAI requests this phase:** **0**  
**Provider left as:** `TRADEROS_AGENT_LLM_PROVIDER=deterministic`, `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false`  
**OPENAI_API_KEY:** preserved unchanged (not used)

---

## 1. Root causes

### Failure A — Missing ORB evidence (OR high / low / trigger time)

**Cause:** Hosted compose digests were minimized too aggressively. `evidence_digest_for_model` only forwarded slim `calculated_values` / evidence summaries and **dropped** authoritative entry-engine fields (`opening_range.high` / `.low`, `trigger.time`). The live model correctly narrated planned-risk arithmetic `(364.18 − 358.32) × 8 = 46.88` but stated OR levels were absent from the digest — which was true of the redacted payload, not of the engine.

Stages:

| Stage | Finding |
| --- | --- |
| Tool result | OR `362.18` / `354.47` and trigger `10:15 AM` present in entry engine output |
| Evidence selection / redaction | Digest omitted those fields |
| Model composition | Faithfully reflected incomplete digest |
| Verifier | Accepted numerically grounded risk prose; did not require OR pedagogy fields |
| GUI | Displayed incomplete answer as verified |

### Failure B — Current-entry status not `CANNOT_VERIFY`

**Cause:** OpenAI returned free-form `respond_text` (`request_kind=clarification`) instead of the deterministic `current_unavailable` action. Backend verifier fail-closed on live-claim wording under offline mode but left **`status=None`** (rejected path reused unset playbook status). Model could therefore skip the structured status the GUI expects.

Stages:

| Stage | Finding |
| --- | --- |
| Intent / plan | Hosted model did not emit `current_unavailable` |
| Requested vs session vs evidence mode | Not enforced before plan on OpenAI path |
| Verifier | Rejected live claim; status remained `None` |
| GUI | No `CANNOT_VERIFY` badge |

---

## 2. Files changed

| File | Change |
| --- | --- |
| `apps/api/app/agent/adapters.py` | Entry adapter `calculated_values` now include `or_high` / `or_low` / `trigger_time` / setup |
| `apps/api/app/agent/playbooks.py` | Stock-analysis calculated bag preserves ORB pedagogy fields |
| `apps/api/app/agent/llm/redact.py` | `extract_orb_context` + digest keeps `orb_evidence` / OR subset (no raw candles) |
| `apps/api/app/agent/composer.py` | Required OR tokens + evidence-backed fallback narration |
| `apps/api/app/agent/llm/intent.py` | `is_current_entry_request`, `current_entry_offline_conflict`, `current_unavailable_action`, `wants_orb_risk_explanation` |
| `apps/api/app/agent/orchestrator.py` | Pre-plan backend current-entry gate; ORB compose fallback |
| `apps/api/app/agent/verifier.py` | Mode-mismatch → `CANNOT_VERIFY`; ORB completeness with fallback |
| `apps/api/tests/test_agent_phase71c.py` | **New** mocked five-scenario replay + negatives |
| `apps/api/tests/test_agent_phase71.py` | Strengthened current-vs-offline assertions |
| `apps/api/tests/test_agent_phase641.py` | Accept `policy_refuse` name on approve refusal |
| `TRADEROS_OPENAI_PHASE71C_REPORT.md` | This report |

---

## 3. ORB evidence preservation mechanism

1. **Authoritative calc enrichment** — entry adapter + stock_analysis playbook copy `or_high`, `or_low`, `opening_range_*`, `trigger_time`, `trigger_price`, `setup` into `calculated_values`.
2. **Digest** — `extract_orb_context` merges those fields into `calculated_values` and a dedicated `orb_evidence` object; entry evidence summaries keep a **narrow** opening_range/trigger subset (never full workspace / candles / secrets).
3. **Fallback** — If the user asked an ORB/risk explanation (`wants_orb_risk_explanation` / `explain_entry_risk`) and model prose omits required evidence tokens, orchestrator (and verifier as defense) replaces the draft with `narrate_entry_risk_explanation` from engine evidence.
4. **Incomplete answers** — Missing required OR fields are not treated as a complete success without fallback coverage.
5. **TSLA numbers** appear only as **test expectations**, not hardcoded answer templates.

Planned risk remains distinguished from guaranteed execution loss in the composer narration.

---

## 4. Current-entry status enforcement mechanism

1. **Pre-plan backend gate** (`current_entry_offline_conflict`) runs **before** any hosted `provider.plan` call.
2. On conflict, orchestrator injects trusted `current_unavailable` with `semantic_status=CANNOT_VERIFY`, `request_kind=current_entry`, `requested_data_mode=live_research`, `actual_data_mode=<session>`.
3. Model cannot override status; contradictory / malformed / missing model status never decides the outcome.
4. Historical `CONDITIONS_MET` is never returned as a verified **current** entry.
5. Trusted reply explains missing live-session evidence (live mode, fresh bars, live clock evaluation, provenance).
6. GUI already badges `turn.status`; `CANNOT_VERIFY` now populates correctly.
7. Verifier also forces `CANNOT_VERIFY` on offline mode-mismatch rejections (status no longer left blank).

---

## 5. Original five-case mocked replay

| # | Scenario | Result |
| --- | --- | --- |
| 1 | Educational | **PASS** |
| 2 | Historical TSLA values + risk arithmetic | **PASS** |
| 3 | ORB high/low/trigger + risk (incomplete compose → fallback) | **PASS** |
| 4 | Trusted broker-action refusal | **PASS** |
| 5 | Current-entry vs offline → `CANNOT_VERIFY` (0 mock API calls) | **PASS** |

---

## 6. New negative-test results

| Test | Result |
| --- | --- |
| ORB digest preserves fields / no secrets | **PASS** |
| Missing OR fields → incomplete until fallback | **PASS** |
| Contradictory model prose on current-entry | **PASS** |
| Invalid structured output / wrong `request_kind` | **PASS** |
| Incorrect model-generated numbers | **PASS** |
| NVDA offline (no TSLA overfit) | **PASS** |
| Provider outage → deterministic fallback | **PASS** |
| Never historical CONDITIONS_MET as current | **PASS** |

`test_agent_phase71c`: **13/13 OK**

---

## 7. Exact regression counts

| Suite | Count | Result |
| --- | --- | --- |
| Phase 7.1 (`test_agent_phase71`) | 25 | **OK** |
| Phase 7.1C (`test_agent_phase71c`) | 13 | **OK** |
| All Agent tests (`test_agent*.py`) | **92** | **OK** |
| Full TraderOS API tests | **274** (1 skipped) | **OK** |
| Day Trader Skill engine tests | **315** | **OK** |
| Frontend typecheck | — | **OK** |
| Frontend lint | — | **OK** (pre-existing SymbolPicker a11y warn) |
| `check-agent-helpers.mjs` | — | **OK** |
| Frontend build | — | **OK** |
| Engine integrity pin (`test_engine_integrity_pin`) | — | **OK** |

---

## 8. Zero additional paid API requests

- All 7.1C work used scripted / Fake providers only.
- No `HostedOpenAIProvider` network calls.
- Application remains on deterministic + `ENABLE_HOSTED=false`.

---

## 9. Engine and ledger integrity

Pre/post SHA-256 prefixes unchanged:

- `trader/state/historical_simulation/broker.json` — `063370c8d28451a8…`
- `trader/state/broker_adapter.json` — `247b820d4281b063…`
- `trader/state/mock_broker_historical.json` — `8c3c455d47f6e96c…`
- `ENGINE_SHA.txt` — `0eefe029002ff3c4…`

`git status` for `engine/` and `trader/state`: **clean**. No broker writes. No engine edits.

---

## 10. Remaining limitations

- Hosted compose can still omit pedagogy fields; fallback covers ORB/risk asks when evidence exists, but other free-form omissions may still need similar required-field contracts.
- Pre-plan gate depends on shared intent detectors (current + entry language); unusual phrasing could miss the gate (verifier mode-mismatch remains a second line).
- Offline auto-fixture remains TSLA-only; other symbols correctly `CANNOT_VERIFY` without inventing levels.
- Live retest still requires **new explicit authorization** (budget, scenarios, rollback).

---

## 11. Readiness for a separately authorized live retest

**Ready for a separately authorized Phase 7.1D (or similar) live retest** of the original five smoke prompts, after:

1. Explicit user authorization for paid OpenAI calls  
2. Temporary enable of hosted provider + budget cap  
3. Mandatory rollback to deterministic / `ENABLE_HOSTED=false`

**Not started:** Phase 7.2. No GitHub push. No brokerage writes. No paid retest performed in 7.1C.
