# TraderOS AI — Verified Tool Contracts

**Source:** `engine/day-trader-skill/` pinned at `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd`  
**Verified:** 2026-11-02 against each script’s `argparse` + docstring exit-code rules  
**Rule:** Do not assume flags are shared across tools. Only flags listed here exist.

Working directory for all tools must be the **repo root** (or any parent that contains a `trader/` folder), because default paths are relative (`trader/plan.json`, etc.).

Machine-readable mode: use `--json` **only where listed**. Prefer capturing **exit code + stdout + stderr + touched files**.

---

## Flag cheat-sheet (cross-tool)

| Flag | Tools that actually support it |
| --- | --- |
| `--json` | scanner, news, entry (`check`/`watchlist` only), exit, timemachine, budget, risk, broker (`show` only), alerts (`clock`/`quote`/`check`), analyst, pelosi (`index`/`new`/`fetch`/`parse`) |
| `--write` | entry (`check`), exit (`plan`), timemachine (`run`), budget, alerts (`quote`) — **not** risk/scanner/news |
| `--no-write` | scanner, risk, alerts (`check`) |
| `--offline` | scanner, news, entry, exit (ATR only), timemachine, alerts, analyst, pelosi — **not** budget, risk, broker |
| `--now` | scanner (`daily`/`orb`), news, entry, exit, timemachine, budget, risk, broker, alerts — **not** analyst, pelosi (pelosi uses `--today` on `new`) |
| `--dry-run` | news, pelosi (`new`) only |
| `--config` | scanner (`orb`), news, entry, exit, budget, risk, broker, alerts (`add`) |

---

## Shared workspace files

| Path | Typical writer | Typical readers |
| --- | --- | --- |
| `trader/universe.txt` | scanner `universe` | scanner `daily`/`orb` |
| `trader/watchlist.json` | scanner `daily`/`orb` | news, entry `watchlist` |
| `trader/entry.json` | entry `check --write` / `watch` | exit |
| `trader/plan.json` | exit `plan --write` | timemachine, budget, alerts, broker flatten, news |
| `trader/timemachine.json` | timemachine `run --write` | UI / chart |
| `trader/orders.json` | budget `--write`, broker `flatten` | risk, broker |
| `trader/config.json` | user / app | most tools |
| `trader/prices.json` | alerts `quote --write` / `check` | budget, risk |
| `trader/portfolio.json` | broker `fill` / `result` | news, budget, risk, alerts, pelosi |
| `trader/alerts.json` | alerts `add` | alerts `check`/`list` |
| `trader/metrics.json` | analyst `--metrics` | notes |
| `trader/state/news.json` | news (unless `--dry-run`) | news |
| `trader/state/risk.json` | risk (unless `--no-write`) | broker |
| `trader/state/broker.json` | broker | risk, broker |
| `trader/state/alerts.json` | alerts | alerts |
| `trader/state/pelosi.json` | pelosi `new` (unless `--dry-run`) | pelosi |
| `trader/state/ptr-pdfs/` | pelosi `fetch`/`new --read` | local PDF cache |

---

## 1. trader-scanner — `trader-scanner/scan.py`

**Subcommands:** `universe` | `daily` | `orb`

### `universe`
- **Args:** `--out` (default `trader/universe.txt`), `--offline DIR`, `--no-write`, `--pause`, `--json`
- **Writes:** `universe.txt` unless `--no-write`
- **Exit:** `0` if symbols kept; `1` if none / error
- **No** `--now`, `--write`, `--dry-run`

### `daily` / `orb` (shared)
- **Args:** `--symbols` XOR `--watchlist`; `--universe`; `--limit`; `--min-price`; `--min-volume`; `--offline PATH`; `--now`; `--out` (default `trader/watchlist.json`); `--no-write`; `--pause`; `--show`; `--quiet`; `--json`
- **ORB-only:** `--or-minutes` (15), `--max-confirm` (200; `0`=all), `--at HH:MM`, `--until HH:MM`, `--config`
- **Writes:** `watchlist.json` unless `--no-write` (skipped on window errors)
- **Exit:** `0` if hits; `1` if no hits / cannot run (stderr: `scan.py: ...`)
- **Stdout:** human report or JSON; may say **PARTIAL** when stage-2 capped

