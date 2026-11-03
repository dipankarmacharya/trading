"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import type {
  AnalystCompany,
  AnalystFilingBlock,
  AnalystQuarterRow,
  AnalystResearchResponse,
} from "@/lib/api/types";
import {
  ANALYST_STALE_HOURS,
  FIELD_LABELS,
  explainTechnicalIndependence,
  filterCompaniesForSymbol,
  formatFactValue,
  freshnessLabel,
  originLabel,
  sanitizeAnalystUrl,
} from "@/lib/analyst/helpers";

export const ANALYST_OFFLINE_FIXTURE =
  "engine/day-trader-skill/tests/fixtures/trader-analyst";

const MONEY_KEYS = [
  "revenue",
  "gross_profit",
  "operating_income",
  "net_income",
  "eps_diluted",
] as const;
const MARGIN_KEYS = ["gross_margin", "operating_margin", "net_margin"] as const;
const YOY_KEYS = ["revenue_yoy", "net_income_yoy", "eps_yoy"] as const;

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
  data: AnalystResearchResponse;
  fetchedAt: string;
  symbol: string;
  source: "research" | "cache";
};

function MetricCell({
  rowKey,
  row,
  expanded,
  onToggle,
}: {
  rowKey: string;
  row: AnalystQuarterRow;
  expanded: boolean;
  onToggle: () => void;
}) {
  const origins = row.field_origins;
  const derivedQ = Boolean(row.quarter_derived ?? row.derived);
  const origin = originLabel(rowKey, origins, derivedQ);
  const meta = FIELD_LABELS[rowKey];
  const raw = row[rowKey as keyof AnalystQuarterRow];
  const num = typeof raw === "number" ? raw : null;
  const display = formatFactValue(rowKey, num);
  return (
    <td className="align-top border-t border-terminal-border/60 px-2 py-1.5">
      <button type="button" onClick={onToggle} className="w-full text-left hover:opacity-90">
        <span className="font-mono text-xs text-terminal-text">{display}</span>
        <span
          className={`ml-1 font-mono text-[9px] uppercase tracking-wider ${
            origin === "derived" ? "text-terminal-wait" : "text-terminal-muted"
          }`}
        >
          {origin}
        </span>
      </button>
      {expanded ? (
        <p className="mt-1 max-w-[14rem] text-[10px] leading-relaxed text-terminal-muted">
          {meta?.meaning || "Engine field from facts.py."}{" "}
          {derivedQ && MONEY_KEYS.includes(rowKey as (typeof MONEY_KEYS)[number])
            ? "This quarter’s dollar/EPS lines are marked derived (annual − three quarters)."
            : null}{" "}
          {display === "—"
            ? "Unavailable in XBRL for this period — not zero."
            : null}
        </p>
      ) : null}
    </td>
  );
}

function FilingCard({
  title,
  block,
}: {
  title: string;
  block?: AnalystFilingBlock | null;
}) {
  if (!block || typeof block !== "object") {
    return (
      <div className="rounded border border-terminal-border/70 px-3 py-2 text-xs text-terminal-muted">
        <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
          {title}
        </p>
        <p className="mt-1">No filing link returned for this run (or --no-filings).</p>
      </div>
    );
  }
  const b = block as {
    form?: string | null;
    filed?: string | null;
    period?: string | null;
    url?: string | null;
    exhibit?: string | null;
    url_invalid?: boolean;
    exhibit_invalid?: boolean;
  };
  const url = sanitizeAnalystUrl(b.url);
  const exhibit = sanitizeAnalystUrl(b.exhibit);
  return (
    <div className="rounded border border-terminal-border/70 px-3 py-2 text-xs">
      <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
        {title}
      </p>
      <p className="mt-1 text-terminal-text">
        {b.form || "Form n/a"}
        {b.filed ? ` · filed ${b.filed}` : ""}
        {b.period ? ` · period ${b.period}` : ""}
      </p>
      <div className="mt-1.5 flex flex-wrap gap-3">
        {url ? (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="font-mono text-[11px] text-terminal-pass underline-offset-2 hover:underline"
          >
            Filing index
          </a>
        ) : b.url_invalid || b.url ? (
          <span className="text-terminal-block">URL omitted (failed validation)</span>
        ) : null}
        {exhibit ? (
          <a
            href={exhibit}
            target="_blank"
            rel="noopener noreferrer"
            className="font-mono text-[11px] text-terminal-pass underline-offset-2 hover:underline"
          >
            EX-99 / press release
          </a>
        ) : b.exhibit_invalid ? (
          <span className="text-terminal-block">Exhibit URL omitted</span>
        ) : null}
      </div>
      <p className="mt-2 text-[10px] text-terminal-muted">
        Filing text is untrusted third-party content — open links carefully.
      </p>
    </div>
  );
}

