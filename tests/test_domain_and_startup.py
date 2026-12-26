"""
tests/test_domain_and_startup.py
Tests verifying aethertracker.com domain support, CORS/Origin allowlists,
and server runner utilities.
"""
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.config import ALLOWED_HOSTS, ALLOWED_ORIGINS
from backend.server import is_port_available


def test_allowed_hosts_contains_aethertracker():
    """Verify aethertracker.com and subdomains are included in allowed hosts."""
    assert "aethertracker.com" in ALLOWED_HOSTS
    assert "*.aethertracker.com" in ALLOWED_HOSTS
    assert "127.0.0.1" in ALLOWED_HOSTS
    assert "localhost" in ALLOWED_HOSTS


def test_allowed_origins_contains_aethertracker():
    """Verify aethertracker.com origins are included in allowed origins."""
    assert "http://aethertracker.com" in ALLOWED_ORIGINS
    assert "http://aethertracker.com:8000" in ALLOWED_ORIGINS
    assert "https://aethertracker.com" in ALLOWED_ORIGINS


def test_trusted_host_allows_aethertracker():
    """TrustedHostMiddleware must allow aethertracker.com Host header."""
    client = TestClient(app, base_url="http://aethertracker.com")
    res = client.get("/api/health", headers={"host": "aethertracker.com"})
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_trusted_host_allows_aethertracker_with_port():
    """TrustedHostMiddleware must allow aethertracker.com:8000 Host header."""
    client = TestClient(app, base_url="http://aethertracker.com:8000")
    res = client.get("/api/health", headers={"host": "aethertracker.com:8000"})
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_trusted_host_blocks_unauthorized_host():
    """TrustedHostMiddleware must reject unauthorized hosts with 400."""
    client = TestClient(app, base_url="http://evil.com")
    res = client.get("/api/health", headers={"host": "evil.com"})
    assert res.status_code == 400


def test_origin_check_allows_aethertracker_origin():
    """Mutating requests with Origin: http://aethertracker.com must not be blocked by Origin check."""
    client = TestClient(app, base_url="http://aethertracker.com")
    # Call an endpoint with Origin header
    res = client.post(
        "/api/games/unknown_game/refresh",
        headers={"Origin": "http://aethertracker.com"},
    )
    # It should not return 403 Forbidden (cross-origin check), but rather 404 or 400 for unknown game
    assert res.status_code != 403


def test_is_port_available_utility():
    """Verify is_port_available returns a boolean correctly."""
    available = is_port_available("127.0.0.1", 58921)
    assert isinstance(available, bool)
    assert available is True
