# TraderOS AI — Learning Map (beginner-friendly)

Use this as a map of the product before you trade with it. TraderOS AI is a **local paper research workstation**. It wraps the original Day Trader Skill engine. It does **not** place real broker orders from this UI.

---

## Big idea in one paragraph

You research a ticker with original skills (scanner → news → entry → exit → size → risk → time machine). When risk **PASS**es, you can build a **ticket**, then optionally run a **SIMULATED** mock fill on an isolated paper ledger. Charts and Time Machine help you **see** history and statistics — they are not a promise of future profit.

---

## Modes you must understand

| Mode | What it means |
| --- | --- |
| **Live Yahoo / market path** | Uses current data feeds where configured. Good for learning today’s tape. |
| **Offline fixture** | Uses recorded Oct 19 2026 TSLA (and related) files. Best for reproducible learning. |
| **Historical simulation ledger** | Separate mock cash/orders/journal for the pinned Oct 19 classroom trade. |
| **Normal mock ledger** | Separate “today-style” paper account. Hist approvals do **not** unlock this ledger. |
| **Monte Carlo (Time Machine)** | Simulated random paths for statistics — **not** the same as what actually happened that day. |

---

## Screen guide

### Overview (`/`)
- **Does:** Health of API, skills present, phase banner, clock.
- **Skill:** none (app shell).
- **Inputs:** none required.
- **Outputs:** status badges (API ONLINE, skill count).
- **Saved state?** No.
- **Learn first:** Confirm API ONLINE before trusting other pages.

### Scanner (`/scanner`)
- **Does:** Runs the original **trader-scanner** (or shows offline fixture watchlist).
- **Skill:** trader-scanner.
- **Inputs:** Scan / offline fixture toggle.
- **Outputs:** Ranked symbols with as-of labels.
- **Saved state?** May write scan artifacts under `trader/artifacts/` when write mode is on.
- **Learn first:** A listed symbol is a **candidate**, not an automatic trade.

### Analyze (`/analyze`)
- **Does:** One workspace to run research stages (news, analyst, entry, exit, size, risk, TM) for a symbol.
- **Skills:** news, analyst, entry, exit, budget, risk, timemachine (as stages).
- **Inputs:** Symbol; offline reel checkbox; “write artifacts” for size/risk.
- **Outputs:** Stage statuses; chart overlays when levels exist.
- **Saved state?** Yes if write artifacts is checked (JSON under artifacts).
- **Learn first:** Exit/size/risk stay unavailable until earlier stages succeed for that session.

### Signals (`/signals`)
- **Does:** Focused **entry** / signal view.
- **Skill:** trader-entry.
- **Inputs:** Symbol / job controls.
- **Outputs:** Entry trigger levels and timing notes.
- **Saved state?** Artifacts when written.
- **Learn first:** Entry trigger ≠ filled order.

### Charts (`/charts` or `/charts/TSLA`)
- **Does:** Candles + optional plan overlays (entry/stop/target).
- **Skill:** uses chart API; overlays from plan/fixture.
- **Inputs:** Symbol; offline fixture; **Load** button.
- **Outputs:** Visual bars and levels.
- **Saved state?** No (view only).
- **Learn first:** You may need to press **Load** even when the URL already has the symbol. Offline fixture ≠ live Yahoo path.

### Plan (`/plan`)
- **Does:** Shows exit plan (stop / target / structure).
- **Skill:** trader-exit (+ plan artifacts).
- **Inputs:** Symbol with prior entry/exit artifacts.
- **Outputs:** Stop, target, R multiples.
- **Saved state?** Reads artifacts; does not place orders.
- **Learn first:** Planned levels are **proposals** until you intentionally ticket them.

### Risk (`/risk`)
- **Does:** Position size and risk gate (PASS/FAIL + fingerprint).
- **Skills:** trader-budget, trader-risk.
- **Inputs:** Plan levels, account risk %, artifacts.
- **Outputs:** Qty, max loss $, fingerprint.
- **Saved state?** Writes `risk.json` when pipeline writes.
- **Learn first:** Fingerprint ties ticket/mock preview to a specific plan — mismatch = reject.

### Time Machine (`/timemachine`)
- **Does:** Historical replay + Monte Carlo-style exploration for a setup.
- **Skill:** trader-timemachine.
- **Inputs:** Symbol, date/time pin, job run.
- **Outputs:** Counts, paths, stats labeled as simulation where applicable.
- **Saved state?** Job artifacts; does not move broker cash.
- **Learn first:** Simulated path stats are **not** the same as the recorded Oct 19 fill.

### News (`/news`)
- **Does:** Headline / catalyst research.
- **Skill:** trader-news.
- **Inputs:** Symbol; live vs offline.
- **Outputs:** News items with as-of labels.
- **Saved state?** Optional artifacts.
- **Learn first:** News does **not** auto-approve a trade.

### Analyst (`/analyst`)
- **Does:** Street / estimate style research panel.
- **Skill:** trader-analyst.
- **Inputs:** Symbol.
- **Outputs:** Analyst-oriented summaries.
- **Saved state?** Optional artifacts.
- **Learn first:** Independent research — not part of automatic entry math.

