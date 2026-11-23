"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon, type IconName } from "@/components/ui/Icon";
import { useClientNow, useMarketSession } from "@/hooks/useHydratedMarketTime";
import { api } from "@/lib/api/client";

/** When each step was last done (ISO timestamps) — null when never / unknown. */
interface Progress {
  loaded: boolean;
  offline: boolean;
  lastScan: string | null;
  lastPlan: string | null;
  practiceTrades: number | null;
  lastTicket: string | null;
  results: number | null;
}

const EMPTY: Progress = {
  loaded: false,
  offline: false,
  lastScan: null,
  lastPlan: null,
  practiceTrades: null,
  lastTicket: null,
  results: null,
};

function firstString(row: Record<string, unknown> | undefined, keys: string[]): string | null {
  if (!row) return null;
  for (const k of keys) {
    const v = row[k];
    if (typeof v === "string" && v) return v;
  }
  return null;
}

async function loadProgress(): Promise<Progress> {
  const [health, scans, plans, tickets, journal] = await Promise.all([
    api.health(),
    api.historyScans({ limit: 1 }),
    api.historyRuns({ limit: 1, tool: "risk" }),
    api.ticketsHistory(),
    api.mockBrokerJournal(),
  ]);
  const ticketRuns = tickets.ok ? tickets.data.history?.runs ?? [] : [];
  return {
    loaded: true,
    offline: !health.ok,
    lastScan: scans.ok ? scans.data.scans?.[0]?.created_at ?? null : null,
    lastPlan: plans.ok ? plans.data.runs?.[0]?.started_at ?? null : null,
    practiceTrades: tickets.ok ? ticketRuns.length : null,
    lastTicket: firstString(ticketRuns[0], ["created_at", "started_at", "at", "ts"]),
    results: journal.ok ? journal.data.count ?? journal.data.journal?.length ?? 0 : null,
  };
}

function isSameDay(iso: string | null, now: Date | null): boolean {
  if (!iso || !now) return false;
  const d = new Date(iso);
  return (
    !Number.isNaN(d.getTime()) &&
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  );
}

function whenText(iso: string | null, now: Date | null): string | null {
  if (!iso || !now) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const time = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (isSameDay(iso, now)) return `Done today at ${time}`;
  const days = Math.round((now.getTime() - d.getTime()) / 86_400_000);
  if (days <= 1) return `Last done yesterday`;
  if (days < 30) return `Last done ${days} days ago`;
  return `Last done ${d.toLocaleDateString()}`;
}

