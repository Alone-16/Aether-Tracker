"""
backend/main.py
FastAPI application: routes, middleware, startup.

Security:
- TrustedHostMiddleware: only 127.0.0.1 and localhost accepted.
- Origin check middleware: POST/PUT/DELETE are rejected if Origin is present
  and not in ALLOWED_ORIGINS. (No CORS middleware — frontend is same-origin.)
- No stack traces in API responses; details go to logs only.
"""
import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any, Callable, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import urllib.parse
from backend.config import (
    ALLOWED_HOSTS,
    ALLOWED_ORIGINS,
    FRONTEND_DIR,
    HOST,
    LOGS_DIR,
    PORT,
)
from backend.db import get_conn, get_last_refresh, record_tombstones, upsert_pulls
from backend.d1_sync import (
    auto_sync_d1_in_background,
    delete_history_snapshot,
    generate_d1_sql_export,
    get_d1_config,
    get_local_sync_summary,
    list_history_snapshots,
    preview_d1_sync,
    pull_from_d1,
    push_to_d1,
    rollback_history_snapshot,
    save_d1_config,
    save_history_snapshot,
    test_d1_connection,
)
from backend.export_import import (
    execute_import,
    export_all_games,
    export_game,
    parse_and_preview_import,
)
from backend.jobs import get_job_state, is_running, start_refresh
from backend.plugin_loader import all_plugins, load_plugins, validate_game_id
from backend.process_check import check_game_running, get_running_game_processes, is_game_running
from backend.redact import RedactingFilter
from backend.stats import get_game_history, get_game_stats
from backend.vision_ai import (
    generate_sample_demo_pulls,
    get_vision_config,
    parse_screenshot_image,
    save_vision_config,
    test_vision_connection,
)

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def setup_logging() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOGS_DIR / f"{date.today().isoformat()}.log"

    redact_filter = RedactingFilter()

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.addFilter(redact_filter)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.addFilter(redact_filter)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[file_handler, stream_handler],
        force=True,
    )


setup_logging()
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize DB schema
    conn = get_conn()
    logger.info("Database ready at %s", conn)
    # Discover plugins
    plugins = load_plugins()
    logger.info("Loaded %d plugin(s): %s", len(plugins), list(plugins.keys()))
    # Background auto-sync to Cloudflare D1 (aether_tracker_db)
    try:
        from backend.d1_sync import auto_sync_d1_in_background
        auto_sync_d1_in_background()
    except Exception:
        pass
    yield
    try:
        from games.silver_palace.live_capture import stop_live_capture, restore_windows_proxy
        stop_live_capture(fetch_and_clear=False)
        restore_windows_proxy()
    except Exception:
        pass


app = FastAPI(
    title="Gacha Tracker",
    docs_url=None,      # disable Swagger UI in local app
    redoc_url=None,
    lifespan=lifespan,
)

# ── Trusted-host middleware ───────────────────────────────────────────────
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


# ── Origin check for mutating requests ───────────────────────────────────
@app.middleware("http")
async def check_origin(request: Request, call_next: Callable) -> Response:
    method = request.method.upper()
    if method in {"POST", "PUT", "DELETE", "PATCH"}:
        origin = request.headers.get("origin")
        if origin and origin not in ALLOWED_ORIGINS:
            return JSONResponse(
                status_code=403,
                content={"detail": "Forbidden: cross-origin request rejected"},
            )
    return await call_next(request)


# ── No-cache middleware for static frontend assets ────────────────────────
@app.middleware("http")
async def disable_cache_for_frontend(request: Request, call_next: Callable) -> Response:
    response = await call_next(request)
    path = request.url.path.lower()
    if path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/capabilities")
def capabilities() -> dict:
    """Single runtime contract used by frontend to switch between Local Collector and Cloud Viewer."""
    conn = get_conn()
    sync_summary = get_local_sync_summary(conn)
    return {
        "mode": "local",
        "read_only": False,
        "can_refresh": True,
        "can_import": True,
        "can_delete": True,
        "can_live_capture": True,
        "can_vision_ai": True,
        "can_sync_push": True,
        "can_view_snapshots": True,
        "last_synced_at": sync_summary.get("last_synced_at"),
        "last_sync_status": sync_summary.get("last_sync_status"),
        "pending_changes": sync_summary.get("pending_total", 0),
        "deployed_web_url": sync_summary.get("deployed_web_url", ""),
        "schema_version": 2,
    }


# ---------------------------------------------------------------------------
# Games list
# ---------------------------------------------------------------------------

