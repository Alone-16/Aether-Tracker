"""
tests/test_d1_sync.py
Unit tests for Cloudflare D1 Sync Protocol v2 (aether_tracker_db).
"""
import json
import sqlite3
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.d1_sync import (
    generate_d1_sql_export,
    get_d1_config,
    preview_d1_sync,
    pull_from_d1,
    push_to_d1,
    sanitize_pull_for_cloud,
    save_d1_config,
    test_d1_connection as d1_test_connection,
)
from backend.db import DDL, _ensure_migrations, record_tombstones, upsert_pulls

client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture
def mock_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)
    _ensure_migrations(conn)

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
    assert "Event Banner ''Jiyan''" in sql_text
    assert filename == "aether_tracker_d1_export_all.sql"

    sql_wuwa, filename_wuwa = generate_d1_sql_export(mock_db, game_id="wuwa")
    assert "wuwa_test_1" in sql_wuwa
    assert "endfield_test_1" not in sql_wuwa
    assert filename_wuwa == "aether_tracker_d1_export_wuwa.sql"


def test_d1_config_and_status(tmp_path, monkeypatch):
    test_env = tmp_path / ".env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", test_env)
    for k in ("CF_ACCOUNT_ID", "CF_D1_DATABASE_ID", "CF_API_TOKEN", "CF_WORKER_URL", "CF_SYNC_TOKEN", "DEPLOYED_WEB_URL"):
        monkeypatch.delenv(k, raising=False)

    config = get_d1_config()
    assert config["database_name"] == "aether_tracker_db"
    assert config["account_id"] == ""

    save_d1_config(
        "acc_123",
        "db_456",
        "tok_789",
        "https://my-worker.workers.dev",
        "aether_tracker_db",
        sync_token="sync_secret_abc",
        deployed_web_url="https://viewer.example.com",
    )
    updated = get_d1_config()
    assert updated["account_id"] == "acc_123"
    assert updated["database_id"] == "db_456"
    assert updated["api_token"] == "tok_789"
    assert updated["worker_url"] == "https://my-worker.workers.dev"
    assert updated["sync_token"] == "sync_secret_abc"
    assert updated["deployed_web_url"] == "https://viewer.example.com"


def test_sanitize_pull_strips_raw_json_and_optionally_hashes_uid():
    row = {
        "game": "silver_palace",
        "account_key": "3601426746",
        "endpoint": "char",
        "dedup_key": "sp_1",
        "ts_ms": 1700000000000,
        "item_name": "Test",
        "rarity": 5,
        "raw_json": '{"nested":"big"}',
    }
    clean = sanitize_pull_for_cloud(row, include_raw_json=False, redact_account_key=True)
    assert clean["raw_json"] is None
    assert clean["account_key"].startswith("acct_")
    assert "3601426746" not in clean["account_key"]

    keep = sanitize_pull_for_cloud(row, include_raw_json=False, redact_account_key=False)
    assert keep["account_key"] == "3601426746"
    assert keep["raw_json"] is None


def test_preview_and_tombstones(mock_db):
    rows = mock_db.execute("SELECT * FROM pulls WHERE game='wuwa'").fetchall()
    assert record_tombstones(mock_db, rows) == 1
    diff = preview_d1_sync(mock_db)
    assert diff["to_upsert"] == 2
    assert diff["to_delete"] == 1

    mock_db.execute("DELETE FROM pulls WHERE dedup_key='wuwa_test_1'")
    mock_db.commit()
    restored = upsert_pulls(mock_db, [dict(rows[0])])
    assert restored == 1
    assert mock_db.execute("SELECT COUNT(*) FROM sync_tombstones").fetchone()[0] == 0
    new_ver = mock_db.execute("SELECT sync_version FROM pulls WHERE dedup_key='wuwa_test_1'").fetchone()[0]
    assert new_ver > 1


