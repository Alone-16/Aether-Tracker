"""
tests/test_capabilities.py
Tests for the /api/capabilities contract, /api/d1/preview, and secret redaction.
"""
from fastapi.testclient import TestClient

from backend.main import app
from backend.redact import _sanitize

client = TestClient(app, base_url="http://127.0.0.1")


def test_capabilities_local_contract():
    res = client.get("/api/capabilities")
    assert res.status_code == 200
    data = res.json()
    assert data["mode"] == "local"
    assert data["read_only"] is False
    assert data["can_refresh"] is True
    assert data["can_sync_push"] is True
    assert data["schema_version"] == 2
    raw = res.text.lower()
    assert "sync_token" not in raw
    assert "api_token" not in raw
    assert "bearer " not in raw


def test_d1_preview_endpoint():
    res = client.post("/api/d1/preview", json={"full": False})
    assert res.status_code == 200
    data = res.json()
    assert "to_upsert" in data
    assert "to_delete" in data
    assert "bytes_estimate" in data
    assert "games_breakdown" in data
    assert data["mode"] == "delta"


def test_redact_scrubs_bearer_and_sync_tokens():
    s = "Authorization: Bearer super_secret_token_value CF_SYNC_TOKEN=abc12345"
    out = _sanitize(s)
    assert "super_secret_token_value" not in out
    assert "abc12345" not in out
    assert "<REDACTED>" in out
