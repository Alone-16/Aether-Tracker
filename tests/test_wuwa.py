"""
tests/test_wuwa.py
Unit and integration tests for the Wuthering Waves plugin:
- game.json metadata validation
- XOR decryption logic
- Kuro GM record parser normalization
- Pity engine calculations (50/50 carry, standard resonator loss detection, 100% weapon guarantee)
- API endpoint integration
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.plugin_loader import get_plugin
from backend.pity_engine import AnnotatedPull, annotate_group, compute_group_stats
from games.wuwa.get_link import decode_xor
from games.wuwa.parser import parse


client = TestClient(app, base_url="http://127.0.0.1")


def test_wuwa_plugin_loaded():
    plugin = get_plugin("wuwa")
    assert plugin is not None
    assert plugin.name == "Wuthering Waves"
    assert plugin.enabled is True
    assert plugin.meta.get("top_rarity") == 5
    assert len(plugin.meta.get("pity_groups", [])) >= 5


def test_wuwa_xor_decryption():
    test_str = "https://aki-gm-resources-oversea.aki-game.net/aki/gacha/index.html#/record?player_id=123"
    raw_bytes = test_str.encode("utf-8")
    # Invert XOR cipher to produce ciphertext that decode_xor can decrypt
    encrypted = bytes(p ^ (0xA5 if not (p & 1) else 0xEF) for p in raw_bytes)
    decrypted = decode_xor(encrypted).decode("utf-8")
    assert decrypted == test_str


def test_wuwa_parser():
    raw_sample = [
        {
            "cardPoolType": "Resonators Accurate Modulation",
            "resourceId": 1108,
            "qualityLevel": 5,
            "resourceType": "Resonator",
            "name": "Hiyuki",
            "count": 1,
            "time": "2026-05-07 21:30:28",
            "_pool_id": 1,
        },
        {
            "cardPoolType": "Resonators Accurate Modulation",
            "resourceId": 21010013,
            "qualityLevel": 3,
            "resourceType": "Weapon",
            "name": "Broadblade of Night",
            "count": 1,
            "time": "2026-05-07 21:30:09",
            "_pool_id": 1,
        }
    ]
    parsed = parse(raw_sample)
    assert len(parsed) == 2
    assert parsed[0]["game"] == "wuwa"
    assert parsed[0]["endpoint"] == "char"
    assert parsed[0]["rarity"] == 5
    assert parsed[0]["item_name"] == "Hiyuki"
    assert parsed[0]["ts_ms"] > 0
    assert parsed[1]["endpoint"] == "weapon"
    assert parsed[1]["rarity"] == 3


def test_wuwa_pity_5050_win_and_loss():
    plugin = get_plugin("wuwa")
    group_cfg = next(g for g in plugin.meta["pity_groups"] if g["id"] == "char_event")

    # Sequence of pulls on character event banner:
    # 1. Standard Jianxin (should be lost_5050)
    # 2. Featured Chisa (should be guaranteed)
    # 3. Featured Camellya (should be won_5050)
    pulls_data = [
        # 60 3-star weapons
        *[{"endpoint": "weapon", "pool_type": "1", "banner_id": "1", "rarity": 3, "item_name": "Originite", "kind": "draw", "is_free": 0, "ts_ms": 1000 + i, "dedup_key": f"d_{i}"} for i in range(60)],
        # Lost 50/50 to Jianxin
        {"endpoint": "char", "pool_type": "1", "banner_id": "1", "rarity": 5, "item_name": "Jianxin", "kind": "draw", "is_free": 0, "ts_ms": 2000, "dedup_key": "d_top1"},
        # 40 3-star weapons
        *[{"endpoint": "weapon", "pool_type": "1", "banner_id": "1", "rarity": 3, "item_name": "Originite", "kind": "draw", "is_free": 0, "ts_ms": 3000 + i, "dedup_key": f"d2_{i}"} for i in range(40)],
        # Guaranteed Chisa
        {"endpoint": "char", "pool_type": "1", "banner_id": "1", "rarity": 5, "item_name": "Chisa", "kind": "draw", "is_free": 0, "ts_ms": 4000, "dedup_key": "d_top2"},
        # 30 3-star weapons
        *[{"endpoint": "weapon", "pool_type": "1", "banner_id": "1", "rarity": 3, "item_name": "Originite", "kind": "draw", "is_free": 0, "ts_ms": 5000 + i, "dedup_key": f"d3_{i}"} for i in range(30)],
        # Won 50/50 Camellya
        {"endpoint": "char", "pool_type": "1", "banner_id": "1", "rarity": 5, "item_name": "Camellya", "kind": "draw", "is_free": 0, "ts_ms": 6000, "dedup_key": "d_top3"},
    ]

    pull_objs = [
        AnnotatedPull(
            id=idx,
            game="wuwa",
            account_key="default",
            source="api",
            banner_name="Featured Resonator",
            item_id=None,
            item_type="character" if p["endpoint"] == "char" else "weapon",
            raw_json=None,
            **p
        )
        for idx, p in enumerate(pulls_data, 1)
    ]

    annotate_group(pull_objs, group_cfg, [], top_rarity=5)
    tops = [p for p in pull_objs if p.is_top_rarity]

    assert len(tops) == 3
    assert tops[0].item_name == "Jianxin"
    assert tops[0].pity_before == 60
    assert tops[0].outcome == "lost_5050"

    assert tops[1].item_name == "Chisa"
    assert tops[1].pity_before == 40
    assert tops[1].outcome == "guaranteed"

    assert tops[2].item_name == "Camellya"
    assert tops[2].pity_before == 30
    assert tops[2].outcome == "won_5050"

    stats = compute_group_stats(pull_objs, group_cfg, top_rarity=5)
    assert stats["fifty_fifty_lost"] == 1
    assert stats["fifty_fifty_guaranteed"] == 1
    assert stats["fifty_fifty_won"] == 1
    assert stats["current_pity"] == 0


def test_wuwa_api_stats_and_groups(monkeypatch):
    import sqlite3
    from backend.db import DDL, _local, upsert_pulls
    test_conn = sqlite3.connect(":memory:", check_same_thread=False)
    test_conn.row_factory = sqlite3.Row
    test_conn.executescript(DDL)
    monkeypatch.setattr(_local, "conn", test_conn, raising=False)
    monkeypatch.setattr("backend.db.get_conn", lambda: test_conn)
    monkeypatch.setattr("backend.main.get_conn", lambda: test_conn)

    raw_sample = [
        {
            "cardPoolType": "Resonators Accurate Modulation",
            "resourceId": 1108,
            "qualityLevel": 5,
            "resourceType": "Resonator",
            "name": "Hiyuki",
            "count": 1,
            "time": "2026-05-07 21:30:28",
            "_pool_id": 1,
        }
    ]
    upsert_pulls(test_conn, parse(raw_sample))

    res_groups = client.get("/api/games/wuwa/groups")
    assert res_groups.status_code == 200
    groups_body = res_groups.json()
    assert groups_body["game_id"] == "wuwa"
    assert len(groups_body["groups"]) >= 5

    res_stats = client.get("/api/games/wuwa/stats")
    assert res_stats.status_code == 200
    stats_body = res_stats.json()
    assert stats_body["game_id"] == "wuwa"
    assert stats_body["top_rarity"] == 5
    assert "luck_rating" in stats_body
    assert stats_body["luck_rating"]["total_pulls"] > 0

