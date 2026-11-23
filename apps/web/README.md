# TraderOS Web (`apps/web`)

Phase **6.3 / 7.2B** — Local paper research workstation + **AI Assistant** (`/agent`), including **scan → ≤3 analyze** research workflow UI. Prefer repo `./scripts/dev-start.sh` for Mac startup. See root `TRADEROS_USER_GUIDE.md`, `TRADEROS_AGENT_UI.md`, and `TRADEROS_AGENT_PHASE72B_REPORT.md`.

## Stack

- Next.js 15 App Router · React 19 · TypeScript · Tailwind CSS 3

## Start on Mac

**Terminal 1 — API**

```bash
cd apps/api
source .venv/bin/activate
PYTHONPATH=. python -m app
```

**Terminal 2 — Web**

```bash
cd apps/web
npm install
npm run dev
```

- UI: http://127.0.0.1:3000  
- **AI Assistant:** http://127.0.0.1:3000/agent  
- Scanner: http://127.0.0.1:3000/scanner  
- Analysis: http://127.0.0.1:3000/analyze  
- Charts: http://127.0.0.1:3000/charts/TSLA  
- Time Machine: http://127.0.0.1:3000/timemachine?symbol=TSLA  
- Paper Broker: http://127.0.0.1:3000/broker  

### AI Assistant quick start

1. Open `/agent` (sidebar **AI Assistant**).  
2. Keep **Offline classroom** mode.  
3. Click **Analyze TSLA (fixture)** or type a question.  
4. Expand **Technical details** for tools/evidence.  
5. Use **Reset chat** to clear the session.  

The UI uses the deterministic provider only in this phase (no paid model keys).  


## How to run a scan

1. Open `/scanner`.
2. Choose **Daily Scan** or **Opening Range Breakout**.
3. Optionally enable **Replay offline fixture** (Oct 19 2026 reel — not live quotes).
4. Click **Run scan**. Poll until the job completes; results appear in the table.
5. Click a ticker → **Analyze** deep-links to `/analyze?symbol=…&setup=…`.

Zero hits are a valid engine outcome (not an API failure). PARTIAL ORB scans mean stage-2 was capped.

## How to analyze a stock

1. Open `/analyze` (or deep-link with `?symbol=TSLA&setup=orb`).
2. **Bind symbol** (switching symbols clears later-stage results so stale plans cannot bleed across tickers).
3. For the deterministic demo: enable **Offline TSLA Oct 19 reel**, keep **Write artifacts** on, target method **1R**, `--now` **10:15 triggered**.
4. Run stages in order: Entry → Exit → Size → Risk.
5. Chart overlays and the trade summary update from real workspace artifacts only.

Canonical offline levels (engine, not UI hardcodes): entry **364.18**, stop **358.32**, target **370.04**, risk/share **5.86**, shares **8**, planned risk **46.88**, risk **PASS**.

## How to run Time Machine

1. Complete an exit plan so `trader/plan.json` exists for the bound symbol.
2. On `/analyze` click **Run TM**, or use the full `/timemachine` desk.
3. Defaults: **10000** replays, seed **19**, window ±2, until from plan `flat_by` (typically **15:55**).
4. Offline demo uses `TSLA-60d5m.json.gz` with `--now 2026-10-19 10:50`.

Verified offline results with until **15:55** (seed 19, 10k):

| Panel | Values |
| --- | --- |
| MC | target first **29.2%**, stop **24.2%**, neither **46.6%**, avg **+0.045R** |
| History | sessions **59**, triggers **33**, target **13** / stop **15** / neither **5**, avg **-0.07R** |

Monte Carlo ≠ historical counts — never merged into a confidence score.

## How to interpret results

- **TRIGGERED** = bar-close rule fired — not a BUY and not broker submission.
- **Risk PASS** = paper rules cleared — not a profitability claim.
- **Unavailable** cells mean that stage has not completed for this symbol.
- **Prior result (stale)** on TM means a newer run failed; the last successful artifact is kept and labeled.
- Offline fixture vs live Yahoo is labeled explicitly in badges.

## Browser checks (Phase 3.4 / 3.4.1)

Hard-refresh and client-navigate: Overview → Scanner → Analyze → Charts → Time Machine. Sidebar active state is mount-gated (no hydration className mismatch).

### `data-cursor-ref` hydration warning (not an app bug)

