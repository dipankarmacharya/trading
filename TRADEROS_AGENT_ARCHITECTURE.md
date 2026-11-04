# TraderOS AI — Conversational Agent Architecture (Phase 6.0)

**Phase:** 6.0 Architecture & research only — **do not implement** agent runtime in this phase.  
**Companion docs:** [`TRADEROS_AGENT_TOOL_MATRIX.md`](./TRADEROS_AGENT_TOOL_MATRIX.md), [`TRADEROS_AGENT_ACCURACY_CONTRACT.md`](./TRADEROS_AGENT_ACCURACY_CONTRACT.md), [`TRADEROS_AGENT_PHASE_PLAN.md`](./TRADEROS_AGENT_PHASE_PLAN.md)  
**Product principle:** Paper research terminal wrapping pinned day-trader-skill `@ 3d0f4ef`. Agent **orchestrates** existing tools; it does **not** invent strategies, indicators, or brokerage submits.

---

## 1. Problem statement

Beginners cannot comfortably navigate Scanner → Analyze → TM → Tickets. They ask natural questions:

- “What looks openable today?”
- “Is NVDA good to open on paper?”
- “Why did risk BLOCK?”
- “What did the scanner find offline?”

The agent must answer using **actual tool outputs** (see Accuracy Contract), with citations to evidence records—not vibes or predicted alpha.

---

## 2. High-level architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Conversational UI  (/agent or /ask)  — Phase 6.3           │
│  bound symbol · offline/live mode · evidence drawer         │
└────────────────────────────┬────────────────────────────────┘
                             │ HTTPS localhost
