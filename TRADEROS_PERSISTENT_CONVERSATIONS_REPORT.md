# TraderOS AI — Persistent Conversations Report

**Date:** 2026-11-05  
**Phase:** 7.5 — local SQLite conversation + ResearchMemory durability  
**Provider during work:** `deterministic` · `TRADEROS_AGENT_LLM_ENABLE_HOSTED=false` · assisted=false · session arm=false  
**Constraints honored:** no paid OpenAI calls · no brokerage writes · no original engine changes · no ledger modifications · no GitHub push

---

## 1. Architecture and files changed

### Design

- **Hot path unchanged:** `try_followup` → tools/playbooks → verifier still owns answers.
- **New durability layer:** SQLite tables in existing `traderos.db` (same workspace DB as jobs/history).
- **SessionStore:** in-memory cache + hydrate-on-miss from SQLite after API restart.
- **Frontend:** `localStorage` keeps active `session_id` per mode; boot **resumes** instead of always creating a new chat.
- **Hard rule:** assisted-composition arms / remaining paid slots / API keys / arm secrets are **never** persisted and are always **false/0** after restore.

### Files

| Area | Path |
| --- | --- |
| Migration | `apps/api/app/db/migrations/002_agent_conversations.sql` |
| Persist layer | `apps/api/app/agent/conversation_persist.py` |
| Session store | `apps/api/app/agent/session.py` |
| Orchestrator | `apps/api/app/agent/orchestrator.py` (turn snapshot save; `resume_session`) |
| Routes | `apps/api/app/agent/routes.py` (list/resume/history/delete) |
| Follow-up (why selected) | `apps/api/app/agent/followups.py` |
| Web workbench | `apps/web/src/components/agent/AgentWorkbench.tsx` |
| Web session bar | `apps/web/src/components/agent/AgentSessionBar.tsx` |
| API client/types | `apps/web/src/lib/api/client.ts`, `types.ts` |
| Tests | `apps/api/tests/test_agent_persistent_conversations.py` |
| Audit (prior) | `TRADEROS_CONVERSATIONAL_ARCHITECTURE_AUDIT.md` |

**Unchanged:** `engine/day-trader-skill/**`, brokerage ledger modules, OpenAI enablement defaults.

---

## 2. Database schema and migrations

Migration **`002_agent_conversations`** (applied via existing `migrate()`):

| Table | Purpose |
| --- | --- |
| `agent_conversations` | Session meta: id, mode, clock, title, sticky playbook/status, focus JSON, schema_version |
| `agent_messages` | Ordered prose (`user`/`assistant`); optional `turn_snapshot_json` for UI cards |
| `agent_research_episodes` | Trusted ResearchMemory snapshots (report JSON, symbols, statuses, provenance) |
| `agent_evidence_items` | Evidence bag refs (structured) |

Constants (code):

- Conversation / episode **schema_version = 1**
- Max **200** messages / session, **5** episodes, **128** evidence items, **50** listed chats
- Persist retention **7 days** (revive session TTL for follow-ups; still labeled not-current)
- Redaction via existing `db.redaction` before write

---

## 3. Session lifecycle

```
New chat → POST /api/agent/session → RAM + SQLite row
Turn → handle_message → SESSION_STORE.save(+turn snapshot) → SQLite upsert
Refresh → localStorage session_id → POST …/resume → hydrate messages + ResearchMemory
API restart → RAM empty → get/resume loads SQLite → arms forced off
Mode change → per-mode localStorage; no cross-mode evidence merge
Reset → confirm → clear messages/episodes (same id) in RAM+SQLite
Delete → REMOVE conversation row (+ cascades)
```

Paid permissions after restart: **disabled** until freshly armed via server gates (not restored).

---

## 4. Frontend chat restoration

- Keys: `traderos.agent.mode`, `traderos.agent.activeSession.{mode}`
- Boot: resume stored id → else new chat (no unnecessary new chat on refresh)
- UI: **Chats** picker, **New chat**, **Reset chat** (confirm), connection label, **Saved research** / **Restored · not live** badges
- History rebuilds assistant cards from persisted turn snapshots when present
- Modes stay partitioned; switching mode resumes that mode’s last chat or creates one

