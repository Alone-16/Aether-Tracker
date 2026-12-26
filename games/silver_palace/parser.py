"""
games/silver_palace/parser.py
Normalizes Silver Palace Revelation Records from `/server/index.php/gacha/get_list`,
Aether JSON backups, or CSV exports into the canonical SQLite `pulls` schema.
"""
from datetime import datetime, timezone
import json
from typing import Any


POOL_NAME_TO_ID = {
    "limited-time repertoire": "limited_char",
    "limited repertoire": "limited_char",
    "limited-time monologue": "limited_motive",
    "limited monologue": "limited_motive",
    "debut performance": "debut",
    "a new curtain rises": "debut",
    "standard repertoire": "standard_char",
    "standard monologue": "standard_motive",
}

POOL_ID_TO_CANONICAL = {
    "2001": ("limited_char", "Limited-Time Repertoire"),
    "3001": ("limited_motive", "Limited-Time Monologue"),
    "4001": ("debut", "Debut Performance"),
    "1001": ("standard_char", "Standard Repertoire"),
    "5001": ("standard_motive", "Standard Monologue"),
}

CANONICAL_POOL_LABELS = {
    "limited_char": "Limited-Time Repertoire",
    "limited_motive": "Limited-Time Monologue",
    "debut": "Debut Performance",
    "standard_char": "Standard Repertoire",
    "standard_motive": "Standard Monologue",
}


def _parse_time_to_ms(time_val: Any) -> int:
    """Parse 'YYYY-MM-DD HH:MM:SS', ISO strings, or numeric timestamps into UTC epoch ms."""
    if not time_val:
        return 0
    if isinstance(time_val, (int, float)):
        return int(time_val * 1000) if time_val < 1e11 else int(time_val)

    s = str(time_val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s.split(".")[0], fmt)
            return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
        except ValueError:
            continue
    return 0


def _infer_pool(rec: dict) -> tuple[str, str]:
    """Return `(canonical_pool_id, banner_name)` for a raw Silver Palace record."""
    raw_pool_name = str(
        rec.get("pool_type_name")
        or rec.get("banner_name")
        or rec.get("cardPoolType")
        or ""
    ).strip()

    raw_pool_type = str(rec.get("pool_type") or "").strip()
    raw_pool_id = str(rec.get("_pool_id") or rec.get("pool_id") or "").strip()

    # 1. Explicit canonical pool_type
    if raw_pool_type in CANONICAL_POOL_LABELS:
        return raw_pool_type, raw_pool_name or CANONICAL_POOL_LABELS[raw_pool_type]

    # 2. Match English banner name (e.g. "Limited-Time Repertoire")
    low_name = raw_pool_name.lower()
    if low_name in POOL_NAME_TO_ID:
        cid = POOL_NAME_TO_ID[low_name]
        return cid, CANONICAL_POOL_LABELS[cid]

    low_type = raw_pool_type.lower()
    if low_type in POOL_NAME_TO_ID:
        cid = POOL_NAME_TO_ID[low_type]
        return cid, CANONICAL_POOL_LABELS[cid]

    # Keyword fuzzy matching
    if "repertoire" in low_name or "repertoire" in low_type:
        cid = "limited_char" if "limited" in (low_name + low_type) else "standard_char"
        return cid, CANONICAL_POOL_LABELS[cid]
    if "monologue" in low_name or "monologue" in low_type:
        cid = "limited_motive" if "limited" in (low_name + low_type) else "standard_motive"
        return cid, CANONICAL_POOL_LABELS[cid]
    if "debut" in low_name or "curtain" in low_name or "debut" in low_type:
        return "debut", CANONICAL_POOL_LABELS["debut"]

    # 3. Fallback to numeric pool_id
    if raw_pool_id in POOL_ID_TO_CANONICAL:
        cid, label = POOL_ID_TO_CANONICAL[raw_pool_id]
        return cid, raw_pool_name or label

    return raw_pool_type or raw_pool_id or "limited_char", raw_pool_name or "Limited-Time Repertoire"


