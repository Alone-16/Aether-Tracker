"""
backend/d1_sync.py
Cloudflare D1 integration for Aether Tracker.
Connects local gacha database (data/gacha.db) with Cloudflare D1 database (aether_tracker_db).

Supports:
1. SQL Dump Generation: exports SQL for `wrangler d1 execute aether_tracker_db --remote --file=...`
2. Direct Cloudflare D1 REST API Sync: push pulls to / pull pulls from aether_tracker_db in the cloud.
3. Cloudflare Worker sync proxy (optional CF_WORKER_URL).
"""
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional
import urllib.request
import urllib.error

from backend.config import DB_PATH, ROOT_DIR

logger = logging.getLogger(__name__)

ENV_PATH = ROOT_DIR / ".env"


def get_d1_config() -> dict[str, str]:
    """Load Cloudflare D1 credentials from environment or .env file."""
    config = {
        "account_id": os.environ.get("CF_ACCOUNT_ID", ""),
        "database_id": os.environ.get("CF_D1_DATABASE_ID", ""),
        "api_token": os.environ.get("CF_API_TOKEN", ""),
        "database_name": os.environ.get("CF_D1_DATABASE_NAME", "aether_tracker_db"),
        "worker_url": os.environ.get("CF_WORKER_URL", ""),
    }

    if ENV_PATH.is_file():
        try:
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k == "CF_ACCOUNT_ID" and not config["account_id"]:
                    config["account_id"] = v
                elif k == "CF_D1_DATABASE_ID" and not config["database_id"]:
                    config["database_id"] = v
                elif k == "CF_API_TOKEN" and not config["api_token"]:
                    config["api_token"] = v
                elif k == "CF_D1_DATABASE_NAME" and not config["database_name"]:
                    config["database_name"] = v
                elif k == "CF_WORKER_URL" and not config["worker_url"]:
                    config["worker_url"] = v
        except Exception as e:
            logger.warning("Could not read .env: %s", e)

    return config


def save_d1_config(account_id: str, database_id: str, api_token: str, worker_url: str = "", database_name: str = "aether_tracker_db") -> None:
    """Save or update Cloudflare D1 configuration in .env."""
    lines = []
    if ENV_PATH.is_file():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()

    updated_keys = set()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("CF_ACCOUNT_ID="):
            new_lines.append(f"CF_ACCOUNT_ID={account_id}")
            updated_keys.add("CF_ACCOUNT_ID")
        elif stripped.startswith("CF_D1_DATABASE_ID="):
            new_lines.append(f"CF_D1_DATABASE_ID={database_id}")
            updated_keys.add("CF_D1_DATABASE_ID")
        elif stripped.startswith("CF_API_TOKEN="):
            new_lines.append(f"CF_API_TOKEN={api_token}")
            updated_keys.add("CF_API_TOKEN")
        elif stripped.startswith("CF_WORKER_URL="):
            new_lines.append(f"CF_WORKER_URL={worker_url}")
            updated_keys.add("CF_WORKER_URL")
        elif stripped.startswith("CF_D1_DATABASE_NAME="):
            new_lines.append(f"CF_D1_DATABASE_NAME={database_name}")
            updated_keys.add("CF_D1_DATABASE_NAME")
        else:
            new_lines.append(line)

    if "CF_ACCOUNT_ID" not in updated_keys:
        new_lines.append(f"CF_ACCOUNT_ID={account_id}")
    if "CF_D1_DATABASE_ID" not in updated_keys:
        new_lines.append(f"CF_D1_DATABASE_ID={database_id}")
    if "CF_API_TOKEN" not in updated_keys:
        new_lines.append(f"CF_API_TOKEN={api_token}")
    if "CF_D1_DATABASE_NAME" not in updated_keys:
        new_lines.append(f"CF_D1_DATABASE_NAME={database_name}")
    if "CF_WORKER_URL" not in updated_keys and worker_url:
        new_lines.append(f"CF_WORKER_URL={worker_url}")

    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _escape_sql_str(val: Any) -> str:
    """Safely escape single quotes for SQL string literals."""
    if val is None:
        return "NULL"
    return "'" + str(val).replace("'", "''") + "'"


