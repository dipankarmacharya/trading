"use client";

import type { ReactNode } from "react";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { safePathLabel } from "@/lib/format";

export type StageState =
  | "idle"
  | "ready"
  | "waiting"
  | "running"
  | "completed"
  | "blocked"
  | "unavailable"
  | "stale";

function toneFor(state: StageState) {
  switch (state) {
    case "completed":
      return "pass" as const;
    case "running":
    case "waiting":
    case "ready":
      return "wait" as const;
    case "blocked":
    case "stale":
      return "block" as const;
    default:
      return "muted" as const;
  }
}

export function StageCard({
  id,
  step,
  title,
  api,
  state,
  children,
  footer,
  open = true,
  onToggle,
}: {
  id?: string;
  step: string;
  title: string;
  api: string;
  state: StageState;
  children: ReactNode;
  footer?: ReactNode;
  open?: boolean;
  onToggle?: () => void;
}) {
  return (
    <section
      id={id}
      className="scroll-mt-16 rounded border border-terminal-border bg-terminal-panel/50"
    >
      <header className="flex flex-wrap items-center gap-2 border-b border-terminal-border px-3 py-2 sm:px-3.5">
        <button
          type="button"
          onClick={onToggle}
          className="flex min-w-0 flex-1 flex-wrap items-center gap-2 text-left"
          aria-expanded={open}
        >
          <span className="font-mono text-[10px] text-terminal-muted">{open ? "▾" : "▸"}</span>
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
            {step}
          </span>
          <h2 className="text-sm font-semibold text-terminal-text">{title}</h2>
          <StatusBadge tone={toneFor(state)}>{state}</StatusBadge>
        </button>
        <span className="font-mono text-[10px] text-terminal-muted">{api}</span>
      </header>
      {open ? (
        <>
          <div className="space-y-2.5 px-3 py-2.5 sm:px-3.5 sm:py-3">{children}</div>
          {footer ? (
            <footer className="border-t border-terminal-border px-3 py-2.5 sm:px-3.5">
              {footer}
            </footer>
          ) : null}
        </>
      ) : (
        <p className="px-3 py-2 font-mono text-[10px] text-terminal-muted sm:px-3.5">
          Collapsed · click header to expand · state {state}
        </p>
      )}
    </section>
  );
}

export function EnvelopeMeta({
  what,
  why,
  dataUsed,
  unconfirmed,
  note,
  runId,
}: {
  what?: string;
  why?: string;
  dataUsed?: Record<string, unknown>;
  unconfirmed?: string[];
  note?: string;
  runId?: string;
}) {
  if (!what && !why) return null;
  return (
    <div className="space-y-1.5 rounded border border-terminal-border/80 bg-[#0a0d11]/60 px-2.5 py-2 text-xs">
      {what ? (
        <p>
          <span className="font-mono text-[10px] uppercase text-terminal-muted">What · </span>
          {what}
        </p>
      ) : null}
      {why ? (
        <p>
          <span className="font-mono text-[10px] uppercase text-terminal-muted">Why · </span>
          {why}
        </p>
      ) : null}
      {dataUsed ? (
        <p className="font-mono text-[10px] text-terminal-muted">
          Data used · {summarizeDataUsed(dataUsed)}
        </p>
      ) : null}
      {unconfirmed?.length ? (
        <ul className="list-disc space-y-0.5 pl-4 text-terminal-wait">
          {unconfirmed.slice(0, 5).map((u) => (
            <li key={u}>{u}</li>
          ))}
        </ul>
      ) : null}
      {note ? <p className="text-terminal-muted">{note}</p> : null}
      {runId ? (
        <p className="font-mono text-[10px] text-terminal-muted">run {runId.slice(0, 8)}…</p>
      ) : null}
    </div>
  );
}

function summarizeDataUsed(data: Record<string, unknown>): string {
  return Object.entries(data)
    .slice(0, 8)
    .map(([k, v]) => {
      if (v == null) return `${k}=—`;
      if (typeof v === "object") return `${k}={…}`;
      const raw = String(v);
      const safe =
        raw.includes("/") || raw.includes("\\") ? safePathLabel(raw) : raw;
      return `${k}=${safe}`;
    })
    .join(" · ");
}

export function KvGrid({
  rows,
}: {
  rows: { k: string; v: ReactNode; hint?: string }[];
}) {
  return (
    <dl className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
      {rows.map((r) => (
        <div key={r.k} className="rounded border border-terminal-border/70 px-2 py-1.5">
          <dt className="font-mono text-[9px] uppercase tracking-wider text-terminal-muted">
            {r.k}
          </dt>
          <dd className="mt-0.5 font-mono text-sm tabular-nums text-terminal-text">{r.v}</dd>
          {r.hint ? <p className="mt-0.5 text-[10px] text-terminal-muted">{r.hint}</p> : null}
        </div>
      ))}
    </dl>
  );
}
