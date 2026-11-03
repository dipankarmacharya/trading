/** Pure helpers for Company Analyst UI (facts.py — no invented ratings/valuations). */

export const ANALYST_STALE_HOURS = 24;

const SAFE_SCHEMES = new Set(["http:", "https:"]);

export const FIELD_LABELS: Record<
  string,
  { label: string; origin: "reported" | "derived"; meaning: string }
> = {
  revenue: {
    label: "Revenue",
    origin: "reported",
    meaning: "Net sales / revenue from SEC XBRL company facts.",
  },
  gross_profit: {
    label: "Gross profit",
    origin: "reported",
    meaning: "Gross profit from XBRL when tagged; may be absent (e.g. banks).",
  },
  operating_income: {
    label: "Operating income",
    origin: "reported",
    meaning: "Operating income / loss from XBRL company facts.",
  },
  net_income: {
    label: "Net income",
    origin: "reported",
    meaning: "Net income from XBRL company facts.",
  },
  eps_diluted: {
    label: "Diluted EPS",
    origin: "reported",
    meaning: "Diluted earnings per share from XBRL facts.",
  },
  gross_margin: {
    label: "Gross margin %",
    origin: "derived",
    meaning: "Computed by facts.py from gross profit ÷ revenue (blank if N/A — not zero).",
  },
  operating_margin: {
    label: "Operating margin %",
    origin: "derived",
    meaning: "Computed by facts.py from operating income ÷ revenue.",
  },
  net_margin: {
    label: "Net margin %",
    origin: "derived",
    meaning: "Computed by facts.py from net income ÷ revenue.",
  },
  revenue_yoy: {
    label: "Revenue YoY %",
    origin: "derived",
    meaning: "Year-over-year change vs the same fiscal quarter a year earlier.",
  },
  net_income_yoy: {
    label: "Net income YoY %",
    origin: "derived",
    meaning: "Year-over-year change in net income.",
  },
  eps_yoy: {
    label: "EPS YoY %",
    origin: "derived",
    meaning: "Year-over-year change in diluted EPS.",
  },
};

export function sanitizeAnalystUrl(url: string | null | undefined): string | null {
  if (url == null) return null;
  const text = String(url).trim();
  if (!text || text.length > 2048) return null;
  try {
    const parsed = new URL(text);
    if (!SAFE_SCHEMES.has(parsed.protocol.toLowerCase())) return null;
    if (!parsed.hostname) return null;
    return text;
  } catch {
    return null;
  }
}

export function analystAgeHours(
  retrievedAt: string | null | undefined,
  nowMs: number = Date.now(),
): number | null {
  if (!retrievedAt) return null;
  const t = Date.parse(retrievedAt);
  if (Number.isNaN(t)) return null;
  return (nowMs - t) / 3_600_000;
}

export function isAnalystStale(
  retrievedAt: string | null | undefined,
  staleAfterHours: number = ANALYST_STALE_HOURS,
  nowMs?: number,
): boolean {
  const age = analystAgeHours(retrievedAt, nowMs);
  if (age == null) return false;
  return age > staleAfterHours;
}

export function freshnessLabel(
  retrievedAt: string | null | undefined,
  stale?: boolean | null,
  nowMs?: number,
): string {
  const age = analystAgeHours(retrievedAt, nowMs);
  if (age == null) return "Retrieval time unavailable";
  if (stale || isAnalystStale(retrievedAt, ANALYST_STALE_HOURS, nowMs)) {
    return `Older snapshot · ${age.toFixed(1)}h ago — re-run research for freshness`;
  }
  if (age < 1) return `Fresh · ${Math.round(age * 60)}m ago`;
  return `Retrieved ${age.toFixed(1)}h ago`;
}

/** Format raw dollar/EPS values from facts.py (not inventing scale). */
export function formatFactValue(
  key: string,
  value: number | null | undefined,
): string {
  if (value == null || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (key.endsWith("_margin") || key.endsWith("_yoy")) {
    const sign = n > 0 ? "+" : "";
    return `${sign}${n.toFixed(1)}%`;
  }
  if (key === "eps_diluted" || key.includes("eps")) {
    return n.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 4,
    });
  }
  const abs = Math.abs(n);
  if (abs >= 1e12) return `$${(n / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `$${(n / 1e3).toFixed(2)}K`;
  return `$${n.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

export function originLabel(
  key: string,
  fieldOrigins?: Record<string, string> | null,
  quarterDerived?: boolean,
): "reported" | "derived" {
  const fromRow = fieldOrigins?.[key];
  if (fromRow === "reported" || fromRow === "derived") return fromRow;
  if (
    quarterDerived &&
    ["revenue", "gross_profit", "operating_income", "net_income", "eps_diluted"].includes(key)
  ) {
    return "derived";
  }
  const cat = FIELD_LABELS[key];
  return cat?.origin === "derived" ? "derived" : "reported";
}

export function companyMatchesSymbol(
  company: { ticker?: string | null },
  symbol: string,
): boolean {
  const want = symbol.trim().toUpperCase();
  if (!want) return false;
  return String(company.ticker || "").toUpperCase() === want;
}

export function filterCompaniesForSymbol<T extends { ticker?: string | null }>(
  companies: T[],
  symbol: string,
): T[] {
  return companies.filter((c) => companyMatchesSymbol(c, symbol));
}

export function explainTechnicalIndependence(): string {
  return (
    "Company research reports SEC-filed XBRL facts and engine-derived margins, YoY, and TTM. " +
    "It does not set entry status, stop-loss, take-profit, position size, or risk PASS/BLOCK. " +
    "Missing fundamentals are unavailable — never treated as zero."
  );
}