### Alerts (`/alerts`)
- **Does:** Alert rules / notifications surface.
- **Skill:** trader-alerts.
- **Inputs:** Alert definitions / jobs.
- **Outputs:** Alert status.
- **Saved state?** Alert config artifacts if written.
- **Learn first:** Alerts remind you; they do not submit broker orders here.

### Congress (`/congress`)
- **Does:** Congressional trading disclosure research (Pelosi skill lineage).
- **Skill:** trader-pelosi.
- **Inputs:** Query / symbol context.
- **Outputs:** Disclosure-oriented findings.
- **Saved state?** Optional artifacts.
- **Learn first:** Context only — never auto-trades.

### Tickets (`/tickets`)
- **Does:** Builds a risk-bound ticket from PASS risk; preview for mock.
- **Skill:** trader-broker (ticket layer).
- **Inputs:** Clock pin (hist), symbol, preview/approve controls, typed `yes` + acks for hist.
- **Outputs:** Ticket JSON; mock eligibility; fingerprint.
- **Saved state?** **Yes** — ticket ledgers under `trader/state/` (live vs `historical_simulation/`).
- **Learn first:** Approval is deliberate. Hist approval never unlocks normal current-day mock.

### Broker (`/broker`)
- **Does:** Mock account, orders, positions, SIMULATED fills; shows submit remains disabled.
- **Skill:** app BrokerAdapter (mock).
- **Inputs:** Historical simulation toggle; order actions; refresh.
- **Outputs:** Cash, buying power, fills, OCO brackets.
- **Saved state?** **Yes** — `mock_broker.json` or `mock_broker_historical.json`.
- **Learn first:** Toggle carefully; wait for refresh so labels match the ledger. Real submit is blocked (403).

### Journal (`/journal`)
- **Does:** Human-readable trade journal from mock ledger fills.
- **Skill:** none (reads mock state).
- **Inputs:** Historical simulation checkbox.
- **Outputs:** Fills, qty, prices, fingerprints.
- **Saved state?** Read-only view of broker ledger.
- **Learn first:** Empty live journal ≠ no hist trade — check the hist box.

### Settings (`/settings`)
- **Does:** Local prefs / paper mode reminders.
- **Skill:** none.
- **Inputs:** Local settings controls.
- **Outputs:** Config display.
- **Saved state?** Local only; does not enable live brokerage.
- **Learn first:** Paper / local workstation banners mean no real money execution from this app.

---

## Classic learning path (offline TSLA Oct 19)

1. **Scanner** — open offline fixture; see TSLA in context.  
2. **Charts** — offline TSLA; Load; confirm entry **364.18**, stop **358.32**, target **370.04**.  
3. **Analyze / Plan / Risk** — understand qty **8**, max loss **46.88**, fp **c38dc9bf3e621b26**.  
4. **Time Machine** — explore sims; keep Monte Carlo separate from the recorded day.  
5. **Tickets** — pin NY clock, preview hist ticket.  
6. **Broker (historical)** — SIMULATED fill only on hist ledger (or a disposable copy when practicing accounting).  
7. **Journal (historical)** — confirm fill qty and cash story.

**Classroom expected numbers (fixture):**

| Field | Value |
| --- | --- |
| Entry | 364.18 |
| Stop | 358.32 |
| Take-profit | 370.04 |
| Quantity | 8 |
| Planned risk | 46.88 |
| Fingerprint | c38dc9bf3e621b26 |
| Cash after buy (from 100k) | 97,086.56 |

---

## Buttons that change saved state (handle with care)

| Action | What changes |
| --- | --- |
| Write artifacts / run size-risk pipeline | Files under `trader/artifacts/` |
| Ticket approve (typed yes + acks) | Ticket ledger |
| Mock order submit / fill / cancel | Mock broker JSON |
| Hist vs live ledger toggle | **Which file** you read/write — not a merge |
| Scanner/TM jobs with write | Job outputs |

View-only: Charts Load, Overview Refresh, most labeling toggles that only change the request path.

---

## What you should learn before using it seriously

1. Difference between **fixture history**, **live quotes**, **Monte Carlo**, and **mock fills**.  
2. That **risk PASS + fingerprint** is the gate for tickets.  
3. That **historical simulation** is a classroom ledger, separate from normal mock.  
4. That **real broker submission is disabled** — do not treat mock fills as brokerage truth.  
5. How to read **as-of** and **source** labels on every panel.  
6. Cash math: shares × price leaves your buying power; OCO children share the parent qty story.

---

## Safety reminders

- Do not treat research panels (News / Analyst / Congress) as automatic trade engines.  
- Do not expect hist approvals to authorize current-day mock.  
- Do not overwrite a working hist ledger while experimenting — copy the workspace or use disposable roots for destructive drills.  
- Do not push secrets or live keys into this local paper setup.

---

## Where to go next

- Full independent audit: `TRADEROS_QA_REPORT.md`  
- Operator guide: `TRADEROS_USER_GUIDE.md`  
- Contracts: `TOOL_CONTRACTS.md`  
- Plan / phase status: `TRADEROS_PLAN.md`