@app.get("/api/games")
def list_games() -> list[dict]:
    conn = get_conn()
    result = []
    for game_id, plugin in all_plugins().items():
        last = get_last_refresh(conn, game_id)

        # Quick summary: total pulls, top-rarity count
        row = conn.execute(
            """SELECT COUNT(*) as total,
                      SUM(CASE WHEN rarity=? AND kind='draw' AND is_free=0 THEN 1 ELSE 0 END) as top_count
               FROM pulls WHERE game=? AND kind='draw'""",
            (plugin.meta.get("top_rarity", 6), game_id),
        ).fetchone()

        # Current pity for the first group (quick display)
        pity_groups = plugin.meta.get("pity_groups", [])
        current_pity = None
        if pity_groups:
            try:
                stats = get_game_stats(conn, game_id)
                grp0 = stats.get("groups", [{}])[0] if stats.get("groups") else {}
                current_pity = grp0.get("current_pity")
            except Exception:
                pass

        result.append({
            "id": game_id,
            "name": plugin.name,
            "enabled": plugin.enabled,
            "last_refreshed": last["finished_ts"] if last else None,
            "last_refresh_status": last["status"] if last else None,
            "total_pulls": row["total"] if row else 0,
            "top_rarity_count": row["top_count"] if row else 0,
            "current_pity": current_pity,
            "is_running": is_running(game_id),
            "game_running": is_game_running(game_id),
            "running_processes": get_running_game_processes(game_id),
        })
    return result


# ---------------------------------------------------------------------------
# Dashboard Overview & Cross-Game Search
# ---------------------------------------------------------------------------

@app.get("/api/dashboard")
def dashboard_overview() -> dict:
    """Aggregate full summary of all games, luck metrics, imminent pities, and recent top drops."""
    conn = get_conn()
    plugins = all_plugins()

    total_pulls = 0
    total_top = 0
    total_second = 0
    all_top_pities = []
    all_won_5050 = 0
    all_lost_5050 = 0
    games_data = []
    all_recent_drops = []
    closest_groups = []
    currencies = []

    for gid, plugin in plugins.items():
        if not plugin.enabled:
            continue
        stats = get_game_stats(conn, gid)
        luck = stats.get("luck_rating", {})
        meta = plugin.meta
        last = get_last_refresh(conn, gid)
        is_running_game, procs, msg, hint = check_game_running(gid)

        t_pulls = luck.get("total_pulls", 0)
        t_top = luck.get("top_pulls_count", 0)
        t_second = luck.get("second_pulls_count", 0)
        cur_name = luck.get("currency_name", meta.get("currency_name", "Pulls"))
        cur_amount = luck.get("total_currency_equiv", 0)

        total_pulls += t_pulls
        total_top += t_top
        total_second += t_second
        currencies.append({
            "game_id": gid,
            "game_name": plugin.name,
            "currency_name": cur_name,
            "amount": cur_amount,
        })

        game_groups = []
        for g in stats.get("groups", []):
            hp = g.get("hard_pity") or 80
            cp = g.get("current_pity", 0)
            tp = g.get("total_pulls", 0)
            pct = round((cp / hp) * 100, 1) if hp > 0 else 0
            w50 = g.get("fifty_fifty_won", 0) or 0
            l50 = g.get("fifty_fifty_lost", 0) or 0
            all_won_5050 += w50
            all_lost_5050 += l50

            group_info = {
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
            game_groups.append(group_info)

            if tp > 0 or cp > 0:
                closest_groups.append({
                    "game_id": gid,
                    "game_name": plugin.name,
                    "group_id": group_info["id"],
                    "group_label": group_info["label"],
                    "current_pity": cp,
                    "hard_pity": hp,
                    "soft_pity_start": g.get("soft_pity_start"),
                    "pity_percentage": pct,
                    "pulls_left": max(0, hp - cp),
                    "guaranteed_next": g.get("guaranteed_next", False),
                    "total_pulls": tp,
                })

        # Recent top drops for this game
        game_top_drops = []
        for d in stats.get("recent_drops", []):
            if d.get("is_top"):
                game_top_drops.append(d)
                all_recent_drops.append({**d, "game_id": gid, "game_name": plugin.name})
                if isinstance(d.get("pity"), (int, float)):
                    all_top_pities.append(d["pity"])

        games_data.append({
            "id": gid,
            "name": plugin.name,
            "enabled": plugin.enabled,
            "top_rarity": meta.get("top_rarity", 5),
            "currency_name": cur_name,
            "currency_equiv": cur_amount,
            "total_pulls": t_pulls,
            "top_rarity_count": t_top,
            "second_rarity_count": t_second,
            "avg_pity": luck.get("avg_featured_pity", 0.0),
            "fifty_fifty_won_pct": luck.get("fifty_fifty_won_pct"),
            "groups": game_groups,
            "recent_top_drops": game_top_drops[:6],
            "item_breakdown": stats.get("item_breakdown", {}),
            "arsenal_tickets": stats.get("arsenal_tickets"),
            "last_refreshed": last["finished_ts"] if last else None,
            "last_refresh_status": last["status"] if last else None,
            "is_running": is_running(gid),
            "game_running": is_running_game,
            "running_processes": procs,
        })

    all_recent_drops.sort(key=lambda x: x.get("ts_ms") or 0, reverse=True)
    closest_groups.sort(key=lambda x: x["pity_percentage"], reverse=True)

    decided_5050 = all_won_5050 + all_lost_5050
    overall_5050_pct = round((all_won_5050 / decided_5050) * 100, 1) if decided_5050 > 0 else None
    overall_avg_pity = round(sum(all_top_pities) / len(all_top_pities), 1) if all_top_pities else 0.0

    return {
        "summary": {
            "total_pulls": total_pulls,
            "total_top_pulls": total_top,
            "total_second_pulls": total_second,
            "overall_top_rate_pct": round((total_top / total_pulls) * 100, 2) if total_pulls > 0 else 0.0,
            "overall_avg_pity": overall_avg_pity,
            "overall_fifty_fifty_pct": overall_5050_pct,
            "fifty_fifty_won": all_won_5050,
            "fifty_fifty_lost": all_lost_5050,
            "currencies": currencies,
            "tracked_games_count": len(games_data),
        },
        "games": games_data,
        "closest_pity_groups": closest_groups[:8],
        "recent_drops_feed": all_recent_drops[:15],
    }


@app.get("/api/search")
def search_pulls(q: str = "", game: str = None, limit: int = 50) -> list[dict]:
    """Fast search for items across all games or within a specific game."""
    conn = get_conn()
    q = q.strip()
    if not q:
        return []
    limit = max(1, min(limit, 200))
    query_pattern = f"%{q}%"
    params = [query_pattern, query_pattern]
    sql = """SELECT id, game, pool_type, banner_id, banner_name, ts_ms, item_id, item_name, item_type, rarity, is_free, kind
             FROM pulls WHERE (item_name LIKE ? OR banner_name LIKE ?)"""
    if game:
        sql += " AND game = ?"
        params.append(game)
    sql += " ORDER BY ts_ms DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Refresh
# ---------------------------------------------------------------------------

@app.get("/api/games/{game_id}/check_running")
def check_game_running_endpoint(game_id: str) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")
    is_running_game, procs, msg, hint = check_game_running(game_id)
    return {
        "game_id": game_id,
        "is_running": is_running_game,
        "message": msg,
        "hint": hint,
        "running_processes": procs,
    }


@app.post("/api/games/{game_id}/refresh", status_code=202)
async def trigger_refresh(game_id: str) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")
    if is_running(game_id):
        raise HTTPException(status_code=409, detail="Refresh already in progress")

    # ── HIGHEST PRIORITY CHECK: Game & Launcher Process Guard ──────────
    is_running_game, procs, msg, hint = check_game_running(game_id)
    if is_running_game:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "game_running",
                "message": msg,
                "hint": hint,
                "running_processes": procs,
            },
        )

    job_id = await start_refresh(game_id)
    if job_id is None:
        raise HTTPException(status_code=409, detail="Refresh already in progress")

    return {"job_id": job_id}


