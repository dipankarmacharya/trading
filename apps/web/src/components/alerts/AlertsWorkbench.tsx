"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { BeginnerGuide } from "@/components/ui/BeginnerGuide";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorDisplay } from "@/components/ui/ErrorDisplay";
import { PageHeader } from "@/components/ui/PageHeader";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/lib/api/client";
import type {
  AlertRule,
  AlertsCheckResponse,
  AlertsListResponse,
} from "@/lib/api/types";
import {
  ALERTS_OFFLINE_FIXTURE,
  explainAlertIndependence,
  formatRuleSummary,
  ruleStatusLabel,
} from "@/lib/alerts/helpers";

function normalizeSymbol(raw: string): string {
  return raw.trim().toUpperCase().replace(/[^A-Z.]/g, "");
}

type ConditionKind =
  | "above"
  | "below"
  | "stop"
  | "target"
  | "pct"
  | "time"
  | "opening_bell"
  | "from_plan";

export function AlertsWorkbench({
  initialSymbol,
  embedded = false,
}: {
  initialSymbol?: string;
  embedded?: boolean;
}) {
  const [symbolInput, setSymbolInput] = useState(initialSymbol || "");
  const [symbol, setSymbol] = useState(() => normalizeSymbol(initialSymbol || ""));
  const [condition, setCondition] = useState<ConditionKind>("above");
  const [level, setLevel] = useState("");
  const [atTime, setAtTime] = useState("15:55");
  const [label, setLabel] = useState("flat by close");
  const [beforeClose, setBeforeClose] = useState(true);
  const [offlineDemo, setOfflineDemo] = useState(false);
  const [offlineNow, setOfflineNow] = useState("2026-10-19 10:53");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [list, setList] = useState<AlertsListResponse | null>(null);
  const [check, setCheck] = useState<AlertsCheckResponse | null>(null);
  const [clockOpen, setClockOpen] = useState<boolean | null>(null);
  const [clockLabel, setClockLabel] = useState<string | null>(null);
  const requestGen = useRef(0);

  useEffect(() => {
    const s = normalizeSymbol(initialSymbol || "");
    if (!s) return;
    setSymbol(s);
    setSymbolInput(s);
  }, [initialSymbol]);

  const refreshList = useCallback(async (sym?: string) => {
    const gen = ++requestGen.current;
    const filter = sym ? normalizeSymbol(sym) : embedded ? symbol : undefined;
    const res = await api.alertsList(filter || undefined);
    if (gen !== requestGen.current) return;
    if (!res.ok) {
      setError(res.error.message);
      setErrorCode(res.error.code ?? null);
      return;
    }
    setList(res.data);
    setError(null);
    setErrorCode(null);
  }, [embedded, symbol]);

  useEffect(() => {
    void refreshList(embedded ? symbol : undefined);
  }, [refreshList, embedded, symbol]);

  const runCheck = async () => {
    const gen = ++requestGen.current;
    setBusy("check");
    setError(null);
    setErrorCode(null);
    const body = {
      persist: true,
      ...(embedded && symbol ? { symbol } : {}),
      ...(offlineDemo
        ? { offline: ALERTS_OFFLINE_FIXTURE, now: offlineNow }
        : {}),
    };
    const res = await api.alertsCheck(body);
    if (gen !== requestGen.current) return;
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      setErrorCode(res.error.code ?? null);
      return;
    }
    setCheck(res.data);
    await refreshList(embedded ? symbol : undefined);
  };

  const createAlert = async () => {
    setBusy("add");
    setError(null);
    setErrorCode(null);
    let body: Parameters<typeof api.alertsAdd>[0];
    if (condition === "from_plan") {
      const res = await api.alertsFromPlan({});
      setBusy(null);
      if (!res.ok) {
        setError(res.error.message);
        setErrorCode(res.error.code ?? null);
        return;
      }
      await refreshList(embedded ? symbol : undefined);
      return;
    }
    if (condition === "opening_bell") {
      body = { opening_bell: true };
    } else if (condition === "time") {
      body = {
        at: atTime,
        label: label || "time alert",
        before_close: beforeClose,
        ...(normalizeSymbol(symbolInput) ? { symbol: normalizeSymbol(symbolInput) } : {}),
      };
    } else {
      const sym = normalizeSymbol(symbolInput);
      if (!sym) {
        setBusy(null);
        setError("Enter a symbol for this alert type.");
        setErrorCode("invalid_symbol");
        return;
      }
      const n = Number(level);
      if (!Number.isFinite(n)) {
        setBusy(null);
        setError("Enter a numeric level or percent.");
        setErrorCode("invalid_option");
        return;
      }
      body = { symbol: sym };
      if (condition === "above") body.above = n;
      if (condition === "below") body.below = n;
      if (condition === "stop") body.stop = n;
      if (condition === "target") body.target = n;
      if (condition === "pct") body.pct = n;
    }
    const res = await api.alertsAdd(body);
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      setErrorCode(res.error.code ?? null);
      return;
    }
    setSymbol(normalizeSymbol(symbolInput) || symbol);
    await refreshList(embedded ? symbol : undefined);
  };

  const resetRule = async (id: string) => {
    setBusy(`reset:${id}`);
    const res = await api.alertsReset(id);
    setBusy(null);
    if (!res.ok) {
      setError(res.error.message);
      setErrorCode(res.error.code ?? null);
      return;
    }
    await refreshList(embedded ? symbol : undefined);
  };

  const refreshClock = async () => {
    const res = await api.alertsClock(offlineDemo ? offlineNow : undefined);
    if (!res.ok) return;
    setClockOpen(Boolean(res.data.market?.open));
    setClockLabel(String(res.data.market?.now_new_york || res.data.status || ""));
  };

  useEffect(() => {
    void refreshClock();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- clock once on mount / offline toggle
  }, [offlineDemo, offlineNow]);

  const rules: AlertRule[] = list?.alerts?.rules || [];
  const chrome = !embedded;

  return (
    <div className={embedded ? "space-y-3" : "space-y-5"}>
      {chrome ? (
        <PageHeader
          title="Alerts & Monitoring"
          subtitle="Price and clock rules via original trader-alerts/alerts.py. Manual Check Alerts only — no background monitor, no push notifications, no auto-trading."
          badges={
            <>
              <StatusBadge tone="pass">Phase 4.3</StatusBadge>
              <StatusBadge tone="muted">Paper only</StatusBadge>
            </>
          }
        />
      ) : null}

      {chrome ? (
        <BeginnerGuide title="How alerts work here">
          <p>
            You <strong>configure rules</strong> (stop, target, % move, time, opening bell, or from
            the trade plan), then press <strong>Check Alerts</strong>. The original tool fetches
            delayed quotes and reports what rang — once per rule unless you reset or rearm.
          </p>
          <p>{explainAlertIndependence()}</p>
        </BeginnerGuide>
      ) : (
        <div className="rounded border border-terminal-border/80 bg-[#0a0d11]/50 px-3 py-2 text-xs text-terminal-muted">
          <strong className="text-terminal-text">Independent of technical stages.</strong>{" "}
          {explainAlertIndependence()}{" "}
          <Link href="/alerts" className="text-terminal-pass underline-offset-2 hover:underline">
            Full Alerts desk
          </Link>
        </div>
      )}

      <section className="rounded border border-terminal-border bg-terminal-panel/30 px-3 py-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {clockOpen == null ? (
            <StatusBadge tone="muted">Clock…</StatusBadge>
          ) : clockOpen ? (
            <StatusBadge tone="pass">NYSE open</StatusBadge>
          ) : (
            <StatusBadge tone="wait">NYSE closed</StatusBadge>
          )}
          {clockLabel ? (
            <span className="font-mono text-[10px] text-terminal-muted">{clockLabel} NY</span>
          ) : null}
          <button
            type="button"
            className="rounded border border-terminal-border px-2 py-1 text-terminal-muted"
            onClick={() => void refreshClock()}
          >
            Refresh clock
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Symbol
            <input
              className="field w-28 font-mono uppercase"
              value={symbolInput}
              onChange={(e) => setSymbolInput(e.target.value)}
              placeholder="TSLA"
              disabled={Boolean(busy)}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-terminal-muted">
            Condition
            <select
              className="field w-48"
              value={condition}
              onChange={(e) => setCondition(e.target.value as ConditionKind)}
              disabled={Boolean(busy)}
            >
              <option value="above">Above price</option>
              <option value="below">Below price</option>
              <option value="stop">Stop</option>
              <option value="target">Target</option>
              <option value="pct">% move</option>
              <option value="time">Time (NY)</option>
              <option value="opening_bell">Opening bell</option>
              <option value="from_plan">From plan.json</option>
            </select>
          </label>
          {condition !== "opening_bell" &&
          condition !== "from_plan" &&
          condition !== "time" ? (
            <label className="flex flex-col gap-1 text-xs text-terminal-muted">
              Level / %
              <input
                className="field w-28 font-mono"
                value={level}
                onChange={(e) => setLevel(e.target.value)}
                disabled={Boolean(busy)}
              />
            </label>
          ) : null}
          {condition === "time" ? (
            <>
              <label className="flex flex-col gap-1 text-xs text-terminal-muted">
                At (HH:MM)
                <input
                  className="field w-24 font-mono"
                  value={atTime}
                  onChange={(e) => setAtTime(e.target.value)}
                  disabled={Boolean(busy)}
                />
              </label>
              <label className="flex flex-col gap-1 text-xs text-terminal-muted">
                Label
                <input
                  className="field w-36"
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  disabled={Boolean(busy)}
                />
              </label>
              <label className="flex items-center gap-2 text-xs text-terminal-muted">
                <input
                  type="checkbox"
                  checked={beforeClose}
                  onChange={(e) => setBeforeClose(e.target.checked)}
                  disabled={Boolean(busy)}
                />
                Before-close adjust
              </label>
            </>
          ) : null}
          <button
            type="button"
            className="rounded border border-terminal-border px-3 py-1.5 text-sm text-terminal-muted disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void createAlert()}
          >
            {busy === "add" ? "Adding…" : "Create alert"}
          </button>
          <button
            type="button"
            className="rounded border border-terminal-pass/50 bg-terminal-pass/15 px-3 py-1.5 text-sm text-terminal-pass disabled:opacity-50"
            disabled={Boolean(busy)}
            onClick={() => void runCheck()}
          >
            {busy === "check" ? "Checking…" : "Check Alerts"}
          </button>
        </div>

        <div className="mt-2 flex flex-wrap gap-3 text-xs text-terminal-muted">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={offlineDemo}
              onChange={(e) => setOfflineDemo(e.target.checked)}
              disabled={Boolean(busy)}
            />
            Offline quote fixtures
          </label>
          {offlineDemo ? (
            <label className="flex items-center gap-2 font-mono text-[10px]">
              --now
              <select
                className="field w-auto"
                value={offlineNow}
                onChange={(e) => setOfflineNow(e.target.value)}
              >
                <option value="2026-10-19 10:52">10:52 (bell may ring)</option>
                <option value="2026-10-19 10:53">10:53 nothing hit</option>
                <option value="2026-10-19 15:55">15:55 flat by close</option>
              </select>
            </label>
          ) : (
            <StatusBadge tone="neutral">Live Yahoo quotes (delayed)</StatusBadge>
          )}
        </div>
      </section>

      {error ? (
        <ErrorDisplay
          title={errorCode ? `Alerts failed (${errorCode})` : "Alerts failed"}
          error={error}
        />
      ) : null}

      {check ? (
        <section className="space-y-2 rounded border border-terminal-border bg-terminal-panel/20 px-3 py-3">
          <div className="flex flex-wrap items-center gap-2">
            {check.rang ? (
              <StatusBadge tone="wait">Something rang</StatusBadge>
            ) : (
              <StatusBadge tone="pass">Nothing hit</StatusBadge>
            )}
            {check.from_cache ? <StatusBadge tone="muted">Cached</StatusBadge> : null}
            <span className="font-mono text-[10px] text-terminal-muted">
              Evaluated {check.check?.evaluated_at || check.as_of || "—"}
            </span>
            {check.check?.market && typeof check.check.market === "object" ? (
              <span className="font-mono text-[10px] text-terminal-muted">
                Market{" "}
                {String((check.check.market as { now_new_york?: string }).now_new_york || "—")}{" "}
                NY
              </span>
            ) : null}
          </div>
          {(check.check?.rings || []).length ? (
            <ul className="space-y-1 text-sm text-terminal-text">
              {(check.check.rings || []).map((r) => (
                <li key={`${r.id}-${r.message}`}>
                  <span className="font-mono text-[10px] text-terminal-wait">ALERT</span>{" "}
                  {r.message}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-terminal-muted">
              Nothing hit this check — empty rings are a valid outcome, not a fabricated trigger.
            </p>
          )}
          {(check.check?.errors || []).length ? (
            <ul className="text-xs text-terminal-block">
              {(check.check.errors || []).map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}

      <section className="rounded border border-terminal-border">
        <div className="flex items-center justify-between border-b border-terminal-border px-3 py-2">
          <h2 className="font-mono text-xs uppercase tracking-wider text-terminal-muted">
            Configured rules
            {embedded && symbol ? ` · ${symbol}` : ""}
          </h2>
          <button
            type="button"
            className="font-mono text-[10px] text-terminal-muted"
            onClick={() => void refreshList(embedded ? symbol : undefined)}
          >
            Refresh list
          </button>
        </div>
        {!rules.length ? (
          <EmptyState
            title="No alert rules"
            detail="Create a rule or add from plan.json, then run Check Alerts. Engine has no delete — reset re-arms a rule that already rang."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-xs">
              <thead className="font-mono text-[10px] uppercase tracking-wider text-terminal-muted">
                <tr>
                  <th className="px-3 py-2">Id</th>
                  <th className="px-3 py-2">Summary</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Rung at</th>
                  <th className="px-3 py-2">Actions</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.id} className="border-t border-terminal-border/70">
                    <td className="px-3 py-2 font-mono text-terminal-text">{r.id}</td>
                    <td className="px-3 py-2 text-terminal-muted">
                      {formatRuleSummary(r)}
                      {r.date ? (
                        <span className="block text-[10px]">date {r.date}</span>
                      ) : null}
                      {r.note ? (
                        <span className="block text-[10px]">{r.note}</span>
                      ) : null}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge tone={r.status === "triggered" ? "wait" : "pass"}>
                        {ruleStatusLabel(r.status)}
                      </StatusBadge>
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px] text-terminal-muted">
                      {r.rung_at || "—"}
                    </td>
                    <td className="px-3 py-2">
                      {r.status === "triggered" ? (
                        <button
                          type="button"
                          className="text-terminal-pass underline-offset-2 hover:underline disabled:opacity-50"
                          disabled={Boolean(busy)}
                          onClick={() => void resetRule(r.id)}
                        >
                          Reset (re-arm)
                        </button>
                      ) : (
                        <span className="text-terminal-muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
