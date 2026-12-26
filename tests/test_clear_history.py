"""
tests/test_clear_history.py
Test suite for clearing pull history:
- Per-game clearing for all games: wuwa, endfield, nte
- Cross-game master clearing via /api/games/all/pulls and /api/pulls
- Validation error handling for non-existent game IDs
"""
import pytest
from fastapi.testclient import TestClient

from backend.db import get_conn, upsert_pulls
from backend.main import app


@pytest.fixture
def isolated_db(monkeypatch, tmp_path):
    """Run tests in an isolated temporary SQLite database."""
    import sqlite3
    from backend.db import DDL
    temp_db = tmp_path / "test_clear_history.db"
    conn = sqlite3.connect(temp_db, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)
    monkeypatch.setattr("backend.db.get_conn", lambda: conn)
    monkeypatch.setattr("backend.main.get_conn", lambda: conn)
    yield conn
    conn.close()


def make_sample_pull(game: str, item_name: str, rarity: int, dedup_key: str):
    return {
        "game": game,
        "account_key": "default",
        "source": "import",
        "endpoint": "char",
        "pool_type": "char_event",
        "banner_id": "b1",
        "banner_name": "Standard Banner",
        "dedup_key": dedup_key,
        "ts_ms": 1700000000000,
        "item_id": "i1",
        "item_name": item_name,
        "item_type": "character",
        "rarity": rarity,
        "is_free": 0,
        "kind": "draw",
        "raw_json": "{}",
    }


def test_clear_history_per_game(isolated_db):
    client = TestClient(app, base_url="http://127.0.0.1")

    # Insert sample pulls for each game
    upsert_pulls(isolated_db, [
        make_sample_pull("wuwa", "Jiyan", 5, "wuwa-1"),
        make_sample_pull("wuwa", "Baizhi", 4, "wuwa-2"),
        make_sample_pull("endfield", "Perlica", 6, "endfield-1"),
        make_sample_pull("nte", "Nanally", 5, "nte-1"),
    ])

    cur = isolated_db.cursor()
    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 4

    # 1. Clear WuWa history
    res = client.delete("/api/games/wuwa/pulls")
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["game_id"] == "wuwa"
    assert data["deleted_count"] == 2

    # Verify WuWa is empty, but Endfield and NTE still exist
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'wuwa'")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'endfield'")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'nte'")
    assert cur.fetchone()[0] == 1

    # 2. Clear Endfield history
    res_ef = client.delete("/api/games/endfield/pulls")
    assert res_ef.status_code == 200
    assert res_ef.json()["deleted_count"] == 1

    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'endfield'")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'nte'")
    assert cur.fetchone()[0] == 1

    # 3. Clear NTE history
    res_nte = client.delete("/api/games/nte/pulls")
    assert res_nte.status_code == 200
    assert res_nte.json()["deleted_count"] == 1

    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 0


def test_clear_all_games_history(isolated_db):
    client = TestClient(app, base_url="http://127.0.0.1")

    # Insert sample pulls across all 3 games
    upsert_pulls(isolated_db, [
        make_sample_pull("wuwa", "Jiyan", 5, "wuwa-1"),
        make_sample_pull("endfield", "Perlica", 6, "endfield-1"),
        make_sample_pull("nte", "Nanally", 5, "nte-1"),
    ])

    cur = isolated_db.cursor()
    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 3

    # Clear all via /api/games/all/pulls
    res = client.delete("/api/games/all/pulls")
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["game_id"] == "all"
    assert data["deleted_count"] == 3

    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 0

    # Also test /api/pulls endpoint
    upsert_pulls(isolated_db, [
        make_sample_pull("wuwa", "Yinlin", 5, "wuwa-2"),
    ])
    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 1

    res_all2 = client.delete("/api/pulls")
    assert res_all2.status_code == 200
    assert res_all2.json()["deleted_count"] == 1
    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 0


def test_clear_invalid_game(isolated_db):
    client = TestClient(app, base_url="http://127.0.0.1")
    res = client.delete("/api/games/unknown_game_xyz/pulls")
    assert res.status_code == 404


def test_snapshot_and_rollback(isolated_db):
    client = TestClient(app, base_url="http://127.0.0.1")

    # Insert 2 wuwa pulls and 1 endfield pull
    upsert_pulls(isolated_db, [
        make_sample_pull("wuwa", "Jiyan", 5, "wuwa-1"),
        make_sample_pull("wuwa", "Baizhi", 4, "wuwa-2"),
        make_sample_pull("endfield", "Perlica", 6, "endfield-1"),
    ])

    cur = isolated_db.cursor()
    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 3

    # Clear wuwa pulls
    res = client.delete("/api/games/wuwa/pulls")
    assert res.status_code == 200
    data = res.json()
    assert data["deleted_count"] == 2
    assert "snapshot" in data
    assert data["snapshot"] is not None
    snap_id = data["snapshot"]["snapshot_id"]
    assert snap_id.startswith("snap_")
    assert data["snapshot"]["pull_count"] == 2

    # Verify WuWa is 0, Endfield still 1
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'wuwa'")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'endfield'")
    assert cur.fetchone()[0] == 1

    # Check snapshots listing endpoint
    res_list = client.get("/api/d1/snapshots?game=wuwa")
    assert res_list.status_code == 200
    list_data = res_list.json()
    assert list_data["success"] is True
    assert any(s["snapshot_id"] == snap_id for s in list_data["snapshots"])

    # Rollback snapshot
    res_rb = client.post(f"/api/d1/snapshots/{snap_id}/rollback")
    assert res_rb.status_code == 200
    rb_data = res_rb.json()
    assert rb_data["success"] is True
    assert rb_data["restored_count"] == 2

    # Verify WuWa pulls are restored in the database!
    cur.execute("SELECT COUNT(*) FROM pulls WHERE game = 'wuwa'")
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT COUNT(*) FROM pulls")
    assert cur.fetchone()[0] == 3

    # Test manual snapshot creation
    res_create = client.post("/api/d1/snapshots/create", json={"game": "wuwa", "reason": "test_backup"})
    assert res_create.status_code == 200
    manual_snap = res_create.json()["snapshot"]
    assert manual_snap["pull_count"] == 2

    # Test snapshot deletion
    res_del = client.delete(f"/api/d1/snapshots/{manual_snap['snapshot_id']}")
    assert res_del.status_code == 200

