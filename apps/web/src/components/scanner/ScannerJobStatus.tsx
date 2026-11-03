"use client";

import { StatusBadge } from "@/components/ui/StatusBadge";
import type { JobSummary } from "@/lib/api/types";
import { formatDurationMs, formatTimestamp } from "@/lib/format";
import { isTerminalStatus } from "@/hooks/useJobPoller";

function toneFor(status: string) {
  if (status === "completed") return "pass" as const;
  if (status === "queued" || status === "running") return "wait" as const;
  return "block" as const;
}

export function ScannerJobStatus({
  job,
  onCancel,
  cancelling,
}: {
  job: JobSummary | null;
  onCancel: () => void;
  cancelling?: boolean;
}) {
  if (!job) {
    return (
      <div className="rounded border border-dashed border-terminal-border px-3 py-2 font-mono text-xs text-terminal-muted">
        No active scanner job
      </div>
    );
  }

  const active = !isTerminalStatus(job.status);

  return (
    <div className="rounded border border-terminal-border bg-terminal-panel/50 px-3 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge tone={toneFor(job.status)}>{job.status}</StatusBadge>
        <span className="font-mono text-xs text-terminal-text">{job.kind}</span>
        <span className="font-mono text-[10px] text-terminal-muted">
          id {job.id.slice(0, 8)}…
        </span>
        {active ? (
          <button
            type="button"
            onClick={onCancel}
            disabled={cancelling || job.cancel_requested}
            className="ml-auto rounded border border-terminal-block/40 px-2 py-1 font-mono text-[10px] uppercase tracking-wider text-terminal-block hover:bg-terminal-block/10 disabled:opacity-40"
          >
            {job.cancel_requested || cancelling ? "Cancel requested…" : "Cancel scan"}
          </button>
        ) : null}
      </div>
      <dl className="mt-2 grid gap-1 font-mono text-[10px] text-terminal-muted sm:grid-cols-3">
        <div>created {formatTimestamp(job.created_at)}</div>
        <div>started {formatTimestamp(job.started_at)}</div>
        <div>
          {isTerminalStatus(job.status)
            ? `finished ${formatTimestamp(job.finished_at)} · ${formatDurationMs(job.duration_ms)}`
            : "in progress — not completed"}
        </div>
      </dl>
      {job.error && typeof job.error === "object" && "message" in job.error ? (
        <p className="mt-2 text-xs text-terminal-block">
          {String((job.error as { message?: string }).message)}
        </p>
      ) : null}
      {job.warnings?.length ? (
        <p className="mt-1 text-[11px] text-terminal-muted">{job.warnings[0]}</p>
      ) : null}
    </div>
  );
}
