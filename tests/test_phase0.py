"""
tests/test_phase0.py
Phase 0 smoke tests — no game credentials needed.
"""
import json
import sys
from pathlib import Path

# Make backend importable
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest


def test_db_schema_creates():
    """DB schema can be applied to an in-memory SQLite."""
    import sqlite3
    from backend.db import DDL

    conn = sqlite3.connect(":memory:")
    conn.executescript(DDL)
    # Verify tables exist
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    assert "pulls" in tables
    assert "refresh_log" in tables


def test_upsert_dedup():
    """Duplicate inserts (same game+account_key+endpoint+dedup_key) are ignored."""
    import sqlite3
    from backend.db import DDL, upsert_pulls

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)

    record = {
        "game": "test_game",
        "account_key": "default",
        "source": "api",
        "endpoint": "char",
        "pool_type": None,
        "banner_id": None,
        "banner_name": None,
        "dedup_key": "abc123",
        "ts_ms": 1_000_000,
        "item_id": "item_1",
        "item_name": "Test Item",
        "item_type": "character",
        "rarity": 6,
        "is_free": 0,
        "kind": "draw",
        "raw_json": "{}",
    }

    n1 = upsert_pulls(conn, [record])
    assert n1 == 1

    n2 = upsert_pulls(conn, [record])
    assert n2 == 0, "Duplicate insert should be ignored"


def test_redact_strips_token():
    """Redacting filter strips token= from log messages."""
    from backend.redact import _sanitize

    msg = "https://example.com/api?token=supersecret123&foo=bar"
    out = _sanitize(msg)
    assert "supersecret123" not in out
    assert "token" in out or "REDACTED" in out


def test_plugin_loader_empty_dir(tmp_path):
    """Plugin loader handles an empty games/ dir gracefully."""
    import importlib
    import backend.plugin_loader as pl

    original = pl.GAMES_DIR
    pl.GAMES_DIR = tmp_path  # patch to temp dir
    try:
        plugins = pl.load_plugins()
        assert plugins == {}
    finally:
        pl.GAMES_DIR = original
        pl.load_plugins()  # reload real plugins


def test_validate_game_id_rejects_unknown():
    """validate_game_id returns False for strings not in the plugin registry."""
    import backend.plugin_loader as pl
    pl.load_plugins()  # ensure registry is populated
    assert not pl.validate_game_id("../../etc/passwd")
    assert not pl.validate_game_id("")
    assert not pl.validate_game_id("nonexistent_game")


def test_pity_engine_basic():
    """Pity counter advances correctly and resets on top-rarity pull."""
    from backend.pity_engine import AnnotatedPull, annotate_group

    def make_pull(seq, rarity, kind="draw", is_free=False):
        return AnnotatedPull(
            id=seq, game="test", account_key="default", source="api",
            endpoint="char", pool_type="Special", banner_id="banner_A",
            banner_name="Test Banner", dedup_key=str(seq), ts_ms=seq * 1000,
            item_id=f"item_{seq}", item_name=f"Item {seq}", item_type="character",
            rarity=rarity, is_free=is_free, kind=kind, raw_json="{}",
        )

    pulls = [make_pull(i, 4) for i in range(1, 10)]  # 9× 4★
    pulls.append(make_pull(10, 6))                     # 6★ at pity 9

    group_cfg = {
        "id": "special",
        "label": "Special",
        "match": {"endpoint": "char", "pool_type": "Special"},
        "scope": "per_banner",
        "hard_pity": 80,
        "count_free_pulls": False,
        "counter_carries_across_banners": False,
        "guarantee": {"type": "none"},
    }

    annotate_group(pulls, group_cfg, [], top_rarity=6)

    # The 6★ pull at index 9 should have pity_before = 9
    top_pull = pulls[9]
    assert top_pull.is_top_rarity is True
    assert top_pull.pity_before == 9
    assert top_pull.pity_after == 0  # resets after top