---

## 2. trader-news — `trader-news/news.py`

**No subcommands.** Flat CLI.

- **Args:** `--tickers *`; `--portfolio`; `--watchlist`; `--plan`; `--state`; `--hours` (48); `--all`; `--forms` (`8-K`); `--no-sec`; `--no-moves`; `--move-pct`; `--user-agent`; `--config`; `--offline DIR`; `--now`; `--dry-run`; `--json`
- **Writes:** `trader/state/news.json` unless `--dry-run` (seen fingerprints + CIK cache, 30-day prune). Does **not** write headline payloads.
- **Exit:** `0` if any **new** item shown; `1` if nothing new (empty window or all already seen — **not** a hard failure); `2` if no tickers
- **No** `--write`, `--no-write`
- SEC skipped (with note) if no user-agent and not offline
- **JSON stdout (`--json`):** `{ checked, moves[], items[], notes[] }`
  - Item: `id`, `source` (Yahoo Finance / SEC EDGAR), `kind` (headline|filing), `ticker`, `title`, `summary`, `link`, `time`, `touches[]`, `tags[]`, `new`; filings may add `form`, `items`, `important`
  - Move: `ticker`, `price`, `prev_close`, `pct`, `time`, `moving`
  - Tags are keyword classifications on titles/summaries (earnings, analyst, legal, deal, capital, people, risk, halt, regulatory, macro) — **not** sentiment scores
- **TraderOS wrap (Phase 4.1 / 4.1.1):** `POST /api/news/check` (alias `POST /api/news/research`) runs `news.py --json`; persists shaped snapshot to `trader/news_latest.json` when `persist=true`. `GET /api/news/latest` reads that snapshot (symbol-guarded, stale after 6h). API separates `retrieved_at` from engine `checked_at` / item `published_at`.
- **Attribution (4.1.1):** Engine `ticker` is the **feed request** symbol (`parse_rss` / SEC Atom query), not a verified subject company. Yahoo RSS item XML has only title/link/guid/pubDate/description — no issuer field — and routinely mixes competitor/macro stories onto a ticker feed. TraderOS **preserves** every engine item/tag/touch and adds `feed_ticker` + `attribution` (`subject_verified` only for SEC EDGAR company Atom filings). UI labels Yahoo items “Returned by SYM feed”.

---

## 3. trader-entry — `trader-entry/entry.py`

**Subcommands:** `check` | `watch` | `watchlist`

### Common
`--setup orb|level`; `--or-minutes`; `--interval 5m|1m`; `--level`; `--min-volume-x`; `--side` (v2 buy only); `--now`; `--offline PATH`; `--config`

### `check SYMBOL`
- **Extra:** `--write [PATH]` (default `trader/entry.json`), `--json`
- **Writes:** only with `--write`
- **Exit:** `0` if status `triggered`; else `1`

### `watch SYMBOL`
- **Extra:** `--every` (30), `--until HH:MM`, `--out` (default `trader/entry.json`)
- **No `--json`**
- **Writes:** `entry.json` on trigger via `--out`
- **Exit:** `0` on trigger; `1` on expiry/until/error
- **Long-running:** polls until trigger/expiry — must run as a managed job

### `watchlist`
- **Extra:** `--watchlist`, `--json`
- **Exit:** `0` if ≥1 symbol triggered; else `1`
- Does not write `entry.json` by itself

---

## 4. trader-exit — `trader-exit/exit.py`

**Subcommands:** `plan` | `show`

### `plan`
- **Args:** `--from PATH`; `--symbol`; `--entry`; `--or-high`; `--or-low`; `--or-minutes`; `--setup orb|level`; `--date`; `--time`; `--entry-bar`; `--interval`; `--side`; `--stop`; `--target`; `--flat-by`; `--config`; `--offline PATH` (ATR); `--now`; `--write [PATH]` (default `trader/plan.json`); `--json`
- **Writes:** only with `--write`
- **Exit:** `0` plan produced; `1` refused/error

### `show`
- **Args:** `--plan`, `--now`, `--json`
- **Exit:** `0` if plan exists; `1` otherwise
- **No** `--write`, `--offline`, `--dry-run`

