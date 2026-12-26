"""
games/wuwa/fetch.py
Fetches convene (gacha) pull history from official Kuro Games GM server API.
Iterates through all known banner pool types (1 to 14) and tags each record with its pool type.
"""
import json
import logging
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# Kuro GM Server Endpoints
OVERSEA_API = "https://gmserver-api.aki-game2.net/gacha/record/query"
CN_API = "https://gmserver-api.aki-game2.com/gacha/record/query"

# Banner pools to check in Wuthering Waves:
# 1: Featured Resonator
# 2: Featured Weapon
# 3: Standard Resonator
# 4: Standard Weapon
# 5: Starter / Novice (Utterance of Marvels)
# 6, 7: Beginner's Choice
# 8, 10, 13: Rerun / Dual Resonator Events
# 11, 14: Rerun / Dual Weapon Events
ACTIVE_POOLS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]

HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}


def _get_api_url(credentials: dict) -> str:
    svr_area = str(credentials.get("svr_area", "")).lower()
    url = str(credentials.get("url", "")).lower()
    if svr_area == "cn" or ".aki-game.com" in url or "gmserver-api.aki-game2.com" in url:
        return CN_API
    return OVERSEA_API


def fetch(
    credentials: dict,
    known_state: dict[str, Any],
    progress_cb: Optional[Callable[[str], None]] = None,
) -> list[dict]:
    """
    Fetch all convene records across all pools for the authenticated player.
    """
    player_id = credentials.get("player_id")
    record_id = credentials.get("record_id")
    server_id = credentials.get("svr_id")
    lang = credentials.get("lang", "en")

    if not player_id or not record_id or not server_id:
        raise ValueError("Missing required credentials (player_id, record_id, or svr_id)")

    api_url = _get_api_url(credentials)
    all_records: list[dict] = []

    for pool in ACTIVE_POOLS:
        if progress_cb:
            progress_cb(f"Querying convene pool {pool} of {len(ACTIVE_POOLS)}…")

        payload = {
            "playerId": player_id,
            "recordId": record_id,
            "serverId": server_id,
            "cardPoolType": pool,
            "languageCode": lang,
        }

        req = urllib.request.Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=HEADERS,
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            logger.warning("Failed querying pool %d: %s", pool, exc)
            continue

        if data.get("code") != 0:
            logger.debug("Pool %d returned code %s: %s", pool, data.get("code"), data.get("message"))
            continue

        records = data.get("data", [])
        if records:
            logger.info("Fetched %d records from pool %d", len(records), pool)
            for r in records:
                # Attach pool ID tag for reliable grouping in parser
                r["_pool_id"] = pool
                all_records.append(r)

        # Gentle throttle between pool requests
        time.sleep(0.15)

    if progress_cb:
        progress_cb(f"Fetched {len(all_records)} total records across all banners")

    return all_records
