"""
games/nte/fetch.py
Neverness to Everness does not support webview URL link history export.
Pulls are imported via Screenshot AI parsing or JSON/CSV backup restore.
"""
from backend.redact import FetchError


def fetch(
    credentials: dict,
    on_progress=None,
    known_keys=None,
) -> list[dict]:
    """
    Neverness to Everness does not provide a webview link or web API.
    Raises FetchError explaining screenshot parsing usage.
    """
    raise FetchError(
        "Neverness to Everness does not have a webview link or link-based API. "
        "Please use the 'Upload Screenshot (AI Scan)' button on the Neverness to Everness page to import your history."
    )
