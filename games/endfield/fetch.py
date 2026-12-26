"""
games/endfield/fetch.py
Fetches gacha pull history from the official Gryphline Endfield webview API.

Endpoints:
- /api/record/char   (requires pool_type: Special, Rerun, Standard, Beginner)
- /api/record/weapon (ignores pool_type, do NOT pass pool_id)

Pagination uses `seq_id` (cursor pointing to the oldest seqId seen so far).
Incremental refresh stops fetching when reaching previously stored seqIds.
"""
import logging
import time
from typing import Any, Callable, Optional

import httpx

from backend.redact import CredentialError, FetchError

logger = logging.getLogger(__name__)

BASE_HOST = "https://ef-webview.gryphline.com"
CHAR_PATH = "/api/record/char"
WEAPON_PATH = "/api/record/weapon"

CHAR_POOL_TYPES = [
    "E_CharacterGachaPoolType_Special",
    "E_CharacterGachaPoolType_Rerun",
    "E_CharacterGachaPoolType_Standard",
    "E_CharacterGachaPoolType_Beginner",
]

REQUEST_DELAY = 0.4  # seconds between calls to respect API rate limits


def fetch(
    credentials: dict,
    known_state: dict,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> list[dict]:
    """
    Fetch all new records from the Endfield webview API.

    :param credentials: {"token": "...", "params": {"server_id": "...", "lang": "..."}}
    :param known_state: {"char": max_seqId, "weapon": max_seqId} for incremental fetch
    :param progress_cb: callback to update human-readable status message
    :return: list of raw record dicts tagged with _endpoint and _pool_type
    """
    token = credentials.get("token")
    if not token or not str(token).strip():
        raise CredentialError(
            "Missing authentication token.",
            hint="Open the pull-history page in-game, then refresh.",
        )
    token = str(token).split("\x00")[0].strip()

    link_params = credentials.get("params", {})
    raw_server_id = link_params.get("server_id")
    server_id = str(raw_server_id).split("\x00")[0].strip() if raw_server_id else None
    if server_id and (len(server_id) > 64 or not server_id.isprintable()):
        logger.warning("Invalid server_id format in credentials: %r, ignoring", server_id[:20])
        server_id = None

    raw_lang = link_params.get("lang") or "en-us"
    lang = str(raw_lang).split("\x00")[0].strip()
    if not lang or len(lang) > 32 or not lang.isprintable():
        lang = "en-us"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
    }

    all_records: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()  # (endpoint, seqId)

    def _report(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)

    with httpx.Client(base_url=BASE_HOST, headers=headers, timeout=20.0) as client:
        # ── 1. Fetch Character Pools ─────────────────────────────────────
        max_char_seq = known_state.get("char")
        if max_char_seq is not None:
            try:
                max_char_seq = int(max_char_seq)
            except (ValueError, TypeError):
                max_char_seq = None

        for pool_type in CHAR_POOL_TYPES:
            pool_label = pool_type.replace("E_CharacterGachaPoolType_", "")
            _report(f"Fetching {pool_label} character history…")

            params: dict[str, Any] = {
                "token": token,
                "pool_type": pool_type,
                "lang": lang,
            }
            if server_id:
                params["server_id"] = server_id

            while True:
                try:
                    time.sleep(REQUEST_DELAY)
                    resp = client.get(CHAR_PATH, params=params)
                except httpx.InvalidURL as exc:
                    logger.error("Invalid URL while fetching character history: %s", exc)
                    raise FetchError(
                        "Invalid history URL or token format.",
                        hint="Open the pull-history page in-game, then refresh.",
                    ) from None
                except httpx.RequestError as exc:
                    logger.error("Network error fetching character history: %s", type(exc).__name__)
                    raise FetchError(
                        "Network error connecting to Endfield servers.",
                        hint="Check your internet connection and try again.",
                    ) from None

                if resp.status_code == 401 or resp.status_code == 403:
                    raise FetchError(
                        "The history token has expired.",
                        hint="Open the pull-history page in-game, then refresh.",
                    )

                if resp.status_code != 200:
                    raise FetchError(
                        f"Endfield server returned error status {resp.status_code}.",
                        hint="The service may be temporarily unavailable.",
                    )

                try:
                    data = resp.json()
                except Exception:
                    raise FetchError(
                        "Invalid JSON returned from Endfield servers.",
                    )

                code = data.get("code")
                if code not in (0, 200, None):
                    msg = data.get("msg") or data.get("message") or ""
                    logger.warning("API error code %s: %s", code, msg)
                    raise FetchError(
                        "The history token has expired or is invalid.",
                        hint="Open the pull-history page in-game, then refresh.",
                    )

                inner_data = data.get("data")
                if not isinstance(inner_data, dict):
                    break

                batch = inner_data.get("list") or []
                has_more = bool(inner_data.get("hasMore", False))

                if not batch:
                    break

                hit_existing = False
                batch_seq_ids = []

                for rec in batch:
                    rec_dict = dict(rec)
                    rec_dict["_endpoint"] = "char"
                    rec_dict["_pool_type"] = pool_type

                    seq_val = rec_dict.get("seqId")
                    key = ("char", str(seq_val))

                    if key not in seen_keys:
                        seen_keys.add(key)
                        all_records.append(rec_dict)

                    if seq_val is not None and str(seq_val).isdigit():
                        seq_int = int(seq_val)
                        batch_seq_ids.append(seq_int)
                        if max_char_seq is not None and seq_int <= max_char_seq:
                            hit_existing = True

                if hit_existing or not has_more or not batch_seq_ids:
                    break

                min_seq = min(batch_seq_ids)
                if min_seq <= 0:
                    break

                params["seq_id"] = min_seq

        # ── 2. Fetch Weapons ──────────────────────────────────────────────
        _report("Fetching Arsenal Issue (weapons) history…")
        max_weapon_seq = known_state.get("weapon")
        if max_weapon_seq is not None:
            try:
                max_weapon_seq = int(max_weapon_seq)
            except (ValueError, TypeError):
                max_weapon_seq = None

        weapon_params: dict[str, Any] = {
            "token": token,
            "lang": lang,
        }
        if server_id:
            weapon_params["server_id"] = server_id

        while True:
            try:
                time.sleep(REQUEST_DELAY)
                resp = client.get(WEAPON_PATH, params=weapon_params)
            except httpx.InvalidURL as exc:
                logger.error("Invalid URL while fetching weapon history: %s", exc)
                raise FetchError(
                    "Invalid history URL or token format.",
                    hint="Open the pull-history page in-game, then refresh.",
                ) from None
            except httpx.RequestError as exc:
                logger.error("Network error fetching weapon history: %s", type(exc).__name__)
                raise FetchError(
                    "Network error connecting to Endfield servers.",
                    hint="Check your internet connection and try again.",
                ) from None

            if resp.status_code == 401 or resp.status_code == 403:
                raise FetchError(
                    "The history token has expired.",
                    hint="Open the pull-history page in-game, then refresh.",
                )

            if resp.status_code != 200:
                raise FetchError(
                    f"Endfield server returned error status {resp.status_code}.",
                    hint="The service may be temporarily unavailable.",
                )

            try:
                data = resp.json()
            except Exception:
                raise FetchError(
                    "Invalid JSON returned from Endfield servers.",
                )

            code = data.get("code")
            if code not in (0, 200, None):
                msg = data.get("msg") or data.get("message") or ""
                logger.warning("API error code %s: %s", code, msg)
                raise FetchError(
                    "The history token has expired or is invalid.",
                    hint="Open the pull-history page in-game, then refresh.",
                )

            inner_data = data.get("data")
            if not isinstance(inner_data, dict):
                break

            batch = inner_data.get("list") or []
            has_more = bool(inner_data.get("hasMore", False))

            if not batch:
                break

            hit_existing = False
            batch_seq_ids = []

            for rec in batch:
                rec_dict = dict(rec)
                rec_dict["_endpoint"] = "weapon"
                rec_dict["_pool_type"] = rec_dict.get("poolType", "Arsenal")

                seq_val = rec_dict.get("seqId")
                key = ("weapon", str(seq_val))

                if key not in seen_keys:
                    seen_keys.add(key)
                    all_records.append(rec_dict)

                if seq_val is not None and str(seq_val).isdigit():
                    seq_int = int(seq_val)
                    batch_seq_ids.append(seq_int)
                    if max_weapon_seq is not None and seq_int <= max_weapon_seq:
                        hit_existing = True

            if hit_existing or not has_more or not batch_seq_ids:
                break

            min_seq = min(batch_seq_ids)
            if min_seq <= 0:
                break

            weapon_params["seq_id"] = min_seq

    _report(f"Fetched {len(all_records)} total pulls.")
    return all_records
