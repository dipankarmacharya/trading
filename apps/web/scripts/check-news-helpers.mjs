/** Phase 4.1 / 4.1.1 — mirrors apps/web/src/lib/news/helpers.ts */
import assert from "node:assert/strict";

const NEWS_STALE_HOURS = 6;
const SAFE_SCHEMES = new Set(["http:", "https:"]);

function sanitizeNewsUrl(url) {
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

function newsAgeHours(retrievedAt, nowMs = Date.now()) {
  if (!retrievedAt) return null;
  const t = Date.parse(retrievedAt);
  if (Number.isNaN(t)) return null;
  return (nowMs - t) / 3_600_000;
}

function isNewsStale(retrievedAt, staleAfterHours = NEWS_STALE_HOURS, nowMs) {
  const age = newsAgeHours(retrievedAt, nowMs);
  if (age == null) return false;
  return age > staleAfterHours;
}

function itemTouchesSymbol(item, symbol) {
  const want = symbol.trim().toUpperCase();
  if (!want) return false;
  if ((item.feed_ticker || "").toUpperCase() === want) return true;
  if ((item.ticker || "").toUpperCase() === want) return true;
  return (item.touches || []).some((t) => String(t).toUpperCase() === want);
}

function filterNewsForSymbol(items, symbol) {
  return items.filter((it) => itemTouchesSymbol(it, symbol));
}

function isSubjectVerified(item) {
  if (item.attribution && typeof item.attribution.subject_verified === "boolean") {
    return item.attribution.subject_verified;
  }
  const kind = String(item.kind || "").toLowerCase();
  const source = String(item.source || "");
  return kind === "filing" || source === "SEC EDGAR";
}

function filterVerifiedSubjectOnly(items) {
  return items.filter((it) => isSubjectVerified(it));
}

function attributionDisplayLabel(item) {
  const fromApi = item.attribution?.display_label?.trim();
  if (fromApi) return fromApi;
  const feed = (item.feed_ticker || item.ticker || "").toUpperCase();
  if (isSubjectVerified(item)) {
    return feed ? `SEC filing feed for ${feed}` : "SEC filing feed";
  }
  return feed ? `Returned by ${feed} feed` : "Returned by symbol feed";
}

function explainNewsTags(tags) {
  if (!tags.length) {
    return "The original news tool did not attach keyword tags to this item.";
  }
  const list = tags.join(", ");
  return (
    `Keyword tags from the original news tool (title/summary text match only): ${list}. ` +
    `A tag such as "analyst" or "deal" is not a sentiment score, confidence percentage, or trading recommendation.`
  );
}

assert.equal(sanitizeNewsUrl("https://finance.yahoo.com/x"), "https://finance.yahoo.com/x");
assert.equal(sanitizeNewsUrl("javascript:alert(1)"), null);
assert.equal(sanitizeNewsUrl("/relative"), null);
assert.equal(sanitizeNewsUrl("data:text/html,x"), null);

const now = Date.parse("2026-10-19T18:00:00Z");
assert.equal(isNewsStale("2026-10-19T17:00:00Z", 6, now), false);
assert.equal(isNewsStale("2026-10-19T10:00:00Z", 6, now), true);
assert.equal(isNewsStale(null, 6, now), false);

const items = [
  { ticker: "TSLA", feed_ticker: "TSLA", touches: ["TSLA"], kind: "headline", source: "Yahoo Finance" },
  { ticker: "AAPL", feed_ticker: "AAPL", touches: ["AAPL", "MSFT"], kind: "headline" },
  {
    ticker: "TSLA",
    feed_ticker: "TSLA",
    touches: ["TSLA"],
    kind: "filing",
    source: "SEC EDGAR",
    attribution: {
      feed_ticker: "TSLA",
      subject_verified: true,
      display_label: "SEC filing feed for TSLA",
    },
  },
];
assert.deepEqual(
  filterNewsForSymbol(items, "TSLA").map((i) => i.kind),
  ["headline", "filing"],
);

const elek = {
  ticker: "TSLA",
  feed_ticker: "TSLA",
  kind: "headline",
  source: "Yahoo Finance",
  title: "ELEKTROS (OTC:ELEK) Advances Review",
  attribution: {
    feed_ticker: "TSLA",
    subject_verified: false,
    display_label: "Returned by TSLA feed",
  },
};
assert.equal(isSubjectVerified(elek), false);
assert.equal(attributionDisplayLabel(elek), "Returned by TSLA feed");
assert.equal(filterVerifiedSubjectOnly([elek, items[2]]).length, 1);
assert.match(explainNewsTags(["analyst", "deal"]), /not a sentiment score/);

console.log("check-news-helpers: ok");
