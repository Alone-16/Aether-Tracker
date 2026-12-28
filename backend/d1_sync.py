"""
backend/d1_sync.py
Cloudflare D1 integration for Aether Tracker (Sync Protocol v2).
Connects local gacha database (data/gacha.db) with Cloudflare D1 database (aether_tracker_db).
"""
import hashlib
import io
import json
import logging
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from backend.config import DB_PATH, ROOT_DIR
from backend.db import get_sync_state, set_sync_state

logger = logging.getLogger(__name__)

ENV_PATH = ROOT_DIR / ".env"

_ENV_KEYS = (
    "CF_ACCOUNT_ID",
    "CF_D1_DATABASE_ID",
    "CF_API_TOKEN",
    "CF_D1_DATABASE_NAME",
    "CF_WORKER_URL",
    "CF_SYNC_TOKEN",
    "DEPLOYED_WEB_URL",
    "CF_REDACT_ACCOUNT_KEY",
)


def _read_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_PATH.is_file():
        try:
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in _ENV_KEYS:
                    values[k] = v
        except Exception as e:
            logger.warning("Could not read .env: %s", e)
    return values


def get_d1_config() -> dict[str, str]:
    """Load Cloudflare D1 credentials & sync settings from environment or .env file."""
    file_vals = _read_env_file()

    def _get(env_name: str, default: str = "") -> str:
        return os.environ.get(env_name, "") or file_vals.get(env_name, default)

    return {
        "account_id": _get("CF_ACCOUNT_ID"),
        "database_id": _get("CF_D1_DATABASE_ID"),
        "api_token": _get("CF_API_TOKEN"),
        "database_name": _get("CF_D1_DATABASE_NAME", "aether_tracker_db"),
        "worker_url": _get("CF_WORKER_URL"),
        "sync_token": _get("CF_SYNC_TOKEN"),
        "deployed_web_url": _get("DEPLOYED_WEB_URL") or _get("CF_WORKER_URL"),
        "redact_account_key": _get("CF_REDACT_ACCOUNT_KEY", "false").lower(),
    }


def save_d1_config(
    account_id: str,
    database_id: str,
    api_token: str,
    worker_url: str = "",
    database_name: str = "aether_tracker_db",
    sync_token: str = "",
    deployed_web_url: str = "",
) -> None:
    """Save or update Cloudflare D1 configuration in .env without losing other keys."""
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.is_file() else []

    updates = {
        "CF_ACCOUNT_ID": account_id,
        "CF_D1_DATABASE_ID": database_id,
        "CF_API_TOKEN": api_token,
        "CF_D1_DATABASE_NAME": database_name,
    }
    if worker_url:
        updates["CF_WORKER_URL"] = worker_url
    if sync_token:
        updates["CF_SYNC_TOKEN"] = sync_token
    if deployed_web_url:
        updates["DEPLOYED_WEB_URL"] = deployed_web_url

    updated_keys: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        matched = False
        for k, v in updates.items():
            if stripped.startswith(f"{k}="):
                new_lines.append(f"{k}={v}")
                updated_keys.add(k)
                matched = True
                break
        if not matched:
            new_lines.append(line)

    for k, v in updates.items():
        if k not in updated_keys:
            new_lines.append(f"{k}={v}")

    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _hash_account_key(account_key: str) -> str:
    if not account_key or account_key == "default":
        return account_key or "default"
    digest = hashlib.sha256(f"aether:{account_key}".encode("utf-8")).hexdigest()[:10]
    return f"acct_{digest}"


def sanitize_pull_for_cloud(
    row: dict[str, Any],
    *,
    include_raw_json: bool = False,
    redact_account_key: bool = False,
) -> dict[str, Any]:
    acct = str(row.get("account_key") or "default")
    if redact_account_key and acct != "default":
        acct = _hash_account_key(acct)

    return {
        "game": row.get("game") or "",
        "account_key": acct,
        "source": row.get("source") or "api",
        "endpoint": row.get("endpoint") or "char",
        "pool_type": row.get("pool_type") or "",
        "banner_id": row.get("banner_id") or "",
        "banner_name": row.get("banner_name") or "",
        "dedup_key": row.get("dedup_key") or "",
        "ts_ms": int(row.get("ts_ms") or 0),
        "item_id": row.get("item_id") or "",
        "item_name": row.get("item_name") or "",
        "item_type": row.get("item_type") or "other",
        "rarity": int(row["rarity"]) if row.get("rarity") is not None else 3,
        "is_free": 1 if row.get("is_free") else 0,
        "kind": row.get("kind") or "draw",
        "raw_json": (row.get("raw_json") or "{}") if include_raw_json else None,
        "updated_at": int(row.get("updated_at") or int(time.time() * 1000)),
        "is_deleted": 1 if row.get("is_deleted") else 0,
        "sync_version": int(row.get("sync_version") or 1),
        "quantity": int(row.get("quantity") or 1),
        "is_gift": 1 if row.get("is_gift") else 0,
        "roll_result": row.get("roll_result"),
        "pity_group_id": row.get("pity_group_id"),
        "pity_before": row.get("pity_before"),
        "pity_after": row.get("pity_after"),
        "pity": row.get("pity"),
        "pull_no": row.get("pull_no"),
        "is_top_rarity": (1 if row.get("is_top_rarity") else 0) if row.get("is_top_rarity") is not None else None,
        "guarantee_state_before": row.get("guarantee_state_before"),
        "outcome": row.get("outcome"),
    }


