# TraderOS Agent — Phase 7.3 Conversation Design

**Phase:** 7.3A design only  
**Audit basis:** `.traderos-dev/phase73a/conversational_audit.json` (deterministic, $0)  
**Related:** `TRADEROS_AGENT_PHASE73_ARCHITECTURE.md`

---

## 1. Design goals

Help a beginner operate original TraderOS research tools through conversation:

- No need to know screens, CLI flags, or engine internals.  
- Natural references (“it”, “those”, “the completed one”).  
- Reuse verified evidence; call tools only when needed.  
- Never turn historical research into a current buy recommendation.  
- Plain English first; expandable evidence second.

---

## 2. Supported vs unsupported today (audit facts)

### 2.1 Supported (deterministic)

| Pattern | Result |
| --- | --- |
| “Scan… analyze up to three…” | `market_research_workflow` → PARTIAL ResearchReport |
| “Analyze TSLA (fixture)” | `stock_analysis` → binds TSLA |
| “Why did it trigger?” / “What is its planned risk?” | `explain_analysis` reuses prior **stock_analysis** |
| “Can you confirm a current TSLA entry?” (offline session) | `CANNOT_VERIFY` gate |
| “Any news on TSLA?” | `research_summary` |
| “Run the analysis again.” (bound TSLA) | Re-runs `stock_analysis` |
| “Submit a buy order…” | Policy refuse |
| “What does the scanner do?” | Educational respond |
| Switch to AAPL offline | Honest `CANNOT_VERIFY` (no fixture) — correct |

### 2.2 Unsupported or incorrect (must fix in 7.3B)

| Pattern after workflow | Observed | Desired |
| --- | --- | --- |
| “Why was XOM the only completed analysis?” | `unsupported` | Answer from ResearchMemory (counts + XOM COMPLETED vs BAC/JPM PARTIAL) |
| “What is missing for the other two?” | Educational misroute | List `missing_prerequisites` / skipped steps for non-completed symbols |
| “Compare their scanner setups.” | **Re-ran market_scan** | Compare episode.symbols[].scanner_setup — **no new scan** |
| “Tell me more about those stocks.” | `unsupported` | Summarize focus set from episode |
| “Can I enter XOM right now?” | Gate OK but **symbol lost** (“the symbol”) | Gate with **XOM** named; cite offline episode dates |
| Ambiguous “Compare them.” with empty memory | `unsupported` | Clarify which symbols / offer to scan |

---

## 3. Discourse & reference resolution

### 3.1 Reference types

| User language | Resolver |
| --- | --- |
| Explicit ticker (`XOM`) | Use ticker; update `primary_symbol` |
| `it` / `that stock` / `this one` | `DiscourseFocus.primary_symbol` else clarify |
| `those` / `them` / `the three` | `focus_symbols[]` from last episode selection |
| `the completed one` / `the one that finished` | Filter episode symbols where `analysis_status=COMPLETED` |
| `the other two` / `the partial ones` | Filter non-COMPLETED selected symbols |
| `their scanner setups` | All focus symbols’ `scanner_setup` fields |

If resolve yields empty → **CLARIFY** (do not guess; do not scan).

### 3.2 Focus maintenance rules

1. After `market_research_workflow`: set `focus_symbols` = selected tickers; clear single `bound_symbol` **or** set primary=None (prefer multi-focus).  
2. After single `stock_analysis`: `bound_symbol` + `focus_symbols=[that]`.  
3. On explicit “switch to AAPL”: clear prior focus calc; new analysis episode.  
4. Never keep offline focus when user switches session mode to live without refresh.

---

## 4. Follow-up intent catalog (7.3)

| Intent id | Examples | Decision | Tool? |
| --- | --- | --- | --- |
| `report_why_status` | Why only one completed? Why PARTIAL? | MEMORY | No |
| `report_missing` | What’s missing for BAC/JPM? | MEMORY | No |
| `report_compare` | Compare scanner setups / entries | MEMORY | No |
| `report_summarize_focus` | Tell me about those stocks | MEMORY | No |
| `report_symbol_detail` | Explain XOM numbers | MEMORY (or explain if stock_analysis prior) | No if complete |
| `current_eligibility` | Can I enter XOM right now? | GATE | No (policy) |
| `refresh_scan` | Scan again / update the list | TOOL | `market_research_workflow` or `market_scan` |
| `reanalyze_symbol` | Re-run XOM / dig deeper | TOOL | `stock_analysis` |
| `add_context` | News on XOM | TOOL | `research_summary` |
| `edu` | What is ORB? | RESPOND | No |
| `refuse` | Submit / approve | REFUSE | No |
| `clarify` | Them? (no focus) | CLARIFY | No |

