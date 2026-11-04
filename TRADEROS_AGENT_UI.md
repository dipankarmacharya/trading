# TraderOS Agent — Conversational GUI (Phase 6.3)

**Status:** Implemented.  
**Route:** `/agent` (sidebar: **AI Assistant**)  
**Provider:** Deterministic router by default — no paid or live local model enabled in this phase.

## What it does

Beginners ask plain-English research questions. The UI talks only to Phase 6.2 session APIs. Answers and numbers come from backend playbooks/tools; the browser never invents prices.

## Screens

| Area | Behavior |
| --- | --- |
| Session bar | Mode (offline classroom / live research), bound symbol, provider chip, reset, reconnect |
| Message list | User / assistant bubbles, status badges, historical fixture labels |
| Research card | Entry / stop / target / size / risk / fingerprint when present; missing → Unavailable |
| Technical details | Expandable tools, evidence, warnings, correlation id |
| Suggested prompts | Seven starter questions mapped to supported intents |
| Composer | Enter to send, Shift+Enter newline; disabled while a request is in flight |

## API wiring

- `GET /api/agent/provider`
- `POST /api/agent/session`
- `POST /api/agent/session/{id}/message`
- `POST /api/agent/session/{id}/reset`
- `GET /api/agent/session/{id}` (reconnect / inspect)

Types: `apps/web/src/lib/api/types.ts` (`AgentTurn`, …).  
Client: `api.agent*` in `apps/web/src/lib/api/client.ts`.

## Safety (UI)

No controls for approve, submit, simulate fill, cancel, risk-config edit, shell, or ledger reset. Backend still enforces denies.

## How to open

1. Start API + web (`./scripts/dev-start.sh`).
2. Open http://127.0.0.1:3000/agent
3. Leave mode on **Offline classroom**.
4. Click **Analyze TSLA (fixture)** or type a question.
