# QuickCut: scope for a standalone app (draft for review)

This doc covers turning the `_composer` tool from the Lotus portfolio folder into **QuickCut**: a Windows app with a real installer, version numbers, private distribution and an update notice.

## Decisions so far
| Topic | Choice |
|---|---|
| Audience | Private. You share installers by link. |
| Platforms | Windows only for v1. The code stays cross-platform, so Mac/Linux can come later. |
| ffmpeg | Bundled in the installer. No separate install needed. |
| Updates | An in-app "new version available" notice with a download link. |
| Packaging *(my pick)* | **PyInstaller** (one folder) wrapped in an **Inno Setup** installer. Both are free and standard for Qt/Python apps. |
| Versioning *(my pick)* | SemVer (`1.0.0`), one version number in code, git tags, and a `CHANGELOG.md`. |
| Source control *(my pick)* | git + a **private GitHub repo**. |

## Where things stand
- The app is about 2,100 lines of Python in `composer/` (PySide6 + ffmpeg). It has no tests in the repo; the headless smoke tests I've been running are throwaway scripts.
- It isn't under git. Git 2.33 is installed; the GitHub CLI and Inno Setup aren't.
- Some things assume the app lives in a folder you can write to. An installed app can't, so these need to change:
  - The preview cache is `_composer/cache/` (currently **569 MB**).
  - File dialogs start in folders worked out from the app's own location.
  - Settings are stored under `LotusVFX/ClipComposer`.
  - `run.bat` builds a `.venv` (679 MB) on first launch.

---

