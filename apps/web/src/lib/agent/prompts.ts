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
    id: "news",
    label: "TSLA headlines",
    message: "Show me TSLA headlines.",
    hint: "News / catalysts research summary",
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
}): { label: string; message: string }[] {
  const kind = opts.requestKind || "";
  const status = opts.status || "";
  const sym = (opts.symbol || "").toUpperCase();
  const offline = opts.mode === "offline_fixture";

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
        label: `Go back to TSLA`,
        message: "Go back to TSLA.",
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
        label: "Analyze TSLA fixture",
        message: "Analyze TSLA using the historical offline fixture.",
      },
      {
        label: "What is a breakout?",
        message: "What does a breakout mean?",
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
