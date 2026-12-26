"""
games/wuwa/parser.py
Normalizes raw convene records from Kuro Games API or WuWa Tracker JSON exports into canonical pulls schema.
"""
from datetime import datetime, timezone
import json
from typing import Any, Optional


def _parse_time_to_ms(time_val: Any) -> int:
    """Parse time string 'YYYY-MM-DD HH:MM:SS' or timestamp into epoch milliseconds."""
    if not time_val:
        return 0
    if isinstance(time_val, (int, float)):
        return int(time_val * 1000) if time_val < 1e11 else int(time_val)

    s = str(time_val).strip()
    # Try ISO or standard datetime format
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s.split(".")[0], fmt)
            # Default to UTC timestamp
            return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
        except ValueError:
            continue

    return 0


def _infer_pool_type(rec: dict) -> str:
    """Map internal pool type to a string identifier."""
    if "_pool_id" in rec and rec["_pool_id"]:
        return str(rec["_pool_id"])

    if "pool_type" in rec and rec["pool_type"]:
        return str(rec["pool_type"])

    cpt = rec.get("cardPoolType")
    if cpt is not None:
        cpt_str = str(cpt).strip()
        if cpt_str.isdigit():
            return cpt_str
        low = cpt_str.lower()
        if "weapon" in low and ("event" in low or "accurate" in low):
            return "2"
        if ("resonator" in low or "character" in low) and ("event" in low or "accurate" in low):
            return "1"
        if "full-range" in low or ("standard" in low and "weapon" in low):
            return "4"
        if "standard" in low and ("resonator" in low or "character" in low):
            return "3"
        if "starter" in low or "marvel" in low or "novice" in low:
            return "5"
        if "beginner" in low:
            return "6"
        if "voyage" in low:
            return "8"
        if "collab" in low and "weapon" in low:
            return "11"
        if "collab" in low:
            return "10"
        return cpt_str

    return "1"


def parse(raw_records: list[dict]) -> list[dict]:
    """
    Parse a list of raw records into the normalized schema expected by SQLite `pulls`.
    Guarantees deterministic, sequential dedup_keys so multi-pulls (10-pulls) sharing
    identical timestamps preserve their exact chronological pulling sequence when sorted.
    """
    if not raw_records:
        return []

    # First pass: parse timestamps and pool_types
    parsed_meta = []
    for rec in raw_records:
        pool_type = _infer_pool_type(rec)
        time_val = rec.get("ts_ms") or rec.get("time") or rec.get("gachaTs")
        ts_ms = rec.get("ts_ms") if (isinstance(rec.get("ts_ms"), int) and rec.get("ts_ms") > 0) else _parse_time_to_ms(time_val)
        parsed_meta.append((pool_type, ts_ms))

    # Detect if records are predominantly newest-first (API order)
    first_ts = next((ts for _, ts in parsed_meta if ts > 0), 0)
    last_ts = next((ts for _, ts in reversed(parsed_meta) if ts > 0), 0)
    is_newest_first = first_ts > last_ts

    # Assign sequential dedup_keys in chronological order (oldest -> newest)
    indices_chrono = list(range(len(raw_records)))
    if is_newest_first:
        indices_chrono.reverse()

    seen_ts_counts: dict[tuple[str, int], int] = {}
    dedup_keys: dict[int, str] = {}

    for idx in indices_chrono:
        rec = raw_records[idx]
        if rec.get("dedup_key"):
            dedup_keys[idx] = str(rec["dedup_key"])
        else:
            pool_type, ts_ms = parsed_meta[idx]
            pair_key = (pool_type, ts_ms)
            count_idx = seen_ts_counts.get(pair_key, 0)
            seen_ts_counts[pair_key] = count_idx + 1
            dedup_keys[idx] = f"wuwa_{pool_type}_{ts_ms}_{count_idx:04d}"

    normalized = []
    for idx, rec in enumerate(raw_records):
        pool_type, ts_ms = parsed_meta[idx]
        dedup_key = dedup_keys[idx]

        res_type = str(rec.get("resourceType") or rec.get("item_type") or "").lower()
        if "resonator" in res_type or "character" in res_type:
            endpoint = "char"
            item_type = "character"
        elif "weapon" in res_type:
            endpoint = "weapon"
            item_type = "weapon"
        else:
            endpoint = rec.get("endpoint") or ("char" if pool_type in ("1", "3", "5", "8", "10", "13") else "weapon")
            item_type = "character" if endpoint == "char" else "weapon"

        item_id = str(rec.get("resourceId") or rec.get("itemId") or rec.get("item_id") or "")
        item_name = rec.get("name") or rec.get("itemName") or rec.get("item_name") or "Unknown"

        try:
            rarity = int(rec.get("qualityLevel") or rec.get("rarity") or 3)
        except (ValueError, TypeError):
            rarity = 3

        banner_name = (
            rec.get("banner_name")
            or rec.get("cardPoolType")
            or f"Pool {pool_type}"
        )

        clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}

        pull = {
            "game": "wuwa",
            "account_key": "default",
            "source": "api",
            "endpoint": endpoint,
            "pool_type": pool_type,
            "banner_id": pool_type,
            "banner_name": banner_name,
            "dedup_key": dedup_key,
            "ts_ms": ts_ms,
            "item_id": item_id,
            "item_name": item_name,
            "item_type": item_type,
            "rarity": rarity,
            "is_free": 0,
            "kind": "draw",
            "raw_json": json.dumps(clean_rec, ensure_ascii=False),
        }
        normalized.append(pull)

    return normalized