## Phase 0: Move and set up the repo ✅ *(done 2026-12-23: [DannyMator/quickcut](https://github.com/DannyMator/quickcut), private)*
1. Copy the code into `QuickCut/`, renaming the package `composer` → `quickcut`. Leave out `.venv/`, `cache/`, and your portfolio `.json` projects; those stay with the portfolio.
2. Set up the repo: `git init`, `.gitignore`, `pyproject.toml` (with pinned dependencies), `README.md`, `LICENSE` (proprietary / all rights reserved, since it's private), and `CHANGELOG.md`.
3. Make a new dev environment, with `pip install -e .[dev]`.
4. Turn the smoke tests into a **pytest** suite. It covers the model, JSON round-trips, timing math (loops/holds), the export command builder, and a short real export with pixel checks for the regressions we hit: loop-seam gaps and hold frames.
5. Create the private GitHub repo and push.

**Done when:** `QuickCut/` runs from source and the tests pass. The old `_composer/` folder stays untouched until you decide to delete it.

## Phase 1: Make the app ready to install ✅ *(done 2026-12-23; `.qcut` double-click needs the installer's file association from Phase 2)*
- **Version:** `quickcut/__version__` is the only place the version is set. The window title, the About dialog and the installer all read it from there.
- **User data paths:**
  - The preview cache moves to `%LOCALAPPDATA%\QuickCut\cache`.
  - A setting caps the cache size, and a "Clear cache" button is added.
  - Settings move to `QuickCut/QuickCut`. The last-used folders default to *Videos* / *Documents*.
- **Finding ffmpeg:** QuickCut uses its bundled ffmpeg first, then falls back to the one on PATH. If neither is found it shows a clear error.
- **Project file type:** `.qcut` (still JSON inside), with **double-click to open** and recent files. Old `.json` projects still open.
- **Robustness:** a log file in `%LOCALAPPDATA%\QuickCut\logs`, and a crash dialog that shows where the log is. All file and process paths are checked for Unicode and spaces, since your folders have accents and brackets.
- **Branding:** an app icon (`.ico`), an About dialog (version, ffmpeg version, licenses), and a window title that says QuickCut.

## Phase 2: Packaging ✅ *(done 2026-12-23: 65.7 MB installer; tested install, `.qcut` double-click, upgrade, uninstall)*
- *Result:* ffmpeg is the BtbN 9.1 GPL **shared** build (188 MB unpacked, versus 440 MB for the static "full" build). Qt is trimmed to Core/Gui/Widgets. The app folder is 248 MB and the installer 65.7 MB.
- *Note for Phase 3:* BtbN deletes dated builds after a few weeks. CI should mirror the pinned zip as an asset in our own repo and download it from there.
- **PyInstaller spec:**
  - Builds as one folder, not a single exe, so it starts faster and causes fewer antivirus false positives.
  - Includes `ffmpeg.exe` and `ffprobe.exe` (pinned to a known version).
  - Removes unused parts of Qt.
- **Inno Setup installer:**
  - Installs per user by default, so no admin prompt.
  - Adds a Start menu shortcut, plus an optional desktop shortcut.
  - Registers the `.qcut` file type, and includes an uninstaller.
  - Running a newer installer upgrades in place.
- **License notices:** ffmpeg (GPL build, with a link to the exact source), PySide6/Qt (LGPL, satisfied by the one-folder build) and x264 go in the installer and the About dialog.
- **Size target:** an installer of about **120–160 MB**. Without the Qt trimming it would be closer to 300 MB.
- **Done when:** `build.ps1` produces `QuickCut-Setup-1.0.0.exe`, and it installs and runs on a clean Windows user account with no Python and no ffmpeg.

## Phase 3: Versioning and releases ✅ *(done 2026-12-23: CI and the Release workflow pass on GitHub; v0.2.0 is the first release)*
- *Result:* `tools/release.py` (bump / notes / check), `.github/workflows/ci.yml` and `release.yml`. The ffmpeg zip is mirrored as the `deps-ffmpeg-n9.1-55` pre-release in this repo.
- *Note:* releases in a private repo can only be downloaded by people with repo access. Sharing them by link is decision 1 (Phase 4).
- **Releasing:** bump the version, update the changelog, tag `v1.0.0`, then push.
- **GitHub Actions:** on each tag, a `windows-latest` runner runs the tests, builds the installer, and attaches it to a **GitHub Release**. This fits in the free minutes for private repos.
- You can still do a local build with `build.ps1` if CI isn't wanted.

## Phase 4: Update notice ✅ *(done 2026-12-23, released in v0.3.0; hosting is option (a): public [DannyMator/quickcut-releases](https://github.com/DannyMator/quickcut-releases))*
- *Result:* `quickcut/updates.py` + an update bar and Help menu items; `tools/publish_public.py`; the Release workflow publishes to the public repo when the `RELEASES_TOKEN` secret is set.
- On startup, a background check reads a small `latest.json` (version, download URL, notes). If there's a newer version, it shows a non-blocking "QuickCut 1.2.0 is available · Download · What's new" bar.
- There's a "Check for updates" menu item and an option to turn the check off.
- ⚠ **Private repo catch:** GitHub Releases in a private repo need a login, so the app can't check them. The manifest and installer have to live somewhere public by link. Options:
  - **(a)** A small **public "quickcut-releases" repo** that holds only installers and `latest.json`. The source stays private. *(Recommended: free and versioned.)*
  - **(b)** A shared Google Drive folder plus a public `latest.json`, for example in a public gist.
  - **(c)** A private repo with a read-only token built into the app. *(Not recommended: anyone can extract the token.)*

## Not in scope for v1
macOS/Linux builds, silent auto-update, code signing (see below), crash reporting to a server, telemetry, and a Microsoft Store / winget listing.

## Open decisions for you
1. ~~**Update hosting:** (a), (b) or (c) above?~~ **(a)**, a public `quickcut-releases` repo.
2. **Code signing:** Windows SmartScreen will warn *"Windows protected your PC"* on unsigned installers, and people have to click *More info → Run anyway*. That's fine for friends and colleagues. Signing costs about $10/month (Azure Trusted Signing) or $200+/year (a certificate). Skip for v1?
3. **Slimmer Qt:** switch to `PySide6-Essentials` (drops WebEngine etc., roughly 2/3 smaller). Earlier you said keep it for now, but for an installer it matters. OK to switch?
4. **Moving the old folder:** after Phase 0 works, should `_composer/` in the portfolio folder be deleted, or kept as a frozen copy that your portfolio `.json` projects still open in?
5. **App name and file extension:** keep **QuickCut** and **`.qcut`**?

## Rough effort
| Phase | Size |
|---|---|
| 0: Move, repo, tests | Small |
| 1: Ready to install | Medium |
| 2: Packaging + installer | Medium; most of it is testing on a clean machine |
| 3: Versioning + CI releases | Small |
| 4: Update notice | Small |

**Prerequisites you'd install:** the GitHub CLI (`winget install GitHub.cli`), Inno Setup 6 (`winget install JRSoftware.InnoSetup`), and a GitHub account with the private repo.
