import { StatusBadge, availabilityTone } from "@/components/ui/StatusBadge";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { PageHeader } from "@/components/ui/PageHeader";
import {
  availabilityLabel,
  type NavAvailability,
} from "@/lib/nav";

export function ComingSoonPage({
  title,
  availability,
  summary,
  beginner,
  apiNote,
}: {
  title: string;
  availability: NavAvailability;
  summary: string;
  beginner: string;
  apiNote?: string;
}) {
  return (
    <div className="space-y-5">
      <PageHeader
        title={title}
        subtitle={summary}
        badges={
          <StatusBadge tone={availabilityTone(availability)}>
            {availabilityLabel(availability)}
          </StatusBadge>
        }
      />

      <div className="rounded border border-terminal-border bg-terminal-panel px-4 py-6">
        <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-wait">
          Phase 2.1 — shell only
        </p>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-terminal-text">
          {availability === "api_ready"
            ? "The FastAPI backend for this area exists, but interactive UI is intentionally deferred. No fake scan results or trade signals are shown."
            : "This tool is not wrapped as a Phase 1 core API yet. The page is reserved so navigation stays complete — it is not marked operational."}
        </p>
        {apiNote ? (
          <p className="mt-3 font-mono text-xs text-terminal-muted">{apiNote}</p>
        ) : null}
      </div>

      <BeginnerGuide>
        <p>{beginner}</p>
      </BeginnerGuide>
    </div>
  );
}
