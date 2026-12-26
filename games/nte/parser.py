"""
games/nte/parser.py
Normalizes pull records from screenshot AI parsing, backups, or community formats into canonical SQLite pulls schema.
"""
from datetime import datetime, timezone
import json
import re
from typing import Any, Optional


def _parse_time_to_ms(time_val: Any) -> int:
    """Parse time string 'YYYY-MM-DD HH:MM:SS', 'Oct. 9, 2026 00:41:04', or timestamp into epoch milliseconds."""
    if not time_val:
        return int(datetime.now(timezone.utc).timestamp() * 1000)
    if isinstance(time_val, (int, float)):
        return int(time_val * 1000) if time_val < 1e11 else int(time_val)

    s = str(time_val).strip()
    # Normalize month abbreviations with trailing periods: e.g. "Oct. 9, 2026" -> "Oct 9, 2026"
    s_cleaned = re.sub(r'([A-Za-z]+)\.', r'\1', s)

    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%b %d, %Y %H:%M:%S",
        "%b %d, %Y %H:%M",
        "%B %d, %Y %H:%M:%S",
        "%B %d, %Y %H:%M",
        "%d %b %Y %H:%M:%S",
        "%d %B %Y %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(s_cleaned.split(".")[0] if "%" in fmt and "-" in fmt else s_cleaned, fmt)
            return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
        except ValueError:
            continue

    return int(datetime.now(timezone.utc).timestamp() * 1000)


def _normalize_rarity(rarity_val: Any) -> int:
    """Map S/A/B rank strings, color names, or 5/4/3 integers to canonical 5, 4, 3."""
    if rarity_val is None:
        return 3
    if isinstance(rarity_val, (int, float)):
        return max(3, min(5, int(rarity_val)))
    s = str(rarity_val).strip().upper()
    if any(k in s for k in ("S", "5", "GOLD", "ORANGE", "SSR")):
        return 5
    if any(k in s for k in ("A", "4", "PURPLE", "MAGENTA", "SR")):
        return 4
    if any(k in s for k in ("B", "3", "BLUE", "GREY", "GRAY", "WHITE", "R")):
        return 3
    return 3


def _infer_pool_type(rec: dict) -> tuple[str, str]:
    """
    Returns (pool_type, banner_name).
    Categories:
    - 'limited_char': Scarborough Fair / Solid Dice / Limited Board
    - 'standard': Fabricated Dice / Standard Board
    - 'arc_weapon': Arc Research Program / Tri-Keys
    """
    raw_banner = str(
        rec.get("banner_name")
        or rec.get("pool_type")
        or rec.get("board_type")
        or rec.get("banner")
        or rec.get("cardPoolType")
        or "limited_char"
    ).strip()
    low = raw_banner.lower()

    if any(k in low for k in ("arc", "weapon", "tri-key", "tri_key", "tri key", "program")):
        return "arc_weapon", raw_banner or "Arc Research Program"
    if any(k in low for k in ("standard", "fabricated", "permanent")):
        return "standard", raw_banner or "Standard Board"
    return "limited_char", raw_banner or "Limited Board"


