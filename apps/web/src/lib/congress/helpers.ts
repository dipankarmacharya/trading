/** Pure helpers for Congressional Disclosures UI (original ptr.py — no invented rows). */

export const CONGRESS_OFFLINE_ZIP =
  "engine/day-trader-skill/tests/fixtures/trader-pelosi/2026FD.zip";

export const CONGRESS_PTR_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-pelosi/ptr-20035143.txt";

export const CONGRESS_STALE_HOURS = 24;

export function explainCongressIndependence(): string {
  return (
    "A STOCK Act disclosure is a delayed public filing, not a live tip and not a BUY/SELL signal. " +
    "Amounts are ranges. Transaction date and filing date differ. " +
    "Congressional research never changes scanner, entry, exit, size, risk, or Time Machine results."
  );
}

export function sanitizeCongressUrl(url?: string | null): string | null {
  if (!url || typeof url !== "string") return null;
  const t = url.trim();
  if (!t || t.length > 2048) return null;
  try {
    const u = new URL(t);
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    return t;
  } catch {
    return null;
  }
}

export function formatAmountRange(row: {
  amount?: string | null;
  amount_low?: number | null;
  amount_high?: number | null;
}): string {
  if (row.amount && String(row.amount).trim()) return String(row.amount);
  return "Unavailable (range not extracted)";
}

export function filingDelayLabel(days?: number | null, late?: boolean | null): string {
  if (days == null || Number.isNaN(Number(days))) return "Unavailable";
  const n = Number(days);
  return late ? `${n} days (late vs 45-day guide)` : `${n} days`;
}

export function tickerAssociationNote(row: {
  ticker?: string | null;
  ticker_verified?: boolean;
  asset?: string | null;
}): string {
  if (row.ticker) {
    return `Ticker ${row.ticker} was read from the PTR text — still filing text, not a market data match.`;
  }
  return row.asset
    ? `No ticker extracted for “${row.asset}” — company/ticker association uncertain.`
    : "No ticker extracted — association uncertain.";
}

export function filterRowsForSymbol<T extends { ticker?: string | null }>(
  rows: T[],
  symbol: string,
): T[] {
  const want = symbol.trim().toUpperCase();
  if (!want) return rows;
  return rows.filter((r) => String(r.ticker || "").toUpperCase() === want);
}

export function sortFilingsByFiledDesc<T extends { filed?: string | null }>(rows: T[]): T[] {
  return [...rows].sort((a, b) => String(b.filed || "").localeCompare(String(a.filed || "")));
}

export function sortRowsByTradeDateDesc<T extends { date?: string | null }>(rows: T[]): T[] {
  return [...rows].sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
}

export function freshnessLabel(opts: {
  retrievedAt?: string | null;
  stale?: boolean;
  fromCache?: boolean;
}): string {
  if (!opts.retrievedAt) return "No research yet";
  if (opts.stale) return `Stale cache (>${CONGRESS_STALE_HOURS}h) · ${opts.retrievedAt}`;
  if (opts.fromCache) return `Cached snapshot · ${opts.retrievedAt}`;
  return `Fresh research · ${opts.retrievedAt}`;
}
