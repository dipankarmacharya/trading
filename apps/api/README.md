# TraderOS API (`apps/api`)

FastAPI backend wrapping the vendored `engine/day-trader-skill` tools.

**Phase 1 Steps 1–5 complete** for the core paper research pipeline.  
**Phase 3.1–3.4** charts + Time Machine + unified research workspace + integration E2E.  
**Phase 4.1–4.4** News, Company Analyst, Alerts, Congressional Disclosures.  
**Phase 5.1** Paper tickets via `ticket.py` (local ledger).  
**Phase 5.2** Paper `BrokerAdapter` (reads + preview).  
**Phase 5.3** Mock **SIMULATED** execution (`/api/broker/mock/*`; journal; historical isolation; real submit still **403**).  
Historical mock approvals: `POST /api/tickets/historical/{prepare,show,approve}` → isolated `trader/state/historical_simulation/broker.json` only (never production broker.json; never qualifies current-day mock).  
**Phase 5.3.1** Mock account mapping: `GET /api/broker/mock/account?historical_simulation=` reads the selected mock ledger (cash/BP). `/broker` must not use generic `/api/broker/account` for hist balances.  
**Phase 5.4** Reliability / security / GUI audit complete — see root `TRADEROS_USER_GUIDE.md` and `scripts/dev-*.sh`.  
**Not ready for public internet exposure** without authentication, TLS, and deployment hardening.  
Broker setup: [`docs/BROKER_CONFIG.md`](../../docs/BROKER_CONFIG.md).

## Phase 1 progress

| Step | Scope | Status |
| --- | --- | --- |
| 1 | ToolRunner + workspace init + lock + health | **done** |
| 2 | Scanner API + background jobs | **done** |
| 3 | Entry / exit / budget / risk | **done** |
| 4 | SQLite persistence + history + restart-safe jobs | **done** |
| 5 | Security hardening + E2E verification | **done** |

## Start locally (Mac)

```bash
cd apps/api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Preferred: localhost-only binder (127.0.0.1:8000)
PYTHONPATH=. python -m app

# Or with reload during development:
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open http://127.0.0.1:8000/docs  

**Do not** use `--host 0.0.0.0` unless you have auth/TLS. Defaults: `TRADEROS_HOST=127.0.0.1`, CORS = `localhost:3000` / `127.0.0.1:3000`.

Env knobs (prefix `TRADEROS_`): `HOST`, `PORT`, `CORS_ORIGINS`, `PAPER_ONLY` (must stay true),
`BROKER_PROVIDER` (`mock`|`alpaca_paper`|`none`), `ALLOW_BROKER_HTTP` (paper reads only),
`ALLOW_BROKER_SUBMIT` (**must stay false** in 5.2). Alpaca keys: `ALPACA_API_KEY_ID` /
`ALPACA_API_SECRET_KEY` + paper base URL only — see `docs/BROKER_CONFIG.md`.

## Security (Step 5)

- Subprocess argv is a list (`shell=False`); only allowlisted engine scripts under `engine/day-trader-skill/`.
- User file paths must resolve under repo / `trader/` / vendored engine (blocks `/etc/passwd` traversal).
- Writable outputs (e.g. risk `--out`) must stay under `trader/`.
- Ticker symbols and stop/target methods validated.
- Secrets redacted in history, errors, and public payloads.
- Paper-only enforced; broker **submit** routes disabled (Phase 5.2); live Alpaca host rejected.
- Workspace exclusive lock for writers; overlapping scanners / TM → **409**.
- Shutdown cancels active jobs; restart marks leftovers **interrupted** (never auto-replayed).
- Jobs never auto-approve or place orders.

## Endpoints

| Method | Path |
| --- | --- |
| `GET` | `/` `/api/health` `/api/workspace` |
| `POST` | `/api/workspace/init` |
| `GET` | `/api/tools` |
| `POST` | `/api/tools/smoke` |
| `POST` | `/api/scanner/universe` `/daily` `/orb` |
| `GET` | `/api/watchlist` |
| `GET` | `/api/jobs` `/api/jobs/{id}` |
| `POST` | `/api/jobs/{id}/cancel` |
| `POST` | `/api/entry/check` |
| `POST` | `/api/exit/plan` |
| `GET` | `/api/plan` |
| `POST` | `/api/budget/size` |
| `POST` | `/api/risk/check` |
| `GET` | `/api/charts/{symbol}` | OHLCV (`interval`, `range`, `offline`, overlays) |
| `POST` | `/api/timemachine/run` | Job wrapping `timemachine.py run` |
| `GET` | `/api/timemachine/latest` | Read `trader/timemachine.json` (symbol-guarded) |
| `POST` | `/api/news/check` | `news.py --json` (exit `1` = nothing new) |
| `POST` | `/api/news/research` | Alias of `/api/news/check` |
| `GET` | `/api/news/latest` | Read `trader/news_latest.json` (symbol-guarded; stale after 6h) |
| `GET` | `/api/history/runs` `/runs/{id}` `/scans` `/scans/{id}` |
| `GET` | `/api/broker/status` `/account` `/orders` `/orders/{id}` `/positions` `/app-orders` |
| `POST` | `/api/broker/preview` (eligibility only) |
| `POST` | `/api/broker/submit` `/cancel` → **403** (Phase 5.3) |

SQLite: `trader/state/traderos.db` (WAL). App broker lifecycle: `trader/state/broker_adapter.json`.

## Tests

```bash
cd apps/api && source .venv/bin/activate
PYTHONPATH=. python -m unittest discover -s tests -v

