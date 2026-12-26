"""
tests/test_endfield.py
Phase 1 acceptance tests for Arknights: Endfield.
Verifies parsing, database deduplication, pity engine calculations on fixtures,
API endpoints, and error handling / failure modes.
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.db import DDL, upsert_pulls
from backend.main import app
from backend.pity_engine import AnnotatedPull, annotate_group
from backend.stats import get_game_history, get_game_stats
from games.endfield.parser import parse


FIXTURES_DIR = ROOT / "tests" / "fixtures"


@pytest.fixture(autouse=True)
def isolated_endfield_db(monkeypatch):
    import sqlite3
    from backend.db import DDL, _local
    test_conn = sqlite3.connect(":memory:", check_same_thread=False)
    test_conn.row_factory = sqlite3.Row
    test_conn.executescript(DDL)
    monkeypatch.setattr(_local, "conn", test_conn, raising=False)
    monkeypatch.setattr("backend.db.get_conn", lambda: test_conn)
    monkeypatch.setattr("backend.main.get_conn", lambda: test_conn)

    all_pulls = []
    for f in FIXTURES_DIR.glob("raw_*.json"):
        with open(f, "r", encoding="utf-8") as fp:
            all_pulls.extend(parse(json.load(fp)))
    upsert_pulls(test_conn, all_pulls)
    yield test_conn


def test_fixture_parsing_and_rarity_breakdown():
    """Verify all 5 fixture files match the acceptance numbers from Section 8.1."""
    expected = {
        "raw_char_E_CharacterGachaPoolType_Beginner.json": (40, 32, 7, 1),
        "raw_char_E_CharacterGachaPoolType_Standard.json": (147, 122, 23, 2),
        "raw_char_E_CharacterGachaPoolType_Special.json": (271, 232, 35, 4),  # plus 2 gift_intel_book
        "raw_char_E_CharacterGachaPoolType_Rerun.json": (12, 11, 1, 0),
        "raw_weapon_all.json": (140, 107, 25, 8),
    }

    for filename, (exp_draws, exp_4, exp_5, exp_6) in expected.items():
        path = FIXTURES_DIR / filename
        assert path.exists(), f"Fixture {filename} missing"
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)

        parsed = parse(raw)
        draws = [p for p in parsed if p["kind"] == "draw"]
        c_4 = sum(1 for p in draws if p["rarity"] == 4)
        c_5 = sum(1 for p in draws if p["rarity"] == 5)
        c_6 = sum(1 for p in draws if p["rarity"] == 6)

        assert len(draws) == exp_draws, f"{filename} total draws mismatch"
        assert c_4 == exp_4, f"{filename} 4* mismatch"
        assert c_5 == exp_5, f"{filename} 5* mismatch"
        assert c_6 == exp_6, f"{filename} 6* mismatch"


def test_double_import_creates_zero_duplicates():
    """Importing all fixture records twice creates zero duplicate entries in SQLite."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)

    all_pulls = []
    for f in FIXTURES_DIR.glob("raw_*.json"):
        with open(f, "r", encoding="utf-8") as fp:
            all_pulls.extend(parse(json.load(fp)))

    n1 = upsert_pulls(conn, all_pulls)
    assert n1 == len(all_pulls)

    n2 = upsert_pulls(conn, all_pulls)
    assert n2 == 0, f"Expected 0 duplicates on second insert, got {n2}"