def generate_d1_sql_export(conn: sqlite3.Connection, game_id: Optional[str] = None) -> tuple[str, str]:
    """
    Generate an SQL script ready to execute against Cloudflare D1 via Wrangler CLI.
    Command: npx wrangler d1 execute aether_tracker_db --remote --file=./d1_export.sql
    """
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
        game_val = _escape_sql_str(r["game"])
        acct_val = _escape_sql_str(r["account_key"])
        src_val = _escape_sql_str(r["source"])
        ep_val = _escape_sql_str(r["endpoint"])
        pt_val = _escape_sql_str(r["pool_type"])
        bid_val = _escape_sql_str(r["banner_id"])
        bname_val = _escape_sql_str(r["banner_name"])
        dedup_val = _escape_sql_str(r["dedup_key"])
        ts_val = r["ts_ms"] or 0
        item_id_val = _escape_sql_str(r["item_id"])
        item_name_val = _escape_sql_str(r["item_name"])
        item_type_val = _escape_sql_str(r["item_type"])
        rarity_val = r["rarity"] if r["rarity"] is not None else 3
        is_free_val = 1 if r["is_free"] else 0
        kind_val = _escape_sql_str(r["kind"])
        raw_json_val = _escape_sql_str(r["raw_json"])

        stmt = (
            f"INSERT OR IGNORE INTO pulls ("
            f"game, account_key, source, endpoint, pool_type, banner_id, banner_name, "
            f"dedup_key, ts_ms, item_id, item_name, item_type, rarity, is_free, kind, raw_json) "
            f"VALUES ({game_val}, {acct_val}, {src_val}, {ep_val}, {pt_val}, {bid_val}, {bname_val}, "
            f"{dedup_val}, {ts_val}, {item_id_val}, {item_name_val}, {item_type_val}, {rarity_val}, "
            f"{is_free_val}, {kind_val}, {raw_json_val});\n"
        )
        buf.write(stmt)

    filename = f"aether_tracker_d1_export_{game_id or 'all'}.sql"
    return buf.getvalue(), filename


