"use client";

import type { ReactNode } from "react";
import { InfoTip } from "@/components/ui/InfoTip";
import { SymbolMultiPicker } from "@/components/ui/SymbolPicker";
import type { GlossaryKey } from "@/lib/glossary";
import { DAILY_SETUP_KEYS, setupLabel } from "@/lib/scanner/setupRules";

const SETUP_TERM: Record<string, GlossaryKey> = {
  breakout_20d: "breakout20d",
  bull_flag: "bullFlag",
  reclaim_ma20: "reclaimMa20",
  oversold: "oversold",
  oversold_bounce: "oversoldBounce",
};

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
    <section className="space-y-4 rounded-xl border border-terminal-border bg-terminal-panel/60 p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center">
          <TabButton active={tab === "daily"} onClick={() => onTab("daily")} disabled={busy}>
            Daily scan
          </TabButton>
          <InfoTip term="dailyScan" label="What is a daily scan?" align="start" />
        </span>
        <span className="inline-flex items-center">
          <TabButton active={tab === "orb"} onClick={() => onTab("orb")} disabled={busy}>
            Opening range breakout
          </TabButton>
          <InfoTip term="orb" label="What is an opening range breakout?" align="start" />
        </span>
        <div className="ml-auto text-right">
          <div className="text-xs font-medium text-terminal-text">{sessionTitle}</div>
          <div className="max-w-sm text-xs text-terminal-muted">{sessionHint}</div>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Only these stocks (optional)" term="tickers">
          <SymbolMultiPicker
            value={values.symbols}
            onChange={(symbols) => onChange({ symbols })}
            disabled={busy}
          />
        </Field>
        <Field label="How many stocks to check" term="scanLimit">
          <input
            type="number"
            min={1}
            value={values.limit}
            onChange={(e) => onChange({ limit: e.target.value })}
            disabled={busy}
            placeholder="All stocks"
            className="field"
          />
        </Field>
        <Field label="Lowest share price ($)" term="minPrice">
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
        <Field label="Lowest daily shares traded" term="minVolume">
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
          <Field label="Opening range length (minutes)" tip="How many minutes at the start of the day count as the “opening range”.">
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
          <Field label="Max stocks to confirm (0 = all)" tip="How many matches to double-check with minute-by-minute data. Fewer is faster.">
            <input
              type="number"
              min={0}
              value={values.maxConfirm}
              onChange={(e) => onChange({ maxConfirm: e.target.value })}
              disabled={busy}
              className="field"
            />
          </Field>
          <Field label="Pretend the time is (optional)" tip="Run the scan as if it were this New York time, e.g. 10:15. Leave empty for now.">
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
        <div className="text-sm text-terminal-muted">
          <span className="font-medium text-terminal-text">Patterns it looks for:</span>{" "}
          {DAILY_SETUP_KEYS.map((k, i) => (
            <span key={k} className="whitespace-nowrap">
              {setupLabel(k)}
              <InfoTip term={SETUP_TERM[k]} label={`What is ${setupLabel(k)}?`} />
              {i < DAILY_SETUP_KEYS.length - 1 ? <span className="mx-2 text-terminal-border">·</span> : null}
            </span>
          ))}
        </div>
      )}

      <label className="flex items-start gap-2.5 rounded-lg bg-white/[0.03] px-3 py-2.5 text-sm text-terminal-muted">
        <input
          type="checkbox"
          checked={values.offlineDemo}
          onChange={(e) => onChange({ offlineDemo: e.target.checked })}
          disabled={busy}
          className="mt-1"
        />
        <span>
          <span className="font-medium text-terminal-text">Use classroom data</span> — practice with
          saved example data (Oct 2026). Works any time, even when the market is closed.
          <InfoTip term="classroom" label="What is classroom data?" />
        </span>
      </label>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={onRun}
          disabled={busy}
          className="btn-primary"
        >
          {busy ? "Scanning…" : "Find stocks"}
        </button>
        <button
          type="button"
          onClick={onUniverse}
          disabled={busy}
          className="btn-secondary"
          title="Download the latest list of US stocks the scanner checks. Only needed occasionally."
        >
          Update stock list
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
      className={`inline-flex items-center rounded-full border px-4 py-1.5 text-sm font-medium ${
        active
          ? "border-accent/60 bg-accent/15 text-terminal-text"
          : "border-terminal-border text-terminal-muted hover:text-terminal-text"
      } disabled:opacity-40`}
    >
      {children}
    </button>
  );
}

function Field({
  label,
  term,
  tip,
  children,
}: {
  label: string;
  term?: GlossaryKey;
  tip?: string;
  children: ReactNode;
}) {
  return (
    <label className="block space-y-1.5">
      <span className="flex items-center text-xs font-medium text-terminal-muted">
        {label}
        {term || tip ? <InfoTip term={term} text={tip} label={`About: ${label}`} align="start" /> : null}
      </span>
      {children}
    </label>
  );
}
