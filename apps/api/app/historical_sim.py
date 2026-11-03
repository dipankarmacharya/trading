"""Isolated HISTORICAL SIMULATION workspace (Phase 5.3 prerequisite).

Never writes production trader/orders.json, trader/state/risk.json,
trader/state/broker.json, or the live mock ledger.
Approvals here authorize HISTORICAL SIMULATED mock submit only.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Optional

from .errors import ToolAPIError
from .paths import repo_root
from .security import assert_paper_only, safe_resolve_path, safe_workspace_write_path

HIST_DIR_REL = "trader/state/historical_simulation"
HIST_ORDERS_REL = f"{HIST_DIR_REL}/orders.json"
HIST_RISK_REL = f"{HIST_DIR_REL}/risk.json"
HIST_BROKER_REL = f"{HIST_DIR_REL}/broker.json"
HIST_CONFIG_REL = f"{HIST_DIR_REL}/config.json"
HIST_PLAN_REL = f"{HIST_DIR_REL}/plan.json"

FIXTURE_ORDERS = (
    "engine/day-trader-skill/tests/fixtures/trader-risk/orders-tsla.json"
)
FIXTURE_PLAN = (
    "engine/day-trader-skill/tests/fixtures/trader-budget/plan-tsla.json"
)
FIXTURE_NOW = "2026-10-19 10:15"
FIXTURE_TODAY = "2026-10-19"
EXPECT_FP = "c38dc9bf3e621b26"


def hist_dir(root: Optional[Path] = None) -> Path:
    root = (root or repo_root()).resolve()
    return Path(safe_workspace_write_path(root, None, default_rel=HIST_DIR_REL, label="hist_sim_dir"))


def historical_paths(root: Optional[Path] = None) -> dict[str, Path]:
    root = (root or repo_root()).resolve()
    return {
        "orders": Path(safe_resolve_path(root, HIST_ORDERS_REL, label="hist_orders", must_exist=False) or root / HIST_ORDERS_REL),
        "risk": Path(safe_resolve_path(root, HIST_RISK_REL, label="hist_risk", must_exist=False) or root / HIST_RISK_REL),
        "state": Path(safe_resolve_path(root, HIST_BROKER_REL, label="hist_broker", must_exist=False) or root / HIST_BROKER_REL),
        "config": Path(safe_resolve_path(root, HIST_CONFIG_REL, label="hist_config", must_exist=False) or root / HIST_CONFIG_REL),
        "plan": Path(safe_resolve_path(root, HIST_PLAN_REL, label="hist_plan", must_exist=False) or root / HIST_PLAN_REL),
    }


def ensure_historical_sim_workspace(root: Optional[Path] = None, *, refresh_orders: bool = False) -> dict[str, Any]:
    """Create isolated fixture copies if missing. Never touches production artifacts."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    d = hist_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    paths = historical_paths(root)

    src_orders = root / FIXTURE_ORDERS
    src_plan = root / FIXTURE_PLAN
    src_cfg = root / "trader" / "config.json"
    src_cfg_example = root / "engine" / "day-trader-skill" / "trader-budget" / "config.example.json"

    created = []
    if refresh_orders or not paths["orders"].is_file():
        if not src_orders.is_file():
            raise ToolAPIError("prerequisite", f"fixture missing: {FIXTURE_ORDERS}", status_code=500)
        shutil.copy2(src_orders, paths["orders"])
        created.append(HIST_ORDERS_REL)
    if not paths["plan"].is_file():
        if src_plan.is_file():
            shutil.copy2(src_plan, paths["plan"])
            created.append(HIST_PLAN_REL)
    if not paths["config"].is_file():
        cfg_src = src_cfg if src_cfg.is_file() else src_cfg_example
        if not cfg_src.is_file():
            raise ToolAPIError("prerequisite", "no paper config to copy for historical sim", status_code=500)
        shutil.copy2(cfg_src, paths["config"])
        created.append(HIST_CONFIG_REL)
    # broker.json starts empty — created by ticket.py on first approve
    return {
        "dir": HIST_DIR_REL,
        "paths": {k: str(v.relative_to(root)) if str(v).startswith(str(root)) else str(v) for k, v in paths.items()},
        "created": created,
        "fixture_now": FIXTURE_NOW,
        "fixture_today": FIXTURE_TODAY,
        "note": "HISTORICAL SIMULATION isolated workspace — not production trader/state",
    }


def historical_ticket_options(options: dict[str, Any], root: Optional[Path] = None) -> dict[str, Any]:
    """Merge user options with isolated historical paths + fixture clock."""
    root = (root or repo_root()).resolve()
    ensure_historical_sim_workspace(root)
    out = dict(options)
    out["orders"] = HIST_ORDERS_REL
    out["risk"] = HIST_RISK_REL
    out["state"] = HIST_BROKER_REL
    out["config"] = HIST_CONFIG_REL
    # Always pin fixture clock for historical sim tickets
    out["now"] = out.get("now") or FIXTURE_NOW
    out.setdefault("today", FIXTURE_TODAY)
    return out
