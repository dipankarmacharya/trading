"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  useUniverseSymbols,
  type UniverseOption,
} from "@/lib/hooks/useUniverseSymbols";

function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, "");
}

function parseCsvSymbols(raw: string): string[] {
  if (!raw.trim()) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const part of raw.split(/[,\s]+/)) {
    const s = normalizeSymbol(part);
    if (!s || seen.has(s)) continue;
    seen.add(s);
    out.push(s);
  }
  return out;
}

function ensureOptions(
  options: UniverseOption[],
  extras: string[],
): UniverseOption[] {
  const have = new Set(options.map((o) => o.symbol));
  const extraRows = extras
    .filter((s) => s && !have.has(s))
    .map((symbol) => ({ symbol, name: "", group: "universe" as const }));
  return extraRows.length ? [...extraRows, ...options] : options;
}

function filterOptions(options: UniverseOption[], query: string): UniverseOption[] {
  const q = query.trim().toUpperCase();
  if (!q) return options;
  return options.filter(
    (o) =>
      o.symbol.includes(q) ||
      o.name.toUpperCase().includes(q),
  );
}

const listClass =
  "absolute z-40 mt-1 max-h-56 w-full overflow-auto rounded border border-terminal-border bg-[#0a0d11] shadow-lg";

const optionBtn =
  "flex w-full items-center gap-2 px-2.5 py-1.5 text-left font-mono text-xs hover:bg-white/[0.06]";

/** Single-symbol searchable dropdown backed by trader/universe.txt. */
export function SymbolPicker({
  value,
  onChange,
  disabled,
  allowEmpty = false,
  emptyLabel = "Select symbol…",
  className = "",
  id,
}: {
  value: string;
  onChange: (symbol: string) => void;
  disabled?: boolean;
  allowEmpty?: boolean;
  emptyLabel?: string;
  className?: string;
  id?: string;
}) {
  const { options, loading, count, exists, error } = useUniverseSymbols();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const listId = useId();
  const current = normalizeSymbol(value);

  const all = useMemo(
    () => ensureOptions(options, current ? [current] : []),
    [options, current],
  );
  const filtered = useMemo(() => filterOptions(all, query), [all, query]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const label =
    current ||
    (loading ? "Loading…" : !exists || count === 0 ? "No universe yet" : emptyLabel);

  return (
    <div ref={rootRef} className={`relative ${className}`}>
      <button
        type="button"
        id={id}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => {
          if (disabled) return;
          setQuery("");
          setOpen((v) => !v);
        }}
        className="field flex w-full items-center justify-between gap-2 text-left"
      >
        <span className={current ? "text-terminal-text" : "text-terminal-muted/70"}>
          {label}
        </span>
        <span className="text-terminal-muted" aria-hidden>
          ▾
        </span>
      </button>
      {open ? (
        <div id={listId} role="listbox" className={listClass}>
          <div className="sticky top-0 border-b border-terminal-border bg-[#0a0d11] p-1.5">
            <input
              autoFocus
              className="field"
              value={query}
              onChange={(e) => setQuery(e.target.value.toUpperCase())}
              placeholder="Search symbol or name…"
              onKeyDown={(e) => {
                if (e.key === "Escape") setOpen(false);
                if (e.key === "Enter" && filtered[0]) {
                  onChange(filtered[0].symbol);
                  setOpen(false);
                }
              }}
            />
          </div>
          {allowEmpty ? (
            <button
              type="button"
              role="option"
              className={`${optionBtn} text-terminal-muted`}
              onClick={() => {
                onChange("");
                setOpen(false);
              }}
            >
              {emptyLabel}
            </button>
          ) : null}
          {filtered.length === 0 ? (
            <div className="px-2.5 py-2 text-[11px] text-terminal-muted">
              {error
                ? error
                : loading
                  ? "Loading universe…"
                  : "No matches. Refresh stock universe on Scanner if the list is empty."}
            </div>
          ) : (
            filtered.map((o) => (
              <button
                key={`${o.group}-${o.symbol}`}
                type="button"
                role="option"
                aria-selected={o.symbol === current}
                className={`${optionBtn} ${
                  o.symbol === current ? "bg-terminal-pass/10 text-terminal-pass" : "text-terminal-text"
                }`}
                onClick={() => {
                  onChange(o.symbol);
                  setOpen(false);
                }}
              >
                <span className="w-14 shrink-0">{o.symbol}</span>
                <span className="min-w-0 flex-1 truncate text-terminal-muted">
                  {o.group === "favorites" ? "· fav " : o.group === "recent" ? "· scan " : ""}
                  {o.name || "—"}
                </span>
              </button>
            ))
          )}
        </div>
      ) : null}
    </div>
  );
}

