# TraderOS AI — Implementation Plan

**Status:** Phase 0–**5.5 done**. Independent QA findings repaired (broker ledger race, tickets copy, charts auto-load, journal session mode, offline chart errors). Hydration “1 Issue” under Cursor automation attributed to `data-cursor-ref` injection — not app code. Do not start a further phase until requested.  
**Foundation:** [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) @ `3d0f4ef` (MIT, v2.0.0)  
**Contracts:** see [`TOOL_CONTRACTS.md`](./TOOL_CONTRACTS.md) (authoritative CLI I/O)  
**Integrity:** see [`ENGINE_INTEGRITY.md`](./ENGINE_INTEGRITY.md)  
**Non-goals:** inventing strategies; indicator-voting systems; modifying original algorithms; live brokerage in early phases.

Every result in the product must explain: **what happened**, **why**, **what data was used**, and **what remains unconfirmed**.

---

## 1. Product principle

TraderOS is a professional dark trading terminal that runs the **same 11 Python tools** from day-trader-skill without Terminal commands or manual JSON uploads.

You do **not** need your own trading strategy. The repository already encodes chart setups, entry timing, stop/target planning, Time Machine simulation + history, position sizing, and risk gates.

Default mode: **paper trading**. Broker actions require **explicit approval**. Credentials stay server-side.

Authoritative per-tool flags, exit codes, and file writes: **`TOOL_CONTRACTS.md`**. Do not assume scripts share the same CLI.

---

## 2. Audit summary (source of truth)

### 2.1 The eleven tools

| Skill | Script | Job |
| --- | --- | --- |
| `trader-scanner` | `scan.py` | Universe + daily setups + ORB scan → `trader/watchlist.json` |
| `trader-news` | `news.py` | Yahoo headlines, SEC 8-Ks, % move |
| `trader-entry` | `entry.py` | waiting / triggered / expired → optional `trader/entry.json` |
| `trader-exit` | `exit.py` | Stop + target + flat-by → optional `trader/plan.json` |
| `trader-timemachine` | `timemachine.py` | MC replays + historical firings → optional `trader/timemachine.json` |
| `trader-budget` | `size.py` | Share count → optional `trader/orders.json` bracket |
| `trader-risk` | `check.py` | PASS / BLOCK → `trader/state/risk.json` (unless `--no-write`) |
| `trader-broker` | `ticket.py` | Tickets, yes/no, flatten, fills (**no broker I/O**) |
| `trader-alerts` | `alerts.py` | Rules + quotes → `alerts.json` / `prices.json` |
| `trader-analyst` | `facts.py` | SEC XBRL facts; optional `--metrics` file |
| `trader-pelosi` | `ptr.py` | House Clerk congressional PTRs |

### 2.2 Shared `trader/` workspace workflow

```
scanner → news → entry → exit → timemachine → budget → risk → broker   (one trade)
alerts: stop, target, flat by the close                                 (while open)
news / analyst / pelosi                                                 (on a schedule)
```

All default paths are relative to process cwd. ToolRunner must set cwd to the **repo root** so `trader/` resolves correctly.

### 2.3 Capability map

| Need | In upstream? | Source |
| --- | --- | --- |
| Entry triggers | Yes | `trader-entry` |
| Stop-loss / take-profit | Yes | `trader-exit` |
| Simulations + history | Yes | `trader-timemachine` (keep `mc` ≠ `history` in UI) |
| Budget / share count | Yes | `trader-budget` |
| Risk decisions | Yes | `trader-risk` |
| Ticket review + typed yes | Yes (CLI) | `ticket.py show/approve` — needs dedicated UI |
| Actual broker fill | **Needs engineering** | Paper Alpaca adapter after approval (later phase) |
| Interactive candlesticks | **Needs engineering** | Chart adapter; no new indicators |
| App history / journal | **Needs engineering** | SQLite |
| Long jobs / locking | **Needs engineering** | Job queue + workspace locks |
| Indicator voting | **Must not build** | Out of scope |

### 2.4 Important limitations