---

## 5. trader-timemachine — `trader-timemachine/timemachine.py`

**Subcommands:** `run` | `chart`

### `run`
- **Args:** `--plan`; plan flags (`--symbol`, `--side`, `--date`, `--entry`, `--stop`, `--target`, `--entry-time`, `--setup`, `--or-minutes`, `--stop-rule`); `--replays` (10000); `--seed` (19); `--window` (2); `--until`; `--offline FILE`; `--now`; `--json`; `--write [PATH]` (default `trader/timemachine.json`)
- **Writes:** only with `--write` → `{plan, mc, history, ...}`
- **Exit:** `0` success; `1` refuse/error
- **CPU-heavy / long-running** at default 10k replays — job + lock required
- UI must keep **`mc`** and **`history`** separate

**TraderOS wrap (Phase 3.2):** `POST /api/timemachine/run` queues `timemachine.py run` via ToolRunner (one active TM job). `GET /api/timemachine/latest` reads `trader/timemachine.json` with optional `?symbol=` mismatch guard. Do not pass `--symbol` without full inline levels when `--plan` is used.

### `chart`
- **Args:** `--from [PATH]`, plus same offline/now/plan flags as needed; **no `--write`**
- ASCII fan chart to stdout

---

## 6. trader-budget — `trader-budget/size.py`

**No subcommands.** Plan mode (default) or weights mode.

- **Args:** `--plan`; `--config`; `--budget`; `--limit [PRICE]`; `--prices`; `--portfolio`; `--now`; `--write [PATH]` (default `trader/orders.json`); `--json`
- **Weights-only:** `--weights`; `--targets`; `--top`; `--whole-shares`; `--cents`
- **No** `--offline`, `--no-write`, `--dry-run`
- **Writes:** only with `--write`
- **Exit:** `0` if order sized (or weights run OK); `1` on refusal/error
- Day-trade path writes **one** Alpaca-shaped bracket; `why`/`plan` are notes, not broker fields

---

## 7. trader-risk — `trader-risk/check.py`

**No subcommands. No network.**

- **Args:** `--orders`; `--config`; `--portfolio`; `--prices`; `--state` (broker log); `--now`; `--today`; `--out` (default `trader/state/risk.json`); `--no-write`; `--json`
- **No** `--write`, `--offline`, `--dry-run`
- **Writes:** verdicts to `--out` unless `--no-write`
- **Exit:** `0` all PASS; `1` any BLOCK / error
- Fingerprints orders for broker READY matching

---

## 8. trader-broker — `trader-broker/ticket.py`

**Never talks to a broker.** Subcommands: `show` | `approve` | `decline` | `result` | `fill` | `flatten` | `log`

| Cmd | Key args | `--json`? | Writes | Exit |
| --- | --- | --- | --- | --- |
| `show` | `--orders`, `--risk`, `--state`, `--config`, `--index`, `--now`, `--today` | yes | none | `0` if any READY; else `1` |
| `approve` | `--index` required, `--reply` required | no | `state/broker.json` | `0` / `1` |
| `decline` | `--index` required | no | broker state | `0` / `1` |
| `result` | `--status placed\|denied\|failed`; optional fill fields | no | broker state; portfolio on fill | `0` / `1` |
| `fill` | `--symbol --side --qty --price` | no | `portfolio.json`, broker state | `0` / `1` |
| `flatten` | `--symbol`, optional `--qty` | no | **replaces** `orders.json` | `0` / `1` |
| `log` | `--all`, clock flags | no | none | `0` / `1` |

**No** `--write`, `--offline`, `--dry-run`, `--no-write`.

Approval must be an explicit yes for **one** order; batch yes is refused by the tool.

### TraderOS wrap (Phase 5.1)

| HTTP | Maps to |
| --- | --- |
| `GET /api/tickets` / `POST /api/tickets/preview` | `show --json` |
| `POST /api/tickets/approve` | `approve --index --reply` (`confirm=true` required) |
| `POST /api/tickets/decline` / `cancel` | `decline` (no live cancel_order) |
| `POST /api/tickets/flatten` | `flatten` (replaces `orders.json`; dual confirm) |
| `POST /api/tickets/result` / `fill` | ledger only (`acknowledge_no_broker`) |
| `GET /api/tickets/log` | `log` |
| `GET /api/tickets/history` | app confirmation history |

