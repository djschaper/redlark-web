import json
import pathlib

import pytest

from redlark import welcome

FIXTURES = pathlib.Path(__file__).resolve().parents[2] / "shared" / "fixtures"


@pytest.fixture
def fixtures() -> pathlib.Path:
    return FIXTURES


@pytest.fixture
def chord_cases():
    return json.loads((FIXTURES / "chords.json").read_text())


@pytest.fixture
def reasons_xml(fixtures):
    return (fixtures / "songs" / "10,000 Reasons (Bless The Lord)").read_bytes()


@pytest.fixture(autouse=True)
def _no_welcome_song(request, monkeypatch):
    """Sign-up gives a new library a sample song. Tests count songs from an empty library, so it's
    left out unless a test is marked ``welcome_song``."""
    if request.node.get_closest_marker("welcome_song") is None:
        monkeypatch.setattr(welcome, "add_welcome_song", lambda db, library_id: None)