- Yahoo data is free, unofficial, delayed; 1m/5m bars, not ticks.
- Scanner ORB stage-2 `--max-confirm` default 200 → may be **PARTIAL**.
- Time Machine default 10k replays, seed 19; simulation ≠ prediction.
- Stops are plans, not guaranteed fills.
- `ticket.py` never places orders.
- Longs-only on the v2 planning path.
- Analyst does not supply next earnings date from SEC.
- Pelosi covers House PTRs; Senate is manual; filings lag up to 45 days.
- Engine tools are stdlib-only; optional `pdftotext` for PTR PDFs.
- SEC tools need `sec_user_agent` / `SEC_USER_AGENT`.

### 2.5 Upstream tests

```bash
cd engine/day-trader-skill
python3 -m unittest discover -s tests -v
```

**Latest run (2026-11-02):** `Ran 315 tests … OK` (~29s).  
Fixtures under `tests/fixtures/` reproduce the Oct 19 2026 TSLA reel.

---

## 3. Architecture

```
┌─────────────────────────────┐
│  Next.js + TypeScript       │  dark terminal UI
│  + Tailwind CSS (apps/web)  │
└──────────────┬──────────────┘
               │ HTTPS JSON
┌──────────────▼──────────────┐
│  FastAPI (apps/api)         │
│  - ToolRunner (subprocess)  │
│  - JobQueue + WorkspaceLock │
│  - ApprovalService          │
│  - BrokerAdapter (paper)*   │
│  - SQLite (runs / journal)  │
└──────────────┬──────────────┘
               │ cwd = repo root; never mutate engine/
┌──────────────▼──────────────┐
│  engine/day-trader-skill/   │  ORIGINAL scripts (immutable)
│  trader/  (runtime workspace)│
└─────────────────────────────┘
* BrokerAdapter is Phase 5; Phase 1 stops at tickets + risk.
```

### 3.1 Repository layout

```
TraderOS AI/
  TRADEROS_PLAN.md
  TOOL_CONTRACTS.md
  ENGINE_SHA.txt
  ENGINE_INTEGRITY.md
  engine/day-trader-skill/     # vendored upstream — do not edit
  apps/api/                    # FastAPI
  apps/web/                    # Next.js
  trader/                      # runtime workspace (gitignored)
  .gitignore
```

### 3.2 How all 11 scripts are safely integrated

1. **Immutable engine.** Call scripts by absolute path under `engine/day-trader-skill/<skill>/`; never copy-edit logic into the API.
2. **ToolRunner.** `subprocess.run([sys.executable, script, *argv], cwd=REPO_ROOT, capture_output=True, timeout=…)`.
3. **Contract-driven argv.** Build argv only from `TOOL_CONTRACTS.md`. Prefer `--json` when the subcommand supports it.
4. **Semantic exit codes.** Map codes per tool (e.g. news `1` = nothing new; entry `1` = not triggered) — do not treat every non-zero as a hard failure.
5. **Artifact capture.** After each run, record stdout, stderr, exit code, duration, and hashes/mtimes of known output files.
6. **Config once.** Seed `trader/config.json` from `trader-budget/config.example.json` with `paper: true`; SEC UA from env/settings.
7. **No credentials in argv or JSON responses.** Broker keys only in server env (Phase 5).
8. **Offline / replay.** For CI and demos, pass verified `--offline` / `--now` where supported.
9. **Read path for UI.** Endpoints may read `trader/*.json` after a successful write; always attach freshness timestamps.
10. **Approval boundary.** Only `ticket.py approve` records a yes; only a later BrokerAdapter (Phase 5) may contact Alpaca paper — never from scanners, entry watch, or alerts jobs.

### 3.3 Long-running jobs, concurrency, workspace locking

Several commands are unsafe to run “inline” in an HTTP request:

| Job | Why | Suggested timeout class |
| --- | --- | --- |
| `scan.py daily/orb` on large universe | minutes of polite HTTP | long |
| `entry.py watch` | blocks until trigger/expiry | long / cancellable |
| `timemachine.py run` | 10k replays CPU | medium–long |
| `news.py` / `alerts.py check` / `ptr.py new` | network; usually short | short–medium |

**Rules for Phase 1+:**

