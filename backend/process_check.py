"""
backend/process_check.py
Process detection and safety guard for games and launchers.

HIGHEST PRIORITY SECURITY & SAFETY RULE:
When any game requires reading files inside the game folder or launcher directory to update,
it MUST NOT read the file or do anything if the game or launcher is currently running.
The operation is blocked immediately and the user is alerted to close the game and launcher completely.
"""
import ctypes
import json
import logging
import os
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, Optional

from backend.plugin_loader import get_plugin

logger = logging.getLogger(__name__)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


# Built-in fallback rules if not specified in plugin metadata
DEFAULT_GAME_PROCESS_RULES: dict[str, dict[str, Any]] = {
    "wuwa": {
        "name": "Wuthering Waves",
        "reads_local_files": True,
        "game_processes": [
            "client-win64-shipping.exe",
            "wuthering waves.exe",
            "wutheringwaves.exe",
            "client.exe",
            "aki-win64-shipping.exe",
        ],
        "launcher_processes": [
            "launcher_main.exe",
            "launcher.exe",
            "kr_launcher.exe",
            "wuthering waves launcher.exe",
            "kuro_launcher.exe",
            "kurogameslauncher.exe",
        ],
        "path_keywords": ["wuthering waves", "kuro"],
    },
    "endfield": {
        "name": "Arknights: Endfield",
        "reads_local_files": True,
        "game_processes": [
            "endfield.exe",
            "gryphline.exe",
        ],
        "launcher_processes": [
            "platformprocess.exe",
            "endfieldlauncher.exe",
            "platform.exe",
        ],
        "path_keywords": ["platformprocess", "endfield", "gryphline"],
    },
    "silver_palace": {
        "name": "Silver Palace",
        "reads_local_files": True,
        "game_processes": [
            "silverpalaceclient-win64-shipping.exe",
            "silverpalaceclient.exe",
            "silverpalace.exe",
        ],
        "launcher_processes": [
            "silverpalacelauncherglobal.exe",
            "silverpalacelauncher.exe",
        ],
        "path_keywords": ["silver palace", "silverpalace", "silverpalacelauncher"],
    },
}

# Pluggable process scanner for testing/mocking
_process_scanner_override: Optional[Callable[[], list[tuple[int, str]]]] = None
_path_resolver_override: Optional[Callable[[int], Optional[str]]] = None


def set_process_scanner_override(func: Optional[Callable[[], list[tuple[int, str]]]]) -> None:
    """Override process scanner for unit tests."""
    global _process_scanner_override
    _process_scanner_override = func


def set_path_resolver_override(func: Optional[Callable[[int], Optional[str]]]) -> None:
    """Override path resolver for unit tests."""
    global _path_resolver_override
    _path_resolver_override = func


def get_system_processes() -> list[tuple[int, str]]:
    """
    Returns list of (pid, exe_name) for all currently running processes.
    Uses Windows Toolhelp32Snapshot via ctypes for high-performance in-memory lookup.
    """
    if _process_scanner_override is not None:
        return _process_scanner_override()

    if sys.platform != "win32":
        return []

    try:
        kernel32 = ctypes.windll.kernel32
        hSnapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if hSnapshot in (-1, 0, None):
            return []

        pe = PROCESSENTRY32()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
        procs: list[tuple[int, str]] = []

        try:
            if kernel32.Process32FirstW(hSnapshot, ctypes.byref(pe)):
                while True:
                    procs.append((pe.th32ProcessID, pe.szExeFile))
                    if not kernel32.Process32NextW(hSnapshot, ctypes.byref(pe)):
                        break
        finally:
            kernel32.CloseHandle(hSnapshot)

        return procs
    except Exception as e:
        logger.warning("Error enumerating processes via ctypes: %s", e)
        return []


def get_process_image_path(pid: int) -> Optional[str]:
    """
    Queries full executable path for a process ID on Windows.
    """
    if _path_resolver_override is not None:
        return _path_resolver_override(pid)

    if sys.platform != "win32":
        return None

    try:
        kernel32 = ctypes.windll.kernel32
        hProc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not hProc:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(hProc, 0, buf, ctypes.byref(size)):
                return buf.value
        finally:
            kernel32.CloseHandle(hProc)
    except Exception:
        pass
    return None


