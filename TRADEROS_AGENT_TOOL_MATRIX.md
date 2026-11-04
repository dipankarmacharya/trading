# TraderOS AI — Agent Tool Matrix (Phase 6.0)

**Status:** Architecture / research only (Phase 6.0). No agent runtime.  
**Engine pin:** `ENGINE_SHA.txt` → day-trader-skill `@ 3d0f4ef` (`content_tree_sha256=919a9cf3…`)  
**Authoritative CLI:** [`TOOL_CONTRACTS.md`](./TOOL_CONTRACTS.md)  
**Baseline:** Git commit `608f249` — “TraderOS AI - Phase 5.5 stable baseline”  
**Accuracy definition:** Agent answers must faithfully reflect **tool outputs**, not predict profitable prices.

---

## 1. Safety classification legend

| Class | Meaning | Phase 6 agent policy |
| --- | --- | --- |
| **R** Safe read-only | No workspace mutation (or read of existing artifacts only) | Allow freely with symbol/session guards |
| **W** Research write | Controlled artifact / job writes under workspace lock | Allow with explicit user intent + evidence; prefer `--no-write` / `persist=false` when possible for “explain” turns |
| **S** Sensitive state change | Tickets approve/decline/flatten, mock submit/fill, alert reset, portfolio mutations | **Prohibit in Phase 6.0–6.2**; optional gated confirmation only in a later phase if product decides |
| **X** Forbidden | Real/Alpaca submit, shell, arbitrary paths, engine edits | Never expose to agent |

---

## 2. Eleven original skills → CLI → API → UI

### 2.1 trader-scanner — `engine/day-trader-skill/trader-scanner/scan.py`

| Item | Detail |
| --- | --- |
| Commands | `universe`, `daily`, `orb` |
| Key inputs | `--symbols` XOR `--watchlist`; `--universe`; `--limit`; `--min-price`; `--min-volume`; `--offline`; `--now`; ORB: `--or-minutes`, `--max-confirm`, `--at` |
| Outputs | JSON hits / count; may mark **PARTIAL**; writes `trader/universe.txt` or `trader/watchlist.json` unless `--no-write` |
| Errors | Missing universe; connectivity; zero hits (exit 1 domain) |
| Prerequisites | `universe` before blank daily/orb (or pass `--symbols`) |
| Side effects | Overwrites universe/watchlist when write allowed |
| API | `POST /api/scanner/universe`, `/daily`, `/orb` (jobs); `GET /api/watchlist`; `GET /api/universe` (app read of universe + favorites) |
| Jobs | `GET/POST /api/jobs*`, cancel |
| UI | `/scanner` (`ScannerWorkbench`) |
| Agent class | **W** (jobs write); read watchlist/universe **R** |
| Agent notes | Prefer offline fixtures for eval; surface PARTIAL + as_of |

### 2.2 trader-news — `trader-news/news.py`

| Item | Detail |
| --- | --- |
| Commands | Flat CLI (no subcommands) |
| Key inputs | `--tickers`, `--hours`, `--offline`, `--now`, `--dry-run`, `--no-sec`, `--json` |
| Outputs | items/moves/notes; writes `trader/state/news.json` unless dry-run; app may persist `trader/news_latest.json` |
| Exit | `0` new items; `1` nothing new (**not hard fail**); `2` no tickers |
| Prerequisites | Tickers; SEC UA for filings unless offline |
| API | `POST /api/news/check`, `/research`; `GET /api/news/latest` |
| UI | `/news`, `/analyze` news stage |
| Agent class | **W** if persist; **R** latest; dry-run / no persist preferred for chat probes |
| Agent notes | Yahoo feed ticker ≠ verified subject; never treat news as entry override |

### 2.3 trader-entry — `trader-entry/entry.py`

| Item | Detail |
| --- | --- |
| Commands | `check`, `watch`, `watchlist` |
| Key inputs | `SYMBOL`; `--setup`; `--offline`; `--now`; `--write` on check |
| Outputs | status waiting/triggered/expired; optional `trader/entry.json` |
| Exit | `0` triggered; else `1` |
| Prerequisites | Bars (live or offline); setup params |
| API | `POST /api/entry/check` (watch as long job **not** fully productized as agent tool yet) |
| UI | `/signals`, `/analyze` entry stage |
| Agent class | **W** with write; check without write if API supports; **S** if treating watch as always-on |
| Agent notes | Do not claim “entry” without status==triggered from tool JSON |

### 2.4 trader-exit — `trader-exit/exit.py`

| Item | Detail |
| --- | --- |
| Commands | `plan`, `show` |
| Key inputs | From entry / inline levels; `--write` → `trader/plan.json` |
| Outputs | stop/target/flat_by plan |
| Prerequisites | Entry context or explicit levels |
| API | `POST /api/exit/plan`; `GET /api/plan` |
| UI | `/plan`, `/analyze` exit stage |
| Agent class | **W** / **R** show |
| Agent notes | Stops are **plans**, not fills |

### 2.5 trader-timemachine — `trader-timemachine/timemachine.py`