@app.get("/api/games/{game_id}/refresh/status")
def refresh_status(game_id: str) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    job = get_job_state(game_id)
    if job is None:
        return {"state": "idle", "stage": "", "message": "", "new_pulls": 0}

    return {
        "state": job.state,
        "stage": job.stage,
        "message": job.message,
        "new_pulls": job.new_pulls,
        "error": job.error,
        "hint": job.hint,
        "game_running": getattr(job, "game_running", False),
        "running_processes": getattr(job, "running_processes", []),
    }


@app.post("/api/games/{game_id}/import_url", status_code=202)
async def import_url(game_id: str, payload: dict) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")
    if is_running(game_id):
        raise HTTPException(status_code=409, detail="Refresh already in progress")

    url_raw = payload.get("url", "").strip()
    if not url_raw:
        raise HTTPException(status_code=400, detail="Missing url parameter")

    if game_id == "silver_palace":
        lines = [u.strip() for u in url_raw.splitlines() if u.strip()]
        valid_urls = []
        token_entries = []
        role_id = ""
        world_id = ""
        region_val = "asia"
        for line in lines:
            if "|" in line and ":" in line and not line.startswith("http"):
                parts = line.split("|")
                if len(parts) >= 3:
                    role_id = role_id or parts[0].strip()
                    world_id = world_id or parts[1].strip()
                    for seg in parts[2:]:
                        if ":" in seg:
                            pid, tok = seg.split(":", 1)
                            if tok.strip():
                                token_entries.append({
                                    "pool_id": pid.strip(),
                                    "token": tok.strip(),
                                    "role_id": role_id,
                                    "world_id": world_id,
                                })
            elif not line.startswith("http") and ("pool_" in line or ("uid=" in line and "world=" in line)):
                qs = line.lstrip("?")
                qparams = urllib.parse.parse_qs(qs)
                uid_q = qparams.get("uid", [""])[0].strip()
                world_q = qparams.get("world", [""])[0].strip()
                reg_q = qparams.get("region", [""])[0].strip()
                host_q = qparams.get("host", [""])[0].strip().lower()
                if uid_q:
                    role_id = role_id or uid_q
                if world_q:
                    world_id = world_id or world_q
                if reg_q:
                    region_val = reg_q
                if host_q:
                    if not host_q.endswith(".silverpalacegame.com") or "/" in host_q or ":" in host_q:
                        raise HTTPException(status_code=400, detail="Invalid Silver Palace gacha host.")
                    origin = f"https://{host_q}"
                else:
                    origin = "https://pd-release-asia-gacha.silverpalacegame.com"
                for k, vals in qparams.items():
                    if k.startswith("pool_") and vals and vals[0].strip():
                        pid = k[5:].strip()
                        token_entries.append({
                            "pool_id": pid,
                            "token": vals[0].strip(),
                            "role_id": role_id,
                            "world_id": world_id,
                            "origin": origin,
                        })
            else:
                parsed = urllib.parse.urlparse(line)
                params = urllib.parse.parse_qs(parsed.query)
                if params.get("ticket", [""])[0] and params.get("sign", [""])[0]:
                    valid_urls.append(line)

        if not valid_urls and not token_entries:
            raise HTTPException(
                status_code=400,
                detail="Silver Palace input must be a /gacha/redirect link or capture string (uid=...&pool_2001=... or uid|worldId|poolId:token)."
            )

        first_params = urllib.parse.parse_qs(urllib.parse.urlparse(valid_urls[0]).query) if valid_urls else {}
        custom_credentials = {
            "url": valid_urls[0] if valid_urls else "",
            "urls": valid_urls,
            "tokens": token_entries,
            "role_id": role_id or first_params.get("role_id", [""])[0],
            "world_id": world_id or first_params.get("world_id", [""])[0],
            "region": first_params.get("region", [region_val])[0],
            "lang": first_params.get("lang", ["c_en"])[0],
        }
    else:
        url = url_raw
        query_str = ""
        if "#/record?" in url:
            query_str = url.split("#/record?")[1]
        elif "?" in url:
            query_str = url.split("?")[1]

        params = urllib.parse.parse_qs(query_str)
        player_id = params.get("player_id", [""])[0]
        record_id = params.get("record_id", [""])[0]
        svr_id = params.get("svr_id", [""])[0]
        lang = params.get("lang", ["en"])[0]
        svr_area = params.get("svr_area", ["global"])[0]

        if not player_id or not record_id or not svr_id:
            raise HTTPException(
                status_code=400,
                detail="URL is missing required parameters (player_id, record_id, or svr_id)."
            )

        custom_credentials = {
            "url": url,
            "player_id": player_id,
            "record_id": record_id,
            "svr_id": svr_id,
            "lang": lang,
            "svr_area": svr_area,
        }

    job_id = await start_refresh(game_id, custom_credentials=custom_credentials)
    if job_id is None:
        raise HTTPException(status_code=409, detail="Refresh already in progress")

    return {"job_id": job_id}


