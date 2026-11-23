"use client";

import { useCallback, useEffect, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { MetricPanel } from "@/components/ui/MetricPanel";
import { PageHeader } from "@/components/ui/PageHeader";
import { SkeletonPanel, SkeletonTable } from "@/components/ui/Skeleton";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import type {
  ApiClientError,
  HealthResponse,
  JobSummary,
  ScanHistorySummary,
  ToolRunSummary,
  WorkspaceStatus,
} from "@/lib/api/types";
import { formatDurationMs, formatTimestamp, shortSha } from "@/lib/format";

type LoadState = "loading" | "ready" | "error";

interface Bundle {
  health: HealthResponse | null;
  workspace: WorkspaceStatus | null;
  runs: ToolRunSummary[];
  runsTotal: number;
  scans: ScanHistorySummary[];
  scansTotal: number;
  jobs: JobSummary[];
  healthError?: ApiClientError;
  historyError?: ApiClientError;
  fetchedAt: string;
}

const runColumns: Column<ToolRunSummary>[] = [
  {
    key: "started",
    header: "Started",
    render: (r) => formatTimestamp(r.started_at),
  },
  {
    key: "tool",
    header: "Tool",
    render: (r) => r.tool,
  },
  {
    key: "class",
    header: "Result",
    render: (r) => (
      <StatusBadge
        tone={
          r.classification === "success" || r.classification === "domain_nonzero"
            ? "pass"
            : r.classification === "timeout" || r.cancelled
              ? "wait"
              : "block"
        }
      >
        {r.classification}
      </StatusBadge>
    ),
  },
  {
    key: "exit",
    header: "Exit",
    render: (r) => (r.exit_code == null ? "—" : String(r.exit_code)),
  },
  {
    key: "dur",
    header: "Duration",
    render: (r) => formatDurationMs(r.duration_ms),
  },
  {
    key: "asof",
    header: "Data as-of",
    render: (r) => formatTimestamp(r.data_as_of),
  },
];

const scanColumns: Column<ScanHistorySummary>[] = [
  {
    key: "created",
    header: "Recorded",
    render: (s) => formatTimestamp(s.created_at),
  },
  {
    key: "mode",
    header: "Mode",
    render: (s) => s.mode,
  },
  {
    key: "status",
    header: "Status",
    render: (s) => (
      <StatusBadge
        tone={
          s.status === "completed"
            ? s.zero_hits
              ? "wait"
              : "pass"
            : s.status === "failed"
              ? "block"
              : "muted"
        }
      >
        {s.zero_hits && s.status === "completed" ? "completed · zero hits" : s.status}
      </StatusBadge>
    ),
  },
  {
    key: "hits",
    header: "Hits",
    render: (s) => (s.hit_count == null ? "—" : String(s.hit_count)),
  },
  {
    key: "asof",
    header: "Data as-of",
    render: (s) => formatTimestamp(s.data_as_of),
  },
];

export function OverviewDashboard() {
  const [state, setState] = useState<LoadState>("loading");
  const [bundle, setBundle] = useState<Bundle | null>(null);

  const load = useCallback(async () => {
    setState("loading");
    const [healthRes, workspaceRes, runsRes, scansRes, jobsRes] = await Promise.all([
      api.health(),
      api.workspace(),
      api.historyRuns({ limit: 8 }),
      api.historyScans({ limit: 8 }),
      api.jobs(),
    ]);

    const fetchedAt =
      healthRes.fetchedAt ||
      workspaceRes.fetchedAt ||
      runsRes.fetchedAt;

    if (!healthRes.ok && !workspaceRes.ok) {
      setBundle({
        health: null,
        workspace: null,
        runs: [],
        runsTotal: 0,
        scans: [],
        scansTotal: 0,
        jobs: [],
        healthError: healthRes.error,
        fetchedAt,
      });
      setState("error");
      return;
    }

    setBundle({
      health: healthRes.ok ? healthRes.data : null,
      workspace: workspaceRes.ok ? workspaceRes.data : healthRes.ok ? healthRes.data.workspace : null,
      runs: runsRes.ok ? runsRes.data.runs : [],
      runsTotal: runsRes.ok ? runsRes.data.total : 0,
      scans: scansRes.ok ? scansRes.data.scans : [],
      scansTotal: scansRes.ok ? scansRes.data.total : 0,
      jobs: jobsRes.ok ? jobsRes.data.jobs.slice(0, 8) : [],
      healthError: healthRes.ok ? undefined : healthRes.error,
      historyError: !runsRes.ok
        ? runsRes.error
        : !scansRes.ok
          ? scansRes.error
          : undefined,
      fetchedAt,
    });
    setState("ready");
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (state === "loading" && !bundle) {
    return (
      <div className="space-y-5">
        <PageHeader title="System Status" subtitle="Loading system status…" />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <SkeletonPanel />
          <SkeletonPanel />
          <SkeletonPanel />
          <SkeletonPanel />
        </div>
        <SkeletonTable />
      </div>
    );
  }

  if (state === "error" && bundle?.healthError) {
    return (
      <div className="space-y-5">
        <PageHeader
          title="System Status"
          subtitle="The TraderOS engine isn't reachable. Start it with ./scripts/dev-start.sh, then refresh."
        />
        <ErrorDisplay
          title="Cannot reach TraderOS API"
          error={bundle.healthError}
          fetchedAt={bundle.fetchedAt}
        />
        <BeginnerGuide>
          <p>
            Start the local API on <strong>127.0.0.1:8000</strong>, then refresh this
            page. Empty history is different from an unreachable server — right now the
            UI could not contact the backend at all.
          </p>
        </BeginnerGuide>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded border border-terminal-border px-3 py-1.5 font-mono text-xs text-terminal-text hover:border-terminal-pass/50"
        >
          Retry
        </button>
      </div>
    );
  }

  const health = bundle?.health;
  const workspace = bundle?.workspace;

  return (
    <div className="space-y-5">
      <PageHeader
        title="System Status"
        subtitle="Is everything running? This page is mainly for troubleshooting — you don't need it day to day."
        badges={
          <>
            <StatusBadge tone={health?.ok ? "pass" : "block"}>
              {health?.ok ? "Healthy" : "Unhealthy"}
            </StatusBadge>
            <StatusBadge tone={workspace?.paper ? "pass" : "block"}>
              {workspace?.paper ? "Paper" : "Paper unset"}
            </StatusBadge>
          </>
        }
        meta={
          <div className="font-mono text-[10px] text-terminal-muted">
            Fetched {formatTimestamp(bundle?.fetchedAt)}
            <button
              type="button"
              onClick={() => void load()}
              className="ml-3 underline hover:text-terminal-text"
            >
              Refresh
            </button>
          </div>
        }
      />

      {bundle?.healthError ? (
        <ErrorDisplay title="Partial health failure" error={bundle.healthError} />
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricPanel
          label="Backend"
          value={health?.ok ? "OK" : "Check"}
          tone={health?.ok ? "pass" : "block"}
          hint={`Phase ${health?.phase ?? "—"} · step ${health?.phase1_step ?? "—"}`}
        />
        <MetricPanel
          label="Engine SHA"
          value={shortSha(health?.engine_sha)}
          hint={
            health?.engine_present
              ? `${health.skills_found.length}/${health.skills_expected} skills`
              : "Engine missing"
          }
          tone={health?.engine_present ? "pass" : "block"}
        />
        <MetricPanel
          label="Tool runs"
          value={bundle?.runsTotal ?? 0}
          hint="SQLite history total (not live P&L)"
        />
        <MetricPanel
          label="Scan records"
          value={bundle?.scansTotal ?? 0}
          hint="Immutable scan history rows"
        />
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <section className="rounded border border-terminal-border bg-terminal-panel/40 p-4">
          <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
            Workspace
          </h2>
          <dl className="mt-3 space-y-2 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Config</dt>
              <dd className="font-mono text-xs">
                {workspace?.config_exists ? "present" : "missing"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Paper</dt>
              <dd className="font-mono text-xs">
                {workspace?.paper === true
                  ? "true"
                  : workspace?.paper === false
                    ? "false"
                    : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">SEC user-agent</dt>
              <dd className="font-mono text-xs">
                {workspace?.sec_user_agent_set ? "set" : "placeholder"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Active scanner job</dt>
              <dd className="font-mono text-xs">
                {health?.active_scanner_job_id
                  ? health.active_scanner_job_id.slice(0, 8) + "…"
                  : "none"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Workspace as-of</dt>
              <dd className="font-mono text-xs">{formatTimestamp(workspace?.as_of)}</dd>
            </div>
          </dl>
          {workspace?.warnings?.length ? (
            <ul className="mt-3 space-y-1 border-t border-terminal-border pt-3 text-xs text-terminal-wait">
              {workspace.warnings.map((w) => (
                <li key={w}>• {w}</li>
              ))}
            </ul>
          ) : null}
        </section>

        <section className="rounded border border-terminal-border bg-terminal-panel/40 p-4">
          <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
            Security posture
          </h2>
          <dl className="mt-3 space-y-2 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Paper only</dt>
              <dd className="font-mono text-xs">
                {health?.security?.paper_only ? "yes" : "no"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Broker HTTP</dt>
              <dd className="font-mono text-xs">
                {health?.security?.allow_broker_http ? "enabled" : "disabled"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Public ready</dt>
              <dd className="font-mono text-xs">
                {health?.security?.public_ready ? "yes" : "no"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-terminal-muted">Bind default</dt>
              <dd className="font-mono text-xs">
                {health?.security?.bind_host_default || "—"}
              </dd>
            </div>
          </dl>
          {health?.security?.notes?.[0] ? (
            <p className="mt-3 border-t border-terminal-border pt-3 text-xs text-terminal-muted">
              {health.security.notes[0]}
            </p>
          ) : null}
        </section>
      </div>

      {bundle?.historyError ? (
        <ErrorDisplay
          title="History endpoints failed"
          error={bundle.historyError}
          fetchedAt={bundle.fetchedAt}
        />
      ) : null}

      <section className="space-y-3">
        <div className="flex items-end justify-between gap-3">
          <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
            Recent tool runs
          </h2>
          <span className="font-mono text-[10px] text-terminal-muted">
            total {bundle?.runsTotal ?? 0}
          </span>
        </div>
        <DataTable
          columns={runColumns}
          rows={bundle?.runs || []}
          rowKey={(r) => r.id}
          empty={
            <EmptyState
              title="No tool runs recorded yet"
              detail="This is an empty history — not an API failure. Runs appear after scanner or trade pipeline calls."
            />
          }
        />
      </section>

      <section className="space-y-3">
        <div className="flex items-end justify-between gap-3">
          <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
            Recent scan history
          </h2>
          <span className="font-mono text-[10px] text-terminal-muted">
            total {bundle?.scansTotal ?? 0}
          </span>
        </div>
        <DataTable
          columns={scanColumns}
          rows={bundle?.scans || []}
          rowKey={(s) => s.id}
          empty={
            <EmptyState
              title="No scan history yet"
              detail="Zero rows means no scans have been persisted. A completed zero-hit scan would still appear here as a valid completed record."
            />
          }
        />
      </section>

      <section className="space-y-3">
        <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-terminal-muted">
          Recent jobs
        </h2>
        {(bundle?.jobs?.length || 0) === 0 ? (
          <EmptyState
            title="No background jobs in memory/DB listing"
            detail="Scanner jobs show up after POST /api/scanner/*."
          />
        ) : (
          <DataTable
            columns={[
              {
                key: "created",
                header: "Created",
                render: (j: JobSummary) => formatTimestamp(j.created_at),
              },
              { key: "kind", header: "Kind", render: (j) => j.kind },
              {
                key: "status",
                header: "Status",
                render: (j) => (
                  <StatusBadge
                    tone={
                      j.status === "completed"
                        ? "pass"
                        : j.status === "failed" || j.status === "interrupted"
                          ? "block"
                          : "wait"
                    }
                  >
                    {j.status}
                  </StatusBadge>
                ),
              },
              {
                key: "dur",
                header: "Duration",
                render: (j) => formatDurationMs(j.duration_ms),
              },
            ]}
            rows={bundle?.jobs || []}
            rowKey={(j) => j.id}
          />
        )}
      </section>

      <BeginnerGuide>
        <p>
          <strong>Overview</strong> is the system desk: is the local API up, is paper mode
          on, and what did we already run? It does <strong>not</strong> show live quotes or
          invent profit stats.
        </p>
        <p>
          <strong>Empty tables</strong> mean no recorded history yet.{" "}
          <strong>Red API failure</strong> means the UI could not reach or parse the
          backend. Timestamps show when each panel was fetched.
        </p>
      </BeginnerGuide>
    </div>
  );
}
