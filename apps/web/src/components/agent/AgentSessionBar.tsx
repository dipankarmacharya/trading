import { StatusBadge } from "@/components/ui/StatusBadge";
import { modeLabel } from "@/lib/agent/format";
import type {
  AgentConversationListItem,
  AgentDataMode,
  AgentProviderHealth,
} from "@/lib/api/types";

export function AgentSessionBar({
  sessionId,
  mode,
  boundSymbol,
  provider,
  busy,
  connectionLabel,
  restored,
  researchSaved,
  conversations,
  onModeChange,
  onReset,
  onRetrySession,
  onNewChat,
  onOpenConversation,
}: {
  sessionId: string | null;
  mode: AgentDataMode;
  boundSymbol: string | null;
  provider: AgentProviderHealth | null;
  busy: boolean;
  connectionLabel?: string | null;
  restored?: boolean;
  researchSaved?: boolean;
  conversations: AgentConversationListItem[];
  onModeChange: (mode: AgentDataMode) => void;
  onReset: () => void;
  onRetrySession: () => void;
  onNewChat: () => void;
  onOpenConversation: (sessionId: string) => void;
}) {
  const engine =
    provider?.provider === "openai"
      ? `AI model${provider.model ? ` (${provider.model})` : ""}`
      : "Built-in rules (free, no AI costs)";
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-terminal-border bg-terminal-panel/70 px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone={mode === "offline_fixture" ? "wait" : "neutral"}>
            {modeLabel(mode)}
          </StatusBadge>
          {boundSymbol ? <StatusBadge tone="neutral">{`Talking about ${boundSymbol}`}</StatusBadge> : null}
          {researchSaved ? (
            <StatusBadge tone="pass" title="Follow-up questions can reuse earlier results in this chat">
              Remembers earlier results
            </StatusBadge>
          ) : null}
          {restored ? (
            <StatusBadge tone="wait" title="This chat was reopened — its results are from earlier, not live">
              Earlier chat
            </StatusBadge>
          ) : null}
          {connectionLabel ? <StatusBadge tone="neutral">{connectionLabel}</StatusBadge> : null}
        </div>
        <p
          className="text-xs text-terminal-muted"
          title={`${sessionId ? `Chat ${sessionId}` : ""}${provider?.note ? ` · ${provider.note}` : ""}`}
        >
          Answers come from the real tools · {engine} · it can&apos;t place orders
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5 text-xs text-terminal-muted">
          Chat
          <select
            className="field max-w-[14rem]"
            value={sessionId || ""}
            disabled={busy}
            aria-label="Open conversation"
            onChange={(e) => {
              const next = e.target.value;
              if (next && next !== sessionId) onOpenConversation(next);
            }}
          >
            {!sessionId ? <option value="">Select chat…</option> : null}
            {sessionId &&
            !conversations.some((c) => c.session_id === sessionId) ? (
              <option value={sessionId}>Current chat</option>
            ) : null}
            {conversations.map((c) => (
              <option key={c.session_id} value={c.session_id}>
                {(c.title || "New chat").slice(0, 42)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-xs text-terminal-muted">
          Data
          <select
            className="field max-w-[15rem]"
            value={mode}
            disabled={busy}
            aria-label="Data mode"
            onChange={(e) => onModeChange(e.target.value as AgentDataMode)}
          >
            <option value="offline_fixture">Classroom (example data)</option>
            <option value="live_research">Today&apos;s market (live)</option>
          </select>
        </label>
        <button
          type="button"
          className="btn-secondary px-3 py-1.5 text-xs"
          disabled={busy}
          onClick={onNewChat}
        >
          New chat
        </button>
        <button
          type="button"
          className="rounded-md px-2 py-1.5 text-xs text-terminal-muted hover:text-terminal-text disabled:opacity-50"
          disabled={busy}
          onClick={onRetrySession}
          title="Use this if the assistant stops responding"
        >
          Reconnect
        </button>
        <button
          type="button"
          className="rounded-md px-2 py-1.5 text-xs text-terminal-muted hover:text-terminal-block disabled:opacity-50"
          disabled={busy || !sessionId}
          onClick={onReset}
        >
          Clear chat
        </button>
      </div>
    </div>
  );
}