def test_pity_engine_free_pull_excluded():
    """is_free pulls do not advance the pity counter."""
    from backend.pity_engine import AnnotatedPull, annotate_group

    def make_pull(seq, rarity, is_free=False):
        return AnnotatedPull(
            id=seq, game="test", account_key="default", source="api",
            endpoint="char", pool_type="Special", banner_id="banner_A",
            banner_name="Test", dedup_key=str(seq), ts_ms=seq * 1000,
            item_id=f"item_{seq}", item_name=f"Item {seq}", item_type="character",
            rarity=rarity, is_free=is_free, kind="draw", raw_json="{}",
        )

    # 5 free 4★, then 5 paid 4★, then 6★ → pity should be 5 (only paid count)
    pulls = [make_pull(i, 4, is_free=True) for i in range(1, 6)]
    pulls += [make_pull(i, 4, is_free=False) for i in range(6, 11)]
    pulls.append(make_pull(11, 6, is_free=False))

    group_cfg = {
        "id": "special",
        "match": {"endpoint": "char", "pool_type": "Special"},
        "scope": "per_banner",
        "hard_pity": 80,
        "count_free_pulls": False,
        "counter_carries_across_banners": False,
        "guarantee": {"type": "none"},
    }

    annotate_group(pulls, group_cfg, [], top_rarity=6)
    top_pull = pulls[-1]
    assert top_pull.pity_before == 5, f"Expected 5, got {top_pull.pity_before}"


def test_redact_handles_primitive_types():
    """RedactingFilter preserves integers and floats without breaking %d/%f formatting."""
    import logging
    from backend.redact import RedactingFilter

    f = RedactingFilter()
    rec = logging.LogRecord(
        name="httpx",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg='HTTP Request: %s %s "%s %d %s"',
        args=("GET", "http://127.0.0.1:8000/api?token=secret123", "HTTP/1.1", 400, "Bad Request"),
        exc_info=None,
    )
    f.filter(rec)
    formatted = rec.getMessage()
    assert "secret123" not in formatted
    assert "400 Bad Request" in formatted


def test_api_health_and_games():
    """Test health and games API endpoints using TestClient."""
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app, base_url="http://127.0.0.1")
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}

    res = client.get("/api/games")
    assert res.status_code == 200
    games = res.json()
    assert isinstance(games, list)
    assert any(g["id"] == "endfield" for g in games)


def test_origin_check_blocks_cross_origin():
    """Cross-origin POST requests are blocked by middleware."""
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app, base_url="http://127.0.0.1")
    # Evil origin
    res = client.post(
        "/api/games/endfield/refresh",
        headers={"Origin": "http://evil.com"},
    )
    assert res.status_code == 403
    assert "Forbidden" in res.json().get("detail", "")


def test_refresh_error_lifecycle(monkeypatch):
    """Triggering refresh propagates error & hint properly when get_link fails."""
    import time
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.redact import CredentialError

    def mock_get_link(game_id):
        raise CredentialError("Credential retrieval failed.", hint="Please open in-game history.")

    monkeypatch.setattr("backend.jobs.run_get_link", mock_get_link)

    client = TestClient(app, base_url="http://127.0.0.1")
    res = client.post("/api/games/endfield/refresh")
    assert res.status_code == 202
    assert "job_id" in res.json()

    # Poll status until finished
    for _ in range(20):
        time.sleep(0.1)
        st = client.get("/api/games/endfield/refresh/status").json()
        if st.get("state") in ("done", "failed"):
            break

    assert st["state"] == "failed"
    assert "Credential retrieval failed" in st["message"]
    assert st["hint"] == "Please open in-game history."


def test_dashboard_endpoint():
    """Verify /api/dashboard aggregates cross-game summary, pities, and recent drops."""
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app, base_url="http://127.0.0.1")
    res = client.get("/api/dashboard")
    assert res.status_code == 200
    data = res.json()
    assert "summary" in data
    assert "games" in data
    assert "closest_pity_groups" in data
    assert "recent_drops_feed" in data
    assert data["summary"]["tracked_games_count"] >= 1
    assert isinstance(data["games"], list)
    assert any(g["id"] == "wuwa" for g in data["games"])


def test_search_endpoint():
    """Verify /api/search returns matching pull items."""
    from fastapi.testclient import TestClient
    from backend.main import app

    client = TestClient(app, base_url="http://127.0.0.1")
    # Search for an item or empty string
    res_empty = client.get("/api/search?q=")
    assert res_empty.status_code == 200
    assert res_empty.json() == []

    res_search = client.get("/api/search?q=a")
    assert res_search.status_code == 200
    assert isinstance(res_search.json(), list)



