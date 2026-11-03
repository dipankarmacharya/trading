/** Phase 4.4 — mirrors apps/web/src/lib/congress/helpers.ts */
import assert from "node:assert/strict";

function filterRowsForSymbol(rows, symbol) {
  const want = symbol.trim().toUpperCase();
  if (!want) return rows;
  return rows.filter((r) => String(r.ticker || "").toUpperCase() === want);
}

function formatAmountRange(row) {
  if (row.amount && String(row.amount).trim()) return String(row.amount);
  return "Unavailable (range not extracted)";
}

function sanitizeCongressUrl(url) {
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

assert.deepEqual(
  filterRowsForSymbol(
    [{ ticker: "BE" }, { ticker: "INTC" }, { ticker: null }],
    "be",
  ),
  [{ ticker: "BE" }],
);
assert.equal(
  formatAmountRange({ amount: "$1,000,001 - $5,000,000" }),
  "$1,000,001 - $5,000,000",
);
assert.equal(formatAmountRange({}), "Unavailable (range not extracted)");
assert.equal(sanitizeCongressUrl("javascript:alert(1)"), null);
assert.ok(
  sanitizeCongressUrl(
    "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20035143.pdf",
  ),
);
console.log("check-congress-helpers: ok");