# ---------------------------------------------------------------------------
# Export & Import
# ---------------------------------------------------------------------------

@app.get("/api/games/{game_id}/export")
def export_game_endpoint(game_id: str, format: str = "aether_json") -> Response:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    conn = get_conn()
    content, media_type, filename = export_game(conn, game_id, fmt=format)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/export/all")
def export_all_endpoint(format: str = "json") -> Response:
    conn = get_conn()
    content, media_type, filename = export_all_games(conn, fmt=format)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/games/{game_id}/import_preview")
async def import_preview_game(game_id: str, request: Request) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    body_bytes = await request.body()
    content_str = body_bytes.decode("utf-8", errors="replace")
    try:
        j = json.loads(content_str)
        if isinstance(j, dict) and "content" in j and isinstance(j["content"], str):
            content_str = j["content"]
    except Exception:
        pass

    conn = get_conn()
    return parse_and_preview_import(conn, content_str, target_game_id=game_id)


@app.post("/api/import/preview")
async def import_preview_global(request: Request) -> dict:
    body_bytes = await request.body()
    content_str = body_bytes.decode("utf-8", errors="replace")
    try:
        j = json.loads(content_str)
        if isinstance(j, dict) and "content" in j and isinstance(j["content"], str):
            content_str = j["content"]
    except Exception:
        pass

    conn = get_conn()
    return parse_and_preview_import(conn, content_str, target_game_id=None)


@app.post("/api/import/execute")
async def import_execute_global(request: Request) -> dict:
    body_bytes = await request.body()
    content_str = body_bytes.decode("utf-8", errors="replace")
    target_game_id = None
    try:
        j = json.loads(content_str)
        if isinstance(j, dict):
            if "target_game" in j:
                target_game_id = j["target_game"]
            if "content" in j and isinstance(j["content"], str):
                content_str = j["content"]
    except Exception:
        pass

    conn = get_conn()
    result = execute_import(conn, content_str, target_game_id=target_game_id)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Import failed"))
    return result