def _worker_headers(config: dict[str, str], *, idempotency_key: Optional[str] = None, json_body: bool = True) -> dict[str, str]:
    headers = {"User-Agent": "AetherTracker/2.0"}
    if json_body:
        headers["Content-Type"] = "application/json"
    token = config.get("sync_token", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _http_json_with_retry(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[bytes] = None,
    headers: Optional[dict[str, str]] = None,
    timeout: int = 25,
    max_attempts: int = 3,
) -> tuple[int, dict[str, Any]]:
    last_err: Optional[Exception] = None
    for attempt in range(max_attempts):
        req = urllib.request.Request(url, data=payload, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            body_text = e.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body_text) if body_text else {}
            except Exception:
                parsed = {"error": body_text[:300]}
            if e.code in (429, 500, 502, 503, 504) and attempt < max_attempts - 1:
                time.sleep(0.6 * (2 ** attempt))
                continue
            return e.code, parsed
        except Exception as e:
            last_err = e
            if attempt < max_attempts - 1:
                time.sleep(0.6 * (2 ** attempt))
                continue
            raise
    raise RuntimeError(str(last_err or "HTTP request failed"))


def _escape_sql_str(val: Any) -> str:
    if val is None:
        return "NULL"
    return "'" + str(val).replace("'", "''") + "'"


def generate_d1_sql_export(conn: sqlite3.Connection, game_id: Optional[str] = None) -> tuple[str, str]:
    query = "SELECT * FROM pulls"
    params: list[Any] = []
    if game_id:
        query += " WHERE game = ?"
        params.append(game_id)
    query += " ORDER BY ts_ms ASC, dedup_key ASC;"

    rows = conn.execute(query, params).fetchall()

    buf = io.StringIO()
    buf.write("-- Cloudflare D1 export for aether_tracker_db\n")
    buf.write("-- Run via: npx wrangler d1 execute aether_tracker_db --remote --file=./export.sql\n\n")

    for r in rows:
        stmt = (
            f"INSERT OR IGNORE INTO pulls ("
            f"game, account_key, source, endpoint, pool_type, banner_id, banner_name, "
            f"dedup_key, ts_ms, item_id, item_name, item_type, rarity, is_free, kind, raw_json) "
            f"VALUES ({_escape_sql_str(r['game'])}, {_escape_sql_str(r['account_key'])}, "
            f"{_escape_sql_str(r['source'])}, {_escape_sql_str(r['endpoint'])}, "
            f"{_escape_sql_str(r['pool_type'])}, {_escape_sql_str(r['banner_id'])}, "
            f"{_escape_sql_str(r['banner_name'])}, {_escape_sql_str(r['dedup_key'])}, "
            f"{r['ts_ms'] or 0}, {_escape_sql_str(r['item_id'])}, "
            f"{_escape_sql_str(r['item_name'])}, {_escape_sql_str(r['item_type'])}, "
            f"{r['rarity'] if r['rarity'] is not None else 3}, {1 if r['is_free'] else 0}, "
            f"{_escape_sql_str(r['kind'])}, {_escape_sql_str(r['raw_json'])});\n"
        )
        buf.write(stmt)

    filename = f"aether_tracker_d1_export_{game_id or 'all'}.sql"
    return buf.getvalue(), filename


def _build_annotated_pulls_and_models(
    conn: sqlite3.Connection,
    game_id: Optional[str] = None,
    *,
    redact_account_key: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from backend.db import get_last_refresh
    from backend.plugin_loader import all_plugins, load_plugins
    from backend.stats import get_game_history, get_game_stats

    plugins = all_plugins()
    if not plugins:
        load_plugins()
        plugins = all_plugins()

    target_games = [game_id] if (game_id and game_id in plugins) else [
        gid for gid, p in plugins.items() if p.enabled
    ]

    now_iso = datetime.now(timezone.utc).isoformat()
    all_annotated_pulls: list[dict[str, Any]] = []
    read_models: list[dict[str, Any]] = []

    meta_lookup: dict[tuple[str, str, str, str], tuple[int, int]] = {}
    cols = {r[1] for r in conn.execute("PRAGMA table_info(pulls)").fetchall()}
    has_sync_cols = "updated_at" in cols and "sync_version" in cols
    if has_sync_cols:
        for mr in conn.execute("SELECT game, account_key, endpoint, dedup_key, updated_at, sync_version FROM pulls").fetchall():
            meta_lookup[(mr[0], mr[1], mr[2], mr[3])] = (int(mr[4] or 0), int(mr[5] or 1))

    dashboard_games = []
    games_list_out = []
    total_pulls_all = 0
    total_top_all = 0
    total_second_all = 0
    all_won_5050 = 0
    all_lost_5050 = 0
    all_top_pities: list[float] = []
    all_recent_drops: list[dict[str, Any]] = []
    closest_groups: list[dict[str, Any]] = []
    currencies: list[dict[str, Any]] = []

    for gid, plugin in plugins.items():
        if not plugin.enabled:
            continue
        stats = get_game_stats(conn, gid)
        luck = stats.get("luck_rating", {})
        meta = plugin.meta
        last = get_last_refresh(conn, gid)
        top_rarity = meta.get("top_rarity", 5)

        groups_out = []
        for g_cfg in meta.get("pity_groups", []):
            g_id = g_cfg["id"]
            match_rule = g_cfg.get("match", {})
            conds = ["game = ?"]
            qparams: list[Any] = [gid]
            for col, val in match_rule.items():
                if isinstance(val, list):
                    conds.append(f"{col} IN ({','.join('?' for _ in val)})")
                    qparams.extend(val)
                else:
                    conds.append(f"{col} = ?")
                    qparams.append(val)
            b_rows = conn.execute(
                f"SELECT DISTINCT banner_id, banner_name FROM pulls WHERE {' AND '.join(conds)} AND banner_id IS NOT NULL ORDER BY ts_ms ASC",
                qparams,
            ).fetchall()
            groups_out.append({
                "id": g_id,
                "label": g_cfg.get("label", g_id),
                "scope": g_cfg.get("scope", "shared"),
                "verified": g_cfg.get("verified", True),
                "hard_pity": g_cfg.get("hard_pity"),
                "banners": [{"id": br["banner_id"], "name": br["banner_name"]} for br in b_rows],
            })

        if gid in target_games or not game_id:
            stats_payload = json.dumps(stats, separators=(",", ":"))
            read_models.append({
                "key": f"stats:{gid}",
                "game": gid,
                "payload_json": stats_payload,
                "source_hash": hashlib.sha256(stats_payload.encode("utf-8")).hexdigest()[:16],
                "updated_at": now_iso,
            })
            groups_payload = json.dumps({"game_id": gid, "groups": groups_out}, separators=(",", ":"))
            read_models.append({
                "key": f"groups:{gid}",
                "game": gid,
                "payload_json": groups_payload,
                "source_hash": hashlib.sha256(groups_payload.encode("utf-8")).hexdigest()[:16],
                "updated_at": now_iso,
            })

            hist = get_game_history(conn, gid, limit=100000, offset=0)
            for p in hist.get("pulls", []):
                orig_acct = p.get("account_key") or "default"
                upd_ms, s_ver = meta_lookup.get((gid, orig_acct, p["endpoint"], p["dedup_key"]), (int(time.time() * 1000), 1))
                p_copy = dict(p)
                p_copy["updated_at"] = upd_ms
                p_copy["sync_version"] = s_ver
                all_annotated_pulls.append(
                    sanitize_pull_for_cloud(
                        p_copy,
                        include_raw_json=False,
                        redact_account_key=redact_account_key,
                    )
                )

        t_pulls = luck.get("total_pulls", 0)
        t_top = luck.get("top_pulls_count", 0)
        t_second = luck.get("second_pulls_count", 0)
        cur_name = luck.get("currency_name", meta.get("currency_name", "Pulls"))
        cur_amount = luck.get("total_currency_equiv", 0)

        total_pulls_all += t_pulls
        total_top_all += t_top
        total_second_all += t_second
        currencies.append({"game_id": gid, "game_name": plugin.name, "currency_name": cur_name, "amount": cur_amount})

        game_groups_summary = []
        for g in stats.get("groups", []):
            hp = g.get("hard_pity") or 80
            cp = g.get("current_pity", 0)
            tp = g.get("total_pulls", 0)
            pct = round((cp / hp) * 100, 1) if hp > 0 else 0
            all_won_5050 += g.get("fifty_fifty_won", 0) or 0
            all_lost_5050 += g.get("fifty_fifty_lost", 0) or 0
            ginfo = {
                "id": g.get("group_id") or g.get("id"),
                "label": g.get("group_label") or g.get("label"),
                "current_pity": cp,
                "hard_pity": hp,
                "soft_pity_start": g.get("soft_pity_start"),
                "total_pulls": tp,
                "top_rarity_count": g.get("top_rarity_count", 0),
                "guaranteed_next": g.get("guaranteed_next", False),
                "pity_percentage": pct,
                "pulls_left": max(0, hp - cp),
            }
            game_groups_summary.append(ginfo)
            if tp > 0 or cp > 0:
                closest_groups.append({
                    "game_id": gid,
                    "game_name": plugin.name,
                    "group_id": ginfo["id"],
                    "group_label": ginfo["label"],
                    "current_pity": cp,
                    "hard_pity": hp,
                    "soft_pity_start": g.get("soft_pity_start"),
                    "pity_percentage": pct,
                    "pulls_left": max(0, hp - cp),
                    "guaranteed_next": g.get("guaranteed_next", False),
                    "total_pulls": tp,
                })

        game_top_drops = []
        for d in stats.get("recent_drops", []):
            if d.get("is_top"):
                game_top_drops.append(d)
                all_recent_drops.append({**d, "game_id": gid, "game_name": plugin.name})
                if isinstance(d.get("pity"), (int, float)):
                    all_top_pities.append(d["pity"])

        grp0_pity = game_groups_summary[0]["current_pity"] if game_groups_summary else None
        games_list_out.append({
            "id": gid,
            "name": plugin.name,
            "enabled": plugin.enabled,
            "last_refreshed": last["finished_ts"] if last else None,
            "last_refresh_status": last["status"] if last else None,
            "total_pulls": t_pulls,
            "top_rarity_count": t_top,
            "current_pity": grp0_pity,
            "is_running": False,
            "game_running": False,
            "running_processes": [],
        })
        dashboard_games.append({
            "id": gid,
            "name": plugin.name,
            "enabled": plugin.enabled,
            "top_rarity": top_rarity,
            "currency_name": cur_name,
            "currency_equiv": cur_amount,
            "total_pulls": t_pulls,
            "top_rarity_count": t_top,
            "second_rarity_count": t_second,
            "avg_pity": luck.get("avg_featured_pity", 0.0),
            "fifty_fifty_won_pct": luck.get("fifty_fifty_won_pct"),
            "groups": game_groups_summary,
            "recent_top_drops": game_top_drops[:6],
            "item_breakdown": stats.get("item_breakdown", {}),
            "arsenal_tickets": stats.get("arsenal_tickets"),
            "last_refreshed": last["finished_ts"] if last else None,
            "last_refresh_status": last["status"] if last else None,
            "is_running": False,
            "game_running": False,
            "running_processes": [],
        })

    all_recent_drops.sort(key=lambda x: x.get("ts_ms") or 0, reverse=True)
    closest_groups.sort(key=lambda x: x["pity_percentage"], reverse=True)
    decided = all_won_5050 + all_lost_5050
    dashboard_obj = {
        "summary": {
            "total_pulls": total_pulls_all,
            "total_top_pulls": total_top_all,
            "total_second_pulls": total_second_all,
            "overall_top_rate_pct": round((total_top_all / total_pulls_all) * 100, 2) if total_pulls_all > 0 else 0.0,
            "overall_avg_pity": round(sum(all_top_pities) / len(all_top_pities), 1) if all_top_pities else 0.0,
            "overall_fifty_fifty_pct": round((all_won_5050 / decided) * 100, 1) if decided > 0 else None,
            "fifty_fifty_won": all_won_5050,
            "fifty_fifty_lost": all_lost_5050,
            "currencies": currencies,
            "tracked_games_count": len(dashboard_games),
        },
        "games": dashboard_games,
        "closest_pity_groups": closest_groups[:8],
        "recent_drops_feed": all_recent_drops[:15],
    }

    dash_json = json.dumps(dashboard_obj, separators=(",", ":"))
    games_json = json.dumps(games_list_out, separators=(",", ":"))
    read_models.append({
        "key": "dashboard",
        "game": None,
        "payload_json": dash_json,
        "source_hash": hashlib.sha256(dash_json.encode("utf-8")).hexdigest()[:16],
        "updated_at": now_iso,
    })
    read_models.append({
        "key": "games",
        "game": None,
        "payload_json": games_json,
        "source_hash": hashlib.sha256(games_json.encode("utf-8")).hexdigest()[:16],
        "updated_at": now_iso,
    })

    return all_annotated_pulls, read_models


def get_local_sync_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    config = get_d1_config()
    last_push_cursor = int(get_sync_state(conn, "last_push_cursor", "0") or 0)
    last_synced_at = get_sync_state(conn, "last_synced_at", "") or None
    last_sync_status = get_sync_state(conn, "last_sync_status", "idle")
    last_sync_error = get_sync_state(conn, "last_sync_error", "") or None

    pending_pulls = 0
    pending_tombstones = 0
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(pulls)").fetchall()}
        if "updated_at" in cols:
            pending_pulls = conn.execute(
                "SELECT COUNT(*) FROM pulls WHERE updated_at > ?", (last_push_cursor,)
            ).fetchone()[0]
        else:
            pending_pulls = conn.execute("SELECT COUNT(*) FROM pulls").fetchone()[0]
    except sqlite3.OperationalError:
        pass
    try:
        pending_tombstones = conn.execute(
            "SELECT COUNT(*) FROM sync_tombstones WHERE synced = 0"
        ).fetchone()[0]
    except sqlite3.OperationalError:
        pass

    return {
        "last_synced_at": last_synced_at,
        "last_sync_status": last_sync_status,
        "last_sync_error": last_sync_error,
        "pending_pulls": pending_pulls,
        "pending_deletes": pending_tombstones,
        "pending_total": pending_pulls + pending_tombstones,
        "deployed_web_url": config.get("deployed_web_url", ""),
        "has_sync_token": bool(config.get("sync_token")),
        "redact_account_key": config.get("redact_account_key") in ("1", "true", "yes"),
    }


def preview_d1_sync(conn: sqlite3.Connection, game_id: Optional[str] = None, full: bool = False) -> dict[str, Any]:
    last_push_cursor = 0 if full else int(get_sync_state(conn, "last_push_cursor", "0") or 0)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(pulls)").fetchall()}

    if "updated_at" in cols:
        sql = "SELECT game, COUNT(*) as cnt FROM pulls WHERE updated_at > ?"
        params: list[Any] = [last_push_cursor]
    else:
        sql = "SELECT game, COUNT(*) as cnt FROM pulls WHERE 1=1"
        params = []
    if game_id:
        sql += " AND game = ?"
        params.append(game_id)
    sql += " GROUP BY game"

    breakdown: dict[str, int] = {}
    to_upsert = 0
    for r in conn.execute(sql, params).fetchall():
        breakdown[r["game"]] = int(r["cnt"])
        to_upsert += int(r["cnt"])

    to_delete = 0
    try:
        tsql = "SELECT COUNT(*) FROM sync_tombstones WHERE synced = 0"
        tparams: list[Any] = []
        if game_id:
            tsql += " AND game = ?"
            tparams.append(game_id)
        to_delete = int(conn.execute(tsql, tparams).fetchone()[0])
    except sqlite3.OperationalError:
        pass

    total_local = int(
        conn.execute(
            "SELECT COUNT(*) FROM pulls" + (" WHERE game = ?" if game_id else ""),
            ([game_id] if game_id else []),
        ).fetchone()[0]
    )

    est_bytes = (to_upsert * 330) + (to_delete * 140) + 190_000

    return {
        "mode": "full" if full else "delta",
        "game": game_id or "all",
        "to_upsert": to_upsert,
        "to_delete": to_delete,
        "total_local_pulls": total_local,
        "games_breakdown": breakdown,
        "bytes_estimate": est_bytes,
        "last_synced_at": get_sync_state(conn, "last_synced_at", "") or None,
    }


def test_d1_connection() -> dict[str, Any]:
    config = get_d1_config()

    if config["worker_url"]:
        try:
            status, data = _http_json_with_retry(
                f"{config['worker_url'].rstrip('/')}/api/health",
                headers={"User-Agent": "AetherTracker/2.0"},
                timeout=8,
                max_attempts=1,
            )
            if status == 200:
                return {
                    "connected": True,
                    "configured": True,
                    "database_name": config["database_name"],
                    "mode": "worker",
                    "service": data.get("service", "worker"),
                    "auth_configured": bool(config.get("sync_token")),
                }
            return {
                "connected": False,
                "configured": True,
                "mode": "worker",
                "error": f"Worker returned HTTP {status}",
            }
        except Exception as e:
            logger.debug("Worker health check failed: %s", e)

    account_id = config["account_id"]
    database_id = config["database_id"]
    api_token = config["api_token"]

    if not account_id or not database_id or not api_token:
        return {
            "connected": False,
            "configured": bool(config["worker_url"]),
            "error": "Cloudflare D1 credentials missing. Set CF_WORKER_URL + CF_SYNC_TOKEN (or CF_ACCOUNT_ID, CF_D1_DATABASE_ID, and CF_API_TOKEN) in .env.",
        }

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
    payload = json.dumps({"sql": "SELECT 1 as ok;"}).encode("utf-8")
    try:
        status, data = _http_json_with_retry(
            url,
            method="POST",
            payload=payload,
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
                "User-Agent": "AetherTracker/2.0",
            },
            timeout=10,
            max_attempts=1,
        )
        if status == 200 and data.get("success"):
            return {
                "connected": True,
                "configured": True,
                "database_name": config["database_name"],
                "mode": "rest_api",
            }
        err = (data.get("errors") or [{"message": f"HTTP {status}"}])[0].get("message", "Unknown error")
        return {"connected": False, "configured": True, "error": err}
    except Exception as e:
        return {"connected": False, "configured": True, "error": str(e)}


def push_to_d1(
    conn: sqlite3.Connection,
    game_id: Optional[str] = None,
    *,
    full: bool = False,
) -> dict[str, Any]:
    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    account_id = config.get("account_id", "").strip()
    database_id = config.get("database_id", "").strip()
    api_token = config.get("api_token", "").strip()
    redact_uid = config.get("redact_account_key") in ("1", "true", "yes")

    if not worker_url and (not account_id or not database_id or not api_token):
        return {
            "success": False,
            "error": "Cloudflare D1 not configured. Set CF_WORKER_URL + CF_SYNC_TOKEN (or REST API keys) in .env.",
        }

    now_ms = int(time.time() * 1000)
    now_iso = datetime.now(timezone.utc).isoformat()
    last_push_cursor = 0 if full else int(get_sync_state(conn, "last_push_cursor", "0") or 0)

    tombstones: list[dict[str, Any]] = []
    try:
        tsql = "SELECT game, account_key, endpoint, dedup_key, sync_version, deleted_at FROM sync_tombstones WHERE synced = 0"
        tparams: list[Any] = []
        if game_id:
            tsql += " AND game = ?"
            tparams.append(game_id)
        for tr in conn.execute(tsql, tparams).fetchall():
            acct = tr["account_key"] or "default"
            if redact_uid and acct != "default":
                acct = _hash_account_key(acct)
            tombstones.append({
                "game": tr["game"],
                "account_key": acct,
                "endpoint": tr["endpoint"],
                "dedup_key": tr["dedup_key"],
                "sync_version": int(tr["sync_version"] or 1),
                "updated_at": int(tr["deleted_at"] or now_ms),
                "is_deleted": 1,
                "ts_ms": 0,
            })
    except sqlite3.OperationalError:
        pass

    annotated_pulls, read_models = _build_annotated_pulls_and_models(
        conn,
        game_id=game_id,
        redact_account_key=redact_uid,
    )

    pulls_to_send = annotated_pulls if (full or last_push_cursor == 0) else [
        p for p in annotated_pulls if int(p.get("updated_at") or 0) > last_push_cursor
    ]

    if worker_url:
        base = worker_url.rstrip("/")
        BATCH_SIZE = 100
        records_to_push = pulls_to_send + tombstones
        total_pushed = 0

        for i in range(0, len(records_to_push), BATCH_SIZE):
            batch = records_to_push[i : i + BATCH_SIZE]
            idem_key = f"pulls-{now_ms}-{i}-{uuid.uuid4().hex[:8]}"
            payload = json.dumps({"pulls": batch}, separators=(",", ":")).encode("utf-8")
            try:
                status, data = _http_json_with_retry(
                    f"{base}/api/sync/pulls",
                    method="POST",
                    payload=payload,
                    headers=_worker_headers(config, idempotency_key=idem_key),
                    timeout=30,
                )
            except Exception as e:
                set_sync_state(conn, "last_sync_status", "error")
                set_sync_state(conn, "last_sync_error", str(e)[:240])
                return {"success": False, "error": f"Failed pushing to Worker: {e}"}

            if status == 401 or status == 403:
                msg = "Worker rejected sync token (HTTP 401/403). Check CF_SYNC_TOKEN matches Worker secret SYNC_API_TOKEN."
                set_sync_state(conn, "last_sync_status", "auth_required")
                set_sync_state(conn, "last_sync_error", msg)
                return {"success": False, "error": msg, "auth_required": True}
            if status >= 400 or not data.get("success", False):
                msg = data.get("error") or f"Worker returned HTTP {status}"
                set_sync_state(conn, "last_sync_status", "error")
                set_sync_state(conn, "last_sync_error", str(msg)[:240])
                return {"success": False, "error": msg}

            total_pushed += len(batch)

        rm_payload = json.dumps(
            {
                "models": read_models,
                "sync_state": {
                    "last_synced_at": now_iso,
                    "schema_version": "2",
                    "total_pulls": str(len(annotated_pulls)),
                },
            },
            separators=(",", ":"),
        ).encode("utf-8")
        try:
            rm_status, rm_data = _http_json_with_retry(
                f"{base}/api/sync/read_models",
                method="POST",
                payload=rm_payload,
                headers=_worker_headers(config, idempotency_key=f"rm-{now_ms}-{uuid.uuid4().hex[:8]}"),
                timeout=30,
            )
            if rm_status == 401 or rm_status == 403:
                msg = "Worker rejected sync token on read_models push. Check CF_SYNC_TOKEN."
                set_sync_state(conn, "last_sync_status", "auth_required")
                set_sync_state(conn, "last_sync_error", msg)
                return {"success": False, "error": msg, "auth_required": True}
            if rm_status >= 400 or not rm_data.get("success", False):
                msg = rm_data.get("error") or f"Worker read_models push failed (HTTP {rm_status})"
                set_sync_state(conn, "last_sync_status", "error")
                set_sync_state(conn, "last_sync_error", str(msg)[:240])
                return {"success": False, "error": msg}
        except Exception as e:
            set_sync_state(conn, "last_sync_status", "error")
            set_sync_state(conn, "last_sync_error", str(e)[:240])
            return {"success": False, "error": f"Failed pushing read models to Worker: {e}"}

        if tombstones:
            if game_id:
                conn.execute("UPDATE sync_tombstones SET synced = 1 WHERE synced = 0 AND game = ?", (game_id,))
            else:
                conn.execute("UPDATE sync_tombstones SET synced = 1 WHERE synced = 0")
            conn.commit()

        set_sync_state(conn, "last_push_cursor", str(now_ms))
        set_sync_state(conn, "last_synced_at", now_iso)
        set_sync_state(conn, "last_sync_status", "synced")
        set_sync_state(conn, "last_sync_error", "")

        return {
            "success": True,
            "pushed_count": len(pulls_to_send),
            "deleted_count": len(tombstones),
            "read_models_count": len(read_models),
            "total_processed": total_pushed,
            "last_synced_at": now_iso,
            "database": config["database_name"],
            "mode": "worker",
            "message": f"Synced {len(pulls_to_send)} pull(s), {len(tombstones)} delete(s), and {len(read_models)} read model(s) to Cloudflare D1.",
        }

    BATCH_SIZE = 25
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
    total_pushed = 0
    for i in range(0, len(pulls_to_send), BATCH_SIZE):
        batch = pulls_to_send[i : i + BATCH_SIZE]
        statements = [
            {
                "sql": (
                    "INSERT INTO pulls ("
                    "game, account_key, source, endpoint, pool_type, banner_id, banner_name, "
                    "dedup_key, ts_ms, item_id, item_name, item_type, rarity, is_free, kind, raw_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(game, account_key, endpoint, dedup_key) DO NOTHING;"
                ),
                "params": [
                    r["game"], r["account_key"], r["source"], r["endpoint"],
                    r["pool_type"], r["banner_id"], r["banner_name"], r["dedup_key"],
                    r["ts_ms"], r["item_id"], r["item_name"], r["item_type"],
                    r["rarity"], r["is_free"], r["kind"], r["raw_json"] or "{}",
                ],
            }
            for r in batch
        ]
        try:
            status, data = _http_json_with_retry(
                url,
                method="POST",
                payload=json.dumps(statements).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_token}",
                    "Content-Type": "application/json",
                    "User-Agent": "AetherTracker/2.0",
                },
                timeout=20,
            )
            if status >= 400 or not data.get("success"):
                err = (data.get("errors") or [{"message": f"HTTP {status}"}])[0].get("message", "Query failed")
                set_sync_state(conn, "last_sync_status", "error")
                set_sync_state(conn, "last_sync_error", str(err)[:240])
                return {"success": False, "error": err}
            total_pushed += len(batch)
        except Exception as e:
            return {"success": False, "error": f"Failed pushing batch {i}: {e}"}

    set_sync_state(conn, "last_push_cursor", str(now_ms))
    set_sync_state(conn, "last_synced_at", now_iso)
    set_sync_state(conn, "last_sync_status", "synced")
    set_sync_state(conn, "last_sync_error", "")
    return {
        "success": True,
        "pushed_count": total_pushed,
        "deleted_count": 0,
        "last_synced_at": now_iso,
        "database": config["database_name"],
        "mode": "rest_api",
        "message": f"Successfully synchronized {total_pushed} pulls to Cloudflare D1 ({config['database_name']}).",
    }


