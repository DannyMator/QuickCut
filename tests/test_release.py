import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import release  # noqa: E402

LOG = """# Changelog

## [Unreleased]

### Added
- New thing.

## [0.1.0] - 2026-12-23
First.

### Fixed
- Old bug.
"""


def test_bump_moves_unreleased_under_new_version():
    out = release.bump_changelog(LOG, "0.2.0", "2027-01-05")
    assert "## [Unreleased]\n\n## [0.2.0] - 2027-01-05\n\n### Added\n- New thing." in out
    assert release.section(out, "Unreleased") == ""
    assert release.section(out, "0.2.0") == "### Added\n- New thing."
    assert release.section(out, "0.1.0").startswith("First.")


def test_bump_refuses_empty_or_duplicate():
    empty = LOG.replace("### Added\n- New thing.\n", "")
    with pytest.raises(SystemExit):
        release.bump_changelog(empty, "0.2.0", "2027-01-05")
    with pytest.raises(SystemExit):
        release.bump_changelog(LOG, "0.1.0", "2027-01-05")


def test_section_missing():
    with pytest.raises(SystemExit):
        release.section(LOG, "9.9.9")


def test_earlier_versions_newest_first():
    log = "## [Unreleased]\n\n- x\n\n" + "".join(
        f"## [{v}] - 2026-01-01\n\n- in {v}\n\n" for v in ("0.10.0", "0.9.1", "0.9.0"))
    assert release.earlier(log, "0.10.0") == [("0.9.1", "- in 0.9.1"), ("0.9.0", "- in 0.9.0")]
    assert release.earlier(log, "0.9.0") == []


def test_current_version_and_check(capsys):
    assert release.current_version('x = 1\n__version__ = "1.4.2"\n') == "1.4.2"
    from quickcut import __version__
    assert release.main(["release.py", "check", f"v{__version__}"]) == 0
    assert release.main(["release.py", "check", "v99.0.0"]) == 1


def test_real_changelog_has_unreleased_section():
    with open(release.CHANGELOG, encoding="utf-8") as f:
        assert "## [Unreleased]" in f.read()


def test_notes_print_as_utf8_when_piped():
    """Regression: 0.3.0's GitHub Release had no notes, because "▸" isn't in cp1252."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    script = os.path.join(release.ROOT, "tools", "release.py")
    r = subprocess.run([sys.executable, script, "notes", "0.3.0"], capture_output=True, env=env)
    assert r.returncode == 0, r.stderr
    assert "Help ▸ Check for Updates" in r.stdout.decode("utf-8")
