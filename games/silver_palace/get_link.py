"""
games/silver_palace/get_link.py
Finds and extracts Silver Palace Revelation Records redirect URLs from the local
Chromium/CEF webcache SQLite History database (Saved/webcache_*/Default/History).
Outputs JSON to stdout for backend/script_runner.py.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_running_guard() -> dict | None:
    """
    HIGHEST PRIORITY SAFETY CHECK:
    Cannot read webcache files or touch game directories while Silver Palace or its launcher is running.
    """
    try:
        from backend.process_check import check_game_running
        is_running, procs, msg, hint = check_game_running("silver_palace")
        if is_running:
            return {
                "success": False,
                "game_running": True,
                "running_processes": procs,
                "message": msg,
                "hint": hint,
            }
    except Exception:
        pass
    return None


def find_candidate_histories() -> list[Path]:
    """
    Locate Chromium/CEF History SQLite files under SilverPalace/Saved/webcache_*/Default/History,
    sorted by modification time descending (most recent first).
    """
    candidates: list[Path] = []
    seen: set[Path] = set()

    base_saved_dirs = [
        Path(r"J:\Games\SilverPalaceLauncherGlobal\Silver Palace\SilverPalace\Saved"),
        Path(r"C:\Games\SilverPalaceLauncherGlobal\Silver Palace\SilverPalace\Saved"),
        Path(r"D:\Games\SilverPalaceLauncherGlobal\Silver Palace\SilverPalace\Saved"),
        Path(r"E:\Games\SilverPalaceLauncherGlobal\Silver Palace\SilverPalace\Saved"),
        Path(r"C:\Program Files\SilverPalaceLauncherGlobal\Silver Palace\SilverPalace\Saved"),
        Path(r"C:\Program Files\Silver Palace\SilverPalace\Saved"),
    ]

    for drive in ["C", "D", "E", "F", "G", "H", "I", "J"]:
        root = Path(f"{drive}:\\")
        if not root.exists():
            continue
        for rel in (
            Path("Games") / "SilverPalaceLauncherGlobal" / "Silver Palace" / "SilverPalace" / "Saved",
            Path("SilverPalaceLauncherGlobal") / "Silver Palace" / "SilverPalace" / "Saved",
            Path("Silver Palace") / "SilverPalace" / "Saved",
            Path("SilverPalace") / "Saved",
        ):
            p = root / rel
            if p not in base_saved_dirs:
                base_saved_dirs.append(p)

    for saved_dir in base_saved_dirs:
        if not saved_dir.is_dir():
            continue
        for hist_path in saved_dir.glob("webcache_*/Default/History"):
            if hist_path.is_file():
                resolved = hist_path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    candidates.append(hist_path)

    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates


def extract_urls_from_history(history_path: Path) -> list[str]:
    """
    Safely copy the Chromium History SQLite database to a temporary file,
    query the `urls` table ordered by `last_visit_time` descending,
    and return the latest `/gacha/redirect` URL per `pool_id` for the active account.
    """
    tmp_dir = tempfile.mkdtemp(prefix="sp_hist_")
    tmp_db = Path(tmp_dir) / "History"
    try:
        shutil.copy2(history_path, tmp_db)
        conn = sqlite3.connect(str(tmp_db))
        try:
            rows = conn.execute(
                """
                SELECT url, last_visit_time
                FROM urls
                WHERE url LIKE '%/gacha/redirect%'
                ORDER BY last_visit_time DESC
                """
            ).fetchall()
        finally:
            conn.close()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if not rows:
        return []

    active_role_id: str | None = None
    urls_by_pool: dict[str, str] = {}
    fallback_urls: list[str] = []

    for (url, _visit_time) in rows:
        if not url or "ticket=" not in url:
            continue
        parsed = urllib.parse.urlparse(url)
        params = urllib.parse.parse_qs(parsed.query)
        role_id = params.get("role_id", [""])[0]
        pool_id = params.get("pool_id", [""])[0]
        ticket = params.get("ticket", [""])[0]
        sign = params.get("sign", [""])[0]
        if not ticket or not sign:
            continue

        if active_role_id is None and role_id:
            active_role_id = role_id

        if active_role_id and role_id and role_id != active_role_id:
            continue

        if pool_id:
            if pool_id not in urls_by_pool:
                urls_by_pool[pool_id] = url
        elif url not in fallback_urls:
            fallback_urls.append(url)

    return list(urls_by_pool.values()) + fallback_urls


def parse_url_metadata(url: str) -> dict:
    """Extract non-secret metadata fields from a Silver Palace redirect URL."""
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    return {
        "role_id": params.get("role_id", [""])[0],
        "world_id": params.get("world_id", [""])[0],
        "region": params.get("region", ["asia"])[0],
        "lang": params.get("lang", ["c_en"])[0],
        "pool_id": params.get("pool_id", [""])[0],
    }


def main() -> None:
    running_err = check_running_guard()
    if running_err:
        print(json.dumps(running_err))
        return

    histories = find_candidate_histories()
    if not histories:
        print(json.dumps({
            "success": False,
            "message": "Silver Palace webcache History database not found.",
            "hint": "Open Revelation Records in Silver Palace first, close the game and launcher, then try again."
        }))
        return

    extracted_urls: list[str] = []
    for hist_path in histories:
        try:
            urls = extract_urls_from_history(hist_path)
            if urls:
                extracted_urls = urls
                break
        except Exception:
            continue

    if not extracted_urls:
        print(json.dumps({
            "success": False,
            "message": "Found Silver Palace webcache, but no Revelation Records URL was present.",
            "hint": "Please open Revelation Records in-game (click each banner type you want to sync), close the game, and click Refresh right away."
        }))
        return

    meta = parse_url_metadata(extracted_urls[0])
    print(json.dumps({
        "success": True,
        "credentials": {
            "url": extracted_urls[0],
            "urls": extracted_urls,
            "role_id": meta["role_id"],
            "world_id": meta["world_id"],
            "region": meta["region"],
            "lang": meta["lang"],
        }
    }))


if __name__ == "__main__":
    main()
