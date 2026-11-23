"use client";

import { useState } from "react";
import { AGENT_SUGGESTED_PROMPTS } from "@/lib/agent/prompts";

const FIRST = 6;

export function AgentSuggestedPrompts({
  onSelect,
  disabled,
}: {
  onSelect: (message: string) => void;
  disabled?: boolean;
}) {
  const [all, setAll] = useState(false);
  const list = all ? AGENT_SUGGESTED_PROMPTS : AGENT_SUGGESTED_PROMPTS.slice(0, FIRST);
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-terminal-muted">Try asking</p>
      <div className="flex flex-wrap gap-2">
        {list.map((p) => (
          <button
            key={p.id}
            type="button"
            disabled={disabled}
            title={p.hint}
            onClick={() => onSelect(p.message)}
            className="rounded-lg border border-terminal-border bg-terminal-panel px-3 py-2 text-left text-sm text-terminal-text transition-colors hover:border-accent/50 hover:bg-white/[0.04] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <span className="block font-medium">{p.label}</span>
            <span className="mt-0.5 block max-w-[16rem] truncate text-xs text-terminal-muted">
              {p.hint}
            </span>
          </button>
        ))}
        {AGENT_SUGGESTED_PROMPTS.length > FIRST ? (
          <button
            type="button"
            onClick={() => setAll((v) => !v)}
            className="self-center px-2 text-sm text-accent hover:underline"
          >
            {all ? "Fewer ideas" : `More ideas (${AGENT_SUGGESTED_PROMPTS.length - FIRST})`}
          </button>
        ) : null}
      </div>
    </div>
  );
}
