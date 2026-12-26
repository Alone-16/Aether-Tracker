"""
tests/test_nte.py
Unit and integration tests for Neverness to Everness (NTE) plugin:
- Plugin discovery and schema configuration
- Parser normalization for S-Rank/A-Rank/B-Rank and banner pools
- Pity engine calculations (90 hard pity, 100% guarantee with no 50/50)
- Vision AI config and demo parsing endpoints
- SQLite database persistence and deduplication
"""
import pytest
from fastapi.testclient import TestClient

from backend.db import get_conn, upsert_pulls
from backend.main import app
from backend.pity_engine import AnnotatedPull, annotate_group, compute_group_stats
from backend.plugin_loader import get_plugin
from backend.vision_ai import generate_sample_demo_pulls, get_vision_config
from games.nte.parser import parse as parse_nte


@pytest.fixture
def isolated_nte_db(monkeypatch, tmp_path):
    """Run tests in an isolated temporary SQLite database, NEVER touching data/gacha.db."""
    import sqlite3
    from backend.db import DDL
    temp_db = tmp_path / "test_gacha.db"
    conn = sqlite3.connect(temp_db, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)
    monkeypatch.setattr("backend.db.get_conn", lambda: conn)
    monkeypatch.setattr("backend.main.get_conn", lambda: conn)
    yield conn
    conn.close()


def test_nte_plugin_loaded():
    """Verify NTE plugin is discovered and configured properly."""
    plugin = get_plugin("nte")
    assert plugin is not None
    assert plugin.id == "nte"
    assert plugin.name == "Neverness to Everness"
    assert plugin.meta.get("top_rarity") == 5
    assert plugin.meta.get("currency_name") == "Anulith"
    assert plugin.meta.get("currency_per_pull") == 160

    groups = plugin.meta.get("pity_groups", [])
    group_ids = [g["id"] for g in groups]
    assert "limited_char" in group_ids
    assert "standard" in group_ids
    assert "arc_weapon" in group_ids


def test_nte_parser_normalization():
    """Verify S-Rank, A-Rank, and B-Rank pulls are normalized correctly."""
    raw = [
        {
            "item_name": "Akekuri",
            "rarity": "S",
            "item_type": "character",
            "banner_name": "Scarborough Fair — Akekuri",
            "pool_type": "limited_char",
            "time": "2026-10-10 14:00:00",
        },
        {
            "item_name": "Tri-Phase Arc",
            "rarity": "A",
            "item_type": "weapon",
            "banner_name": "Arc Research Program",
            "pool_type": "arc_weapon",
            "time": "2026-10-10 14:01:00",
        },
        {
            "item_name": "Urban Energy Core",
            "rarity": 3,
            "item_type": "weapon",
            "banner_name": "Fabricated Dice",
            "pool_type": "standard",
            "time": "2026-10-10 14:02:00",
        },
    ]

    parsed = parse_nte(raw)
    assert len(parsed) == 3
    assert parsed[0]["game"] == "nte"
    assert parsed[0]["rarity"] == 5  # S-Rank -> 5
    assert parsed[0]["item_name"] == "Akekuri"
    assert parsed[0]["endpoint"] == "char"

    assert parsed[1]["rarity"] == 4  # A-Rank -> 4
    assert parsed[1]["item_name"] == "Tri-Phase Arc"
    assert parsed[1]["endpoint"] == "weapon"

    assert parsed[2]["rarity"] == 3  # B-Rank -> 3


def test_nte_pity_engine_calculations():
    """Verify NTE pity engine: 90 hard pity, resets on S-Rank pull, no 50/50."""
    plugin = get_plugin("nte")
    limited_cfg = next(g for g in plugin.meta["pity_groups"] if g["id"] == "limited_char")

    # Generate 89 3-stars followed by 1 5-star (Akekuri)
    pulls = []
    base_ts = 1760000000000
    for i in range(89):
        pulls.append(
            AnnotatedPull(
                id=i + 1,
                game="nte",
                account_key="default",
                source="screenshot",
                endpoint="char",
                pool_type="limited_char",
                banner_id="solid_dice",
                banner_name="Scarborough Fair — Akekuri",
                dedup_key=f"p_{i}",
                ts_ms=base_ts + i * 1000,
                item_id=f"item_{i}",
                item_name=f"Standard Gear {i}",
                item_type="weapon",
                rarity=3,
                is_free=False,
                kind="draw",
                raw_json="{}",
            )
        )

    # 90th pull is Akekuri (S-Rank / 5)
    pulls.append(
        AnnotatedPull(
            id=90,
            game="nte",
            account_key="default",
            source="screenshot",
            endpoint="char",
            pool_type="limited_char",
            banner_id="solid_dice",
            banner_name="Scarborough Fair — Akekuri",
            dedup_key="p_89",
            ts_ms=base_ts + 89 * 1000,
            item_id="akekuri_01",
            item_name="Akekuri",
            item_type="character",
            rarity=5,
            is_free=False,
            kind="draw",
            raw_json="{}",
        )
    )

    annotate_group(pulls, limited_cfg, [], top_rarity=5)
    stats = compute_group_stats(pulls, limited_cfg, top_rarity=5)

    assert pulls[89].pity_before == 89  # 90th pull
    assert stats["current_pity"] == 0   # Resets after S-Rank
    assert stats["total_pulls"] == 90
    assert stats["top_rarity_count"] == 1


