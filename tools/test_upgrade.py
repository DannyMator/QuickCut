"""Real upgrade test: install one build, update it from inside the app, check the result.

    .venv\\Scripts\\python tools\\test_upgrade.py [work folder]

Builds two throwaway versions as "QuickCut Upgrade Test" (own AppId, folder, data and file
types, so an installed QuickCut isn't touched), serves the second as an update and clicks the
real buttons through Windows UI Automation. Opens windows for a minute or so. Needs
build\\deps (packaging\\fetch_deps.py) and Inno Setup 6; close any running QuickCut first.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import pathname2url

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD, NEW = "0.0.1", "0.0.2"

UI = r"""
param($Exe, $Action, $Name, $Timeout)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
function Cond($p, $v) { New-Object System.Windows.Automation.PropertyCondition($p, $v) }
$end = (Get-Date).AddSeconds($Timeout)
while ((Get-Date) -lt $end) {
  foreach ($p in Get-Process QuickCut -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $Exe }) {
    foreach ($w in $A::RootElement.FindAll('Children', (Cond $A::ProcessIdProperty $p.Id))) {
      if ($Action -eq 'title') { if ($w.Current.Name -like "*$Name*") { $w.Current.Name; exit 0 } }
      elseif ($Action -eq 'close') {
        $w.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close(); exit 0 }
      else {
        $b = $w.FindFirst('Descendants', (Cond $A::NameProperty $Name))
        if ($b -and -not $b.Current.IsOffscreen) {
          $b.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); exit 0 }
      }
    }
  }
  Start-Sleep -Milliseconds 200
}
Write-Output "timed out: $Action $Name"; exit 1
"""


def step(text: str):
    print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


def iscc() -> str:
    for p in (os.environ.get("ISCC"),
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles%\Inno Setup 6\ISCC.exe")):
        if p and os.path.isfile(p):
            return p
    raise SystemExit("Inno Setup 6 not found")


def build(work: str, version: str) -> str:
    """Build a test installer from a copy of the source with its version changed."""
    src = os.path.join(work, f"src-{version}")
    skip = shutil.ignore_patterns("__pycache__")
    for d in ("quickcut", "packaging", os.path.join("build", "deps")):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(src, d), ignore=skip)
    shutil.copy(os.path.join(ROOT, "LICENSE"), src)
    init = os.path.join(src, "quickcut", "__init__.py")
    text = open(init, encoding="utf-8").read()
    with open(init, "w", encoding="utf-8") as f:
        f.write(re.sub(r'__version__ = ".*"', f'__version__ = "{version}"', text))
    for cmd in ([sys.executable, "-m", "PyInstaller", r"packaging\quickcut.spec", "--noconfirm",
                 "--log-level", "ERROR", "--distpath", r"build\dist", "--workpath", r"build\pyi"],
                [iscc(), "/Q", f"/DAppVersion={version}", "/DTestInstall", f"/O{work}",
                 r"packaging\quickcut.iss"]):
        subprocess.run(cmd, cwd=src, check=True)
    return os.path.join(work, f"QuickCut-Setup-{version}.exe")


class Upgrade:
    def __init__(self, work: str):
        self.work = work
        self.app = os.path.join(work, "installed ção")
        self.exe = os.path.join(self.app, "QuickCut.exe")
        shutil.rmtree(os.path.join(work, "data"), ignore_errors=True)   # from an earlier run
        self.ui_script = os.path.join(work, "ui.ps1")
        with open(self.ui_script, "w", encoding="utf-8-sig") as f:
            f.write(UI)
        self.env = {**os.environ, "QUICKCUT_DATA_DIR": os.path.join(work, "data"),
                    "QUICKCUT_UPDATE_URL": "file:" + pathname2url(os.path.join(work, "latest.json"))}
        self.project = os.path.join(work, "meu projeto ç.qcut")
        with open(self.project, "w", encoding="utf-8") as f:
            json.dump({"width": 640, "height": 360, "clips": []}, f)

    def ui(self, action: str, name: str = "", timeout: int = 60) -> str:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            self.ui_script, self.exe, action, name, str(timeout)],
                           capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"{action} {name!r}: {r.stdout.strip()} {r.stderr.strip()}")
        return r.stdout.strip()

    def version(self) -> str:
        report = os.path.join(self.work, "report.txt")
        subprocess.run([self.exe, "--self-test", report], env=self.env, check=True)
        text = open(report, encoding="utf-8").read()
        assert "RESULT OK" in text, text
        return text.split("\n", 1)[0].split()[1]

    def pids(self) -> set[int]:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process QuickCut -ErrorAction SilentlyContinue | "
             "Where-Object Path -eq $env:QC_EXE | ForEach-Object Id"],
            env={**os.environ, "QC_EXE": self.exe}, capture_output=True, text=True).stdout
        return {int(x) for x in out.split()}

    def install(self, setup: str):
        subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER", "/TASKS=",
                        f"/DIR={self.app}", "/NOICONS"], check=True, env=self.env)

    def wait_installed(self, version: str, timeout: int = 120):
        end = time.time() + timeout
        while time.time() < end:
            running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq QuickCut-Setup*"],
                                     capture_output=True, text=True).stdout
            if "QuickCut-Setup" not in running and os.path.exists(self.exe):
                break
            time.sleep(0.3)
        got = self.version()
        assert got == version, f"installed version is {got}, expected {version}"

    def start(self) -> subprocess.Popen:
        p = subprocess.Popen([self.exe, self.project], env=self.env)
        self.ui("title", "meu projeto")
        return p

    def run(self, old: str, new: str):
        with open(os.path.join(self.work, "latest.json"), "w", encoding="utf-8") as f:
            digest = hashlib.sha256(open(new, "rb").read()).hexdigest()
            json.dump({"version": NEW, "url": "file:" + pathname2url(new), "sha256": digest}, f)

        step("Restart to Update")
        self.install(old)
        assert self.version() == OLD
        p = self.start()
        self.ui("click", "Update")
        self.ui("click", "Restart to Update")
        t = time.time()
        assert p.wait(30) == 0
        title = self.ui("title", "meu projeto", 120)
        step(f"  reopened as {title!r} {time.time() - t:.1f} s after the click")
        assert self.pids() and p.pid not in self.pids()
        self.wait_installed(NEW)
        assert os.listdir(os.path.join(self.work, "data", "updates")) == [], "installer not cleaned"
        self.ui("close")
        time.sleep(2)
        assert not self.pids()

        step("Later: install on close, stay closed")
        self.install(old)
        assert self.version() == OLD
        p = self.start()
        self.ui("click", "Update")
        self.ui("click", "Later")
        time.sleep(1)
        assert p.poll() is None
        self.ui("close")
        assert p.wait(30) == 0
        time.sleep(2)
        self.wait_installed(NEW)
        assert not self.pids(), "QuickCut opened again after Later"

        step("A second window blocks Restart to Update")
        self.install(old)
        first, second = self.start(), subprocess.Popen([self.exe], env=self.env)
        time.sleep(4)
        self.ui("click", "Restart to Update")     # still downloaded from the last scenario
        time.sleep(2)
        assert first.poll() is None and second.poll() is None
        for q in (first, second):
            q.kill()
            q.wait()
        assert self.version() == OLD

        step("Setup gives up, changing nothing, while QuickCut keeps running (takes 60 s)")
        p = self.start()
        code = subprocess.run([new, "/SILENT", "/SUPPRESSMSGBOXES", "/NOCANCEL", "/CURRENTUSER",
                               "/UPDATE=1"], env=self.env).returncode
        assert code != 0 and p.poll() is None
        p.kill()
        p.wait()
        assert self.version() == OLD

    def clean(self):
        for pid in self.pids():
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        un = os.path.join(self.app, "unins000.exe")
        if os.path.exists(un):
            subprocess.run([un, "/VERYSILENT", "/SUPPRESSMSGBOXES"], env=self.env)
            time.sleep(3)
            print("uninstalled:", not os.path.exists(self.exe))


def main(argv: list[str]) -> int:
    work = os.path.abspath(argv[0]) if argv else tempfile.mkdtemp(prefix="quickcut-upgrade-")
    os.makedirs(work, exist_ok=True)
    setups = [os.path.join(work, f"QuickCut-Setup-{v}.exe") for v in (OLD, NEW)]
    if not all(map(os.path.exists, setups)):
        step(f"building {OLD} and {NEW} in {work}")
        with ThreadPoolExecutor(2) as pool:
            setups = list(pool.map(lambda v: build(work, v), (OLD, NEW)))
    t = Upgrade(work)
    try:
        t.run(*setups)
    finally:
        t.clean()
    step("UPGRADE TEST OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
