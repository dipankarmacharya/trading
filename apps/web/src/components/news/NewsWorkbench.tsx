"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import type { NewsCheckResponse, NewsItem, NewsMove, NewsPayload } from "@/lib/api/types";
import {
  attributionDisplayLabel,
  explainNewsTags,
  filterNewsForSymbol,
  filterVerifiedSubjectOnly,
  freshnessLabel,
  isSubjectVerified,
  sanitizeNewsUrl,
} from "@/lib/news/helpers";

const NEWS_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-news";
const NEWS_OFFLINE_NOW = "2026-10-19T14:15:00+00:00";

function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z.]/g, "");
}

function formatTs(iso: string | null | undefined): string {
  if (!iso) return "Unavailable";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return String(iso);
  try {
    return new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(t));
  } catch {
    return String(iso);
  }
}

type BoundResult = {
  data: NewsCheckResponse;
  fetchedAt: string;
  symbol: string;
  source: "check" | "cache";
};

function NewsItemRow({
  item,
  expanded,
  onToggle,
}: {
  item: NewsItem;
  expanded: boolean;
  onToggle: () => void;
}) {
  const link = sanitizeNewsUrl(item.link);
  const tags = item.tags || [];
  const verified = isSubjectVerified(item);
  const attrLabel = attributionDisplayLabel(item);
  return (
    <article className="border-b border-terminal-border/80 last:border-b-0">
      <button
        type="button"
        onClick={onToggle}
        className="flex w-full flex-col gap-1 px-3 py-2.5 text-left hover:bg-terminal-panel/80"
      >
        <div className="flex flex-wrap items-center gap-1.5">
          {item.new ? <StatusBadge tone="wait">New</StatusBadge> : null}
          {item.important ? <StatusBadge tone="block">Important 8-K</StatusBadge> : null}
          {verified ? (
            <StatusBadge tone="pass">Verified company feed</StatusBadge>
          ) : (
            <StatusBadge tone="wait">Feed only</StatusBadge>
          )}
          {item.kind ? (
            <StatusBadge tone="muted">{item.kind}</StatusBadge>
          ) : null}
          {item.source ? (
            <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              {item.source}
            </span>
          ) : null}
          {item.form ? (
            <span className="font-mono text-[10px] text-terminal-muted">{item.form}</span>
          ) : null}
        </div>
        <h3 className="text-sm font-medium leading-snug text-terminal-text">
          {item.title || "(Untitled item from engine)"}
        </h3>
        <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[10px] text-terminal-muted">
          <span>Published: {formatTs(item.published_at || item.time)}</span>
          <span title="Engine ticker = Yahoo/SEC feed request symbol, not a confirmed issuer for RSS">
            {attrLabel}
          </span>
          {(item.touches || []).length > 1 ? (
            <span title="Engine mention list among requested watch tickers — not subject verification">
              Engine touches: {(item.touches || []).join(", ")}
            </span>
          ) : null}
        </div>
        {tags.length ? (
          <div className="mt-0.5 flex flex-wrap gap-1">
            {tags.map((t) => (
              <span
                key={t}
                title="Keyword tag from original news tool — not sentiment"
                className="rounded border border-terminal-border px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider text-terminal-muted"
              >
                {t}
              </span>
            ))}
          </div>
        ) : null}
      </button>
      {expanded ? (
        <div className="space-y-2 border-t border-terminal-border/60 bg-[#0a0d11]/60 px-3 py-3 text-sm text-terminal-muted">
          <p className="text-xs leading-relaxed">
            <span className="font-mono text-[10px] uppercase tracking-wider">Attribution · </span>
            {attrLabel}.{" "}
            {verified
              ? "This item came from the SEC EDGAR Atom feed for the requested ticker’s CIK (issuer feed)."
              : "Yahoo Finance RSS for a ticker can include competitor, sector, or macro headlines. Direct company relevance is unverified — the engine does not provide an issuer field on RSS items."}
          </p>
          {item.summary ? (
            <p>
              <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                Engine summary ·{" "}
              </span>
              {item.summary}
            </p>
          ) : (
            <p className="italic">No summary text from the original news tool.</p>
          )}
          <p className="text-xs leading-relaxed">{explainNewsTags(tags)}</p>
          {item.items?.length ? (
            <p className="font-mono text-[11px]">
              8-K items: {item.items.join(", ")}
              {item.important ? " (flagged important by engine)" : ""}
            </p>
          ) : null}
          {link ? (
            <a
              href={link}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex font-mono text-xs text-terminal-pass underline-offset-2 hover:underline"
            >
              Open source article
            </a>
          ) : item.link_invalid || item.link ? (
            <p className="text-xs text-terminal-block">
              Source URL omitted — failed validation (only http/https allowed).
            </p>
          ) : (
            <p className="text-xs">No source URL provided by the engine.</p>
          )}
          <p className="text-[11px] leading-relaxed text-terminal-muted/90">
            Application note: original engine fields (id, title, tags, touches, ticker) are preserved.
            TraderOS does not reclassify or drop Yahoo feed items. Keyword tags are not buy/sell signals.
          </p>
        </div>
      ) : null}
    </article>
  );
}

