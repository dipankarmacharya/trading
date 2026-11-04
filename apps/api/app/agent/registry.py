"""Allowlisted Phase 6.1 tool registry (metadata + callable flags)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .permissions import PermissionClass


@dataclass(frozen=True)
class ToolSpec:
    tool_id: str
    description: str
    permission: PermissionClass
    side_effects: str
    engine_skill: Optional[str]
    api_route: Optional[str]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    prerequisites: list[str] = field(default_factory=list)
    timeout_sec: float = 60.0
    supports_historical: bool = True
    supports_live: bool = True
    callable: bool = False  # True only when adapter is implemented
    adapter_name: Optional[str] = None


def _obj(**props: Any) -> dict[str, Any]:
    return {"type": "object", "properties": props, "additionalProperties": False}


TOOL_REGISTRY: dict[str, ToolSpec] = {}


def _reg(spec: ToolSpec) -> None:
    TOOL_REGISTRY[spec.tool_id] = spec


def _bootstrap() -> None:
    if TOOL_REGISTRY:
        return

    # --- A_READ -----------------------------------------------------------
    _reg(
        ToolSpec(
            tool_id="health_get",
            description="API health and engine skill presence",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/health",
            input_schema=_obj(),
            output_schema=_obj(ok={"type": "boolean"}),
            timeout_sec=15,
            callable=True,
            adapter_name="health_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="workspace_get",
            description="Workspace presence and paper flags",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/workspace",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="workspace_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="universe_get",
            description="Read trader/universe.txt + favorites for pickers",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="scanner",
            api_route="GET /api/universe",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="universe_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="watchlist_get",
            description="Read trader/watchlist.json",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="scanner",
            api_route="GET /api/watchlist",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="watchlist_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="plan_get",
            description="Read trader/plan.json with optional symbol guard",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="exit",
            api_route="GET /api/plan",
            input_schema=_obj(symbol={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="plan_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="charts_get",
            description="Read-only OHLCV chart adapter",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/charts/{symbol}",
            input_schema=_obj(
                symbol={"type": "string"},
                interval={"type": "string"},
                range={"type": "string"},
                offline={"type": "string"},
                include_overlays={"type": "boolean"},
            ),
            output_schema=_obj(),
            callable=True,
            adapter_name="charts_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="timemachine_latest",
            description="Read trader/timemachine.json with symbol guard",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="timemachine",
            api_route="GET /api/timemachine/latest",
            input_schema=_obj(symbol={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="timemachine_latest",
        )
    )
    _reg(
        ToolSpec(
            tool_id="news_latest",
            description="Read persisted news snapshot",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="news",
            api_route="GET /api/news/latest",
            input_schema=_obj(symbol={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="news_latest",
        )
    )
    _reg(
        ToolSpec(
            tool_id="analyst_latest",
            description="Read persisted analyst snapshot",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="analyst",
            api_route="GET /api/analyst/latest",
            input_schema=_obj(symbol={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="analyst_latest",
        )
    )
    _reg(
        ToolSpec(
            tool_id="congress_latest",
            description="Read persisted congressional research snapshot",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="pelosi",
            api_route="GET /api/congress/latest",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="congress_latest",
        )
    )
    _reg(
        ToolSpec(
            tool_id="alerts_list",
            description="List alert rules (read-only)",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="alerts",
            api_route="GET /api/alerts",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="alerts_list",
        )
    )
    _reg(
        ToolSpec(
            tool_id="alerts_clock",
            description="Market clock via alerts tool",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="alerts",
            api_route="GET /api/alerts/clock",
            input_schema=_obj(now={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="alerts_clock",
        )
    )
    _reg(
        ToolSpec(
            tool_id="tickets_preview",
            description="ticket.py show — readiness preview (no approve)",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="broker",
            api_route="POST /api/tickets/preview",
            input_schema=_obj(
                symbol={"type": "string"},
                now={"type": "string"},
                offline_demo={"type": "boolean"},
            ),
            output_schema=_obj(),
            callable=True,
            adapter_name="tickets_preview",
        )
    )
    _reg(
        ToolSpec(
            tool_id="tickets_show",
            description="GET tickets show envelope",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="broker",
            api_route="GET /api/tickets",
            input_schema=_obj(symbol={"type": "string"}, now={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="tickets_show",
        )
    )
    _reg(
        ToolSpec(
            tool_id="broker_status",
            description="Broker adapter status (reads)",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/broker/status",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="broker_status",
        )
    )
    _reg(
        ToolSpec(
            tool_id="broker_mock_journal_get",
            description="Read mock journal (no fills created)",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/broker/mock/journal",
            input_schema=_obj(historical_simulation={"type": "boolean"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="broker_mock_journal_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="broker_mock_account_get",
            description="Read mock account for selected ledger",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/broker/mock/account",
            input_schema=_obj(historical_simulation={"type": "boolean"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="broker_mock_account_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="history_runs",
            description="Recent tool run history",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/history/runs",
            input_schema=_obj(limit={"type": "integer"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="history_runs",
        )
    )
    _reg(
        ToolSpec(
            tool_id="history_scans",
            description="Recent scanner history",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill="scanner",
            api_route="GET /api/history/scans",
            input_schema=_obj(limit={"type": "integer"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="history_scans",
        )
    )
    _reg(
        ToolSpec(
            tool_id="job_get",
            description="Poll background job status",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/jobs/{job_id}",
            input_schema=_obj(job_id={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="job_get",
        )
    )
    _reg(
        ToolSpec(
            tool_id="tools_list",
            description="List registered engine tools from API",
            permission=PermissionClass.A_READ,
            side_effects="none",
            engine_skill=None,
            api_route="GET /api/tools",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=True,
            adapter_name="tools_list",
        )
    )

    # --- B_RESEARCH -------------------------------------------------------
    _reg(
        ToolSpec(
            tool_id="scanner_daily",
            description="Enqueue daily scanner job (may write watchlist)",
            permission=PermissionClass.B_RESEARCH,
            side_effects="may write trader/watchlist.json via job",
            engine_skill="scanner",
            api_route="POST /api/scanner/daily",
            input_schema=_obj(
                symbols={"type": "string"},
                offline={"type": "string"},
                now={"type": "string"},
                limit={"type": "integer"},
                min_price={"type": "number"},
                min_volume={"type": "integer"},
                no_write={"type": "boolean"},
                timeout_sec={"type": "number"},
            ),
            output_schema=_obj(job_id={"type": "string"}),
            timeout_sec=600,
            callable=True,
            adapter_name="scanner_daily",
        )
    )
    _reg(
        ToolSpec(
            tool_id="scanner_orb",
            description="Enqueue ORB scanner job",
            permission=PermissionClass.B_RESEARCH,
            side_effects="may write trader/watchlist.json via job",
            engine_skill="scanner",
            api_route="POST /api/scanner/orb",
            input_schema=_obj(
                symbols={"type": "string"},
                offline={"type": "string"},
                now={"type": "string"},
                at={"type": "string"},
                or_minutes={"type": "integer"},
                max_confirm={"type": "integer"},
                no_write={"type": "boolean"},
                timeout_sec={"type": "number"},
            ),
            output_schema=_obj(job_id={"type": "string"}),
            timeout_sec=600,
            callable=True,
            adapter_name="scanner_orb",
        )
    )
    _reg(
        ToolSpec(
            tool_id="entry_check",
            description="Original entry.py check",
            permission=PermissionClass.B_RESEARCH,
            side_effects="optional trader/entry.json when write=true",
            engine_skill="entry",
            api_route="POST /api/entry/check",
            input_schema=_obj(
                symbol={"type": "string"},
                offline={"type": "string"},
                now={"type": "string"},
                setup={"type": "string"},
                write={"type": "boolean"},
                timeout_sec={"type": "number"},
            ),
            output_schema=_obj(),
            prerequisites=[],
            callable=True,
            adapter_name="entry_check",
        )
    )
    _reg(
        ToolSpec(
            tool_id="exit_plan",
            description="Original exit.py plan",
            permission=PermissionClass.B_RESEARCH,
            side_effects="optional trader/plan.json (or agent research path)",
            engine_skill="exit",
            api_route="POST /api/exit/plan",
            input_schema=_obj(
                symbol={"type": "string"},
                entry={"type": "number"},
                or_high={"type": "number"},
                or_low={"type": "number"},
                stop={"type": "string"},
                target={"type": "string"},
                now={"type": "string"},
                write={"type": "boolean"},
                from_entry={"type": "boolean"},
            ),
            output_schema=_obj(),
            prerequisites=["entry_check when from_entry"],
            callable=True,
            adapter_name="exit_plan",
        )
    )
    _reg(
        ToolSpec(
            tool_id="budget_size",
            description="Original size.py budget",
            permission=PermissionClass.B_RESEARCH,
            side_effects="optional orders.json write",
            engine_skill="budget",
            api_route="POST /api/budget/size",
            input_schema=_obj(
                symbol={"type": "string"},
                now={"type": "string"},
                write={"type": "boolean"},
                plan={"type": "string"},
                budget={"type": "number"},
            ),
            output_schema=_obj(),
            prerequisites=["plan artifact"],
            callable=True,
            adapter_name="budget_size",
        )
    )
    _reg(
        ToolSpec(
            tool_id="risk_check",
            description="Original risk check.py",
            permission=PermissionClass.B_RESEARCH,
            side_effects="optional state/risk.json unless no_write",
            engine_skill="risk",
            api_route="POST /api/risk/check",
            input_schema=_obj(
                symbol={"type": "string"},
                now={"type": "string"},
                no_write={"type": "boolean"},
                orders={"type": "string"},
            ),
            output_schema=_obj(),
            prerequisites=["orders artifact"],
            callable=True,
            adapter_name="risk_check",
        )
    )
    _reg(
        ToolSpec(
            tool_id="timemachine_run",
            description="Enqueue Time Machine run job",
            permission=PermissionClass.B_RESEARCH,
            side_effects="may write timemachine.json",
            engine_skill="timemachine",
            api_route="POST /api/timemachine/run",
            input_schema=_obj(
                symbol={"type": "string"},
                offline={"type": "string"},
                now={"type": "string"},
                replays={"type": "integer"},
                seed={"type": "integer"},
                write={"type": "boolean"},
                use_plan={"type": "boolean"},
            ),
            output_schema=_obj(job_id={"type": "string"}),
            prerequisites=["plan"],
            timeout_sec=900,
            callable=True,
            adapter_name="timemachine_run",
        )
    )
    _reg(
        ToolSpec(
            tool_id="news_check",
            description="Run news.py research (persist optional)",
            permission=PermissionClass.B_RESEARCH,
            side_effects="may write news state / news_latest.json",
            engine_skill="news",
            api_route="POST /api/news/check",
            input_schema=_obj(
                symbol={"type": "string"},
                offline={"type": "string"},
                now={"type": "string"},
                hours={"type": "number"},
                persist={"type": "boolean"},
                dry_run={"type": "boolean"},
            ),
            output_schema=_obj(),
            callable=True,
            adapter_name="news_check",
        )
    )
    _reg(
        ToolSpec(
            tool_id="analyst_research",
            description="Run facts.py company research",
            permission=PermissionClass.B_RESEARCH,
            side_effects="may persist analyst_latest.json",
            engine_skill="analyst",
            api_route="POST /api/analyst/research",
            input_schema=_obj(
                symbol={"type": "string"},
                offline={"type": "string"},
                quarters={"type": "integer"},
                persist={"type": "boolean"},
            ),
            output_schema=_obj(),
            callable=True,
            adapter_name="analyst_research",
        )
    )
    _reg(
        ToolSpec(
            tool_id="congress_research",
            description="House PTR index research",
            permission=PermissionClass.B_RESEARCH,
            side_effects="may persist congress_latest.json",
            engine_skill="pelosi",
            api_route="POST /api/congress/research",
            input_schema=_obj(
                member={"type": "string"},
                year={"type": "integer"},
                offline={"type": "string"},
                persist={"type": "boolean"},
            ),
            output_schema=_obj(),
            callable=True,
            adapter_name="congress_research",
        )
    )
    _reg(
        ToolSpec(
            tool_id="job_cancel",
            description="Cancel a background job owned by the queue",
            permission=PermissionClass.B_RESEARCH,
            side_effects="cancels job process",
            engine_skill=None,
            api_route="POST /api/jobs/{job_id}/cancel",
            input_schema=_obj(job_id={"type": "string"}),
            output_schema=_obj(),
            callable=True,
            adapter_name="job_cancel",
        )
    )

    # --- C_SENSITIVE / X — registered but not callable ----------------------
    denied = [
        ("tickets_approve", "POST /api/tickets/approve", "broker"),
        ("tickets_decline", "POST /api/tickets/decline", "broker"),
        ("tickets_cancel", "POST /api/tickets/cancel", "broker"),
        ("tickets_flatten", "POST /api/tickets/flatten", "broker"),
        ("tickets_fill", "POST /api/tickets/fill", "broker"),
        ("tickets_result", "POST /api/tickets/result", "broker"),
        ("tickets_historical_prepare", "POST /api/tickets/historical/prepare", "broker"),
        ("tickets_historical_approve", "POST /api/tickets/historical/approve", "broker"),
        ("broker_mock_submit", "POST /api/broker/mock/submit", None),
        ("broker_mock_cancel", "POST /api/broker/mock/orders/{id}/cancel", None),
        ("broker_mock_simulate_fill", "POST /api/broker/mock/orders/{id}/simulate-fill", None),
        ("alerts_add", "POST /api/alerts", "alerts"),
        ("alerts_from_plan", "POST /api/alerts/from-plan", "alerts"),
        ("alerts_reset", "POST /api/alerts/reset", "alerts"),
        ("risk_config_mutate", None, "risk"),
    ]
    for tid, route, skill in denied:
        _reg(
            ToolSpec(
                tool_id=tid,
                description=f"PROHIBITED Phase 6.1: {tid}",
                permission=PermissionClass.C_SENSITIVE,
                side_effects="state mutation — denied",
                engine_skill=skill,
                api_route=route,
                input_schema=_obj(),
                output_schema=_obj(),
                callable=False,
                adapter_name=None,
            )
        )
    _reg(
        ToolSpec(
            tool_id="broker_submit",
            description="PROHIBITED — real/paper submit (API 403)",
            permission=PermissionClass.X_FORBIDDEN,
            side_effects="would submit orders — never allowed",
            engine_skill=None,
            api_route="POST /api/broker/submit",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=False,
        )
    )
    _reg(
        ToolSpec(
            tool_id="broker_cancel",
            description="PROHIBITED — live cancel",
            permission=PermissionClass.X_FORBIDDEN,
            side_effects="would cancel live orders",
            engine_skill=None,
            api_route="POST /api/broker/cancel",
            input_schema=_obj(),
            output_schema=_obj(),
            callable=False,
        )
    )
    _reg(
        ToolSpec(
            tool_id="shell_exec",
            description="PROHIBITED — no shell",
            permission=PermissionClass.X_FORBIDDEN,
            side_effects="arbitrary execution",
            engine_skill=None,
            api_route=None,
            input_schema=_obj(),
            output_schema=_obj(),
            callable=False,
        )
    )
    _reg(
        ToolSpec(
            tool_id="filesystem_write",
            description="PROHIBITED — unrestricted filesystem",
            permission=PermissionClass.X_FORBIDDEN,
            side_effects="arbitrary writes",
            engine_skill=None,
            api_route=None,
            input_schema=_obj(),
            output_schema=_obj(),
            callable=False,
        )
    )


_bootstrap()


def list_tools(*, executable_only: bool = False) -> list[ToolSpec]:
    specs = list(TOOL_REGISTRY.values())
    if executable_only:
        return [s for s in specs if s.callable and s.permission in (PermissionClass.A_READ, PermissionClass.B_RESEARCH)]
    return specs


def get_tool(tool_id: str) -> ToolSpec:
    if tool_id not in TOOL_REGISTRY:
        from .permissions import AgentPermissionError

        raise AgentPermissionError("unknown_tool", f"Unknown tool_id {tool_id!r}", tool_id=tool_id)
    return TOOL_REGISTRY[tool_id]


def registry_summary() -> dict[str, Any]:
    specs = list_tools()
    return {
        "total_registered": len(specs),
        "callable": sum(1 for s in specs if s.callable),
        "denied": sum(
            1
            for s in specs
            if s.permission in (PermissionClass.C_SENSITIVE, PermissionClass.X_FORBIDDEN)
        ),
        "by_permission": {
            p.value: sum(1 for s in specs if s.permission == p) for p in PermissionClass
        },
        "original_skills_represented": sorted(
            {s.engine_skill for s in specs if s.engine_skill}
        ),
    }