def get_game_process_rule(game_id: str) -> dict[str, Any]:
    """
    Combines default process rules with any game-specific rules defined in game.json.
    """
    defaults = DEFAULT_GAME_PROCESS_RULES.get(game_id, {
        "name": game_id,
        "reads_local_files": False,
        "game_processes": [],
        "launcher_processes": [],
        "path_keywords": [],
    }).copy()

    try:
        plugin = get_plugin(game_id)
        if plugin and plugin.meta:
            meta = plugin.meta
            if "name" in meta:
                defaults["name"] = meta["name"]
            if "reads_local_files_for_update" in meta:
                defaults["reads_local_files"] = bool(meta["reads_local_files_for_update"])
            if "process_rules" in meta and isinstance(meta["process_rules"], dict):
                p_rules = meta["process_rules"]
                if "game_processes" in p_rules:
                    defaults["game_processes"] = p_rules["game_processes"]
                if "launcher_processes" in p_rules:
                    defaults["launcher_processes"] = p_rules["launcher_processes"]
                if "path_keywords" in p_rules:
                    defaults["path_keywords"] = p_rules["path_keywords"]
    except Exception as e:
        logger.debug("Failed reading plugin metadata for %s: %s", game_id, e)

    return defaults


def game_reads_local_files(game_id: str) -> bool:
    """
    Returns True if the game needs to read files inside the game/launcher folder to update.
    """
    rule = get_game_process_rule(game_id)
    return bool(rule.get("reads_local_files", False))


def get_running_game_processes(game_id: str) -> list[dict[str, Any]]:
    """
    Checks if any game or launcher process is running for the given game_id.
    Matches against:
    1. Exact executable name (case-insensitive) in game_processes.
    2. Exact executable name in launcher_processes.
    3. Exe path containing path_keywords for generic launcher/client executables.
    
    Returns a list of dicts:
    [
        {
            "pid": int,
            "name": str,
            "type": "game" | "launcher",
            "label": str,
            "path": str,
        }
    ]
    """
    rule = get_game_process_rule(game_id)
    game_exes = {e.lower() for e in rule.get("game_processes", [])}
    launcher_exes = {e.lower() for e in rule.get("launcher_processes", [])}
    path_keywords = [k.lower() for k in rule.get("path_keywords", [])]

    if not game_exes and not launcher_exes and not path_keywords:
        return []

    procs = get_system_processes()
    detected: list[dict[str, Any]] = []

    for pid, exe_name in procs:
        exe_lower = exe_name.lower()
        is_game = exe_lower in game_exes
        is_launcher = exe_lower in launcher_exes
        proc_path = None

        if not (is_game or is_launcher):
            # Check path keyword for generic executables like launcher.exe or client.exe
            if any(term in exe_lower for term in ("launcher", "client", "game", "main")):
                proc_path = get_process_image_path(pid)
                if proc_path and any(kw in proc_path.lower() for kw in path_keywords):
                    is_launcher = True
        else:
            proc_path = get_process_image_path(pid)

        if is_game or is_launcher:
            p_type = "game" if is_game else "launcher"
            label = f"{rule['name']} (Game)" if is_game else f"{rule['name']} (Launcher)"
            detected.append({
                "pid": pid,
                "name": exe_name,
                "type": p_type,
                "label": label,
                "path": proc_path or "",
            })

    return detected


def is_game_running(game_id: str) -> bool:
    """Returns True if any game or launcher process is running."""
    return len(get_running_game_processes(game_id)) > 0


def check_game_running(game_id: str) -> tuple[bool, list[dict[str, Any]], str, str]:
    """
    High-level safety check.
    Returns:
    (is_running, processes, message, hint)
    """
    procs = get_running_game_processes(game_id)
    rule = get_game_process_rule(game_id)
    game_name = rule.get("name", game_id)

    if not procs:
        return (False, [], "", "")

    proc_names = ", ".join(dict.fromkeys(p["name"] for p in procs))
    has_launcher = any(p["type"] == "launcher" for p in procs)
    has_game = any(p["type"] == "game" for p in procs)

    if has_game and has_launcher:
        target_desc = f"{game_name} and its launcher are currently running"
    elif has_launcher:
        target_desc = f"{game_name} launcher is currently running"
    else:
        target_desc = f"{game_name} is currently running"

    message = f"Cannot update while game is running: {target_desc} ({proc_names})."
    hint = (
        f"Aether Tracker cannot read files inside the game folder while {game_name} is running. "
        f"You must completely close {game_name} and its launcher before updating."
    )
    return (True, procs, message, hint)
