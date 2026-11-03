"""Local development entrypoint — binds to localhost only by default.

  cd apps/api && source .venv/bin/activate
  PYTHONPATH=. python -m app

Override with env: TRADEROS_HOST / TRADEROS_PORT.
Do NOT expose on 0.0.0.0 without authentication and deployment security.
"""

from __future__ import annotations

import uvicorn

from .settings import get_settings


def main() -> None:
    settings = get_settings()
    if settings.host not in ("127.0.0.1", "localhost", "::1"):
        print(
            f"WARNING: binding to {settings.host} — not recommended without auth/TLS"
        )
    print("TraderOS API (paper-only). Not ready for public internet exposure.")
    print(f"Listening on http://{settings.host}:{settings.port}")
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