---

## 5. ResearchMemory restoration

On hydrate:

1. Validate conversation schema version (unsupported → unknown session / clear recovery error).
2. Load episodes; skip corrupt JSON, bad timestamps, unsupported episode schema, past retention.
3. Revive `expires_at` for in-session follow-ups; keep original `captured_at`, `data_mode`, scanner as-of / source inside report.
4. Restore focus symbols / selected set.
5. Append recovery warning: restored evidence is **not** automatic current-market eligibility.
6. **No tool reruns** during restore; **no** OpenAI calls.

Follow-ups after restore use the same `try_followup` path (compare / missing / why selected, etc.).

---

## 6. Security limitations

| Claim | Reality |
| --- | --- |
| Session id = auth | **No.** Local single-user continuity handle only (`access_model: local_single_user`). |
| Network exposure | **Not safe** to expose this API publicly without real auth. |
| Cross-session leakage | Prevented by session_id FK scoping; modes not auto-merged. |
| Secrets in DB | Keys, arm secrets, paid slots **not stored**. |
| Restored “live” | Explicitly **not current**; live eligibility gates still apply. |
| Broker | Research-only; refuse path unchanged. |

---

## 7. Browser test evidence

Live API restarted onto this build; Next `/agent` exercised:

1. **New chat** `sess_79979fa1052a4103` (Offline classroom).
2. **Scan + analyze (≤3)** → BAC / XOM / JPM classroom research (Saved research).
3. **Compare their scanner setups** → ResearchMemory, “market_scan was not re-run”.
4. **Browser refresh** → same session id restored with full history (no new chat).
5. **What was missing for BAC?** → ResearchMemory answer after refresh.
6. **API process kill + restart** → page reload resumed same `sess_…` with scan + compare + missing turns intact; episode count in SQLite = 1; messages = 6.

UI showed **Persistent chats** badge, Chats dropdown titled from first user message, connection restore behavior.

---

## 8. Exact regression counts

| Suite | Result |
| --- | --- |
| `tests.test_agent_persistent_conversations` | **9** tests · **OK** |
| All `test_agent*.py` | **371** tests · **OK** (~298s) |
| Original Day Trader Skill `engine/.../tests` | **315** tests · **OK** (~52s) |
| Web `npm run typecheck` | **OK** |
| Web `npm run lint` | **OK** (pre-existing SymbolPicker a11y warning only) |
| Web `npm run build` | **OK** |

Paid OpenAI during these runs: **none** (deterministic + hosted=false).

---

## 9. Engine and ledger integrity

| Check | Result |
| --- | --- |
| `git diff` on `engine/day-trader-skill` + `ENGINE_SHA.txt` | **NONE** |
| `git diff` on `apps/api/app/broker` | **NONE** |
| Engine unit tests | **315 OK** |
| Brokerage ledger code / policy | Untouched; agent remains research-only |

---

## 10. Remaining product limitations

1. **Not multi-user auth** — anyone with local API access can list/resume conversations.
2. **Retention bound** — episodes older than 7 days are skipped on hydrate.
3. **Turn snapshots** may be incomplete for very old turns saved before this feature; prose still restores.
4. **Mode badge vs tool data_mode** can still differ (classroom session + latest delayed scan) — provenance is on the report, not only the mode chip.
5. **Hosted/assisted** still off by default; persistence does not enable paid inference.
6. **No cloud sync** — durability is local SQLite under the workspace `state/traderos.db`.
7. Beginner company-name → ticker mapping for “why selected” covers a small set (Tesla/Apple/…).

---

## API surface (new)

- `GET /api/agent/conversations?mode=&limit=`
- `POST /api/agent/session/{id}/resume`
- `GET /api/agent/session/{id}/history`
- `DELETE /api/agent/session/{id}`

Existing create/message/reset remain; `GET /session/{id}` now hydrates from disk when RAM is cold.

---

*End of report.*