**No** order submission from ticket.py. Staging = budget `orders.json` (ticket.py has no `stage`).

### TraderOS BrokerAdapter (Phase 5.2) — application layer, not original engine

Original `ticket.py` **never** talks to a broker. Phase 5.2 adds `apps/api/app/broker/`:

| HTTP | Behavior |
| --- | --- |
| `GET /api/broker/status` | Provider / connection / paper flags |
| `GET /api/broker/account` | Cash / buying power (adapter-reported only) |
| `GET /api/broker/orders` · `/{id}` | Open/closed orders from adapter |
| `GET /api/broker/positions` | Positions from adapter |
| `GET /api/broker/app-orders` | Durable TraderOS lifecycle rows (`broker_adapter.json`) |
| `POST /api/broker/preview` | Ticket + real-day risk + provider validation (no POST to broker) |
| `POST /api/broker/submit` · `/cancel` | **403** — real/generic providers (still disabled) |
| `POST /api/broker/mock/preview` · `/submit` | SIMULATED mock execution (Phase 5.3; mock provider only) |
| `POST /api/broker/mock/orders/{id}/cancel` · `/simulate-fill` | Mock cancel / advance fill |
| `GET /api/broker/mock/orders\|fills\|positions\|journal\|reconcile` | Mock ledger reads |

Config: see [`docs/BROKER_CONFIG.md`](./docs/BROKER_CONFIG.md). Live Alpaca host rejected. Secrets server-side only.

---

## 9. trader-alerts — `trader-alerts/alerts.py`

**Subcommands:** `clock` | `quote` | `check` | `add` | `list` | `reset`

| Cmd | Notable flags | Writes | Exit |
| --- | --- | --- | --- |
| `clock` | `--now`, `--json` | none | `0` open; `1` closed |
| `quote` | symbols / `--holdings`; `--source yahoo\|stooq`; `--offline`; `--now`; `--json`; `--write [PATH]` | `prices.json` if `--write` | `0` if quotes; else `1` |
| `check` | `--rules`, `--state`, `--prices-out`, `--no-write`, net flags, `--json` | state + prices unless `--no-write` | `0` if something rang; else `1` |
| `add` | `--from-plan` / levels / `--at` / `--opening-bell`; `--rules` | `alerts.json` | `0` / `1` |
| `list` | `--rules`, `--state` | none | `0` if rules; `1` if empty (**no `--json`**) |
| `reset` | `id`, `--state` | state | `0` / `1` |

- **Rule types:** `above`/`target`, `below`/`stop`, `pct_move`, `time` (+ optional `before_close`), `opening_bell`. Optional `date`, `rearm`. Rings once via `trader/state/alerts.json` unless reset/rearm.
- **No delete / no continuous monitor / no external notifications** in the original tool.
- **TraderOS wrap (Phase 4.3):** `GET /api/alerts`, `POST /api/alerts`, `POST /api/alerts/from-plan`, `POST /api/alerts/check`, `POST /api/alerts/reset`, `GET /api/alerts/history`, `GET /api/alerts/check/latest`, `GET|POST /api/alerts/clock`, `POST /api/alerts/quote`. App snapshots checks to `trader/alerts_check_latest.json` + `alerts_check_history.json` (distinct from engine `rung`). Manual checks only.

---

## 10. trader-analyst — `trader-analyst/facts.py`

**No subcommands.**

- **Args:** `tickers...`; `--cik`; `--quarters` (6); `--no-filings`; `--metrics FILE`; `--user-agent`; `--config`; `--offline DIR`; `--json`
- **No** `--now`, `--write`, `--no-write`, `--dry-run`
- **Writes:** only if `--metrics FILE`
- **Exit:** `0` all succeeded; `1` partial failure with some results; `2` no results / no UA / bad args
- Requires SEC user-agent unless `--offline`
- **Supported fields (engine):** quarterly `revenue`, `gross_profit`, `operating_income`, `net_income`, `eps_diluted` (XBRL reported or Q4 derived); derived `gross_margin`, `operating_margin`, `net_margin`, `revenue_yoy`, `net_income_yoy`, `eps_yoy`; TTM revenue / net income / diluted EPS; optional filings links (10-Q/10-K + earnings 8-K EX-99); change summary strings; lag `note`. **Not provided:** analyst ratings, fair value, forecasts, buy/sell, confidence scores.
- **TraderOS wrap (Phase 4.2):** `POST /api/analyst/research` (+ convenience `GET /api/analyst/{symbol}`) runs `facts.py --json`; persists shaped snapshot to `trader/analyst_latest.json` when `persist=true`. `GET /api/analyst/latest` reads that snapshot (symbol-guarded, stale after 24h). API labels `field_origins` reported vs derived; never invents ratings or zeros for blanks.

