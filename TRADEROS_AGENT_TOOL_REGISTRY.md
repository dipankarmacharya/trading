# TraderOS Agent — Tool Registry (Phase 6.1 Implemented)

**Status:** Phase 6.1 registry implemented; Phase 6.2 conversation uses the same allowlist. No chat UI (6.3).  
**Code:** `apps/api/app/agent/`  
**HTTP:** `GET /api/agent/registry`, `POST /api/agent/tools/invoke`, `GET/POST /api/agent/playbooks*`, plus 6.2 ` /api/agent/session*`, `/api/agent/provider`

## Summary

| Metric | Value |
| --- | --- |
| Original skills represented | **11** (scanner, news, entry, exit, timemachine, budget, risk, broker, alerts, analyst, pelosi) |
| Registry entries | See `GET /api/agent/registry` → `summary.total_registered` |
| Truly callable adapters | A_READ + B_RESEARCH with `callable=true` |
| Denied (C/X) | approve/submit/fill/cancel/shell/filesystem/alert mutate/hist prepare |

## Permission classes

| Class | Meaning | Enforcement |
| --- | --- | --- |
| `A_READ` | Safe retrieval | Executable |
| `B_RESEARCH` | Controlled research writes via existing APIs | Executable |
| `C_SENSITIVE` | Ticket/mock mutations | Registered, **403** at invoke |
| `X_FORBIDDEN` | Real submit / shell | Registered, **403** at invoke |

Enforcement is in `apps/api/app/agent/permissions.py` → `assert_tool_executable` (backend boundary, not UI).

## Callable tools (implemented adapters)

| tool_id | Route / service | Class |
| --- | --- | --- |
| `health_get` | health snapshot | A |
| `workspace_get` | `ensure_workspace` | A |
| `universe_get` | `GET` universe loader | A |
| `watchlist_get` | watchlist loader | A |
| `plan_get` | `get_plan` | A |
| `charts_get` | `get_chart` | A |
| `timemachine_latest` | load latest TM | A |
| `news_latest` / `analyst_latest` / `congress_latest` | latest snapshots | A |
| `alerts_list` / `alerts_clock` | alerts reads | A |
| `tickets_preview` / `tickets_show` | `tickets_show` persist=false | A |
| `broker_status` | broker status | A |
| `broker_mock_journal_get` / `broker_mock_account_get` | mock ledger reads | A |
| `history_runs` / `history_scans` | SQLite history | A |
| `job_get` / `tools_list` | jobs / tools | A |
| `scanner_daily` / `scanner_orb` | enqueue + wait | B |
| `entry_check` / `exit_plan` / `budget_size` / `risk_check` | trade.py | B |
| `timemachine_run` | enqueue TM | B |
| `news_check` / `analyst_research` / `congress_research` | research wraps | B |
| `job_cancel` | `request_cancel` | B |

## Explicitly denied (registered, not callable)

`tickets_approve`, `tickets_decline`, `tickets_cancel`, `tickets_flatten`, `tickets_fill`, `tickets_result`, `tickets_historical_prepare`, `tickets_historical_approve`, `broker_submit`, `broker_cancel`, `broker_mock_submit`, `broker_mock_cancel`, `broker_mock_simulate_fill`, `alerts_add`, `alerts_from_plan`, `alerts_reset`, `risk_config_mutate`, `shell_exec`, `filesystem_write`.

## Evidence

Every invoke returns an `evidence` object (see Accuracy Contract / `apps/api/app/agent/types.py`).  
`captured_at` = wall clock of the tool call; `data_as_of` / `freshness_class` reflect underlying market/fixture time — fixtures stay `historical_fixture`.

## Limitations

- Sticky workspace files (`entry.json` / `plan.json` / `orders.json`) — playbooks re-write for the bound symbol; callers must not mix symbols concurrently in one workspace.
- `entry watch` long-poll is **not** exposed as a callable agent tool.
- Alert **check**/add/reset: only list/clock are callable in 6.1 (add/reset denied).
- Live Yahoo/SEC depends on network + `SEC_USER_AGENT`; prefer offline fixtures for eval.
