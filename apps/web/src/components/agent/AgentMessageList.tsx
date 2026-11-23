"use client";

import { useEffect, useRef } from "react";
import type { AgentTurn } from "@/lib/api/types";
import { AgentMarkdown } from "@/components/agent/AgentMarkdown";
import { AgentResearchCard } from "@/components/agent/AgentResearchCard";
import { AgentResearchWorkflowCard } from "@/components/agent/AgentResearchWorkflowCard";
import { AgentCompositePlanCard } from "@/components/agent/AgentCompositePlanCard";
import { AgentEvidencePanel } from "@/components/agent/AgentEvidencePanel";
import {
  extractResearchLevels,
  isHistoricalMode,
  isMarketResearchWorkflow,
  modeLabel,
  researchProvenanceLabel,
  researchDataFreshnessBadge,
  statusTone,
} from "@/lib/agent/format";
import { nextQuestionSuggestions } from "@/lib/agent/prompts";
import { StatusBadge } from "@/components/ui/StatusBadge";

export type ChatMessage =
  | {
      id: string;
      role: "user";
      text: string;
      at: string;
    }
  | {
      id: string;
      role: "assistant";
      text: string;
      at: string;
      turn: AgentTurn | null;
      error?: string;
      pending?: boolean;
    }
  | {
      id: string;
      role: "system";
      text: string;
      at: string;
      tone?: "info" | "warn" | "error";
    };

