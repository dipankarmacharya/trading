# TraderOS AI — QA Report (Phase 5.5 repair)

**Repair date:** 2026-11-03  
**Prior audit score:** 8.4/10 (Phase 5.4 independent audit)  
**This phase:** Fix confirmed findings only — no new strategies, no engine edits, no hist ledger mutation, no GitHub push.

**User historical ledger SHA-256 (unchanged):**  
`8c3c455d47f6e96ceee4b64ba253b8c08b67550e6dfc2522a9c56a04d167ee64`

Evidence: `.qa-evidence/phase55/`

---

## Finding status

| # | Finding | Status | Evidence |
| --- | --- | --- | --- |
| P1 | Broker hist/live mode race | **FIXED** | Generation + AbortSignal; clear-on-toggle; 20 browser rapid toggles → 0 contaminations; helper `check-broker-ledger-race.mjs` (24 toggles + out-of-order + fail) PASS |
| P2 | Tickets Phase 5.1 stale copy | **FIXED** | Badge Phase 5.5; subtitle + beginner guide + `explainTicketIndependence()` updated; still states real submit disabled |
| P3 | Next.js “1 Issue” overlay | **NOT REPRODUCIBLE as app defect** | Overlay stack shows only missing `data-cursor-ref` attrs injected by Cursor browser automation; production `next build` clean; no `suppressHydrationWarning` applied |
| P4 | Charts `/charts/TSLA` no auto-load | **FIXED** | Auto-load on mount/URL symbol; loading state until fetch; abort/stale guard; screenshot `charts-autoload.png` with offline levels |
| P5a | Journal mode persistence / stale rows | **FIXED** | `sessionStorage` for tab session; clear + loading on toggle; source path label; screenshot `journal-historical.png` |
| P5b | `offline=1` chart error | **FIXED** | API returns 400 prerequisite with fixture-path guidance; no `/Users/` leak; unittest added |

---

## Root causes

### P1 — Broker race
`BrokerWorkbench.refresh` fired on every `historical` change without generation/abort. Labels updated from React state immediately while in-flight account/orders responses from the prior mode could still `setState`, briefly showing live `$100,000` under **HISTORICAL** headings.

**Fix:** `createLedgerSession()` + `ledgerResponseMatchesMode()`; abort prior fetch; clear account/orders/positions/preview immediately; show loading until aligned response for the selected mode.

### P2 — Tickets copy
Static strings still described Phase 5.1 / “Alpaca is Phase 5.2+” after mock SIMULATED execution shipped.

### P3 — Hydration badge
Next.js overlay diff listed only `- data-cursor-ref="eN"` on Sidebar/`nav` nodes. That attribute is injected by Cursor IDE browser tooling for snapshots — not present in application SSR HTML. Genuine app hydration work from Phase 5.4 (mount-gated nav, client clock placeholders) remains. **No app code change.**

### P4 — Charts auto-load
Workbench already had a `load` effect, but empty “Bind a symbol” flashed while `loading` started false; URL/`initialSymbol` sync and abort/stale protection were incomplete. Fixed initial `loading`, symbol prop sync, generation abort, and empty-state copy.

### P5 — Journal + offline flag
Journal had the same class of race (no clear/abort) and no session persistence. Chart API treated `offline=1` as a filesystem path → cryptic `no offline chart file 1`.

---

## Files modified

- `apps/web/src/lib/broker/ledgerSession.ts` (new)
- `apps/web/src/components/broker/BrokerWorkbench.tsx`
- `apps/web/src/components/journal/JournalWorkbench.tsx`
- `apps/web/src/components/charts/ChartWorkbench.tsx`
- `apps/web/src/components/tickets/TicketsWorkbench.tsx`
- `apps/web/src/lib/tickets/helpers.ts`
- `apps/web/src/lib/nav.ts`
- `apps/web/src/lib/config.ts` (`APP_PHASE` → 5.5)
- `apps/web/scripts/check-broker-ledger-race.mjs` (new)
- `apps/web/package.json` (`test:helpers`)
- `apps/api/app/charts.py`
- `apps/api/tests/test_charts.py`
- `TRADEROS_PLAN.md`, `TRADEROS_USER_GUIDE.md`, `apps/api/README.md`, `apps/web/README.md`, this report

**Not modified:** `engine/day-trader-skill/**`, user `mock_broker_historical.json`, real broker submit path.

---

## Regression results (Phase 5.5)

| Suite | Result |
| --- | --- |
| API `unittest discover` | **181 OK**, 0 fail, **1 skipped** |
| Engine unittest | **315 OK** |
| Engine content tree | **85** files · `919a9cf3…` **match** |
| `npm run typecheck` | **PASS** |
| `npm run lint` | **PASS** |
| `npm run test:helpers` | **PASS** (includes ledger-race 24 toggles) |
| `npm run build` | **PASS** |
| Browser: 20 rapid broker mode toggles | **0 cross-ledger contaminations** |
| `POST /api/broker/submit` | **403** |
| User hist ledger SHA | **unchanged** |

Logs: `.qa-evidence/phase55/*.txt`  
Screenshots: `.qa-evidence/phase55/charts-autoload.png`, `journal-historical.png`

---

## Remaining limitations

- Next.js DevTools “1 Issue” may still appear **inside Cursor’s automated browser** because of `data-cursor-ref` injection; verify in a normal browser without that tooling if needed.
- Journal mode persistence is **sessionStorage** (tab-scoped), not permanent preference.
- Real brokerage submit remains intentionally disabled.
- No Alpaca paper submit phase started.

---

## Readiness

Ready for **beginner onboarding and regular local mock use** (paper research + SIMULATED mock). Not ready for public internet exposure or live brokerage.

Prior audit 8.4 → repairs address the HIGH GUI race and MEDIUM/LOW polish items; engine/security posture unchanged and still green.