def test_push_to_worker_sends_bearer_auth_and_read_models(mock_db, tmp_path, monkeypatch):
    test_env = tmp_path / ".env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", test_env)
    save_d1_config("", "", "", "https://example.workers.dev", "aether_tracker_db", sync_token="secret_token_123456")

    calls = []

    def fake_http(url, method="GET", payload=None, headers=None, timeout=25, max_attempts=3):
        calls.append({"url": url, "method": method, "headers": headers or {}, "body": json.loads(payload.decode()) if payload else None})
        return 200, {"success": True}

    with patch("backend.d1_sync._http_json_with_retry", side_effect=fake_http):
        res = push_to_d1(mock_db)

    assert res["success"] is True
    assert res["pushed_count"] == 2
    assert len(calls) == 2
    assert calls[0]["url"].endswith("/api/sync/pulls")
    assert calls[0]["headers"]["Authorization"] == "Bearer secret_token_123456"
    assert "Idempotency-Key" in calls[0]["headers"]
    assert calls[1]["url"].endswith("/api/sync/read_models")
    assert calls[1]["headers"]["Authorization"] == "Bearer secret_token_123456"
    rm_keys = {m["key"] for m in calls[1]["body"]["models"]}
    assert "dashboard" in rm_keys and "games" in rm_keys


def test_pull_from_worker_paginates_past_2000_rows(mock_db, tmp_path, monkeypatch):
    test_env = tmp_path / ".env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", test_env)
    save_d1_config("", "", "", "https://example.workers.dev", "aether_tracker_db", sync_token="secret_token_123456")

    def make_row(idx):
        return {
            "game": "wuwa",
            "account_key": "default",
            "source": "api",
            "endpoint": "char",
            "pool_type": "1",
            "banner_id": "b1",
            "banner_name": "B1",
            "dedup_key": f"k_{idx}",
            "ts_ms": 1700000000000 + idx,
            "item_id": "1",
            "item_name": f"Item {idx}",
            "item_type": "character",
            "rarity": 3,
            "is_free": 0,
            "kind": "draw",
            "is_deleted": 0,
        }

    pages = [
        [make_row(i) for i in range(1000)],
        [make_row(i) for i in range(1000, 2000)],
        [make_row(i) for i in range(2000, 2250)],
    ]
    seen_offsets = []

    def fake_http(url, **kwargs):
        if "offset=0" in url:
            seen_offsets.append(0)
            return 200, {"pulls": pages[0]}
        if "offset=1000" in url:
            seen_offsets.append(1000)
            return 200, {"pulls": pages[1]}
        if "offset=2000" in url:
            seen_offsets.append(2000)
            return 200, {"pulls": pages[2]}
        return 200, {"pulls": []}

    with patch("backend.d1_sync._http_json_with_retry", side_effect=fake_http):
        res = pull_from_d1(mock_db)

    assert res["success"] is True
    assert seen_offsets == [0, 1000, 2000]
    assert res["total_remote"] == 2250
    assert res["imported_count"] == 2250


def test_pull_rest_api_uses_parameterized_game_id(mock_db, tmp_path, monkeypatch):
    test_env = tmp_path / ".env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", test_env)
    save_d1_config("acc", "db", "tok", "", "aether_tracker_db")

    captured = {}

    def fake_http(url, method="GET", payload=None, headers=None, timeout=20, max_attempts=3):
        captured["body"] = json.loads(payload.decode())
        return 200, {"success": True, "result": [{"results": []}]}

    evil = "wuwa' OR '1'='1"
    with patch("backend.d1_sync._http_json_with_retry", side_effect=fake_http):
        res = pull_from_d1(mock_db, game_id=evil)

    assert res["success"] is True
    assert evil not in captured["body"]["sql"]
    assert captured["body"]["params"][0] == evil


def test_d1_endpoints():
    res = client.get("/api/d1/status")
    assert res.status_code == 200
    data = res.json()
    assert "connected" in data
    assert "database_name" in data
    assert data["database_name"] == "aether_tracker_db"
    assert "pending_total" in data
    assert "sync_token" not in data

    res_sql = client.get("/api/d1/export_sql")
    assert res_sql.status_code == 200
    assert "attachment" in res_sql.headers.get("content-disposition", "")
    assert "aether_tracker_db" in res_sql.text


def test_unconfigured_connection(tmp_path, monkeypatch):
    empty_env = tmp_path / "empty.env"
    monkeypatch.setattr("backend.d1_sync.ENV_PATH", empty_env)
    for k in ("CF_ACCOUNT_ID", "CF_D1_DATABASE_ID", "CF_API_TOKEN", "CF_WORKER_URL", "CF_SYNC_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    res = d1_test_connection()
    assert isinstance(res, dict)
    assert res["connected"] is False
