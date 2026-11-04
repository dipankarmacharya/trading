import { AGENT_SUGGESTED_PROMPTS } from "@/lib/agent/prompts";

export function AgentSuggestedPrompts({
  onSelect,
  disabled,
}: {
  onSelect: (message: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-2">
      <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
        Suggested questions
      </p>
      <div className="flex flex-wrap gap-2">
        {AGENT_SUGGESTED_PROMPTS.map((p) => (
          <button
            key={p.id}
            type="button"
            disabled={disabled}
            title={p.hint}
            onClick={() => onSelect(p.message)}
            className="rounded border border-terminal-border bg-terminal-panel px-2.5 py-1.5 text-left text-xs text-terminal-text transition-colors hover:border-terminal-pass/40 hover:bg-white/[0.04] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <span className="block font-medium">{p.label}</span>
            <span className="mt-0.5 block max-w-[14rem] truncate text-[10px] text-terminal-muted">
              {p.hint}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
