import os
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


def test_current_version_and_check(capsys):
    assert release.current_version('x = 1\n__version__ = "1.4.2"\n') == "1.4.2"
    from quickcut import __version__
    assert release.main(["release.py", "check", f"v{__version__}"]) == 0
    assert release.main(["release.py", "check", "v99.0.0"]) == 1


def test_real_changelog_has_unreleased_section():
    with open(release.CHANGELOG, encoding="utf-8") as f:
        assert "## [Unreleased]" in f.read()