┌────────────────────────────▼────────────────────────────────┐
│  Agent API  (NEW in 6.1+)  apps/api/app/agent/              │
│  POST /api/agent/session · /message · /cancel               │
│  ┌──────────────┐  ┌─────────────────┐  ┌────────────────┐ │
│  │ SessionCtx   │  │ Orchestrator    │  │ AnswerVerifier │ │
│  │ symbol/mode  │→ │ plan→tool calls │→ │ nums↔evidence  │ │
│  └──────────────┘  └────────┬────────┘  └────────────────┘ │
│                             │ allowlisted registry           │
│  ┌──────────────────────────▼─────────────────────────────┐ │
│  │ ToolRegistry → existing FastAPI services / JobQueue    │ │
│  │ (NO direct subprocess from LLM; NO shell)              │ │
│  └──────────────────────────┬─────────────────────────────┘ │
└─────────────────────────────┼───────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
  ToolRunner+Lock      Charts/Health/History   Mock/Tickets (gated)
  engine CLIs via        app-owned R          S tools default OFF
  existing /api/*
```

**Critical rule:** The LLM (if any) may **select** registry tools and **narrate** structured results. It must not invent OHLCV, entry status, PASS/BLOCK, or cash figures. Numerical claims must pass AnswerVerifier against EvidenceBag.

---

## 3. Components (design only)

### 3.1 Session context (`AgentSession`)

| Field | Purpose |
| --- | --- |
| `session_id` | Conversation identity |
| `bound_symbol` | Single active symbol; cleared/changed explicitly |
| `mode` | `offline_fixture` \| `live_research` |
| `clock_now` | Optional pinned `--now` (classroom) |
| `evidence_ids[]` | Append-only bag for this session |
| `pending_job_ids[]` | Scanner/TM jobs |
| `policy` | Tool allowlist snapshot (no S/X by default) |

**Anti-contamination:** Before running symbol-scoped tools, session must assert `bound_symbol` matches request; refuse to reuse prior symbol’s `entry.json`/`plan.json` summaries for a new ticker without re-fetch. Prefer API responses scoped by `?symbol=` / body symbol over stale global files when both exist.

### 3.2 Tool registry

- One JSON Schema per tool ID (see Tool Matrix §5).  
- Implementation = thin client to **existing** routes in `apps/api/app/main.py`.  
- Side-effect class enforced in registry metadata (`R`/`W`/`S`/`X`).  
- Timeouts + job polling for scanner/TM.  
- Path arguments must pass existing `safe_resolve_path` / symbol normalizers (`apps/api/app/security.py`).

### 3.3 Orchestrator

Deterministic **playbooks** for common intents (preferred over free-form tool spam):

| Intent | Playbook sketch |
| --- | --- |
| `desk_brief` | watchlist or scan → top-N symbols → per-symbol entry→exit→size→risk→TM(latest or run) → compose brief |
| `symbol_deep_dive` | bind symbol → news∥analyst → entry→exit→size→risk→TM→charts meta → verdict |
| `explain_block` | risk_check + orders/plan get → quote BLOCK reasons from tool JSON only |
| `scanner_status` | watchlist_get / job_get / history_scans |
| `diagnostics` | health_get, workspace_get, tools list, last job error envelopes |

LLM may map NL → playbook ID + params; playbook executes fixed DAG with branches on tool errors.

### 3.4 Evidence bag + AnswerVerifier

See [`TRADEROS_AGENT_ACCURACY_CONTRACT.md`](./TRADEROS_AGENT_ACCURACY_CONTRACT.md). Every user-visible number must cite `evidence_id` + JSON pointer into tool payload.

### 3.5 Conversation UI (Phase 6.3 design)

- Route suggestion: `apps/web/src/app/agent/page.tsx` (or `/ask`).  
- Layout: chat transcript + **Evidence drawer** + mode toggle + bound-symbol chip.  
- Quick prompts: “Offline classroom brief”, “Deep dive TSLA”, “Why blocked?”  
- Deep links: “Open in Analyze / Charts / Tickets” using existing routes.  
- Does **not** replace workbenches; it fronts them.

---

## 4. Model integration options (Mac local app)

**Assumption:** Cursor subscription does **not** cover a custom TraderOS agent’s inference API.

| Option | Pros | Cons | Fit |
| --- | --- | --- | --- |
| **A. Hosted API (OpenAI / Anthropic / Google)** | Best NL routing; easy tool-calling | API key + usage cost; data leaves machine unless zero-retention offered | Good for Phase 6.2 if user opts in via `.env` |
| **B. Local OpenAI-compatible (Ollama / llama.cpp / MLX)** | Privacy; offline | Weaker tool-calling; needs Apple Silicon RAM (16GB+ practical); ops burden | Good default for privacy-sensitive paper desk |
| **C. Hybrid** | Local for draft; hosted for hard routing | Complexity | Optional later |
| **D. No-LLM playbook router** | Zero model cost; deterministic | Brittle NL (“regex intents”) | Excellent for 6.1 MVP + eval harness |

**Recommendation for TraderOS**

1. **Phase 6.1:** No paid model required — **deterministic playbook router** + optional keyword intents.  
2. **Phase 6.2:** Pluggable `AgentLLM` interface; default **local** if available, else **hosted key in gitignored `.env`**, else playbook-only fallback.  
3. Never embed keys in the web bundle; all model calls from **API process** only.  
4. Cost structure (hosted): expect cents per desk brief if tool results are summarized in-context; cap max tokens; do not send full candle arrays to the model—send **evidence digests** only.

**Hardware (local):** Apple Silicon with ≥16GB unified memory recommended for 7–14B instruct models; 8GB may run smaller models with degraded tool JSON discipline.

---

## 5. Security & policy envelope

| Policy | Rule |
| --- | --- |
| Bind | `127.0.0.1` only (existing API) |
| Engine | Immutable `engine/day-trader-skill/` |
| Broker | `POST /api/broker/submit` remains 403; agent must not wrap it |
| Mock submit / ticket approve | Registry **disabled** until explicit later product phase |
| Shell / arbitrary Python | Forbidden |
| Secrets | `SEC_USER_AGENT`, Alpaca keys stay server-side (existing) |
| CORS | Existing localhost web origin |

---

## 6. Data flow for “Is it good to open?”

1. Bind symbol + mode.  
2. Run playbook `symbol_deep_dive` (or reuse fresh evidence if fingerprints match).  
3. Derive **verdict enum** from tools only:

| Verdict | Rule (illustrative, engine-faithful) |
| --- | --- |
| `OPENABLE_PAPER` | entry triggered (or waiting disclosed) **and** risk PASS **and** plan+size present |
| `WAIT` | entry waiting / not triggered; or missing prerequisites |
| `DO_NOT_OPEN` | risk BLOCK; or tool hard failure; or explicit decline state |
| `INCOMPLETE` | jobs pending / PARTIAL scan / missing UA offline-only |

4. Compose answer: verdict + bullet citations + unconfirmed list + deep links.  
5. AnswerVerifier rejects any numeric not in evidence.

---

## 7. Branching strategy (Git)

- **Do not** rewrite Phase 5.5 baseline commit `608f249`.  
- Create feature branch from that baseline (or from current mainline after user commits picker work separately), e.g. `feature/phase-6-agent`.  
- Phase 6.0 = **docs only** on that branch.  
- No push required for 6.0.  
- Do not alter `trader/state/historical_simulation/*` ledgers in agent work.

---

## 8. Non-goals (Phase 6)

- Deep reinforcement learning / learned order policies  
- TradingView scraping  
- Indicator voting  
- Continuous alert daemon  
- Real or Alpaca order submission  
- Mutating engine algorithms  

---

## 9. Mapping to later phases

| Phase | Delivers |
| --- | --- |
| 6.0 | These docs + audit (this document) |
| 6.1 | Registry + sessions + playbooks **without** paid LLM |
| 6.2 | Pluggable model orchestration |
| 6.3 | Conversational GUI |
| 6.4 | Accuracy / security eval suite |
| 6.5 | E2E beginner onboarding + golden offline brief |

Details and acceptance criteria: [`TRADEROS_AGENT_PHASE_PLAN.md`](./TRADEROS_AGENT_PHASE_PLAN.md).
