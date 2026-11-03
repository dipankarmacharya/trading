# Paper broker configuration (Phase 5.2)

TraderOS separates **original Day Trader Skill ticket/risk** behavior from the new
**BrokerAdapter** application layer.

| Concern | Owner |
| --- | --- |
| Ticket plain English, READY, typed yes, fingerprints | Original `trader-broker/ticket.py` via `/api/tickets` |
| Risk PASS / BLOCK for today’s orders | Original `trader-risk/check.py` via `/api/risk/check` |
| Account cash / buying power / open orders / positions | **New** `apps/api/app/broker/*` BrokerAdapter |
| Order eligibility preview (combine ticket + risk + BP) | **New** `POST /api/broker/preview` |
| Actually placing an order at a real brokerage | **Disabled** — `/api/broker/submit` always 403 |
| SIMULATED mock submit (app ledger only) | Phase 5.3 `POST /api/broker/mock/submit` |
| Ledger-scoped cash / BP for GUI | Phase 5.3.1 `GET /api/broker/mock/account?historical_simulation=` |

## Providers

Set `TRADEROS_BROKER_PROVIDER`:

| Value | Behavior |
| --- | --- |
| `mock` (default) | Deterministic in-process paper account. No network. |
| `alpaca_paper` | Official Alpaca **paper** Trading API reads only. |
| `none` | Disconnected — explicit unconfigured mode. |

## Alpaca paper (optional)

1. Create **paper** API keys in the Alpaca dashboard (not live keys).
2. Put secrets in a **gitignored** `.env` (repo root or `apps/api/.env`):

```bash
TRADEROS_BROKER_PROVIDER=alpaca_paper
TRADEROS_ALLOW_BROKER_HTTP=true
TRADEROS_ALLOW_BROKER_SUBMIT=false
ALPACA_API_KEY_ID=...
ALPACA_API_SECRET_KEY=...
# Optional; must be paper host (default):
ALPACA_BASE_URL=https://paper-api.alpaca.markets
```

3. Restart the API. `GET /api/broker/status` should show `provider=alpaca_paper` and
   `connection=connected` when credentials work.

**Fail-closed rules**

- `https://api.alpaca.markets` (live) is rejected.
- Missing credentials → disconnected / 503 — never silent fallback to another provider’s balances.
- `TRADEROS_ALLOW_BROKER_SUBMIT` must stay `false` in Phase 5.2.
- Secrets are never returned to the frontend and are redacted in logs/history.

## Mock knobs

```bash
TRADEROS_BROKER_PROVIDER=mock
TRADEROS_MOCK_BROKER_CASH=100000
TRADEROS_MOCK_BROKER_BUYING_POWER=100000
```

## Phase 5.3 — Mock SIMULATED execution

Mock provider only (`TRADEROS_BROKER_PROVIDER=mock`):

| Route | Purpose |
| --- | --- |
| `POST /api/broker/mock/preview` | Eligibility + confirmation token |
| `POST /api/broker/mock/submit` | Confirm token + `acknowledge_mock_execution` |
| `POST /api/broker/mock/orders/{id}/cancel` | Cancel open SIMULATED order / OCO siblings |
| `POST /api/broker/mock/orders/{id}/simulate-fill` | Advance fill (children / partials) |
| `GET /api/broker/mock/orders\|fills\|positions\|journal\|reconcile` | Ledger reads |

Ledgers (app-owned, not engine):

- Live mock: `trader/state/mock_broker.json` (**SIMULATED**)
- Historical: `trader/state/mock_broker_historical.json` (**HISTORICAL SIMULATION**)

**Bracket support:** parent market fill arms OCO stop + take-profit. Filling one child cancels the other; partial exits sync sibling qty.

**Account GUI:** `/broker` must call `GET /api/broker/mock/account` with the same `historical_simulation` flag as orders/positions — not generic `/api/broker/account` (factory live ledger).

**Still forbidden**

- `POST /api/broker/submit` / generic cancel (403)
- Alpaca HTTP POST/PATCH/DELETE
- Auto-submit from scanner / risk / ticket yes
- Historical ticket approval authorizing current-day mock submit
- Treating historical fixture as current-day live mock without HISTORICAL SIMULATION mode