/**
 * Multi-symbol picker for Scanner tickers.
 * Value is a comma-separated string (API-compatible); empty means full universe.
 */
export function SymbolMultiPicker({
  value,
  onChange,
  disabled,
  className = "",
}: {
  value: string;
  onChange: (csv: string) => void;
  disabled?: boolean;
  className?: string;
}) {
  const { options, loading, count, exists, error } = useUniverseSymbols();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const selected = useMemo(() => parseCsvSymbols(value), [value]);
  const selectedSet = useMemo(() => new Set(selected), [selected]);

  const all = useMemo(
    () => ensureOptions(options, selected),
    [options, selected],
  );
  const filtered = useMemo(() => filterOptions(all, query), [all, query]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const toggle = (sym: string) => {
    const next = new Set(selectedSet);
    if (next.has(sym)) next.delete(sym);
    else next.add(sym);
    onChange(Array.from(next).join(","));
  };

  return (
    <div ref={rootRef} className={`relative space-y-1.5 ${className}`}>
      <div className="flex min-h-[2rem] flex-wrap gap-1 rounded border border-terminal-border bg-[#0a0d11] px-2 py-1.5">
        {selected.length === 0 ? (
          <span className="font-mono text-[11px] text-terminal-muted/70">
            All universe (leave empty) — or pick tickers ▾
          </span>
        ) : (
          selected.map((sym) => (
            <button
              key={sym}
              type="button"
              disabled={disabled}
              onClick={() => toggle(sym)}
              className="rounded border border-terminal-pass/35 bg-terminal-pass/10 px-1.5 py-0.5 font-mono text-[10px] text-terminal-pass hover:border-terminal-block/40 hover:bg-terminal-block/15 hover:text-terminal-block disabled:opacity-40"
              title="Remove"
            >
              {sym} ×
            </button>
          ))
        )}
        <button
          type="button"
          disabled={disabled}
          onClick={() => {
            setQuery("");
            setOpen((v) => !v);
          }}
          className="ml-auto font-mono text-[10px] uppercase tracking-wider text-terminal-muted hover:text-terminal-text disabled:opacity-40"
        >
          {open ? "Close" : "Add"}
        </button>
      </div>
      {open ? (
        <div role="listbox" className={listClass}>
          <div className="sticky top-0 border-b border-terminal-border bg-[#0a0d11] p-1.5">
            <input
              autoFocus
              className="field"
              value={query}
              onChange={(e) => setQuery(e.target.value.toUpperCase())}
              placeholder="Search symbol or name…"
              onKeyDown={(e) => {
                if (e.key === "Escape") setOpen(false);
              }}
            />
          </div>
          {filtered.length === 0 ? (
            <div className="px-2.5 py-2 text-[11px] text-terminal-muted">
              {error
                ? error
                : loading
                  ? "Loading universe…"
                  : !exists || count === 0
                    ? "Universe empty — use Refresh stock universe first."
                    : "No matches."}
            </div>
          ) : (
            filtered.map((o) => {
              const on = selectedSet.has(o.symbol);
              return (
                <button
                  key={`${o.group}-${o.symbol}`}
                  type="button"
                  role="option"
                  aria-selected={on}
                  className={`${optionBtn} ${on ? "bg-terminal-pass/10 text-terminal-pass" : "text-terminal-text"}`}
                  onClick={() => toggle(o.symbol)}
                >
                  <span className="w-4 shrink-0">{on ? "✓" : ""}</span>
                  <span className="w-14 shrink-0">{o.symbol}</span>
                  <span className="min-w-0 flex-1 truncate text-terminal-muted">
                    {o.group === "favorites" ? "· fav " : o.group === "recent" ? "· scan " : ""}
                    {o.name || "—"}
                  </span>
                </button>
              );
            })
          )}
        </div>
      ) : null}
    </div>
  );
}
