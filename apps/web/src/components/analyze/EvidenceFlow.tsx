"use client";

import { StatusBadge } from "@/components/ui/StatusBadge";
import type { StageState } from "@/components/analyze/StageCard";
import type { WorkflowStageId } from "@/lib/analyze/constants";

export type EvidenceItem = {
  id: WorkflowStageId | "timemachine";
  label: string;
  state: StageState;
  result: string;
  source: string;
  asOf: string;
  rule: string;
  missing: string;
  runId?: string | null;
};

export function EvidenceFlow({
  items,
  compact = false,
}: {
  items: EvidenceItem[];
  compact?: boolean;
}) {
  return (
    <section className="rounded border border-terminal-border bg-terminal-panel/30 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
          Evidence flow
        </h2>
        <p className="text-[10px] text-terminal-muted">
          Original tool results only — no confidence score.
        </p>
      </div>
      <div
        className={`mt-2 grid gap-2 ${
          compact ? "sm:grid-cols-2 lg:grid-cols-3" : "md:grid-cols-2 xl:grid-cols-3"
        }`}
      >
        {items.map((item) => (
          <article
            key={item.id}
            className="rounded border border-terminal-border/80 bg-[#0a0d11]/40 px-2.5 py-2"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-mono text-[11px] text-terminal-text">{item.label}</h3>
              <StatusBadge
                tone={
                  item.state === "completed"
                    ? "pass"
                    : item.state === "blocked" || item.state === "stale"
                      ? "block"
                      : item.state === "ready" || item.state === "waiting" || item.state === "running"
                        ? "wait"
                        : "muted"
                }
              >
                {item.state}
              </StatusBadge>
            </div>
            <dl className="mt-1.5 space-y-0.5 text-[11px] text-terminal-muted">
              <div>
                <span className="text-terminal-muted/80">Result · </span>
                <span className="text-terminal-text">{item.result}</span>
              </div>
              <div className="truncate">
                <span className="text-terminal-muted/80">Source · </span>
                {item.source}
              </div>
              {!compact ? (
                <>
                  <div>
                    <span className="text-terminal-muted/80">As-of · </span>
                    {item.asOf}
                  </div>
                  <div>
                    <span className="text-terminal-muted/80">Rule · </span>
                    {item.rule}
                  </div>
                  <div>
                    <span className="text-terminal-muted/80">Missing · </span>
                    {item.missing}
                  </div>
                </>
              ) : (
                <div className="truncate">
                  <span className="text-terminal-muted/80">As-of · </span>
                  {item.asOf}
                </div>
              )}
              {item.runId ? (
                <div className="font-mono text-[10px]">
                  <span className="text-terminal-muted/80">Run · </span>
                  {item.runId}
                </div>
              ) : null}
            </dl>
          </article>
        ))}
      </div>
    </section>
  );
}
