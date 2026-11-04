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
  AgentDataMode,
  AgentProviderHealth,
  AgentTurn,
} from "@/lib/api/types";

function nowIso(): string {
  return new Date().toISOString();
}

function uid(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 10)}`;
}

function clockForMode(mode: AgentDataMode): string | null {
  return mode === "offline_fixture" ? OFFLINE_CLASSROOM_CLOCK : null;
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
        return null;
      }
      const sid = result.data.session.session_id;
      setSessionId(sid);
      setBoundSymbol(result.data.session.bound_symbol || null);
      setMode(
        (result.data.session.mode as AgentDataMode) || nextMode,
      );
      setBooting(false);
      if (opts?.announce) {
        pushSystem(
          `New session · ${modeLabel(nextMode)}${
            clock ? ` · clock ${clock}` : ""
          }. Previous messages cleared.`,
          nextMode === "live_research" ? "warn" : "info",
        );
      }
      return sid;
    },
    [pushSystem],
  );

  const refreshProvider = useCallback(async () => {
    const res = await api.agentProvider();
    if (res.ok) {
      setProvider(res.data.health || null);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      await refreshProvider();
      if (cancelled) return;
      await createSession("offline_fixture");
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

      // Offline scan uses morning classroom clock when still in fixture mode
      if (
        mode === "offline_fixture" &&
        /scan|breakout/i.test(text) &&
        !/analy/i.test(text)
      ) {
        // Rebind session clock for scan if needed — message body is enough for intent;
        // clock_now already set on session. No frontend fabrication.
        void OFFLINE_SCAN_CLOCK;
      }

      const result = await api.agentSendMessage(
        sid,
        text,
        { signal: controller.signal },
      );

      if (gen !== requestGen.current) {
        return; // stale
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
          pushSystem("Session expired. Creating a new one…", "warn");
          await createSession(mode, { announce: true });
        }
        return;
      }

      const turn: AgentTurn = result.data.turn;
      setBoundSymbol(turn.bound_symbol || null);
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
    },
    [busy, createSession, mode, pushSystem],
  );

  const handleReset = useCallback(async () => {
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
    await createSession(mode, { announce: true });
    await refreshProvider();
  }, [createSession, mode, refreshProvider]);

  const handleModeChange = useCallback(
    async (next: AgentDataMode) => {
      if (next === mode) return;
      abortRef.current?.abort();
      requestGen.current += 1;
      setBusy(false);
      setMessages([]);
      setDraft("");
      setBoundSymbol(null);
      setMode(next);
      pushSystem(
        next === "live_research"
          ? "Switched to LIVE research mode. Fresh session — prior classroom numbers do not carry over."
          : "Switched to OFFLINE classroom mode. Fresh session with historical fixture clock.",
        "warn",
      );
      await createSession(next);
      await refreshProvider();
    },
    [createSession, mode, pushSystem, refreshProvider],
  );

  const handleReconnect = useCallback(async () => {
    abortRef.current?.abort();
    requestGen.current += 1;
    setBusy(false);
    setMessages([]);
    await refreshProvider();
    await createSession(mode, { announce: true });
  }, [createSession, mode, refreshProvider]);

  return (
    <div className="flex min-h-[calc(100vh-5.5rem)] flex-col gap-4">
      <PageHeader
        title="AI Research Agent"
        subtitle="Ask plain-English research questions. Tools run on the backend; numbers come from the original engines — never invented in the browser."
        badges={
          <>
            <StatusBadge tone="pass">Phase 6.5</StatusBadge>
            <StatusBadge tone="wait">Deterministic router</StatusBadge>
          </>
        }
      />

      <AgentSessionBar
        sessionId={sessionId}
        mode={mode}
        boundSymbol={boundSymbol}
        provider={provider}
        busy={busy || booting}
        onModeChange={handleModeChange}
        onReset={() => void handleReset()}
        onRetrySession={() => void handleReconnect()}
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

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded border border-terminal-border bg-[#0c1016]">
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
              ? "e.g. Analyze TSLA using the historical fixture…"
              : "e.g. Ask for a symbol in live research (no invented prices)…"
          }
        />
      </div>
    </div>
  );
}
