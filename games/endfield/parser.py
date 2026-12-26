"""
games/endfield/parser.py
Normalizes raw records from Endfield webview API / fixtures into canonical pulls schema.
"""
import json
from typing import Any, Optional


def _infer_endpoint(rec: dict) -> str:
    if "_endpoint" in rec:
        return rec["_endpoint"]
    if "weaponId" in rec or "weaponName" in rec or "weaponType" in rec:
        return "weapon"
    return "char"


def _infer_pool_type(rec: dict, endpoint: str) -> Optional[str]:
    if "_pool_type" in rec:
        return rec["_pool_type"]

    pool_id = str(rec.get("poolId") or "").lower()
    if endpoint == "char":
        if pool_id.startswith("special"):
            return "E_CharacterGachaPoolType_Special"
        if pool_id.startswith("rerun"):
            return "E_CharacterGachaPoolType_Rerun"
        if pool_id == "standard":
            return "E_CharacterGachaPoolType_Standard"
        if pool_id == "beginner":
            return "E_CharacterGachaPoolType_Beginner"
        return "E_CharacterGachaPoolType_Special"
    else:
        return rec.get("poolType") or "Arsenal"


def parse(raw_records: list[dict]) -> list[dict]:
    """
    Parse a list of raw records into the normalized schema expected by SQLite `pulls`.
    """
    normalized = []
    for rec in raw_records:
        endpoint = rec.get("endpoint") or _infer_endpoint(rec)
        pool_type = rec.get("pool_type") or _infer_pool_type(rec, endpoint)

        # Timestamps are epoch ms strings or ints
        raw_ts = rec.get("ts_ms") or rec.get("gachaTs") or 0
        try:
            ts_ms = int(raw_ts)
        except (ValueError, TypeError):
            ts_ms = 0

        # seqId or existing dedup_key is the primary sequential identifier
        seq_id = rec.get("seqId")
        if seq_id is not None:
            dedup_key = str(seq_id)
        elif rec.get("dedup_key"):
            dedup_key = str(rec["dedup_key"])
        else:
            dedup_key = f"ef_{pool_type}_{ts_ms}_{rec.get('charId') or rec.get('weaponId') or rec.get('name') or ''}"

        # Item IDs and names
        item_id = rec.get("charId") or rec.get("weaponId") or rec.get("item_id")
        item_name = rec.get("charName") or rec.get("weaponName") or rec.get("nameText") or rec.get("name") or rec.get("item_name")

        # Item type
        if rec.get("item_type"):
            item_type = rec["item_type"]
        elif rec.get("charId") or endpoint == "char":
            item_type = "character"
        elif rec.get("weaponId") or endpoint == "weapon":
            item_type = "weapon"
        else:
            item_type = "other"

        # Rarity
        rarity_raw = rec.get("rarity")
        rarity: Optional[int] = None
        if rarity_raw is not None:
            try:
                rarity = int(rarity_raw)
            except (ValueError, TypeError):
                rarity = None

        is_free = 1 if rec.get("isFree") or rec.get("is_free") else 0
        kind = rec.get("kind") or "draw"

        # Clean copy for raw_json without internal tags
        clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}

        pull = {
            "game": "endfield",
            "account_key": "default",
            "source": rec.get("source", "api"),
            "endpoint": endpoint,
            "pool_type": pool_type,
            "banner_id": rec.get("banner_id") or rec.get("poolId"),
            "banner_name": rec.get("banner_name") or rec.get("poolName"),
            "dedup_key": dedup_key,
            "ts_ms": ts_ms,
            "item_id": item_id,
            "item_name": item_name,
            "item_type": item_type,
            "rarity": rarity,
            "is_free": is_free,
            "kind": kind,
            "raw_json": json.dumps(clean_rec, ensure_ascii=False) if isinstance(clean_rec, dict) else str(clean_rec),
        }
        normalized.append(pull)

    return normalized