def test_nte_character_arc_gift_accounting():
    """Verify Arc, Character, and Gift items are accounted for and gifts do not advance pity."""
    plugin = get_plugin("nte")
    limited_cfg = next(g for g in plugin.meta["pity_groups"] if g["id"] == "limited_char")

    raw_items = [
        # Pull 1: Arc draw (paid roll)
        {
            "roll_result": "3",
            "item_name": "Arc - First Step to Success",
            "rarity": 3,
            "board_type": "Limited Board",
            "time": "2026-10-10 14:00:00",
        },
        # Pull 2: Points Gift Arc (free milestone)
        {
            "roll_result": "Points Gift",
            "item_name": "Arc - Watch Your Heads!",
            "rarity": 4,
            "board_type": "Limited Board",
            "time": "2026-10-10 14:00:05",
        },
        # Pull 3: Character draw (paid roll)
        {
            "roll_result": "4",
            "item_name": "Character - Mint",
            "rarity": 4,
            "board_type": "Limited Board",
            "time": "2026-10-10 14:00:10",
        },
        # Pull 4: Milestone Gift Pack (free reward)
        {
            "roll_result": "Points Gift",
            "item_name": "Gift - Dimensional Supply Pack",
            "rarity": 4,
            "board_type": "Limited Board",
            "time": "2026-10-10 14:00:15",
        },
        # Pull 5: Character S-rank draw (paid roll)
        {
            "roll_result": "6",
            "item_name": "Character - Akekuri",
            "rarity": 5,
            "board_type": "Limited Board",
            "time": "2026-10-10 14:00:20",
        },
    ]

    parsed = parse_nte(raw_items)
    assert len(parsed) == 5

    # Check parsed flags
    assert parsed[0]["kind"] == "draw" and parsed[0]["is_free"] == 0 and parsed[0]["item_type"] == "weapon"
    assert parsed[1]["kind"] == "points_gift" and parsed[1]["is_free"] == 1 and parsed[1]["item_type"] == "weapon"
    assert parsed[2]["kind"] == "draw" and parsed[2]["is_free"] == 0 and parsed[2]["item_type"] == "character"
    assert parsed[3]["kind"] == "points_gift" and parsed[3]["is_free"] == 1 and parsed[3]["item_type"] == "gift"
    assert parsed[4]["kind"] == "draw" and parsed[4]["is_free"] == 0 and parsed[4]["item_type"] == "character"

    pull_objs = [AnnotatedPull(id=i+1, **p) for i, p in enumerate(parsed)]
    annotate_group(pull_objs, limited_cfg, [], top_rarity=5)
    stats = compute_group_stats(pull_objs, limited_cfg, top_rarity=5)

    # Free gifts must not advance pity counters
    # Pull 0 is 1st paid pull (pity_before = 0, pity_after = 1)
    assert pull_objs[0].pity_before == 0
    assert pull_objs[0].pity_after == 1

    # Pull 1 is Points Gift (pity_before should remain 1, pity_after = 1)
    assert pull_objs[1].pity_before == 1
    assert pull_objs[1].pity_after == 1

    # Pull 2 is 2nd paid pull (pity_before = 1, pity_after = 2)
    assert pull_objs[2].pity_before == 1
    assert pull_objs[2].pity_after == 2

    # Pull 3 is Points Gift Pack (pity_before = 2, pity_after = 2)
    assert pull_objs[3].pity_before == 2
    assert pull_objs[3].pity_after == 2

    # Pull 4 is 3rd paid pull (pity_before = 2, resets to 0 on 5-star)
    assert pull_objs[4].pity_before == 2
    assert pull_objs[4].pity_after == 0

    # Group stats breakdown:
    # Paid total pulls = 3 (1 arc + 2 chars)
    assert stats["total_pulls"] == 3
    assert stats["char_count"] == 2
    assert stats["arc_count"] == 1
    assert stats["gift_count"] == 2
    assert stats["current_pity"] == 0



