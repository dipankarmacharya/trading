"""GET /api/universe — symbol picker source of truth."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[3]


def _isolate_root() -> tempfile.TemporaryDirectory:
    tmp = tempfile.TemporaryDirectory(prefix="traderos-universe-")
    root = Path(tmp.name)
    (root / "engine").mkdir()
    os.symlink(
        REPO / "engine" / "day-trader-skill",
        root / "engine" / "day-trader-skill",
        target_is_directory=True,
    )
    shutil.copy2(REPO / "ENGINE_SHA.txt", root / "ENGINE_SHA.txt")
    (root / "trader").mkdir()
    return tmp


class UniverseApiTests(unittest.TestCase):
    def test_universe_empty_and_populated(self):
        tmp = _isolate_root()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        os.environ["TRADEROS_ROOT"] = str(root)
        # Fresh import path for client after env — use existing app with monkeypatched root via TRADEROS_ROOT if supported
        from app import paths
        from app.scanner import load_universe

        empty = load_universe(root)
        self.assertFalse(empty["exists"] or empty["count"] > 0)
        self.assertEqual(empty["symbols"], [])

        uni = root / "trader" / "universe.txt"
        uni.write_text("TSLA|Tesla, Inc.\nAAPL|Apple Inc.\nTSLA|dup\n", encoding="utf-8")
        (root / "trader" / "favorites.txt").write_text(
            "NVDA|NVIDIA Corporation\nAAPL|Apple Inc.\n",
            encoding="utf-8",
        )
        (root / "trader" / "watchlist.json").write_text(
            '{"hits":[{"symbol":"TSLA","setups":["x"]}],"mode":"daily"}',
            encoding="utf-8",
        )
        loaded = load_universe(root)
        self.assertTrue(loaded["exists"])
        # NVDA from favorites merged into symbols
        self.assertEqual(loaded["count"], 3)
        self.assertEqual(
            [s["symbol"] for s in loaded["symbols"]],
            ["TSLA", "AAPL", "NVDA"],
        )
        self.assertEqual([f["symbol"] for f in loaded["favorites"]], ["NVDA", "AAPL"])
        self.assertEqual(loaded["recent"][0]["symbol"], "TSLA")

        # HTTP envelope
        from app.main import app

        client = TestClient(app)
        # Patch repo_root used by endpoint — endpoint calls load_universe() without root.
        # Ensure TRADEROS_ROOT / paths.repo_root points at isolate if configured.
        # Fall back: call load_universe directly already covered; hit live workspace if isolate not wired.
        # Prefer monkeypatch:
        import app.scanner as scanner_mod
        import app.main as main_mod

        orig = scanner_mod.load_universe
        scanner_mod.load_universe = lambda root=None: loaded
        try:
            res = client.get("/api/universe")
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertIn("universe", body)
            self.assertEqual(body["universe"]["count"], 3)
            self.assertEqual(len(body["universe"]["favorites"]), 2)
            self.assertIn("NVDA", [f["symbol"] for f in body["universe"]["favorites"]])
        finally:
            scanner_mod.load_universe = orig


if __name__ == "__main__":
    unittest.main()