---

## 11. trader-pelosi — `trader-pelosi/ptr.py`

**Subcommands:** `index` | `new` | `fetch` | `parse`

| Cmd | Notable flags | Writes | Exit |
| --- | --- | --- | --- |
| `index` | `--year`, `--member` (repeatable), `--type`, `--since`, `--offline FILE`, `--json`, `--limit` | none | `0` if filings; else `1` |
| `new` | same + `--state`, `--today`, `--dry-run`, `--read`, `--pdf-dir`, `--tickers`, `--portfolio` | state (unless dry-run); PDFs if `--read` | `0` if new; else `1` |
| `fetch` | `doc_id`, `--year`, `--filed`, `--pdf-dir`, `--json` | PDF under pdf-dir | `0`/`1` |
| `parse` | `text_file`, `--filed`, `--json` | none | `0`/`1` |

**No** `--now` (use `--today` on `new`). Optional system dependency: `pdftotext` (poppler).

### TraderOS wrap (Phase 4.4)

| HTTP | Maps to |
| --- | --- |
| `POST /api/congress/research` | `index --json` |
| `POST /api/congress/new` | `new --json` (+ optional `--dry-run` / `--read`) |
| `POST /api/congress/parse` | `parse TEXT --json` (allowlisted paths only) |
| `POST /api/congress/fetch` | `fetch DOC_ID --json` |
| `POST /api/congress/import-text` | App writes under `trader/state/ptr-text/` then parse |
| `GET /api/congress/latest` | `trader/congress_latest.json` |
| `GET /api/congress/history` | App run summaries only |

Amounts stay ranges; Senate EFD is not automated; disclosures are not trade signals.

---

## Integration notes for ToolRunner (Phase 1+)

1. **Invoke** `python3 <engine>/<skill>/<script.py> ...` with `cwd` = repo root.
2. **Parse** `--json` stdout when available; otherwise store plain text + exit code.
3. **Treat exit codes as domain signals**, not only failures (e.g. news `1` = nothing new; entry `1` = not triggered).
4. **Never invent flags.** If a flag is missing above, the script does not support it.
5. **Long jobs:** `entry watch`, full-universe scanner, `timemachine run` → async job queue + workspace lock (see `TRADEROS_PLAN.md`).
6. **Do not mutate** files under `engine/day-trader-skill/`.

---

## TraderOS chart adapter (Phase 3.1 — not an engine CLI)

`GET /api/charts/{symbol}` is a **read-only FastAPI adapter** (`apps/api/app/charts.py`). It fetches Yahoo Finance **v8 chart JSON** (same unofficial family as trader-entry / timemachine) or an offline fixture path. It does **not** wrap a skill script and does **not** invent candles or indicators.

| Query | Values |
| --- | --- |
| `interval` | `1m` (ranges `1d`,`5d`), `5m` / `15m` (`1d`,`5d`,`1mo`,`60d`), `1d` (`1mo`,`3mo`,`6mo`,`1y`,`2y`) |
| `range` | Must be allowed for the interval; defaults per interval |
| `offline` | Repo-relative path to Yahoo chart JSON / `.gz` or a directory containing `{SYMBOL}.json` |
| `include_incomplete` | Drop unfinished last bar by default |
| `include_overlays` | Attach OR / entry / stop / target from matching `trader/entry.json` + `trader/plan.json` only |

Overlays: **observed** = opening-range + entry trigger from entry artifact; **proposed** = stop/target from plan arithmetic. Symbol mismatch → levels omitted with a note.
