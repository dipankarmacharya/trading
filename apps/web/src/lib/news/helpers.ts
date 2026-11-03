/** Pure helpers for News & Catalysts UI (no invented sentiment / company inference). */

export const NEWS_STALE_HOURS = 6;

const SAFE_SCHEMES = new Set(["http:", "https:"]);

export type NewsAttribution = {
  feed_ticker?: string | null;
  subject_verified?: boolean;
  subject_basis?: string | null;
  subject_company?: string | null;
  display_label?: string | null;
  relevance?: string | null;
};

export function sanitizeNewsUrl(url: string | null | undefined): string | null {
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

export function newsAgeHours(
  retrievedAt: string | null | undefined,
  nowMs: number = Date.now(),
): number | null {
  if (!retrievedAt) return null;
  const t = Date.parse(retrievedAt);
  if (Number.isNaN(t)) return null;
  return (nowMs - t) / 3_600_000;
}

export function isNewsStale(
  retrievedAt: string | null | undefined,
  staleAfterHours: number = NEWS_STALE_HOURS,
  nowMs?: number,
): boolean {
  const age = newsAgeHours(retrievedAt, nowMs);
  if (age == null) return false;
  return age > staleAfterHours;
}

export function itemTouchesSymbol(
  item: {
    ticker?: string | null;
    feed_ticker?: string | null;
    touches?: string[] | null;
  },
  symbol: string,
): boolean {
  const want = symbol.trim().toUpperCase();
  if (!want) return false;
  if ((item.feed_ticker || "").toUpperCase() === want) return true;
  if ((item.ticker || "").toUpperCase() === want) return true;
  return (item.touches || []).some((t) => String(t).toUpperCase() === want);
}

export function filterNewsForSymbol<
  T extends {
    ticker?: string | null;
    feed_ticker?: string | null;
    touches?: string[] | null;
  },
>(items: T[], symbol: string): T[] {
  return items.filter((it) => itemTouchesSymbol(it, symbol));
}

/** Display-only: SEC company Atom filings (trustworthy subject). Never invents relevance. */
export function isSubjectVerified(item: {
  attribution?: NewsAttribution | null;
  kind?: string | null;
  source?: string | null;
}): boolean {
  if (item.attribution && typeof item.attribution.subject_verified === "boolean") {
    return item.attribution.subject_verified;
  }
  const kind = String(item.kind || "").toLowerCase();
  const source = String(item.source || "");
  return kind === "filing" || source === "SEC EDGAR";
}

export function filterVerifiedSubjectOnly<
  T extends {
    attribution?: NewsAttribution | null;
    kind?: string | null;
    source?: string | null;
  },
>(items: T[]): T[] {
  return items.filter((it) => isSubjectVerified(it));
}

export function attributionDisplayLabel(item: {
  attribution?: NewsAttribution | null;
  feed_ticker?: string | null;
  ticker?: string | null;
  kind?: string | null;
  source?: string | null;
}): string {
  const fromApi = item.attribution?.display_label?.trim();
  if (fromApi) return fromApi;
  const feed = (item.feed_ticker || item.ticker || "").toUpperCase();
  if (isSubjectVerified(item)) {
    return feed ? `SEC filing feed for ${feed}` : "SEC filing feed";
  }
  return feed ? `Returned by ${feed} feed` : "Returned by symbol feed";
}

/** Application-side explanation only — never invents tags or sentiment. */
export function explainNewsTags(tags: string[]): string {
  if (!tags.length) {
    return "The original news tool did not attach keyword tags to this item.";
  }
  const list = tags.join(", ");
  return (
    `Keyword tags from the original news tool (title/summary text match only): ${list}. ` +
    `A tag such as "analyst" or "deal" is not a sentiment score, confidence percentage, or trading recommendation.`
  );
}

export function freshnessLabel(opts: {
  fromCache?: boolean;
  stale?: boolean;
  fresh?: boolean;
  retrievedAt?: string | null;
}): string {
  if (opts.stale || (opts.retrievedAt && isNewsStale(opts.retrievedAt))) {
    return "Stale — re-run news research";
  }
  if (opts.fromCache) return "Cached prior research";
  if (opts.fresh === false) return "Not marked fresh";
  return "Fresh from this check";
}
