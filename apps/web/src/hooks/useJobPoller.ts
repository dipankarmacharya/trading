"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api/client";
import type { JobSummary, JobTerminalStatus } from "@/lib/api/types";

const TERMINAL: ReadonlySet<string> = new Set([
  "completed",
  "failed",
  "cancelled",
  "interrupted",
]);

export function isTerminalStatus(status: string): status is JobTerminalStatus {
  return TERMINAL.has(status);
}

/**
 * Poll a single job until terminal. Generation + AbortController ignore stale
 * responses after stop / unmount / watch of a newer job id.
 */
export function useJobPoller(intervalMs = 750) {
  const [job, setJob] = useState<JobSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const activeId = useRef<string | null>(null);
  const generation = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current != null) {
      window.clearInterval(timer.current);
      timer.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    generation.current += 1;
    clearTimer();
    activeId.current = null;
    abortRef.current?.abort();
    abortRef.current = null;
  }, [clearTimer]);

  const pollOnce = useCallback(async (jobId: string, gen: number, signal: AbortSignal) => {
    const res = await api.job(jobId, { signal });
    if (signal.aborted || generation.current !== gen || activeId.current !== jobId) {
      return null;
    }
    if (!res.ok) {
      if (res.error.code === "aborted") return null;
      setError(res.error.message);
      return null;
    }
    setError(null);
    setJob(res.data.job);
    return res.data.job;
  }, []);

  const watch = useCallback(
    async (jobId: string) => {
      stop();
      const gen = generation.current;
      activeId.current = jobId;
      const ac = new AbortController();
      abortRef.current = ac;
      setError(null);
      setJob(null);

      const first = await pollOnce(jobId, gen, ac.signal);
      if (!first || isTerminalStatus(first.status)) {
        clearTimer();
        return first;
      }
      if (generation.current !== gen || activeId.current !== jobId) return first;

      timer.current = window.setInterval(() => {
        void (async () => {
          if (generation.current !== gen || activeId.current !== jobId) {
            clearTimer();
            return;
          }
          const next = await pollOnce(jobId, gen, ac.signal);
          if (next && isTerminalStatus(next.status)) {
            clearTimer();
          }
        })();
      }, intervalMs);
      return first;
    },
    [intervalMs, pollOnce, stop, clearTimer],
  );

  useEffect(() => () => stop(), [stop]);

  return { job, error, watch, stop, setJob, isTerminalStatus };
}
