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
  return (
    <div className="flex flex-col gap-3 rounded border border-terminal-border bg-terminal-panel px-3 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone="pass">Research only</StatusBadge>
          <StatusBadge tone={mode === "offline_fixture" ? "wait" : "neutral"}>
            {modeLabel(mode)}
          </StatusBadge>
          {boundSymbol ? (
            <StatusBadge tone="neutral">Symbol {boundSymbol}</StatusBadge>
          ) : (
            <StatusBadge tone="muted">No symbol bound</StatusBadge>
          )}
          {researchSaved ? (
            <StatusBadge tone="pass">Saved research</StatusBadge>
          ) : (
            <StatusBadge tone="muted">No saved research</StatusBadge>
          )}
          {restored ? (
            <StatusBadge tone="wait">Restored · not live</StatusBadge>
          ) : null}
          {connectionLabel ? (
            <StatusBadge tone="neutral">{connectionLabel}</StatusBadge>
          ) : null}
          {provider?.provider ? (
            <StatusBadge
              tone={
                provider.provider === "openai" && provider.available
                  ? "pass"
                  : provider.available === false
                    ? "wait"
                    : "muted"
              }
              title={provider.note || undefined}
            >
              {provider.provider === "openai" ? "OpenAI" : provider.provider}
              {provider.model ? ` · ${provider.model}` : ""}
              {provider.api ? ` · ${provider.api}` : ""}
            </StatusBadge>
          ) : null}
        </div>
        <p className="truncate font-mono text-[10px] text-terminal-muted">
          Chat {sessionId || "—"} · Approve / submit / fills stay blocked
          {provider?.has_api_key != null
            ? ` · credentials=${provider.has_api_key ? "configured" : "missing"}`
            : ""}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5 font-mono text-[10px] text-terminal-muted">
          Chats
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
                {(c.title || "Research chat").slice(0, 42)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5 font-mono text-[10px] text-terminal-muted">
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
          className="rounded border border-terminal-border px-2.5 py-1.5 text-xs text-terminal-muted hover:text-terminal-text disabled:opacity-50"
          disabled={busy}
          onClick={onNewChat}
        >
          New chat
        </button>
        <button
          type="button"
          className="rounded border border-terminal-border px-2.5 py-1.5 text-xs text-terminal-muted hover:text-terminal-text disabled:opacity-50"
          disabled={busy}
          onClick={onRetrySession}
        >
          Reconnect
        </button>
        <button
          type="button"
          className="rounded border border-terminal-wait/40 bg-terminal-wait/10 px-2.5 py-1.5 text-xs text-terminal-wait hover:bg-terminal-wait/20 disabled:opacity-50"
          disabled={busy || !sessionId}
          onClick={onReset}
        >
          Reset chat
        </button>
      </div>
    </div>
  );
}
