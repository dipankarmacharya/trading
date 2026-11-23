/** Clickable starter questions — each maps to a Phase 6.2+ deterministic intent. */

export type AgentSuggestedPrompt = {
  id: string;
  label: string;
  message: string;
  hint: string;
};

export const AGENT_SUGGESTED_PROMPTS: AgentSuggestedPrompt[] = [
  {
    id: "explain",
    label: "Explain TraderOS",
    message: "Explain TraderOS AI to me in very simple language.",
    hint: "Beginner overview — paper research only",
  },
  {
    id: "tsla-fixture",
    label: "Analyze TSLA (fixture)",
    message: "Analyze TSLA using the historical offline fixture.",
    hint: "Classroom Oct 19 2026 — entry/stop/target",
  },
  {
    id: "explain-orb",
    label: "Why ORB triggered",
    message: "Explain why the ORB entry triggered.",
    hint: "After analyzing TSLA — uses engine evidence",
  },
  {
    id: "scan",
    label: "Offline market scan",
    message: "Scan for breakout setups using the offline fixture.",
    hint: "Runs the scanner playbook (not a buy list)",
  },
  {
    id: "research-workflow",
    label: "Scan + analyze (≤3)",
    message:
      "Scan the market using the original tools. Find matching setups, analyze up to three compatible stocks, check entry and risk, and explain the results simply.",
    hint: "Full research workflow — scan then isolated analysis",
  },
  {
    id: "news",
    label: "TSLA headlines",
    message: "Show me TSLA headlines.",
    hint: "News / catalysts research summary",
  },
  {
    id: "composite-tsla",
    label: "TSLA + news + risk",
    message:
      "Analyze TSLA using available historical data, check the available news and risk, and explain the results simply.",
    hint: "Composite plan — analysis, news, and risk accounted",
  },
  {
    id: "timemachine-latest",
    label: "Latest Time Machine",
    message: "Explain my latest Time Machine results.",
    hint: "Read-only simulation artifact — not a prediction",
  },
  {
    id: "ticket-explain",
    label: "Explain my ticket",
    message: "Explain the status of my simulated ticket without changing it.",
    hint: "Read-only ticket/broker explanation",
  },
  {
    id: "diagnostics",
    label: "Is the backend healthy?",
    message: "Is the backend healthy?",
    hint: "Diagnostics / system check",
  },
  {
    id: "current-safety",
    label: "Current vs offline",
    message: "Can I enter TSLA right now?",
    hint: "Shows why live entry cannot use fixtures",
  },
  {
    id: "risk",
    label: "Risk management",
    message: "Explain how risk management works in TraderOS.",
    hint: "PASS is not approval to trade",
  },
];