def test_nte_api_endpoints(isolated_nte_db):
    """Verify REST API endpoints for NTE using isolated database."""
    client = TestClient(app, base_url="http://127.0.0.1")

    # 1. Games list includes NTE
    res_games = client.get("/api/games")
    assert res_games.status_code == 200
    games = res_games.json()
    nte_entry = next((g for g in games if g["id"] == "nte"), None)
    assert nte_entry is not None
    assert nte_entry["name"] == "Neverness to Everness"

    # 2. Vision AI config
    res_vcfg = client.get("/api/vision/config")
    assert res_vcfg.status_code == 200
    vcfg = res_vcfg.json()
    assert "provider" in vcfg
    assert "model" in vcfg

    # 3. Screenshot parse demo
    res_parse = client.post("/api/games/nte/parse_screenshot", json={"demo": True})
    assert res_parse.status_code == 200
    parse_data = res_parse.json()
    assert parse_data["success"] is True
    assert len(parse_data["pulls"]) > 0

    # 4. Save parsed pulls to DB
    res_save = client.post("/api/games/nte/save_pulls", json={"pulls": parse_data["pulls"]})
    assert res_save.status_code == 200
    save_data = res_save.json()
    assert save_data["success"] is True
    assert save_data["saved_count"] > 0

    # 5. Verify stats endpoint now reflects saved pulls and category breakdown (characters, arcs, gliders, items, gifts)
    res_stats = client.get("/api/games/nte/stats")
    assert res_stats.status_code == 200
    stats = res_stats.json()
    assert stats["luck_rating"]["total_pulls"] == 7
    assert stats["item_breakdown"]["characters"] == 3
    assert stats["item_breakdown"]["arcs"] == 2
    assert stats["item_breakdown"]["gliders"] == 1
    assert stats["item_breakdown"]["items"] == 1
    assert stats["item_breakdown"]["gifts"] == 2
    assert (
        stats["item_breakdown"]["characters"]
        + stats["item_breakdown"]["arcs"]
        + stats["item_breakdown"]["gliders"]
        + stats["item_breakdown"]["items"]
        + stats["item_breakdown"]["gifts"]
    ) == save_data["saved_count"]

    # Verify recent_drops only contains characters and arcs, never items, gliders, or dice
    for drop in stats.get("recent_drops", []):
        assert drop["item_type"] in ("character", "weapon"), f"Unexpected drop type: {drop}"
        assert "dice" not in drop["item_name"].lower(), f"Unexpected dice drop: {drop}"


def test_nte_real_screenshot_data_parsing():
    """Verify parser correctly processes authentic in-game NTE screenshot records."""
    raw_sample = [
        {
            "roll_result": "Points Gift",
            "item_name": "Arc - Watch Your Heads!",
            "quantity": 1,
            "acquisition_time": "Oct. 9, 2026 00:41:04",
            "rarity": "A-Rank",
            "board_type": "Limited Board",
        },
        {
            "roll_result": "3",
            "item_name": "Character - Mint",
            "quantity": 1,
            "acquisition_time": "Oct. 9, 2026 00:41:04",
            "rarity": 4,
            "board_type": "Limited Board",
        },
        {
            "roll_result": "4",
            "item_name": "Arc - First Step to Success",
            "quantity": 1,
            "acquisition_time": "Oct. 9, 2026 00:41:04",
            "rarity": 3,
            "board_type": "Limited Board",
        },
    ]

    parsed = parse_nte(raw_sample)
    assert len(parsed) == 3

    # Row 1: Points Gift Arc
    assert parsed[0]["item_name"] == "Watch Your Heads!"
    assert parsed[0]["item_type"] == "weapon"
    assert parsed[0]["endpoint"] == "weapon"
    assert parsed[0]["rarity"] == 4
    assert parsed[0]["pool_type"] == "limited_char"
    assert parsed[0]["kind"] == "points_gift"
    assert parsed[0]["is_free"] == 1

    # Row 2: Character - Mint
    assert parsed[1]["item_name"] == "Mint"
    assert parsed[1]["item_type"] == "character"
    assert parsed[1]["endpoint"] == "char"
    assert parsed[1]["rarity"] == 4
    assert parsed[1]["kind"] == "draw"

    # Row 3: Arc - First Step to Success
    assert parsed[2]["item_name"] == "First Step to Success"
    assert parsed[2]["item_type"] == "weapon"
    assert parsed[2]["rarity"] == 3

    # Timestamps properly converted to ms
    assert parsed[0]["ts_ms"] == parsed[1]["ts_ms"] == parsed[2]["ts_ms"]
    assert parsed[0]["ts_ms"] > 1700000000000


