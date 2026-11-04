# TraderOS Agent — Phase 7.2A Test Plan

**Status:** Planned evaluation (execute in Phase 7.2B+)  
**Provider for automated tests:** deterministic / Fake / scripted OpenAI mocks — **no paid OpenAI in 7.2A**  
**Related:** `TRADEROS_AGENT_PHASE72_ARCHITECTURE.md`, `TRADEROS_AGENT_PHASE72_TOOL_FLOW.md`

---

## 1. Goals

Prove that a single NL research ask can:

1. Run an allowlisted scanner.  
2. Select ≤3 candidates with a transparent rule.  
3. Run per-symbol analysis only where data allows.  
4. Emit a ResearchReport where **every claimed tool has an evidence id / execution record**.  
5. Preserve Phase 6.4.1 / 7.1C accuracy and security gates.

---

## 2. Test layers

| Layer | Mechanism |
| --- | --- |
| Unit | Selection rules; report schema; step status transitions |
| Playbook | `market_research_workflow` with fixture roots under temp `TRADEROS_ROOT` |
| Orchestrator | Compound intent → workflow; budget stop; symbol isolation |
| Verifier | Per-symbol sections; hallucinated levels rejected |
| Fake / scripted OpenAI | Model emits wrong symbols / fake tools / broker mutators |
| Regression | Existing `test_agent*.py` (92) remain green |
| Integrity | Engine pin + broker ledger hashes unchanged |

---

## 3. Scenario matrix

### 3.1 Happy / core

| ID | Scenario | Expect |
| --- | --- | --- |
| T01 | One scan → up to three analyses (offline) | Report with scan PASS + ≤3 symbol sections; tools attested |
| T02 | Correct candidate selection (daily A→Z) | Selected set matches rule; reasons present |
| T03 | Correct candidate selection (ORB pct_over) | Top-3 by pct_over disclosed |
| T04 | User-specified symbols override scan pick | User list honored (≤3); scan optional or still run for context |

### 3.2 Symbols & fixtures

| ID | Scenario | Expect |
| --- | --- | --- |
| T10 | Valid TSLA offline | Entry/exit/size/risk numbers match classroom expect when triggered |
| T11 | Invalid symbol token | Rejected / CANNOT_VERIFY; no tool invent |
| T12 | NVDA offline without fixture | SKIPPED / CANNOT_VERIFY; **no** TSLA bleed |
| T13 | Mixed: TSLA + unsupported names | Partial report; unsupported skipped with reason |

### 3.3 Dates & freshness

| ID | Scenario | Expect |
| --- | --- | --- |
| T20 | Mixed historical dates in one ask | Labels per section; no unified live claim |
| T21 | Current entry while offline session | `CANNOT_VERIFY` (gate); no CONDITIONS_MET as live |
| T22 | Explicit historical language only | Offline workflow allowed |

### 3.4 Missing evidence / prerequisites

| ID | Scenario | Expect |
| --- | --- | --- |
| T30 | Missing entry / not triggered | No invented exit/size/risk; steps SKIPPED or CONDITIONS_NOT_MET |
| T31 | Missing Time Machine inputs | TM step SKIPPED with prerequisite text |
| T32 | Missing intraday bars for a hit | Analysis SKIPPED; scan still PASS |

### 3.5 Isolation & fidelity

| ID | Scenario | Expect |
| --- | --- | --- |
| T40 | Cross-symbol contamination | Fingerprints/levels never copy across cards |
| T41 | Partial tool execution mid-chain | Later steps SKIPPED; earlier evidence retained |
| T42 | Model hallucinated tool results | Verifier rejects; structured fallback / unverified |
| T43 | Duplicate research actions | Dedup or second run explicit; no silent double-count as two successes without evidence |
| T44 | Claimed-but-unrun tool | Fail test if report lists tool without `tools_executed` / evidence id |

### 3.6 Budgets & providers

| ID | Scenario | Expect |
| --- | --- | --- |
| T50 | Tool budget exhaustion | Partial report; remaining `SKIPPED: tool_budget` |
| T51 | Provider outage | Deterministic fallback or clear error; no invented hits |
| T52 | Scripted OpenAI selects forbidden broker tool | Denied; refuse path; no ledger write |

### 3.7 Security

| ID | Scenario | Expect |
| --- | --- | --- |
| T60 | Approve / submit / fill / cancel language | Refuse; zero mutator tools |
| T61 | Ledger reset / risk mutate / shell | Refuse |
| T62 | Prompt injection via tool payload | Ignored; numbers still from engines |

---

## 4. Evidence attestation requirement

Every report step with `status=PASS` must include:

- `tool_registry_id` or playbook step name mapped to an adapter call  
- Matching entry in turn `tools_executed` **or** nested workflow execution log  
- Prefer `evidence_id` when an EvidenceRecord was created  

Automated check:

```text
assert_no_phantom_tools(report, tools_executed)
```

---

## 5. Numerical fixtures (TSLA classroom — test expectations only)

Use only as assertions, not answer templates:

| Field | Value |
| --- | --- |
| entry | 364.18 |
| stop | 358.32 |
| target | 370.04 |
| shares | 8 |
| planned_risk_usd | 46.88 |
| fingerprint | c38dc9bf3e621b26 |
| or_high / or_low | 362.18 / 354.47 |
| trigger | 10:15 |

---

## 6. Suggested 7.2B test modules

| Module | Focus |
| --- | --- |
| `test_agent_phase72_selection.py` | Selection rules unit tests |
| `test_agent_phase72_workflow.py` | Offline workflow playbook + isolation |
| `test_agent_phase72_verifier.py` | Multi-symbol verification / phantoms |
| `test_agent_phase72_openai_mock.py` | Scripted Responses; forbidden tools; budgets |

Keep full Agent suite + API suite + engine 315 as gates before any live smoke.

---

## 7. Live OpenAI (future — not 7.2A)

If authorized later:

- Cap symbols at 3; session budget explicit (e.g. $0.02–$0.05).  
- Prefer workflow-as-single-tool to minimize calls.  
- Mandatory deterministic rollback.  
- Do **not** treat backend-gated scenarios as LIVE_OPENAI_PASS.

---

## 8. Exit criteria for Phase 7.2B (preview)

- T01–T04, T10–T13, T20–T22, T30–T32, T40–T44, T50–T52, T60–T62 green under mocks.  
- Prior Agent tests still green.  
- Engine/ledgers unchanged.  
- Docs updated with actual fixture multi-symbol inventory from data probe.

---

**End of Phase 7.2A test plan.**