- **JobQueue:** enqueue tool runs; return `job_id`; poll/stream status. Never block the API worker on `entry watch` or full-universe scans.
- **WorkspaceLock:** exclusive lock (file lock under `trader/.lock` or SQLite advisory) for any job that **writes** shared pipeline files (`watchlist`, `entry`, `plan`, `orders`, `timemachine`, risk/broker state).
- **Compatibility groups:** allow concurrent **read-only** jobs (e.g. `alerts clock`, `exit show`, `ticket show`, `facts` for another ticker) when they do not write overlapping paths.
- **Single writer for trade pipeline:** only one of {scanner write, entry write, exit write, budget write, risk write, broker mutate} at a time per workspace.
- **Cancel:** kill process group for cancellable watches; mark job `cancelled`; do not leave half-written JSON (write to temp + atomic replace in ToolRunner wrapper when we control writes; for upstream scripts, avoid concurrent writers).
- **Idempotency keys:** client-supplied key for approve/size/risk to prevent double-submit.
- **Scheduler (later phases):** news / alerts / pelosi on intervals; **never** auto-approve or auto-place orders.

### 3.4 Config defaults (upstream `config.example.json`)

Budget $5,000; cash buffer 10%; max loss/trade $50; daily loss $150; max 3 trades/day;
min reward:risk 1.0; require stop; entries 09:45–15:30 ET; flat by 15:55; `paper: true`;
no options / margin / short; `pdt_guard: false`.

---

## 4. Backend endpoints → scripts

Endpoints must match **real** CLI contracts (`TOOL_CONTRACTS.md`). Incorrect assumptions removed:

| API | Exact script invocation (representative) | Notes |
| --- | --- | --- |
| `POST /api/scanner/universe` | `scan.py universe [--json] [--offline DIR]` | `--no-write` supported; **no** `--write` |
| `POST /api/scanner/daily` | `scan.py daily [--json] [--now …] [--symbols …]` | writes watchlist unless `--no-write` |
| `POST /api/scanner/orb` | `scan.py orb [--at HH:MM] [--json] …` | surface PARTIAL; job if full universe |
| `GET /api/watchlist` | read `trader/watchlist.json` | freshness from `as_of` |
| `POST /api/news/check` | `news.py --json [--dry-run] …` | exit `1` = nothing new; **no** `--write` |
| `POST /api/entry/check` | `entry.py check TICKER [--write] [--json]` | exit `0` only if triggered |
| `POST /api/entry/watch` | `entry.py watch TICKER …` | **job**; **no `--json`** |
| `POST /api/entry/watchlist` | `entry.py watchlist [--json]` | batch status |
| `POST /api/exit/plan` | `exit.py plan [--write] [--json] …` | stop/target |
| `GET /api/plan` | `exit.py show [--json]` or read file | |
| `POST /api/timemachine/run` | `timemachine.py run [--write] [--json] …` | **job**; split `mc` vs `history` |
| `GET /api/timemachine/latest` | read `timemachine.json` | |
| `POST /api/budget/size` | `size.py [--write] [--json] …` | **no** `--offline` |
| `POST /api/risk/check` | `check.py [--json] [--no-write]` | **no** `--write` / `--offline` |
| `GET /api/broker/tickets` | `ticket.py show [--json]` | READY vs not |
| `POST /api/broker/approve` | `ticket.py approve --index N --reply "…"` | typed yes only; Phase 1 records yes |
| `POST /api/broker/decline` | `ticket.py decline --index N` | |
| `POST /api/broker/flatten` | `ticket.py flatten --symbol …` | then risk again |
| `POST /api/broker/result` | `ticket.py result …` | Phase 5 after broker call |
| `POST /api/broker/fill` | `ticket.py fill …` | portfolio sync |
| `GET /api/broker/log` | `ticket.py log` | |
| `POST /api/alerts/from-plan` | `alerts.py add --from-plan` | |
| `POST /api/alerts/check` | `alerts.py check [--json] [--no-write]` | |
| `GET /api/quotes` | `alerts.py quote … [--write] [--json]` | |
| `GET /api/market/clock` | `alerts.py clock [--json]` | |
| `GET /api/analyst/{symbol}` | `facts.py SYMBOL --json` | needs SEC UA |
| `GET /api/congress/index` | `ptr.py index --json …` | House PTRs |
| `POST /api/congress/new` | `ptr.py new [--dry-run] [--read] --json` | |
| `POST /api/congress/fetch` | `ptr.py fetch DOC_ID [--json]` | |
| `GET /api/charts/{symbol}` | **thin adapter** (Phase 3) | same Yahoo OHLC family; no new indicators |
| `GET /api/jobs/{id}` | JobQueue status | |
| `GET /api/health` | engine present + probes | |
| `GET/POST /api/settings` | config + SQLite prefs | paper lock |
| `GET/POST /api/journal` | SQLite + broker log | |

