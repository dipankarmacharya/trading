# TraderOS Agent — Playbooks (Phase 6.1 Implemented)

**Endpoint:** `POST /api/agent/playbooks/run`  
**List:** `GET /api/agent/playbooks`  
**Code:** `apps/api/app/agent/playbooks.py`

No LLM. Playbooks call allowlisted tools only.

---

## Status vocabulary (evidence-grounded)

| Status | Meaning |
| --- | --- |
| `CONDITIONS_MET` | Required engine conditions satisfied for that playbook’s scope |
| `CONDITIONS_NOT_MET` | Engine ran; conditions not satisfied (e.g. entry waiting, zero hits) |
| `CANNOT_VERIFY` | Missing/incompatible prerequisites |
| `RISK_BLOCKED` | Risk engine reported BLOCK / not all_pass |
| `TOOL_ERROR` | Tool/job failure |

**Not implemented (by design):** `OPENABLE`, `BUY_NOW`, `SELL_NOW`.

---

## A. `market_scan`

**Params:** `mode` (`daily`|`orb`), `symbols?`, `offline?`, `now?`, filters, `timeout_sec?`

**Behavior:** Enqueues scanner job, waits, returns hits + evidence.

**Notes:** Hits ≠ buy list. `PARTIAL` surfaced in warnings when present.

---

## B. `stock_analysis`

**Params:** `symbol` (required), `offline?`, `now?`, `data_mode?`, `verify_tsla_fixture?`, `include_chart?`, `include_timemachine_run?`

**Chain:**

1. `entry_check` (write)  
2. If not `triggered` → stop with `CONDITIONS_NOT_MET` (**no invented plan**)  
3. `exit_plan` from trigger + opening_range  
4. `budget_size`  
5. `risk_check`  
6. Optional `charts_get`  

**TSLA offline classroom reel (fixture only):**

| Field | Expected |
| --- | --- |
| Entry | 364.18 |
| Stop | 358.32 |
| Target | 370.04 |
| Qty | 8 |
| Planned risk | 46.88 |
| Fingerprint | `c38dc9bf3e621b26` |

Pass `verify_tsla_fixture: true` to attach per-field checks.

**Gate:** Offline fixture without explicit path is only auto-wired for **TSLA** (prevents silent live→fixture fallback for other symbols).

---

## C. `research_summary`

**Params:** `symbol?`, `include_news/analyst/congress`, offline paths, `data_mode`

Runs news/analyst/(optional) congress with **persist=false** / dry-run where applicable.

Each section labels `is_trade_signal: false` and what the source supports.

---

## D. `diagnostics`

Read-only: health, workspace, tools list, recent runs/scans, optional `job_id`.

No shell.

---

## E. `account_ticket_explain`

Read-only: broker status, tickets preview/show, mock account + journal with `historical_simulation` flag preserved.

Approve/submit never available.

---

## Example

```bash
curl -s http://127.0.0.1:8000/api/agent/playbooks/run \
  -H 'Content-Type: application/json' \
  -d '{
    "playbook": "stock_analysis",
    "params": {
      "symbol": "TSLA",
      "offline": "engine/day-trader-skill/tests/fixtures/trader-entry/TSLA-2026-10-19-5m.json",
      "now": "2026-10-19 10:15",
      "verify_tsla_fixture": true,
      "include_chart": false
    }
  }'
```
