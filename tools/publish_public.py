"""Publish a release's installer and latest.json to the public releases repo.

  python tools/publish_public.py v0.3.0              download the installer from the private
                                                     repo's release, then publish it
  python tools/publish_public.py v0.3.0 --dir dist   use an installer already built here (CI)
  python tools/publish_public.py v0.3.0 --manifest-only   just print latest.json

The app's update check reads latest.json from the newest release of RELEASES_REPO
(see quickcut/updates.py). Needs the GitHub CLI; GH_TOKEN must be able to write to
RELEASES_REPO (your own `gh auth login` does, CI uses the RELEASES_TOKEN secret).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import release  # noqa: E402

SOURCE_REPO = "DannyMator/quickcut"
RELEASES_REPO = "DannyMator/quickcut-releases"


def gh() -> str:
    exe = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    if not os.path.isfile(exe) and not shutil.which(exe):
        raise SystemExit("GitHub CLI (gh) not found")
    return exe


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_manifest(version: str, setup_name: str, digest: str, notes: str,
                  published: str | None = None, repo: str = RELEASES_REPO) -> dict:
    tag = f"v{version}"
    return {
        "version": version,
        "url": f"https://github.com/{repo}/releases/download/{tag}/{setup_name}",
        "notes_url": f"https://github.com/{repo}/releases/tag/{tag}",
        "notes": notes.strip(),
        "sha256": digest,
        "published": published or _dt.date.today().isoformat(),
    }


def find_setup(folder: str, version: str) -> str:
    hits = glob.glob(os.path.join(folder, f"QuickCut-Setup-{version}.exe"))
    if not hits:
        raise SystemExit(f"QuickCut-Setup-{version}.exe not found in {folder}")
    return hits[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("tag", help="release tag, e.g. v0.3.0")
    ap.add_argument("--dir", help="folder holding QuickCut-Setup-<version>.exe")
    ap.add_argument("--manifest-only", action="store_true")
    a = ap.parse_args(argv)
    if not release.SEMVER.fullmatch(a.tag.lstrip("v")):
        raise SystemExit(f"not a version tag: {a.tag}")
    tag, version = "v" + a.tag.lstrip("v"), a.tag.lstrip("v")
    notes = release.section(release._read(release.CHANGELOG), version)

    folder = a.dir
    if not folder:
        folder = os.path.join(ROOT, "build", "public", tag)
        os.makedirs(folder, exist_ok=True)
        subprocess.run([gh(), "release", "download", tag, "--repo", SOURCE_REPO,
                        "--pattern", "QuickCut-Setup-*", "--dir", folder, "--clobber"],
                       check=True)
    setup = find_setup(folder, version)
    manifest = make_manifest(version, os.path.basename(setup), sha256(setup), notes)
    if a.manifest_only:
        print(json.dumps(manifest, indent=2))
        return 0

    out = os.path.join(ROOT, "build", "public", tag)
    os.makedirs(out, exist_ok=True)
    man_path = os.path.join(out, "latest.json")
    with open(man_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2)
    sum_path = os.path.join(out, os.path.basename(setup) + ".sha256")
    with open(sum_path, "w", encoding="ascii", newline="\n") as f:
        f.write(f"{manifest['sha256']}  {os.path.basename(setup)}\n")
    notes_path = os.path.join(out, "notes.md")
    with open(notes_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(notes.strip() + "\n")

    files = [setup, sum_path, man_path]
    exists = subprocess.run([gh(), "release", "view", tag, "--repo", RELEASES_REPO],
                            capture_output=True).returncode == 0
    if exists:
        subprocess.run([gh(), "release", "upload", tag, *files, "--repo", RELEASES_REPO,
                        "--clobber"], check=True)
    else:
        subprocess.run([gh(), "release", "create", tag, *files, "--repo", RELEASES_REPO,
                        "--title", f"QuickCut {version}", "--notes-file", notes_path,
                        "--latest"], check=True)
    print(f"published {tag} to https://github.com/{RELEASES_REPO}/releases/tag/{tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