**Phase 1 BrokerAdapter:** not required. Phase 1 stops after risk + ticket show/approve/decline logging. Live/paper HTTP to Alpaca is Phase 5.

---

## 5. Page structure (dark trading dashboard)

Visual direction: charcoal/zinc (`#0B0E11` / `#12161C`), hairline borders, monospace for prices/qty, accents (teal = pass/live, amber = waiting, red = block/stop). Dense tables, clear badges. No purple-glow kitsch.

| Route | Purpose | Engine backing |
| --- | --- | --- |
| `/` Overview | clock, open plan, risk usage, jobs, data health | clock, plan, risk, health, jobs |
| `/scanner` Market scanner | daily / ORB tabs, PARTIAL banner | scanner |
| `/charts/[symbol]` Candlesticks | OR / entry / stop / target overlays only | chart adapter + plan/entry |
| `/analyze/[symbol]` Workspace | news + entry + plan draft | news, entry, exit |
| `/signals` Entry status | watchlist batch / watch jobs | entry |
| `/plan` SL/TP planner | stop rule + target R | exit |
| `/timemachine` Simulation | **two panels:** Monte Carlo vs History + verdict | timemachine |
| `/risk` Risk & sizing | size limits + PASS/BLOCK | budget + risk |
| `/tickets` **Ticket review & approval** | plain-English ticket, fingerprint, READY/BLOCK, typed yes/no, audit log | broker `show`/`approve`/`decline`/`log` + risk |
| `/broker` **Paper broker desk** | provider/status, account, open orders, positions, order preview; Submit disabled | BrokerAdapter (app) — not ticket.py |
| `/news` News & catalysts | headlines, 8-K | news |
| `/analyst` Company Analyst | SEC XBRL quarters, margins, TTM, filings | analyst `facts.py` |
| `/congress` **Congress / Pelosi research** | member filter, new filings, PTR rows, delay caveat, portfolio flags | pelosi `index`/`new`/`fetch`/`parse` |
| `/alerts` Alerts & watchlists | rules, ring log, saved lists | alerts + SQLite |
| `/journal` Paper journal | fills, max loss, notes | broker state + SQLite |
| `/settings` Settings & health | budget, paper lock, SEC UA, keys server-only | config + health |

**`/tickets` UX requirements**

- Show one order at a time; never “approve all”.
- Display READY only when today’s risk fingerprint matches.
- Require typing an explicit affirmation that `ticket.py approve` will accept.
- Show max loss at stop and paper badge; record reply word-for-word.
- Phase 1: approval updates `trader/state/broker.json` only (no broker HTTP).

**`/congress` UX requirements**

- Label every row as a **public STOCK Act disclosure**, often days/weeks late.
- Amounts as ranges; owner (SP/JT/DC); options ≠ shares.
- Link DocID; optional PDF text when `pdftotext` available.
- Senate: document manual route only (no automation of legal agreement).

---

## 6. Security & reliability

- Preserve original calculations; wrap, do not rewrite.
- Paper default; live requires deliberate settings change + warning.
- Explicit approval for every order (no “yes to all”).
- Credentials in server environment only; never returned to the frontend.
- Structured errors: tool, argv summary, exit code, stderr, timestamp.
- Freshness: quote age; risk rejects prices older than 15 minutes.
- Separate Time Machine `mc` vs `history` vs live P&amp;L.
- Never auto-place from background jobs.
- Workspace locking for writers (section 3.3).

---

## 7. Implementation phases

### Phase 0 — Protect source (done)

1. Plan written. ✅  
2. Engine vendored without algorithm edits. ✅  
3. SHA pinned in `ENGINE_SHA.txt`. ✅  
4. Upstream unit tests: **315 OK** (2026-11-02, re-verified). ✅  
5. API/web skeletons only. ✅  
6. `.gitignore` for runtime/secrets/caches. ✅ (reviewed/strengthened)  
7. `TOOL_CONTRACTS.md` + integrity report. ✅  