@app.post("/api/games/{game_id}/import_json")
async def import_json(game_id: str, request: Request) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    body_bytes = await request.body()
    content_str = body_bytes.decode("utf-8", errors="replace")
    try:
        j = json.loads(content_str)
        if isinstance(j, dict) and "content" in j and isinstance(j["content"], str):
            content_str = j["content"]
    except Exception:
        pass

    conn = get_conn()
    result = execute_import(conn, content_str, target_game_id=game_id)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Import failed"))

    imported = result.get("imported_count", 0)
    return {
        "success": True,
        "imported_count": imported,
        "new_pulls": imported,
        "duplicate_count": result.get("duplicate_count", 0),
        "total_records": result.get("total_records", 0),
        "message": result.get("message", ""),
    }


@app.delete("/api/games/{game_id}/pulls")
def clear_game_pulls(game_id: str) -> dict:
    """Clear all stored pulls for a game, or all games if game_id is 'all', saving a snapshot to D1."""
    conn = get_conn()
    cur = conn.cursor()
    if game_id.lower() == "all":
        rows = cur.execute("SELECT * FROM pulls ORDER BY ts_ms ASC").fetchall()
        deleted = len(rows)
        snapshot_info = None
        if deleted > 0:
            snapshot_info = save_history_snapshot(conn, "all", rows, reason="clear_history")
            record_tombstones(conn, rows)
        cur.execute("DELETE FROM pulls")
        conn.commit()
        if deleted > 0:
            auto_sync_d1_in_background()
        return {
            "success": True,
            "game_id": "all",
            "deleted_count": deleted,
            "snapshot": snapshot_info,
            "message": f"Successfully deleted {deleted} pulls across all games. Snapshot saved to Cloudflare D1 for rollback.",
        }

    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    rows = cur.execute("SELECT * FROM pulls WHERE game = ? ORDER BY ts_ms ASC", (game_id,)).fetchall()
    deleted = len(rows)
    snapshot_info = None
    if deleted > 0:
        snapshot_info = save_history_snapshot(conn, game_id, rows, reason="clear_history")
        record_tombstones(conn, rows)

    cur.execute("DELETE FROM pulls WHERE game = ?", (game_id,))
    conn.commit()
    if deleted > 0:
        auto_sync_d1_in_background(game_id=game_id)
    return {
        "success": True,
        "game_id": game_id,
        "deleted_count": deleted,
        "snapshot": snapshot_info,
        "message": f"Successfully deleted {deleted} pulls for {game_id}. Snapshot saved to Cloudflare D1 for rollback.",
    }


@app.delete("/api/pulls")
def clear_all_pulls() -> dict:
    """Clear all stored pulls across all games."""
    return clear_game_pulls("all")


@app.get("/api/d1/snapshots")
def d1_get_snapshots(game: Optional[str] = None) -> dict:
    """Fetch history snapshots available in local SQLite and Cloudflare D1."""
    conn = get_conn()
    snapshots = list_history_snapshots(conn, game_id=game)
    return {
        "success": True,
        "count": len(snapshots),
        "snapshots": snapshots,
    }


@app.post("/api/d1/snapshots/{snapshot_id}/rollback")
def d1_rollback_snapshot(snapshot_id: str) -> dict:
    """Rollback deleted history from a snapshot stored in Cloudflare D1 or local database."""
    conn = get_conn()
    result = rollback_history_snapshot(conn, snapshot_id)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Rollback failed"))
    return result


