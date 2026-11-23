export type NavAvailability =
  | "live" // Overview / settings health wired in 2.1
  | "api_ready" // Backend endpoint exists; UI interactions deferred (2.2+)
  | "deferred"; // Backend wrap not implemented yet

export type NavIconName =
  | "home"
  | "search"
  | "clipboard"
  | "ticket"
  | "chart-up"
  | "chat"
  | "candles"
  | "bolt"
  | "flag"
  | "shield"
  | "clock"
  | "news"
  | "building"
  | "bell"
  | "landmark"
  | "wallet"
  | "pulse"
  | "gear";

export type NavGroup = "home" | "steps" | "assistant" | "advanced";

export interface NavItem {
  href: string;
  /** Plain-English name shown in the menu. */
  label: string;
  /** One short sentence a beginner can understand. */
  hint: string;
  icon: NavIconName;
  group: NavGroup;
  /** Step number for the four-step daily routine. */
  step?: number;
  availability: NavAvailability;
  /** Longer technical description (kept for reference / tooltips). */
  description: string;
}

export const NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Today",
    hint: "Your daily practice routine",
    icon: "home",
    group: "home",
    availability: "live",
    description: "Step-by-step daily routine: find, plan, practice, review.",
  },
  {
    href: "/scanner",
    label: "Find Stocks",
    hint: "See which stocks match a chart pattern",
    icon: "search",
    group: "steps",
    step: 1,
    availability: "live",
    description: "Universe / daily / ORB scans via original scan.py (Phase 2.2).",
  },
  {
    href: "/analyze",
    label: "Plan a Trade",
    hint: "Entry, stop-loss, target and size for one stock",
    icon: "clipboard",
    group: "steps",
    step: 2,
    availability: "live",
    description: "Per-symbol research: entry → exit → size → risk (Phase 2.3).",
  },
  {
    href: "/tickets",
    label: "Practice Trades",
    hint: "Place pretend trades — no real money",
    icon: "ticket",
    group: "steps",
    step: 3,
    availability: "live",
    description:
      "ticket.py show/approve/decline/flatten — local ticket ledger; mock fills on /broker (Phase 5.5).",
  },
  {
    href: "/journal",
    label: "My Results",
    hint: "How your practice trades went",
    icon: "chart-up",
    group: "steps",
    step: 4,
    availability: "live",
    description: "SIMULATED mock fills journal (live vs historical ledgers).",
  },
  {
    href: "/agent",
    label: "Ask the Assistant",
    hint: "Ask questions in plain English",
    icon: "chat",
    group: "assistant",
    availability: "live",
    description:
      "Conversational research agent — plain English over allowlisted playbooks (Phase 6.3).",
  },
  {
    href: "/charts",
    label: "Charts",
    hint: "Price charts with your plan drawn on",
    icon: "candles",
    group: "advanced",
    availability: "live",
    description: "OHLCV candlesticks with plan overlays (Phase 3.1).",
  },
  {
    href: "/signals",
    label: "Entry Signals",
    hint: "Has a setup triggered yet?",
    icon: "bolt",
    group: "advanced",
    availability: "live",
    description: "Entry check via trader-entry (Phase 2.3 guided desk).",
  },
  {
    href: "/plan",
    label: "Exit Planner",
    hint: "Where to take profit or cut a loss",
    icon: "flag",
    group: "advanced",
    availability: "live",
    description: "Stop / target plans from trader-exit (Phase 2.3).",
  },
  {
    href: "/risk",
    label: "Risk & Size",
    hint: "How many shares fit your budget",
    icon: "shield",
    group: "advanced",
    availability: "live",
    description: "Budget sizing and risk PASS/BLOCK (Phase 2.3).",
  },
  {
    href: "/timemachine",
    label: "Time Machine",
    hint: "Replay how a trade could have played out",
    icon: "clock",
    group: "advanced",
    availability: "live",
    description: "Monte Carlo vs historical firings via trader-timemachine (Phase 3.2).",
  },
  {
    href: "/news",
    label: "News",
    hint: "Headlines and company filings",
    icon: "news",
    group: "advanced",
    availability: "live",
    description: "Yahoo headlines + SEC 8-Ks via original trader-news (Phase 4.1).",
  },
  {
    href: "/analyst",
    label: "Company Reports",
    hint: "What changed in earnings",
    icon: "building",
    group: "advanced",
    availability: "live",
    description: "SEC XBRL facts via original trader-analyst/facts.py (Phase 4.2).",
  },
  {
    href: "/alerts",
    label: "Price Alerts",
    hint: "Get told when a price is hit",
    icon: "bell",
    group: "advanced",
    availability: "live",
    description: "Price/clock rules via original trader-alerts — manual check only (Phase 4.3).",
  },
  {
    href: "/congress",
    label: "Congress Trades",
    hint: "Stock trades disclosed by politicians",
    icon: "landmark",
    group: "advanced",
    availability: "live",
    description: "House Clerk PTRs via original trader-pelosi/ptr.py (Phase 4.4).",
  },
  {
    href: "/broker",
    label: "Paper Account",
    hint: "Your pretend cash and positions",
    icon: "wallet",
    group: "advanced",
    availability: "live",
    description:
      "SIMULATED mock execution + historical ledger (Phase 5.3/5.3.1). Real submit stays 403.",
  },
  {
    href: "/system",
    label: "System Status",
    hint: "Is everything running?",
    icon: "pulse",
    group: "advanced",
    availability: "live",
    description: "System health, workspace status, and recent execution history.",
  },
  {
    href: "/settings",
    label: "Settings",
    hint: "Paper mode and connection details",
    icon: "gear",
    group: "advanced",
    availability: "live",
    description: "Paper lock, CORS notes, and live API health.",
  },
];

export const STEP_ITEMS = NAV_ITEMS.filter((i) => i.group === "steps");

export function isActivePath(href: string, pathname: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function availabilityLabel(a: NavAvailability): string {
  switch (a) {
    case "live":
      return "Live";
    case "api_ready":
      return "API ready";
    case "deferred":
      return "Not wired";
  }
}
