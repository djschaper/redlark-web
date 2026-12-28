"""Which screens the pull request Screenshots check captures (scripts/screenshots.py)."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "screenshots", Path(__file__).resolve().parents[1] / "scripts" / "screenshots.py"
)
screenshots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screenshots)


def test_screens_line_picks_screens_by_name():
    named = screenshots.screens_named("Fixes the header.\n\nScreens: header, nonsense\n")
    assert named == {"header"}
    keep = screenshots.screen_filter(["frontend/src/main.ts"], named)
    assert keep("header") and not keep("set")


def test_screens_none_captures_nothing():
    named = screenshots.screens_named("Server only.\n\nScreens: none\n")
    assert named == set()
    keep = screenshots.screen_filter(["frontend/src/main.ts"], named)
    assert not any(keep(name) for name in screenshots.SCREENS)


def test_no_screens_line_goes_by_changed_files():
    assert screenshots.screens_named("Nothing about screens here.") is None
    keep = screenshots.screen_filter(["frontend/src/main.ts"], None)
    assert keep("set")  # main.ts is on every screen
