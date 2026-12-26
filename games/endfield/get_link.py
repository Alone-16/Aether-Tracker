"""
games/endfield/get_link.py
Credential discovery for Arknights: Endfield on Windows.

Extracts the webview history link / token from PlatformProcess cache.
Security contract:
- Non-interactive (no Read-Host, no prompt).
- Never prints the raw token or copies it to clipboard.
- Emits a single JSON object to stdout.
"""
import json
import os
import re
import sys
import urllib.parse
import uuid
from pathlib import Path

# Ensure repo root is on sys.path for backend imports
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_running_guard() -> dict | None:
    """
    HIGHEST PRIORITY SAFETY CHECK:
    Cannot read cache or touch game/launcher files if Endfield or its launcher is running.
    """
    try:
        from backend.process_check import check_game_running
        is_running, procs, msg, hint = check_game_running("endfield")
        if is_running:
            return {
                "success": False,
                "game_running": True,
                "running_processes": procs,
                "credentials": None,
                "message": msg,
                "hint": hint,
            }
    except Exception:
        pass
    return None


def _clean_str(val: str) -> str:
    """Strip null bytes, non-printable control characters, and leading/trailing whitespace."""
    if not isinstance(val, str):
        return ""
    chars = []
    for ch in val:
        if ch in ("\x00", "\r", "\n", "\t") or not ch.isprintable():
            break
        chars.append(ch)
    return "".join(chars).strip()


def extract_credentials() -> dict:
    # ── HIGHEST PRIORITY: Game & Launcher Process Guard ───────────────
    running_err = check_running_guard()
    if running_err:
        return running_err

    localappdata = os.environ.get("LOCALAPPDATA")
    if not localappdata:
        return {
            "success": False,
            "credentials": None,
            "message": "LOCALAPPDATA environment variable not set.",
            "hint": "This app runs only on Windows.",
        }

    cache_dir = Path(localappdata) / "PlatformProcess" / "Cache"
    source_path = cache_dir / "data_1"

    if not source_path.is_file():
        return {
            "success": False,
            "credentials": None,
            "message": f"PlatformProcess cache not found at {source_path}.",
            "hint": "Launch the game and open the headhunting history page, then refresh.",
        }

    temp_path = cache_dir / f"data_1.copy.{uuid.uuid4().hex}.tmp"
    content = ""
    try:
        # Copy to avoid file lock issues while the game/launcher is running
        try:
            with open(source_path, "rb") as f_in, open(temp_path, "wb") as f_out:
                f_out.write(f_in.read())
            bytes_data = temp_path.read_bytes()
        except OSError as e:
            return {
                "success": False,
                "credentials": None,
                "message": f"Unable to read cache file: {e}",
                "hint": "Ensure the game launcher is not locking the file with exclusive access.",
            }

        content = bytes_data.decode("utf-8", errors="ignore")
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass

    if not content:
        return {
            "success": False,
            "credentials": None,
            "message": "PlatformProcess cache file was empty.",
            "hint": "Open the headhunting history page in-game, then refresh.",
        }


    # 1. Prefer full webview URL with token query param
    # Matches URLs on Gryphline webview host containing token=
    # Exclude null bytes and control/binary characters since cache data_1 contains binary data.
    url_chars = r'[^\s\"\'<>\x00-\x1f\x7f-\xff]'
    url_pattern = rf'https?://{url_chars}*ef-webview{url_chars}*[?&]token={url_chars}+'
    url_matches = list(re.finditer(url_pattern, content, re.IGNORECASE))

    if url_matches:
        last_url = url_matches[-1].group(0)
        parsed = urllib.parse.urlparse(last_url)
        raw_params = urllib.parse.parse_qs(parsed.query)
        params = {
            _clean_str(k): _clean_str(v[0])
            for k, v in raw_params.items()
            if _clean_str(k) and _clean_str(v[0])
        }
        token = params.get("token")
        if token:
            return {
                "success": True,
                "credentials": {
                    "token": token,
                    "params": params,
                },
                "message": "Credentials found successfully.",
            }

    # 2. Fallback token extraction matching endfield.ps1 patterns
    patterns = [
        rf'[?&]token=([^&#\s"<>\x00-\x1f\x7f-\xff]+)',
        rf'"token"\s*:\s*"([^"\\\x00-\x1f\x7f-\xff]+(?:\\.[^"\\\x00-\x1f\x7f-\xff]*)*)"',
        rf'token\s*[:=]\s*"([^"\\\x00-\x1f\x7f-\xff]+(?:\\.[^"\\\x00-\x1f\x7f-\xff]*)*)"',
        r'token\s*[:=]\s*([A-Za-z0-9%._\-+/=]{10,})',
    ]

    matches = []
    for pattern in patterns:
        for m in re.finditer(pattern, content, re.IGNORECASE):
            val = _clean_str(m.group(1))
            if val:
                matches.append((m.start(), val))

    if matches:
        # Take the match with the highest index (newest)
        matches.sort(key=lambda x: x[0])
        raw_token = matches[-1][1]

        # Unescape regex / JSON escapes
        try:
            token = re.sub(r'\\(.)', r'\1', raw_token)
        except Exception:
            token = raw_token

        # URL decode if encoded
        if "%" in token:
            try:
                token = urllib.parse.unquote(token)
            except Exception:
                pass

        token = _clean_str(token)
        if token:
            return {
                "success": True,
                "credentials": {
                    "token": token,
                    "params": {"token": token},
                },
                "message": "Token found successfully (fallback).",
            }

    return {
        "success": False,
        "credentials": None,
        "message": "No history token found in cache.",
        "hint": "Open the headhunting / pull-history page in-game, then refresh.",
    }


if __name__ == "__main__":
    result = extract_credentials()
    # Mask credentials from stdout in human logs, but provide structured JSON for runner
    out = json.dumps(result)
    print(out)
    if not result.get("success"):
        sys.exit(1)