# Phase 3.4 full TSLA workflow (scanner→…→TM 10k) is included above
# (tests/test_phase34_e2e.py)

# Full upstream engine suite
cd ../../engine/day-trader-skill
python3 -m unittest discover -s tests -v
```

### News (Phase 4.1)

- Body mirrors CLI: `tickers`, `hours`, `show_all`, `forms`, `no_sec`, `no_moves`, `move_pct`, `offline`, `now`, `dry_run`, `persist`.
- Exit `0`/`1` both return HTTP 200 with shaped `news` payload; exit `2` → 400 `no_tickers`.
- Empty window ≠ retrieval failure (`status: empty` + caveat).
- Snapshot path: `trader/news_latest.json` (app-owned; engine still writes `trader/state/news.json` unless `dry_run`).
- GUI: open `/news` or the News stage on `/analyze` — no Terminal required.

### Company Analyst (Phase 4.2)

- `POST /api/analyst/research` — body: `tickers` or `symbol` XOR `cik`; `quarters` (1–40); `no_filings`; `write_metrics`; `metrics_path`; `offline`; `config`; `persist`; `timeout_sec`.
- `GET /api/analyst/latest?symbol=` — prior `trader/analyst_latest.json` (symbol-guarded; stale after 24h).
- `GET /api/analyst/{symbol}` — convenience single-ticker research (live SEC path).
- Exit `0`/`1` → HTTP 200 (`partial` when exit 1); exit `2` / missing UA → 400/422 (`unknown_ticker`, `no_user_agent`, …).
- Payload preserves raw SEC dollars/EPS/dates; annotates `field_origins` (`reported` vs `derived`). No ratings, fair values, or invented zeros.
- Offline fixtures: `engine/day-trader-skill/tests/fixtures/trader-analyst` (AAPL, KO).
- GUI: open `/analyst` or the Company Analyst stage on `/analyze` — no Terminal required.

### Alerts (Phase 4.3)

- `GET /api/alerts?symbol=` — rules + rung status from `trader/alerts.json` + `trader/state/alerts.json` (`list` has no `--json`).
- `POST /api/alerts` — `alerts.py add` (above/below/stop/target/pct/time/opening_bell).
- `POST /api/alerts/from-plan` — stop/target/flat-by from `trader/plan.json`.
- `POST /api/alerts/check` — manual evaluation (`--json`); exit 0 = rang, exit 1 = nothing hit (HTTP 200).
- `POST /api/alerts/reset` — re-arm a rung id (engine has **no delete**).
- `GET /api/alerts/history` — engine `rung` events + application check log (not invented).
- `GET /api/alerts/check/latest` — last persisted check snapshot.
- `GET|POST /api/alerts/clock`, `POST /api/alerts/quote`.
- **Manual checks only** — no continuous monitor, no external notifications, rings never trade.
- Offline fixtures: `engine/day-trader-skill/tests/fixtures/trader-alerts`.
- GUI: `/alerts` or Stage 9 on `/analyze`.

### Congressional Disclosures (Phase 4.4)

- `POST /api/congress/research` — `ptr.py index --json` (House Clerk yearly FD index). Body: `member`/`members`, `year`, `since`, `filing_type` (`P` default; `""` = all), `limit`, `offline`, optional `symbol` (index has no tickers — filter returns empty with note).
- `POST /api/congress/new` — `ptr.py new --json` (new DocIDs vs `trader/state/pelosi.json`); supports `dry_run`, `today`, `read`, `offline`.
- `POST /api/congress/parse` — `ptr.py parse TEXT --json` on allowlisted paths under `trader/state/` or engine fixtures.
- `POST /api/congress/fetch` — `ptr.py fetch DOC_ID --json` (live House PDF; optional `pdftotext`).
- `POST /api/congress/import-text` — paste `pdftotext -layout` output into `trader/state/ptr-text/` (no arbitrary client paths).
- `GET /api/congress/latest?symbol=` — `trader/congress_latest.json` (symbol filters **parsed rows** only; stale after 24h).
- `GET /api/congress/history?symbol=` — application research run summaries (not invented filings).
- Amounts remain STOCK Act **ranges**; transaction date ≠ filing date; no exact dollars invented; blank ticker = uncertain.
- Senate EFD search is **not** automated (user must accept the agreement manually).
- Offline fixtures: `engine/day-trader-skill/tests/fixtures/trader-pelosi/` (`2026FD.zip`, PTR `.txt`).
- GUI: `/congress` or Stage 10 on `/analyze`. Disclosures never become BUY/SELL signals.

### SEC User-Agent (News + Company Analyst)

Original `facts.py` / `news.py` resolve identity in this order: CLI `--user-agent` (TraderOS does **not** accept this from the browser) → env `SEC_USER_AGENT` → `sec_user_agent` in `trader/config.json`. Values containing `you@example.com` are treated as missing.

**Preferred (local-only):**

1. `cp .env.example .env` at the **repo root** (`.env` is gitignored).
2. Edit `.env` in your own editor; set `SEC_USER_AGENT=Your Real Name you@your-domain.tld` (real name + email — SEC fair-access requirement).
3. Restart the API (`PYTHONPATH=. python -m app` from `apps/api`). Startup prints only configured/not — never the string.
4. Confirm `GET /api/health` → `security.sec_user_agent_configured: true` and `sec_user_agent_source: "SEC_USER_AGENT"`.

**Fallback:** put a real `sec_user_agent` in `trader/config.json` (already covered by `trader/**` in `.gitignore`). Do not commit contact details. Do not put them in chat or the UI.

Optional live unittest: `TRADEROS_LIVE_SEC=1` with a real UA configured.

### Phase 3.4 / 4.x verified counts (re-run after each change)

| Suite | Result |
| --- | --- |
| API unittest | **181** OK (1 skipped) after Phase 5.5 |
| Upstream engine | **315** OK |
| Engine content tree | pin match (`919a9cf3…`) |

Canonical offline TSLA workflow (fixture execution, not UI hardcodes):

- Entry **364.18** · Stop **358.32** · Target **370.04** · Risk/share **5.86**
- Shares **8** · Planned risk **46.88** · Risk **PASS**
- TM 10000 / seed 19 / until **15:55** (from plan `flat_by`, not engine default 16:00): MC 29.17% / 24.2% / 46.63% (+0.045R); history 59 / 33 / 13 / 15 / 5 (−0.07R)

**Cutoff:** `POST /api/timemachine/run` returns `data_used.cutoff` with `source` ∈ {`explicit`,`plan_flat_by`,`engine_default`}, `effective_until`, and whether argv includes `--until`. Engine default remains **16:00** when the flag is omitted.

## Rules

- Do not edit `engine/day-trader-skill` algorithms.
- CLI argv must match `TOOL_CONTRACTS.md`.
- Paper trading only; no live brokerage; Phase 5.2 submit disabled.
- Offline fixture tests ≠ live connectivity confirmation (see `LIVE_CONNECTIVITY.txt` when probe runs).
### Paper Tickets (Phase 5.1)

- `GET /api/tickets` / `POST /api/tickets/preview` — `ticket.py show --json` (READY vs not).
- `POST /api/tickets/approve` — typed `--reply` with `confirm=true` (records yes in `trader/state/broker.json` only).
- `POST /api/tickets/historical/prepare|show|approve` — isolated HISTORICAL SIMULATION fixture (Oct 19); writes `trader/state/historical_simulation/*` only; requires `acknowledge_historical_simulation=true` + typed yes; authorizes historical mock submit only.
- `POST /api/tickets/decline` (+ `/cancel` alias) — engine decline (not live cancel).
- `POST /api/tickets/flatten` — replaces `orders.json` (requires `confirm` + `confirm_replace_orders`; app backups prior file).
- `POST /api/tickets/result` / `fill` — ledger updates only (`acknowledge_no_broker=true`); no brokerage queries.
- `GET /api/tickets/log` / `history` — engine log + app confirmation history.
- Risk PASS ≠ brokerage authorization. GUI: `/tickets` or Stage 11 on `/analyze`.

### Paper BrokerAdapter (Phase 5.2)

- `GET /api/broker/status|account|orders|positions|app-orders` — Mock or optional Alpaca **paper** reads.
- `POST /api/broker/preview` — combines ticket + real NY-day risk + provider BP/capability checks.
- `POST /api/broker/submit|/cancel` → **403** (Phase 5.3).
- Live Alpaca host rejected. See `docs/BROKER_CONFIG.md`. GUI: `/broker` or Stage 12 on `/analyze`.