def pull_from_d1(conn: sqlite3.Connection, game_id: Optional[str] = None) -> dict[str, Any]:
    from backend.db import upsert_pulls

    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    account_id = config.get("account_id", "").strip()
    database_id = config.get("database_id", "").strip()
    api_token = config.get("api_token", "").strip()

    if not worker_url and (not account_id or not database_id or not api_token):
        return {"success": False, "error": "Cloudflare D1 credentials missing in .env."}

    page_size = 1000
    all_rows: list[dict[str, Any]] = []

    if worker_url:
        base = worker_url.rstrip("/")
        offset = 0
        try:
            while True:
                qs = {"limit": str(page_size), "offset": str(offset)}
                if game_id:
                    qs["game"] = game_id
                target_url = f"{base}/api/pulls?{urllib.parse.urlencode(qs)}"
                status, data = _http_json_with_retry(
                    target_url,
                    headers={"User-Agent": "AetherTracker/2.0"},
                    timeout=20,
                )
                if status >= 400:
                    return {"success": False, "error": data.get("error") or f"Worker HTTP {status}"}
                page = data.get("pulls", [])
                if not page:
                    break
                all_rows.extend(page)
                if len(page) < page_size:
                    break
                offset += len(page)
        except Exception as e:
            return {"success": False, "error": f"Failed pulling from Worker: {e}"}
    else:
        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
        offset = 0
        try:
            while True:
                if game_id:
                    sql = "SELECT * FROM pulls WHERE game = ? ORDER BY ts_ms ASC LIMIT ? OFFSET ?;"
                    params: list[Any] = [game_id, page_size, offset]
                else:
                    sql = "SELECT * FROM pulls ORDER BY ts_ms ASC LIMIT ? OFFSET ?;"
                    params = [page_size, offset]

                status, data = _http_json_with_retry(
                    url,
                    method="POST",
                    payload=json.dumps({"sql": sql, "params": params}).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_token}",
                        "Content-Type": "application/json",
                        "User-Agent": "AetherTracker/2.0",
                    },
                    timeout=20,
                )
                if status >= 400 or not data.get("success"):
                    err = (data.get("errors") or [{"message": f"HTTP {status}"}])[0].get("message", "Query failed")
                    return {"success": False, "error": err}
                page = (data.get("result") or [{}])[0].get("results", [])
                if not page:
                    break
                all_rows.extend(page)
                if len(page) < page_size:
                    break
                offset += len(page)
        except Exception as e:
            return {"success": False, "error": f"Failed pulling from D1: {e}"}

    if not all_rows:
        return {"success": True, "imported_count": 0, "total_remote": 0, "message": "No pulls found in Cloudflare D1."}

    normalized = []
    for r in all_rows:
        if r.get("is_deleted"):
            continue
        nr = dict(r)
        nr.setdefault("raw_json", "{}")
        if nr["raw_json"] is None:
            nr["raw_json"] = "{}"
        normalized.append(nr)

    new_count = upsert_pulls(conn, normalized)
    return {
        "success": True,
        "imported_count": new_count,
        "total_remote": len(normalized),
        "message": f"Successfully restored {new_count} pull(s) from Cloudflare D1 ({len(normalized)} scanned).",
    }


