"""Packaging inputs stay consistent (the full build itself runs in build.ps1)."""
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "packaging")


def test_deps_are_pinned():
    with open(os.path.join(PKG, "deps.json"), encoding="utf-8") as f:
        deps = json.load(f)
    for name, spec in deps.items():
        assert spec["url"].startswith("https://"), name
        assert re.fullmatch(r"[0-9a-f]{64}", spec["sha256"] or ""), f"{name} needs a sha256"
    assert "gpl-shared" in deps["ffmpeg"]["url"] and "/latest/" not in deps["ffmpeg"]["url"]


def test_installer_script_basics():
    with open(os.path.join(PKG, "quickcut.iss"), encoding="utf-8") as f:
        iss = f.read()
    assert "AppId={{77A9B691-E244-4F01-AFBA-08B4C34A2D61}" in iss   # must never change
    assert "PrivilegesRequired=lowest" in iss
    assert '.qcut' in iss and '"%1"' in iss


def test_version_is_semver():
    from quickcut import __version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


@pytest.mark.ffmpeg
def test_self_test_from_source(tmp_path):
    """The check build.ps1 runs on the packaged exe also passes from source."""
    from quickcut.__main__ import self_test
    report = tmp_path / "r.txt"
    assert self_test(str(report)) == 0
    text = report.read_text(encoding="utf-8")
    assert "RESULT OK" in text and "frozen False" in text