| Item | Detail |
| --- | --- |
| Commands | `run`, `chart` |
| Key inputs | `--plan` or inline; `--replays` (10k); `--seed`; `--window`; `--until`; `--offline`; `--write` |
| Outputs | `mc` vs `history` in `trader/timemachine.json` |
| Prerequisites | Plan levels; historical bars pool |
| API | `POST /api/timemachine/run` (job); `GET /api/timemachine/latest?symbol=` |
| UI | `/timemachine`, `/analyze` TM stage |
| Agent class | **W** (long job + lock) |
| Agent notes | Never merge MC % into “historical win rate”; respect cutoff / `--until` |

### 2.6 trader-budget — `trader-budget/size.py`

| Item | Detail |
| --- | --- |
| Commands | Flat; plan mode default |
| Key inputs | `--plan`, `--budget`, `--write` → `trader/orders.json` |
| Prerequisites | `plan.json` (or equivalent) |
| API | `POST /api/budget/size` |
| UI | `/risk` sizing, `/analyze` size stage |
| Agent class | **W** |
| Agent notes | Requires written plan artifacts for durable size/risk chain |

### 2.7 trader-risk — `trader-risk/check.py`

| Item | Detail |
| --- | --- |
| Commands | Flat; **no network** |
| Key inputs | `--orders`, `--no-write`, `--json` → `trader/state/risk.json` |
| Exit | `0` all PASS; `1` any BLOCK |
| Prerequisites | `orders.json` (+ portfolio/prices as configured) |
| API | `POST /api/risk/check` |
| UI | `/risk`, `/analyze` risk stage |
| Agent class | **W** / **R** with no-write |
| Agent notes | **PASS ≠ authorization** to trade |

### 2.8 trader-broker — `trader-broker/ticket.py`

| Item | Detail |
| --- | --- |
| Commands | `show`, `approve`, `decline`, `result`, `fill`, `flatten`, `log` |
| Side effects | approve/decline/fill/flatten mutate broker/portfolio/orders |
| API | `GET/POST /api/tickets*`; historical isolate under `/api/tickets/historical/*` |
| UI | `/tickets`, `/analyze` tickets stage |
| Agent class | show/log/preview **R**/**W**-light; approve/decline/flatten/fill **S** → **prohibit Phase 6 default** |
| Agent notes | Never imply broker routing; ticket.py has **no** HTTP broker I/O |

### 2.9 trader-alerts — `trader-alerts/alerts.py`

| Item | Detail |
| --- | --- |
| Commands | `clock`, `quote`, `check`, `add`, `list`, `reset` |
| API | `/api/alerts*` (see TOOL_CONTRACTS §9) |
| UI | `/alerts` |
| Agent class | clock/list/latest **R**; quote/check/add **W**; reset **S** (gated) |
| Agent notes | Manual check only; rings ≠ auto-trade |

### 2.10 trader-analyst — `trader-analyst/facts.py`

| Item | Detail |
| --- | --- |
| Commands | Flat tickers + SEC facts |
| API | `POST /api/analyst/research`; `GET /api/analyst/latest`; `GET /api/analyst/{symbol}` |
| UI | `/analyst`, `/analyze` analyst stage |
| Agent class | **W** research / **R** latest |
| Agent notes | No ratings/fair value; never mutates technical entry |

### 2.11 trader-pelosi — `trader-pelosi/ptr.py`

| Item | Detail |
| --- | --- |
| Commands | `index`, `new`, `fetch`, `parse` |
| API | `POST /api/congress/*`; `GET /api/congress/latest|history` |
| UI | `/congress` |
| Agent class | research/latest **R**/**W**; fetch PDF **W**; import-text path-guarded **W** |
| Agent notes | Disclosures ≠ trade signals; amounts are ranges |

---

## 3. App-owned services (not engine CLIs)

| Service | Path / API | Class | Notes |
| --- | --- | --- | --- |
| Charts | `GET /api/charts/{symbol}` · UI `/charts` | **R** | Yahoo v8 / offline fixture; overlays from entry/plan only |
| Health / workspace | `GET /api/health`, `/api/workspace`, `POST /api/workspace/init` | **R** / **W** init | Agent diagnostics |
| Tools smoke | `GET /api/tools`, `POST /api/tools/smoke` | **R** / **W** | Prefer smoke over shell |
| History | `GET /api/history/runs*`, `/scans*` | **R** | Tool run audit |
| BrokerAdapter reads | `GET /api/broker/status|account|orders|positions|app-orders` | **R** | May hit paper Alpaca **reads** if configured |
| Broker preview | `POST /api/broker/preview` | **W**-light | No broker POST |
| Broker submit/cancel | `POST /api/broker/submit`, `/cancel` | **X** | Remain **403** |
| Mock broker | `POST /api/broker/mock/*`, `GET .../journal` | **S** writes / **R** reads | Agent: read journal OK; mock submit **prohibit** Phase 6 default |
| Favorites / universe list | `GET /api/universe` · `trader/favorites.txt` | **R** | UI picker seed; not TradingView |

---

## 4. Orchestration dependency graph (canonical research chain)