### Phase 1 — API ToolRunner + core trade endpoints (**Steps 1–5 done**)

Incremental steps:

1. ToolRunner + workspace init — **done** (`apps/api/app/tool_runner.py`, `workspace.py`, `lock.py`)
2. Scanner API + background jobs — **done** (`scanner.py`, `jobs.py`, `/api/scanner/*`, `/api/jobs/*`)
3. Entry / exit / budget / risk — **done** (`trade.py`, `/api/entry/check`, `/api/exit/plan`, `/api/plan`, `/api/budget/size`, `/api/risk/check`)
4. SQLite persistence — **done** (`app/db/*`, restart-safe `JobQueue`, `/api/history/runs*`, `/api/history/scans*`)
5. Security + final verification — **done** (`security.py`, `settings.py`, localhost bind, path/symbol guards, E2E + full upstream 315 OK)

See **§10 Exact Phase 1 checklist**. No frontend feature pages; no Alpaca HTTP in Phase 1.

### Phase 2 — Core trade UI

Incremental GUI steps:

1. **2.1 Dashboard foundation + navigation — done** (`apps/web` AppShell, typed API client, Overview/Settings live health+history, placeholders for remaining routes)
2. **2.2 Scanner interactions — done** (`/scanner` Daily/ORB tabs, universe refresh, job poll/cancel, results table + detail panel, integrity states; wired to `/api/scanner/*`, `/api/jobs/*`, `/api/watchlist`, `/api/history/scans`)
3. **2.3 Signals / analyze / plan / risk desks — done** (`/analyze` guided workflow; `/signals` `/plan` `/risk` focused views; `POST /api/entry/check`, `/api/exit/plan`, `GET /api/plan`, `POST /api/budget/size`, `POST /api/risk/check`)
4. **2.4 GUI polish + integration — done** (sticky stage nav, collapsible panels, trade summary, technical brief, path sanitization, E2E fixture parity). Tickets UI still deferred (needs ticket API wrap).

Overview, scanner, analyze, signals, plan, risk, **tickets** — progressively wired to Phase 1.

### Phase 3 — Time Machine + charts

1. **3.1 Interactive candlestick charts — done** (Yahoo v8 read-only adapter, Lightweight Charts UI, OR/entry/stop/target overlays from workspace artifacts only)
2. **3.2 Time Machine — done** (`timemachine.py run` job + latest artifact; `/timemachine` MC vs History panels; no engine changes)
3. **3.3 Unified research workspace — done** (extend `/analyze`: scanner→entry→chart→plan→size→risk→TM evidence flow; Sim vs History side-by-side; resolve MC header from full `timemachine.mc` so seed/window/until are not blank; symbol-bound consistency; no confidence scoring)
4. **3.4 Integration / reliability / polish — done** (Sidebar pathname hydration fix; AbortController + request-generation stale guards; preserve prior TM on failure; denser `/analyze` layout; Phase 3.4 E2E TSLA fixture workflow with 10k TM; docs). Stop before Phase 4.
5. **3.4.1 Follow-ups — done** (`data-cursor-ref` hydration attributed to Cursor browser tooling — not app code; TM cutoff labeling: engine default 16:00 vs plan `flat_by` 15:55 → `--until` mapping exposed in API `cutoff` meta + UI). Stop before Phase 4.

### Phase 4 — Alerts, news, analyst, congress polish

1. **4.1 News & Market Catalysts — done** (`POST /api/news/check` + `/research` alias + `GET /api/news/latest`; `/news` workbench; `/analyze` independent news stage; offline fixtures; no engine edits; news never mutates technical signals).
2. **4.1.1 News attribution / relevance labeling — done** (Yahoo RSS feed ticker ≠ verified subject; UI “Returned by SYM feed”; SEC filings = verified company feed; no silent drops/relabels; optional SEC-only display filter).
3. **4.2 Company Analyst — done** (`POST /api/analyst/research` + `GET /api/analyst/latest` + `GET /api/analyst/{symbol}`; `/analyst` workbench; `/analyze` independent Company Analyst stage; offline AAPL/KO fixtures; reported vs derived labeling; no ratings/valuations invented; fundamentals never mutate technical signals).
4. **4.3 Alerts & Monitoring — done** (`GET/POST /api/alerts`, `POST /check|reset|quote|from-plan`, `GET /clock|history|check/latest`; `/alerts` desk; `/analyze` Stage 9; offline fixtures; **manual checks only** — no continuous scheduler, no external notifications, no delete inventing, rings never auto-trade).
5. **4.4 Congressional Disclosures — done** (`POST /api/congress/research|new|parse|fetch|import-text`, `GET /latest|history`; `/congress` desk; `/analyze` Stage 10; offline `2026FD.zip` + PTR text fixtures; amounts stay ranges; no invented tickers; Senate EFD not automated; disclosures never become trade signals). Scheduler / tickets remain Phase 5+.

