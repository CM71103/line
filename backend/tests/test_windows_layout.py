"""Exact window grids for 'open 4 browsers' and 'side by side'."""
import asyncio

from app import windows_layout


def test_grid_shapes():
    assert windows_layout.grid(1) == (1, 1)
    assert windows_layout.grid(2) == (2, 1)
    assert windows_layout.grid(3) == (3, 1)
    assert windows_layout.grid(4) == (2, 2)
    assert windows_layout.grid(6) == (3, 2)
    assert windows_layout.grid(9) == (3, 3)


def test_tools_are_listed_for_the_pc_only():
    from app import devices
    from app.mcp_tools import mcp
    specs = {t.name for t in asyncio.run(mcp.list_tools())}
    assert "open_windows_side_by_side" in specs and "arrange_windows" in specs
    assert {"open_windows_side_by_side", "arrange_windows"} <= devices.PC_TOOLS


def test_tile_intent_fast_path():
    from app.tile_intent import parse
    assert parse("open 4 browsers") == {"count": 4, "urls": [], "browser": ""}
    assert parse("open four brave windows")["browser"] == "brave"
    assert parse("open youtube, gmail, maps and github side by side")["count"] == 4
    assert parse("split my screen into 4")["count"] == 4
    assert parse("open 3 browsers on my phone") is None
    assert parse("open youtube") is None
    assert parse("open 4 browsers with my favourite stuff") is None


def test_open_app_parse_and_match(monkeypatch):
    from app import app_launch as a
    monkeypatch.setattr(a, "_apps", [{"name": "Adobe Premiere Pro 2023", "id": "x\\Premiere.exe"},
                                     {"name": "Camera", "id": "Microsoft.WindowsCamera!App"},
                                     {"name": "Calendar", "id": "cal!App"}, {"name": "Uninstall Premiere", "id": "u"}])
    monkeypatch.setattr(a, "_loaded_at", 9e18)
    assert a.parse("open premiere pro") == "premiere pro"
    assert a.find("premiere pro")["name"] == "Adobe Premiere Pro 2023"
    assert a.find("premiere")["name"] == "Adobe Premiere Pro 2023"
    assert a.find("webcam")["name"] == "Camera"
    assert a.parse("open youtube") is None and a.parse("open 4 browsers") is None
    assert a.parse("open zomato on my phone") is None
    assert a.find("photoshop") is None
