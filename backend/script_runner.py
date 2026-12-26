"""
backend/script_runner.py
Safe subprocess wrapper for games/<id>/get_link.py.

Security contract:
- Only runs scripts from the *known* plugin set (validated by plugin_loader).
- Path is constructed from the plugin's own game_dir, NEVER from user input.
- Uses subprocess.run with a hardcoded arg list (no shell=True).
- CREATE_NO_WINDOW so no CMD flashes on Windows.
- Returns a dict matching the get_link contract; never exposes raw output.
"""
import json
import logging
import subprocess
import sys
from typing import Optional

from backend.plugin_loader import get_plugin
from backend.process_check import check_game_running
from backend.redact import CredentialError, GameRunningError

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30


def run_get_link(game_id: str) -> dict:
    """
    Run games/<game_id>/get_link.py as a subprocess.
    Returns the parsed JSON dict from stdout.
    Raises GameRunningError if the game/launcher is running.
    Raises CredentialError with a sanitized message on other failures.
    """
    # ── HIGHEST PRIORITY CHECK: Game & Launcher Process Guard ──────────
    is_running, procs, msg, hint = check_game_running(game_id)
    if is_running:
        raise GameRunningError(msg, hint=hint, running_processes=procs, game_id=game_id)

    plugin = get_plugin(game_id)
    if plugin is None:
        raise CredentialError(f"Unknown game: {game_id!r}")

    script_path = plugin.get_link_path
    if not script_path.is_file():
        raise CredentialError(
            f"No get_link.py found for {game_id}.",
            hint="This game's credential script is not installed.",
        )

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW

    try:
        result = subprocess.run(
            [sys.executable, str(script_path)],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired:
        raise CredentialError(
            f"Credential script for {game_id} timed out after {TIMEOUT_SECONDS}s.",
            hint="Check that the game's process isn't hanging.",
        )
    except OSError as exc:
        # OSError messages don't contain secrets
        raise CredentialError(
            f"Failed to launch credential script for {game_id}: {exc}",
        )

    if result.returncode != 0:
        # Log stderr (sanitized) for debugging, but don't expose to frontend
        stderr_preview = (result.stderr or "")[:500]
        logger.warning("get_link.py for %s exited %d: %s", game_id, result.returncode, stderr_preview)

    stdout = result.stdout.strip()
    if not stdout:
        raise CredentialError(
            f"Credential script for {game_id} produced no output.",
            hint="Open the pull-history page in-game, then refresh.",
        )

    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        raise CredentialError(
            f"Credential script for {game_id} returned invalid JSON.",
        )

    if not isinstance(data, dict):
        raise CredentialError(
            f"Credential script for {game_id} returned unexpected data type.",
        )

    # Propagate hint from the script itself
    hint: Optional[str] = data.get("hint")

    if data.get("game_running"):
        raise GameRunningError(
            data.get("message") or "Game or launcher is currently running.",
            hint=hint,
            running_processes=data.get("running_processes"),
            game_id=game_id,
        )

    if not data.get("success"):
        msg = data.get("message") or "Credential retrieval failed."
        raise CredentialError(msg, hint=hint)

    credentials = data.get("credentials")
    if not credentials or not isinstance(credentials, dict):
        raise CredentialError(
            f"Credential script for {game_id} returned no credentials.",
            hint=hint,
        )

    # IMPORTANT: credentials are returned to the caller (jobs.py) but are
    # never logged, stored in the DB, or sent to the frontend.
    return {"credentials": credentials, "hint": hint}