Cursor’s in-IDE browser injects `data-cursor-ref="…"` onto DOM nodes for click targeting (including the TopBar **Menu** button). That attribute is **not** in TraderOS source (`rg data-cursor-ref apps/web` → empty). SSR HTML from `curl http://127.0.0.1:3000/` also contains **zero** `data-cursor-ref` attributes. When Cursor mutates the live DOM before/during React hydrate, Next.js reports:

> A tree hydrated but some attributes of the server rendered HTML didn't match…

**Do not** patch TopBar / add `suppressHydrationWarning` for this. Verify in a normal browser (Safari/Chrome without Cursor automation) or via `curl` SSR. Application-origin hydration errors remain fixed via mount-gated Sidebar + MarketClock placeholders.

### Time Machine cutoff (15:55 vs 16:00)

| Layer | Value | Meaning |
| --- | --- | --- |
| Engine default | **16:00** | `timemachine.py` when `--until` omitted (session close) |
| Exit `flat_by` | **15:55** | `exit.py` / `config.json` default — out before close |
| TraderOS mapping | plan `flat_by` → `--until` | Matches SKILL.md so “neither” = still open at flat-by |
| Explicit UI/API | caller `--until` | Overrides plan and engine default |

Blank Until in the TM desk → API uses workspace plan `flat_by` when present; otherwise engine **16:00**.

## Scripts

| Command | Purpose |
| --- | --- |
| `npm run dev` | UI on 127.0.0.1:3000 (writes `.next-dev/`) |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | ESLint |
| `npm run build` | Production build (writes `.next/`) |
| `npm run test:helpers` | Scanner + market-time + chart + resolveMc + cutoff + news + analyst helpers |

**Dev vs build isolation:** `NEXT_DIST_DIR` separates caches (`.next-dev` for `npm run dev`, `.next` for `npm run build`/`start`). Running a production build while `next dev` is up must not wipe the live server (was the root cause of HTTP 500 / missing manifests / `./619.js`). If `.next*` ever looks corrupted: stop every Next process for this app, delete both dirs, then `npm run dev` again.

## Phase map

| Step | Status |
| --- | --- |
| 2.1–2.4 Core trade UI | done |
| Phase 3.1 Interactive charts | done |
| Phase 3.2 Time Machine | done |
| Phase 3.3 Unified research workspace | done |
| Phase 3.4 Integration / reliability / polish | **done** |
| Phase 4.1 News & Market Catalysts | **done** |
| Phase 4.1.1 News attribution | **done** |
| Phase 4.2 Company Analyst | **done** |
| Phase 4.3 Alerts & Monitoring | **done** (manual check only) |
| Phase 4.4 Congressional Disclosures | **done** (House PTRs; Senate manual) |
| Phase 5.1 Paper Tickets | **done** (typed yes; local ledger) |
| Phase 5.2 Paper Broker | **done** (adapter reads + preview) |
| Phase 5.3 Mock execution | **done** (SIMULATED submit, journal, historical isolation) |

## News & Catalysts (GUI, no Terminal)

1. Start API (`apps/api`: `PYTHONPATH=. python -m app`) and UI (`npm run dev`).
2. Open **News & Catalysts** in the sidebar (`/news`), or the **News** stage on **Stock Analysis** (`/analyze`).
3. Enter a ticker → **Run news research**. Optional: Include seen, Skip SEC, Offline fixture (TSLA reel).
4. Expand a row for summary, engine tags, and a validated source link. Yahoo items show **Returned by SYM feed** (feed association — not confirmed company relevance). Optional **Verified company feed only (SEC)** filters to EDGAR filings. **Load latest** shows the last persisted snapshot (labeled cached / stale).
5. Keyword tags (analyst, deal, …) are title matches — not sentiment or trade signals. News does **not** change entry/exit/size/risk outputs.

## Company Analyst (GUI, no Terminal)

1. Start API and UI as above.
2. Open **Company Analyst** (`/analyst`), or stage **3 · Company Analyst** on `/analyze`.
3. Enter a symbol (e.g. **AAPL**) → **Run Company Research**. For deterministic CI/demo, enable **Offline fixtures (AAPL / KO)**.
4. Review identity (entity, CIK), TTM (engine-derived), quarterly table (click a cell for reported vs derived explanation), filings links, and missing-data notes.
5. **Load latest snapshot** reads `trader/analyst_latest.json` for the bound ticker (cached / older labeled). Cross-ticker snapshots are rejected.
6. Fundamentals do **not** change entry, stop, target, size, or risk. No ratings, fair values, or confidence scores are shown — the original tool does not produce them.