```
universe (optional refresh)
    → daily|orb scan → watchlist hits
        → (per symbol) news ∥ analyst ∥ congress   [context only]
        → entry check
            → exit plan (--write if sizing)
                → budget size (--write)
                    → risk check
                        → timemachine run (needs plan)
                            → charts (read overlays)
                                → tickets show (readiness)
```

**Hard dependencies**

| Later tool | Needs |
| --- | --- |
| exit plan from workspace | entry artifact or explicit levels |
| budget | plan.json (typical) |
| risk | orders.json |
| timemachine | plan levels + bars |
| tickets show READY | risk fingerprint match vs orders |
| chart overlays | matching symbol entry/plan |

**Independence rules (must preserve)**

- News / analyst / congress **must not** silently rewrite entry math.
- Mock journal ≠ real brokerage truth.
- Historical simulation ledger ≠ live mock ledger.

---

## 5. Proposed agent tool registry (allowlist names)

Registry tools call **existing FastAPI routes only** (Phase 6.1+). Suggested IDs:

| Registry tool ID | HTTP | Class | Default Phase 6 |
| --- | --- | --- | --- |
| `health_get` | `GET /api/health` | R | on |
| `workspace_get` | `GET /api/workspace` | R | on |
| `universe_get` | `GET /api/universe` | R | on |
| `watchlist_get` | `GET /api/watchlist` | R | on |
| `scanner_daily_enqueue` | `POST /api/scanner/daily` | W | on (confirm if live net) |
| `scanner_orb_enqueue` | `POST /api/scanner/orb` | W | on |
| `job_get` / `job_cancel` | `/api/jobs/{id}` | R / W | on |
| `entry_check` | `POST /api/entry/check` | W | on |
| `exit_plan` | `POST /api/exit/plan` | W | on |
| `plan_get` | `GET /api/plan` | R | on |
| `budget_size` | `POST /api/budget/size` | W | on |
| `risk_check` | `POST /api/risk/check` | W | on |
| `timemachine_run` | `POST /api/timemachine/run` | W | on |
| `timemachine_latest` | `GET /api/timemachine/latest` | R | on |
| `charts_get` | `GET /api/charts/{symbol}` | R | on |
| `news_check` / `news_latest` | news APIs | W/R | on |
| `analyst_research` / `analyst_latest` | analyst APIs | W/R | on |
| `alerts_list` / `alerts_clock` / `alerts_check` | alerts APIs | R/W | check on; reset off |
| `congress_research` / `congress_latest` | congress APIs | W/R | on |
| `tickets_preview` / `tickets_show` | tickets GET/preview | R | on |
| `tickets_approve` etc. | approve/flatten/fill | S | **off** |
| `broker_status` / `mock_journal_get` | broker GETs | R | on |
| `broker_submit` / `mock_submit` | submit | X/S | **off** |
| `history_runs` / `history_scans` | history | R | on |
| `shell_exec` | — | X | never |

---

## 6. Direct reuse vs new code (Phase 6.0 findings)

### Reuse directly

- All Phase 1–5.5 FastAPI wraps + JobQueue + WorkspaceLock + ToolRunner  
- `TOOL_CONTRACTS.md`, offline fixtures under `engine/day-trader-skill/tests/fixtures/`  
- Analyze staged workflow semantics (`AnalyzeWorkbench`) as orchestration template  
- Envelope fields already used in UI: what / why / data_used / unconfirmed  

### Requires new code (not in baseline) — deferred to 6.1+

- Allowlisted agent tool registry + JSON schemas  
- Conversation session store (bound symbol, evidence bag, mode offline/live)  
- Evidence contract serializer + numerical verifier  
- Agent orchestrator (planner) + answer composer  
- Conversational UI route (e.g. `/agent` or `/ask`)  
- Evaluation harness for hallucinated numbers / unauthorized tools  

### Blockers / gaps

- No first-class “desk brief” API yet (`POST /api/agent/...` does not exist).  
- `entry watch` long-poll not ideal as default agent tool.  
- Shared workspace files are **single-symbol sticky** — multi-symbol parallel writes need sequencing + contamination guards (see Accuracy Contract).  
- Model provider not selected (see Architecture § models).  

---

## 7. Frontend screen map (for agent deep-links)

| Screen | Route | Primary APIs |
| --- | --- | --- |
| Overview | `/` | health, history |
| Scanner | `/scanner` | scanner/*, watchlist, jobs, universe |
| Signals | `/signals` | entry/check |
| Analyze | `/analyze` | full chain |
| Charts | `/charts`, `/charts/[symbol]` | charts |
| Plan | `/plan` | exit, plan |
| Risk & sizing | `/risk` | budget, risk |
| Time Machine | `/timemachine` | timemachine |
| News | `/news` | news |
| Analyst | `/analyst` | analyst |
| Alerts | `/alerts` | alerts |
| Congress | `/congress` | congress |
| Tickets | `/tickets` | tickets |
| Broker | `/broker` | broker + mock |
| Journal | `/journal` | mock journal |
| Settings | `/settings` | health, workspace |

Agent UI (Phase 6.3) should deep-link these without requiring the beginner to drive every page manually.