function greeting(now: Date | null): string {
  if (!now) return "Welcome";
  const h = now.getHours();
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

interface Step {
  n: number;
  title: string;
  what: string;
  why: string;
  href: string;
  cta: string;
  icon: IconName;
  status: string | null;
  done: boolean;
}

export function TodayPage() {
  const now = useClientNow(60_000);
  const session = useMarketSession();
  const [p, setP] = useState<Progress>(EMPTY);

  useEffect(() => {
    let cancelled = false;
    void loadProgress().then((next) => {
      if (!cancelled) setP(next);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const steps: Step[] = [
    {
      n: 1,
      title: "Find stocks",
      what: "Scan the market for stocks whose chart matches a known pattern.",
      why: "A match is a reason to look closer — not a reason to buy.",
      href: "/scanner",
      cta: "Find stocks",
      icon: "search",
      status: whenText(p.lastScan, now),
      done: isSameDay(p.lastScan, now),
    },
    {
      n: 2,
      title: "Plan a trade",
      what: "Pick one stock. Get its entry price, stop-loss, target and how many shares fit your budget.",
      why: "Deciding your exit before you enter is what protects you.",
      href: "/analyze",
      cta: "Plan a trade",
      icon: "clipboard",
      status: whenText(p.lastPlan, now),
      done: isSameDay(p.lastPlan, now),
    },
    {
      n: 3,
      title: "Practice the trade",
      what: "Place it as a pretend trade with paper money.",
      why: "You learn how trades behave without risking a dollar.",
      href: "/tickets",
      cta: "Practice a trade",
      icon: "ticket",
      status:
        p.practiceTrades == null
          ? null
          : p.practiceTrades === 0
            ? "No practice trades yet"
            : (whenText(p.lastTicket, now) ??
              `${p.practiceTrades} practice action${p.practiceTrades === 1 ? "" : "s"} so far`),
      done: isSameDay(p.lastTicket, now),
    },
    {
      n: 4,
      title: "Check your results",
      what: "See which practice trades won or lost, and why.",
      why: "After 50+ trades, your results tell you if this works for you.",
      href: "/journal",
      cta: "See my results",
      icon: "chart-up",
      status:
        p.results == null
          ? null
          : p.results === 0
            ? "No finished practice trades yet"
            : `${p.results} practice trade${p.results === 1 ? "" : "s"} recorded`,
      done: false,
    },
  ];

  const doneCount = steps.filter((s) => s.done).length;
  const nextStep = steps.find((s) => !s.done) ?? steps[steps.length - 1];
  const marketClosed = session ? session.phase !== "regular" && session.phase !== "pre_market" : false;

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      {/* Hero */}
      <section className="pt-2">
        <p className="text-sm font-medium text-accent">{greeting(now)} 👋</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight text-terminal-text sm:text-4xl">
          Your trading practice for today
        </h1>
        <p className="mt-3 max-w-2xl text-base leading-relaxed text-terminal-muted">
          Four simple steps, about 15 minutes. Everything uses <strong className="text-terminal-text">pretend money</strong>,
          so you can learn without risking anything.
        </p>
      </section>

      {p.offline ? (
        <div className="rounded-lg border border-terminal-block/30 bg-terminal-block/10 px-5 py-4 text-sm">
          <p className="font-semibold text-terminal-block">The TraderOS engine isn&apos;t running</p>
          <p className="mt-1 text-terminal-muted">
            Start it from your project folder with <code className="rounded bg-black/40 px-1.5 py-0.5 text-terminal-text">./scripts/dev-start.sh</code>,
            then refresh this page.
          </p>
        </div>
      ) : null}

      {/* Progress */}
      <section className="rounded-xl border border-terminal-border bg-terminal-panel/80 p-5 shadow-card sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-sm font-semibold text-terminal-text">
              {doneCount === 0
                ? "Let's get started"
                : doneCount === steps.length
                  ? "All done for today — nice work!"
                  : `${doneCount} of ${steps.length} steps done today`}
            </p>
            <p className="mt-0.5 text-sm text-terminal-muted">
              Next up: <span className="text-terminal-text">{nextStep.title}</span>
            </p>
          </div>
          <Link href={nextStep.href} className="btn-primary">
            {nextStep.cta}
            <Icon name="arrow-right" className="h-4 w-4" strokeWidth={2.2} />
          </Link>
        </div>
        <div className="mt-5 flex gap-2" aria-hidden>
          {steps.map((s) => (
            <div
              key={s.n}
              className={`h-1.5 flex-1 rounded-full ${s.done ? "bg-terminal-pass" : "bg-white/[0.07]"}`}
            />
          ))}
        </div>
      </section>

      {/* Steps */}
      <section aria-label="Daily routine" className="grid gap-4 sm:grid-cols-2">
        {steps.map((s) => (
          <StepCard key={s.n} step={s} highlight={s.n === nextStep.n && !s.done} loaded={p.loaded} />
        ))}
      </section>

      {marketClosed ? (
        <section className="flex gap-4 rounded-lg border border-terminal-border bg-white/[0.02] px-5 py-4">
          <Icon name="info" className="mt-0.5 h-5 w-5 shrink-0 text-accent" />
          <div className="text-sm leading-relaxed text-terminal-muted">
            <p className="font-semibold text-terminal-text">The market is closed right now</p>
            You can still practice with the <strong className="text-terminal-text">classroom examples</strong> —
            saved example market data (October 2026) that the tools replay. Look for the
            “classroom” or “offline” option on each screen.
          </div>
        </section>
      ) : null}

      {/* Assistant + words */}
      <section className="grid gap-4 lg:grid-cols-5">
        <div className="rounded-xl border border-accent/25 bg-accent/[0.07] p-5 lg:col-span-2">
          <div className="flex items-center gap-2 text-accent">
            <Icon name="chat" className="h-5 w-5" />
            <p className="text-sm font-semibold">Stuck? Ask the Assistant</p>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-terminal-muted">
            Ask in plain English. It runs the real tools and explains the answer simply.
          </p>
          <ul className="mt-3 space-y-1.5 text-sm text-terminal-text">
            <li>“Explain TraderOS to a beginner”</li>
            <li>“Analyze TSLA and explain it simply”</li>
            <li>“Scan the market and analyze up to 3”</li>
          </ul>
          <Link href="/agent" className="btn-secondary mt-4">
            Open the Assistant
          </Link>
        </div>

        <div className="rounded-xl border border-terminal-border bg-terminal-panel/60 p-5 lg:col-span-3">
          <p className="text-sm font-semibold text-terminal-text">Words you&apos;ll see</p>
          <dl className="mt-3 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
            {GLOSSARY.map(([term, meaning]) => (
              <div key={term}>
                <dt className="font-medium text-terminal-text">{term}</dt>
                <dd className="mt-0.5 leading-relaxed text-terminal-muted">{meaning}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <p className="pb-4 text-center text-xs text-terminal-muted/70">
        TraderOS is a learning tool, not financial advice. It never places real orders.
      </p>
    </div>
  );
}

const GLOSSARY: Array<[string, string]> = [
  ["Entry", "The price where you'd buy."],
  ["Stop-loss", "The price where you'd sell to limit a loss if you're wrong."],
  ["Target", "The price where you'd sell to take your profit."],
  ["Setup / pattern", "A chart shape traders watch for, like a breakout."],
  ["Paper trade", "A pretend trade with pretend money — for practice."],
  ["Planned risk", "How much you'd lose if the stop-loss is hit."],
];

function StepCard({
  step,
  highlight,
  loaded,
}: {
  step: Step;
  highlight: boolean;
  loaded: boolean;
}) {
  return (
    <article
      className={`flex flex-col rounded-xl border p-5 transition-colors sm:p-6 ${
        highlight
          ? "border-accent/50 bg-accent/[0.06] shadow-card"
          : "border-terminal-border bg-terminal-panel/70"
      }`}
    >
      <div className="flex items-start gap-4">
        <span
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-base font-bold ${
            step.done
              ? "bg-terminal-pass/20 text-terminal-pass"
              : highlight
                ? "bg-accent text-[#0d1117]"
                : "bg-white/[0.07] text-terminal-muted"
          }`}
        >
          {step.done ? <Icon name="check" className="h-5 w-5" strokeWidth={2.6} /> : step.n}
        </span>
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-terminal-text">{step.title}</h2>
          <p className="mt-1 text-sm leading-relaxed text-terminal-muted">{step.what}</p>
        </div>
      </div>
      <p className="mt-4 flex gap-2 text-[13px] leading-relaxed text-terminal-muted/90">
        <Icon name="info" className="mt-0.5 h-4 w-4 shrink-0 text-accent/80" />
        {step.why}
      </p>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-5">
        <span
          className={`text-xs ${step.done ? "font-medium text-terminal-pass" : "text-terminal-muted"}`}
        >
          {loaded ? (step.status ?? "Not done yet") : "Checking…"}
        </span>
        <Link href={step.href} className={highlight ? "btn-primary" : "btn-secondary"}>
          {step.cta}
          <Icon name="arrow-right" className="h-4 w-4" strokeWidth={2.2} />
        </Link>
      </div>
    </article>
  );
}