### Phase 5 — Paper broker

1. **5.1 Paper ticket management — done** (`GET/POST /api/tickets*`; typed yes via `ticket.py approve`; decline/flatten/log/result/fill ledger; `/tickets` + `/analyze` Stage 11; local ledger only; risk PASS ≠ authorization).
2. **5.2 Paper BrokerAdapter — done** (reads + preview; Alpaca paper optional reads; generic submit disabled).
3. **5.3 Mock SIMULATED execution — done** (`MockPaperBroker` durable ledger; `POST /api/broker/mock/preview|/submit`; cancel + simulate-fill; bracket parent+OCO children; buying-power/cash; `/broker` two-step confirm; `/journal`; `/analyze` Stage 13; HISTORICAL SIMULATION isolated ledger; **Alpaca/real submit still 403**). Historical mock approval prerequisite: isolated `POST /api/tickets/historical/{prepare,show,approve}` writes `trader/state/historical_simulation/{orders,risk,broker}.json` only — never production ledgers; hist yes authorizes historical mock submit only.
4. **5.3.1 Mock accounting & OCO integrity — done** (`GET /api/broker/mock/account` ledger-scoped cash/BP; `/broker` uses selected ledger; OCO sibling cancel/qty sync; reconcile cash/OCO checks; no ledger rewrite of existing hist fill).
5. **5.4 Final reliability / security / GUI audit — done** (11-skill matrix; E2E workflow audit; mock/OCO/security regression; account mapping; startup scripts `scripts/dev-*.sh`; `TRADEROS_USER_GUIDE.md`; docs refresh; full backend + engine + frontend regression).
6. **5.5 Independent QA findings repair — done** (Broker hist/live fetch generation + AbortSignal + clear-on-toggle; Tickets Phase 5.5 copy; Charts URL auto-load + fetch races; Journal session mode + clear-on-toggle; `offline=1` chart error clarity; Cursor `data-cursor-ref` hydration badge documented as non-app; regression helper `check-broker-ledger-race.mjs`).

### Phase 6 — Conversational agent (paper desk orchestrator)

1. **6.0 Architecture & tool audit — done** — agent architecture docs.
2. **6.1 Safe tool registry & deterministic playbooks — done** — `apps/api/app/agent/` + `/api/agent/*`; see `TRADEROS_AGENT_TOOL_REGISTRY.md`, `TRADEROS_AGENT_PLAYBOOKS.md`. No LLM/GUI; submit stays 403.
3. **6.2+** — LLM orchestration / chat UI / eval harness — **not started**.

---

## 8. Git protection rules

- Do **not** edit calculation code under `engine/day-trader-skill/`.
- Update engine only by re-vendoring + rewriting `ENGINE_SHA.txt` / integrity report.
- App code under `apps/`; runtime under `trader/` (gitignored).
- Never force-push; never commit secrets.
- CI: run upstream `unittest` against pinned engine.

---

## 9. Proposed initial Git commit (awaiting approval)

**Do not create this commit until approved.**

Suggested message:

```text
Initial TraderOS Phase 0 foundation with pinned day-trader-skill engine.

Vendors upstream trading tools read-only, documents verified CLI contracts,
and scaffolds API/web shells without implementing Phase 1 ToolRunner logic.
```

**Include**

- `README.md`, `TRADEROS_PLAN.md`, `TOOL_CONTRACTS.md`, `ENGINE_SHA.txt`, `ENGINE_INTEGRITY.md`
- `.gitignore`
- `engine/README.md` + full `engine/day-trader-skill/**` (vendored upstream)
- `apps/api/**` skeleton (exclude `.venv/`)
- `apps/web/**` skeleton (exclude `node_modules/`, `.next/`)
- `trader/.gitkeep`

