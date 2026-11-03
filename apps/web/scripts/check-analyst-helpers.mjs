/** Phase 4.2 — mirrors apps/web/src/lib/analyst/helpers.ts */
import assert from "node:assert/strict";

const ANALYST_STALE_HOURS = 24;
const SAFE_SCHEMES = new Set(["http:", "https:"]);

function sanitizeAnalystUrl(url) {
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

function analystAgeHours(retrievedAt, nowMs = Date.now()) {
  if (!retrievedAt) return null;
  const t = Date.parse(retrievedAt);
  if (Number.isNaN(t)) return null;
  return (nowMs - t) / 3_600_000;
}

function isAnalystStale(retrievedAt, staleAfterHours = ANALYST_STALE_HOURS, nowMs) {
  const age = analystAgeHours(retrievedAt, nowMs);
  if (age == null) return false;
  return age > staleAfterHours;
}

function formatFactValue(key, value) {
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

function companyMatchesSymbol(company, symbol) {
  const want = symbol.trim().toUpperCase();
  if (!want) return false;
  return String(company.ticker || "").toUpperCase() === want;
}

function filterCompaniesForSymbol(companies, symbol) {
  return companies.filter((c) => companyMatchesSymbol(c, symbol));
}

assert.equal(sanitizeAnalystUrl("https://www.sec.gov/Archives/x"), "https://www.sec.gov/Archives/x");
assert.equal(sanitizeAnalystUrl("javascript:alert(1)"), null);
assert.equal(sanitizeAnalystUrl("file:///etc/passwd"), null);

const now = Date.parse("2026-11-03T12:00:00Z");
assert.equal(isAnalystStale("2026-11-03T10:00:00Z", 24, now), false);
assert.equal(isAnalystStale("2026-10-01T12:00:00Z", 24, now), true);

assert.equal(formatFactValue("revenue", 109417000000), "$109.42B");
assert.equal(formatFactValue("eps_diluted", 2.02), "2.02");
assert.equal(formatFactValue("gross_margin", 50.1), "+50.1%");
assert.equal(formatFactValue("revenue_yoy", -1.6), "-1.6%");
assert.equal(formatFactValue("revenue", null), "—");

assert.deepEqual(
  filterCompaniesForSymbol([{ ticker: "AAPL" }, { ticker: "KO" }], "aapl"),
  [{ ticker: "AAPL" }],
);
assert.deepEqual(filterCompaniesForSymbol([{ ticker: "KO" }], "AAPL"), []);

console.log("check-analyst-helpers: ok");
