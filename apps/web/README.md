# TraderOS Web (`apps/web`)

Phase **3.3** — Unified trading research workspace on `/analyze` (chart hero, trade summary, evidence flow, Time Machine insights) plus Phase 3.1–3.2 charts/TM desks.

## Stack (preserved)

- Next.js 15 App Router · React 19 · TypeScript · Tailwind CSS 3

## Start on Mac

**Terminal 1 — API**

```bash
cd "/Users/dipan/TraderOS AI/apps/api"
source .venv/bin/activate
PYTHONPATH=. python -m app
```

**Terminal 2 — Web**

```bash
cd "/Users/dipan/TraderOS AI/apps/web"
npm install
npm run dev
```

- UI: http://127.0.0.1:3000  
- Scanner: http://127.0.0.1:3000/scanner  
- Analysis: http://127.0.0.1:3000/analyze  

## Phase 2.2 — Scanner

Live page `/scanner` (unchanged): daily/ORB jobs, watchlist integrity, offline reel demos.

## Phase 2.3 — Analysis workflow

| Route | Focus |
| --- | --- |
| `/analyze` | **Unified research workspace** (Phase 3.3): overview, chart + trade summary, evidence flow, TM insights, collapsible stages |
| `/signals` | Entry check |
| `/plan` | Exit plan |
| `/risk` | Budget + risk |
| `/charts` · `/charts/[symbol]` | Interactive OHLCV + plan overlays (Phase 3.1) |
| `/timemachine` | Full Monte Carlo vs history desk (Phase 3.2/3.3 header fix) |

Deep link from scanner: `/analyze?symbol=TSLA&setup=orb`

APIs:

- `POST /api/entry/check`
- `POST /api/exit/plan` · `GET /api/plan`
- `POST /api/budget/size`
- `POST /api/risk/check`
- `GET /api/charts/{symbol}` — intervals `1m|5m|15m|1d`; optional `offline`, `range`, overlays from workspace entry/plan
- `POST /api/timemachine/run` · `GET /api/timemachine/latest` — original Time Machine (mc ≠ history)

**Data flow (Phase 3.3):** Scanner → Entry → Exit → Budget → Risk → Time Machine. Each evidence card shows original tool result, source, as-of, rule, missing prerequisites, and run id when present. MC and historical counts stay side-by-side; never merged into a probability-of-profit score. UI prefers full `timemachine.mc` for seed / window / until (falls back to requested inputs, else `unavailable`).

**Local offline demo (deterministic):** bind `TSLA`, enable offline reel, `--now` `2026-10-19 10:15`, keep workspace writes on, then run Entry → Exit → Size → Risk, then Time Machine (seed 19, window 2, until 15:55).

Rules:

- Manual research never claims a scanner pass
- TRIGGERED ≠ BUY; PASS ≠ profitable
- Symbol rebinding clears downstream stage results (no cross-symbol TM bleed)
- Offline fixture vs live Yahoo labeled explicitly
- No invented SL/TP/prices or confidence scores

## Scripts

| Command | Purpose |
| --- | --- |
| `npm run dev` | UI on 127.0.0.1:3000 |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | ESLint |
| `npm run build` | Production build |
| `npm run test:helpers` | Scanner + market-time + chart + resolveMc helpers |

## Phase map

| Step | Status |
| --- | --- |
| 2.1 Shell / Overview / Settings | done |
| 2.2 Market Scanner | done |
| 2.3 Analysis / entry / exit / size / risk | done |
| 2.4 GUI polish + integration | **done** |
| Phase 3.1 Interactive charts | **done** |
| Phase 3.2 Time Machine | **done** |
| Phase 3.3 Unified research workspace | **done** |

## Rules

- Never invent prices, hits, SL/TP, or probabilities
- Empty / zero-hit ≠ API failure
- Do not modify `engine/day-trader-skill/`
