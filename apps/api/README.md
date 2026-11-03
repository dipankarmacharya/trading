# TraderOS API (`apps/api`)

FastAPI backend wrapping the vendored `engine/day-trader-skill` tools.

**Phase 1 Steps 1–5 complete** for the core paper research pipeline.  
**Phase 3.1–3.3** charts + Time Machine + unified `/analyze` research workspace (UI); API adapters unchanged in spirit (mc ≠ history).  
**Not ready for public internet exposure** without authentication, TLS, and deployment hardening.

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
cd "/Users/dipan/TraderOS AI/apps/api"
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

Env knobs (prefix `TRADEROS_`): `HOST`, `PORT`, `CORS_ORIGINS`, `PAPER_ONLY` (must stay true), `ALLOW_BROKER_HTTP` (must stay false).

## Security (Step 5)

- Subprocess argv is a list (`shell=False`); only allowlisted engine scripts under `engine/day-trader-skill/`.
- User file paths must resolve under repo / `trader/` / vendored engine (blocks `/etc/passwd` traversal).
- Writable outputs (e.g. risk `--out`) must stay under `trader/`.
- Ticker symbols and stop/target methods validated.
- Secrets redacted in history, errors, and public payloads.
- Paper-only enforced; **no broker HTTP routes**.
- Workspace exclusive lock for writers; overlapping scanners → **409**.
- Shutdown cancels active jobs; restart marks leftovers **interrupted** (never auto-replayed).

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
| `GET` | `/api/charts/{symbol}` | Phase 3.1 OHLCV (`interval`, `range`, `offline`, overlays) |
| `POST` | `/api/timemachine/run` | Phase 3.2 job wrapping `timemachine.py run` |
| `GET` | `/api/timemachine/latest` | Phase 3.2 read `trader/timemachine.json` |
| `GET` | `/api/history/runs` `/runs/{id}` `/scans` `/scans/{id}` |

SQLite: `trader/state/traderos.db` (WAL).

## Tests

```bash
cd apps/api && source .venv/bin/activate
PYTHONPATH=. python -m unittest discover -s tests -v

# Full upstream engine suite
cd ../../engine/day-trader-skill
python3 -m unittest discover -s tests -v
```

## Rules

- Do not edit `engine/day-trader-skill` algorithms.
- CLI argv must match `TOOL_CONTRACTS.md`.
- Paper trading only in Phase 1.
- Offline fixture tests ≠ live connectivity confirmation (see `LIVE_CONNECTIVITY.txt` when probe runs).
