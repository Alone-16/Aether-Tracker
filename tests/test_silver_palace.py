"""
tests/test_silver_palace.py
Unit and integration tests for the Silver Palace plugin:
- game.json metadata and 5 banner groups validation
- Prydwen catalog assets (20 characters, 7 elements, ONLY 4★ & 5★ motives)
- get_link.py Chromium SQLite History extraction
- fetch.py redirect token exchange & cursor pagination + expired ticket handling
- parser.py normalization for Revelation Records (`log_data`)
- Pity engine calculations (50/50, 50-pull Debut, 80-pull Monologue/Standard)
- Process guard detection & API / Export-Import integration
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.export_import import _detect_game_from_records, _extract_records_from_payload
from backend.main import app
from backend.pity_engine import AnnotatedPull, annotate_group
from backend.plugin_loader import get_plugin
from backend.process_check import (
    check_game_running,
    get_running_game_processes,
    set_path_resolver_override,
    set_process_scanner_override,
)
from backend.redact import FetchError
from games.silver_palace.fetch import fetch
from games.silver_palace.get_link import extract_urls_from_history
from games.silver_palace.parser import parse

client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def cleanup_process_overrides():
    yield
    set_process_scanner_override(None)
    set_path_resolver_override(None)


def test_silver_palace_plugin_loaded():
    plugin = get_plugin("silver_palace")
    assert plugin is not None
    assert plugin.name == "Silver Palace"
    assert plugin.enabled is True
    assert plugin.meta.get("top_rarity") == 5
    groups = plugin.meta.get("pity_groups", [])
    group_ids = [g["id"] for g in groups]
    assert group_ids == [
        "limited_char",
        "limited_motive",
        "debut",
        "standard_char",
        "standard_motive",
    ]
    labels = [g["label"] for g in groups]
    assert labels == [
        "Limited-Time Repertoire",
        "Limited-Time Monologue",
        "Debut Performance",
        "Standard Repertoire",
        "Standard Monologue",
    ]


def test_silver_palace_catalog_and_assets():
    game_dir = ROOT / "games" / "silver_palace"
    chars_doc = json.loads((game_dir / "characters.json").read_text(encoding="utf-8"))
    motives_doc = json.loads((game_dir / "motives.json").read_text(encoding="utf-8"))

    elements = chars_doc["elements"]
    characters = chars_doc["characters"]

    assert len(elements) == 7
    for el in elements:
        el_path = ROOT / "frontend" / "assets" / "elements" / "silver_palace" / el["icon_file"]
        assert el_path.is_file() and el_path.stat().st_size > 100

    assert len(characters) == 20
    for ch in characters:
        assert ch["rarity"] in (4, 5)
        av_path = ROOT / "frontend" / "assets" / "avatars" / "silver_palace" / ch["icon_file"]
        assert av_path.is_file() and av_path.stat().st_size > 100

    # Strictly 4★ and 5★ motives only (no 3★ low-star motives)
    assert len(motives_doc) >= 50
    for mot in motives_doc:
        assert mot["rarity"] in (4, 5)
        mot_path = ROOT / "frontend" / "assets" / "avatars" / "silver_palace" / mot["icon_file"]
        assert mot_path.is_file() and mot_path.stat().st_size > 100

    assert (ROOT / "frontend" / "assets" / "icons" / "silver_palace.webp").is_file()


def test_extract_urls_from_chromium_history(tmp_path):
    hist_db = tmp_path / "History"
    conn = sqlite3.connect(str(hist_db))
    conn.execute(
        "CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT, visit_count INTEGER, last_visit_time INTEGER)"
    )
    rows = [
        (
            "https://pd-release-asia-gacha.silverpalacegame.com/c_en/gacha",
            "",
            13441875257311920,
        ),
        (
            "https://pd-release-asia-gacha.silverpalacegame.com/gacha/redirect?pool_id=2001&role_id=3601426746&ticket=old_t&sign=old_s",
            "Gacha Records",
            13441875239655970,
        ),
        (
            "https://pd-release-asia-gacha.silverpalacegame.com/gacha/redirect?pool_id=1001&role_id=3601426746&ticket=t_1001&sign=s_1001",
            "Gacha Records",
            13441875252643620,
        ),
        (
            "https://pd-release-asia-gacha.silverpalacegame.com/gacha/redirect?pool_id=2001&role_id=3601426746&ticket=new_t_2001&sign=new_s_2001",
            "Gacha Records",
            13441875257304286,
        ),
    ]
    conn.executemany("INSERT INTO urls (url, title, last_visit_time) VALUES (?, ?, ?)", rows)
    conn.commit()
    conn.close()

    extracted = extract_urls_from_history(hist_db)
    assert len(extracted) == 2
    assert "ticket=new_t_2001" in extracted[0]
    assert "ticket=t_1001" in extracted[1]


def test_silver_palace_fetch_pagination_and_expiry():
    redirect_url = "https://pd-release-asia-gacha.silverpalacegame.com/gacha/redirect?pool_id=2001&role_id=3601426746&world_id=976&ticket=abc&sign=xyz"

    def mock_http_get(url, headers=None, timeout=15):
        if "/gacha/redirect" in url:
            html = '<script>window.GACHA_LIST_URL = "/server/index.php/gacha/get_list"; window.GACHA_ACCESS_TOKEN = "tok_123";</script>'
            return ("https://pd-release-asia-gacha.silverpalacegame.com/c_en/gacha", html)
        if "page=1" in url:
            assert headers["Authorization"] == "Bearer tok_123"
            return (url, json.dumps({
                "code": 0,
                "data": {
                    "total_page": 2,
                    "next_cursor": "cur_2",
                    "log_data": [
                        {
                            "item_type_name": "Character",
                            "item_name": "Cinderella",
                            "pool_type_name": "Limited-Time Repertoire",
                            "date": "2026-12-14 23:42:54",
                            "level": 4,
                        }
                    ],
                },
            }))
        if "page=2" in url:
            assert "cursor=cur_2" in url
            return (url, json.dumps({
                "code": 0,
                "data": {
                    "total_page": 2,
                    "next_cursor": "",
                    "log_data": [
                        {
                            "item_type_name": "Motive",
                            "item_name": "The Furious Speed Mystery",
                            "pool_type_name": "Limited-Time Repertoire",
                            "date": "2026-12-14 23:42:54",
                            "level": 0,
                        }
                    ],
                },
            }))
        raise AssertionError(f"Unexpected URL {url}")

    rows = fetch({"url": redirect_url}, {}, http_get=mock_http_get, sleep_fn=lambda _: None)
    assert len(rows) == 2
    assert rows[0]["item_name"] == "Cinderella"
    assert rows[1]["item_name"] == "The Furious Speed Mystery"

    def mock_expired_get(url, headers=None, timeout=15):
        return (
            "https://pd-release-asia-gacha.silverpalacegame.com/c_en/gacha?lang=c_en&result=invalid_ticket&t=1",
            '<script>window.GACHA_ACCESS_TOKEN = "";</script>',
        )

    with pytest.raises(FetchError) as exc_info:
        fetch({"url": redirect_url}, {}, http_get=mock_expired_get, sleep_fn=lambda _: None)
    assert "abc" not in str(exc_info.value)
    assert "xyz" not in str(exc_info.value)


def test_silver_palace_parser():
    raw_sample = [
        {
            "item_type_name": "Character",
            "item_name": "Cinderella",
            "pool_type_name": "Limited-Time Repertoire",
            "date": "2026-12-14 23:42:54",
            "level": 4,
            "_pool_id": "2001",
        },
        {
            "item_type_name": "Motive",
            "item_name": "The Adolescence Mystery",
            "pool_type_name": "Limited-Time Repertoire",
            "date": "2026-12-14 23:42:54",
            "level": 1,
            "_pool_id": "2001",
        },
        {
            "item_type_name": "Motive",
            "item_name": "The Furious Speed Mystery",
            "pool_type_name": "Limited-Time Repertoire",
            "date": "2026-12-14 23:42:54",
            "level": 0,
            "_pool_id": "2001",
        },
    ]
    parsed = parse(raw_sample)
    assert len(parsed) == 3
    assert parsed[0]["game"] == "silver_palace"
    assert parsed[0]["pool_type"] == "limited_char"
    assert parsed[0]["endpoint"] == "char"
    assert parsed[0]["item_type"] == "character"
    assert parsed[0]["rarity"] == 5
    assert parsed[1]["rarity"] == 4
    assert parsed[1]["item_type"] == "motive"
    assert parsed[2]["rarity"] == 3
    assert len({p["dedup_key"] for p in parsed}) == 3


def test_silver_palace_pity_engine_5050():
    plugin = get_plugin("silver_palace")
    group_cfg = next(g for g in plugin.meta["pity_groups"] if g["id"] == "limited_char")

    pulls_data = [
        *[{"endpoint": "weapon", "pool_type": "limited_char", "banner_id": "limited_char", "rarity": 3, "item_name": "The Bullet Mystery", "kind": "draw", "is_free": 0, "ts_ms": 1000 + i, "dedup_key": f"sp_{i}"} for i in range(40)],
        {"endpoint": "char", "pool_type": "limited_char", "banner_id": "limited_char", "rarity": 5, "item_name": "Gratia", "kind": "draw", "is_free": 0, "ts_ms": 2000, "dedup_key": "sp_top1"},
        *[{"endpoint": "weapon", "pool_type": "limited_char", "banner_id": "limited_char", "rarity": 3, "item_name": "The Coin Mystery", "kind": "draw", "is_free": 0, "ts_ms": 3000 + i, "dedup_key": f"sp2_{i}"} for i in range(15)],
        {"endpoint": "char", "pool_type": "limited_char", "banner_id": "limited_char", "rarity": 5, "item_name": "Cinderella", "kind": "draw", "is_free": 0, "ts_ms": 4000, "dedup_key": "sp_top2"},
    ]
    pull_objs = [
        AnnotatedPull(
            id=idx,
            game="silver_palace",
            account_key="default",
            source="api",
            banner_name="Limited-Time Repertoire",
            item_id=None,
            item_type="character" if p["endpoint"] == "char" else "motive",
            raw_json=None,
            **p,
        )
        for idx, p in enumerate(pulls_data, 1)
    ]
    annotate_group(pull_objs, group_cfg, [], top_rarity=5)
    assert pull_objs[40].pity_before == 40
    assert pull_objs[40].outcome == "lost_5050"
    assert pull_objs[56].pity_before == 15
    assert pull_objs[56].outcome == "guaranteed"


def test_silver_palace_process_detection_and_api_endpoints():
    set_process_scanner_override(lambda: [
        (5001, "SilverPalaceClient-Win64-Shipping.exe"),
        (5002, "Launcher.exe"),
    ])
    set_path_resolver_override(lambda pid: (
        r"J:\Games\SilverPalaceLauncherGlobal\Launcher.exe"
        if pid == 5002
        else r"J:\Games\SilverPalaceLauncherGlobal\Silver Palace\SilverPalace\Binaries\Win64\SilverPalaceClient-Win64-Shipping.exe"
    ))
    detected = get_running_game_processes("silver_palace")
    assert len(detected) == 2
    is_running, _, msg, _ = check_game_running("silver_palace")
    assert is_running is True
    assert "Silver Palace" in msg

    set_process_scanner_override(lambda: [(1000, "explorer.exe")])
    res_games = client.get("/api/games")
    assert res_games.status_code == 200
    assert any(g["id"] == "silver_palace" for g in res_games.json())

    res_cat = client.get("/api/games/silver_palace/catalog")
    assert res_cat.status_code == 200
    cat = res_cat.json()
    assert len(cat["characters"]["characters"]) == 20
    assert len(cat["characters"]["elements"]) == 7
    assert all(m["rarity"] in (4, 5) for m in cat["motives"])

    res_stats = client.get("/api/games/silver_palace/stats")
    assert res_stats.status_code == 200
    assert res_stats.json()["game_id"] == "silver_palace"

    # Detection in export_import
    raw_api_payload = {
        "code": 0,
        "data": {
            "log_data": [
                {
                    "item_type_name": "Motive",
                    "item_name": "The Burning Stone Mystery",
                    "pool_type_name": "Limited-Time Monologue",
                    "date": "2026-12-14 23:42:54",
                    "level": 4,
                }
            ]
        },
    }
    extracted = _extract_records_from_payload(raw_api_payload)
    assert len(extracted) == 1
    assert _detect_game_from_records(extracted) == "silver_palace"


def test_silver_palace_live_capture_inspection_and_cert_gen(tmp_path):
    from games.silver_palace.live_capture import (
        LiveCaptureSession,
        _is_target_gacha_host,
        ensure_capture_certs,
        LEAF_CERT_PATH,
        LEAF_KEY_PATH,
    )

    meta = ensure_capture_certs()
    assert meta.get("thumbprint")
    assert LEAF_CERT_PATH.is_file()
    assert LEAF_KEY_PATH.is_file()

    assert _is_target_gacha_host("pd-release-asia-gacha.silverpalacegame.com") is True
    assert _is_target_gacha_host("pd-release-asia-gatesvr04.silverpalacegame.com") is False
    assert _is_target_gacha_host("example.com") is False

    sess = LiveCaptureSession(use_windows_proxy=False)
    sess.active = True

    # 1. Inspect /gacha/redirect response capturing GACHA_ACCESS_TOKEN
    sess.inspect_exchange(
        host="pd-release-asia-gacha.silverpalacegame.com",
        req_path="/gacha/redirect?pool_id=2001&role_id=3601426746&world_id=976&ticket=one_time",
        req_headers={},
        resp_body=b'<script>window.GACHA_LIST_URL = "/server/index.php/gacha/get_list"; window.GACHA_ACCESS_TOKEN = "live_tok_abc";</script>',
    )
    st = sess.status()
    assert st["captured_count"] == 1
    assert st["pools"][0]["pool_id"] == "2001"
    assert st["pools"][0]["has_token"] is True

    # 2. Inspect /server/index.php/gacha/get_list response capturing log_data rows
    sess.inspect_exchange(
        host="pd-release-asia-gacha.silverpalacegame.com",
        req_path="/server/index.php/gacha/get_list?page=1&cursor=&t=1",
        req_headers={"authorization": "Bearer live_tok_abc"},
        resp_body=json.dumps({
            "code": 0,
            "data": {
                "total_page": 1,
                "next_cursor": "",
                "log_data": [
                    {
                        "item_type_name": "Character",
                        "item_name": "Cinderella",
                        "pool_type_name": "Limited-Time Repertoire",
                        "date": "2026-12-16 21:44:37",
                        "level": 4,
                    }
                ],
            },
        }).encode("utf-8"),
    )
    st2 = sess.status()
    assert st2["pools"][0]["captured_rows"] == 1
    assert st2["pools"][0]["pool_name"] == "Limited-Time Repertoire"

    # 3. Verify live_capture/status API endpoint works
    res = client.get("/api/games/silver_palace/live_capture/status")
    assert res.status_code == 200
    assert "ca_trusted" in res.json()


def test_silver_palace_pac_and_request_sniffer():
    import urllib.request
    from games.silver_palace.live_capture import (
        LiveCaptureSession,
        _HttpRequestSniffer,
    )

    sess = LiveCaptureSession(use_windows_proxy=False)
    status = sess.start()
    try:
        port = status["port"]
        assert port > 0

        req = urllib.request.Request(f"http://127.0.0.1:{port}/sp.pac?nonce=1", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            assert "proxy-autoconfig" in resp.headers.get("Content-Type", "").lower()
            pac = resp.read().decode("utf-8")
        assert f"PROXY 127.0.0.1:{port}" in pac
        assert "pd-release-*-gacha.silverpalacegame.com" in pac
        assert 'return "DIRECT"' in pac
    finally:
        sess.stop()

    # Passive request-head sniffer across keep-alive stream + Content-Length skipping
    sniffer = _HttpRequestSniffer()
    stream = (
        b"POST /telemetry HTTP/1.1\r\nHost: pd-release-asia-gacha.silverpalacegame.com\r\nContent-Length: 11\r\n\r\n"
        b'{"ok":true}'
        b"GET /gacha/redirect?pool_id=2001&role_id=3601426746&world_id=3601&ticket=abc HTTP/1.1\r\n"
        b"Host: pd-release-asia-gacha.silverpalacegame.com\r\n\r\n"
        b"GET /server/index.php/gacha/get_list?page=1&cursor=&t=1 HTTP/1.1\r\n"
        b"Host: pd-release-asia-gacha.silverpalacegame.com\r\n"
        b"Authorization: Bearer tok_pool_2001\r\n\r\n"
        b"GET /server/index.php/gacha/get_list?page=2&cursor=c2&t=2 HTTP/1.1\r\n"
        b"Authorization: Bearer tok_pool_2001\r\n\r\n"
        b"GET /server/index.php/gacha/get_list?page=1&cursor=&t=3 HTTP/1.1\r\n"
        b"Authorization: Bearer tok_pool_5001\r\n\r\n"
    )
    sess2 = LiveCaptureSession(use_windows_proxy=False)
    for _, req_path, req_hdrs in sniffer.feed(stream[:45]) + sniffer.feed(stream[45:]):
        sess2.inspect_request_head(
            host="pd-release-asia-gacha.silverpalacegame.com",
            req_path=req_path,
            req_headers=req_hdrs,
        )

    st = sess2.status()
    assert st["captured_count"] == 2
    assert sess2.captured_pools["2001"].access_token == "tok_pool_2001"
    assert sess2.captured_pools["2001"].role_id == "3601426746"
    assert sess2.captured_pools["2001"].world_id == "3601"
    assert st["pools"][1]["has_token"] is True


def test_silver_palace_import_url_sp_ps1_query_format(monkeypatch):
    import backend.main as main_mod

    captured_creds = {}

    async def fake_start_refresh(game_id, custom_credentials=None):
        captured_creds["game_id"] = game_id
        captured_creds["creds"] = custom_credentials
        return "job_test_sp"

    monkeypatch.setattr(main_mod, "is_running", lambda gid: False)
    monkeypatch.setattr(main_mod, "start_refresh", fake_start_refresh)

    res = client.post(
        "/api/games/silver_palace/import_url",
        json={
            "url": (
                "uid=3601426746&world=3601&region=asia"
                "&host=pd-release-asia-gacha.silverpalacegame.com"
                "&pool_2001=tokA&pool_5001=tokB"
            )
        },
    )
    assert res.status_code == 202
    assert captured_creds["game_id"] == "silver_palace"
    creds = captured_creds["creds"]
    assert creds["role_id"] == "3601426746"
    assert creds["world_id"] == "3601"
    assert creds["region"] == "asia"
    assert len(creds["tokens"]) == 2
    assert creds["tokens"][0]["pool_id"] == "2001"
    assert creds["tokens"][0]["token"] == "tokA"
    assert creds["tokens"][0]["origin"] == "https://pd-release-asia-gacha.silverpalacegame.com"
    assert creds["tokens"][1]["pool_id"] == "5001"
    assert creds["tokens"][1]["token"] == "tokB"

    # Reject non-silverpalacegame.com host to prevent SSRF
    bad_res = client.post(
        "/api/games/silver_palace/import_url",
        json={"url": "uid=1&world=1&host=evil.example.com&pool_2001=tokA"},
    )
    assert bad_res.status_code == 400


