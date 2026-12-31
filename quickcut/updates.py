"""Update notice: read a small latest.json from the public releases repo.

Installers and the manifest are published to a separate repo (RELEASES_REPO), set up when
the source repo was private. Installed copies look there, so it has to stay. GitHub's
/releases/latest/download/<asset> URL always points at the newest non-prerelease, so the
manifest URL never changes.

latest.json:
    {"version": "0.3.0", "url": "<installer download>", "notes_url": "<release page>",
     "notes": "<markdown>", "sha256": "<installer hash>", "published": "2026-12-23",
     "earlier": [{"version": "0.2.0", "notes": "<markdown>"}, ...]}      (newest first)
"""
from __future__ import annotations

import json
import os
import re
import ssl
import threading
import urllib.request
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from . import __version__

RELEASES_REPO = "DannyMator/quickcut-releases"
MANIFEST_URL = f"https://github.com/{RELEASES_REPO}/releases/latest/download/latest.json"
DOWNLOADS_PAGE = f"https://github.com/{RELEASES_REPO}/releases/latest"
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def manifest_url() -> str | None:
    """QUICKCUT_UPDATE_URL overrides the manifest location; "off" disables checks."""
    url = os.environ.get("QUICKCUT_UPDATE_URL", "").strip()
    if url.lower() == "off":
        return None
    return url or MANIFEST_URL


def parse_version(s: str) -> tuple[int, int, int] | None:
    m = _VERSION.match(str(s).strip())
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def is_newer(candidate: str, current: str = __version__) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return bool(a and b and a > b)


@dataclass
class Update:
    version: str
    url: str
    notes_url: str = ""
    notes: str = ""
    sha256: str = ""
    earlier: list[tuple[str, str]] = field(default_factory=list)   # (version, notes)

    def notes_since(self, current: str = __version__) -> str:
        """What's new since `current`: the notes of every later version, newest first."""
        missed = [(v, n) for v, n in self.earlier
                  if is_newer(v, current) and is_newer(self.version, v)]
        if not missed:
            return self.notes.strip()
        missed.sort(key=lambda vn: parse_version(vn[0]), reverse=True)
        return "\n\n".join(f"## {v}\n\n{n.strip()}"
                           for v, n in [(self.version, self.notes), *missed] if n.strip())


def parse_manifest(data: bytes | str) -> Update:
    try:
        d = json.loads(data)
    except (ValueError, TypeError) as e:
        raise ValueError(f"update manifest is not valid JSON: {e}") from None
    if not isinstance(d, dict):
        raise ValueError("update manifest is not a JSON object")
    version, url = str(d.get("version", "")).lstrip("v"), str(d.get("url", ""))
    if not parse_version(version):
        raise ValueError(f"update manifest has a bad version: {version!r}")
    if not url.startswith(("https://", "http://", "file:")):
        raise ValueError(f"update manifest has a bad url: {url!r}")
    earlier = d.get("earlier")
    earlier = [(str(e.get("version", "")), str(e.get("notes", "")))
               for e in (earlier if isinstance(earlier, list) else []) if isinstance(e, dict)]
    return Update(version=version, url=url, earlier=earlier, notes_url=str(d.get("notes_url", "")),
                  notes=str(d.get("notes", "")), sha256=str(d.get("sha256", "")))


def ssl_context() -> ssl.SSLContext:
    """Verify HTTPS with Windows' own certificate checks (truststore). Python's default
    context only sees certificates already in the store, and Windows fetches missing roots
    on demand, so a plain check can fail with CERTIFICATE_VERIFY_FAILED."""
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001
        return ssl.create_default_context()


def fetch(url: str, timeout: float = 10) -> Update:
    req = urllib.request.Request(url, headers={"User-Agent": f"QuickCut/{__version__}",
                                               "Accept": "application/json"})
    ctx = ssl_context() if url.startswith("https:") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:  # noqa: S310
        return parse_manifest(r.read(256 * 1024))


class UpdateChecker(QObject):
    """Runs fetch() on a worker thread; signals arrive on the GUI thread (queued)."""
    found = Signal(object, bool)   # Update, manual
    current = Signal(str, bool)    # latest version, manual
    failed = Signal(str, bool)     # message, manual

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False

    def start(self, manual: bool = False) -> bool:
        url = manifest_url()
        if self.busy or not url:
            return False
        self.busy = True
        threading.Thread(target=self._run, args=(url, manual), daemon=True,
                         name="update-check").start()
        return True

    def _run(self, url: str, manual: bool):
        try:
            up = fetch(url)
        except Exception as e:  # noqa: BLE001  (network errors, HTTP 404, bad JSON...)
            self.busy = False
            self.failed.emit(str(e) or e.__class__.__name__, manual)
            return
        self.busy = False
        if is_newer(up.version):
            self.found.emit(up, manual)
        else:
            self.current.emit(up.version, manual)