**Exclude** (via `.gitignore` / care)

- `trader/**` runtime JSON, `apps/api/.venv/`, `node_modules/`, `.env*`, databases, logs, zip downloads

**Not included yet:** Phase 1 ToolRunner implementation, frontend feature pages, broker keys.

---

## 10. Exact Phase 1 implementation checklist

Phase 1 **core trade pipeline** Steps 1–5 complete. Deferred wraps remain in §10.2.

### 10.1 Foundation

- [x] Confirm engine integrity still matches `ENGINE_SHA.txt` before coding
- [x] Bootstrap `trader/` from `config.example.json` (`paper: true`) on first API boot
- [x] Implement `ToolRunner` (cwd=repo root, capture stdout/stderr/exit, timeouts; SQLite RunRecords in Step 4)
- [x] Implement `WorkspaceLock` (exclusive for writers; documented compatibility for readers)
- [x] Implement `JobQueue` for scanner (full); `entry watch` / `timemachine run` deferred
- [x] Expand `/api/health` with engine SHA, skill count, lock state, active scanner job, DB path
- [x] Structured error model: `{tool, exit_code, stderr, unconfirmed[]}`
- [x] SQLite migrations + WAL; persist jobs/runs/scan history; restart marks interrupted (no auto-replay)
- [x] History APIs: `GET /api/history/runs`, `/runs/{id}`, `/scans`, `/scans/{id}`
- [x] Engine hash investigation documented (`ENGINE_HASH_INVESTIGATION.md`) — pin matches; false mismatch was wrong hash method
- [x] Step 5 security: path allowlist, symbol validation, CORS/localhost defaults, paper-only, secret redaction, E2E scanner→risk, full upstream suite

### 10.2 Wrap all 11 tools (contract-accurate)

- [x] Scanner: `universe` / `daily` / `orb` with real flags (`--json`, `--no-write`, `--now`, `--offline`, ORB `--at` / `--max-confirm`)
- [ ] News: flat CLI; honor `--dry-run`; treat exit `1` as empty-new, `2` as error
- [x] Entry: `check` (Step 3); `watch` (job) / `watchlist` deferred — note **watch has no `--json`**
- [x] Exit: `plan` + `GET /api/plan` (show/read); `--write` only on plan
- [ ] Time Machine: `run` (job) / optional `chart`; persist `--write`; return `mc` and `history` separately
- [x] Budget: plan sizing `--write`/`--json`; reject inventing `--offline`
- [x] Risk: `--json` / `--no-write`; no `--write` flag
- [x] Broker tickets: `show` / `approve` / `decline` / `log` (+ flatten/fill/result ledger; no HTTP) (Phase 5.1)
- [ ] Alerts: `clock` / `quote` / `check` / `add --from-plan` minimum (smoke `clock` only via `/api/tools/smoke`)
- [ ] Analyst: `facts.py --json` with SEC UA handling
- [x] Congress: `ptr.py index|new|fetch|parse` with `--json` / `--dry-run` where valid (Phase 4.4)

### 10.3 Safety gates in Phase 1

- [x] Refuse live broker HTTP calls (paper adapter later)
- [ ] Approve path only via `ticket.py approve` with user reply string (ticket routes not yet)
- [x] Never background-place orders
- [x] Do not modify `engine/day-trader-skill/**`
- [x] Unit/integration tests calling tools with `--offline` fixtures from upstream
- [x] Localhost bind default; CORS restricted; path traversal blocked; public_ready=false

### 10.4 Explicitly out of Phase 1

- [ ] Next.js feature pages (Phase 2+)
- [ ] Candlestick chart adapter (Phase 3)
- [x] Paper BrokerAdapter reads + preview (Phase 5.2; submit deferred to 5.3)
- [ ] Alpaca/IBKR paper order submission (Phase 5.3)
- [ ] Indicator voting / new strategies (**never**)

---

## 11. Phase 1 readiness verdict

**Steps 1–5 complete for the core paper research backend.**  
**Verdict: READY FOR PHASE 2 GUI** (wire UI to existing APIs).  

Deferred (can land alongside or after early GUI): news, Time Machine jobs, broker tickets, alerts polish, analyst, congress. No live broker in Phase 2.