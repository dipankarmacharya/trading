/**
 * Setup rule explanations copied from upstream trader-scanner/SKILL.md.
 * Frontend must not invent alternate formulas.
 */

export const SETUP_RULES: Record<
  string,
  { label: string; rule: string; evidence: string; needsConfirm: string }
> = {
  breakout_20d: {
    label: "20-day closing breakout",
    rule: "The last close is above every close of the 20 sessions before it.",
    evidence: "Computed from daily closes only (Yahoo spark). Closing-high, not intraday-high.",
    needsConfirm: "Confirm the breakout on a full chart; a scan match is not an entry signal.",
  },
  bull_flag: {
    label: "Bull flag (closes)",
    rule: "Up more than 10% over the 10 sessions before the last 5, then the last 5 closes inside a 5% range.",
    evidence: "Run and 5-day range from daily closes only.",
    needsConfirm: "Flags on closes can differ from high/low flags; verify structure before planning.",
  },
  reclaim_ma20: {
    label: "Reclaim 20-day average",
    rule: "The prior close was under its 20-day average; the last close is above it.",
    evidence: "MA20 from daily closes.",
    needsConfirm: "A reclaim is a chart condition, not a buy recommendation.",
  },
  oversold: {
    label: "Oversold (RSI 14)",
    rule: "Wilder RSI(14) on closes is under 30.",
    evidence: "RSI from daily closes (same Wilder math as upstream).",
    needsConfirm: "Oversold can stay oversold; confirm bounce context separately.",
  },
  oversold_bounce: {
    label: "Oversold bounce",
    rule: "RSI(14) was under 30 yesterday and today closed up.",
    evidence: "Prior RSI and last two closes.",
    needsConfirm: "Not a timed entry; pair with your entry tool later.",
  },
  orb: {
    label: "Opening-range breakout",
    rule: "First completed 5-minute bar to CLOSE above the opening-range high (stage-2 highs/lows).",
    evidence: "Range high/low from OR bars; trigger at bar close time (`at`).",
    needsConfirm: "ORB stage-2 may be PARTIAL when max-confirm caps candidates.",
  },
};

export function setupLabel(key: string): string {
  return SETUP_RULES[key]?.label || key;
}

export function explainSetups(setups: string[]): {
  known: typeof SETUP_RULES[string][];
  unknown: string[];
} {
  const known = [];
  const unknown: string[] = [];
  for (const s of setups) {
    if (SETUP_RULES[s]) known.push(SETUP_RULES[s]);
    else unknown.push(s);
  }
  return { known, unknown };
}

/** All daily setup keys documented upstream. */
export const DAILY_SETUP_KEYS = [
  "breakout_20d",
  "bull_flag",
  "reclaim_ma20",
  "oversold",
  "oversold_bounce",
] as const;
