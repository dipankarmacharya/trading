"""Local development entrypoint — binds to localhost only by default.

  cd apps/api && source .venv/bin/activate
  PYTHONPATH=. python -m app

Override with env: TRADEROS_HOST / TRADEROS_PORT.
Do NOT expose on 0.0.0.0 without authentication and deployment security.
"""

from __future__ import annotations

import uvicorn

from .local_env import load_local_env, sec_user_agent_configured, sec_user_agent_source
from .settings import get_settings


def main() -> None:
    loaded = load_local_env()
    settings = get_settings()
    if settings.host not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"WARNING: binding to {settings.host} — not recommended without auth/TLS"
        )
    print("TraderOS API (paper-only). Not ready for public internet exposure.")
    print(f"Listening on http://{settings.host}:{settings.port}")
    if loaded:
        print(f"Loaded local env file(s): {len(loaded)} (paths not containing secrets)")
    # Never print the User-Agent string — only configuration status.
    print(
        "SEC User-Agent for news/analyst: "
        + (
            f"configured via {sec_user_agent_source()}"
            if sec_user_agent_configured()
            else "NOT configured (live SEC will fail / filings skipped)"
        )
    )
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
