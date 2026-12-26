"""
backend/export_import.py
Comprehensive Export & Import engine for Aether Tracker.

Supported Exports:
1. aether_json   - Full lossless backup containing pulls, computed pity counters,
                   50/50 outcomes, timestamps, banners, and game metadata.
2. wuwa_tracker  - 100% compatible with WuWa Tracker (wuwatracker-pulls_*.json) and
                   community gacha tools.
3. csv           - Spreadsheet-ready CSV with UTF-8 BOM, perfect for Excel & Google Sheets.
4. all_json      - Master tracker backup of all configured games in a single file.

Supported Imports:
1. Aether Tracker JSON backups (single-game or all-games master backup).
2. WuWa Tracker JSON exports (wuwatracker-pulls_*.json, wuwatracker-data.json, flat or nested).
3. Endfield gacha exports (full_history.json, raw_char_*.json, raw_weapon_*.json).
4. Raw Kuro Games API responses and Gryphline webview records.
5. Spreadsheet CSV exports previously exported from Aether Tracker.
"""
import csv
from datetime import datetime, timezone
import io
import json
import logging
import sqlite3
from typing import Any, Optional

from backend.db import get_conn, upsert_pulls
from backend.plugin_loader import all_plugins, get_plugin
from backend.stats import _row_to_annotated

logger = logging.getLogger(__name__)