function MovesStrip({ moves }: { moves: NewsMove[] }) {
  if (!moves.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {moves.map((m) => (
        <div
          key={m.ticker}
          className="rounded border border-terminal-border bg-terminal-panel px-2.5 py-1.5 font-mono text-xs"
        >
          <span className="text-terminal-text">{m.ticker}</span>{" "}
          <span className="text-terminal-muted">
            {m.price != null ? Number(m.price).toFixed(2) : "—"}
          </span>{" "}
          <span
            className={
              m.moving ? "text-terminal-wait" : "text-terminal-muted"
            }
          >
            {m.pct != null ? `${m.pct >= 0 ? "+" : ""}${Number(m.pct).toFixed(2)}%` : "—"}
            {m.moving ? " MOVING" : ""}
          </span>
        </div>
      ))}
    </div>
  );
}

export function NewsWorkbench({
  initialSymbol,
  embedded = false,
  onResult,
}: {
  initialSymbol?: string;
  /** Compact stage for /analyze — hides page chrome. */
  embedded?: boolean;
  onResult?: (payload: BoundResult | null) => void;
}) {
  const [symbolInput, setSymbolInput] = useState(initialSymbol || "");
  const [symbol, setSymbol] = useState(() => normalizeSymbol(initialSymbol || ""));
  const [hours, setHours] = useState("48");
  const [showAll, setShowAll] = useState(true);
  const [noSec, setNoSec] = useState(false);
  const [offlineDemo, setOfflineDemo] = useState(false);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<"newest" | "oldest" | "ticker">("newest");
  /** Display-only: SEC company Atom filings (verified issuer feed). */
  const [verifiedOnly, setVerifiedOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [result, setResult] = useState<BoundResult | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const requestGen = useRef(0);
  const boundRef = useRef(symbol);
  const onResultRef = useRef(onResult);
  onResultRef.current = onResult;

  useEffect(() => {
    const s = normalizeSymbol(initialSymbol || "");
    if (!s) return;
    if (s === boundRef.current) {
      setSymbolInput(s);
      return;
    }
    requestGen.current += 1;
    setResult(null);
    setError(null);
    setErrorCode(null);
    setExpanded({});
    onResultRef.current?.(null);
    boundRef.current = s;
    setSymbol(s);
    setSymbolInput(s);
  }, [initialSymbol]);

  useEffect(() => {
    return () => {
      requestGen.current += 1;
    };
  }, []);

  const bindSymbol = useCallback((raw: string) => {
    const next = normalizeSymbol(raw);
    if (next !== boundRef.current) {
      requestGen.current += 1;
      setResult(null);
      setError(null);
      setErrorCode(null);
      setExpanded({});
      onResultRef.current?.(null);
    }
    boundRef.current = next;
    setSymbol(next);
    setSymbolInput(next);
  }, []);

  const applyPayload = useCallback(
    (data: NewsCheckResponse, fetchedAt: string, sym: string, source: "check" | "cache") => {
      const bound: BoundResult = { data, fetchedAt, symbol: sym, source };
      setResult(bound);
      onResultRef.current?.(bound);
    },
    [],
  );

  const runResearch = async () => {
    const sym = normalizeSymbol(symbolInput);
    if (!sym) {
      setError("Enter a stock symbol.");
      setErrorCode("invalid_symbol");
      return;
    }
    bindSymbol(sym);
    const gen = requestGen.current;
    setBusy(true);
    setError(null);
    setErrorCode(null);

    const body = {
      tickers: [sym],
      hours: Number(hours) || 48,
      show_all: showAll,
      no_sec: noSec,
      dry_run: false,
      persist: true,
      timeout_sec: 120,
      ...(offlineDemo
        ? { offline: NEWS_OFFLINE_FIXTURE, now: NEWS_OFFLINE_NOW, dry_run: true }
        : {}),
    };

    const res = await api.newsCheck(body);
    if (gen !== requestGen.current || boundRef.current !== sym) return;
    setBusy(false);
    if (!res.ok) {
      if (res.error.code === "aborted") return;
      setError(res.error.message);
      setErrorCode(res.error.code || null);
      return;
    }
    applyPayload(res.data, res.fetchedAt, sym, "check");
  };

  const loadLatest = async () => {
    const sym = normalizeSymbol(symbolInput) || symbol;
    if (!sym) {
      setError("Enter a stock symbol to load cached research.");
      return;
    }
    bindSymbol(sym);
    const gen = requestGen.current;
    setBusy(true);
    setError(null);
    setErrorCode(null);
    const res = await api.newsLatest(sym);
    if (gen !== requestGen.current || boundRef.current !== sym) return;
    setBusy(false);
    if (!res.ok) {
      if (res.error.code === "aborted") return;
      setError(res.error.message);
      setErrorCode(res.error.code || null);
      return;
    }
    applyPayload(res.data, res.fetchedAt, sym, "cache");
  };

  const news: NewsPayload | null =
    result && result.symbol === symbol ? result.data.news : null;

  const filteredItems = useMemo(() => {
    if (!news) return [];
    let items = filterNewsForSymbol(news.items || [], symbol);
    if (verifiedOnly) {
      items = filterVerifiedSubjectOnly(items);
    }
    const q = query.trim().toLowerCase();
    if (q) {
      items = items.filter((it) => {
        const blob = [
          it.title,
          it.summary,
          it.source,
          ...(it.tags || []),
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        return blob.includes(q);
      });
    }
    const copy = [...items];
    copy.sort((a, b) => {
      if (sort === "ticker") {
        return String(a.feed_ticker || a.ticker || "").localeCompare(
          String(b.feed_ticker || b.ticker || ""),
        );
      }
      const ta = Date.parse(a.published_at || a.time || "") || 0;
      const tb = Date.parse(b.published_at || b.time || "") || 0;
      return sort === "oldest" ? ta - tb : tb - ta;
    });
    return copy;
  }, [news, symbol, query, sort, verifiedOnly]);

  const secStatus = useMemo(() => {
    const notes = news?.notes || [];
    if (notes.some((n) => /SEC filings skipped/i.test(n))) {
      return {
        tone: "wait" as const,
        text: "SEC unavailable — set a valid sec_user_agent in trader/config.json (filings skipped; headlines still run).",
      };
    }
    if (notes.some((n) => /SEC|CIK/i.test(n))) {
      return {
        tone: "wait" as const,
        text: `SEC note from engine: ${notes.find((n) => /SEC|CIK/i.test(n))}`,
      };
    }
    if (noSec) {
      return {
        tone: "muted" as const,
        text: "SEC filings omitted for this run (Skip SEC).",
      };
    }
    return null;
  }, [news, noSec]);

  const moves = useMemo(() => {
    if (!news) return [];
    return (news.moves || []).filter(
      (m) => m.ticker.toUpperCase() === symbol,
    );
  }, [news, symbol]);

  const freshLabel = result
    ? freshnessLabel({
        fromCache: result.source === "cache" || result.data.from_cache,
        stale: result.data.stale,
        fresh: result.data.fresh,
        retrievedAt: news?.retrieved_at || result.data.as_of,
      })
    : null;

  const chrome = !embedded;

  return (
    <div className={embedded ? "space-y-3" : "space-y-5"}>
      {chrome ? (
        <PageHeader
          title="News & Catalysts"
          subtitle="Yahoo Finance headlines and SEC filings from the original trader-news tool — not a trading signal."
          badges={<StatusBadge tone="pass">Live</StatusBadge>}
        />
      ) : null}

      {chrome ? (
        <BeginnerGuide title="How to read this screen">
          <p>
            <strong>What you see</strong> comes from the original Day Trader Skill news
            script: Yahoo RSS headlines, optional SEC EDGAR 8-Ks, and % move vs yesterday&apos;s
            close. Items are labeled <strong>Returned by TSLA feed</strong> (for example) when
            Yahoo provided them on that ticker&apos;s RSS — that does <em>not</em> mean every
            headline is about that company (competitor/macro stories often appear).
          </p>
          <p>
            <strong>Keyword tags</strong> such as analyst or deal are title/summary text matches
            from the original tool — not sentiment scores, confidence percentages, or trade
            recommendations. <strong>Publication time</strong> is the story/filing date;{" "}
            <strong>Retrieved at</strong> is when TraderOS captured this research.
          </p>
          <p>
            Optional filter <strong>Verified company feed only</strong> keeps SEC EDGAR
            filings for the requested ticker&apos;s CIK (issuer feed). Yahoo RSS has no issuer
            metadata, so it cannot be “verified relevant” without inventing classifications.
            News never changes entry/exit/risk outputs.
          </p>
        </BeginnerGuide>
      ) : (
        <p className="text-xs leading-relaxed text-terminal-muted">
          Feed ticker ≠ verified subject for Yahoo RSS. News does not alter entry, exit, size,
          or risk outputs. Keyword tags are not sentiment or trade signals.
        </p>
      )}

      <div className="flex flex-wrap items-end gap-2 rounded border border-terminal-border bg-terminal-panel/40 p-3">
        <label className="flex min-w-[7rem] flex-col gap-1">
          <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Symbol
          </span>
          <input
            className="field"
            value={symbolInput}
            onChange={(e) => setSymbolInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void runResearch();
            }}
            placeholder="TSLA"
            disabled={busy || embedded}
            readOnly={embedded}
            title={embedded ? "Bound to Stock Analysis symbol" : undefined}
          />
        </label>
        <label className="flex w-20 flex-col gap-1">
          <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Hours
          </span>
          <input
            className="field"
            value={hours}
            onChange={(e) => setHours(e.target.value)}
            disabled={busy}
          />
        </label>
        <label className="flex items-center gap-1.5 pb-1.5 font-mono text-[11px] text-terminal-muted">
          <input
            type="checkbox"
            checked={showAll}
            onChange={(e) => setShowAll(e.target.checked)}
            disabled={busy}
          />
          Include seen
        </label>
        <label className="flex items-center gap-1.5 pb-1.5 font-mono text-[11px] text-terminal-muted">
          <input
            type="checkbox"
            checked={noSec}
            onChange={(e) => setNoSec(e.target.checked)}
            disabled={busy}
          />
          Skip SEC
        </label>
        <label className="flex items-center gap-1.5 pb-1.5 font-mono text-[11px] text-terminal-muted">
          <input
            type="checkbox"
            checked={offlineDemo}
            onChange={(e) => setOfflineDemo(e.target.checked)}
            disabled={busy}
          />
          Offline fixture
        </label>
        <button
          type="button"
          onClick={() => void runResearch()}
          disabled={busy}
          className="rounded border border-terminal-pass/50 bg-terminal-pass/15 px-3 py-1.5 font-mono text-xs uppercase tracking-wider text-terminal-pass disabled:opacity-50"
        >
          {busy ? "Running…" : "Run news research"}
        </button>
        <button
          type="button"
          onClick={() => void loadLatest()}
          disabled={busy}
          className="rounded border border-terminal-border px-3 py-1.5 font-mono text-xs uppercase tracking-wider text-terminal-muted hover:border-terminal-muted disabled:opacity-50"
        >
          Load latest
        </button>
      </div>

      {busy ? (
        <p className="font-mono text-xs text-terminal-wait">
          Executing original news.py via ToolRunner…
        </p>
      ) : null}

      {error ? (
        <ErrorDisplay
          title={
            errorCode
              ? `News research failed (${errorCode})`
              : "News research failed"
          }
          error={error}
        />
      ) : null}

      {result && result.symbol === symbol && news ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              tone={
                result.data.stale
                  ? "wait"
                  : news.empty
                    ? "muted"
                    : result.data.has_new
                      ? "pass"
                      : "neutral"
              }
            >
              {result.data.status || (news.empty ? "empty" : "ok")}
            </StatusBadge>
            {freshLabel ? <StatusBadge tone="muted">{freshLabel}</StatusBadge> : null}
            <span className="font-mono text-[10px] text-terminal-muted">
              Retrieved {formatTs(news.retrieved_at || result.data.as_of)}
              {news.checked_at ? ` · Engine clock ${formatTs(news.checked_at)}` : ""}
            </span>
            <span className="font-mono text-[10px] text-terminal-muted">
              {news.item_count} item{news.item_count === 1 ? "" : "s"}
              {news.new_count ? ` · ${news.new_count} new` : ""}
            </span>
          </div>

          {result.source === "cache" || result.data.from_cache ? (
            <p className="rounded border border-terminal-wait/30 bg-terminal-wait/5 px-3 py-2 text-xs text-terminal-wait">
              Showing a prior research snapshot — not a new live check. Run news research to
              refresh.
            </p>
          ) : null}

          <MovesStrip moves={moves} />

          {secStatus ? (
            <p
              className={`rounded border px-3 py-2 text-xs ${
                secStatus.tone === "wait"
                  ? "border-terminal-wait/40 bg-terminal-wait/5 text-terminal-wait"
                  : "border-terminal-border text-terminal-muted"
              }`}
            >
              {secStatus.text}
            </p>
          ) : null}

          {(news.notes || []).length ? (
            <ul className="space-y-1 rounded border border-terminal-border bg-terminal-panel/30 px-3 py-2 text-xs text-terminal-muted">
              {news.notes.map((n) => (
                <li key={n}>Engine note: {n}</li>
              ))}
            </ul>
          ) : null}

          {news.attribution_summary?.note ? (
            <p className="text-[11px] leading-relaxed text-terminal-muted">
              {news.attribution_summary.note} Feed-only items:{" "}
              {news.attribution_summary.feed_only_unverified ?? "—"} · Verified company feed:{" "}
              {news.attribution_summary.verified_company_feed ?? "—"}.
            </p>
          ) : null}

          {news.empty ? (
            <EmptyState
              title="No news in this window"
              detail="The original tool returned zero items for this symbol and time window (or everything was already seen). This is empty research — not a network failure."
            />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  className="field max-w-xs"
                  placeholder="Search titles / tags…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <select
                  className="field w-auto"
                  value={sort}
                  onChange={(e) =>
                    setSort(e.target.value as "newest" | "oldest" | "ticker")
                  }
                >
                  <option value="newest">Newest first</option>
                  <option value="oldest">Oldest first</option>
                  <option value="ticker">Feed ticker</option>
                </select>
                <label className="flex items-center gap-1.5 font-mono text-[11px] text-terminal-muted">
                  <input
                    type="checkbox"
                    checked={verifiedOnly}
                    onChange={(e) => setVerifiedOnly(e.target.checked)}
                  />
                  Verified company feed only (SEC)
                </label>
              </div>
              <div className="overflow-hidden rounded border border-terminal-border bg-terminal-panel/30">
                {filteredItems.length === 0 ? (
                  <EmptyState
                    title="No matches"
                    detail="Nothing matches the current search filter."
                  />
                ) : (
                  filteredItems.map((it, idx) => {
                    const key = String(it.id || `${it.title}-${idx}`);
                    return (
                      <NewsItemRow
                        key={key}
                        item={it}
                        expanded={Boolean(expanded[key])}
                        onToggle={() =>
                          setExpanded((prev) => ({ ...prev, [key]: !prev[key] }))
                        }
                      />
                    );
                  })
                )}
              </div>
            </>
          )}

          {(result.data.unconfirmed || []).length > 0 && chrome ? (
            <details className="text-xs text-terminal-muted">
              <summary className="cursor-pointer font-mono uppercase tracking-wider">
                Unconfirmed / caveats
              </summary>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {result.data.unconfirmed.map((u) => (
                  <li key={u}>{u}</li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : !busy && !error ? (
        <EmptyState
          title={embedded ? "News not run yet" : "Run news research"}
          detail="Choose a symbol and run the original news tool. Results stay bound to that ticker."
        />
      ) : null}
    </div>
  );
}
