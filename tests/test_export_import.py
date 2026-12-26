"""
tests/test_export_import.py
Comprehensive test suite for Aether Tracker Export and Import capabilities:
- Aether JSON Backup (Full & Lossless)
- WuWa Tracker compatible JSON export and import
- CSV / Excel spreadsheet export and import
- Master all-games tracker backup
- Pre-import analysis & preview
- Deduplication and conflict handling
- REST API endpoints
"""
import io
import json
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.db import get_conn, upsert_pulls
from backend.export_import import (
    execute_import,
    export_all_games,
    export_game,
    parse_and_preview_import,
)
from backend.main import app


client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def setup_sample_data(monkeypatch):
    import sqlite3
    from backend.db import DDL, _local
    test_conn = sqlite3.connect(":memory:", check_same_thread=False)
    test_conn.row_factory = sqlite3.Row
    test_conn.executescript(DDL)
    monkeypatch.setattr(_local, "conn", test_conn, raising=False)
    monkeypatch.setattr("backend.db.get_conn", lambda: test_conn)
    monkeypatch.setattr("backend.main.get_conn", lambda: test_conn)

    conn = test_conn
    # Insert a predictable pair of pulls for wuwa and endfield
    sample_wuwa = [
        {
            "game": "wuwa",
            "account_key": "default",
            "source": "api",
            "endpoint": "char",
            "pool_type": "1",
            "banner_id": "1",
            "banner_name": "Featured Resonator",
            "dedup_key": "test_wuwa_pull_1",
            "ts_ms": 1780000000000,
            "item_id": "1101",
            "item_name": "Jiyan",
            "item_type": "character",
            "rarity": 5,
            "is_free": 0,
            "kind": "draw",
            "raw_json": json.dumps({
                "cardPoolType": "Resonators Accurate Modulation",
                "resourceId": 1101,
                "qualityLevel": 5,
                "resourceType": "Resonator",
                "name": "Jiyan",
                "count": 1,
                "time": "2026-05-22 10:00:00",
            }),
        },
        {
            "game": "wuwa",
            "account_key": "default",
            "source": "api",
            "endpoint": "weapon",
            "pool_type": "2",
            "banner_id": "2",
            "banner_name": "Featured Weapon",
            "dedup_key": "test_wuwa_pull_2",
            "ts_ms": 1780000010000,
            "item_id": "21010013",
            "item_name": "Verdant Summit",
            "item_type": "weapon",
            "rarity": 5,
            "is_free": 0,
            "kind": "draw",
            "raw_json": json.dumps({
                "cardPoolType": "Weapons Accurate Modulation",
                "resourceId": 21010013,
                "qualityLevel": 5,
                "resourceType": "Weapon",
                "name": "Verdant Summit",
                "count": 1,
                "time": "2026-05-22 10:05:00",
            }),
        },
    ]
    upsert_pulls(conn, sample_wuwa)


def test_export_game_aether_json():
    conn = get_conn()
    content, media_type, filename = export_game(conn, "wuwa", fmt="aether_json")
    assert media_type == "application/json"
    assert filename.startswith("aether-backup-wuwa_")
    assert filename.endswith(".json")

    data = json.loads(content)
    assert data["app"] == "Aether Tracker"
    assert data["export_type"] == "aether_tracker_backup"
    assert data["game_id"] == "wuwa"
    assert data["total_pulls"] >= 2
    assert "pulls" in data
    first_pull = data["pulls"][0]
    assert "ts_ms" in first_pull
    assert "time" in first_pull
    assert "item_name" in first_pull


def test_export_game_wuwa_tracker():
    conn = get_conn()
    content, media_type, filename = export_game(conn, "wuwa", fmt="wuwa_tracker")
    assert media_type == "application/json"
    assert "wuwatracker-pulls_" in filename

    data = json.loads(content)
    assert data["source"] == "Aether Tracker"
    assert "pulls" in data
    assert len(data["pulls"]) >= 2
    p = data["pulls"][0]
    assert "cardPoolType" in p
    assert "qualityLevel" in p
    assert "resourceType" in p
    assert "name" in p
    assert "time" in p


def test_export_game_csv():
    conn = get_conn()
    content, media_type, filename = export_game(conn, "wuwa", fmt="csv")
    assert media_type == "text/csv; charset=utf-8"
    assert filename.startswith("aether-wuwa-history_")
    assert filename.endswith(".csv")
    assert content.startswith("\ufeff")  # UTF-8 BOM
    lines = content.strip().split("\r\n") if "\r\n" in content else content.strip().split("\n")
    assert len(lines) >= 3  # Header + at least 2 rows
    assert "Pull #" in lines[0]
    assert "Time (UTC)" in lines[0]
    assert "Item Name" in lines[0]
    assert "Rarity" in lines[0]