def _format_time_str(ts_ms: int) -> str:
    """Format millisecond timestamp to 'YYYY-MM-DD HH:MM:SS' UTC."""
    if not ts_ms:
        return ""
    try:
        dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _get_annotated_pulls_for_game(conn: sqlite3.Connection, game_id: str):
    """Retrieve and pity-annotate all pulls for a game, in ascending chronological order."""
    from backend.pity_engine import annotate_group

    plugin = get_plugin(game_id)
    if plugin is None:
        return [], None, 6

    meta = plugin.meta
    top_rarity: int = meta.get("top_rarity", 5 if game_id == "wuwa" else 6)
    pity_groups: list[dict] = meta.get("pity_groups", [])

    banners_path = plugin.game_dir / "banners.json"
    banners: list[dict] = []
    if banners_path.is_file():
        try:
            banners = json.loads(banners_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    rows = conn.execute(
        """SELECT * FROM pulls
           WHERE game=?
           ORDER BY ts_ms ASC, dedup_key ASC""",
        (game_id,),
    ).fetchall()

    pulls = [_row_to_annotated(r) for r in rows]
    for group_cfg in pity_groups:
        annotate_group(pulls, group_cfg, banners, top_rarity)

    return pulls, plugin, top_rarity


# ═══════════════════════════════════════════════════════════════════════════
# EXPORT IMPLEMENTATION
# ═══════════════════════════════════════════════════════════════════════════

def export_game(
    conn: sqlite3.Connection,
    game_id: str,
    fmt: str = "aether_json",
) -> tuple[str, str, str]:
    """
    Export pulls for a specific game in the requested format.
    Returns (content_str, media_type, filename).
    """
    pulls, plugin, top_rarity = _get_annotated_pulls_for_game(conn, game_id)
    game_name = plugin.name if plugin else game_id
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if fmt == "wuwa_tracker":
        # Formatted specifically for WuWa Tracker compatibility
        wuwa_pulls = []
        player_id = "default"
        for p in pulls:
            # Try to recover original raw fields if present
            raw = {}
            if p.raw_json:
                try:
                    raw = json.loads(p.raw_json)
                except Exception:
                    pass

            p_id = raw.get("playerId") or raw.get("player_id")
            if p_id and player_id == "default":
                player_id = str(p_id)

            card_pool = raw.get("cardPoolType") or p.banner_name or f"Pool {p.pool_type}"
            res_id = raw.get("resourceId") or raw.get("itemId") or p.item_id
            if isinstance(res_id, str) and res_id.isdigit():
                res_id = int(res_id)

            res_type = raw.get("resourceType") or ("Resonator" if p.item_type == "character" else "Weapon")
            time_str = raw.get("time") or _format_time_str(p.ts_ms)

            entry = {
                "cardPoolType": card_pool,
                "resourceId": res_id,
                "qualityLevel": p.rarity or (5 if p.is_top_rarity else 3),
                "resourceType": res_type,
                "name": p.item_name or "Unknown",
                "count": 1,
                "time": time_str,
            }
            if p.pity_before is not None:
                entry["pity"] = p.pity_before + 1
            wuwa_pulls.append(entry)

        doc = {
            "source": "Aether Tracker",
            "exportVersion": "1.0",
            "exportedAt": datetime.now(timezone.utc).isoformat(),
            "playerId": player_id,
            "totalPulls": len(wuwa_pulls),
            "pulls": wuwa_pulls,
        }
        content = json.dumps(doc, ensure_ascii=False, indent=2)
        filename = f"wuwatracker-pulls_{game_id}_{today_str}.json"
        return content, "application/json", filename

    elif fmt == "csv":
        # Spreadsheet-ready CSV with UTF-8 BOM
        output = io.StringIO()
        output.write("\ufeff")  # UTF-8 BOM for Microsoft Excel compatibility
        writer = csv.writer(output)
        writer.writerow([
            "Pull #",
            "Time (UTC)",
            "Game",
            "Pool / Banner",
            "Item Name",
            "Rarity",
            "Type",
            "Pity",
            "50/50 Outcome",
            "Free Pull",
            "Record ID / Key",
        ])

        for idx, p in enumerate(pulls, 1):
            time_str = _format_time_str(p.ts_ms)
            rarity_label = f"{p.rarity}★" if p.rarity else ""
            pity_val = (p.pity_before + 1) if p.pity_before is not None else ""
            outcome_label = ""
            if p.outcome == "won_5050":
                outcome_label = "Won 50/50"
            elif p.outcome == "lost_5050":
                outcome_label = "Lost 50/50"
            elif p.outcome == "guaranteed":
                outcome_label = "Guaranteed"
            elif p.outcome:
                outcome_label = p.outcome

            writer.writerow([
                idx,
                time_str,
                game_name,
                p.banner_name or p.pool_type or "",
                p.item_name or "",
                rarity_label,
                (p.item_type or "").title(),
                pity_val,
                outcome_label,
                "Yes" if p.is_free else "No",
                p.dedup_key or "",
            ])

        filename = f"aether-{game_id}-history_{today_str}.csv"
        return output.getvalue(), "text/csv; charset=utf-8", filename

    else:
        # Default: "aether_json" full lossless backup
        serialized_pulls = []
        for p in pulls:
            entry = {
                "game": p.game,
                "account_key": p.account_key,
                "source": p.source,
                "endpoint": p.endpoint,
                "pool_type": p.pool_type,
                "banner_id": p.banner_id,
                "banner_name": p.banner_name,
                "dedup_key": p.dedup_key,
                "ts_ms": p.ts_ms,
                "time": _format_time_str(p.ts_ms),
                "item_id": p.item_id,
                "item_name": p.item_name,
                "item_type": p.item_type,
                "rarity": p.rarity,
                "is_free": 1 if p.is_free else 0,
                "kind": p.kind,
                "pity": (p.pity_before + 1) if p.pity_before is not None else None,
                "outcome": p.outcome,
                "raw_json": p.raw_json,
            }
            serialized_pulls.append(entry)

        top_count = sum(1 for p in pulls if p.rarity == top_rarity)
        second_count = sum(1 for p in pulls if p.rarity == top_rarity - 1)

        doc = {
            "app": "Aether Tracker",
            "export_type": "aether_tracker_backup",
            "version": "1.0",
            "game_id": game_id,
            "game_name": game_name,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "total_pulls": len(serialized_pulls),
            "summary": {
                "top_rarity": top_rarity,
                "top_rarity_count": top_count,
                "second_rarity_count": second_count,
                "earliest_date": _format_time_str(pulls[0].ts_ms) if pulls else None,
                "latest_date": _format_time_str(pulls[-1].ts_ms) if pulls else None,
            },
            "pulls": serialized_pulls,
        }
        content = json.dumps(doc, ensure_ascii=False, indent=2)
        filename = f"aether-backup-{game_id}_{today_str}.json"
        return content, "application/json", filename


def export_all_games(conn: sqlite3.Connection, fmt: str = "json") -> tuple[str, str, str]:
    """
    Export all configured games into a master tracker backup.
    """
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if fmt == "csv":
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow([
            "Pull #",
            "Game",
            "Time (UTC)",
            "Pool / Banner",
            "Item Name",
            "Rarity",
            "Type",
            "Pity",
            "50/50 Outcome",
            "Free Pull",
            "Record ID / Key",
        ])

        row_idx = 1
        for game_id, plugin in all_plugins().items():
            pulls, _, _ = _get_annotated_pulls_for_game(conn, game_id)
            for p in pulls:
                time_str = _format_time_str(p.ts_ms)
                outcome_label = p.outcome or ""
                if p.outcome == "won_5050":
                    outcome_label = "Won 50/50"
                elif p.outcome == "lost_5050":
                    outcome_label = "Lost 50/50"
                elif p.outcome == "guaranteed":
                    outcome_label = "Guaranteed"

                writer.writerow([
                    row_idx,
                    plugin.name,
                    time_str,
                    p.banner_name or p.pool_type or "",
                    p.item_name or "",
                    f"{p.rarity}★" if p.rarity else "",
                    (p.item_type or "").title(),
                    (p.pity_before + 1) if p.pity_before is not None else "",
                    outcome_label,
                    "Yes" if p.is_free else "No",
                    p.dedup_key or "",
                ])
                row_idx += 1

        filename = f"aether-all-games-history_{today_str}.csv"
        return output.getvalue(), "text/csv; charset=utf-8", filename

    # Default: Master JSON
    master_doc = {
        "app": "Aether Tracker",
        "export_type": "aether_tracker_master_backup",
        "version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "games": {},
    }

    for game_id, plugin in all_plugins().items():
        pulls, _, top_rarity = _get_annotated_pulls_for_game(conn, game_id)
        serialized = []
        for p in pulls:
            serialized.append({
                "game": p.game,
                "account_key": p.account_key,
                "source": p.source,
                "endpoint": p.endpoint,
                "pool_type": p.pool_type,
                "banner_id": p.banner_id,
                "banner_name": p.banner_name,
                "dedup_key": p.dedup_key,
                "ts_ms": p.ts_ms,
                "time": _format_time_str(p.ts_ms),
                "item_id": p.item_id,
                "item_name": p.item_name,
                "item_type": p.item_type,
                "rarity": p.rarity,
                "is_free": 1 if p.is_free else 0,
                "kind": p.kind,
                "pity": (p.pity_before + 1) if p.pity_before is not None else None,
                "outcome": p.outcome,
                "raw_json": p.raw_json,
            })
        master_doc["games"][game_id] = {
            "name": plugin.name,
            "top_rarity": top_rarity,
            "total_pulls": len(serialized),
            "pulls": serialized,
        }

    content = json.dumps(master_doc, ensure_ascii=False, indent=2)
    filename = f"aether-master-backup_{today_str}.json"
    return content, "application/json", filename


# ═══════════════════════════════════════════════════════════════════════════
# IMPORT IMPLEMENTATION
# ═══════════════════════════════════════════════════════════════════════════

def _extract_records_from_payload(payload: Any) -> list[dict]:
    """
    Robustly extract a flat list of pull records from any JSON structure
    (list, wrapped object, dict-of-pools, Kuro/Gryphline envelope, etc.).
    """
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]

    if isinstance(payload, dict):
        # 1. Direct standard wrappers
        for key in ("pulls", "records", "convenes", "list", "log_data", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                # In case data contains {"list": [...]}
                if val and isinstance(val[0], dict):
                    return val
            elif isinstance(val, dict):
                inner_list = val.get("list") or val.get("records") or val.get("pulls") or val.get("log_data")
                if isinstance(inner_list, list):
                    return [x for x in inner_list if isinstance(x, dict)]

        # 2. Check if dictionary maps pool keys to lists of records
        # E.g. {"char/E_CharacterGachaPoolType_Special": [...], "char/...": [...]}
        pooled_records = []
        is_pool_dict = False
        for k, v in payload.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                is_pool_dict = True
                for item in v:
                    # Tag pool hint if needed
                    if "_pool_type" not in item:
                        item["_pool_type"] = k.split("/")[-1] if "/" in k else k
                    pooled_records.append(item)

        if is_pool_dict and pooled_records:
            return pooled_records

        # 3. Single record in dict
        if any(k in payload for k in ("cardPoolType", "resourceId", "charId", "seqId", "name", "itemName", "ts_ms")):
            return [payload]

    return []


def _detect_game_from_records(records: list[dict], default_game: Optional[str] = None) -> str:
    """Intelligently determine which game records belong to."""
    wuwa_score = 0
    endfield_score = 0
    nte_score = 0
    sp_score = 0

    for r in records[:30]:
        # Explicit game field
        if r.get("game") == "wuwa":
            wuwa_score += 10
        elif r.get("game") == "endfield":
            endfield_score += 10
        elif r.get("game") == "nte":
            nte_score += 10
        elif r.get("game") == "silver_palace":
            sp_score += 10

        # Silver Palace specific traits
        pool_text = str(r.get("pool_type_name") or r.get("banner_name") or r.get("pool_type") or "").lower()
        item_type_text = str(r.get("item_type_name") or r.get("item_type") or "").lower()
        item_lower = str(r.get("item_name") or r.get("name") or "").lower()
        if any(t in pool_text for t in ("repertoire", "monologue", "debut performance", "limited_motive", "standard_motive", "standard_char")):
            sp_score += 6
        if item_type_text == "motive":
            sp_score += 5
        if "item_type_name" in r and "pool_type_name" in r and "level" in r:
            sp_score += 6
        if any(c in item_lower for c in ("cinderella", "red rose", "gratia", "tinsley", "cynthia ii", "morgane", "cordelia", "captain kaboom")):
            sp_score += 5

        # NTE specific traits
        if any(c in item_lower for c in ("akekuri", "nanally", "sakishima", "lacrimosa", "mint")):
            nte_score += 6
        if any(t in pool_text for t in ("scarborough", "solid_dice", "fabricated_dice", "tri-key")):
            nte_score += 5

        # WuWa specific traits
        if "cardPoolType" in r:
            wuwa_score += 3
        if "resourceId" in r:
            wuwa_score += 3
        if "qualityLevel" in r:
            wuwa_score += 2
        if r.get("resourceType") in ("Resonator", "Weapon"):
            wuwa_score += 3

        # Endfield specific traits
        if "charId" in r or "weaponId" in r:
            endfield_score += 4
        if "seqId" in r:
            endfield_score += 3
        if "poolId" in r:
            endfield_score += 2
        if str(r.get("pool_type", "")).startswith("E_CharacterGachaPoolType"):
            endfield_score += 5

    scores = {
        "silver_palace": sp_score,
        "nte": nte_score,
        "wuwa": wuwa_score,
        "endfield": endfield_score,
    }
    best_game, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score > 0:
        return best_game
    return default_game or "wuwa"


def _parse_csv_content(csv_text: str) -> list[dict]:
    """Parse CSV text into generic pull dictionaries."""
    records = []
    # Strip potential BOM
    if csv_text.startswith("\ufeff"):
        csv_text = csv_text[1:]

    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        # Standardize keys by stripping and lowercasing
        clean_row = {k.strip().lower(): v.strip() for k, v in row.items() if k}

        item_name = (
            clean_row.get("item name")
            or clean_row.get("name")
            or clean_row.get("item")
            or ""
        )
        if not item_name:
            continue

        banner_name = (
            clean_row.get("pool / banner")
            or clean_row.get("banner")
            or clean_row.get("pool")
            or clean_row.get("cardpooltype")
            or ""
        )

        rarity_str = clean_row.get("rarity", "").replace("★", "").replace("*", "").strip()
        try:
            rarity = int(rarity_str)
        except ValueError:
            rarity = 3

        time_str = clean_row.get("time (utc)") or clean_row.get("time") or clean_row.get("date") or ""
        item_type = clean_row.get("type") or clean_row.get("item type") or ""
        game = clean_row.get("game", "").lower()
        if "wuthering" in game or "wuwa" in game:
            game = "wuwa"
        elif "endfield" in game or "arknights" in game:
            game = "endfield"
        elif "neverness" in game or "nte" in game or "everness" in game:
            game = "nte"
        elif "silver" in game and "palace" in game or game == "silver_palace":
            game = "silver_palace"
        else:
            game = ""

        dedup_key = clean_row.get("record id / key") or clean_row.get("key") or clean_row.get("id") or ""

        rec = {
            "name": item_name,
            "cardPoolType": banner_name,
            "qualityLevel": rarity,
            "rarity": rarity,
            "time": time_str,
            "item_type": item_type,
            "game": game,
        }
        if dedup_key:
            rec["dedup_key"] = dedup_key
        records.append(rec)

    return records


def parse_and_preview_import(
    conn: sqlite3.Connection,
    content_str: str,
    target_game_id: Optional[str] = None,
) -> dict:
    """
    Analyze raw file content without writing to DB.
    Returns preview info: detected game, record count, new vs duplicate, date range, etc.
    """
    content_str = content_str.strip()
    if not content_str:
        return {"valid": False, "error": "Import content is empty."}

    raw_records: list[dict] = []
    is_master_backup = False
    master_games_data = {}

    # 1. Try parsing as JSON
    try:
        data = json.loads(content_str)
        if isinstance(data, dict) and data.get("export_type") == "aether_tracker_master_backup":
            is_master_backup = True
            master_games_data = data.get("games", {})
        else:
            raw_records = _extract_records_from_payload(data)
    except json.JSONDecodeError:
        # 2. Try parsing as CSV
        try:
            raw_records = _parse_csv_content(content_str)
        except Exception as e:
            return {"valid": False, "error": f"Failed to parse file: {e}"}

    if is_master_backup:
        # Multi-game master preview
        total_recs = 0
        games_summary = {}
        for gid, ginfo in master_games_data.items():
            g_pulls = ginfo.get("pulls", [])
            total_recs += len(g_pulls)
            games_summary[gid] = {
                "name": ginfo.get("name", gid),
                "total": len(g_pulls),
            }
        return {
            "valid": True,
            "is_master": True,
            "format": "aether_master_backup",
            "total_records": total_recs,
            "games": games_summary,
            "message": f"Master backup containing {total_recs} pulls across {len(games_summary)} games.",
        }

    if not raw_records:
        return {"valid": False, "error": "No valid pull records recognized in this file."}

    # Detect game
    detected_game = target_game_id or _detect_game_from_records(raw_records, target_game_id)
    plugin = get_plugin(detected_game)
    if plugin is None:
        return {"valid": False, "error": f"Game plugin '{detected_game}' not found."}

    # Run parser
    normalized = plugin.parser_module.parse(raw_records)
    if not normalized:
        return {"valid": False, "error": "Parser could not extract valid pulls."}

    records_for_db = []
    for np in normalized:
        d = np if isinstance(np, dict) else np.__dict__ if hasattr(np, "__dict__") else dict(np)
        records_for_db.append(d)

    # Check for existing dedup keys in SQLite database
    placeholders = ",".join("?" for _ in records_for_db[:5000])
    keys = [r["dedup_key"] for r in records_for_db[:5000]]
    existing_rows = conn.execute(
        f"""SELECT dedup_key FROM pulls
            WHERE game=? AND dedup_key IN ({placeholders})""",
        [detected_game, *keys],
    ).fetchall()
    existing_keys = {r["dedup_key"] for r in existing_rows}

    dup_count = sum(1 for r in records_for_db if r["dedup_key"] in existing_keys)
    new_count = len(records_for_db) - dup_count

    # Rarity breakdown
    rarity_counts: dict[int, int] = {}
    sample_top_items: list[str] = []
    top_rarity = plugin.meta.get("top_rarity", 5 if detected_game == "wuwa" else 6)

    timestamps = [r["ts_ms"] for r in records_for_db if r.get("ts_ms")]
    earliest_date = _format_time_str(min(timestamps)) if timestamps else "—"
    latest_date = _format_time_str(max(timestamps)) if timestamps else "—"

    for r in records_for_db:
        rar = r.get("rarity") or 3
        rarity_counts[rar] = rarity_counts.get(rar, 0) + 1
        if rar >= top_rarity and r.get("item_name"):
            if r["item_name"] not in sample_top_items:
                sample_top_items.append(r["item_name"])

    return {
        "valid": True,
        "is_master": False,
        "format": "single_game",
        "detected_game": detected_game,
        "game_name": plugin.name,
        "total_records": len(records_for_db),
        "new_records": new_count,
        "duplicate_records": dup_count,
        "earliest_date": earliest_date,
        "latest_date": latest_date,
        "rarity_counts": rarity_counts,
        "sample_top_items": sample_top_items[:6],
        "message": f"Ready to import {new_count} new pulls ({dup_count} duplicate pulls will be safely skipped).",
    }


def execute_import(
    conn: sqlite3.Connection,
    content_str: str,
    target_game_id: Optional[str] = None,
) -> dict:
    """
    Import pulls from content_str directly into SQLite pulls table.
    Supports single game files and master multi-game backups.
    """
    content_str = content_str.strip()
    if not content_str:
        return {"success": False, "error": "Content is empty."}

    # 1. Check if master backup
    try:
        data = json.loads(content_str)
        if isinstance(data, dict) and data.get("export_type") == "aether_tracker_master_backup":
            total_imported = 0
            games_report = {}
            for gid, ginfo in data.get("games", {}).items():
                g_pulls = ginfo.get("pulls", [])
                plugin = get_plugin(gid)
                if not plugin or not g_pulls:
                    continue
                normalized = plugin.parser_module.parse(g_pulls)
                recs = [np if isinstance(np, dict) else dict(np) for np in normalized]
                new_c = upsert_pulls(conn, recs)
                total_imported += new_c
                games_report[gid] = {"imported": new_c, "total": len(recs)}

            if total_imported > 0:
                try:
                    from backend.d1_sync import auto_sync_d1_in_background
                    auto_sync_d1_in_background()
                except Exception:
                    pass

            return {
                "success": True,
                "is_master": True,
                "imported_count": total_imported,
                "games": games_report,
                "message": f"Master backup successfully restored: {total_imported} pulls inserted.",
            }
        else:
            raw_records = _extract_records_from_payload(data)
    except json.JSONDecodeError:
        raw_records = _parse_csv_content(content_str)

    if not raw_records:
        return {"success": False, "error": "No pull records found to import."}

    detected_game = target_game_id or _detect_game_from_records(raw_records, target_game_id)
    plugin = get_plugin(detected_game)
    if plugin is None:
        return {"success": False, "error": f"Plugin '{detected_game}' not found."}

    normalized = plugin.parser_module.parse(raw_records)
    records_for_db = []
    for np in normalized:
        d = np if isinstance(np, dict) else np.__dict__ if hasattr(np, "__dict__") else dict(np)
        records_for_db.append(d)

    new_count = upsert_pulls(conn, records_for_db)
    dup_count = len(records_for_db) - new_count

    if new_count > 0:
        try:
            from backend.d1_sync import auto_sync_d1_in_background
            auto_sync_d1_in_background(game_id=detected_game)
        except Exception:
            pass

    return {
        "success": True,
        "is_master": False,
        "game_id": detected_game,
        "game_name": plugin.name,
        "imported_count": new_count,
        "duplicate_count": dup_count,
        "total_records": len(records_for_db),
        "message": f"Successfully imported {new_count} new pulls ({dup_count} duplicates skipped).",
    }
