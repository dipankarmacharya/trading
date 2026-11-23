"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AgentComposer } from "@/components/agent/AgentComposer";
import {
  AgentMessageList,
  type ChatMessage,
} from "@/components/agent/AgentMessageList";
import { AgentSessionBar } from "@/components/agent/AgentSessionBar";
import { AgentSuggestedPrompts } from "@/components/agent/AgentSuggestedPrompts";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import {
  OFFLINE_CLASSROOM_CLOCK,
  OFFLINE_SCAN_CLOCK,
} from "@/lib/agent/prompts";
import { modeLabel } from "@/lib/agent/format";
import type {
  AgentConversationListItem,
  AgentDataMode,
  AgentHistoryMessage,
  AgentProviderHealth,
  AgentResumeResponse,
  AgentTurn,
} from "@/lib/api/types";

const MODE_KEY = "traderos.agent.mode";
const sessionKey = (mode: AgentDataMode) =>
  `traderos.agent.activeSession.${mode}`;

function nowIso(): string {
  return new Date().toISOString();
}

function uid(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 10)}`;
}

function clockForMode(mode: AgentDataMode): string | null {
  return mode === "offline_fixture" ? OFFLINE_CLASSROOM_CLOCK : null;
}

function readStoredMode(): AgentDataMode {
  if (typeof window === "undefined") return "offline_fixture";
  const raw = window.localStorage.getItem(MODE_KEY);
  return raw === "live_research" ? "live_research" : "offline_fixture";
}

function readStoredSession(mode: AgentDataMode): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(sessionKey(mode));
}

function writeStoredSession(mode: AgentDataMode, sessionId: string | null) {
  if (typeof window === "undefined") return;
  if (sessionId) window.localStorage.setItem(sessionKey(mode), sessionId);
  else window.localStorage.removeItem(sessionKey(mode));
}

function historyToChatMessages(
  rows: AgentHistoryMessage[],
): ChatMessage[] {
  const out: ChatMessage[] = [];
  for (const row of rows) {
    const at = nowIso();
    if (row.role === "user") {
      out.push({
        id: uid("usr"),
        role: "user",
        text: row.content || "",
        at,
      });
    } else if (row.role === "assistant") {
      const turn = (row.turn as AgentTurn | null | undefined) || null;
      out.push({
        id: uid("asst"),
        role: "assistant",
        text: row.content || turn?.answer_markdown || "",
        at,
        turn,
      });
    }
  }
  return out;
}

export function AgentWorkbench() {
  const [mode, setMode] = useState<AgentDataMode>("offline_fixture");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [boundSymbol, setBoundSymbol] = useState<string | null>(null);
  const [provider, setProvider] = useState<AgentProviderHealth | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);
  const [booting, setBooting] = useState(true);
  const [restored, setRestored] = useState(false);
  const [researchSaved, setResearchSaved] = useState(false);
  const [connectionLabel, setConnectionLabel] = useState<string | null>(null);
  const [conversations, setConversations] = useState<
    AgentConversationListItem[]
  >([]);

  const abortRef = useRef<AbortController | null>(null);
  const requestGen = useRef(0);
  const sessionIdRef = useRef<string | null>(null);

  useEffect(() => {
    sessionIdRef.current = sessionId;
  }, [sessionId]);

  const pushSystem = useCallback(
    (text: string, tone: "info" | "warn" | "error" = "info") => {
      setMessages((prev) => [
        ...prev,
        { id: uid("sys"), role: "system", text, at: nowIso(), tone },
      ]);
    },
    [],
  );

  const refreshProvider = useCallback(async () => {
    const res = await api.agentProvider();
    if (res.ok) {
      setProvider(res.data.health || null);
    }
  }, []);

  const refreshConversations = useCallback(async (forMode: AgentDataMode) => {
    const res = await api.agentListConversations({ mode: forMode, limit: 30 });
    if (res.ok) {
      setConversations(res.data.conversations || []);
    }
  }, []);

  const applyResumePayload = useCallback(
    (payload: AgentResumeResponse, opts?: { announce?: boolean }) => {
      const sid = payload.session.session_id;
      const nextMode = (payload.session.mode as AgentDataMode) || mode;
      setSessionId(sid);
      setBoundSymbol(payload.session.bound_symbol || null);
      setMode(nextMode);
      writeStoredSession(nextMode, sid);
      if (typeof window !== "undefined") {
        window.localStorage.setItem(MODE_KEY, nextMode);
      }
      const chat = historyToChatMessages(payload.messages || []);
      setMessages(chat);
      const epCount = payload.research_memory?.episode_count || 0;
      setResearchSaved(epCount > 0);
      setRestored(Boolean(payload.recovery?.restored || payload.session.restored_from_disk));
      setConnectionLabel(
        payload.recovery?.restored
          ? "Restored from saved chat"
          : "Connected",
      );
      if (opts?.announce && payload.recovery?.warnings?.length) {
        pushSystem(
          `Restored research is not live market eligibility. ${payload.recovery.warnings[0]}`,
          "warn",
        );
      }
      return sid;
    },
    [mode, pushSystem],
  );

  const createSession = useCallback(
    async (nextMode: AgentDataMode, opts?: { announce?: boolean }) => {
      setBooting(true);
      setBootError(null);
      const clock = clockForMode(nextMode);
      const result = await api.agentCreateSession({
        mode: nextMode,
        clock_now: clock,
      });
      if (!result.ok) {
        setBootError(result.error.message);
        setSessionId(null);
        setBooting(false);
        setConnectionLabel("Disconnected");
        return null;
      }
      const sid = result.data.session.session_id;
      setSessionId(sid);
      setBoundSymbol(result.data.session.bound_symbol || null);
      setMode(
        (result.data.session.mode as AgentDataMode) || nextMode,
      );
      writeStoredSession(nextMode, sid);
      if (typeof window !== "undefined") {
        window.localStorage.setItem(MODE_KEY, nextMode);
      }
      setMessages([]);
      setResearchSaved(false);
      setRestored(false);
      setConnectionLabel("New chat");
      setBooting(false);
      if (opts?.announce) {
        pushSystem(
          `New chat · ${modeLabel(nextMode)}${
            clock ? ` · clock ${clock}` : ""
          }.`,
          nextMode === "live_research" ? "warn" : "info",
        );
      }
      await refreshConversations(nextMode);
      return sid;
    },
    [pushSystem, refreshConversations],
  );

  const resumeSession = useCallback(
    async (sid: string, opts?: { announce?: boolean }) => {
      setBooting(true);
      setBootError(null);
      const result = await api.agentResumeSession(sid);
      if (!result.ok) {
        setBooting(false);
        return null;
      }
      applyResumePayload(result.data, opts);
      setBooting(false);
      await refreshConversations(
        (result.data.session.mode as AgentDataMode) || mode,
      );
      return sid;
    },
    [applyResumePayload, mode, refreshConversations],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      await refreshProvider();
      if (cancelled) return;
      const initialMode = readStoredMode();
      setMode(initialMode);
      const stored = readStoredSession(initialMode);
      if (stored) {
        const resumed = await resumeSession(stored, { announce: true });
        if (cancelled) return;
        if (resumed) return;
        writeStoredSession(initialMode, null);
      }
      await createSession(initialMode);
    })();
    return () => {
      cancelled = true;
      abortRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- boot once
  }, []);

  const sendMessage = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || busy) return;

      let sid = sessionIdRef.current;
      if (!sid) {
        sid = await createSession(mode);
        if (!sid) {
          pushSystem(
            "Could not create a session. Check that the API is running on 127.0.0.1:8000.",
            "error",
          );
          return;
        }
      }

      const gen = ++requestGen.current;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const userMsg: ChatMessage = {
        id: uid("usr"),
        role: "user",
        text,
        at: nowIso(),
      };
      const pendingId = uid("asst");
      setMessages((prev) => [
        ...prev,
        userMsg,
        {
          id: pendingId,
          role: "assistant",
          text: "",
          at: nowIso(),
          turn: null,
          pending: true,
        },
      ]);
      setDraft("");
      setBusy(true);

      if (
        mode === "offline_fixture" &&
        /scan|breakout/i.test(text) &&
        !/analy/i.test(text)
      ) {
        void OFFLINE_SCAN_CLOCK;
      }

      const result = await api.agentSendMessage(
        sid,
        text,
        { signal: controller.signal },
      );

      if (gen !== requestGen.current) {
        return;
      }

      setBusy(false);

      if (!result.ok) {
        const errText =
          result.error.code === "aborted"
            ? "Request cancelled."
            : result.error.message;
        setMessages((prev) =>
          prev.map((m) =>
            m.id === pendingId && m.role === "assistant"
              ? {
                  ...m,
                  pending: false,
                  text: "",
                  error: errText,
                  turn: null,
                }
              : m,
          ),
        );
        if (result.error.code === "unknown_session" || result.error.status === 404) {
          pushSystem(
            "Saved chat not found on the server. Trying to restore or start a new chat…",
            "warn",
          );
          const stored = readStoredSession(mode);
          if (stored) {
            const ok = await resumeSession(stored);
            if (ok) {
              setConnectionLabel("Restored after disconnect");
              return;
            }
          }
          await createSession(mode, { announce: true });
        }
        return;
      }

      const turn: AgentTurn = result.data.turn;
      setBoundSymbol(turn.bound_symbol || null);
      setConnectionLabel("Connected");
      if (
        turn.playbook_result ||
        turn.reused_research ||
        turn.research_episode_id
      ) {
        setResearchSaved(true);
      }
      setMessages((prev) =>
        prev.map((m) =>
          m.id === pendingId && m.role === "assistant"
            ? {
                ...m,
                pending: false,
                text: turn.answer_markdown || "",
                turn,
                error:
                  !turn.answer_markdown && turn.errors?.length
                    ? turn.errors.join("; ")
                    : undefined,
              }
            : m,
        ),
      );
      void refreshConversations(mode);
    },
    [
      busy,
      createSession,
      mode,
      pushSystem,
      refreshConversations,
      resumeSession,
    ],
  );

  const handleReset = useCallback(async () => {
    if (
      typeof window !== "undefined" &&
      !window.confirm(
        "Clear this chat’s messages and saved research evidence? This cannot be undone.",
      )
    ) {
      return;
    }
    abortRef.current?.abort();
    requestGen.current += 1;
    setBusy(false);
    const sid = sessionIdRef.current;
    if (sid) {
      await api.agentResetSession(sid);
    }
    setMessages([]);
    setBoundSymbol(null);
    setDraft("");
    setResearchSaved(false);
    setRestored(false);
    setConnectionLabel("Chat reset");
    pushSystem("Chat cleared. Same chat id — prior research evidence removed.", "warn");
    await refreshProvider();
    await refreshConversations(mode);
  }, [mode, pushSystem, refreshConversations, refreshProvider]);

  const handleNewChat = useCallback(async () => {
    abortRef.current?.abort();
    requestGen.current += 1;
    setBusy(false);
    setDraft("");
    await createSession(mode, { announce: true });
  }, [createSession, mode]);

  const handleOpenConversation = useCallback(
    async (nextId: string) => {
      if (!nextId || nextId === sessionIdRef.current) return;
      abortRef.current?.abort();
      requestGen.current += 1;
      setBusy(false);
      const ok = await resumeSession(nextId, { announce: true });
      if (!ok) {
        pushSystem("Could not open that chat.", "error");
      }
    },
    [pushSystem, resumeSession],
  );

  const handleModeChange = useCallback(
    async (next: AgentDataMode) => {
      if (next === mode) return;
      abortRef.current?.abort();
      requestGen.current += 1;
      setBusy(false);
      setDraft("");
      // Keep prior mode’s active session id; do not merge evidence across modes.
      writeStoredSession(mode, sessionIdRef.current);
      setMode(next);
      if (typeof window !== "undefined") {
        window.localStorage.setItem(MODE_KEY, next);
      }
      pushSystem(
        next === "live_research"
          ? "Switched to LIVE research mode. Classroom research stays in its own chats."
          : "Switched to OFFLINE classroom mode. Live research chats stay separate.",
        "warn",
      );
      const stored = readStoredSession(next);
      if (stored) {
        const ok = await resumeSession(stored);
        if (ok) {
          await refreshProvider();
          return;
        }
        writeStoredSession(next, null);
      }
      await createSession(next);
      await refreshProvider();
    },
    [createSession, mode, pushSystem, refreshProvider, resumeSession],
  );

  const handleReconnect = useCallback(async () => {
    abortRef.current?.abort();
    requestGen.current += 1;
    setBusy(false);
    await refreshProvider();
    const sid = sessionIdRef.current || readStoredSession(mode);
    if (sid) {
      const ok = await resumeSession(sid, { announce: true });
      if (ok) {
        setConnectionLabel("Reconnected");
        return;
      }
    }
    await createSession(mode, { announce: true });
  }, [createSession, mode, refreshProvider, resumeSession]);

  return (
    <div className="flex min-h-[calc(100vh-5.5rem)] flex-col gap-4">
      <PageHeader
        title="Ask the Assistant"
        subtitle="Ask anything in plain English — like “Analyze TSLA and explain it simply”. It runs the real tools and only reports numbers they return."
        badges={
          <>
            <StatusBadge tone="pass">Phase 6.5</StatusBadge>
            <StatusBadge tone="wait">Deterministic router</StatusBadge>
            <StatusBadge tone="pass">Persistent chats</StatusBadge>
          </>
        }
      />

      <AgentSessionBar
        sessionId={sessionId}
        mode={mode}
        boundSymbol={boundSymbol}
        provider={provider}
        busy={busy || booting}
        connectionLabel={connectionLabel}
        restored={restored}
        researchSaved={researchSaved}
        conversations={conversations}
        onModeChange={handleModeChange}
        onReset={() => void handleReset()}
        onRetrySession={() => void handleReconnect()}
        onNewChat={() => void handleNewChat()}
        onOpenConversation={(id) => void handleOpenConversation(id)}
      />

      {bootError ? (
        <div
          className="rounded border border-terminal-block/40 bg-terminal-block/10 px-3 py-2 text-sm text-terminal-block"
          role="alert"
        >
          <p className="font-medium">Could not start agent session</p>
          <p className="mt-1 text-xs">{bootError}</p>
          <button
            type="button"
            className="mt-2 rounded border border-terminal-block/50 px-2 py-1 text-xs"
            onClick={() => void handleReconnect()}
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-terminal-border bg-[#0f141c]">
        <AgentMessageList
          messages={messages}
          mode={mode}
          followUpsDisabled={busy || booting || !sessionId}
          onFollowUp={(msg) => void sendMessage(msg)}
        />
        <div className="border-t border-terminal-border px-3 py-3 sm:px-4">
          <AgentSuggestedPrompts
            disabled={busy || booting || !sessionId}
            onSelect={(msg) => void sendMessage(msg)}
          />
        </div>
        <AgentComposer
          value={draft}
          onChange={setDraft}
          onSubmit={() => void sendMessage(draft)}
          disabled={busy || booting || !sessionId}
          placeholder={
            mode === "offline_fixture"
              ? "Ask anything — e.g. “Plan a TSLA trade and explain it simply”"
              : "Ask about a stock — e.g. “Analyze AAPL and explain it simply”"
          }
        />
      </div>
    </div>
  );
}
