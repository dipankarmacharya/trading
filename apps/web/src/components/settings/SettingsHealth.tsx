"use client";

import { useCallback, useEffect, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { SkeletonPanel } from "@/components/ui/Skeleton";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api, API_BASE_URL } from "@/lib/api/client";
import type { ApiClientError, HealthResponse } from "@/lib/api/types";
import { formatTimestamp, shortSha } from "@/lib/format";

export function SettingsHealth() {
  const [loading, setLoading] = useState(true);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [fetchedAt, setFetchedAt] = useState<string>();

  const load = useCallback(async () => {
    setLoading(true);
    const res = await api.health();
    setFetchedAt(res.fetchedAt);
    if (!res.ok) {
      setError(res.error);
      setHealth(null);
    } else {
      setError(null);
      setHealth(res.data);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Settings & System Health"
        subtitle="Read-only posture from the local FastAPI service. No brokerage keys are shown or accepted here."
        badges={<StatusBadge tone="pass">Live</StatusBadge>}
        meta={
          <button
            type="button"
            onClick={() => void load()}
            className="font-mono text-[10px] text-terminal-muted underline hover:text-terminal-text"
          >
            Refresh
          </button>
        }
      />

      {loading && !health ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <SkeletonPanel />
          <SkeletonPanel />
        </div>
      ) : null}

      {error ? (
        <ErrorDisplay title="Health check failed" error={error} fetchedAt={fetchedAt} />
      ) : null}

      {health ? (
        <div className="grid gap-3 lg:grid-cols-2">
          <section className="rounded border border-terminal-border bg-terminal-panel/50 p-4">
            <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
              Service
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              <Row k="API base" v={API_BASE_URL} />
              <Row k="Service" v={health.service} />
              <Row k="OK" v={String(health.ok)} />
              <Row k="Phase / step" v={`${health.phase} / ${health.phase1_step}`} />
              <Row k="Engine SHA" v={shortSha(health.engine_sha)} />
              <Row
                k="Skills"
                v={`${health.skills_found.length} / ${health.skills_expected}`}
              />
              <Row k="Fetched" v={formatTimestamp(fetchedAt)} />
            </dl>
          </section>

          <section className="rounded border border-terminal-border bg-terminal-panel/50 p-4">
            <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
              Safety
            </h2>
            <dl className="mt-3 space-y-2 text-sm">
              <Row k="Paper default" v={String(health.paper_default)} />
              <Row k="Workspace paper" v={String(health.workspace.paper)} />
              <Row
                k="Paper only"
                v={String(health.security?.paper_only ?? true)}
              />
              <Row
                k="Allow broker HTTP"
                v={String(health.security?.allow_broker_http ?? false)}
              />
              <Row
                k="Public ready"
                v={String(health.security?.public_ready ?? false)}
              />
              <Row
                k="Database WAL"
                v={health.database.exists ? `yes · wal=${health.database.wal}` : "missing"}
              />
            </dl>
          </section>
        </div>
      ) : null}

      {health?.security?.notes?.length ? (
        <ul className="rounded border border-terminal-border px-4 py-3 text-xs text-terminal-muted">
          {health.security.notes.map((n) => (
            <li key={n} className="py-0.5">
              • {n}
            </li>
          ))}
        </ul>
      ) : null}

      <BeginnerGuide>
        <p>
          This page is a <strong>health mirror</strong>, not a broker credential form.
          Paper mode is enforced by the API. Prefer{" "}
          <span className="font-mono">./scripts/dev-start.sh</span> /{" "}
          <span className="font-mono">dev-stop.sh</span> for local Mac startup. Change SEC
          user-agent and budget limits in <strong>trader/config.json</strong> on the server —
          never paste API keys into the browser. See <strong>TRADEROS_USER_GUIDE.md</strong>.
        </p>
      </BeginnerGuide>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-terminal-muted">{k}</dt>
      <dd className="max-w-[60%] truncate text-right font-mono text-xs text-terminal-text">
        {v}
      </dd>
    </div>
  );
}