@app.post("/api/d1/snapshots/create")
async def d1_create_snapshot(request: Request) -> dict:
    """Manually create a safety snapshot of pulls and save to Cloudflare D1."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    game_id = str(body.get("game", "all")).strip()
    reason = str(body.get("reason", "manual_snapshot")).strip()

    conn = get_conn()
    cur = conn.cursor()
    if game_id.lower() == "all":
        rows = cur.execute("SELECT * FROM pulls ORDER BY ts_ms ASC").fetchall()
    else:
        if not validate_game_id(game_id):
            raise HTTPException(status_code=404, detail="Game not found")
        rows = cur.execute("SELECT * FROM pulls WHERE game = ? ORDER BY ts_ms ASC", (game_id,)).fetchall()

    if not rows:
        return {"success": False, "error": "No pulls found to create a snapshot."}

    snapshot = save_history_snapshot(conn, game_id, rows, reason=reason)
    return {
        "success": True,
        "snapshot": snapshot,
        "message": f"Created snapshot {snapshot.get('snapshot_id')} with {len(rows)} pulls.",
    }


@app.delete("/api/d1/snapshots/{snapshot_id}")
def d1_delete_snapshot(snapshot_id: str) -> dict:
    """Delete a snapshot from local database and Cloudflare D1."""
    conn = get_conn()
    delete_history_snapshot(conn, snapshot_id)
    return {"success": True, "snapshot_id": snapshot_id}



# ---------------------------------------------------------------------------
# Cloudflare D1 Sync (aether_tracker_db)
# ---------------------------------------------------------------------------

@app.get("/api/d1/status")
def d1_status() -> dict:
    conn = get_conn()
    config = get_d1_config()
    conn_result = test_d1_connection()
    sync_summary = get_local_sync_summary(conn)
    masked_token = f"***{config['api_token'][-4:]}" if len(config.get("api_token", "")) >= 4 else ("***" if config.get("api_token") else "")
    return {
        "connected": conn_result.get("connected", False),
        "configured": conn_result.get("configured", bool(config.get("api_token") or config.get("worker_url"))),
        "database_name": config.get("database_name", "aether_tracker_db"),
        "account_id": config.get("account_id", ""),
        "database_id": config.get("database_id", ""),
        "worker_url": config.get("worker_url", ""),
        "deployed_web_url": sync_summary.get("deployed_web_url", ""),
        "has_token": bool(config.get("api_token")),
        "has_sync_token": sync_summary.get("has_sync_token", False),
        "masked_token": masked_token,
        "mode": conn_result.get("mode"),
        "error": conn_result.get("error"),
        "last_synced_at": sync_summary.get("last_synced_at"),
        "last_sync_status": sync_summary.get("last_sync_status"),
        "last_sync_error": sync_summary.get("last_sync_error"),
        "pending_pulls": sync_summary.get("pending_pulls", 0),
        "pending_deletes": sync_summary.get("pending_deletes", 0),
        "pending_total": sync_summary.get("pending_total", 0),
    }


@app.post("/api/d1/config")
async def d1_save_config(request: Request) -> dict:
    body = await request.json()
    account_id = str(body.get("account_id", "")).strip()
    database_id = str(body.get("database_id", "")).strip()
    api_token = str(body.get("api_token", "")).strip()
    worker_url = str(body.get("worker_url", "")).strip()
    database_name = str(body.get("database_name", "aether_tracker_db")).strip() or "aether_tracker_db"
    sync_token = str(body.get("sync_token", "")).strip()
    deployed_web_url = str(body.get("deployed_web_url", "")).strip()

    current = get_d1_config()
    if not api_token or api_token.startswith("***"):
        api_token = current.get("api_token", "")
    if not sync_token or sync_token.startswith("***"):
        sync_token = current.get("sync_token", "")

    save_d1_config(account_id, database_id, api_token, worker_url, database_name, sync_token, deployed_web_url)
    test_result = test_d1_connection()
    return {
        "success": True,
        "message": "Cloudflare D1 configuration saved.",
        "connection": test_result,
    }


@app.post("/api/d1/preview")
async def d1_sync_preview(request: Request) -> dict:
    """Dry-run sync diff preview showing rows to upsert, deletes to propagate, and payload size."""
    game_id = None
    full = False
    try:
        body = await request.json()
        if isinstance(body, dict):
            game_id = body.get("game") or None
            full = bool(body.get("full", False))
    except Exception:
        pass
    conn = get_conn()
    return preview_d1_sync(conn, game_id=game_id, full=full)


@app.post("/api/d1/sync")
async def d1_sync_push(request: Request) -> dict:
    """Push local pulls, tombstones, and read models to Cloudflare D1 (aether_tracker_db)."""
    game_id = None
    full = False
    try:
        body = await request.json()
        if isinstance(body, dict):
            game_id = body.get("game") or None
            full = bool(body.get("full", False))
    except Exception:
        pass

    conn = get_conn()
    result = await asyncio.to_thread(push_to_d1, conn, game_id=game_id, full=full)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Failed to sync to D1"))
    return result


@app.post("/api/d1/pull")
async def d1_sync_pull(request: Request) -> dict:
    """Pull remote pulls from Cloudflare D1 (aether_tracker_db) into local database."""
    game_id = None
    try:
        body = await request.json()
        if isinstance(body, dict) and "game" in body:
            game_id = body["game"]
    except Exception:
        pass

    conn = get_conn()
    result = await asyncio.to_thread(pull_from_d1, conn, game_id=game_id)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Failed to pull from D1"))
    return result


@app.get("/api/d1/export_sql")
def d1_export_sql(game: str = None) -> Response:
    """Generate SQL migration script for wrangler d1 execute aether_tracker_db."""
    conn = get_conn()
    sql_text, filename = generate_d1_sql_export(conn, game_id=game)
    return Response(
        content=sql_text,
        media_type="application/sql",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

@app.get("/api/games/{game_id}/history")
def game_history(
    game_id: str,
    group: str = None,
    banner: str = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    conn = get_conn()
    limit = max(1, min(limit, 500))
    return get_game_history(conn, game_id, group_id=group, banner_id=banner, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

@app.get("/api/games/{game_id}/stats")
def game_stats(game_id: str) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    conn = get_conn()
    return get_game_stats(conn, game_id)


# ---------------------------------------------------------------------------
# Groups (pity groups + banners with pulls)
# ---------------------------------------------------------------------------

@app.get("/api/games/{game_id}/groups")
def game_groups(game_id: str) -> dict:
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    from backend.plugin_loader import get_plugin
    import json

    plugin = get_plugin(game_id)
    conn = get_conn()
    pity_groups = plugin.meta.get("pity_groups", [])

    # For each group find banners with at least one pull
    groups_out = []
    for g in pity_groups:
        g_id = g["id"]
        match_rule = g.get("match", {})

        # Build SQL filter from match rule
        conditions = ["game = ?"]
        params: list = [game_id]
        for col, val in match_rule.items():
            if isinstance(val, list):
                placeholders = ",".join("?" for _ in val)
                conditions.append(f"{col} IN ({placeholders})")
                params.extend(val)
            else:
                conditions.append(f"{col} = ?")
                params.append(val)

        where = " AND ".join(conditions)
        banners_with_pulls = conn.execute(
            f"""SELECT DISTINCT banner_id, banner_name FROM pulls
                WHERE {where} AND banner_id IS NOT NULL
                ORDER BY ts_ms ASC""",
            params,
        ).fetchall()

        groups_out.append({
            "id": g_id,
            "label": g.get("label", g_id),
            "scope": g.get("scope", "shared"),
            "verified": g.get("verified", True),
            "hard_pity": g.get("hard_pity"),
            "banners": [{"id": r["banner_id"], "name": r["banner_name"]} for r in banners_with_pulls],
        })

    return {"game_id": game_id, "groups": groups_out}


@app.get("/api/games/{game_id}/catalog")
def game_catalog(game_id: str) -> dict:
    """Return optional static character/item/element metadata JSON files for a game plugin."""
    if not validate_game_id(game_id):
        raise HTTPException(status_code=404, detail="Game not found")

    from backend.plugin_loader import get_plugin
    import json

    plugin = get_plugin(game_id)
    out: dict[str, Any] = {"game_id": game_id}
    for key in ("characters", "motives", "arcs", "banners"):
        fpath = plugin.game_dir / f"{key}.json"
        if fpath.is_file():
            try:
                out[key] = json.loads(fpath.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
    return out


# ---------------------------------------------------------------------------
# Silver Palace Live HTTPS Capture Proxy
# ---------------------------------------------------------------------------

@app.get("/api/games/silver_palace/live_capture/status")
def silver_palace_live_capture_status() -> dict:
    from games.silver_palace.live_capture import get_live_capture_status
    return get_live_capture_status()


@app.post("/api/games/silver_palace/live_capture/trust_ca")
def silver_palace_live_capture_trust_ca() -> dict:
    from games.silver_palace.live_capture import install_ca_cert
    ok, msg = install_ca_cert()
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"success": True, "message": msg, "ca_trusted": True}


@app.post("/api/games/silver_palace/live_capture/uninstall_ca")
def silver_palace_live_capture_uninstall_ca() -> dict:
    from games.silver_palace.live_capture import uninstall_ca_cert
    ok, msg = uninstall_ca_cert()
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"success": True, "message": msg, "ca_trusted": False}


@app.post("/api/games/silver_palace/live_capture/start")
def silver_palace_live_capture_start() -> dict:
    from games.silver_palace.live_capture import start_live_capture
    try:
        status = start_live_capture(use_windows_proxy=True)
        return {"success": True, **status}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/games/silver_palace/live_capture/finish")
async def silver_palace_live_capture_finish() -> dict:
    from games.silver_palace.live_capture import stop_live_capture
    from games.silver_palace.parser import parse as parse_sp

    status, raw_rows, warnings = await asyncio.to_thread(stop_live_capture, True)
    if not raw_rows:
        return {
            "success": False,
            "new_pulls": 0,
            "total_fetched": 0,
            "warnings": warnings,
            "message": "No Revelation Records were captured. Open Revelation Records in-game while Live Capture is active.",
            **status,
        }

    normalized = parse_sp(raw_rows)
    conn = get_conn()
    new_count = upsert_pulls(conn, normalized)

    if new_count > 0:
        try:
            from backend.d1_sync import auto_sync_d1_in_background
            auto_sync_d1_in_background(game_id="silver_palace")
        except Exception:
            pass

    return {
        "success": True,
        "new_pulls": new_count,
        "total_fetched": len(normalized),
        "duplicate_count": len(normalized) - new_count,
        "warnings": warnings,
        "message": f"Captured {len(normalized)} Revelation record(s) — {new_count} new pull(s) added.",
        **status,
    }


@app.post("/api/games/silver_palace/live_capture/cancel")
def silver_palace_live_capture_cancel() -> dict:
    from games.silver_palace.live_capture import stop_live_capture
    status, _, _ = stop_live_capture(fetch_and_clear=False)
    return {"success": True, **status}


# ---------------------------------------------------------------------------
# Vision AI Configuration & Screenshot Parsing (Neverness to Everness)
# ---------------------------------------------------------------------------

@app.get("/api/vision/config")
def vision_config_endpoint() -> dict:
    return get_vision_config()


@app.post("/api/vision/config")
async def vision_save_config_endpoint(request: Request) -> dict:
    body = await request.json()
    provider = str(body.get("provider", "gemini")).strip().lower()
    model = str(body.get("model", "")).strip()
    gemini_key = body.get("gemini_api_key")
    openai_key = body.get("openai_api_key")

    save_vision_config(
        provider=provider,
        model=model,
        gemini_api_key=gemini_key,
        openai_api_key=openai_key,
    )
    return {
        "success": True,
        "message": "Vision AI configuration saved.",
        "config": get_vision_config(),
    }


@app.post("/api/vision/test")
async def vision_test_endpoint(request: Request) -> dict:
    body = await request.json()
    provider = str(body.get("provider", "gemini")).strip().lower()
    api_key = str(body.get("api_key", "")).strip()
    model = str(body.get("model", "")).strip()

    return await test_vision_connection(provider=provider, api_key=api_key, model=model)


@app.post("/api/games/nte/parse_screenshot")
async def parse_nte_screenshot_endpoint(request: Request) -> dict:
    import base64
    from games.nte.parser import parse as parse_nte

    image_bytes = None
    mime_type = "image/png"
    is_demo = False

    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" in content_type:
        form = await request.form()
        uploaded_file = form.get("file")
        if uploaded_file and hasattr(uploaded_file, "read"):
            image_bytes = await uploaded_file.read()
            mime_type = getattr(uploaded_file, "content_type", "image/png") or "image/png"
    else:
        try:
            body = await request.json()
            is_demo = bool(body.get("demo"))
            b64_data = body.get("image", "")
            if b64_data == "demo" or is_demo:
                is_demo = True
            elif b64_data:
                if "," in b64_data:
                    header, b64_part = b64_data.split(",", 1)
                    if "image/" in header:
                        mime_type = header.split(";")[0].replace("data:", "")
                    image_bytes = base64.b64decode(b64_part)
                else:
                    image_bytes = base64.b64decode(b64_data)
        except Exception:
            pass

    # Quick demo testing path
    if is_demo or (image_bytes and len(image_bytes) < 100):
        sample_pulls = generate_sample_demo_pulls()
        normalized = parse_nte(sample_pulls)
        return {
            "success": True,
            "pulls": normalized,
            "total_detected": len(normalized),
            "banner_detected": "Scarborough Fair — Akekuri",
            "confidence": "high (demo)",
            "notes": "Sample Neverness to Everness pulls loaded for interactive review.",
            "provider": "sample_demo",
            "model": "preview",
        }

    if not image_bytes:
        raise HTTPException(status_code=400, detail="No screenshot image provided.")

    # Call Vision AI
    res = await parse_screenshot_image(image_bytes, mime_type=mime_type)
    if not res.get("success"):
        return res

    raw_pulls = res.get("pulls", [])
    normalized = parse_nte(raw_pulls)

    return {
        "success": True,
        "pulls": normalized,
        "total_detected": len(normalized),
        "banner_detected": res.get("banner_detected", "Limited Character"),
        "confidence": res.get("confidence", "high"),
        "notes": res.get("notes", ""),
        "provider": res.get("provider", ""),
        "model": res.get("model", ""),
    }


@app.post("/api/games/nte/save_pulls")
async def save_nte_pulls_endpoint(request: Request) -> dict:
    from games.nte.parser import parse as parse_nte

    body = await request.json()
    raw_pulls = body.get("pulls", [])
    if not raw_pulls or not isinstance(raw_pulls, list):
        raise HTTPException(status_code=400, detail="Missing or invalid pulls list.")

    conn = get_conn()
    parsed_pulls = parse_nte(raw_pulls)
    inserted = upsert_pulls(conn, parsed_pulls)

    return {
        "success": True,
        "saved_count": inserted,
        "total_records": len(parsed_pulls),
        "duplicate_count": len(parsed_pulls) - inserted,
        "message": f"Successfully saved {inserted} pulls to Neverness to Everness history ({len(parsed_pulls) - inserted} duplicates skipped).",
    }


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------

if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
else:
    @app.get("/")
    def index() -> dict:
        return {"message": "Frontend not built yet. Place files in frontend/"}


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host=HOST,
        port=PORT,
        reload=False,
        access_log=True,
    )
