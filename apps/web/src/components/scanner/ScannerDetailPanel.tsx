"use client";

import Link from "next/link";
import { StatusBadge } from "@/components/ui/StatusBadge";
import type { ScanHit } from "@/lib/api/types";
import {
  dollarVolume,
  formatDollars,
  formatPrice,
  formatRsi,
  formatVolume,
} from "@/lib/scanner/derive";
import { explainSetups, setupLabel } from "@/lib/scanner/setupRules";

export function ScannerDetailPanel({
  hit,
  mode,
  scanAsOf,
  onClose,
}: {
  hit: ScanHit | null;
  mode: string;
  scanAsOf?: string | null;
  onClose: () => void;
}) {
  if (!hit) {
    return (
      <aside className="rounded border border-dashed border-terminal-border bg-terminal-panel/30 p-4 text-sm text-terminal-muted">
        Select a row to inspect why the original scanner flagged it. No invented entries,
        stops, or probabilities.
      </aside>
    );
  }

  const { known, unknown } = explainSetups(hit.setups || []);
  const orb = "or_high" in hit ? hit : null;

  return (
    <aside className="flex h-full flex-col rounded border border-terminal-border bg-terminal-panel/60">
      <div className="flex items-start justify-between gap-2 border-b border-terminal-border px-4 py-3">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
            Detail
          </div>
          <h2 className="text-xl font-semibold tracking-tight text-terminal-text">
            {hit.symbol}
          </h2>
          <div className="mt-1 flex flex-wrap gap-1">
            {(hit.setups || []).map((s) => (
              <StatusBadge key={s} tone="wait">
                {setupLabel(s)}
              </StatusBadge>
            ))}
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="font-mono text-[10px] uppercase text-terminal-muted hover:text-terminal-text"
        >
          Close
        </button>
      </div>

      <div className="space-y-4 overflow-y-auto px-4 py-4 text-sm">
        <dl className="grid grid-cols-2 gap-2 font-mono text-xs">
          <Row k="Last close / price" v={formatPrice(hit.price)} />
          <Row k="RSI" v={formatRsi(hit.rsi ?? null)} />
          <Row k="Volume" v={formatVolume(hit.volume ?? null)} />
          <Row
            k="$ volume (derived)"
            v={formatDollars(dollarVolume(hit))}
          />
          <Row k="Scan mode" v={mode} />
          <Row k="Data as-of" v={scanAsOf || ("at" in hit && hit.at) || hit.close_date || "—"} />
        </dl>

        {orb ? (
          <div className="rounded border border-terminal-border px-3 py-2">
            <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
              ORB evidence (upstream fields)
            </p>
            <dl className="mt-2 grid grid-cols-2 gap-1 font-mono text-xs">
              <Row k="Trigger time" v={orb.at || "—"} />
              <Row k="Bar start" v={orb.bar_start || "—"} />
              <Row k="OR high" v={formatPrice(orb.or_high)} />
              <Row k="OR low" v={formatPrice(orb.or_low)} />
              <Row k="% over OR high" v={orb.pct_over != null ? `${orb.pct_over}%` : "—"} />
              <Row k="Bar index" v={orb.bar_index != null ? String(orb.bar_index) : "—"} />
            </dl>
          </div>
        ) : null}

        <div className="space-y-3">
          <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Why it was flagged
          </p>
          {known.map((rule) => (
            <div key={rule.label} className="rounded border border-terminal-border px-3 py-2">
              <p className="font-medium text-terminal-text">{rule.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-terminal-muted">
                <strong className="text-terminal-text">Rule: </strong>
                {rule.rule}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-terminal-muted">
                <strong className="text-terminal-text">Evidence: </strong>
                {rule.evidence}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-terminal-wait">
                <strong>Needs confirmation: </strong>
                {rule.needsConfirm}
              </p>
            </div>
          ))}
          {unknown.length ? (
            <p className="text-xs text-terminal-wait">
              Unknown setup keys from engine (shown raw): {unknown.join(", ")}
            </p>
          ) : null}
        </div>

        <div className="rounded border border-terminal-border/80 px-3 py-2 text-xs text-terminal-muted">
          <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
            Missing / not provided
          </p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            <li>No entry price, stop, target, or probability from the scanner.</li>
            <li>No live Level-2 or tick data — Yahoo bars only.</li>
            <li>A match is a chart rule hit, not a buy list item.</li>
          </ul>
        </div>
      </div>

      <div className="mt-auto border-t border-terminal-border px-4 py-3">
        <Link
          href={`/analyze?symbol=${encodeURIComponent(hit.symbol)}${
            (hit.setups || []).includes("orb") ? "&setup=orb" : ""
          }`}
          className="inline-flex rounded border border-terminal-pass/40 bg-terminal-pass/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider text-terminal-pass hover:bg-terminal-pass/20"
        >
          Analyze stock (workspace)
        </Link>
      </div>
    </aside>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <dt className="text-terminal-muted">{k}</dt>
      <dd className="text-terminal-text">{v}</dd>
    </div>
  );
}
