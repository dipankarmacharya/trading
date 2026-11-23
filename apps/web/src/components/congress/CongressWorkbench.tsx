"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { SymbolPicker } from "@/components/ui/SymbolPicker";
import { api } from "@/lib/api/client";
import type {
  CongressFiling,
  CongressResearchResponse,
  CongressRow,
} from "@/lib/api/types";
import {
  CONGRESS_OFFLINE_ZIP,
  CONGRESS_PTR_FIXTURE,
  explainCongressIndependence,
  filingDelayLabel,
  formatAmountRange,
  freshnessLabel,
  sanitizeCongressUrl,
  sortFilingsByFiledDesc,
  sortRowsByTradeDateDesc,
  tickerAssociationNote,
} from "@/lib/congress/helpers";

function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z.]/g, "");
}

type BoundResult = {
  data: CongressResearchResponse;
  fetchedAt: string;
  source: "research" | "new" | "parse" | "fetch" | "cache";
};

export function CongressWorkbench({
  initialSymbol = "",
  embedded = false,
}: {
  initialSymbol?: string;
  embedded?: boolean;
}) {
  const [member, setMember] = useState("pelosi");
  const [year, setYear] = useState("2026");
  const [since, setSince] = useState("");
  const [symbolInput, setSymbolInput] = useState(initialSymbol);
  const [offlineDemo, setOfflineDemo] = useState(true);
  const [docId, setDocId] = useState("20035143");
  const [pasteText, setPasteText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [bound, setBound] = useState<BoundResult | null>(null);
  const [historyNote, setHistoryNote] = useState<string | null>(null);

  useEffect(() => {
    if (initialSymbol) setSymbolInput(initialSymbol);
  }, [initialSymbol]);

  const symbol = normalizeSymbol(symbolInput);

  const applyResult = useCallback(
    (data: CongressResearchResponse, source: BoundResult["source"]) => {
      setBound({ data, fetchedAt: new Date().toISOString(), source });
      setError(null);
      setErrorCode(null);
    },
    [],
  );

  const fail = useCallback((err: { message?: string; code?: string } | string) => {
    if (typeof err === "string") {
      setError(err);
      setErrorCode(null);
    } else {
      setError(err.message || "Request failed");
      setErrorCode(err.code || null);
    }
  }, []);

  const runIndex = async () => {
    setBusy("index");
    const res = await api.congressResearch({
      member: member.trim() || undefined,
      year: year ? Number(year) : undefined,
      since: since.trim() || undefined,
      offline: offlineDemo ? CONGRESS_OFFLINE_ZIP : undefined,
      symbol: symbol || undefined,
      persist: true,
    });
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    applyResult(res.data, "research");
  };

  const runNew = async () => {
    setBusy("new");
    const res = await api.congressNew({
      member: member.trim() || undefined,
      year: year ? Number(year) : undefined,
      offline: offlineDemo ? CONGRESS_OFFLINE_ZIP : undefined,
      today: offlineDemo ? "2026-10-13" : undefined,
      dry_run: offlineDemo,
      symbol: symbol || undefined,
      persist: true,
    });
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    applyResult(res.data, "new");
  };

  const runParseFixture = async () => {
    setBusy("parse");
    const res = await api.congressParse({
      text_file: CONGRESS_PTR_FIXTURE,
      symbol: symbol || undefined,
      persist: true,
    });
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    applyResult(res.data, "parse");
  };

  const runImportParse = async () => {
    if (!pasteText.trim()) {
      fail("Paste pdftotext -layout output first (or use the offline PTR fixture).");
      return;
    }
    setBusy("import");
    const imp = await api.congressImportText({
      text: pasteText,
      doc_id: /^\d{5,12}$/.test(docId.trim()) ? docId.trim() : undefined,
    });
    if (!imp.ok) {
      setBusy(null);
      fail(imp.error);
      return;
    }
    const res = await api.congressParse({
      text_file: imp.data.path,
      symbol: symbol || undefined,
      persist: true,
    });
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    applyResult(res.data, "parse");
  };

  const runFetch = async () => {
    if (!/^\d{5,12}$/.test(docId.trim())) {
      fail("DocID must be 5–12 digits (House Clerk).");
      return;
    }
    if (offlineDemo) {
      fail(
        "Live PDF fetch needs network. Turn off Offline fixture mode, or parse the offline PTR text fixture instead.",
      );
      return;
    }
    setBusy("fetch");
    const res = await api.congressFetch({
      doc_id: docId.trim(),
      year: year ? Number(year) : undefined,
      symbol: symbol || undefined,
      persist: true,
    });
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    applyResult(res.data, "fetch");
  };

  const loadLatest = async () => {
    setBusy("latest");
    const res = await api.congressLatest(symbol || undefined);
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    applyResult(res.data, "cache");
  };

  const loadHistory = async () => {
    setBusy("history");
    const res = await api.congressHistory(symbol || undefined);
    setBusy(null);
    if (!res.ok) {
      fail(res.error);
      return;
    }
    const n = res.data.history?.runs?.length ?? 0;
    setHistoryNote(
      n === 0
        ? "No prior TraderOS congress research runs saved."
        : `${n} prior research run(s) in trader/congress_history.json (application summaries only).`,
    );
  };

  const congress = bound?.data.congress;
  const filings: CongressFiling[] = useMemo(
    () => sortFilingsByFiledDesc(congress?.filings || []),
    [congress?.filings],
  );
  const rows: CongressRow[] = useMemo(
    () => sortRowsByTradeDateDesc(congress?.rows || []),
    [congress?.rows],
  );

  const statusTone =
    bound?.data.status === "empty"
      ? "wait"
      : bound?.data.status === "ok" || bound?.data.status === "cached"
        ? "pass"
        : bound?.data.status === "stale_cache" || bound?.data.status === "pdf_saved_unparsed"
          ? "wait"
          : "muted";

  const chrome = !embedded;

  return (
    <div className={embedded ? "space-y-3" : "space-y-5"}>
      {chrome ? (
        <PageHeader
          title="Congress Trades"
          subtitle="Stock trades that US House members have publicly reported. Reports arrive weeks late and show dollar ranges only — interesting, but not a trading signal."
          badges={
            <>
              <StatusBadge tone="pass">Phase 4.4</StatusBadge>
              <StatusBadge tone="muted">Paper only</StatusBadge>
            </>
          }
        />
      ) : null}

      {chrome ? (
        <BeginnerGuide title="What a congressional disclosure is">
          <p>
            Under the STOCK Act, House members (and spouses / dependents) must file Periodic
            Transaction Reports when they trade covered securities. The House Clerk posts an index
            and PDFs. This desk reads that public index and can parse PTR text the same way the
            original skill does.
          </p>
          <p>
            <strong className="text-terminal-text">Transaction date</strong> is when the trade
            happened. <strong className="text-terminal-text">Filing date</strong> is when the report
            was disclosed — often days or weeks later (filings are due within roughly 30–45 days).
            By the time anyone can read a PTR, the trade is already old.
          </p>
          <p>
            Reported dollar figures are <strong className="text-terminal-text">ranges</strong> (for
            example $1,000,001 – $5,000,000), never an exact price. Missing tickers mean the filing
            did not yield a reliable ticker — we do not invent one.
          </p>
          <p>{explainCongressIndependence()}</p>
        </BeginnerGuide>
      ) : (
        <div className="rounded border border-terminal-border/80 bg-[#0a0d11]/50 px-3 py-2 text-xs text-terminal-muted">
          <strong className="text-terminal-text">Independent research section.</strong>{" "}
          {explainCongressIndependence()} Workspace ticker filters{" "}
          <em>parsed</em> rows only — the House index has no tickers.{" "}
          <Link href="/congress" className="text-terminal-pass underline-offset-2 hover:underline">
            Full Congress desk
          </Link>
          {symbol ? (
            <>
              {" · "}
              <Link
                href={`/analyze?symbol=${encodeURIComponent(symbol)}`}
                className="text-terminal-pass underline-offset-2 hover:underline"
              >
                Stock Analysis · {symbol}
              </Link>
            </>
          ) : null}
        </div>
      )}

      <section className="rounded border border-terminal-border bg-terminal-panel/30 px-3 py-3 space-y-3">
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Member filter
            <input
              className="field w-40"
              value={member}
              onChange={(e) => setMember(e.target.value)}
              placeholder="pelosi"
              disabled={Boolean(busy)}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Year
            <input
              className="field w-20 font-mono"
              value={year}
              onChange={(e) => setYear(e.target.value)}
              disabled={Boolean(busy)}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Since (filed ≥)
            <input
              className="field w-32 font-mono"
              value={since}
              onChange={(e) => setSince(e.target.value)}
              placeholder="YYYY-MM-DD"
              disabled={Boolean(busy)}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Ticker filter (parsed rows)
            <SymbolPicker
              className="w-40"
              value={symbolInput}
              onChange={setSymbolInput}
              allowEmpty
              emptyLabel="All tickers"
              disabled={Boolean(busy)}
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-terminal-muted pb-1">
            <input
              type="checkbox"
              checked={offlineDemo}
              onChange={(e) => setOfflineDemo(e.target.checked)}
              disabled={Boolean(busy)}
            />
            Offline fixture (deterministic)
          </label>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="rounded border border-terminal-pass/60 bg-terminal-pass/10 px-3 py-1.5 text-xs text-terminal-pass disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void runIndex()}
          >
            {busy === "index" ? "Indexing…" : "Research index"}
          </button>
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-text disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void runNew()}
          >
            {busy === "new" ? "Checking…" : "Check new PTRs"}
          </button>
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-text disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void runParseFixture()}
          >
            {busy === "parse" ? "Parsing…" : "Parse offline PTR text"}
          </button>
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-muted disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void loadLatest()}
          >
            Load saved
          </button>
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-muted disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void loadHistory()}
          >
            History
          </button>
        </div>

        <div className="rounded border border-dashed border-terminal-border/70 px-3 py-2 space-y-2">
          <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Document workflow
          </p>
          <p className="text-[11px] text-terminal-muted leading-relaxed">
            Live <code className="text-terminal-text">fetch</code> downloads a House PDF (needs
            network; optional <code className="text-terminal-text">pdftotext</code>). Without
            poppler, save/paste <code className="text-terminal-text">pdftotext -layout</code>{" "}
            output below — files stay under allowlisted{" "}
            <code className="text-terminal-text">trader/state/ptr-text/</code>. Senate reports are
            not automated (accept the Senate EFD agreement yourself).
          </p>
          <div className="flex flex-wrap items-end gap-2">
            <label className="flex flex-col gap-1 text-xs text-terminal-muted">
              DocID
              <input
                className="field w-28 font-mono"
                value={docId}
                onChange={(e) => setDocId(e.target.value)}
                disabled={Boolean(busy)}
              />
            </label>
            <button
              type="button"
              className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-text disabled:opacity-50"
              disabled={Boolean(busy)}
              onClick={() => void runFetch()}
            >
              {busy === "fetch" ? "Fetching…" : "Fetch PDF (live)"}
            </button>
          </div>
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Paste PTR text (pdftotext -layout)
            <textarea
              className="field min-h-[5rem] font-mono text-[11px]"
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              placeholder="Paste filing text here…"
              disabled={Boolean(busy)}
            />
          </label>
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-xs text-terminal-text disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void runImportParse()}
          >
            {busy === "import" ? "Importing…" : "Import text + parse"}
          </button>
        </div>
      </section>

      {error ? (
        <ErrorDisplay
          title="Congressional research failed"
          error={errorCode ? `${errorCode}: ${error}` : error}
        />
      ) : null}

      {historyNote ? (
        <p className="text-xs text-terminal-muted">{historyNote}</p>
      ) : null}

      {!bound && !error ? (
        <EmptyState
          title="No congress trades loaded yet"
          detail="Load the latest reports (the classroom option works any time) to see which stocks politicians have reported trading."
        />
      ) : null}

      {bound ? (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={statusTone}>{bound.data.status || "unknown"}</StatusBadge>
            <span className="font-mono text-[10px] text-terminal-muted">
              {freshnessLabel({
                retrievedAt: congress?.retrieved_at || bound.data.as_of,
                stale: bound.data.stale,
                fromCache: bound.data.from_cache,
              })}
            </span>
            <span className="font-mono text-[10px] text-terminal-muted">
              source={bound.source} · chamber={congress?.chamber || "House"}
            </span>
          </div>

          {(bound.data.unconfirmed || []).length > 0 ? (
            <ul className="list-disc pl-5 text-[11px] text-terminal-wait space-y-0.5">
              {(bound.data.unconfirmed || []).map((u) => (
                <li key={u}>{u}</li>
              ))}
            </ul>
          ) : null}

          {congress?.empty ? (
            <EmptyState
              title="No matching disclosures"
              detail={
                symbol
                  ? `No parsed rows for ${symbol} in this result (index rows have no tickers until a PTR is parsed).`
                  : "Empty index window or nothing new since last state — not a hard failure."
              }
            />
          ) : null}

          {filings.length > 0 ? (
            <div className="overflow-x-auto rounded border border-terminal-border">
              <table className="min-w-full text-left text-xs">
                <thead className="bg-[#0a0d11] font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                  <tr>
                    <th className="px-2 py-2">Filer</th>
                    <th className="px-2 py-2">Chamber</th>
                    <th className="px-2 py-2">District</th>
                    <th className="px-2 py-2">Filed</th>
                    <th className="px-2 py-2">Type</th>
                    <th className="px-2 py-2">DocID</th>
                    <th className="px-2 py-2">Source</th>
                  </tr>
                </thead>
                <tbody>
                  {filings.map((f) => {
                    const url = sanitizeCongressUrl(f.url);
                    return (
                      <tr key={`${f.doc_id}-${f.filed}`} className="border-t border-terminal-border/60">
                        <td className="px-2 py-1.5 text-terminal-text">{f.name || "—"}</td>
                        <td className="px-2 py-1.5">{f.chamber || "House"}</td>
                        <td className="px-2 py-1.5 font-mono">{f.district || "—"}</td>
                        <td className="px-2 py-1.5 font-mono">{f.filed || "—"}</td>
                        <td className="px-2 py-1.5">{f.type_name || f.type || "—"}</td>
                        <td className="px-2 py-1.5 font-mono">{f.doc_id || "—"}</td>
                        <td className="px-2 py-1.5">
                          {url ? (
                            <a
                              href={url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-terminal-pass underline-offset-2 hover:underline"
                            >
                              Clerk PDF
                            </a>
                          ) : f.url_invalid ? (
                            <span className="text-terminal-block">URL omitted</span>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : null}

          {rows.length > 0 ? (
            <div className="overflow-x-auto rounded border border-terminal-border">
              <table className="min-w-full text-left text-xs">
                <thead className="bg-[#0a0d11] font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                  <tr>
                    <th className="px-2 py-2">Owner</th>
                    <th className="px-2 py-2">Asset / ticker</th>
                    <th className="px-2 py-2">Type</th>
                    <th className="px-2 py-2">Trade date</th>
                    <th className="px-2 py-2">Filed</th>
                    <th className="px-2 py-2">Delay</th>
                    <th className="px-2 py-2">Amount range</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr
                      key={`${r.ticker}-${r.date}-${r.amount}-${i}`}
                      className="border-t border-terminal-border/60 align-top"
                    >
                      <td className="px-2 py-1.5">{r.owner_name || r.owner || "—"}</td>
                      <td className="px-2 py-1.5">
                        <div className="text-terminal-text">
                          {r.asset || "—"}
                          {r.ticker ? (
                            <span className="ml-1 font-mono text-terminal-pass">({r.ticker})</span>
                          ) : (
                            <span className="ml-1 text-terminal-wait">no ticker</span>
                          )}
                        </div>
                        <p className="mt-0.5 text-[10px] text-terminal-muted">
                          {tickerAssociationNote(r)}
                        </p>
                        {r.ticker ? (
                          <Link
                            href={`/analyze?symbol=${encodeURIComponent(r.ticker)}`}
                            className="font-mono text-[10px] text-terminal-pass underline-offset-2 hover:underline"
                          >
                            Analyze {r.ticker}
                          </Link>
                        ) : null}
                      </td>
                      <td className="px-2 py-1.5">{r.type_name || r.type || "—"}</td>
                      <td className="px-2 py-1.5 font-mono">{r.date || "—"}</td>
                      <td className="px-2 py-1.5 font-mono">{r.filed || "—"}</td>
                      <td className="px-2 py-1.5">
                        {filingDelayLabel(r.days_to_disclose, r.late)}
                      </td>
                      <td className="px-2 py-1.5 font-mono">{formatAmountRange(r)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          <p className="text-[11px] text-terminal-muted leading-relaxed">
            Application note (not a filing fact): {congress?.note || bound.data.note || "—"} A
            disclosure does not establish a current position or a present-day investment
            recommendation.
          </p>
        </section>
      ) : null}
    </div>
  );
}
