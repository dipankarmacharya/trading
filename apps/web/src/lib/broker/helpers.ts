/** Broker UI helpers — labels only; no invented balances. */

export function providerLabel(provider?: string | null): string {
  switch ((provider || "").toLowerCase()) {
    case "mock":
      return "Mock paper";
    case "alpaca_paper":
      return "Alpaca paper";
    case "disconnected":
      return "Disconnected";
    default:
      return provider || "Unknown";
  }
}

export function connectionTone(
  connection?: string | null,
): "pass" | "wait" | "block" {
  const c = (connection || "").toLowerCase();
  if (c === "connected") return "pass";
  if (c === "error" || c === "misconfigured") return "block";
  return "wait";
}

export function formatMoney(n: number | null | undefined): string {
  if (n == null || Number.isNaN(Number(n))) return "Unavailable";
  return `$${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function eligibilityLabel(eligible?: boolean): string {
  return eligible ? "Eligible for SIMULATED mock submit" : "Not eligible";
}

export function explainBrokerIndependence(): string {
  return (
    "ticket.py never talks to a broker. Mock submit is SIMULATED only. " +
    "Local ticket yes ≠ mock authorization. Real/Alpaca submit stays disabled."
  );
}
