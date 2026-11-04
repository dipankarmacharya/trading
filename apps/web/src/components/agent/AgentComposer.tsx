"use client";

import { useEffect, useRef } from "react";

export function AgentComposer({
  value,
  onChange,
  onSubmit,
  disabled,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  disabled?: boolean;
  placeholder?: string;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!disabled) ref.current?.focus();
  }, [disabled]);

  return (
    <form
      className="flex flex-col gap-2 border-t border-terminal-border bg-[#0a0d11] p-3 sm:flex-row sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        if (!disabled) onSubmit();
      }}
    >
      <label className="sr-only" htmlFor="agent-message">
        Ask TraderOS Agent
      </label>
      <textarea
        id="agent-message"
        ref={ref}
        rows={2}
        value={value}
        disabled={disabled}
        placeholder={placeholder || "Ask a research question…"}
        className="field min-h-[2.75rem] flex-1 resize-y text-sm"
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            if (!disabled && value.trim()) onSubmit();
          }
        }}
      />
      <button
        type="submit"
        disabled={disabled || !value.trim()}
        className="shrink-0 rounded border border-terminal-pass/50 bg-terminal-pass/15 px-4 py-2 text-sm font-medium text-terminal-pass hover:bg-terminal-pass/25 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {disabled ? "Working…" : "Send"}
      </button>
    </form>
  );
}
