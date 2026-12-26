"""
tests/test_process_check.py
Unit and integration tests for the highest-priority game process safety guard.
Verifies that when a game or its launcher is running:
- get_running_game_processes accurately identifies running processes
- /api/games/{id}/refresh returns 409 with game_running detail
- Background jobs immediately abort before reading any files
- script_runner raises GameRunningError before executing get_link
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.process_check import (
    check_game_running,
    get_running_game_processes,
    is_game_running,
    set_process_scanner_override,
    set_path_resolver_override,
)
from backend.redact import GameRunningError
import backend.jobs as jobs
from backend.script_runner import run_get_link

client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def cleanup_overrides():
    yield
    set_process_scanner_override(None)
    set_path_resolver_override(None)


def test_process_detection_mocked_wuwa():
    # Mock WuWa running with both game and launcher
    mock_procs = [
        (1001, "explorer.exe"),
        (2001, "Client-Win64-Shipping.exe"),
        (2002, "launcher_main.exe"),
        (3001, "chrome.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    detected = get_running_game_processes("wuwa")
    assert len(detected) == 2
    types = {p["type"] for p in detected}
    assert "game" in types
    assert "launcher" in types

    is_running, procs, msg, hint = check_game_running("wuwa")
    assert is_running is True
    assert "Wuthering Waves" in msg
    assert "launcher_main.exe" in msg
    assert "completely close" in hint


def test_process_detection_mocked_endfield():
    # Mock Endfield launcher running
    mock_procs = [
        (4001, "PlatformProcess.exe"),
        (4002, "notepad.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    detected = get_running_game_processes("endfield")
    assert len(detected) == 1
    assert detected[0]["name"] == "PlatformProcess.exe"
    assert detected[0]["type"] == "launcher"

    is_running, procs, msg, hint = check_game_running("endfield")
    assert is_running is True
    assert "Arknights: Endfield launcher is currently running" in msg


def test_game_not_running():
    mock_procs = [
        (1001, "explorer.exe"),
        (1002, "code.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    assert is_game_running("wuwa") is False
    assert is_game_running("endfield") is False

    is_running, procs, msg, hint = check_game_running("wuwa")
    assert is_running is False
    assert len(procs) == 0


def test_api_check_running_endpoint():
    mock_procs = [
        (9999, "Wuthering Waves.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    res = client.get("/api/games/wuwa/check_running")
    assert res.status_code == 200
    data = res.json()
    assert data["is_running"] is True
    assert len(data["running_processes"]) == 1
    assert data["running_processes"][0]["name"] == "Wuthering Waves.exe"
    assert "completely close" in data["hint"]


def test_api_refresh_rejected_when_game_running():
    mock_procs = [
        (8888, "Client-Win64-Shipping.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    res = client.post("/api/games/wuwa/refresh")
    assert res.status_code == 409
    body = res.json()
    detail = body["detail"]
    assert detail["code"] == "game_running"
    assert "running" in detail["message"]
    assert "Client-Win64-Shipping.exe" in detail["message"]
    assert len(detail["running_processes"]) == 1


def test_script_runner_blocks_subprocess_when_game_running():
    mock_procs = [
        (7777, "launcher_main.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    with pytest.raises(GameRunningError) as exc_info:
        run_get_link("wuwa")

    err = exc_info.value
    assert "running" in str(err)
    assert len(err.running_processes) == 1
    assert err.running_processes[0]["name"] == "launcher_main.exe"


def test_jobs_refresh_blocks_and_records_failed_state():
    mock_procs = [
        (6666, "Endfield.exe"),
    ]
    set_process_scanner_override(lambda: mock_procs)

    job = jobs.JobState(job_id="test-job-guard", game_id="endfield", state="running")
    jobs._run_refresh_sync(job)

    assert job.state == "failed"
    assert job.stage == "game_running"
    assert job.game_running is True
    assert len(job.running_processes) == 1
    assert job.running_processes[0]["name"] == "Endfield.exe"
    assert "completely close" in job.hint
