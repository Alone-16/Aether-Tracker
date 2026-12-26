"""
games/wuwa/get_link.py
Finds and extracts the Wuthering Waves Convene History URL from local Client.log files.
Applies the byte-level XOR decryption cipher and parses player credentials.
Outputs JSON to stdout for backend/script_runner.py.
"""
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path

# Ensure repo root is on sys.path for backend imports
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_running_guard() -> dict | None:
    """
    HIGHEST PRIORITY SAFETY CHECK:
    Cannot read log files or touch game directories if Wuthering Waves or its launcher is running.
    """
    try:
        from backend.process_check import check_game_running
        is_running, procs, msg, hint = check_game_running("wuwa")
        if is_running:
            return {
                "success": False,
                "game_running": True,
                "running_processes": procs,
                "message": msg,
                "hint": hint,
            }
    except Exception:
        pass
    return None



def decode_xor(data: bytes) -> bytes:
    """XOR cipher for Kuro Games obfuscated Client.log: b ^ (0xA5 if (b & 1) else 0xEF)"""
    return bytes(b ^ (0xA5 if (b & 1) else 0xEF) for b in data)


def find_candidate_logs() -> list[Path]:
    """Return a list of candidate Client.log and debug.log paths sorted by mtime descending."""
    candidates = []

    # Priority paths (including known user installation)
    priority_paths = [
        Path(r"J:\Wuthering Waves\Client\Saved\Logs\Client.log"),
        Path(r"J:\Wuthering Waves\Client\Saved\Logs\debug.log"),
        Path(r"C:\Wuthering Waves\Client\Saved\Logs\Client.log"),
        Path(r"C:\Wuthering Waves\Wuthering Waves Game\Client\Saved\Logs\Client.log"),
        Path(r"C:\Program Files\Wuthering Waves\Wuthering Waves Game\Client\Saved\Logs\Client.log"),
        Path(r"C:\Program Files\Epic Games\WutheringWavesj3oFh\Wuthering Waves Game\Client\Saved\Logs\Client.log"),
        Path(r"D:\Wuthering Waves\Client\Saved\Logs\Client.log"),
        Path(r"D:\Wuthering Waves\Wuthering Waves Game\Client\Saved\Logs\Client.log"),
    ]

    for p in priority_paths:
        if p.is_file():
            candidates.append(p)

    # Check common drives if none found in priority paths
    if not candidates:
        for drive in ["C", "D", "E", "F", "G", "H", "I", "J"]:
            root = Path(f"{drive}:\\")
            if not root.exists():
                continue
            for check in [
                root / "Wuthering Waves" / "Client" / "Saved" / "Logs" / "Client.log",
                root / "Wuthering Waves" / "Wuthering Waves Game" / "Client" / "Saved" / "Logs" / "Client.log",
                root / "Program Files" / "Wuthering Waves" / "Client" / "Saved" / "Logs" / "Client.log",
            ]:
                if check.is_file():
                    candidates.append(check)

    # Sort candidates by modification time (most recent first)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates


def extract_url_from_file(log_path: Path) -> str | None:
    """Reads, decrypts, and searches log file for the convene record URL."""
    try:
        with open(log_path, "rb") as f:
            data = f.read()

        # Decrypt XOR
        decoded_bytes = decode_xor(data)
        text = decoded_bytes.decode("utf-8", errors="ignore")

        # Find convene record URLs
        pattern = r"https://aki-gm-resources[^\s\"'\x00-\x1f\x7f-\xff]+/aki/gacha/index\.html#/record[^\s\"'\x00-\x1f\x7f-\xff]*"
        matches = re.findall(pattern, text)
        if matches:
            return matches[-1]

        # Check for plain text if log wasn't XOR obfuscated
        plain_text = data.decode("utf-8", errors="ignore")
        plain_matches = re.findall(pattern, plain_text)
        if plain_matches:
            return plain_matches[-1]

    except Exception:
        pass
    return None


def main() -> None:
    # ── HIGHEST PRIORITY: Game & Launcher Process Guard ───────────────
    running_err = check_running_guard()
    if running_err:
        print(json.dumps(running_err))
        return

    logs = find_candidate_logs()
    if not logs:
        print(json.dumps({
            "success": False,
            "message": "Wuthering Waves installation or log files not found.",
            "hint": "Please open your Convene History in Wuthering Waves first, or verify the game is installed."
        }))
        return

    url = None
    for log_path in logs:
        extracted = extract_url_from_file(log_path)
        if extracted:
            url = extracted
            break

    if not url:
        print(json.dumps({
            "success": False,
            "message": "Found log files, but no Convene History URL was present.",
            "hint": "Please open your Convene History in-game in Wuthering Waves, then click Refresh again."
        }))
        return

    # Parse query parameters from URL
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
        print(json.dumps({
            "success": False,
            "message": "Convene History URL is missing required parameters.",
            "hint": "Please re-open your Convene History in-game so a fresh token is generated."
        }))
        return

    print(json.dumps({
        "success": True,
        "credentials": {
            "url": url,
            "player_id": player_id,
            "record_id": record_id,
            "svr_id": svr_id,
            "lang": lang,
            "svr_area": svr_area
        }
    }))


if __name__ == "__main__":
    main()
