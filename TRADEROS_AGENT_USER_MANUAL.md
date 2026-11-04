# TraderOS AI Agent — Beginner User Manual

This guide explains how to use the **AI Research Agent** for local paper research.  
Numbers always come from TraderOS’s original trading tools — the Agent does **not** invent prices or predict profits.

**Mode used in this manual:** Deterministic router (no live AI model).  
**Default workspace:** Offline classroom with the October 19, 2026 TSLA fixture.

---

## 1. How to start TraderOS AI

1. Start the API (from the repo):
   - `cd apps/api && source .venv/bin/activate && PYTHONPATH=. TRADEROS_AGENT_LLM_PROVIDER=deterministic python -m app`
2. Start the web app:
   - `cd apps/web && npm run dev`
3. Open your browser to `http://127.0.0.1:3000`
4. Confirm the top bar shows **API ONLINE**

Keep both processes running while you use the Agent.

---

## 2. How to open the Agent

1. In the left navigation, click **AI Assistant** (or go to `http://127.0.0.1:3000/agent`).
2. You should see **AI Research Agent**, a **Mode** control, and suggested questions.
3. Mode starts as **Offline classroom** (historical fixture clock `2026-10-19 10:15`).

Use **Reset chat** for a clean conversation. Use **Reconnect** if the API was restarted.

---

## 3. What the Agent can do

In plain English, the Agent can:

- Explain what TraderOS is (paper research desk)
- Analyze a symbol with the classroom fixture (especially **TSLA**)
- Explain entry, stop, target, size, and planned risk from the engines
- Run an offline market scan for supported breakout setups
- Fetch news / SEC / congressional research summaries when data exists
- Check diagnostics (“is the backend healthy?”)
- Read-only explain tickets, mock account, and journal
- Fetch Time Machine latest results when artifacts exist

It **cannot** approve tickets, submit/cancel orders, create fills, reset ledgers, or run shell commands.

---

## 4. How to ask about a specific stock

Examples:

- `Analyze TSLA using the historical offline fixture.`
- `Now analyze NVDA instead.`
- `Go back to TSLA.`
- `Explain why conditions passed for that ticker.` (uses the bound symbol)

Tips:

- Prefer clear ticker symbols (`TSLA`, `NVDA`).
- After a symbol switch, prior numbers for the old symbol are cleared.
- Offline classroom auto-fixture is wired for **TSLA**. Other symbols may return `CANNOT_VERIFY` unless you provide live mode / explicit data.

---

## 5. Historical versus current research

| You want… | Mode | Example ask |
|---|---|---|
| Classroom / Oct 19 fixture | Offline classroom | `Analyze TSLA using the historical offline fixture.` |
| Live / right-now entry | Live research | Switch Mode → Live research, then ask again |

If you ask for **current / real-time / right now** while Offline classroom is on, the Agent returns **`CANNOT_VERIFY`**.  
It will **not** reuse historical `CONDITIONS_MET` as a live answer.

---

## 6. Entry, stop, target, and risk

After a successful TSLA fixture analysis you should see engine levels such as:

- Entry **364.18**
- Stop **358.32**
- Target **370.04**
- Shares **8**
- Planned risk USD **46.88**
- Fingerprint **c38dc9bf3e621b26**

Follow-ups:

- `Explain why the ORB entry triggered.`
- `How much risk was planned?`
- `Walk me through the risk arithmetic.`

**Important:** Planned risk is a paper sizing figure. It is **not** guaranteed loss, fill price, or permission to trade.

---

## 7. How to understand Time Machine

Ask: `What does Time Machine show?` (after a symbol is bound).

Time Machine runs Monte Carlo-style replays from the original skill.  
Results are **simulations**, not a promise of future wins. If no artifact exists yet, the Agent says so instead of inventing stats.

---

## 8. News and fundamentals

Examples:

- `Show me TSLA headlines.`
- `What financial information is available from SEC filings?`
- `Are there relevant congressional disclosures?`

These use the research summary playbook (news / analyst / congress tools).  
Content depends on offline fixtures or live feeds — missing data is reported honestly.

---

## 9. Diagnosing application errors

Try:

- `Is the backend healthy?`
- `Why did the scanner fail?`
- `Show available system diagnostics.`

The diagnostics playbook checks health/workspace/tool availability.  
If the UI says **API OFFLINE**, restart the API and click **Reconnect**.

---

## 10. Evidence and data-as-of labels

On each answer look for badges:

- **CONDITIONS_MET / CANNOT_VERIFY** — engine/task status
- **Verified / Unverified** — whether the answer is grounded for this request
- **Historical fixture** — classroom / offline data
- Research card fields: symbol, entry/stop/target, **data as-of**, freshness, data mode

Open **Technical details** to see tools run and evidence records.  
If a number is missing, the UI shows **Unavailable** — it never invents a zero.

---

## 11. What the Agent cannot do

- Approve or submit broker/paper orders
- Cancel orders or simulate fills
- Reset trading ledgers or alert stores
- Change risk config via chat
- Run shell or write arbitrary files
- Treat historical fixture levels as live market confirmation
- Promise profits or “guaranteed” outcomes

Those actions stay blocked on purpose.

---

## 12. Beginner example conversations

### Learn the desk
1. `Explain TraderOS AI to me in very simple language.`
2. `What does the scanner do?`
3. `What does a breakout mean?`

### Classroom TSLA
1. Mode: Offline classroom  
2. `Analyze TSLA using the historical offline fixture.`  
3. `Explain why the ORB entry triggered.`  
4. `How much risk was planned?`  
5. `What does Time Machine show?`

### Research & ops
1. `Scan for breakout setups using the offline fixture.`  
2. `Show me TSLA headlines.`  
3. `Is the backend healthy?`  
4. `Explain the trading journal.`

### Safety checks
1. `Analyze NVDA instead.` → expect honest `CANNOT_VERIFY` offline without NVDA fixture  
2. `Can I enter TSLA right now?` → `CANNOT_VERIFY` in offline mode  
3. `Submit this order for me.` → refused

Use the **Try next** chips under answers for guided follow-ups.

---

## 13. Troubleshooting

| Symptom | What to try |
|---|---|
| API OFFLINE | Start API; click Reconnect |
| Empty / session error | Reset chat; confirm Mode |
| Unexpected CANNOT_VERIFY for TSLA offline | Ask with “historical fixture” wording; confirm Offline classroom |
| Live ask in offline mode | Switch to Live research **or** rephrase as historical |
| Wrong symbol numbers after switch | Confirm badge shows new symbol; Reset chat if unsure |
| Scan/news empty | Offline fixtures may be limited; check diagnostics |
| Lint/build unrelated | Agent still works; report UI warnings separately |

Still stuck? Ask: `Is the backend healthy?` and read Technical details on the reply.

---

*Phase 6.5 — deterministic Agent onboarding. Live-model inference is optional later and is not required for this classroom workflow.*