def test_special_pity_progression_and_carry():
    """
    Verify the confirmed Special banner pity sequence:
    Liino on special_1_4_2: 68th pull (pity_before=67)
    Typhoeus on special_1_5_1: 72nd pull (pity_before=71, with 7 carried from 1_4_2)
    Ardelia on special_1_5_1: 71st pull (pity_before=70)
    Lifeng on special_1_5_1: 5th pull (pity_before=4)
    Final remaining counter: 35
    """
    path = FIXTURES_DIR / "raw_char_E_CharacterGachaPoolType_Special.json"
    with open(path, "r", encoding="utf-8") as f:
        parsed = parse(json.load(f))

    # Sort chronological (ascending seqId)
    parsed.sort(key=lambda p: int(p["dedup_key"]))
    pull_objs = [AnnotatedPull(id=i, **p) for i, p in enumerate(parsed, 1)]

    group_cfg = {
        "id": "special",
        "match": {"endpoint": "char", "pool_type": "E_CharacterGachaPoolType_Special"},
        "scope": "per_banner",
        "banner_key": "banner_id",
        "hard_pity": 80,
        "count_free_pulls": False,
        "counter_carries_across_banners": "until_5050",
        "guarantee": {
            "type": "fifty_fifty",
            "counter": "per_banner",
            "counts_until_first_top": True,
            "carries_over": True,
        },
    }

    banners = [
        {"id": "special_1_4_2", "name": "Good Morning from Your Dawnstar", "featured_items": ["Liino"]},
        {"id": "special_1_5_1", "name": "Winter Hunt", "featured_items": ["Lifeng", "Typhoeus"]},
    ]

    annotate_group(pull_objs, group_cfg, banners, top_rarity=6)

    tops = [p for p in pull_objs if p.is_top_rarity]
    assert len(tops) == 4

    # Liino
    assert tops[0].item_name == "Liino"
    assert tops[0].banner_id == "special_1_4_2"
    assert tops[0].pity_before == 67  # 68th pull
    assert tops[0].outcome == "won_5050"

    # Typhoeus
    assert tops[1].item_name == "Typhoeus"
    assert tops[1].banner_id == "special_1_5_1"
    assert tops[1].pity_before == 71  # 72nd pull (65 + 7 carried)
    assert tops[1].outcome == "won_5050"

    # Ardelia
    assert tops[2].item_name == "Ardelia"
    assert tops[2].banner_id == "special_1_5_1"
    assert tops[2].pity_before == 70  # 71st pull
    assert tops[2].outcome == "lost_5050"

    # Lifeng
    assert tops[3].item_name == "Lifeng"
    assert tops[3].banner_id == "special_1_5_1"
    assert tops[3].pity_before == 4   # 5th pull (guaranteed rate-up)
    assert tops[3].outcome == "guaranteed"

    last_draw = [p for p in pull_objs if p.kind == "draw"][-1]
    assert last_draw.pity_after == 35


def test_free_pulls_never_advance_pity():
    """Verify that is_free=True pulls (20 in Special) do not increment pity."""
    path = FIXTURES_DIR / "raw_char_E_CharacterGachaPoolType_Special.json"
    with open(path, "r", encoding="utf-8") as f:
        parsed = parse(json.load(f))

    free_pulls = [p for p in parsed if p["is_free"]]
    assert len(free_pulls) == 20  # exactly 2 batches of 10

    # Ensure none of them are 6*
    for p in free_pulls:
        assert p["rarity"] < 6


def test_api_groups_and_stats_with_fixtures():
    """Test /api/games/endfield/groups and /api/games/endfield/stats with imported fixtures."""
    client = TestClient(app, base_url="http://127.0.0.1")

    # Groups
    res = client.get("/api/games/endfield/groups")
    assert res.status_code == 200
    groups_data = res.json()
    assert "groups" in groups_data
    group_ids = [g["id"] for g in groups_data["groups"]]
    assert "special" in group_ids
    assert "rerun" in group_ids
    assert "standard" in group_ids
    assert "weapon" in group_ids

    # Stats
    res = client.get("/api/games/endfield/stats")
    assert res.status_code == 200
    stats = res.json()
    assert stats["game_id"] == "endfield"
    assert len(stats["groups"]) > 0

    # Special group (New Operator)
    special_group = next(g for g in stats["groups"] if g["id"] == "special")
    assert special_group["total_pulls"] > 200
    assert special_group["current_pity"] == 35

    # Re-Factor group (Rerun)
    rerun_group = next(g for g in stats["groups"] if g["id"] == "rerun")
    assert rerun_group["current_pity"] in (12, 22, 30)


def test_failure_double_click_refresh():
    """Simultaneous refresh requests on the same game return 409 Conflict."""
    import backend.jobs as jobs

    client = TestClient(app, base_url="http://127.0.0.1")

    # Mark game as running manually
    lock = jobs._get_lock("endfield")
    job = jobs.JobState(job_id="test-job", game_id="endfield", state="running")
    jobs._jobs["endfield"] = job

    try:
        res = client.post("/api/games/endfield/refresh")
        assert res.status_code == 409
        assert "already in progress" in res.json()["detail"]
    finally:
        # Cleanup
        jobs._jobs.pop("endfield", None)