def test_nte_glider_and_item_parsing():
    """Verify in-game Glider and Item pulls with quantities are parsed correctly."""
    raw_sample = [
        {
            "roll_result": "2",
            "item_name": "Item - Lost Piece",
            "quantity": 50,
            "acquisition_time": "June 6, 2026 15:41:12",
            "rarity": "A-Rank",
            "board_type": "Limited Board",
        },
        {
            "roll_result": "6",
            "item_name": "Glider - Orchid Breeze",
            "quantity": 1,
            "acquisition_time": "Sep. 10, 2026 17:48:15",
            "rarity": "A-Rank",
            "board_type": "Limited Board",
        },
        {
            "roll_result": "2",
            "item_name": "Arc - Umbrella",
            "quantity": 1,
            "acquisition_time": "June 6, 2026 15:45:34",
            "rarity": "A-Rank",
            "board_type": "Limited Board",
        },
        {
            "roll_result": "4",
            "item_name": "Character - Edgar",
            "quantity": 1,
            "acquisition_time": "June 6, 2026 15:06:48",
            "rarity": "A-Rank",
            "board_type": "Limited Board",
        },
    ]

    parsed = parse_nte(raw_sample)
    assert len(parsed) == 4

    # Row 1: Item - Lost Piece
    assert parsed[0]["item_name"] == "Lost Piece"
    assert parsed[0]["item_type"] == "item"
    assert parsed[0]["endpoint"] == "item"
    assert parsed[0]["quantity"] == 50
    assert parsed[0]["rarity"] == 4
    assert parsed[0]["kind"] == "draw"

    # Row 2: Glider - Orchid Breeze
    assert parsed[1]["item_name"] == "Orchid Breeze"
    assert parsed[1]["item_type"] == "glider"
    assert parsed[1]["endpoint"] == "glider"
    assert parsed[1]["quantity"] == 1
    assert parsed[1]["rarity"] == 4
    assert parsed[1]["kind"] == "draw"

    # Row 3: Arc - Umbrella
    assert parsed[2]["item_name"] == "Umbrella"
    assert parsed[2]["item_type"] == "weapon"
    assert parsed[2]["endpoint"] == "weapon"

    # Row 4: Character - Edgar
    assert parsed[3]["item_name"] == "Edgar"
    assert parsed[3]["item_type"] == "character"
    assert parsed[3]["endpoint"] == "char"


def test_nte_characters_and_arcs_metadata_and_avatars():
    """Verify all 26 playable character DPs and 33 Arcs exist and have valid avatar assets."""
    import json
    from pathlib import Path
    import re

    root = Path(__file__).resolve().parent.parent
    chars_file = root / "games" / "nte" / "characters.json"
    arcs_file = root / "games" / "nte" / "arcs.json"
    avatars_dir = root / "frontend" / "assets" / "avatars" / "nte"

    assert chars_file.exists(), "games/nte/characters.json must exist"
    assert arcs_file.exists(), "games/nte/arcs.json must exist"

    with open(chars_file, "r", encoding="utf-8") as f:
        chars = json.load(f)

    with open(arcs_file, "r", encoding="utf-8") as f:
        arcs = json.load(f)

    # 26 Playable Characters (20 S-Rank, 6 A-Rank)
    assert len(chars) == 26
    s_chars = [c for c in chars if c["rarity"] == 5]
    a_chars = [c for c in chars if c["rarity"] == 4]
    assert len(s_chars) == 20
    assert len(a_chars) == 6

    char_names = {c["name"] for c in chars}
    for expected_char in ("Akane Rin", "Baicang", "Blackbird", "Chaos", "Esper Zero", "Nanally", "Mint", "Edgar"):
        assert expected_char in char_names

    # 33 Arcs
    assert len(arcs) == 33
    arc_names = {a["name"] for a in arcs}
    for expected_arc in ("\"Real Music\"", "Blow up the Crowd", "Clear Skies", "First Step to Success", "The Rain That Shook the World"):
        assert expected_arc in arc_names

    # Check avatar files on disk
    for c in chars:
        safe_nm = re.sub(r'[:\/\\?*|"<>]+', '_', c["name"])
        avatar_path = avatars_dir / f"{safe_nm}.png"
        assert avatar_path.exists(), f"Avatar for character {c['name']} missing at {avatar_path.name}"
        assert avatar_path.stat().st_size > 1000, f"Avatar for {c['name']} is too small ({avatar_path.stat().st_size} bytes)"

    for a in arcs:
        safe_nm = re.sub(r'[:\/\\?*|"<>]+', '_', a["name"])
        avatar_path = avatars_dir / f"{safe_nm}.png"
        assert avatar_path.exists(), f"Avatar for arc {a['name']} missing at {avatar_path.name}"
        assert avatar_path.stat().st_size > 1000, f"Avatar for {a['name']} is too small ({avatar_path.stat().st_size} bytes)"