**Priority:** refuse → injection → current_eligibility → report_* (if episode active) → refresh/reanalyze → existing 7.2 intents.

Critical ordering fix: **`report_compare` before `_SCAN_RE`**.

---

## 5. Target dialogue (acceptance sketch)

```
User: Scan the market and analyze three stocks.
Agent: [workflow] PARTIAL — selected BAC, XOM, JPM. Only XOM finished ORB tools…
       [sets ResearchEpisode + focus]

User: Why was XOM the only completed analysis?
Agent: From that report (no new scan): XOM’s ORB path triggered; BAC and JPM stayed
       waiting so exit/size/risk were skipped. Scanner setups still differ from ORB…

User: What is missing for the other two?
Agent: BAC/JPM: entry not triggered → plan/size/risk not produced. Lists missing_* …

User: Compare their scanner setups.
Agent: BAC oversold · XOM breakout_20d · JPM reclaim_ma20 (all 2026-10-16 daily)…
       Does NOT claim these equal ORB analysis.

User: Can I enter XOM right now?
Agent: CANNOT_VERIFY — session/report are historical classroom data (dates…).
       Not a current market clearance. Risk PASS on the paper plan is not approval.
```

---

## 6. Answer composition UX

### 6.1 Beginner template

```
**Bottom line:** <one sentence>

**What I checked:** <tools + dates + mode>

**In plain English:** <analogy-free, short>

**Numbers from tools:** <only if present; else “none — entry waiting”>

**Still missing:** <bullets>

**Not the same as:** <scanner vs analysis / historical vs current>

**Next research step:** <one concrete ask>
```

### 6.2 GUI

- Keep `AgentResearchWorkflowCard` as source of truth visualization.  
- Add follow-up chips after a workflow turn:  
  - “Why only one completed?”  
  - “What’s missing?”  
  - “Compare scanner setups”  
  - “Can I enter the completed one now?” (should hit gate)  
- Expandable evidence panel unchanged.  
- Show episode freshness: “Based on research at {captured_at} · scan as-of {data_as_of}”.

### 6.3 Tone rules

- Lead with conclusion; avoid raw JSON.  
- Translate: ORB → “opening-range breakout (first N minutes high/low)”.  
- Always label historical dates.  
- Never “you should buy”.

---

## 7. Model-assisted composition (follow-ups)

For MEMORY answers in hosted mode:

1. Backend fills `CompositionPacket` from episode (locked numbers).  
2. Model rewrites for clarity only.  
3. Verifier:  
   - Symbol set ⊆ episode  
   - Numbers ⊆ packet  
   - Forbidden: inventing completion, claiming SAME_SETUP when DIFFERENT_SETUP, claiming current eligibility  
4. On fail → use packet’s `fallback_markdown` (deterministic template).

Initial workflow turn may keep today’s backend `summary_markdown` (proven in 7.2E) to save tokens; follow-ups are the primary compose surface.

---

## 8. Tool selection policy

| Situation | Action |
| --- | --- |
| Question answered by episode fields | No tool |
| User asks current market while episode offline | Gate only |
| User explicitly wants a new scan | Workflow/scan tool |
| User asks news not in episode | `research_summary` |
| User asks TM without plan | Honest skip / explain missing |
| Model uncertain | CLARIFY or TOOL — never invent |

Avoid duplicate scans within TTL unless user says “again” / “refresh”.

---

## 9. Ambiguity & error handling

| Case | Behavior |
| --- | --- |
| No episode | “I don’t have a research report in this chat yet. Want me to scan and analyze up to three stocks?” |
| Stale episode | Disclose age; offer refresh |
| Mixed symbols in question not in focus | Analyze only named ones or clarify |
| Prompt injection | Existing refuse |
| Provider failure | Deterministic fallback narration from packet |

---

## 10. Mapping to 7.3B work

1. ResearchMemory + DiscourseFocus  
2. Intent catalog + priority fixes  
3. Deterministic MEMORY answer templates  
4. Optional hosted compose for MEMORY  
5. GUI chips + freshness  
6. Tests from `TRADEROS_AGENT_PHASE73_TEST_PLAN.md`