export function AgentMessageList({
  messages,
  mode,
  onFollowUp,
  followUpsDisabled,
}: {
  messages: ChatMessage[];
  mode?: string | null;
  onFollowUp?: (message: string) => void;
  followUpsDisabled?: boolean;
}) {
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  if (!messages.length) {
    return (
      <div className="flex flex-1 items-center justify-center px-4 py-12 text-center">
        <div className="max-w-md space-y-2">
          <p className="text-sm text-terminal-text">
            Ask TraderOS in plain English.
          </p>
          <p className="text-xs text-terminal-muted">
            Answers come from the original research engines — not invented
            prices. Start with a suggested question below, or type your own.
          </p>
          <p className="pt-1 text-[11px] text-terminal-muted">
            Current mode:{" "}
            <span className="text-terminal-text">
              {modeLabel(mode || "offline_fixture")}
            </span>
            . Classroom numbers are never current market prices.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div
      className="flex-1 space-y-3 overflow-y-auto px-3 py-4 sm:px-4"
      role="log"
      aria-live="polite"
      aria-relevant="additions"
    >
      {messages.map((m) => {
        if (m.role === "system") {
          const tone =
            m.tone === "error"
              ? "border-terminal-block/40 bg-terminal-block/10 text-terminal-block"
              : m.tone === "warn"
                ? "border-terminal-wait/40 bg-terminal-wait/10 text-terminal-wait"
                : "border-terminal-border bg-terminal-panel text-terminal-muted";
          return (
            <div
              key={m.id}
              className={`mx-auto max-w-2xl rounded border px-3 py-2 text-center text-xs ${tone}`}
            >
              {m.text}
            </div>
          );
        }

        if (m.role === "user") {
          return (
            <div key={m.id} className="flex justify-end">
              <div className="max-w-[90%] rounded-lg rounded-br-sm border border-terminal-pass/30 bg-terminal-pass/10 px-3 py-2 sm:max-w-[75%]">
                <p className="text-sm text-terminal-text whitespace-pre-wrap">
                  {m.text}
                </p>
                <p className="mt-1 font-mono text-[10px] text-terminal-muted">
                  You · {formatTime(m.at)}
                </p>
              </div>
            </div>
          );
        }

        const turn = m.turn;
        const workflow = turn ? isMarketResearchWorkflow(turn) : false;
        const memoryFollowup = Boolean(
          turn?.reused_research || turn?.answer_source === "research_memory"
        );
        const memoryUnavailable =
          turn?.answer_source === "research_memory_unavailable";
        const levels =
          turn && !workflow && !memoryFollowup
            ? extractResearchLevels(turn)
            : null;
        const historical = turn ? isHistoricalMode(turn.mode) : false;
        const liveMode = turn?.mode === "live_research";
        const provenance = turn ? researchProvenanceLabel(turn) : null;
        const isLastAssistant =
          !m.pending &&
          m.role === "assistant" &&
          messages[messages.length - 1]?.id === m.id;
        const followUps =
          isLastAssistant && turn && onFollowUp
            ? nextQuestionSuggestions({
                requestKind: turn.request_kind,
                status: turn.status,
                symbol: turn.requested_symbol || turn.bound_symbol,
                mode: turn.mode,
                selectedSymbols: (() => {
                  const pb = turn.playbook_result as
                    | {
                        symbols?: Array<{ symbol?: string }>;
                        selection?: { selected?: Array<{ symbol?: string }> };
                        counts?: {
                          tool_chains_completed?: number;
                          scanner_theses_confirmed?: number;
                        };
                      }
                    | null
                    | undefined;
                  const fromSymbols = (pb?.symbols || [])
                    .map((s) => s.symbol || "")
                    .filter(Boolean);
                  if (fromSymbols.length) return fromSymbols;
                  return (pb?.selection?.selected || [])
                    .map((s) => s.symbol || "")
                    .filter(Boolean);
                })(),
                toolChainsCompleted: (
                  turn.playbook_result as
                    | { counts?: { tool_chains_completed?: number } }
                    | null
                    | undefined
                )?.counts?.tool_chains_completed,
                thesesConfirmed: (
                  turn.playbook_result as
                    | { counts?: { scanner_theses_confirmed?: number } }
                    | null
                    | undefined
                )?.counts?.scanner_theses_confirmed,
              })
            : [];
        const workflowPartial =
          workflow &&
          (turn?.status === "PARTIAL" ||
            turn?.status === "COMPLETED_SCAN_ONLY" ||
            turn?.status === "CANNOT_VERIFY" ||
            !turn?.verified);

        return (
          <div key={m.id} className="flex justify-start">
            <div className="max-w-[95%] rounded-lg rounded-bl-sm border border-terminal-border bg-terminal-panel px-3 py-2.5 sm:max-w-[85%]">
              <div className="mb-2 flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-[10px] uppercase tracking-wider text-terminal-pass">
                  Agent
                </span>
                {m.pending ? (
                  <StatusBadge tone="wait">Working</StatusBadge>
                ) : null}
                {turn?.status ? (
                  <StatusBadge tone={statusTone(turn.status)}>
                    {turn.status}
                  </StatusBadge>
                ) : null}
                {turn && workflow ? (
                  <StatusBadge tone={workflowPartial ? "wait" : "pass"}>
                    {workflowPartial
                      ? "Partial research"
                      : "Analysis tools completed"}
                  </StatusBadge>
                ) : turn && memoryFollowup ? (
                  <StatusBadge tone="neutral">From saved report</StatusBadge>
                ) : turn && memoryUnavailable ? (
                  <StatusBadge tone="wait">No saved report yet</StatusBadge>
                ) : turn && turn.status === "PARTIAL" ? (
                  <StatusBadge tone="wait">
                    {turn.verified ? "Partial" : "Partial · Unverified"}
                  </StatusBadge>
                ) : turn && turn.status === "CANNOT_VERIFY" ? null : turn ? (
                  <StatusBadge tone={turn.verified ? "pass" : "wait"}>
                    {turn.verified ? "Verified" : "Unverified"}
                  </StatusBadge>
                ) : null}
                {provenance ? (
                  <StatusBadge tone="neutral">{provenance}</StatusBadge>
                ) : null}
                {turn?.research_report_id ? (
                  <StatusBadge tone="neutral">
                    {turn.research_report_id}
                  </StatusBadge>
                ) : null}
                {(() => {
                  const freshness = researchDataFreshnessBadge(turn);
                  if (!freshness) return null;
                  return (
                    <StatusBadge
                      tone={
                        freshness === "HISTORICAL"
                          ? "wait"
                          : freshness === "DELAYED"
                            ? "wait"
                            : "neutral"
                      }
                    >
                      {freshness}
                    </StatusBadge>
                  );
                })()}
                {historical &&
                !memoryUnavailable &&
                !researchDataFreshnessBadge(turn) &&
                Boolean(turn?.playbook_result) ? (
                  <StatusBadge tone="wait">Historical fixture</StatusBadge>
                ) : null}
                {liveMode && researchDataFreshnessBadge(turn) !== "CURRENT" ? (
                  <StatusBadge tone="neutral">Live research mode</StatusBadge>
                ) : null}
              </div>

              {m.error ? (
                <p className="text-sm text-terminal-block">{m.error}</p>
              ) : m.pending ? (
                <p className="text-sm text-terminal-muted">
                  Running allowlisted research tools…
                </p>
              ) : (
                <AgentMarkdown text={m.text} />
              )}

              {workflow && turn && !m.pending ? (
                <AgentResearchWorkflowCard turn={turn} />
              ) : null}

              {turn?.composite_plan && !m.pending ? (
                <AgentCompositePlanCard turn={turn} />
              ) : null}

              {levels ? (
                <AgentResearchCard
                  levels={levels}
                  status={turn?.status}
                  verified={Boolean(turn?.verified)}
                  historical={historical}
                />
              ) : null}

              {turn && !m.pending ? <AgentEvidencePanel turn={turn} /> : null}

              {followUps.length > 0 ? (
                <div className="mt-3 space-y-1.5 border-t border-terminal-border/60 pt-2">
                  <p className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                    Try next
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {followUps.map((f) => (
                      <button
                        key={f.message}
                        type="button"
                        disabled={followUpsDisabled}
                        onClick={() => onFollowUp?.(f.message)}
                        className="rounded border border-terminal-border bg-[#0c1016] px-2 py-1 text-[11px] text-terminal-text hover:border-terminal-pass/40 disabled:opacity-50"
                      >
                        {f.label}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}

              <p className="mt-2 font-mono text-[10px] text-terminal-muted">
                {formatTime(m.at)}
                {turn?.correlation_id
                  ? ` · ${turn.correlation_id}`
                  : ""}
              </p>
            </div>
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  } catch {
    return iso;
  }
}