function CompanyPanel({
  company,
  catalog,
}: {
  company: AnalystCompany;
  catalog?: AnalystResearchResponse["analyst"]["field_catalog"];
}) {
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const rows = company.rows || [];
  const cols = [...MONEY_KEYS, ...MARGIN_KEYS, ...YOY_KEYS];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold text-terminal-text">
            {company.entity || company.ticker || "Company"}
          </h3>
          <p className="mt-0.5 font-mono text-xs text-terminal-muted">
            Ticker {company.ticker || "—"}
            {company.cik ? ` · CIK ${company.cik}` : ""}
          </p>
          <p className="mt-1 text-xs text-terminal-muted">
            {company.source || "SEC XBRL company facts (original facts.py)"}
          </p>
        </div>
        {company.note ? (
          <StatusBadge tone="wait">Data lag note</StatusBadge>
        ) : null}
      </div>

      {company.note ? (
        <p className="rounded border border-terminal-wait/40 bg-terminal-wait/5 px-3 py-2 text-xs text-terminal-wait">
          Engine note: {company.note}
        </p>
      ) : null}

      {company.ttm ? (
        <div className="grid gap-2 sm:grid-cols-3">
          {(
            [
              ["revenue", company.ttm.revenue],
              ["net_income", company.ttm.net_income],
              ["eps_diluted", company.ttm.eps_diluted],
            ] as const
          ).map(([k, v]) => (
            <div
              key={k}
              className="rounded border border-terminal-border bg-terminal-panel/40 px-3 py-2"
            >
              <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                TTM {FIELD_LABELS[k]?.label || k} · derived
              </p>
              <p className="mt-1 font-mono text-sm text-terminal-text">
                {formatFactValue(k, v ?? null)}
              </p>
              <p className="mt-1 text-[10px] text-terminal-muted">
                Trailing twelve months from facts.py (not a raw SEC line item).
              </p>
            </div>
          ))}
        </div>
      ) : null}

      {(company.changes || []).length ? (
        <div className="space-y-1.5">
          <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Engine change summary
          </p>
          <ul className="space-y-1 text-sm text-terminal-muted">
            {(company.changes || []).map((c) => (
              <li key={c} className="leading-relaxed">
                {c}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {rows.length ? (
        <div className="overflow-x-auto rounded border border-terminal-border">
          <table className="min-w-full text-left text-xs">
            <thead className="bg-[#0a0d11]/80 font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              <tr>
                <th className="px-2 py-2">Fiscal</th>
                <th className="px-2 py-2">Period end</th>
                <th className="px-2 py-2">Form</th>
                {cols.map((k) => (
                  <th key={k} className="px-2 py-2" title={catalog?.[k]?.meaning || FIELD_LABELS[k]?.meaning}>
                    {FIELD_LABELS[k]?.label || k}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const id = `${row.fiscal || ""}-${row.end || ""}`;
                const derivedQ = Boolean(row.quarter_derived ?? row.derived);
                return (
                  <tr key={id} className="hover:bg-terminal-panel/40">
                    <td className="border-t border-terminal-border/60 px-2 py-1.5 font-mono text-terminal-text">
                      {row.fiscal || "—"}
                      {derivedQ ? (
                        <span className="ml-1 text-[9px] uppercase text-terminal-wait">
                          derived Q
                        </span>
                      ) : null}
                    </td>
                    <td className="border-t border-terminal-border/60 px-2 py-1.5 font-mono text-terminal-muted">
                      {row.end || "—"}
                      {row.start ? (
                        <span className="block text-[9px]">start {row.start}</span>
                      ) : null}
                    </td>
                    <td className="border-t border-terminal-border/60 px-2 py-1.5 font-mono text-terminal-muted">
                      {row.form || "—"}
                      {row.filed ? (
                        <span className="block text-[9px]">filed {row.filed}</span>
                      ) : null}
                    </td>
                    {cols.map((k) => (
                      <MetricCell
                        key={k}
                        rowKey={k}
                        row={row}
                        expanded={expandedKey === `${id}:${k}`}
                        onToggle={() =>
                          setExpandedKey((prev) =>
                            prev === `${id}:${k}` ? null : `${id}:${k}`,
                          )
                        }
                      />
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState
          title="No quarterly rows"
          detail="The original facts.py returned no quarter rows for this company. That is missing data — not zeros."
        />
      )}

      {(company.missing || []).length ? (
        <div className="rounded border border-terminal-border px-3 py-2 text-xs text-terminal-muted">
          <p className="font-mono text-[10px] uppercase tracking-wider">Missing / unavailable</p>
          <ul className="mt-1 list-inside list-disc space-y-0.5">
            {(company.missing || []).map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {company.concepts && Object.keys(company.concepts).length ? (
        <details className="rounded border border-terminal-border/70 px-3 py-2 text-xs">
          <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            XBRL concepts used (engine)
          </summary>
          <ul className="mt-2 space-y-1 text-terminal-muted">
            {Object.entries(company.concepts).map(([k, tags]) => (
              <li key={k}>
                <span className="font-mono text-terminal-text">{k}</span>:{" "}
                {(tags || []).join(", ") || "—"}
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      <div className="grid gap-2 sm:grid-cols-2">
        <FilingCard title="Latest 10-Q / 10-K" block={company.filings?.report} />
        <FilingCard title="Earnings 8-K (item 2.02)" block={company.filings?.earnings_8k} />
      </div>
    </div>
  );
}

export function AnalystWorkbench({
  initialSymbol,
  embedded = false,
  onResult,
}: {
  initialSymbol?: string;
  embedded?: boolean;
  onResult?: (payload: BoundResult | null) => void;
}) {
  const [symbolInput, setSymbolInput] = useState(initialSymbol || "");
  const [symbol, setSymbol] = useState(() => normalizeSymbol(initialSymbol || ""));
  const [quarters, setQuarters] = useState("6");
  const [noFilings, setNoFilings] = useState(false);
  const [writeMetrics, setWriteMetrics] = useState(false);
  const [offlineDemo, setOfflineDemo] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [result, setResult] = useState<BoundResult | null>(null);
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
      onResultRef.current?.(null);
    }
    boundRef.current = next;
    setSymbol(next);
    setSymbolInput(next);
  }, []);

  const applyBound = useCallback((bound: BoundResult | null) => {
    setResult(bound);
    onResultRef.current?.(bound);
  }, []);

  const runResearch = useCallback(async () => {
    const sym = normalizeSymbol(symbolInput);
    if (!sym) {
      setError("Enter a stock symbol (e.g. AAPL).");
      setErrorCode("invalid_symbol");
      return;
    }
    bindSymbol(sym);
    const gen = ++requestGen.current;
    setBusy(true);
    setError(null);
    setErrorCode(null);
    const q = Math.min(40, Math.max(1, Number.parseInt(quarters, 10) || 6));
    const body = {
      symbol: sym,
      quarters: q,
      no_filings: noFilings,
      write_metrics: writeMetrics,
      persist: true,
      ...(offlineDemo ? { offline: ANALYST_OFFLINE_FIXTURE } : {}),
    };
    const res = await api.analystResearch(body);
    if (gen !== requestGen.current || boundRef.current !== sym) return;
    setBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      setErrorCode(res.error.code ?? null);
      return;
    }
    applyBound({
      data: res.data,
      fetchedAt: res.fetchedAt,
      symbol: sym,
      source: "research",
    });
  }, [
    symbolInput,
    quarters,
    noFilings,
    writeMetrics,
    offlineDemo,
    bindSymbol,
    applyBound,
  ]);

  const loadLatest = useCallback(async () => {
    const sym = normalizeSymbol(symbolInput || symbol);
    if (!sym) {
      setError("Enter a symbol to load a prior snapshot.");
      setErrorCode("invalid_symbol");
      return;
    }
    bindSymbol(sym);
    const gen = ++requestGen.current;
    setBusy(true);
    setError(null);
    setErrorCode(null);
    const res = await api.analystLatest(sym);
    if (gen !== requestGen.current || boundRef.current !== sym) return;
    setBusy(false);
    if (!res.ok) {
      setError(res.error.message);
      setErrorCode(res.error.code ?? null);
      return;
    }
    applyBound({
      data: res.data as AnalystResearchResponse,
      fetchedAt: res.fetchedAt,
      symbol: sym,
      source: "cache",
    });
  }, [symbolInput, symbol, bindSymbol, applyBound]);

  const companies = useMemo(() => {
    if (!result || result.symbol !== symbol) return [];
    return filterCompaniesForSymbol(result.data.analyst?.companies || [], symbol);
  }, [result, symbol]);

  const analyst = result?.symbol === symbol ? result.data.analyst : null;
  const stale =
    result?.symbol === symbol
      ? Boolean(result.data.stale) ||
        (result.source === "cache" &&
          isStaleHelper(result.data.analyst?.retrieved_at || result.data.as_of))
      : false;

  function isStaleHelper(iso: string | null | undefined) {
    if (!iso) return false;
    const t = Date.parse(iso);
    if (Number.isNaN(t)) return false;
    return (Date.now() - t) / 3_600_000 > ANALYST_STALE_HOURS;
  }

  const chrome = !embedded;

  return (
    <div className={embedded ? "space-y-3" : "space-y-5"}>
      {chrome ? (
        <PageHeader
          title="Company Analyst"
          subtitle="SEC XBRL company facts via original trader-analyst/facts.py — margins, YoY, and TTM labeled as engine-derived. No ratings, fair values, or trade recommendations."
          badges={
            <>
              <StatusBadge tone="pass">Phase 4.2</StatusBadge>
              <StatusBadge tone="muted">Paper only</StatusBadge>
            </>
          }
        />
      ) : null}

      {chrome ? (
        <BeginnerGuide title="What this tool does">
          <p>
            Pulls numbers the company <strong>filed with the SEC</strong> (revenue, income, EPS)
            by fiscal quarter from original <span className="font-mono">facts.py</span>.
          </p>
          <p>
            Margins, YoY, and TTM are <strong>computed by the engine</strong> and labeled{" "}
            <strong>derived</strong> — not raw SEC line items. Blank cells mean unavailable, never
            zero.
          </p>
          <p>
            This does <strong>not</strong> say buy or sell, and does not change entry, stop, size,
            or risk checks.
          </p>
        </BeginnerGuide>
      ) : null}

      <section className="rounded border border-terminal-border bg-terminal-panel/30 px-3 py-3">
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Symbol
            <input
              className="field w-28 font-mono uppercase"
              value={symbolInput}
              onChange={(e) => setSymbolInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void runResearch();
              }}
              placeholder="AAPL"
              disabled={busy}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Quarters
            <input
              className="field w-20 font-mono"
              value={quarters}
              onChange={(e) => setQuarters(e.target.value)}
              disabled={busy}
            />
          </label>
          <button
            type="button"
            className="rounded border border-terminal-pass/50 bg-terminal-pass/15 px-3 py-1.5 text-sm text-terminal-pass disabled:opacity-50"
            disabled={busy}
            onClick={() => void runResearch()}
          >
            {busy ? "Researching…" : "Run Company Research"}
          </button>
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-sm text-terminal-muted disabled:opacity-50"
            disabled={busy}
            onClick={() => void loadLatest()}
          >
            Load latest snapshot
          </button>
        </div>
        <div className="mt-2 flex flex-wrap gap-3 text-xs text-terminal-muted">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={offlineDemo}
              onChange={(e) => setOfflineDemo(e.target.checked)}
              disabled={busy}
            />
            Offline fixtures (AAPL / KO)
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={noFilings}
              onChange={(e) => setNoFilings(e.target.checked)}
              disabled={busy}
            />
            Skip filings links (--no-filings)
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={writeMetrics}
              onChange={(e) => setWriteMetrics(e.target.checked)}
              disabled={busy}
            />
            Write trader/metrics.json
          </label>
        </div>
        <p className="mt-2 text-[11px] leading-relaxed text-terminal-muted">
          {explainTechnicalIndependence()} Live SEC needs a real User-Agent in server-side{" "}
          <span className="font-mono">trader/config.json</span> (not shown here). Offline mode
          uses pinned fixtures only.
        </p>
      </section>

      {error ? (
        <ErrorDisplay
          title={
            errorCode
              ? `Company research failed (${errorCode})`
              : "Company research failed"
          }
          error={error}
        />
      ) : null}

      {busy && !result ? (
        <EmptyState
          title="Loading company facts…"
          detail="Running original facts.py — please wait."
        />
      ) : null}

      {!busy && !error && !analyst ? (
        <EmptyState
          title="No research yet"
          detail="Enter a symbol and run Company Research. Results stay bound to that ticker until you change it."
        />
      ) : null}

      {analyst && result?.symbol === symbol ? (
        <section className="space-y-4 rounded border border-terminal-border bg-terminal-panel/20 px-3 py-3">
          <div className="flex flex-wrap items-center gap-2">
            {result.data.partial ? <StatusBadge tone="wait">Partial</StatusBadge> : null}
            {result.data.from_cache ? (
              <StatusBadge tone={stale ? "wait" : "muted"}>
                {stale ? "Older snapshot" : "Cached snapshot"}
              </StatusBadge>
            ) : (
              <StatusBadge tone="pass">Fresh run</StatusBadge>
            )}
            {analyst.empty ? <StatusBadge tone="wait">Empty</StatusBadge> : null}
            <span className="font-mono text-[10px] text-terminal-muted">
              {freshnessLabel(analyst.retrieved_at || result.data.as_of, stale)}
            </span>
            <span className="font-mono text-[10px] text-terminal-muted">
              Retrieved {formatTs(analyst.retrieved_at || result.data.as_of)} ET
            </span>
          </div>

          {(result.data.unconfirmed || []).length ? (
            <ul className="space-y-1 text-xs text-terminal-muted">
              {(result.data.unconfirmed || []).slice(0, 8).map((u) => (
                <li key={u}>· {u}</li>
              ))}
            </ul>
          ) : null}

          {analyst.note ? (
            <p className="text-xs leading-relaxed text-terminal-muted">{analyst.note}</p>
          ) : null}

          {companies.length === 0 ? (
            <EmptyState
              title={analyst.empty ? "No companies returned" : "Symbol mismatch guard"}
              detail={
                analyst.empty
                  ? "facts.py returned no company blocks. Check ticker / CIK / offline fixtures."
                  : `Cached research is for another ticker — not showing under ${symbol}.`
              }
            />
          ) : (
            companies.map((c) => (
              <CompanyPanel
                key={String(c.ticker || c.cik || "co")}
                company={c}
                catalog={analyst.field_catalog}
              />
            ))
          )}

          <p className="text-[11px] leading-relaxed text-terminal-muted">
            Application explanation (not an engine field): this research establishes what the
            company filed for recent quarters and what facts.py derived from those filings. It does
            not establish that a technical setup is valid, that a stop will hold through an earnings
            gap, or that the stock is undervalued.
          </p>
        </section>
      ) : null}
    </div>
  );
}
