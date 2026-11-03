/** Pure helpers for Paper Tickets UI (original ticket.py — no invented fills). */

export function explainTicketIndependence(): string {
  return (
    "ticket.py never talks to a broker. READY means trader-risk PASS for this fingerprint today " +
    "and no decision yet. Approving only records your typed yes in trader/state/broker.json. " +
    "A risk PASS is not authorization. Real Alpaca/IBKR submit stays disabled (HTTP 403); " +
    "optional SIMULATED mock fills are separate on /broker."
  );
}

export function lifecycleLabel(
  lifecycle?: string | null,
  ready?: boolean,
  opts?: { historical_fixture?: boolean; live_ready?: boolean; status_display?: string | null },
): string {
  if (opts?.historical_fixture || lifecycle === "historical_fixture_ready") {
    return "HISTORICAL FIXTURE READY — not live today";
  }
  if (opts?.live_ready || lifecycle === "ready" || (ready && !opts?.historical_fixture)) {
    return "READY — waiting for typed yes (live clock)";
  }
  if (lifecycle === "blocked") return "BLOCKED by risk";
  if (lifecycle === "approved") return "Yes recorded (ledger)";
  if (lifecycle === "declined") return "Declined";
  if (lifecycle === "done") return "Done / decided";
  if (lifecycle === "not_ready") return "Not ready";
  if (opts?.status_display) return opts.status_display;
  return lifecycle || "Unknown";
}

export function formatMoney(n?: number | null): string {
  if (n == null || Number.isNaN(Number(n))) return "Unavailable";
  return `$${Number(n).toFixed(2)}`;
}

export function formatShares(n?: number | null): string {
  if (n == null || Number.isNaN(Number(n))) return "Unavailable";
  return String(n);
}

export function approveEffectsSummary(): string[] {
  return [
    "Writes trader/state/broker.json with your reply word-for-word (if accepted)",
    "Does not call Alpaca, IBKR, or any real broker HTTP",
    "Does not modify trader/orders.json",
    "Does not create a fill or change portfolio balances",
  ];
}

export function flattenEffectsSummary(): string[] {
  return [
    "REPLACES trader/orders.json with a market sell proposal",
    "Application may backup prior orders under trader/state/orders_backups/",
    "Does not close a broker position or cancel resting brackets",
    "You must re-run risk, then approve the sell with an explicit yes",
  ];
}

export function filterTicketsForSymbol<T extends { symbol?: string | null }>(
  tickets: T[],
  symbol: string,
): T[] {
  const want = symbol.trim().toUpperCase();
  if (!want) return tickets;
  return tickets.filter((t) => String(t.symbol || "").toUpperCase() === want);
}
