# TraderOS AI — Beginner User Guide

Paper-first local research workstation built on the original
[day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) engine.
TraderOS wraps those tools in a FastAPI backend and a dark trading GUI.
**It does not place live brokerage orders.**

---

## 1. How to start TraderOS AI (Mac)

From the repo root:

```bash
chmod +x scripts/dev-start.sh scripts/dev-stop.sh scripts/dev-status.sh   # once
./scripts/dev-start.sh
./scripts/dev-status.sh
```

- UI: http://127.0.0.1:3000  
- API docs: http://127.0.0.1:8000/docs  

Stop cleanly (only TraderOS ports 8000 / 3000):

```bash
./scripts/dev-stop.sh
```

**First-time setup** (if the launcher complains):

```bash
cd apps/api && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cd ../web && npm install
```

Optional SEC filings: put `SEC_USER_AGENT="Your Name you@example.com"` in a gitignored `.env`.

The API binds **127.0.0.1 only**. Do not expose it publicly without auth/TLS.

---

## 2. AI Research Agent (beginner chat)

Prefer asking questions instead of visiting every desk:

1. Open **AI Assistant** in the left sidebar (`/agent`), or go to http://127.0.0.1:3000/agent  
2. Keep mode on **Offline classroom** for the Oct 19 2026 demo.  
3. Click a suggested question (e.g. **Analyze TSLA (fixture)**) or type your own.  
4. Read the plain-English answer first; open **Technical details** for tools and evidence.  
5. Follow-ups stay in the same session (e.g. “Why did the entry pass?”).  
6. **Reset chat** clears the session. Switching to **Live research** starts a fresh session so fixture numbers cannot look “current.”

The Agent cannot approve tickets, submit orders, simulate fills, or change risk settings.  
Numbers are verified by the backend against tool evidence — the UI does not invent prices.

More detail: `TRADEROS_AGENT_UI.md`.

---

## 3. How to scan stocks

1. Open **Market Scanner** (`/scanner`).
2. Choose Daily Scan or Opening Range Breakout.
3. For a deterministic demo, enable **Replay offline fixture** (Oct 19 2026 reel).
4. Run scan and wait for the job to finish.
5. Click a symbol to jump into research (`/analyze`).

Scanner results come from original `scan.py` — not invented UI scores.

---

## 4. Charts and research

- **Charts** (`/charts/TSLA`): OHLCV candles + plan overlays from saved plans.
- **Stock Analysis** (`/analyze`): guided stages for one symbol.
- **News** / **Company Analyst**: Yahoo + SEC research (need User-Agent for live SEC).
- **Alerts**: manual price/clock checks only — never auto-trade.
- **Congressional Disclosures**: House PTR research; independent of trade signals.

Always read the **source / as-of / offline** labels. Fixture data is historical, not live.

---

## 5. Entry and exit decisions

- **Signals / Entry**: original `entry.py` → WAITING / TRIGGERED / EXPIRED.
- **Plan / Exit**: original `exit.py` → stop, target, flat-by plan.

TRIGGERED means a bar-close rule fired. It is **not** a buy order and **not** broker submission.

---

## 6. Position sizing and risk

1. **Budget / size** (`size.py`) → share count into `trader/orders.json`.
2. **Risk check** (`check.py`) → PASS or BLOCK into `trader/state/risk.json`.

**PASS is not authorization.** You must still review the ticket and type `yes`.

---

## 7. Interpreting Time Machine

Time Machine shows two separate ideas:

- **Monte Carlo** path odds from the stock’s own bars (simulation, not a forecast).
- **Historical firings** — how often the rule fired on past bars.

Never merge them into a single “win probability.”

---

## 8. Paper tickets (approve without a broker)

1. Open **Paper Tickets** (`/tickets`) or Analyze Stage 11.
2. Preview tickets — READY needs risk PASS + matching fingerprint for the evaluation day.
3. Type a reply that **starts with `yes`** (not “sure” / “ok”).
4. Confirm. This writes the local approval ledger via original `ticket.py`.
5. Ticket yes does **not** place a mock or real order by itself.

---

## 9. Historical simulated orders

For the Oct 19 2026 TSLA fixture without touching production trading ledgers:

1. Open **Paper Broker** (`/broker`).
2. Enable **HISTORICAL SIMULATION**.
3. **Prepare historical fixture** → type `yes` → acknowledge historical simulation → **Approve historical ticket**.
4. **Mock preview** → confirm + acknowledge SIMULATED execution → submit.

Approvals go to `trader/state/historical_simulation/broker.json`.  
Fills go to `trader/state/mock_broker_historical.json`.  
They **cannot** authorize current-day mock submit.

Normal (non-historical) mock uses a separate live mock ledger.

---

## 10. Orders, positions, and journal

On `/broker` with the correct mode selected:

- Toggling **HISTORICAL SIMULATION** clears the panel and shows a loading state until the matching ledger returns — never trust balances that appear under the wrong mode label.
- **Cash / buying power** come from `/api/broker/mock/account` for that ledger (account id, path, as_of, and source are shown together).
- After BUY 8 TSLA @ 364.18 from $100,000 cash → **$97,086.56** cash and BP (no fees, no margin).
- Bracket children show as **TAKE-PROFIT** and **STOP-LOSS** in one OCO group.
- Filling one exit cancels or shrinks the sibling so you cannot double-close.
- **Journal** (`/journal`) lists SIMULATED fills only — not real brokerage statements. The historical/live checkbox is remembered for the current browser tab session and clears rows while switching so ledgers cannot mix.
- Realized P&L appears only after simulated exit fills (cost basis vs exit price). Positions show cost basis, not invented marks.

Charts: opening `/charts/TSLA` auto-loads the offline fixture when that checkbox is on. Pass a fixture **path** to `offline=` — boolean flags like `offline=1` are rejected with a clear error.

---

## 11. Original GitHub repo vs TraderOS

| Original day-trader-skill | TraderOS adds |
| --- | --- |
| 11 CLI Python skills | Same skills via FastAPI ToolRunner |
| JSON files under `trader/` | Jobs, SQLite run history, locks |
| Manual Terminal / Claude Desktop | Dark professional GUI |
| `ticket.py` local ledger only | Mock SIMULATED broker + journal |
| No charts UI | Chart page + Analyze workspace |
| No HTTP broker | Optional Alpaca **paper reads**; submit disabled |

---

## 12. Still unavailable

- Live brokerage order placement (Alpaca/IBKR POST).
- Alpaca paper **submit** (forced off).
- Continuous alert push notifications / schedulers.
- Senate automated filings.
- Guaranteed stop fills or tick-level data.
- Public internet deployment hardening (auth, TLS).
- Invented strategies, indicator voting, or prediction probabilities.

---

## Quick troubleshooting

| Symptom | Fix |
| --- | --- |
| Port 8000 already in use | `./scripts/dev-status.sh` then `./scripts/dev-stop.sh` |
| Stale API routes after code change | Stop + start API (no duplicate processes) |
| Next.js weird chunk errors | Prefer `npm run dev` (uses `.next-dev`); avoid mixing with `npm run build` `.next` |
| Hist account shows $100,000 | Enable HISTORICAL SIMULATION and Refresh — balances use mock hist ledger |
| “Not eligible” on mock preview | Missing typed yes / wrong ledger / stale risk day |

For contracts and integrity: `TOOL_CONTRACTS.md`, `ENGINE_SHA.txt`, `docs/BROKER_CONFIG.md`.
