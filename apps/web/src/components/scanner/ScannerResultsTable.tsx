"use client";

import { useMemo, useState, type ReactNode } from "react";
import { EmptyState } from "@/components/ui/EmptyState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import type { ScanHit } from "@/lib/api/types";
import {
  dollarVolume,
  formatDollars,
  formatPrice,
  formatRsi,
  formatVolume,
} from "@/lib/scanner/derive";
import { setupLabel } from "@/lib/scanner/setupRules";

type SortKey = "symbol" | "price" | "rsi" | "volume" | "dollar" | "asof";

export function ScannerResultsTable({
  hits,
  selectedSymbol,
  onSelect,
  mode,
}: {
  hits: ScanHit[];
  selectedSymbol: string | null;
  onSelect: (hit: ScanHit) => void;
  mode: "daily" | "orb" | string;
}) {
  const [query, setQuery] = useState("");
  const [setupFilter, setSetupFilter] = useState("all");
  const [sortKey, setSortKey] = useState<SortKey>("dollar");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(0);
  const pageSize = 25;

  const setupOptions = useMemo(() => {
    const s = new Set<string>();
    for (const h of hits) for (const t of h.setups || []) s.add(t);
    return Array.from(s).sort();
  }, [hits]);

  const filtered = useMemo(() => {
    const q = query.trim().toUpperCase();
    let rows = hits.slice();
    if (q) rows = rows.filter((h) => h.symbol.toUpperCase().includes(q));
    if (setupFilter !== "all") {
      rows = rows.filter((h) => (h.setups || []).includes(setupFilter));
    }
    rows.sort((a, b) => {
      const mul = sortDir === "asc" ? 1 : -1;
      const av = sortValue(a, sortKey);
      const bv = sortValue(b, sortKey);
      if (typeof av === "string" && typeof bv === "string") {
        return mul * av.localeCompare(bv);
      }
      const an = av == null ? -Infinity : Number(av);
      const bn = bv == null ? -Infinity : Number(bv);
      return mul * (an - bn);
    });
    return rows;
  }, [hits, query, setupFilter, sortDir, sortKey]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, pageCount - 1);
  const pageRows = filtered.slice(safePage * pageSize, safePage * pageSize + pageSize);

  function toggleSort(key: SortKey) {
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(key);
      setSortDir(key === "symbol" || key === "asof" ? "asc" : "desc");
    }
  }

  if (hits.length === 0) {
    return (
      <EmptyState
        title="No stocks to show yet"
        detail="Press “Find stocks” above to run a scan. If a scan just finished with no matches, that's a normal result — no stock fit the patterns this time."
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-[10rem] flex-1 space-y-1">
          <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Search ticker
          </span>
          <input
            className="field"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(0);
            }}
            placeholder="Filter display only"
          />
        </label>
        <label className="space-y-1">
          <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Setup filter
          </span>
          <select
            className="field min-w-[10rem]"
            value={setupFilter}
            onChange={(e) => {
              setSetupFilter(e.target.value);
              setPage(0);
            }}
          >
            <option value="all">All setups</option>
            {setupOptions.map((s) => (
              <option key={s} value={s}>
                {setupLabel(s)}
              </option>
            ))}
          </select>
        </label>
        <p className="ml-auto font-mono text-[10px] text-terminal-muted">
          Showing {pageRows.length} of {filtered.length} (source {hits.length}) · filters are
          display-only
        </p>
      </div>

      <div className="overflow-x-auto rounded border border-terminal-border">
        <table className="w-full min-w-[880px] border-collapse text-left text-sm">
          <thead className="bg-terminal-panel">
            <tr className="border-b border-terminal-border">
              <Th onClick={() => toggleSort("symbol")} active={sortKey === "symbol"} dir={sortDir}>
                Ticker
              </Th>
              <th className="px-3 py-2 font-mono text-[10px] uppercase tracking-[0.14em] text-terminal-muted">
                Setups
              </th>
              <Th onClick={() => toggleSort("price")} active={sortKey === "price"} dir={sortDir}>
                Last close
              </Th>
              <Th onClick={() => toggleSort("rsi")} active={sortKey === "rsi"} dir={sortDir}>
                RSI
              </Th>
              <Th onClick={() => toggleSort("volume")} active={sortKey === "volume"} dir={sortDir}>
                Volume
              </Th>
              <Th onClick={() => toggleSort("dollar")} active={sortKey === "dollar"} dir={sortDir}>
                $ Vol (derived)
              </Th>
              <Th onClick={() => toggleSort("asof")} active={sortKey === "asof"} dir={sortDir}>
                {mode === "orb" ? "Trigger" : "Close date"}
              </Th>
            </tr>
          </thead>
          <tbody>
            {pageRows.map((hit) => {
              const active = hit.symbol === selectedSymbol;
              return (
                <tr
                  key={`${hit.symbol}-${(hit.setups || []).join(",")}-${"at" in hit ? hit.at : hit.close_date}`}
                  onClick={() => onSelect(hit)}
                  className={`cursor-pointer border-b border-terminal-border/70 last:border-0 ${
                    active ? "bg-terminal-pass/10" : "hover:bg-white/[0.03]"
                  }`}
                >
                  <td className="px-3 py-2 font-mono text-xs font-medium text-terminal-text">
                    {hit.symbol}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap gap-1">
                      {(hit.setups || []).map((s) => (
                        <StatusBadge key={s} tone={s === "orb" ? "wait" : "neutral"}>
                          {s}
                        </StatusBadge>
                      ))}
                    </div>
                  </td>
                  <td className="px-3 py-2 font-mono text-xs tabular-nums">
                    {formatPrice(hit.price)}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs tabular-nums">
                    {formatRsi(hit.rsi ?? null)}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs tabular-nums">
                    {formatVolume(hit.volume ?? null)}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs tabular-nums text-terminal-muted">
                    {formatDollars(dollarVolume(hit))}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs text-terminal-muted">
                    {"at" in hit && hit.at ? hit.at : hit.close_date || "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          className="rounded border border-terminal-border px-2 py-1 font-mono text-[10px] uppercase text-terminal-muted disabled:opacity-40"
          disabled={safePage <= 0}
          onClick={() => setPage((p) => Math.max(0, p - 1))}
        >
          Prev
        </button>
        <span className="font-mono text-[10px] text-terminal-muted">
          Page {safePage + 1} / {pageCount}
        </span>
        <button
          type="button"
          className="rounded border border-terminal-border px-2 py-1 font-mono text-[10px] uppercase text-terminal-muted disabled:opacity-40"
          disabled={safePage >= pageCount - 1}
          onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
        >
          Next
        </button>
      </div>
    </div>
  );
}

function sortValue(hit: ScanHit, key: SortKey): string | number | null {
  switch (key) {
    case "symbol":
      return hit.symbol;
    case "price":
      return hit.price;
    case "rsi":
      return hit.rsi ?? null;
    case "volume":
      return hit.volume ?? null;
    case "dollar":
      return dollarVolume(hit);
    case "asof":
      return ("at" in hit && hit.at) || hit.close_date || "";
  }
}

function Th({
  children,
  onClick,
  active,
  dir,
}: {
  children: ReactNode;
  onClick: () => void;
  active: boolean;
  dir: "asc" | "desc";
}) {
  return (
    <th className="px-3 py-2">
      <button
        type="button"
        onClick={onClick}
        className={`font-mono text-[10px] uppercase tracking-[0.14em] ${
          active ? "text-terminal-pass" : "text-terminal-muted hover:text-terminal-text"
        }`}
      >
        {children}
        {active ? (dir === "asc" ? " ↑" : " ↓") : ""}
      </button>
    </th>
  );
}