def _infer_rarity(rec: dict) -> int:
    """
    Map Silver Palace `level` (`0`=3★, `1`/`2`=4★, `3`/`4`=5★) or explicit `rarity` to 3/4/5.
    """
    if rec.get("rarity") is not None:
        try:
            r = int(rec["rarity"])
            if r in (3, 4, 5):
                return r
        except (TypeError, ValueError):
            pass

    if rec.get("qualityLevel") is not None:
        try:
            r = int(rec["qualityLevel"])
            if r in (3, 4, 5):
                return r
        except (TypeError, ValueError):
            pass

    if rec.get("level") is not None:
        try:
            lvl = int(rec["level"])
            if lvl >= 3:
                return 5
            if lvl >= 1:
                return 4
            return 3
        except (TypeError, ValueError):
            pass

    return 3


def _infer_item_type_and_endpoint(rec: dict, pool_id: str) -> tuple[str, str]:
    """Return `(endpoint, item_type)` ('char'/'character' or 'weapon'/'motive')."""
    raw_type = str(
        rec.get("item_type_name")
        or rec.get("item_type")
        or rec.get("resourceType")
        or ""
    ).strip().lower()

    if any(k in raw_type for k in ("char", "character", "resonator", "detective", "角色")):
        return "char", "character"
    if any(k in raw_type for k in ("motive", "weapon", "心象", "武器")):
        return "weapon", "motive"

    if rec.get("endpoint") in ("char", "weapon"):
        ep = rec["endpoint"]
        return ep, ("character" if ep == "char" else "motive")

    if pool_id in ("limited_motive", "standard_motive"):
        return "weapon", "motive"
    return "char", "character"


def parse(raw_records: list[dict]) -> list[dict]:
    """
    Parse raw Silver Palace records into canonical SQLite `pulls` dicts.
    Preserves chronological order for 10-pulls sharing the same timestamp.
    """
    if not raw_records:
        return []

    parsed_meta: list[tuple[str, str, int]] = []
    for rec in raw_records:
        pool_id, banner_name = _infer_pool(rec)
        ts_raw = rec.get("ts_ms") or rec.get("date") or rec.get("time")
        if isinstance(rec.get("ts_ms"), int) and rec["ts_ms"] > 0:
            ts_ms = rec["ts_ms"]
        else:
            ts_ms = _parse_time_to_ms(ts_raw)
        parsed_meta.append((pool_id, banner_name, ts_ms))

    first_ts = next((ts for _, _, ts in parsed_meta if ts > 0), 0)
    last_ts = next((ts for _, _, ts in reversed(parsed_meta) if ts > 0), 0)
    is_newest_first = first_ts > last_ts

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
            pool_id, _, ts_ms = parsed_meta[idx]
            pair_key = (pool_id, ts_ms)
            count_idx = seen_ts_counts.get(pair_key, 0)
            seen_ts_counts[pair_key] = count_idx + 1
            dedup_keys[idx] = f"sp_{pool_id}_{ts_ms}_{count_idx:04d}"

    normalized: list[dict] = []
    for idx, rec in enumerate(raw_records):
        pool_id, banner_name, ts_ms = parsed_meta[idx]
        endpoint, item_type = _infer_item_type_and_endpoint(rec, pool_id)
        rarity = _infer_rarity(rec)
        item_name = str(rec.get("item_name") or rec.get("name") or "Unknown").strip()
        item_id = str(rec.get("item_id") or rec.get("resourceId") or "").strip()

        clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}
        if rec.get("level") is not None and "_level" not in clean_rec:
            clean_rec["level"] = rec["level"]

        normalized.append({
            "game": "silver_palace",
            "account_key": str(rec.get("account_key") or rec.get("_role_id") or "default"),
            "source": str(rec.get("source") or "api"),
            "endpoint": endpoint,
            "pool_type": pool_id,
            "banner_id": pool_id,
            "banner_name": banner_name,
            "dedup_key": dedup_keys[idx],
            "ts_ms": ts_ms,
            "item_id": item_id,
            "item_name": item_name,
            "item_type": item_type,
            "rarity": rarity,
            "is_free": int(bool(rec.get("is_free", 0))),
            "kind": str(rec.get("kind") or "draw"),
            "raw_json": json.dumps(clean_rec, ensure_ascii=False),
        })

    return normalized
