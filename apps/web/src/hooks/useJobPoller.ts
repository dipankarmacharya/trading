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

export function useJobPoller(intervalMs = 750) {
  const [job, setJob] = useState<JobSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const activeId = useRef<string | null>(null);

  const stop = useCallback(() => {
    if (timer.current != null) {
      window.clearInterval(timer.current);
      timer.current = null;
    }
    activeId.current = null;
  }, []);

  const pollOnce = useCallback(async (jobId: string) => {
    const res = await api.job(jobId);
    if (!res.ok) {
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
      activeId.current = jobId;
      setError(null);
      const first = await pollOnce(jobId);
      if (!first || isTerminalStatus(first.status)) {
        return first;
      }
      timer.current = window.setInterval(() => {
        void (async () => {
          if (activeId.current !== jobId) return;
          const next = await pollOnce(jobId);
          if (next && isTerminalStatus(next.status)) {
            stop();
          }
        })();
      }, intervalMs);
      return first;
    },
    [intervalMs, pollOnce, stop],
  );

  useEffect(() => () => stop(), [stop]);

  return { job, error, watch, stop, setJob, isTerminalStatus };
}
