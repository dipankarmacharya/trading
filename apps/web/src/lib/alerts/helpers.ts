/** Pure helpers for Alerts UI (original alerts.py — no invented conditions). */

export const ALERTS_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-alerts";

export const ALERT_CONDITION_TYPES = [
  { id: "above", label: "Price at or above" },
  { id: "below", label: "Price at or below" },
  { id: "stop", label: "Stop (at or below)" },
  { id: "target", label: "Target (at or above)" },
  { id: "pct", label: "% move from prev close" },
  { id: "time", label: "NY time of day" },
  { id: "opening_bell", label: "Opening bell" },
  { id: "from_plan", label: "From trade plan (stop/target/flat-by)" },
] as const;

export function explainAlertIndependence(): string {
  return (
    "Alerts are information only. A ring does not place, cancel, or approve an order, " +
    "and does not change scanner, entry, exit, size, risk, or Time Machine outputs. " +
    "Phase 4.3 supports manual Check Alerts only — no always-on monitor or push notifications."
  );
}

export function ruleStatusLabel(status?: string | null): string {
  if (status === "triggered") return "Triggered (rung)";
  if (status === "armed") return "Armed";
  return status || "Unknown";
}

export function formatRuleSummary(rule: {
  type?: string | null;
  symbol?: string | null;
  price?: number | null;
  pct?: number | null;
  at?: string | null;
  label?: string | null;
  date?: string | null;
}): string {
  const t = rule.type || "?";
  if (t === "opening_bell") return "NYSE opening bell (once per trading day)";
  if (t === "time") {
    return `Time ${rule.at || "—"} NY${rule.label ? ` · ${rule.label}` : ""}`;
  }
  if (t === "pct_move") {
    return `${rule.symbol || "?"} ±${rule.pct ?? "—"}% vs prev close`;
  }
  return `${rule.symbol || "?"} ${t} ${rule.price ?? "—"}`;
}

export function filterRulesForSymbol<T extends { symbol?: string | null }>(
  rules: T[],
  symbol: string,
): T[] {
  const want = symbol.trim().toUpperCase();
  if (!want) return rules;
  return rules.filter((r) => String(r.symbol || "").toUpperCase() === want);
}
