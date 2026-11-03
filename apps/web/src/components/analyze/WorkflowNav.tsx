"use client";

import { StatusBadge } from "@/components/ui/StatusBadge";
import type { StageState } from "@/components/analyze/StageCard";
import type { WorkflowStageId } from "@/lib/analyze/constants";

const STEPS: { id: WorkflowStageId; short: string }[] = [
  { id: "research", short: "1 Research" },
  { id: "news", short: "2 News" },
  { id: "analyst", short: "3 Analyst" },
  { id: "entry", short: "4 Entry" },
  { id: "exit", short: "5 Exit" },
  { id: "budget", short: "6 Size" },
  { id: "risk", short: "7 Risk" },
  { id: "timemachine", short: "8 TM" },
  { id: "alerts", short: "9 Alerts" },
  { id: "congress", short: "10 CD" },
  { id: "tickets", short: "11 TK" },
];

function tone(state: StageState) {
  if (state === "completed") return "pass" as const;
  if (state === "blocked" || state === "stale") return "block" as const;
  if (state === "running" || state === "waiting" || state === "ready") return "wait" as const;
  return "muted" as const;
}

export function WorkflowNav({
  states,
  activeId,
  onSelect,
  visible,
}: {
  states: Record<WorkflowStageId, StageState>;
  activeId?: WorkflowStageId | null;
  onSelect: (id: WorkflowStageId) => void;
  visible: (id: WorkflowStageId) => boolean;
}) {
  return (
    <nav
      aria-label="Workflow stages"
      className="sticky top-0 z-20 -mx-1 border-b border-terminal-border/80 bg-terminal-bg/95 px-1 py-2 backdrop-blur-sm"
    >
      <ol className="flex gap-1.5 overflow-x-auto pb-0.5">
        {STEPS.filter((s) => visible(s.id)).map((s) => {
          const st = states[s.id];
          const active = activeId === s.id;
          return (
            <li key={s.id} className="shrink-0">
              <button
                type="button"
                onClick={() => onSelect(s.id)}
                className={`flex items-center gap-1.5 rounded border px-2 py-1.5 transition-colors ${
                  active
                    ? "border-terminal-pass/50 bg-terminal-pass/10"
                    : "border-terminal-border bg-terminal-panel/60 hover:border-terminal-muted"
                }`}
              >
                <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-text">
                  {s.short}
                </span>
                <StatusBadge tone={tone(st)}>{st}</StatusBadge>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
