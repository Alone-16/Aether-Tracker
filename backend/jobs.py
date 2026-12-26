"""
backend/jobs.py
Background refresh job registry.
- One refresh job per game at a time (per-game asyncio.Lock).
- Runs in threadpool (asyncio.to_thread) to avoid blocking the event loop.
- Stages: finding_credentials → fetching → parsing → saving → done | failed
- Credentials stay in local vars; never stored or returned to frontend.
"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from backend.db import get_conn, log_refresh_finish, log_refresh_start, upsert_pulls
from backend.plugin_loader import get_plugin
from backend.process_check import check_game_running
from backend.redact import (
    CredentialError,
    FetchError,
    GachaTrackerError,
    GameRunningError,
    ParseError,
)
from backend.script_runner import run_get_link

logger = logging.getLogger(__name__)


@dataclass
class JobState:
    job_id: str
    game_id: str
    custom_credentials: Optional[dict] = None
    state: str = "pending"      # pending | running | done | failed
    stage: str = ""             # human-readable current stage
    message: str = ""
    hint: Optional[str] = None
    new_pulls: int = 0
    error: Optional[str] = None
    game_running: bool = False
    running_processes: list = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None


# Registry: game_id -> JobState
_jobs: dict[str, JobState] = {}
_locks: dict[str, asyncio.Lock] = {}


def _get_lock(game_id: str) -> asyncio.Lock:
    if game_id not in _locks:
        _locks[game_id] = asyncio.Lock()
    return _locks[game_id]


def get_job_state(game_id: str) -> Optional[JobState]:
    return _jobs.get(game_id)


def is_running(game_id: str) -> bool:
    job = _jobs.get(game_id)
    return job is not None and job.state == "running"


def _run_refresh_sync(job: JobState) -> None:
    """
    Runs the full refresh pipeline synchronously (called via asyncio.to_thread).
    Credentials are kept in local variables only; never returned or stored.
    """
    conn = get_conn()
    started_ts = int(time.time() * 1000)
    log_id = log_refresh_start(conn, job.game_id, started_ts)

    try:
        plugin = get_plugin(job.game_id)
        if plugin is None:
            raise GachaTrackerError(f"Plugin not found: {job.game_id}")

        # ── HIGHEST PRIORITY CHECK: Game & Launcher Process Guard ──────────
        if not job.custom_credentials:
            is_running, procs, msg, hint = check_game_running(job.game_id)
            if is_running:
                raise GameRunningError(msg, hint=hint, running_processes=procs, game_id=job.game_id)

        # ── Stage 1: Credentials ──────────────────────────────────────────
        if job.custom_credentials:
            credentials = job.custom_credentials
            job.stage = "fetching"
            job.message = "Using provided credentials…"
            logger.info("[%s] Using custom credentials", job.game_id)
        else:
            job.stage = "finding_credentials"
            job.message = "Looking for credentials…"
            logger.info("[%s] Stage: finding_credentials", job.game_id)

            cred_result = run_get_link(job.game_id)
            credentials: dict = cred_result["credentials"]
        # credentials are in a local var; never logged, stored, or returned

        # ── Stage 2: Fetch ───────────────────────────────────────────────
        job.stage = "fetching"
        job.message = "Fetching pull history…"
        logger.info("[%s] Stage: fetching", job.game_id)

        # Build known_state for incremental refresh
        cursor = conn.execute(
            """SELECT endpoint, MAX(CAST(dedup_key AS INTEGER)) as max_key
               FROM pulls WHERE game=?
               GROUP BY endpoint""",
            (job.game_id,),
        )
        known_state: dict[str, Any] = {
            r["endpoint"]: r["max_key"] for r in cursor.fetchall() if r["max_key"] is not None
        }

        def progress_cb(message: str) -> None:
            job.message = message

        raw_records: list[dict] = plugin.fetch_module.fetch(
            credentials, known_state, progress_cb
        )
        job.message = f"Fetched {len(raw_records)} raw records"

        # ── Stage 3: Parse ───────────────────────────────────────────────
        job.stage = "parsing"
        job.message = "Parsing records…"
        logger.info("[%s] Stage: parsing (%d raw)", job.game_id, len(raw_records))

        normalized: list[Any] = plugin.parser_module.parse(raw_records)

        # Convert NormalizedPull objects to dicts for DB insertion
        records_for_db = []
        for np in normalized:
            d = np if isinstance(np, dict) else np.__dict__ if hasattr(np, "__dict__") else dict(np)
            records_for_db.append(d)

        # ── Stage 4: Save ────────────────────────────────────────────────
        job.stage = "saving"
        job.message = "Saving to database…"
        logger.info("[%s] Stage: saving (%d records)", job.game_id, len(records_for_db))

        new_count = upsert_pulls(conn, records_for_db)
        job.new_pulls = new_count

        # ── Done ──────────────────────────────────────────────────────────
        job.state = "done"
        job.stage = "done"
        job.message = f"Done. {new_count} new pull(s) added."
        finished_ts = int(time.time() * 1000)
        log_refresh_finish(conn, log_id, finished_ts, "done", new_count, job.message)
        logger.info("[%s] Refresh done: %d new pulls", job.game_id, new_count)

        if new_count > 0:
            try:
                from backend.d1_sync import auto_sync_d1_in_background
                auto_sync_d1_in_background(game_id=job.game_id)
            except Exception as e:
                logger.debug("D1 auto-sync notice: %s", e)

    except GameRunningError as exc:
        job.state = "failed"
        job.stage = "game_running"
        job.error = str(exc)
        job.hint = exc.hint
        job.message = str(exc)
        job.game_running = True
        job.running_processes = exc.running_processes
        _finish_failed(conn, log_id, job)

    except CredentialError as exc:
        job.state = "failed"
        job.stage = "failed"
        job.error = str(exc)
        job.hint = exc.hint
        job.message = str(exc)
        _finish_failed(conn, log_id, job)

    except FetchError as exc:
        job.state = "failed"
        job.stage = "failed"
        job.error = str(exc)
        job.hint = exc.hint
        job.message = str(exc)
        _finish_failed(conn, log_id, job)

    except ParseError as exc:
        job.state = "failed"
        job.stage = "failed"
        job.error = str(exc)
        job.message = str(exc)
        _finish_failed(conn, log_id, job)

    except Exception as exc:
        # Unknown error — log detail server-side, return generic message to UI
        logger.exception("[%s] Unexpected error during refresh", job.game_id)
        job.state = "failed"
        job.stage = "failed"
        job.error = "An unexpected error occurred. Check the server logs for details."
        job.message = job.error
        _finish_failed(conn, log_id, job)

    finally:
        job.finished_at = time.time()


def _finish_failed(conn: Any, log_id: int, job: JobState) -> None:
    finished_ts = int(time.time() * 1000)
    log_refresh_finish(conn, log_id, finished_ts, "failed", 0, job.message)
    logger.error("[%s] Refresh failed: %s", job.game_id, job.message)


async def start_refresh(game_id: str, custom_credentials: Optional[dict] = None) -> Optional[str]:
    """
    Start a background refresh for game_id.
    Returns job_id, or None if already running (caller should 409).
    """
    lock = _get_lock(game_id)

    if lock.locked():
        return None  # already running

    job_id = f"{game_id}-{int(time.time())}"
    job = JobState(job_id=job_id, game_id=game_id, custom_credentials=custom_credentials, state="running")
    _jobs[game_id] = job

    async def _run() -> None:
        async with lock:
            await asyncio.to_thread(_run_refresh_sync, job)

    asyncio.create_task(_run())
    return job_id
