import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'remote-script', 'ClaudeBridge'))
import plugin_scanner


def test_scan_ni_presets_returns_list(tmp_path):
    ni_dir = tmp_path / "Native Instruments" / "Massive"
    ni_dir.mkdir(parents=True)
    (ni_dir / "Bass Wobble.nmsv").write_text("")
    (ni_dir / "Soft Pad.nmsv").write_text("")
    (ni_dir / "not-a-preset.txt").write_text("")

    results = plugin_scanner.scan_ni_presets("Massive", search_dirs=[str(tmp_path)])
    names = [r["name"] for r in results]
    assert "Bass Wobble" in names
    assert "Soft Pad" in names
    assert "not-a-preset" not in names


def test_scan_ni_presets_filters_by_query(tmp_path):
    ni_dir = tmp_path / "Massive"
    ni_dir.mkdir(parents=True)
    (ni_dir / "Fat Bass.nmsv").write_text("")
    (ni_dir / "Bright Lead.nmsv").write_text("")

    results = plugin_scanner.scan_ni_presets("Massive", search_dirs=[str(tmp_path)], query="bass")
    names = [r["name"] for r in results]
    assert "Fat Bass" in names
    assert "Bright Lead" not in names


def test_scan_ni_presets_returns_path(tmp_path):
    ni_dir = tmp_path / "Massive"
    ni_dir.mkdir(parents=True)
    preset = ni_dir / "Test Preset.nmsv"
    preset.write_text("")

    results = plugin_scanner.scan_ni_presets("Massive", search_dirs=[str(tmp_path)])
    assert len(results) == 1
    assert results[0]["path"] == str(preset)
    assert results[0]["folder"] == "Massive"


def test_scan_ni_presets_missing_dir_returns_empty():
    results = plugin_scanner.scan_ni_presets("Massive", search_dirs=["/nonexistent/path"])
    assert results == []