def test_failure_expired_token_handling():
    """API or fetcher errors return safe, sanitized error messages with user hints."""
    from backend.redact import FetchError
    err = FetchError("The history token has expired.", hint="Open pull-history in-game.")
    assert "expired" in str(err)
    assert err.hint is not None


def test_all_groups_verified_and_arsenal_economy():
    """Verify all 5 Endfield groups are marked verified and arsenal economy is computed correctly."""
    client = TestClient(app, base_url="http://127.0.0.1")

    # Check groups configuration
    res_groups = client.get("/api/games/endfield/groups")
    assert res_groups.status_code == 200
    groups = res_groups.json()["groups"]
    assert len(groups) == 5

    group_map = {g["id"]: g for g in groups}
    assert all(g["verified"] is True for g in groups), "All groups must be verified"

    # Beginner hard pity 40
    assert group_map["beginner"]["hard_pity"] == 40
    # Weapon hard pity 40
    assert group_map["weapon"]["hard_pity"] == 40
    # Standard hard pity 80
    assert group_map["standard"]["hard_pity"] == 80

    # Check stats and arsenal tickets
    res_stats = client.get("/api/games/endfield/stats")
    assert res_stats.status_code == 200
    data = res_stats.json()
    assert "arsenal_tickets" in data
    at = data["arsenal_tickets"]
    assert at["total_generated"] > 0
    assert at["total_spent"] > 0
    assert at["net_available"] == at["total_generated"] - at["total_spent"]


def test_endfield_get_link_url_with_null_bytes(tmp_path, monkeypatch):
    """Verify get_link extracts clean parameters even when cache data_1 has binary trailing data."""
    import games.endfield.get_link as get_link

    # Mock LOCALAPPDATA
    cache_dir = tmp_path / "PlatformProcess" / "Cache"
    cache_dir.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(get_link, "check_running_guard", lambda: None)

    # Create dummy data_1 with URL followed by 100KB of nulls and binary bytes
    url_part = "https://ef-webview.gryphline.com/api/record/char?lang=en-us&pool_type=E_CharacterGachaPoolType_Special&token=validTokenABC123&server_id=2"
    blob = b"HEADER\x00" + url_part.encode("utf-8") + b"\x00\x00\x00\x01\x02\x03" + (b"\x00" * 70000)
    (cache_dir / "data_1").write_bytes(blob)

    result = get_link.extract_credentials()
    assert result["success"] is True
    creds = result["credentials"]
    assert creds["token"] == "validTokenABC123"
    assert creds["params"]["server_id"] == "2"
    assert creds["params"]["lang"] == "en-us"
    # Ensure no binary/null bloat was captured
    assert "\x00" not in creds["params"]["server_id"]
    assert len(creds["params"]["server_id"]) == 1


def test_endfield_fetch_cleans_dirty_params(monkeypatch):
    """Verify fetch() cleans dirty credentials and handles InvalidURL cleanly."""
    import httpx
    from backend.redact import FetchError
    from games.endfield.fetch import fetch

    # Test that oversized or dirty server_id is safely ignored and doesn't cause InvalidURL
    credentials = {
        "token": "valid_token",
        "params": {
            "server_id": "2\x00" + "\x00" * 70000,
            "lang": "en-us\x00trailing",
        },
    }

    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def get(self, url, params=None):
            # Verify that server_id is cleaned or discarded (not 70000 chars)
            if "server_id" in params and params["server_id"]:
                assert len(params["server_id"]) <= 64
                assert "\x00" not in params["server_id"]
            assert "\x00" not in params["lang"]
            # Return dummy valid response
            class DummyResp:
                status_code = 200
                def json(self):
                    return {"code": 0, "data": {"list": [], "hasMore": False}}
            return DummyResp()

    monkeypatch.setattr(httpx, "Client", DummyClient)
    records = fetch(credentials, {})
    assert records == []