def parse(raw_records: list[dict]) -> list[dict]:
    """
    Parse a list of raw records (from screenshot AI or file imports)
    into the normalized schema expected by SQLite `pulls`.
    """
    seen_counts: dict[tuple[int, str], int] = {}
    normalized = []

    for idx, rec in enumerate(raw_records):
        pool_type, banner_name = _infer_pool_type(rec)

        raw_item = str(rec.get("item_name") or rec.get("name") or rec.get("itemName") or "Unknown").strip()
        res_type = str(rec.get("item_type") or rec.get("resourceType") or "").lower()

        # Handle explicit in-game NTE prefixes: "Character - Mint", "Arc - Watch Your Heads!", "Glider - ...", "Item - ...", "Gift - ..."
        qty = int(rec.get("quantity") or rec.get("count") or 1)
        if re.match(r"^character\s*[-:]\s*", raw_item, flags=re.IGNORECASE):
            item_name = re.sub(r"^character\s*[-:]\s*", "", raw_item, flags=re.IGNORECASE).strip()
            item_type = "character"
            endpoint = "char"
        elif re.match(r"^(?:arc|weapon)\s*[-:]\s*", raw_item, flags=re.IGNORECASE):
            item_name = re.sub(r"^(?:arc|weapon)\s*[-:]\s*", "", raw_item, flags=re.IGNORECASE).strip()
            item_type = "weapon"  # Arc weapon
            endpoint = "weapon"
        elif re.match(r"^glider\s*[-:]\s*", raw_item, flags=re.IGNORECASE):
            item_name = re.sub(r"^glider\s*[-:]\s*", "", raw_item, flags=re.IGNORECASE).strip()
            item_type = "glider"
            endpoint = "glider"
        elif re.match(r"^item\s*[-:]\s*", raw_item, flags=re.IGNORECASE):
            item_name = re.sub(r"^item\s*[-:]\s*", "", raw_item, flags=re.IGNORECASE).strip()
            item_type = "item"
            endpoint = "item"
        elif re.match(r"^(?:gift|points?\s*gift|reward|box|pack|bonus)\s*[-:]\s*", raw_item, flags=re.IGNORECASE):
            item_name = re.sub(r"^(?:gift|points?\s*gift|reward|box|pack|bonus)\s*[-:]\s*", "", raw_item, flags=re.IGNORECASE).strip()
            item_type = "gift"
            endpoint = "gift"
        elif "glider" in res_type or rec.get("item_type") == "glider":
            item_name = raw_item
            item_type = "glider"
            endpoint = "glider"
        elif "item" in res_type or rec.get("item_type") == "item":
            item_name = raw_item
            item_type = "item"
            endpoint = "item"
        elif "gift" in res_type or rec.get("item_type") == "gift":
            item_name = raw_item
            item_type = "gift"
            endpoint = "gift"
        else:
            item_name = raw_item
            if any(k in res_type for k in ("arc", "weapon", "equipment")):
                endpoint = "weapon"
                item_type = "weapon"
            elif any(k in res_type for k in ("glider",)):
                endpoint = "glider"
                item_type = "glider"
            elif any(k in res_type for k in ("item", "material")):
                endpoint = "item"
                item_type = "item"
            else:
                endpoint = "char" if pool_type != "arc_weapon" else "weapon"
                item_type = "character" if endpoint == "char" else "weapon"

        time_val = rec.get("ts_ms") or rec.get("time") or rec.get("timestamp") or rec.get("date") or rec.get("acquisition_time")
        ts_ms = rec.get("ts_ms") if (isinstance(rec.get("ts_ms"), int) and rec.get("ts_ms") > 0) else _parse_time_to_ms(time_val)

        item_id = str(rec.get("item_id") or rec.get("resourceId") or "")
        rarity = _normalize_rarity(rec.get("rarity") or rec.get("qualityLevel") or rec.get("rank"))

        # Never classify convening dice currency as high-rarity characters or arcs
        if re.search(r'\b(?:solid\s*dice|fabricated\s*dice)\b', item_name, flags=re.IGNORECASE):
            item_type = "item"
            endpoint = "item"
            rarity = 3

        # Deduplication key
        if rec.get("dedup_key"):
            dedup_key = str(rec["dedup_key"])
        else:
            pair_key = (ts_ms, item_name)
            count_idx = seen_counts.get(pair_key, 0) + 1
            seen_counts[pair_key] = count_idx
            dedup_key = f"nte_{pool_type}_{ts_ms}_{re.sub(r'[^a-zA-Z0-9]', '', item_name)}_{count_idx}"

        banner_id = rec.get("banner_id") or pool_type
        clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}
        clean_rec["raw_item_name"] = raw_item
        clean_rec["quantity"] = qty

        # Special roll types (e.g. Points Gift)
        roll_res = str(rec.get("roll_result") or rec.get("roll") or "").strip()
        is_gift_roll = (
            any(k in roll_res.lower() for k in ("point", "gift"))
            or item_type == "gift"
            or bool(rec.get("is_gift"))
            or bool(rec.get("is_free"))
            or rec.get("kind") in ("points_gift", "gift")
        )
        kind = "points_gift" if is_gift_roll else "draw"
        is_free = 1 if is_gift_roll else 0
        clean_rec["is_gift"] = is_gift_roll

        pull = {
            "game": "nte",
            "account_key": "default",
            "source": rec.get("source", "screenshot"),
            "endpoint": endpoint,
            "pool_type": pool_type,
            "banner_id": banner_id,
            "banner_name": banner_name,
            "dedup_key": dedup_key,
            "ts_ms": ts_ms,
            "item_id": item_id,
            "item_name": item_name,
            "item_type": item_type,
            "rarity": rarity,
            "quantity": qty,
            "is_free": is_free,
            "kind": kind,
            "is_gift": bool(is_gift_roll),
            "roll_result": roll_res or ("Points Gift" if is_gift_roll else "Dice Roll"),
            "raw_json": json.dumps(clean_rec, ensure_ascii=False),
        }
        normalized.append(pull)

    return normalized
