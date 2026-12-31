"""Version and changelog helper.

  python tools/release.py bump 0.2.0     set quickcut.__version__ and turn the changelog's
                                         [Unreleased] section into [0.2.0] - <today>
  python tools/release.py notes 0.2.0    print that version's changelog section
                                         (used as the GitHub Release text)
  python tools/release.py check v0.2.0   exit 1 unless the tag matches quickcut.__version__
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INIT = os.path.join(ROOT, "quickcut", "__init__.py")
CHANGELOG = os.path.join(ROOT, "docs", "CHANGELOG.md")
SEMVER = re.compile(r"\d+\.\d+\.\d+")
VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write(path: str, text: str):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def current_version(init_text: str | None = None) -> str:
    m = VERSION_LINE.search(init_text if init_text is not None else _read(INIT))
    if not m:
        raise SystemExit("__version__ not found in quickcut/__init__.py")
    return m.group(1)


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def bump_changelog(text: str, version: str, today: str) -> str:
    """Rename [Unreleased] to [version] - today and start a fresh empty [Unreleased]."""
    head = "## [Unreleased]"
    if head not in text:
        raise SystemExit("CHANGELOG.md has no '## [Unreleased]' section")
    if f"## [{version}]" in text:
        raise SystemExit(f"CHANGELOG.md already has a section for {version}")
    body = section(text, "Unreleased")
    if not body.strip():
        raise SystemExit("[Unreleased] is empty: describe the changes before releasing")
    return text.replace(head, f"{head}\n\n## [{version}] - {today}", 1)


def section(text: str, version: str) -> str:
    """The changelog text under '## [version]' up to the next '## [' heading."""
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not m:
        raise SystemExit(f"no '## [{version}]' section in CHANGELOG.md")
    return m.group(1).strip()


def earlier(text: str, version: str) -> list[tuple[str, str]]:
    """(version, notes) of every release in the changelog before `version`, newest first."""
    found = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", text, re.M)
    return [(v, section(text, v)) for v in sorted(found, key=_key, reverse=True)
            if _key(v) < _key(version)]


def bump(version: str):
    if not SEMVER.fullmatch(version):
        raise SystemExit(f"'{version}' isn't a version like 1.2.3")
    init = _read(INIT)
    old = current_version(init)
    if _key(version) <= _key(old):
        raise SystemExit(f"{version} must be newer than the current {old}")
    _write(CHANGELOG, bump_changelog(_read(CHANGELOG), version, _dt.date.today().isoformat()))
    _write(INIT, VERSION_LINE.sub(f'__version__ = "{version}"', init))
    print(f"QuickCut {old} -> {version}. Next:")
    print(f'  git commit -am "Release {version}"')
    print(f"  git tag v{version}")
    print(f"  git push origin main v{version}    (GitHub Actions builds and publishes it)")


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("bump", "notes", "check"):
        print(__doc__)
        return 2
    cmd, arg = argv[1], argv[2]
    if cmd == "bump":
        bump(arg)
    elif cmd == "notes":
        # Windows defaults piped output to cp1252, which can't encode characters like "▸"
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(section(_read(CHANGELOG), arg.lstrip("v")))
    else:
        v = current_version()
        if arg.lstrip("v") != v:
            print(f"tag {arg} doesn't match quickcut.__version__ {v}", file=sys.stderr)
            return 1
        print(f"tag {arg} matches version {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
