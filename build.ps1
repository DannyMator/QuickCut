<#
.SYNOPSIS
  Build the QuickCut Windows installer: deps -> tests -> PyInstaller -> self-test -> Inno Setup.

.EXAMPLE
  .\build.ps1                 # full build, output in dist\
  .\build.ps1 -SkipTests      # faster, when you just ran the tests
  .\build.ps1 -NoInstaller    # stop after the PyInstaller folder (build\dist\QuickCut)

Needs: Python 3.11+ (for the first-time .venv) and Inno Setup 6 (winget install JRSoftware.InnoSetup).
#>
param(
    [switch]$SkipTests,
    [switch]$NoInstaller
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

Step "Python environment"
if (-not (Test-Path $py)) {
    python -m venv .venv; Check "creating .venv"
}
& $py -m pip install -q --disable-pip-version-check -e ".[dev,build]"; Check "pip install"
$version = (& $py -c "import quickcut; print(quickcut.__version__)").Trim(); Check "reading version"
Write-Host "QuickCut $version"

Step "Third-party files (ffmpeg, licenses)"
& $py packaging\fetch_deps.py; Check "fetch_deps"

if (-not $SkipTests) {
    Step "Tests"
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
        # fresh machines / CI: test with the ffmpeg we're about to bundle
        $env:Path = (Join-Path $PSScriptRoot "build\deps\ffmpeg") + ";$env:Path"
        Write-Host "using bundled ffmpeg for tests"
    }
    & $py -m pytest -q; Check "tests"
}

Step "PyInstaller"
& $py -m PyInstaller packaging\quickcut.spec --noconfirm --log-level WARN `
    --distpath build\dist --workpath build\pyinstaller; Check "PyInstaller"

Step "Self-test of the packaged app (no Python or ffmpeg on PATH)"
$report = Join-Path $PSScriptRoot "build\self-test.txt"
Remove-Item $report -ErrorAction SilentlyContinue
$oldPath = $env:Path
try {
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
    $p = Start-Process -FilePath "build\dist\QuickCut\QuickCut.exe" `
        -ArgumentList "--self-test", "`"$report`"" -Wait -PassThru
} finally { $env:Path = $oldPath }
if (Test-Path $report) { Get-Content $report | ForEach-Object { Write-Host "  $_" } }
if ($p.ExitCode -ne 0) { throw "self-test failed (exit $($p.ExitCode))" }
if (-not ((Get-Content $report) -contains "frozen True")) { throw "self-test didn't run frozen" }

if ($NoInstaller) {
    Write-Host "`nApp folder ready: build\dist\QuickCut" -ForegroundColor Green
    exit 0
}

Step "Installer (Inno Setup)"
$iscc = @($env:ISCC,
          "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found. Install it: winget install JRSoftware.InnoSetup" }
& $iscc /Q "/DAppVersion=$version" packaging\quickcut.iss; Check "Inno Setup"

$setup = Join-Path $PSScriptRoot "dist\QuickCut-Setup-$version.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
$mb = [math]::Round((Get-Item $setup).Length / 1MB, 1)
Write-Host "`nBuilt $setup ($mb MB)" -ForegroundColor Green
Write-Host "SHA-256 $hash"