def test_d1_connection() -> dict:
    """Test connection to Cloudflare D1 REST API or Worker."""
    config = get_d1_config()

    # 1. Test Worker if configured
    if config["worker_url"]:
        try:
            req = urllib.request.Request(f"{config['worker_url'].rstrip('/')}/api/health", headers={"User-Agent": "AetherTracker/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode())
                return {"connected": True, "mode": "worker", "service": data.get("service", "worker")}
        except Exception as e:
            logger.debug("Worker health check failed: %s", e)

    # 2. Test Cloudflare D1 REST API
    account_id = config["account_id"]
    database_id = config["database_id"]
    api_token = config["api_token"]

    if not account_id or not database_id or not api_token:
        return {
            "connected": False,
            "configured": False,
            "error": "Cloudflare D1 credentials missing. Set CF_ACCOUNT_ID, CF_D1_DATABASE_ID, and CF_API_TOKEN in .env.",
        }

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
    payload = json.dumps({"sql": "SELECT 1 as ok;"}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
            "User-Agent": "AetherTracker/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if data.get("success"):
                return {
                    "connected": True,
                    "configured": True,
                    "database_name": config["database_name"],
                    "mode": "rest_api",
                }
            return {
                "connected": False,
                "configured": True,
                "error": data.get("errors", [{"message": "Unknown error"}])[0].get("message"),
            }
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8", errors="replace")
        return {"connected": False, "configured": True, "error": f"HTTP {e.code}: {err_msg}"}
    except Exception as e:
        return {"connected": False, "configured": True, "error": str(e)}


def push_to_d1(conn: sqlite3.Connection, game_id: Optional[str] = None) -> dict:
    """
    Push local pulls to Cloudflare D1 (aether_tracker_db) via Cloudflare REST API or Worker.
    """
    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    account_id = config.get("account_id", "").strip()
    database_id = config.get("database_id", "").strip()
    api_token = config.get("api_token", "").strip()

    if not worker_url and (not account_id or not database_id or not api_token):
        return {
            "success": False,
            "error": "Cloudflare D1 not configured. Please set CF_ACCOUNT_ID, CF_D1_DATABASE_ID, and CF_API_TOKEN (or CF_WORKER_URL) in .env.",
        }

    # Query local pulls
    query = "SELECT * FROM pulls"
    params: list[Any] = []
    if game_id:
        query += " WHERE game = ?"
        params.append(game_id)
    query += " ORDER BY ts_ms ASC;"

    rows = conn.execute(query, params).fetchall()
    if not rows:
        return {"success": True, "pushed_count": 0, "message": "No pulls found to sync."}

    # If Worker URL is configured
    if worker_url:
        BATCH_SIZE = 100
        total_pushed = 0
        target_url = f"{worker_url.rstrip('/')}/api/pulls"
        for i in range(0, len(rows), BATCH_SIZE):
            batch = [dict(r) for r in rows[i : i + BATCH_SIZE]]
            payload = json.dumps({"pulls": batch}).encode("utf-8")
            req = urllib.request.Request(
                target_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "AetherTracker/1.0"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode())
                    if not data.get("success"):
                        return {"success": False, "error": data.get("error", "Worker request failed")}
                    total_pushed += len(batch)
            except Exception as e:
                return {"success": False, "error": f"Failed pushing to Worker: {e}"}

        return {
            "success": True,
            "pushed_count": total_pushed,
            "database": config["database_name"],
            "mode": "worker",
            "message": f"Successfully synchronized {total_pushed} pulls to Cloudflare D1 ({config['database_name']}) via Worker.",
        }

    # Send in batches of 25 (staying well within Cloudflare D1 query statement limits)
    BATCH_SIZE = 25
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
    total_pushed = 0

    for i in range(0, len(rows), BATCH_SIZE):
        batch = rows[i : i + BATCH_SIZE]
        statements = []

        for r in batch:
            statements.append({
                "sql": (
                    "INSERT OR IGNORE INTO pulls ("
                    "game, account_key, source, endpoint, pool_type, banner_id, banner_name, "
                    "dedup_key, ts_ms, item_id, item_name, item_type, rarity, is_free, kind, raw_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);"
                ),
                "params": [
                    r["game"],
                    r["account_key"],
                    r["source"],
                    r["endpoint"],
                    r["pool_type"] or "",
                    r["banner_id"] or "",
                    r["banner_name"] or "",
                    r["dedup_key"],
                    r["ts_ms"],
                    r["item_id"] or "",
                    r["item_name"] or "",
                    r["item_type"] or "character",
                    r["rarity"] or 3,
                    1 if r["is_free"] else 0,
                    r["kind"] or "draw",
                    r["raw_json"] or "{}",
                ],
            })

        payload = json.dumps(statements).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {api_token}",
                "Content-Type": "application/json",
                "User-Agent": "AetherTracker/1.0",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode())
                if not data.get("success"):
                    return {
                        "success": False,
                        "error": data.get("errors", [{"message": "Query failed"}])[0].get("message"),
                    }
                total_pushed += len(batch)
        except Exception as e:
            return {"success": False, "error": f"Failed pushing batch {i}: {e}"}

    return {
        "success": True,
        "pushed_count": total_pushed,
        "database": config["database_name"],
        "mode": "rest_api",
        "message": f"Successfully synchronized {total_pushed} pulls to Cloudflare D1 ({config['database_name']}).",
    }


def pull_from_d1(conn: sqlite3.Connection, game_id: Optional[str] = None) -> dict:
    """
    Download pulls from Cloudflare D1 (aether_tracker_db) and merge into local SQLite.
    """
    from backend.db import upsert_pulls

    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    account_id = config.get("account_id", "").strip()
    database_id = config.get("database_id", "").strip()
    api_token = config.get("api_token", "").strip()

    if not worker_url and (not account_id or not database_id or not api_token):
        return {
            "success": False,
            "error": "Cloudflare D1 credentials missing in .env.",
        }

    if worker_url:
        params_str = "?limit=2000" + (f"&game={game_id}" if game_id else "")
        target_url = f"{worker_url.rstrip('/')}/api/pulls{params_str}"
        req = urllib.request.Request(target_url, headers={"User-Agent": "AetherTracker/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode())
                results = data.get("pulls", [])
                if not results:
                    return {"success": True, "imported_count": 0, "message": "No pulls found in Cloudflare D1."}
                new_count = upsert_pulls(conn, results)
                return {
                    "success": True,
                    "imported_count": new_count,
                    "total_remote": len(results),
                    "message": f"Successfully restored {new_count} pulls from Cloudflare D1 via Worker.",
                }
        except Exception as e:
            return {"success": False, "error": f"Failed pulling from Worker: {e}"}

    sql = "SELECT * FROM pulls"
    if game_id:
        sql += f" WHERE game = '{game_id}'"
    sql += " ORDER BY ts_ms ASC LIMIT 5000;"

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
    payload = json.dumps({"sql": sql}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
            "User-Agent": "AetherTracker/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode())
            if not data.get("success"):
                return {
                    "success": False,
                    "error": data.get("errors", [{"message": "Query failed"}])[0].get("message"),
                }

            results = data.get("result", [{}])[0].get("results", [])
            if not results:
                return {"success": True, "imported_count": 0, "message": "No pulls found in Cloudflare D1."}

            new_count = upsert_pulls(conn, results)
            return {
                "success": True,
                "imported_count": new_count,
                "total_remote": len(results),
                "message": f"Successfully restored {new_count} pulls from Cloudflare D1.",
            }
    except Exception as e:
        return {"success": False, "error": f"Failed pulling from D1: {e}"}


def auto_sync_d1_in_background(game_id: Optional[str] = None) -> None:
    """
    Non-blocking background thread that pushes pulls to Cloudflare D1 (aether_tracker_db).
    Runs automatically after auto-detect refresh or import, with zero manual user interaction.
    """
    import threading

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
                logger.debug("Automatic D1 sync notice: %s", res.get("error"))
            conn.close()
        except Exception as err:
            logger.debug("Automatic D1 sync background error: %s", err)

    t = threading.Thread(target=_worker, name="d1-auto-sync-worker", daemon=True)
    t.start()


# ---------------------------------------------------------------------------
# Cloudflare D1 Versioned History Snapshots & Rollback
# ---------------------------------------------------------------------------

def save_history_snapshot(
    conn: sqlite3.Connection,
    game_id: str,
    rows: list,
    reason: str = "clear_history",
) -> dict:
    """
    Save a snapshot of pull records into local SQLite and push to Cloudflare D1.
    Allows instant rollback whenever pull history is cleared or deleted.
    """
    if not rows:
        return {}

    now_ts = int(time.time())
    now_iso = datetime.now(timezone.utc).isoformat()
    snapshot_id = f"snap_{now_ts}_{game_id}"

    pulls_data = []
    for r in rows:
        if isinstance(r, sqlite3.Row) or isinstance(r, dict):
            pulls_data.append(dict(r))
        else:
            try:
                pulls_data.append(dict(r))
            except Exception:
                pass

    pulls_json_str = json.dumps(pulls_data)
    pull_count = len(pulls_data)

    # 1. Save in local database
    cur = conn.cursor()
    cur.execute(
        """INSERT OR REPLACE INTO pulls_history_snapshots
           (snapshot_id, game, pull_count, created_at, reason, pulls_json)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (snapshot_id, game_id, pull_count, now_iso, reason, pulls_json_str),
    )
    conn.commit()

    # 2. Push to Cloudflare D1 in background thread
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


def push_snapshot_to_d1_in_background(
    snapshot_id: str,
    game_id: str,
    pull_count: int,
    created_at: str,
    reason: str,
    pulls_json: str,
) -> None:
    """Background worker to synchronize snapshot with Cloudflare D1."""
    def _worker():
        try:
            config = get_d1_config()
            worker_url = config.get("worker_url", "").strip()
            account_id = config.get("account_id", "").strip()
            database_id = config.get("database_id", "").strip()
            api_token = config.get("api_token", "").strip()

            if worker_url:
                target_url = f"{worker_url.rstrip('/')}/api/snapshots"
                payload = json.dumps({
                    "snapshot_id": snapshot_id,
                    "game": game_id,
                    "pull_count": pull_count,
                    "created_at": created_at,
                    "reason": reason,
                    "pulls_json": pulls_json,
                }).encode("utf-8")
                req = urllib.request.Request(
                    target_url,
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "AetherTracker/1.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode())
                    if data.get("success"):
                        logger.info("Snapshot %s pushed to Cloudflare D1 via Worker", snapshot_id)
                    else:
                        logger.warning("Snapshot push failed: %s", data.get("error"))
            elif account_id and database_id and api_token:
                # Direct REST API
                url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query"
                sql = (
                    "INSERT OR REPLACE INTO pulls_history_snapshots "
                    "(snapshot_id, game, pull_count, created_at, reason, pulls_json) "
                    "VALUES (?, ?, ?, ?, ?, ?);"
                )
                payload = json.dumps([{
                    "sql": sql,
                    "params": [snapshot_id, game_id, pull_count, created_at, reason, pulls_json],
                }]).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=payload,
                    headers={
                        "Authorization": f"Bearer {api_token}",
                        "Content-Type": "application/json",
                        "User-Agent": "AetherTracker/1.0",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode())
                    if data.get("success"):
                        logger.info("Snapshot %s pushed to Cloudflare D1 via REST API", snapshot_id)
        except Exception as e:
            logger.debug("Background snapshot sync notice: %s", e)

    t = threading.Thread(target=_worker, name=f"d1-snap-{snapshot_id}", daemon=True)
    t.start()


def list_history_snapshots(
    conn: sqlite3.Connection,
    game_id: Optional[str] = None,
) -> list[dict]:
    """
    List all saved deleted history snapshots from local SQLite and Cloudflare D1.
    """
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

    # Optional fast merge from Worker if available
    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    if worker_url:
        try:
            target_url = f"{worker_url.rstrip('/')}/api/snapshots" + (f"?game={game_id}" if game_id else "")
            req = urllib.request.Request(target_url, headers={"User-Agent": "AetherTracker/1.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                remote_data = json.loads(resp.read().decode())
                remote_snaps = remote_data.get("snapshots", [])
                for rs in remote_snaps:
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
    """
    Rollback and restore pulls from a deleted history snapshot.
    Restores the pulls into local database and syncs with Cloudflare D1.
    """
    from backend.db import upsert_pulls

    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM pulls_history_snapshots WHERE snapshot_id = ?",
        (snapshot_id,),
    )
    row = cur.fetchone()

    pulls_json_str = None
    game_id = "all"
    if row:
        pulls_json_str = row["pulls_json"]
        game_id = row["game"]

    # If missing locally, try fetching from Worker
    if not pulls_json_str:
        config = get_d1_config()
        worker_url = config.get("worker_url", "").strip()
        if worker_url:
            try:
                target_url = f"{worker_url.rstrip('/')}/api/snapshots/detail?id={snapshot_id}"
                req = urllib.request.Request(target_url, headers={"User-Agent": "AetherTracker/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode())
                    snap = data.get("snapshot")
                    if snap:
                        pulls_json_str = snap.get("pulls_json")
                        game_id = snap.get("game", "all")
            except Exception as e:
                logger.warning("Could not fetch snapshot from remote D1: %s", e)

    if not pulls_json_str:
        return {"success": False, "error": f"Snapshot {snapshot_id} not found."}

    try:
        pulls = json.loads(pulls_json_str)
        if not isinstance(pulls, list):
            return {"success": False, "error": "Invalid snapshot data format."}

        restored_count = upsert_pulls(conn, pulls)
        conn.commit()

        # Trigger auto-sync to push restored pulls to active D1 table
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
    """Delete a snapshot from local SQLite and remote Cloudflare D1."""
    cur = conn.cursor()
    cur.execute("DELETE FROM pulls_history_snapshots WHERE snapshot_id = ?", (snapshot_id,))
    conn.commit()

    config = get_d1_config()
    worker_url = config.get("worker_url", "").strip()
    if worker_url:
        def _del():
            try:
                req = urllib.request.Request(
                    f"{worker_url.rstrip('/')}/api/snapshots?id={snapshot_id}",
                    headers={"User-Agent": "AetherTracker/1.0"},
                    method="DELETE",
                )
                urllib.request.urlopen(req, timeout=10)
            except Exception:
                pass
        threading.Thread(target=_del, daemon=True).start()

    return True