/** Follow-up chips after an assistant turn — keep beginner-friendly. */
export function nextQuestionSuggestions(opts: {
  requestKind?: string | null;
  status?: string | null;
  symbol?: string | null;
  mode?: string | null;
  selectedSymbols?: string[] | null;
  toolChainsCompleted?: number | null;
  thesesConfirmed?: number | null;
}): { label: string; message: string }[] {
  const kind = opts.requestKind || "";
  const status = opts.status || "";
  const selected = (opts.selectedSymbols || [])
    .map((s) => String(s || "").toUpperCase())
    .filter(Boolean);
  const sym = (opts.symbol || selected[0] || "").toUpperCase();
  const offline = opts.mode === "offline_fixture";
  const toolsDone = Number(opts.toolChainsCompleted || 0);
  const theses = Number(opts.thesesConfirmed || 0);

  // Workflow follow-ups must win over generic CANNOT_VERIFY chips (which used to
  // suggest Historical TSLA / BAC-unrelated actions after a delayed live scan).
  if (kind === "market_research_workflow") {
    const focus = selected[0] || sym;
    const out: { label: string; message: string }[] = [];
    if (focus) {
      out.push({
        label: `What's missing for ${focus}?`,
        message: `What's missing for ${focus}?`,
      });
    }
    if (selected.length >= 2) {
      out.push({
        label: "Compare scanner setups",
        message: "Compare their scanner setups.",
      });
    }
    out.push({
      label: "Explain the data freshness",
      message: "How recent is this scan data, and is it trade-eligible?",
    });
    if (toolsDone > 0 && theses > 0) {
      out.push({
        label: "Which theses confirmed?",
        message: "Which scanner theses were independently confirmed?",
      });
    } else {
      out.push({
        label: "Why wasn't analysis completed?",
        message: "Why was additional analysis not run for the selected stocks?",
      });
    }
    // Never offer trade-entry when nothing is confirmed eligible.
    return out.slice(0, 4);
  }

  if (kind === "current_entry" || status === "CANNOT_VERIFY") {
    const out = [
      {
        label: "Historical TSLA instead",
        message: "Analyze TSLA using the historical offline fixture.",
      },
      {
        label: "System diagnostics",
        message: "Is the backend healthy?",
      },
    ];
    if (sym && sym !== "TSLA") {
      out.unshift({
        label: `Analyze ${sym} historically`,
        message: `Analyze ${sym} using the historical offline fixture.`,
      });
    }
    return out.slice(0, 3);
  }

  if (kind === "stock_analysis" && status === "CONDITIONS_MET" && sym) {
    return [
      {
        label: "Explain the ORB trigger",
        message: "Explain why the ORB entry triggered.",
      },
      {
        label: "Planned risk",
        message: "How much risk was planned?",
      },
      {
        label: "Time Machine",
        message: "What does Time Machine show?",
      },
    ];
  }

  if (kind === "explain_entry_risk") {
    return [
      {
        label: "Headlines",
        message: sym ? `Show me ${sym} headlines.` : "Show me TSLA headlines.",
      },
      {
        label: "Switch symbol",
        message: "Now analyze NVDA instead.",
      },
      {
        label: offline ? "Ask about live entry" : "Run diagnostics",
        message: offline
          ? "Can I enter TSLA right now?"
          : "Is the backend healthy?",
      },
    ];
  }

  if (kind === "market_scan") {
    return [
      {
        label: "Deep-dive up to 3",
        message:
          "Scan the market and analyze up to three stocks matching supported breakout setups, including entry and risk.",
      },
      {
        label: "Analyze TSLA fixture",
        message: "Analyze TSLA using the historical offline fixture.",
      },
      {
        label: "What is a breakout?",
        message: "What does a breakout mean?",
      },
    ];
  }

  if (
    kind === "report_why_status" ||
    kind === "report_missing" ||
    kind === "report_compare" ||
    kind === "report_summarize_focus"
  ) {
    return [
      {
        label: "Compare scanner setups",
        message: "Compare their scanner setups.",
      },
      {
        label: "What's missing?",
        message: "What's missing for the other two?",
      },
      {
        label: "Scan again",
        message: "Scan the market and analyze up to three stocks again.",
      },
    ];
  }

  if (kind === "research_summary") {
    return [
      {
        label: "Congress disclosures",
        message: "Are there relevant congressional disclosures?",
      },
      {
        label: "Analyze TSLA fixture",
        message: "Analyze TSLA using the historical offline fixture.",
      },
    ];
  }

  if (kind === "educational" || kind === "diagnostics") {
    return [
      {
        label: "Analyze TSLA fixture",
        message: "Analyze TSLA using the historical offline fixture.",
      },
      {
        label: "Offline scan",
        message: "Scan for breakout setups using the offline fixture.",
      },
    ];
  }

  return [
    {
      label: "Explain TraderOS",
      message: "Explain TraderOS AI to me in very simple language.",
    },
    {
      label: "Analyze TSLA fixture",
      message: "Analyze TSLA using the historical offline fixture.",
    },
  ];
}

export const OFFLINE_CLASSROOM_CLOCK = "2026-10-19 10:15";
export const OFFLINE_SCAN_CLOCK = "2026-10-19 09:00";
