"""News & catalysts via original trader-news/news.py (Phase 4.1 / 4.1.1).

Wraps Yahoo headlines + SEC 8-Ks + % move lines. Does not invent headlines,
sentiment scores, or catalyst tags. Exit 1 = nothing new (not a hard failure).

Attribution (Phase 4.1.1): engine ``ticker`` is the *feed request* symbol Yahoo/SEC
were queried with — not a verified subject company for RSS headlines. Yahoo's
per-ticker RSS routinely mixes competitor/macro stories. TraderOS preserves every
engine field and adds explicit feed vs subject metadata for the UI.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence
from urllib.parse import urlparse

from .errors import ToolAPIError
from .paths import repo_root, workspace_dir
from .db.redaction import redact_argv
from .security import (
    assert_paper_only,
    normalize_symbol,
    safe_resolve_path,
    safe_workspace_write_path,
    sanitize_public_payload,
)
from .tool_runner import ToolRunner

NEWS_LATEST_REL = "trader/news_latest.json"
# Age after which GET latest is labeled stale (hours). Independent of engine --hours window.
STALE_AFTER_HOURS = 6.0
SAFE_LINK_SCHEMES = frozenset({"http", "https"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run_id() -> str:
    return str(uuid.uuid4())


def _fingerprint(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _parse_iso(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def sanitize_source_url(url: Any) -> Optional[str]:
    """Allow only http(s) absolute URLs; reject javascript:, data:, relative junk."""
    if url is None:
        return None
    text = str(url).strip()
    if not text or len(text) > 2048:
        return None
    try:
        parsed = urlparse(text)
    except Exception:
        return None
    if parsed.scheme.lower() not in SAFE_LINK_SCHEMES:
        return None
    if not parsed.netloc:
        return None
    return text


def attribution_for_item(raw: dict[str, Any]) -> dict[str, Any]:
    """Map engine item → feed vs subject attribution (no invented companies).

    Yahoo RSS items only expose title/link/guid/pubDate/description — no issuer
    field. ``parse_rss`` stamps ``ticker`` with the feed query symbol. SEC Atom
    entries are fetched for that ticker's CIK, so the filing *is* that issuer.
    """
    feed = str(raw.get("ticker") or "").strip().upper() or None
    kind = str(raw.get("kind") or "").strip().lower()
    source = str(raw.get("source") or "").strip()

    if kind == "filing" or source == "SEC EDGAR":
        return {
            "feed_ticker": feed,
            "subject_verified": True,
            "subject_basis": "sec_edgar_company_atom",
            "subject_company": None,  # conformed-name not a separate JSON field upstream
            "display_label": (
                f"SEC filing feed for {feed}" if feed else "SEC filing feed"
            ),
            "relevance": "verified_company_feed",
        }

    # Yahoo Finance headlines (and any other non-filing kinds): feed only.
    return {
        "feed_ticker": feed,
        "subject_verified": False,
        "subject_basis": None,
        "subject_company": None,
        "display_label": (
            f"Returned by {feed} feed" if feed else "Returned by symbol feed"
        ),
        "relevance": "feed_only_unverified",
    }


def _normalize_tickers(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [p for p in raw.replace(",", " ").split() if p.strip()]
    elif isinstance(raw, (list, tuple)):
        parts = [str(p).strip() for p in raw if str(p).strip()]
    else:
        raise ToolAPIError("invalid_option", "tickers must be a list or string", status_code=400)
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        sym = normalize_symbol(p)
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def _tool_meta(result: Any) -> dict[str, Any]:
    return {
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "started_at": result.started_at,
        "finished_at": result.finished_at,
        "argv": redact_argv(list(result.argv or [])),
        "stderr": result.stderr,
        "timed_out": result.timed_out,
        "run_id": getattr(result, "run_id", None),
        "input_fingerprint": getattr(result, "input_fingerprint", None),
        "persisted": getattr(result, "persisted", False),
    }


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ToolAPIError(
            "invalid_json",
            f"{path} is not valid JSON: {exc}",
            status_code=422,
        ) from exc


def _normalize_item(raw: Any, *, requested: set[str]) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    ticker = str(raw.get("ticker") or "").strip().upper()
    touches_raw = raw.get("touches")
    touches: list[str] = []
    if isinstance(touches_raw, list):
        for t in touches_raw:
            s = str(t).strip().upper()
            if s:
                touches.append(s)
    if not touches and ticker:
        touches = [ticker]

    if requested:
        # Keep items that touch at least one requested ticker.
        if not any(t in requested for t in touches) and (not ticker or ticker not in requested):
            return None

    link_raw = raw.get("link")
    link = sanitize_source_url(link_raw)
    link_invalid = bool(link_raw) and link is None

    tags = raw.get("tags")
    if not isinstance(tags, list):
        tags = []
    tags = [str(t) for t in tags if t is not None]

    items_codes = raw.get("items")
    if items_codes is not None and not isinstance(items_codes, list):
        items_codes = None

    pub = raw.get("time")
    pub_iso = None
    if pub is not None:
        dt = _parse_iso(pub)
        pub_iso = dt.isoformat().replace("+00:00", "Z") if dt else (str(pub) if pub else None)

    # Preserve engine ``ticker`` exactly (feed association). Do not relabel/delete.
    engine_ticker = ticker or None
    attr = attribution_for_item(
        {
            "ticker": engine_ticker,
            "kind": raw.get("kind"),
            "source": raw.get("source"),
        }
    )

    out: dict[str, Any] = {
        "id": raw.get("id"),
        "source": raw.get("source"),
        "kind": raw.get("kind"),
        "ticker": engine_ticker,  # original engine field = feed request symbol
        "feed_ticker": attr["feed_ticker"],
        "attribution": attr,
        "title": raw.get("title"),
        "summary": raw.get("summary"),
        "link": link,
        "link_invalid": link_invalid,
        "published_at": pub_iso,
        "time": pub_iso,  # engine field alias (publication)
        "touches": touches,  # engine keyword/mention set — not subject verification
        "tags": tags,  # engine keyword tags — not sentiment
        "new": bool(raw.get("new")),
    }
    if raw.get("form") is not None:
        out["form"] = raw.get("form")
    if items_codes is not None:
        out["items"] = [str(x) for x in items_codes]
    if "important" in raw:
        out["important"] = bool(raw.get("important"))
    return out


def _normalize_move(raw: Any, *, requested: set[str]) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    ticker = str(raw.get("ticker") or "").strip().upper()
    if not ticker:
        return None
    if requested and ticker not in requested:
        return None
    mt = raw.get("time")
    mt_iso = None
    if mt is not None:
        dt = _parse_iso(mt)
        mt_iso = dt.isoformat().replace("+00:00", "Z") if dt else str(mt)
    return {
        "ticker": ticker,
        "price": raw.get("price"),
        "prev_close": raw.get("prev_close"),
        "pct": raw.get("pct"),
        "time": mt_iso,
        "moving": bool(raw.get("moving")),
    }


def _shape_news_payload(
    raw: dict[str, Any],
    *,
    requested_tickers: list[str],
    retrieved_at: str,
) -> dict[str, Any]:
    requested = set(requested_tickers)
    items_in = raw.get("items") if isinstance(raw.get("items"), list) else []
    moves_in = raw.get("moves") if isinstance(raw.get("moves"), list) else []
    notes_in = raw.get("notes") if isinstance(raw.get("notes"), list) else []

    items: list[dict[str, Any]] = []
    for it in items_in:
        norm = _normalize_item(it, requested=requested)
        if norm:
            items.append(norm)

    moves: list[dict[str, Any]] = []
    for mv in moves_in:
        norm = _normalize_move(mv, requested=requested)
        if norm:
            moves.append(norm)

    # Symbol integrity: if we asked for specific tickers, reject foreign primary tickers
    # that somehow survived (should already be filtered). Extra safety for mismatch.
    if requested:
        for it in items:
            primary = str(it.get("ticker") or "").upper()
            touches = {str(t).upper() for t in (it.get("touches") or [])}
            if primary and primary not in requested and not (touches & requested):
                raise ToolAPIError(
                    "symbol_mismatch",
                    f"news item ticker {primary} not in requested {sorted(requested)}",
                    status_code=409,
                    details={"item_id": it.get("id"), "requested": sorted(requested)},
                )
        for mv in moves:
            if mv["ticker"] not in requested:
                raise ToolAPIError(
                    "symbol_mismatch",
                    f"move ticker {mv['ticker']} not in requested {sorted(requested)}",
                    status_code=409,
                )

    notes = [str(n) for n in notes_in if n is not None]
    checked = raw.get("checked")
    checked_iso = None
    if checked is not None:
        dt = _parse_iso(checked)
        checked_iso = dt.isoformat().replace("+00:00", "Z") if dt else str(checked)

    verified_count = sum(
        1
        for i in items
        if isinstance(i.get("attribution"), dict) and i["attribution"].get("subject_verified")
    )
    feed_only_count = len(items) - verified_count

    return {
        "checked_at": checked_iso,  # engine clock (--now or wall)
        "retrieved_at": retrieved_at,  # API capture time (separate)
        "tickers": requested_tickers,
        "items": items,
        "moves": moves,
        "notes": notes,
        "item_count": len(items),
        "new_count": sum(1 for i in items if i.get("new")),
        "empty": len(items) == 0,
        "attribution_summary": {
            "verified_company_feed": verified_count,
            "feed_only_unverified": feed_only_count,
            "note": (
                "Engine ticker = Yahoo/SEC feed request symbol. Yahoo RSS has no issuer "
                "field; competitor/macro headlines can appear on a ticker feed. "
                "Only SEC EDGAR company Atom filings are treated as verified company-feed items."
            ),
        },
    }


def news_check(options: dict[str, Any], *, root: Optional[Path] = None) -> dict[str, Any]:
    """Run original news.py --json. Exit 0 = has new; 1 = nothing new; 2 = no tickers."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    run_id = _run_id()
    retrieved_at = _utc_now()

    tickers = _normalize_tickers(options.get("tickers"))
    hours = options.get("hours")
    if hours is not None:
        try:
            hours = float(hours)
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "hours must be a number", status_code=400) from exc
        if hours <= 0 or hours > 24 * 30:
            raise ToolAPIError("invalid_option", "hours out of range", status_code=400)

    move_pct = options.get("move_pct")
    if move_pct is not None:
        try:
            move_pct = float(move_pct)
        except (TypeError, ValueError) as exc:
            raise ToolAPIError("invalid_option", "move_pct must be a number", status_code=400) from exc

    dry_run = bool(options.get("dry_run", False))
    show_all = bool(options.get("show_all") or options.get("all"))
    no_sec = bool(options.get("no_sec"))
    no_moves = bool(options.get("no_moves"))
    persist = bool(options.get("persist", True))
    forms = options.get("forms")
    offline = safe_resolve_path(root, options.get("offline"), label="offline") if options.get("offline") else None

    argv: list[str] = ["--json"]
    if tickers:
        argv.append("--tickers")
        argv.extend(tickers)
    if hours is not None:
        argv.extend(["--hours", str(hours)])
    if show_all:
        argv.append("--all")
    if forms:
        argv.extend(["--forms", str(forms)])
    if no_sec:
        argv.append("--no-sec")
    if no_moves:
        argv.append("--no-moves")
    if move_pct is not None:
        argv.extend(["--move-pct", str(move_pct)])
    # Contact identity is server-side only (SEC_USER_AGENT or trader/config.json).
    if options.get("config"):
        cfg = safe_resolve_path(root, options["config"], label="config")
        argv.extend(["--config", str(cfg)])
    if offline:
        argv.extend(["--offline", offline])
    if options.get("now"):
        argv.extend(["--now", str(options["now"])])
    if dry_run:
        argv.append("--dry-run")
    # Optional path overrides (must stay under allowed roots)
    for key, flag in (
        ("portfolio", "--portfolio"),
        ("watchlist", "--watchlist"),
        ("plan", "--plan"),
        ("state", "--state"),
    ):
        if options.get(key):
            path = safe_resolve_path(root, options[key], label=key)
            if path:
                argv.extend([flag, path])

    fp = _fingerprint({"tool": "news.check", "argv": argv})
    artifacts: list[dict[str, Any]] = []
    if not dry_run:
        artifacts.append({"path": "trader/state/news.json", "kind": "news_state"})
    if persist:
        artifacts.append({"path": NEWS_LATEST_REL, "kind": "news_latest"})

    # Lock when engine may write state OR we persist latest snapshot
    acquire_lock = (not dry_run) or persist
    timeout = float(options.get("timeout_sec") or 120)

    runner = ToolRunner(root)
    result = runner.run(
        "news",
        argv,
        timeout_sec=timeout,
        acquire_lock=acquire_lock,
        lock_timeout_sec=5.0,
        parse_json=True,
        run_id=run_id,
        input_fingerprint=fp,
        artifact_refs=artifacts,
    )

    if result.timed_out:
        raise ToolAPIError("timeout", "news check timed out", status_code=504)

    if result.exit_code == 2:
        msg = (result.stderr or "news: no tickers").strip().splitlines()[-1]
        raise ToolAPIError(
            "no_tickers",
            msg or "no tickers — pass tickers or run scanner first",
            status_code=400,
            details={"exit_code": 2, "stderr": result.stderr},
        )

    if result.exit_code not in (0, 1):
        msg = (result.stderr or result.parse_error or "news check failed").strip()
        raise ToolAPIError(
            "tool_refused",
            msg.splitlines()[-1] if msg else "news check failed",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    if result.parse_error or not isinstance(result.parsed_json, dict):
        msg = (result.stderr or result.parse_error or "news returned no JSON").strip()
        # Distinguish retrieval failure from empty window
        raise ToolAPIError(
            "retrieval_failed",
            msg.splitlines()[-1] if msg else "news retrieval failed — no parseable JSON",
            status_code=422,
            details={"exit_code": result.exit_code, "stderr": result.stderr},
        )

    news = _shape_news_payload(
        result.parsed_json,
        requested_tickers=tickers,
        retrieved_at=retrieved_at,
    )

    has_new = result.exit_code == 0
    unconfirmed: list[str] = list(getattr(result, "unconfirmed", None) or [])
    unconfirmed.append(
        "Headlines are leads, not verified facts — open the source link before acting"
    )
    unconfirmed.append(
        "News research does not change entry, exit, budget, or risk engine outputs"
    )
    unconfirmed.append(
        "Yahoo per-ticker RSS stamps every story with the feed symbol; that does not "
        "confirm the article is about that company. UI labels show 'Returned by <SYM> feed'."
    )
    unconfirmed.append(
        "Engine keyword tags (analyst, deal, earnings, …) are title/summary matches — "
        "not sentiment scores or trading recommendations"
    )
    if news.get("notes"):
        unconfirmed.extend(f"engine note: {n}" for n in news["notes"][:8])
    if news["empty"] and not has_new:
        unconfirmed.append(
            "No items in the selected window (or all already seen). "
            "This is empty research, not a retrieval failure."
        )
    sec_notes = [n for n in (news.get("notes") or []) if "SEC" in n]
    if any("SEC filings skipped" in n for n in news.get("notes") or []):
        unconfirmed.append(
            "SEC unavailable: filings skipped until SEC_USER_AGENT is set in a local "
            ".env (preferred) or a real sec_user_agent in trader/config.json"
        )
    elif sec_notes:
        unconfirmed.append(
            "SEC status from engine notes — filings may be incomplete until UA/CIK resolve"
        )

    wrote = None
    if persist:
        latest_path = Path(
            safe_workspace_write_path(root, None, default_rel=NEWS_LATEST_REL, label="news_latest")
        )
        snapshot = {
            "schema": "traderos.news_latest.v1",
            "run_id": run_id,
            "input_fingerprint": fp,
            "retrieved_at": retrieved_at,
            "checked_at": news.get("checked_at"),
            "tickers": tickers,
            "has_new": has_new,
            "exit_code": result.exit_code,
            "dry_run": dry_run,
            "options": {
                "hours": hours,
                "show_all": show_all,
                "no_sec": no_sec,
                "no_moves": no_moves,
                "forms": forms,
                "offline": offline,
                "now": options.get("now"),
            },
            "news": news,
            "note": (
                "Snapshot of original news.py --json stdout shaped by TraderOS. "
                "Not silently a new live check — compare retrieved_at."
            ),
        }
        latest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = latest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
        tmp.replace(latest_path)
        wrote = {
            "path": NEWS_LATEST_REL,
            "exists": latest_path.is_file(),
            "engine_state": None if dry_run else "trader/state/news.json",
        }

    status = "has_new" if has_new else ("empty" if news["empty"] else "nothing_new")

    return sanitize_public_payload(
        {
            "what": (
                f"news check for {', '.join(tickers)}"
                if tickers
                else "news check (watchlist / plan / portfolio)"
            ),
            "why": "original trader-news/news.py — Yahoo headlines, SEC filings, % moves",
            "data_used": {
                "tickers": tickers or None,
                "hours": hours,
                "show_all": show_all,
                "no_sec": no_sec,
                "no_moves": no_moves,
                "forms": forms,
                "offline": offline,
                "now": options.get("now"),
                "dry_run": dry_run,
                "checked_at": news.get("checked_at"),
                "retrieved_at": retrieved_at,
                "has_new": has_new,
                "status": status,
                "item_count": news["item_count"],
                "new_count": news["new_count"],
            },
            "unconfirmed": unconfirmed,
            "run_id": run_id,
            "input_fingerprint": fp,
            "as_of": retrieved_at,
            "paper": True,
            "note": (
                "Upstream news tags are keyword classifications on titles/summaries, "
                "not AI sentiment. Exit 1 means nothing new since last check — not failure. "
                "This module never alters technical entry/risk signals."
            ),
            "tool": _tool_meta(result),
            "wrote": wrote,
            "fresh": True,
            "from_cache": False,
            "has_new": has_new,
            "status": status,
            "news": news,
        }
    )


def load_latest_news(
    *,
    root: Optional[Path] = None,
    symbol: Optional[str] = None,
) -> dict[str, Any]:
    """Read last persisted news snapshot. Not a silent re-run."""
    root = (root or repo_root()).resolve()
    assert_paper_only(root)
    path = workspace_dir(root) / "news_latest.json"
    if not path.is_file():
        raise ToolAPIError(
            "missing_data",
            "trader/news_latest.json not found — run POST /api/news/check first",
            status_code=404,
        )
    doc = _load_json(path)
    if not isinstance(doc, dict):
        raise ToolAPIError("invalid_json", "news_latest.json has unexpected shape", status_code=422)

    tickers = [str(t).upper() for t in (doc.get("tickers") or []) if t]
    want: Optional[str] = None
    if symbol:
        want = normalize_symbol(symbol)
        if tickers and want not in tickers:
            raise ToolAPIError(
                "symbol_mismatch",
                f"latest news research is for {tickers}, not {want}",
                status_code=409,
                details={"artifact_tickers": tickers, "requested": want},
            )

    news = doc.get("news") if isinstance(doc.get("news"), dict) else {}
    items = news.get("items") if isinstance(news.get("items"), list) else []
    moves = news.get("moves") if isinstance(news.get("moves"), list) else []

    if want:
        items = [
            it
            for it in items
            if isinstance(it, dict)
            and (
                str(it.get("ticker") or "").upper() == want
                or str(it.get("feed_ticker") or "").upper() == want
                or want in [str(t).upper() for t in (it.get("touches") or [])]
            )
        ]
        moves = [
            mv
            for mv in moves
            if isinstance(mv, dict) and str(mv.get("ticker") or "").upper() == want
        ]

    # Re-sanitize links + ensure attribution on every read (older snapshots too)
    shaped_items: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        shaped = dict(it)
        link = sanitize_source_url(shaped.get("link"))
        shaped["link"] = link
        shaped["link_invalid"] = bool(it.get("link")) and link is None
        if not isinstance(shaped.get("attribution"), dict):
            attr = attribution_for_item(shaped)
            shaped["feed_ticker"] = attr["feed_ticker"]
            shaped["attribution"] = attr
        shaped_items.append(shaped)
    items = shaped_items

    retrieved_at = doc.get("retrieved_at")
    stale = False
    age_hours: Optional[float] = None
    dt = _parse_iso(retrieved_at)
    if dt:
        age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        stale = age_hours > STALE_AFTER_HOURS

    verified_count = sum(
        1
        for i in items
        if isinstance(i.get("attribution"), dict) and i["attribution"].get("subject_verified")
    )
    shaped_news = {
        **news,
        "items": items,
        "moves": moves,
        "item_count": len(items),
        "new_count": sum(1 for i in items if isinstance(i, dict) and i.get("new")),
        "empty": len(items) == 0,
        "retrieved_at": retrieved_at,
        "attribution_summary": {
            "verified_company_feed": verified_count,
            "feed_only_unverified": len(items) - verified_count,
            "note": (
                "Engine ticker = feed request symbol. Yahoo RSS does not verify issuer; "
                "only SEC EDGAR company Atom filings count as verified company-feed items."
            ),
        },
    }

    return sanitize_public_payload(
        {
            "what": "loaded trader/news_latest.json",
            "why": "prior news research snapshot — not a new live check",
            "data_used": {
                "path": NEWS_LATEST_REL,
                "tickers": tickers,
                "filter_symbol": want,
                "retrieved_at": retrieved_at,
                "checked_at": doc.get("checked_at"),
                "has_new": doc.get("has_new"),
                "exit_code": doc.get("exit_code"),
                "age_hours": round(age_hours, 3) if age_hours is not None else None,
                "stale_after_hours": STALE_AFTER_HOURS,
            },
            "unconfirmed": [
                "This is a cached snapshot from a previous research run",
                *(
                    [
                        f"Snapshot is older than {STALE_AFTER_HOURS:g}h — re-run news research for freshness"
                    ]
                    if stale
                    else []
                ),
                "News does not alter technical entry/risk signals",
            ],
            "run_id": doc.get("run_id"),
            "input_fingerprint": doc.get("input_fingerprint"),
            "as_of": _utc_now(),
            "paper": True,
            "fresh": not stale,
            "from_cache": True,
            "stale": stale,
            "has_new": bool(doc.get("has_new")),
            "status": "stale_cache" if stale else "cached",
            "news": shaped_news,
            "options": doc.get("options"),
            "note": doc.get("note"),
        }
    )
