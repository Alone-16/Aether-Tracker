"""
games/silver_palace/fetch.py
Fetches Silver Palace Revelation Records by exchanging each `/gacha/redirect` URL
for its short-lived `window.GACHA_ACCESS_TOKEN` and paginating `/server/index.php/gacha/get_list`.
"""
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

from backend.redact import FetchError

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/html, text/plain, */*",
}

DEFAULT_LIST_PATH = "/server/index.php/gacha/get_list"

ERROR_MESSAGES = {
    "invalid_ticket": "Login ticket expired or was already used.",
    "gacha_login_expired": "Gacha login session expired.",
    "invalid_time": "Ticket timestamp expired.",
    "invalid_sign": "Invalid signature on gacha URL.",
    "invalid_params": "Missing or invalid gacha URL parameters.",
}


def _http_get_text(url: str, headers: Optional[dict[str, str]] = None, timeout: int = 15) -> tuple[str, str]:
    """Perform HTTP GET and return (final_url, body_text)."""
    req_headers = dict(HEADERS)
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        final_url = resp.geturl()
        body = resp.read().decode("utf-8", errors="ignore")
        return final_url, body


def exchange_redirect_for_token(
    redirect_url: str,
    http_get: Callable[..., tuple[str, str]] = _http_get_text,
) -> tuple[str, str, str]:
    """
    Follow `/gacha/redirect?...` to extract `(origin, list_path, access_token)`.
    Raises FetchError (without leaking secrets) if the ticket is invalid/expired.
    """
    parsed = urllib.parse.urlparse(redirect_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    try:
        final_url, html = http_get(redirect_url)
    except Exception as exc:
        raise FetchError(
            "Could not reach Silver Palace gacha server.",
            hint="Check your internet connection and verify the gacha URL is valid.",
        ) from exc

    final_params = urllib.parse.parse_qs(urllib.parse.urlparse(final_url).query)
    result_code = final_params.get("result", [""])[0]
    if result_code and result_code != "success":
        reason = ERROR_MESSAGES.get(result_code, f"Server returned '{result_code}'.")
        raise FetchError(
            f"Silver Palace session unavailable: {reason}",
            hint=(
                "Open Revelation Records in-game (click the banners you want to sync), "
                "close the game and launcher, and click Refresh right away."
            ),
        )

    tok_match = re.search(r'window\.GACHA_ACCESS_TOKEN\s*=\s*"([^"]*)"', html)
    token = tok_match.group(1) if tok_match else ""
    if not token:
        raise FetchError(
            "Silver Palace did not return an access token (ticket likely expired).",
            hint=(
                "Open Revelation Records in-game, close the game and launcher, "
                "and click Refresh immediately before the ticket expires."
            ),
        )

    list_match = re.search(r'window\.GACHA_LIST_URL\s*=\s*"([^"]*)"', html)
    list_path = list_match.group(1) if list_match else DEFAULT_LIST_PATH
    return origin, list_path, token


def fetch_pool_pages(
    origin: str,
    list_path: str,
    access_token: str,
    pool_id: str = "",
    role_id: str = "",
    world_id: str = "",
    http_get: Callable[..., tuple[str, str]] = _http_get_text,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """Paginate `/server/index.php/gacha/get_list` using `page` and `next_cursor`."""
    records: list[dict] = []
    page = 1
    cursor = ""
    total_pages = 1
    base_url = urllib.parse.urljoin(origin, list_path)

    while page <= total_pages:
        query = urllib.parse.urlencode({
            "page": str(page),
            "cursor": cursor,
            "t": str(int(time.time() * 1000)),
        })
        url = f"{base_url}?{query}"
        try:
            _, body = http_get(url, headers={"Authorization": f"Bearer {access_token}"})
            payload = json.loads(body)
        except Exception as exc:
            raise FetchError(
                f"Failed fetching page {page} from Silver Palace API.",
                hint="Try refreshing again after reopening Revelation Records in-game.",
            ) from exc

        if payload.get("code") != 0 or not isinstance(payload.get("data"), dict):
            desc = payload.get("desc") or payload.get("message") or "unknown_error"
            reason = ERROR_MESSAGES.get(desc, f"API error: {desc}")
            raise FetchError(
                f"Silver Palace API rejected the request: {reason}",
                hint="Open Revelation Records in-game again to obtain a fresh session.",
            )

        data = payload["data"]
        if page == 1:
            try:
                total_pages = max(1, int(data.get("total_page") or 1))
            except (TypeError, ValueError):
                total_pages = 1

        log_data = data.get("log_data") or []
        if not log_data:
            break

        for row in log_data:
            item = dict(row)
            if pool_id:
                item["_pool_id"] = pool_id
            if role_id:
                item["_role_id"] = role_id
            if world_id:
                item["_world_id"] = world_id
            records.append(item)

        next_cursor = data.get("next_cursor")
        if next_cursor is None or str(next_cursor) == "" or page >= total_pages:
            break
        cursor = str(next_cursor)
        page += 1
        sleep_fn(0.15)

    return records


def fetch(
    credentials: dict,
    known_state: dict[str, Any],
    progress_cb: Optional[Callable[[str], None]] = None,
    http_get: Callable[..., tuple[str, str]] = _http_get_text,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """
    Fetch Revelation records across captured Bearer tokens and/or redirect URLs in `credentials`.
    """
    token_entries: list[dict] = []
    if isinstance(credentials.get("tokens"), list):
        for entry in credentials["tokens"]:
            if isinstance(entry, dict) and entry.get("token"):
                token_entries.append(entry)

    urls: list[str] = []
    if isinstance(credentials.get("urls"), list):
        urls.extend(str(u).strip() for u in credentials["urls"] if str(u).strip())
    if credentials.get("url"):
        primary = str(credentials["url"]).strip()
        if primary and primary not in urls:
            urls.insert(0, primary)

    if not urls and not token_entries:
        raise FetchError(
            "No Silver Palace Revelation URLs or tokens provided.",
            hint="Use 'Live Capture (In-Game)' in Silver Palace while opening Revelation Records.",
        )

    all_records: list[dict] = []
    errors: list[FetchError] = []

    for idx, tok_entry in enumerate(token_entries, 1):
        pool_id = str(tok_entry.get("pool_id", ""))
        pool_desc = f"pool {pool_id}" if pool_id else f"token {idx}"
        if progress_cb:
            progress_cb(f"Fetching Revelation pages ({idx}/{len(token_entries)}, {pool_desc})…")
        try:
            pool_rows = fetch_pool_pages(
                origin=tok_entry.get("origin") or "https://pd-release-asia-gacha.silverpalacegame.com",
                list_path=tok_entry.get("list_path") or DEFAULT_LIST_PATH,
                access_token=str(tok_entry["token"]),
                pool_id=pool_id,
                role_id=str(tok_entry.get("role_id") or credentials.get("role_id", "")),
                world_id=str(tok_entry.get("world_id") or credentials.get("world_id", "")),
                http_get=http_get,
                sleep_fn=sleep_fn,
            )
            all_records.extend(pool_rows)
        except FetchError as exc:
            logger.warning("Silver Palace token %s failed: %s", pool_desc, exc)
            errors.append(exc)
        if idx < len(token_entries):
            sleep_fn(0.15)

    for idx, redirect_url in enumerate(urls, 1):
        parsed = urllib.parse.urlparse(redirect_url)
        params = urllib.parse.parse_qs(parsed.query)
        pool_id = params.get("pool_id", [""])[0]
        role_id = params.get("role_id", [credentials.get("role_id", "")])[0]
        world_id = params.get("world_id", [credentials.get("world_id", "")])[0]

        pool_desc = f"pool {pool_id}" if pool_id else f"link {idx}"
        if progress_cb:
            progress_cb(f"Exchanging session ({idx}/{len(urls)}, {pool_desc})…")

        try:
            origin, list_path, token = exchange_redirect_for_token(redirect_url, http_get=http_get)
            if progress_cb:
                progress_cb(f"Fetching Revelation pages ({idx}/{len(urls)}, {pool_desc})…")
            pool_rows = fetch_pool_pages(
                origin,
                list_path,
                token,
                pool_id=pool_id,
                role_id=role_id,
                world_id=world_id,
                http_get=http_get,
                sleep_fn=sleep_fn,
            )
            all_records.extend(pool_rows)
            logger.info("Silver Palace fetched %d records from %s", len(pool_rows), pool_desc)
        except FetchError as exc:
            logger.warning("Silver Palace pool %s failed: %s", pool_id or idx, exc)
            errors.append(exc)

        if idx < len(urls):
            sleep_fn(0.15)

    if not all_records and errors:
        raise errors[0]

    if progress_cb:
        progress_cb(f"Fetched {len(all_records)} Revelation record(s)")

    return all_records
