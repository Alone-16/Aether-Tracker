"""
backend/redact.py
Logging filter and exception wrappers that strip secrets from log output.

Rules:
- Strip query-string parameters (everything after '?')
- Strip token=, authkey=, Authorization header values
- httpx exceptions include the full URL in str(e); NEVER log those directly.
  Wrap them with FetchError which carries a sanitized message.
"""
import logging
import re
from typing import Optional

# ---------------------------------------------------------------------------
# Patterns that must never appear in logs
# ---------------------------------------------------------------------------
_SECRET_PATTERNS = [
    re.compile(r'(?i)(bearer)\s+\S+'),
    re.compile(r'(?i)(token|authkey|authorization|cf_sync_token|cf_api_token|sync_api_token|api_key)\s*[=:]\s*\S+'),
    re.compile(r'\?[^\s]*'),          # strip full query strings
    re.compile(r'#[^\s]*'),           # strip URL fragments (WuWa embeds creds in fragment)
]


def _sanitize(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        def _repl(m: re.Match) -> str:
            s = m.group(0)
            if '=' in s:
                return s.split('=', 1)[0] + '=<REDACTED>'
            if s.lower().startswith('bearer '):
                return 'Bearer <REDACTED>'
            if ':' in s:
                return s.split(':', 1)[0] + ': <REDACTED>'
            return '<REDACTED>'
        text = pat.sub(_repl, text)
    return text


def _sanitize_arg(val: object) -> object:
    if isinstance(val, (int, float, bool, type(None))):
        return val
    if isinstance(val, str):
        return _sanitize(val)
    return _sanitize(str(val))


class RedactingFilter(logging.Filter):
    """Attach to every handler to scrub secrets from log records."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        record.msg = _sanitize(str(record.msg))
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: _sanitize_arg(v) for k, v in record.args.items()}
            elif isinstance(record.args, (tuple, list)):
                record.args = tuple(_sanitize_arg(a) for a in record.args)
        return True


# ---------------------------------------------------------------------------
# Safe exception types
# ---------------------------------------------------------------------------

class GachaTrackerError(Exception):
    """Base for all application errors."""
    def __init__(self, message: str, hint: Optional[str] = None):
        super().__init__(message)
        self.hint = hint


class CredentialError(GachaTrackerError):
    """Raised when credentials cannot be found or are invalid."""


class FetchError(GachaTrackerError):
    """
    Raised instead of propagating raw httpx exceptions.
    The `message` must be a sanitized string (no URLs, no tokens).
    """


class ParseError(GachaTrackerError):
    """Raised when API response cannot be parsed."""


class PluginError(GachaTrackerError):
    """Raised for plugin contract violations."""


class GameRunningError(GachaTrackerError):
    """
    Raised when a game or its launcher is running and local files cannot be read.
    Highest priority safety rule: Aborts file reading/updating immediately.
    """
    def __init__(
        self,
        message: str,
        hint: Optional[str] = None,
        running_processes: Optional[list] = None,
        game_id: Optional[str] = None,
    ):
        super().__init__(message, hint)
        self.running_processes = running_processes or []
        self.game_id = game_id

