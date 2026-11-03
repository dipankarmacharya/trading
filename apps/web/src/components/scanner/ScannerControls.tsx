"use client";

import type { ReactNode } from "react";
import { DAILY_SETUP_KEYS, setupLabel } from "@/lib/scanner/setupRules";

export type ScannerTab = "daily" | "orb";

export interface ScannerControlValues {
  symbols: string;
  limit: string;
  minPrice: string;
  minVolume: string;
  orMinutes: string;
  maxConfirm: string;
  at: string;
  offlineDemo: boolean;
}

export function ScannerControls({
  tab,
  onTab,
  values,
  onChange,
  busy,
  onRun,
  onUniverse,
  sessionTitle,
  sessionHint,
}: {
  tab: ScannerTab;
  onTab: (t: ScannerTab) => void;
  values: ScannerControlValues;
  onChange: (patch: Partial<ScannerControlValues>) => void;
  busy: boolean;
  onRun: () => void;
  onUniverse: () => void;
  sessionTitle: string;
  sessionHint: string;
}) {
  return (
    <section className="space-y-3 rounded border border-terminal-border bg-terminal-panel/40 p-3 sm:p-4">
      <div className="flex flex-wrap items-center gap-2">
        <TabButton active={tab === "daily"} onClick={() => onTab("daily")} disabled={busy}>
          Daily Scan
        </TabButton>
        <TabButton active={tab === "orb"} onClick={() => onTab("orb")} disabled={busy}>
          Opening Range Breakout
        </TabButton>
        <div className="ml-auto text-right">
          <div className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            {sessionTitle}
          </div>
          <div className="max-w-sm text-[11px] text-terminal-muted">{sessionHint}</div>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Tickers (optional)">
          <input
            value={values.symbols}
            onChange={(e) => onChange({ symbols: e.target.value })}
            disabled={busy}
            placeholder="e.g. TSLA,NVDA or leave blank for universe"
            className="field"
          />
        </Field>
        <Field label="Scan limit">
          <input
            type="number"
            min={1}
            value={values.limit}
            onChange={(e) => onChange({ limit: e.target.value })}
            disabled={busy}
            placeholder="no limit"
            className="field"
          />
        </Field>
        <Field label="Min price">
          <input
            type="number"
            min={0}
            step="0.01"
            value={values.minPrice}
            onChange={(e) => onChange({ minPrice: e.target.value })}
            disabled={busy}
            className="field"
          />
        </Field>
        <Field label="Min volume">
          <input
            type="number"
            min={0}
            value={values.minVolume}
            onChange={(e) => onChange({ minVolume: e.target.value })}
            disabled={busy}
            className="field"
          />
        </Field>
      </div>

      {tab === "orb" ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="OR minutes">
            <input
              type="number"
              min={5}
              max={120}
              value={values.orMinutes}
              onChange={(e) => onChange({ orMinutes: e.target.value })}
              disabled={busy}
              className="field"
            />
          </Field>
          <Field label="Max confirm (0=all)">
            <input
              type="number"
              min={0}
              value={values.maxConfirm}
              onChange={(e) => onChange({ maxConfirm: e.target.value })}
              disabled={busy}
              className="field"
            />
          </Field>
          <Field label="Cut clock --at HH:MM (optional)">
            <input
              value={values.at}
              onChange={(e) => onChange({ at: e.target.value })}
              disabled={busy}
              placeholder="10:15"
              className="field"
            />
          </Field>
        </div>
      ) : (
        <p className="font-mono text-[10px] text-terminal-muted">
          Daily setups:{" "}
          {DAILY_SETUP_KEYS.map((k) => setupLabel(k)).join(" · ")}
        </p>
      )}

      <label className="flex items-center gap-2 text-xs text-terminal-muted">
        <input
          type="checkbox"
          checked={values.offlineDemo}
          onChange={(e) => onChange({ offlineDemo: e.target.checked })}
          disabled={busy}
        />
        Replay offline fixture (deterministic Oct 19 2026 reel data — not live quotes)
      </label>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={onRun}
          disabled={busy}
          className="rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-xs uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20 disabled:opacity-40"
        >
          {busy ? "Scan running…" : "Run scan"}
        </button>
        <button
          type="button"
          onClick={onUniverse}
          disabled={busy}
          className="rounded border border-terminal-border px-3 py-1.5 font-mono text-xs uppercase tracking-wider text-terminal-text hover:border-terminal-pass/40 disabled:opacity-40"
        >
          Refresh stock universe
        </button>
      </div>
    </section>
  );
}

function TabButton({
  active,
  onClick,
  disabled,
  children,
}: {
  active: boolean;
  onClick: () => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`rounded border px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] ${
        active
          ? "border-terminal-pass/50 bg-terminal-pass/10 text-terminal-pass"
          : "border-terminal-border text-terminal-muted hover:text-terminal-text"
      } disabled:opacity-40`}
    >
      {children}
    </button>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
        {label}
      </span>
      {children}
    </label>
  );
}
