# TraderOS AI

Paper-first trading research terminal built on
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) @ `3d0f4ef`.

| Path | Role |
| --- | --- |
| `TRADEROS_PLAN.md` | Implementation plan |
| `TRADEROS_USER_GUIDE.md` | Beginner how-to (start, scan, tickets, mock broker) |
| `TOOL_CONTRACTS.md` | Verified CLI contracts |
| `ENGINE_SHA.txt` / `ENGINE_INTEGRITY.md` | Pinned engine integrity |
| `docs/BROKER_CONFIG.md` | Paper / mock broker configuration |
| `engine/day-trader-skill/` | **Immutable** analysis engine (11 tools) |
| `apps/api/` | FastAPI backend |
| `apps/web/` | Next.js dark terminal UI |
| `scripts/dev-*.sh` | Local Mac start / stop / status |
| `trader/` | Runtime workspace (gitignored) |

## Status

**Phase 0–5.4 complete** — local paper research workstation with SIMULATED mock execution.

- Phases 1–4: research pipeline, charts, Time Machine, news/analyst/alerts/congress
- Phase 5.1–5.3.1: tickets, BrokerAdapter, mock fills/journal, hist account + OCO integrity
- Phase 5.4: reliability, security, GUI polish, startup scripts, user guide

**Not included:** live brokerage order placement, Alpaca paper submit, public deployment hardening.

## Start locally (Mac)

```bash
chmod +x scripts/dev-start.sh scripts/dev-stop.sh scripts/dev-status.sh
./scripts/dev-start.sh
./scripts/dev-status.sh
```

- UI: http://127.0.0.1:3000  
- API: http://127.0.0.1:8000/docs  

Stop (TraderOS ports only): `./scripts/dev-stop.sh`

Manual fallback: see `apps/api/README.md` and `apps/web/README.md`.

**Not ready for public internet exposure** without authentication and TLS.

## Verify

```bash
cd apps/api && PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v
cd engine/day-trader-skill && python3 -m unittest discover -s tests -v
cd apps/web && npm run typecheck && npm run lint && npm run test:helpers && npm run build
```

Engine pin: `85` files · `content_tree_sha256=919a9cf3…` (see `ENGINE_SHA.txt`).

## Do not

- Edit algorithms under `engine/day-trader-skill/`
- Invent indicator-voting strategies or prediction probabilities
- Enable live / Alpaca paper order submission
- Expose API keys to the frontend
- Bind `0.0.0.0` without auth/TLS