def auto_sync_d1_in_background(game_id: Optional[str] = None) -> None:
    def _worker():
        try:
            config = get_d1_config()
            if not config.get("worker_url") and not (config.get("account_id") and config.get("database_id") and config.get("api_token")):
                return
            conn = sqlite3.connect(DB_PATH, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            res = push_to_d1(conn, game_id=game_id)
            if res.get("success"):
                logger.info("Automatic D1 sync succeeded: %s", res.get("message"))
            else:
                logger.warning("Automatic D1 sync issue: %s", res.get("error"))
            conn.close()
        except Exception as err:
            logger.debug("Automatic D1 sync background error: %s", err)

    threading.Thread(target=_worker, name="d1-auto-sync-worker", daemon=True).start()


def save_history_snapshot(conn: sqlite3.Connection, game_id: str, rows: list, reason: str = "clear_history") -> dict:
    if not rows:
        return {}

    now_ts = int(time.time())
    now_iso = datetime.now(timezone.utc).isoformat()
    snapshot_id = f"snap_{now_ts}_{game_id}"

    pulls_data = [dict(r) for r in rows]
    pulls_json_str = json.dumps(pulls_data)
    pull_count = len(pulls_data)

    conn.execute(
        """INSERT OR REPLACE INTO pulls_history_snapshots
           (snapshot_id, game, pull_count, created_at, reason, pulls_json)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (snapshot_id, game_id, pull_count, now_iso, reason, pulls_json_str),
    )
    conn.commit()

    push_snapshot_to_d1_in_background(
        snapshot_id=snapshot_id,
        game_id=game_id,
        pull_count=pull_count,
        created_at=now_iso,
        reason=reason,
        pulls_json=pulls_json_str,
    )

    return {
        "snapshot_id": snapshot_id,
        "game": game_id,
        "pull_count": pull_count,
        "created_at": now_iso,
        "reason": reason,
    }


def push_snapshot_to_d1_in_background(snapshot_id: str, game_id: str, pull_count: int, created_at: str, reason: str, pulls_json: str) -> None:
    def _worker():
        try:
            config = get_d1_config()
            worker_url = config.get("worker_url", "").strip()
            account_id = config.get("account_id", "").strip()
            database_id = config.get("database_id", "").strip()
            api_token = config.get("api_token", "").strip()

            if worker_url:
                payload = json.dumps({
                    "snapshot_id": snapshot_id,
                    "game": game_id,
                    "pull_count": pull_count,
                    "created_at": created_at,
                    "reason": reason,
                    "pulls_json": pulls_json,
                }).encode("utf-8")
                status, data = _http_json_with_retry(
                    f"{worker_url.rstrip('/')}/api/snapshots",
                    method="POST",
                    payload=payload,
                    headers=_worker_headers(config, idempotency_key=f"snap-{snapshot_id}"),
                    timeout=25,
                )
                if status == 200 and data.get("success"):
                    logger.info("Snapshot %s pushed to Cloudflare D1 via Worker", snapshot_id)
                else:
                    logger.warning("Snapshot push notice (HTTP %s): %s", status, data.get("error"))
            elif account_id and database_id and api_token:
                url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
                payload = json.dumps([{
                    "sql": (
                        "INSERT OR REPLACE INTO pulls_history_snapshots "
                        "(snapshot_id, game, pull_count, created_at, reason, pulls_json) "
                        "VALUES (?, ?, ?, ?, ?, ?);"
                    ),
                    "params": [snapshot_id, game_id, pull_count, created_at, reason, pulls_json],
                }]).encode("utf-8")
                status, data = _http_json_with_retry(
                    url,
                    method="POST",
                    payload=payload,
                    headers={
                        "Authorization": f"Bearer {api_token}",
                        "Content-Type": "application/json",
                        "User-Agent": "AetherTracker/2.0",
                    },
                    timeout=25,
                )
                if status == 200 and data.get("success"):
                    logger.info("Snapshot %s pushed to Cloudflare D1 via REST API", snapshot_id)
        except Exception as e:
            logger.debug("Background snapshot sync notice: %s", e)

    threading.Thread(target=_worker, name=f"d1-snap-{snapshot_id}", daemon=True).start()


def list_history_snapshots(conn: sqlite3.Connection, game_id: Optional[str] = None) -> list[dict]:
    cur = conn.cursor()
    if game_id and game_id != "all":
        cur.execute(
            """SELECT id, snapshot_id, game, pull_count, created_at, reason
               FROM pulls_history_snapshots
               WHERE game = ? OR game = 'all'
               ORDER BY id DESC LIMIT 50""",
            (game_id,),
        )
    else:
        cur.execute(
            """SELECT id, snapshot_id, game, pull_count, created_at, reason
               FROM pulls_history_snapshots
               ORDER BY id DESC LIMIT 50"""
        )
    rows = cur.fetchall()

    snapshots = []
    seen_ids = set()
    for r in rows:
        s_id = r["snapshot_id"]
        seen_ids.add(s_id)
        snapshots.append({
            "id": r["id"],
            "snapshot_id": s_id,
            "game": r["game"],
            "pull_count": r["pull_count"],
            "created_at": r["created_at"],
            "reason": r["reason"],
            "in_local": True,
            "in_d1": True,
        })

    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    if worker_url:
        try:
            qs = f"?game={urllib.parse.quote(game_id)}" if game_id else ""
            status, remote_data = _http_json_with_retry(
                f"{worker_url.rstrip('/')}/api/snapshots{qs}",
                headers=_worker_headers(config, json_body=False),
                timeout=4,
                max_attempts=1,
            )
            if status == 200:
                for rs in remote_data.get("snapshots", []):
                    if rs.get("snapshot_id") not in seen_ids:
                        seen_ids.add(rs["snapshot_id"])
                        snapshots.append({
                            "id": rs.get("id"),
                            "snapshot_id": rs["snapshot_id"],
                            "game": rs.get("game", "all"),
                            "pull_count": rs.get("pull_count", 0),
                            "created_at": rs.get("created_at"),
                            "reason": rs.get("reason", "clear_history"),
                            "in_local": False,
                            "in_d1": True,
                        })
        except Exception as e:
            logger.debug("Notice listing remote snapshots: %s", e)

    return snapshots


def rollback_history_snapshot(conn: sqlite3.Connection, snapshot_id: str) -> dict:
    from backend.db import upsert_pulls

    row = conn.execute(
        "SELECT * FROM pulls_history_snapshots WHERE snapshot_id = ?",
        (snapshot_id,),
    ).fetchone()

    pulls_json_str = row["pulls_json"] if row else None
    game_id = row["game"] if row else "all"

    if not pulls_json_str:
        config = get_d1_config()
        worker_url = config.get("worker_url", "").strip()
        if worker_url:
            try:
                qs = urllib.parse.urlencode({"id": snapshot_id})
                status, data = _http_json_with_retry(
                    f"{worker_url.rstrip('/')}/api/snapshots/detail?{qs}",
                    headers=_worker_headers(config, json_body=False),
                    timeout=15,
                )
                if status == 200 and data.get("snapshot"):
                    pulls_json_str = data["snapshot"].get("pulls_json")
                    game_id = data["snapshot"].get("game", "all")
            except Exception as e:
                logger.warning("Could not fetch snapshot from remote D1: %s", e)

    if not pulls_json_str:
        return {"success": False, "error": f"Snapshot {snapshot_id} not found."}

    try:
        pulls = json.loads(pulls_json_str)
        if not isinstance(pulls, list):
            return {"success": False, "error": "Invalid snapshot data format."}
        restored_count = upsert_pulls(conn, pulls)
        auto_sync_d1_in_background(game_id if game_id != "all" else None)
        return {
            "success": True,
            "snapshot_id": snapshot_id,
            "game": game_id,
            "restored_count": restored_count,
            "total_in_snapshot": len(pulls),
            "message": f"Successfully rolled back {restored_count} pulls from snapshot ({snapshot_id}).",
        }
    except Exception as e:
        return {"success": False, "error": f"Rollback failed: {e}"}


def delete_history_snapshot(conn: sqlite3.Connection, snapshot_id: str) -> bool:
    conn.execute("DELETE FROM pulls_history_snapshots WHERE snapshot_id = ?", (snapshot_id,))
    conn.commit()

    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    if worker_url:
        def _del():
            try:
                qs = urllib.parse.urlencode({"id": snapshot_id})
                _http_json_with_retry(
                    f"{worker_url.rstrip('/')}/api/snapshots?{qs}",
                    method="DELETE",
                    headers=_worker_headers(config, json_body=False),
                    timeout=10,
                )
            except Exception:
                pass
        threading.Thread(target=_del, daemon=True).start()

    return True