def test_export_all_games():
    conn = get_conn()
    content, media_type, filename = export_all_games(conn, fmt="json")
    assert media_type == "application/json"
    assert filename.startswith("aether-master-backup_")

    data = json.loads(content)
    assert data["export_type"] == "aether_tracker_master_backup"
    assert "wuwa" in data["games"]


def test_import_preview_and_execution_wuwa_format():
    conn = get_conn()
    u = uuid.uuid4().hex[:6]
    wuwa_sample = json.dumps({
        "pulls": [
            {
                "cardPoolType": "Resonators Accurate Modulation",
                "resourceId": f"9991_{u}",
                "qualityLevel": 5,
                "resourceType": "Resonator",
                "name": f"Custom Test Resonator {u}",
                "count": 1,
                "time": "2026-06-01 12:00:00",
            },
            {
                "cardPoolType": "Resonators Accurate Modulation",
                "resourceId": f"9992_{u}",
                "qualityLevel": 4,
                "resourceType": "Resonator",
                "name": f"Custom 4-star {u}",
                "count": 1,
                "time": "2026-06-01 12:01:00",
            },
        ]
    })

    preview = parse_and_preview_import(conn, wuwa_sample, target_game_id="wuwa")
    assert preview["valid"] is True
    assert preview["detected_game"] == "wuwa"
    assert preview["total_records"] == 2
    assert preview["new_records"] == 2
    assert preview["rarity_counts"].get(5) == 1
    assert preview["rarity_counts"].get(4) == 1

    # Execute import
    res = execute_import(conn, wuwa_sample, target_game_id="wuwa")
    assert res["success"] is True
    assert res["imported_count"] == 2

    # Second execution should recognize them as duplicates
    res2 = execute_import(conn, wuwa_sample, target_game_id="wuwa")
    assert res2["success"] is True
    assert res2["imported_count"] == 0
    assert res2["duplicate_count"] == 2


def test_import_preview_auto_detect_endfield():
    conn = get_conn()
    u = uuid.uuid4().hex[:6]
    endfield_sample = json.dumps([
        {
            "kind": "draw",
            "poolId": "special_test_preview",
            "poolName": "Winter Hunt",
            "nameText": f"Lifeng_{u}",
            "charId": f"chr_0001_lifeng_{u}",
            "charName": f"Lifeng_{u}",
            "rarity": 6,
            "seqId": f"999{u}",
            "gachaTs": "1790000000000",
        }
    ])

    preview = parse_and_preview_import(conn, endfield_sample)
    assert preview["valid"] is True
    assert preview["detected_game"] == "endfield"
    assert preview["total_records"] == 1
    assert preview["new_records"] == 1


def test_import_csv_format():
    conn = get_conn()
    u = uuid.uuid4().hex[:6]
    csv_sample = f"""Pull #,Time (UTC),Game,Pool / Banner,Item Name,Rarity,Type,Pity,50/50 Outcome,Free Pull,Record ID / Key
1,2026-05-15 14:00:00,Wuthering Waves,Resonators Accurate Modulation,Yinlin,5★,Resonator,70,Won 50/50,No,csv_test_key_{u}
"""
    preview = parse_and_preview_import(conn, csv_sample)
    assert preview["valid"] is True
    assert preview["detected_game"] == "wuwa"
    assert preview["total_records"] == 1

    res = execute_import(conn, csv_sample, target_game_id="wuwa")
    assert res["success"] is True
    assert res["imported_count"] == 1


def test_api_export_and_import_endpoints():
    # 1. Export endpoint test
    res = client.get("/api/games/wuwa/export?format=aether_json")
    assert res.status_code == 200
    assert "attachment; filename=" in res.headers["content-disposition"]
    data = res.json()
    assert data["game_id"] == "wuwa"

    res_csv = client.get("/api/games/wuwa/export?format=csv")
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.headers["content-type"]

    res_all = client.get("/api/export/all")
    assert res_all.status_code == 200

    # 2. Import preview endpoint test
    payload = json.dumps([
        {
            "cardPoolType": "Starter Modulation",
            "resourceId": 21050013,
            "qualityLevel": 3,
            "name": "Rectifier of Night",
            "time": "2026-05-02 08:24:45",
        }
    ])
    prev_res = client.post(
        "/api/games/wuwa/import_preview",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    assert prev_res.status_code == 200
    pdata = prev_res.json()
    assert pdata["valid"] is True
    assert pdata["detected_game"] == "wuwa"

    # 3. Import JSON execute endpoint test
    imp_res = client.post(
        "/api/games/wuwa/import_json",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    assert imp_res.status_code == 200
    idata = imp_res.json()
    assert idata["success"] is True
    assert "total_records" in idata