## Alerts & Monitoring (GUI, no Terminal)

1. Open **Alerts & Monitoring** (`/alerts`) or Stage **9 · Alerts** on `/analyze`.
2. Create a supported rule (above/below/stop/target/%/time/opening bell) or **From plan.json**.
3. Press **Check Alerts** (optional Offline fixtures + `--now` for the TSLA reel). Exit “nothing hit” is valid.
4. Triggered rules show rung time; **Reset (re-arm)** clears rung state. There is **no delete** in the original tool.
5. Alerts never auto-trade and do not alter entry/exit/size/risk/TM.

**Monitoring:** Phase 4.3 is **manual check only**. Continuous scheduling / push notifications are deferred.

## Congressional Disclosures (GUI, no Terminal)

1. Open **Congressional Disclosures** (`/congress`) or Stage **10 · Congress** on `/analyze`.
2. Prefer **Offline fixture** for deterministic demos (`2026FD.zip` + PTR text under `tests/fixtures/trader-pelosi`).
3. **Research index** lists House Clerk filings (DocID, filed date, member, PDF link). Index rows have **no tickers** — a workspace ticker filter will show empty until you parse a PTR.
4. **Parse offline PTR text** (or paste `pdftotext -layout` via **Import text + parse**) to see transaction rows: owner, asset, ticker when present, trade date, filing date, delay, amount **range**.
5. **Check new PTRs** uses `trader/state/pelosi.json` (dry-run available offline). **Fetch PDF (live)** needs network and optional poppler `pdftotext`.
6. Senate filings are **not** automated — accept the Senate EFD agreement yourself if needed.
7. Disclosures never auto-trade and do not alter entry/exit/size/risk/TM. Ranges are never shown as exact dollars.

## Paper Tickets (GUI, no Terminal)

1. Complete Entry → Exit → Size → Risk for a symbol (offline TSLA reel: pin clock `2026-10-19 10:15`).
2. Open **Paper Tickets** (`/tickets`) or Stage **11** on `/analyze`.
3. **Preview tickets** — READY only after risk PASS for this fingerprint today.
4. Type an explicit yes (`yes`, not `sure` / `yes to all`), check the confirmation box, **Record yes**.
5. Decline uses engine `decline`. Flatten requires dual confirmation (replaces `orders.json`; then re-risk).
6. Phase 5.1 approval is a local ledger entry only (`ticket.py` never talks to a broker).

## Paper Broker (GUI, no Terminal)

1. Start API + UI. Default provider is **Mock paper** (deterministic, no network).
2. Open **Paper Broker** (`/broker`) or Stage **12 · Broker Preview** on `/analyze`.
3. Review provider/status, account cash/BP (adapter-reported), open orders, positions.
4. Run **Paper order preview** — shows ticket decision, risk match, buying-power check, and blocked reasons.
5. For **HISTORICAL SIMULATION** (Oct 19 fixture): enable the checkbox → **Prepare historical fixture** → type `yes` + acknowledge isolated ledger → **Approve historical ticket** (writes `historical_simulation/broker.json` only; never production). Then **Mock preview**. That yes does not authorize current-day mock.
6. Use **Mock preview → Confirm SIMULATED submit** (two checkboxes). Account cash/BP come from `/api/broker/mock/account` for the **selected** ledger (hist vs live). Open **Trading Journal** (`/journal`) for saved SIMULATED rows. Real `/api/broker/submit` stays 403.

## Known limitations

- Real/Alpaca order POST remains disabled (`/api/broker/submit` → 403).
- Senate EFD automation is intentionally unsupported (legal agreement click).
- Live House PDF parse needs network + optional `pdftotext`; without it, use paste/import or fixtures.
- No continuous alert monitor or external notifications in Phase 4.3.
- No live brokerage; paper research only.
- Live SEC (News filings + Company Analyst) needs `SEC_USER_AGENT` in a gitignored repo-root `.env` (preferred; see root `.env.example`) or a real `sec_user_agent` in `trader/config.json`. Never enter contact details in the UI or chat. Restart the API after changing `.env`.
- Yahoo data is unofficial / delayed; offline fixtures are authoritative for CI.
- TM with until `16:00` (upstream reel default) differs slightly from plan `flat_by` `15:55` used by TraderOS.
- Do not modify `engine/day-trader-skill/`.
