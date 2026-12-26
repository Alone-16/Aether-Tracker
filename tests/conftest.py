# tests/conftest.py
"""
Copy reference/*.json files into tests/fixtures/ before running tests.
Fixtures are checked into version control (they contain no secrets).
"""
import pytest
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent


@pytest.fixture
def fixture_path():
    return FIXTURES
