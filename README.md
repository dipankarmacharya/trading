# TraderOS AI

Paper-first trading research terminal built on
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) @ `3d0f4ef`.

| Path | Role |
| --- | --- |
| `TRADEROS_PLAN.md` | Implementation plan |
| `TOOL_CONTRACTS.md` | Verified CLI contracts |
| `ENGINE_SHA.txt` / `ENGINE_INTEGRITY.md` | Pinned engine integrity |
| `ENGINE_HASH_INVESTIGATION.md` | Hash method notes |
| `engine/day-trader-skill/` | **Immutable** analysis engine (11 tools) |
| `apps/api/` | FastAPI backend (**Phase 1 complete**) |
| `apps/web/` | Next.js UI (Phase 2+) |
| `trader/` | Runtime workspace (gitignored) |

## Status

- **Phase 1 backend:** complete (51 app tests / 315 upstream tests as of last verification)
- **Phase 2.1 UI:** dashboard shell + Overview/Settings on live API — **done**
- **Next:** Phase 2.2 scanner interactions

**Not included yet:** Scanner forms, trade desks, Time Machine/news/tickets APIs, paper broker HTTP.

## Start locally (Mac)

**API**

```bash
cd "/Users/dipan/TraderOS AI/apps/api"
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. python -m app
```

**Web (Phase 2.1)**

```bash
cd "/Users/dipan/TraderOS AI/apps/web"
npm install
npm run dev
```

- API: http://127.0.0.1:8000/docs  
- UI: http://127.0.0.1:3000  

See `apps/api/README.md` and `apps/web/README.md`.

**Not ready for public internet exposure** without authentication and deployment security.

## Verify

```bash
# App suite
cd apps/api && PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v

# Full upstream engine suite (315 tests)
cd engine/day-trader-skill && python3 -m unittest discover -s tests -v
```

## Do not

- Edit algorithms under `engine/day-trader-skill/`
- Invent indicator-voting strategies
- Place live broker orders (no broker routes in Phase 1)
- Expose API keys to the frontend
- Bind `0.0.0.0` without auth/TLS
