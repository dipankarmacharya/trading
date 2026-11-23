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
        Click a stock in the list to see why it matched a pattern.
      </aside>
    );
  }

  const { known, unknown } = explainSetups(hit.setups || []);
  const orb = "or_high" in hit ? hit : null;

  return (
    <aside className="flex h-full flex-col rounded border border-terminal-border bg-terminal-panel/60">
      <div className="flex items-start justify-between gap-2 border-b border-terminal-border px-4 py-3">
        <div>
          <div className="text-xs text-terminal-muted">
            Why it matched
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
          className="text-xs text-terminal-muted hover:text-terminal-text"
        >
          Close
        </button>
      </div>

      <div className="space-y-4 overflow-y-auto px-4 py-4 text-sm">
        <dl className="grid grid-cols-2 gap-2 text-sm">
          <Row k="Price" v={formatPrice(hit.price)} />
          <Row k="RSI (0–100)" v={formatRsi(hit.rsi ?? null)} />
          <Row k="Shares traded" v={formatVolume(hit.volume ?? null)} />
          <Row
            k="$ traded"
            v={formatDollars(dollarVolume(hit))}
          />
          <Row k="Scan type" v={mode === "orb" ? "Opening range" : "Daily"} />
          <Row k="Data from" v={scanAsOf || ("at" in hit && hit.at) || hit.close_date || "—"} />
        </dl>

        {orb ? (
          <div className="rounded border border-terminal-border px-3 py-2">
            <p className="text-xs font-medium text-terminal-muted">Opening range details</p>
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
          <p className="text-xs font-medium text-terminal-muted">The pattern it matched</p>
          {known.map((rule) => (
            <div key={rule.label} className="rounded border border-terminal-border px-3 py-2">
              <p className="font-medium text-terminal-text">{rule.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-terminal-muted">
                <strong className="text-terminal-text">The rule: </strong>
                {rule.rule}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-terminal-muted">
                <strong className="text-terminal-text">How it was checked: </strong>
                {rule.evidence}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-terminal-wait">
                <strong>Be careful: </strong>
                {rule.needsConfirm}
              </p>
            </div>
          ))}
          {unknown.length ? (
            <p className="text-xs text-terminal-wait">
              Other patterns reported: {unknown.join(", ")}
            </p>
          ) : null}
        </div>

        <div className="rounded border border-terminal-border/80 px-3 py-2 text-xs text-terminal-muted">
          <p className="text-xs font-medium text-terminal-muted">Good to know</p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            <li>A match is a reason to look closer — not a reason to buy.</li>
            <li>The scanner doesn&apos;t give an entry, stop-loss or target. Plan a trade for that.</li>
            <li>Prices come from free Yahoo data and may be slightly delayed.</li>
          </ul>
        </div>
      </div>

      <div className="mt-auto border-t border-terminal-border px-4 py-3">
        <Link
          href={`/analyze?symbol=${encodeURIComponent(hit.symbol)}${
            (hit.setups || []).includes("orb") ? "&setup=orb" : ""
          }`}
          className="btn-primary w-full"
        >
          Plan a trade for {hit.symbol} →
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
