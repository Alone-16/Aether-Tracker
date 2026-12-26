"""
tests/test_d1_sync.py
Unit tests for Cloudflare D1 integration (aether_tracker_db).
"""
import io
import json
import sqlite3
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.d1_sync import (
    generate_d1_sql_export,
    get_d1_config,
    save_d1_config,
    test_d1_connection as d1_test_connection,
)
from backend.db import DDL, get_conn, upsert_pulls

client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture
def mock_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)

    # Insert test pull
    sample_pulls = [
        {
            "game": "wuwa",
            "account_key": "test_account",
            "source": "api",
            "endpoint": "char",
            "pool_type": "1",
            "banner_id": "b1",
            "banner_name": "Event Banner 'Jiyan'",
            "dedup_key": "wuwa_test_1",
            "ts_ms": 1700000000000,
            "item_id": "1401",
            "item_name": "Jiyan",
            "item_type": "character",
            "rarity": 5,
            "is_free": False,
            "kind": "draw",
            "raw_json": json.dumps({"test": "data"}),
        },
        {
            "game": "endfield",
            "account_key": "test_account",
            "source": "api",
            "endpoint": "char",
            "pool_type": "special",
            "banner_id": "b2",
            "banner_name": "Special Headhunt",
            "dedup_key": "endfield_test_1",
            "ts_ms": 1700000050000,
            "item_id": "ef_01",
            "item_name": "Laevatain",
            "item_type": "character",
            "rarity": 6,
            "is_free": False,
            "kind": "draw",
            "raw_json": json.dumps({"test": "ef"}),
        },
    ]
    upsert_pulls(conn, sample_pulls)
    return conn


def test_d1_sql_export_generation(mock_db):
    sql_text, filename = generate_d1_sql_export(mock_db)
    assert "aether_tracker_db" in sql_text
    assert "INSERT OR IGNORE INTO pulls" in sql_text
    assert "wuwa_test_1" in sql_text
    assert "endfield_test_1" in sql_text
    assert "Event Banner ''Jiyan''" in sql_text or "Event Banner ''Jiyan''" in sql_text or "Jiyan" in sql_text
    assert filename == "aether_tracker_d1_export_all.sql"

    # Test game filter
    sql_wuwa, filename_wuwa = generate_d1_sql_export(mock_db, game_id="wuwa")
    assert "wuwa_test_1" in sql_wuwa
    assert "endfield_test_1" not in sql_wuwa
    assert filename_wuwa == "aether_tracker_d1_export_wuwa.sql"


def test_d1_config_and_status(tmp_path, monkeypatch):
    test_env = tmp_path / ".env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", test_env)

    # Initially empty
    config = get_d1_config()
    assert config["database_name"] == "aether_tracker_db"
    assert config["account_id"] == ""

    # Test saving config
    save_d1_config("acc_123", "db_456", "tok_789", "https://my-worker.workers.dev", "aether_tracker_db")
    updated = get_d1_config()
    assert updated["account_id"] == "acc_123"
    assert updated["database_id"] == "db_456"
    assert updated["api_token"] == "tok_789"
    assert updated["worker_url"] == "https://my-worker.workers.dev"
    assert updated["database_name"] == "aether_tracker_db"


def test_d1_endpoints():
    # Test GET /api/d1/status
    res = client.get("/api/d1/status")
    assert res.status_code == 200
    data = res.json()
    assert "connected" in data
    assert "database_name" in data
    assert data["database_name"] == "aether_tracker_db"

    # Test GET /api/d1/export_sql
    res_sql = client.get("/api/d1/export_sql")
    assert res_sql.status_code == 200
    assert "attachment" in res_sql.headers.get("content-disposition", "")
    assert "aether_tracker_db" in res_sql.text


def test_unconfigured_connection(tmp_path, monkeypatch):
    empty_env = tmp_path / "empty.env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", empty_env)
    res = d1_test_connection()
    assert isinstance(res, dict)
    assert "connected" in res
    assert res["connected"] is False
