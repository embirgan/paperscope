<#
PaperScope one-time setup for Windows. Easiest: double-click setup.bat.

  powershell -ExecutionPolicy Bypass -File setup.ps1               install everything
  powershell -ExecutionPolicy Bypass -File setup.ps1 -NoShortcut   install without shortcuts
  powershell -ExecutionPolicy Bypass -File setup.ps1 -Uninstall    remove .venv and shortcuts

What it does:
  1. Finds Python 3.9+; if missing, installs Python 3.12 for the current user
     (winget if available, otherwise the official python.org installer). No admin rights needed.
  2. Unblocks the downloaded files so Windows does not warn about them.
  3. Creates a private virtual environment in .venv and installs all dependencies.
  4. Runs the offline test suite to confirm everything works.
  5. Adds PaperScope shortcuts to the Desktop and the Start menu.
#>
param(
    [switch]$NoShortcut,
    [switch]$Uninstall,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $AppDir
$PyVersion = "3.12.8"
$Desktop = [Environment]::GetFolderPath("Desktop")
$StartMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "PaperScope.lnk"
$DesktopLink = Join-Path $Desktop "PaperScope.lnk"
$VenvPy = Join-Path $AppDir ".venv\Scripts\python.exe"

function Write-Step($t) { Write-Host ""; Write-Host $t -ForegroundColor Cyan }
function Write-Ok($t)   { Write-Host "  [ok] $t" -ForegroundColor Green }
function Write-Warn2($t){ Write-Host "  [!]  $t" -ForegroundColor Yellow }
function Stop-Setup($t) {
    Write-Host ""; Write-Host "  [x] $t" -ForegroundColor Red
    if (-not $NoLaunch) { Read-Host "Press Enter to close" | Out-Null }
    exit 1
}

if ($Uninstall) {
    Write-Step "Uninstalling PaperScope environment"
    if (Test-Path ".venv") { Remove-Item -Recurse -Force ".venv"; Write-Ok "Removed .venv" }
    foreach ($l in @($DesktopLink, $StartMenu)) {
        if (Test-Path $l) { Remove-Item -Force $l; Write-Ok "Removed $l" }
    }
    Write-Host "  The project folder itself was left in place; delete it to remove PaperScope completely."
    exit 0
}

function Test-Python($exe, $prefix) {
    # Returns the full path of a working Python 3.9+ (skips the Microsoft Store stub).
    try {
        $out = & $exe @prefix -c "import sys, venv; print(sys.executable) if sys.version_info >= (3, 9) else sys.exit(1)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return ($out | Select-Object -Last 1).Trim() }
    } catch {}
    return $null
}

function Find-Python {
    $candidates = @(
        @{ exe = "py"; prefix = @("-3") },
        @{ exe = "python"; prefix = @() },
        @{ exe = "python3"; prefix = @() }
    )
    foreach ($v in "313", "312", "311", "310") {
        $candidates += @{ exe = "$env:LOCALAPPDATA\Programs\Python\Python$v\python.exe"; prefix = @() }
        $candidates += @{ exe = "$env:ProgramFiles\Python$v\python.exe"; prefix = @() }
    }
    foreach ($c in $candidates) {
        if (($c.exe -like "*\*") -and -not (Test-Path $c.exe)) { continue }
        if (-not ($c.exe -like "*\*") -and -not (Get-Command $c.exe -ErrorAction SilentlyContinue)) { continue }
        $p = Test-Python $c.exe $c.prefix
        if ($p) { return $p }
    }
    return $null
}

# ---------------------------------------------------------------- 1. Python
Write-Step "1/5  Python"
$Py = Find-Python
if ($Py) {
    Write-Ok ("Found " + (& $Py --version) + " ($Py)")
} else {
    Write-Warn2 "Python 3.9+ not found. Installing Python $PyVersion for your user account..."
    $installed = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        & winget install --id Python.Python.3.12 --scope user --silent `
            --accept-package-agreements --accept-source-agreements
        $installed = ($LASTEXITCODE -eq 0)
    }
    if (-not $installed) {
        $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
        $url = "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-$arch.exe"
        $tmp = Join-Path $env:TEMP "python-$PyVersion-installer.exe"
        Write-Host "  Downloading $url"
        try { Invoke-WebRequest $url -OutFile $tmp -UseBasicParsing } catch { Stop-Setup "Download failed. Are you online?" }
        Write-Host "  Installing (this takes about a minute)..."
        $p = Start-Process $tmp -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0" -Wait -PassThru
        Remove-Item $tmp -ErrorAction SilentlyContinue
        if ($p.ExitCode -ne 0) { Stop-Setup "The Python installer failed (exit code $($p.ExitCode))." }
    }
    # Pick up the new PATH without reopening the window.
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
    $Py = Find-Python
    if (-not $Py) { Stop-Setup "Python was installed but cannot be found. Close this window and run setup.bat again." }
    Write-Ok ("Installed " + (& $Py --version))
}

# ---------------------------------------------------------------- 2. Unblock
Write-Step "2/5  Windows security"
Get-ChildItem -Path $AppDir -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notlike "*\.venv\*" } |
    Unblock-File -ErrorAction SilentlyContinue
Write-Ok "Unblocked the downloaded files"

# ---------------------------------------------------------------- 3. venv + deps
Write-Step "3/5  Virtual environment and dependencies"
if ((Test-Path $VenvPy) -and -not (Test-Python $VenvPy @())) {
    Write-Warn2 "Existing .venv is broken (Python moved or upgraded); rebuilding it"
    Remove-Item -Recurse -Force ".venv"
}
if (-not (Test-Path $VenvPy)) {
    & $Py -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPy)) { Stop-Setup "Could not create the virtual environment." }
}
$ErrorActionPreference = "Continue"   # pip writes notices to stderr
& $VenvPy -m pip install -q --disable-pip-version-check --upgrade pip 2>&1 | Out-Null
& $VenvPy -m pip install -q --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { Stop-Setup "Installing dependencies failed. Check your internet connection and run setup again." }
$count = (& $VenvPy -m pip list --format=freeze 2>$null | Measure-Object).Count
Write-Ok "Installed $count packages into .venv"

# ---------------------------------------------------------------- 4. tests
Write-Step "4/5  Self-test"
$result = & $VenvPy -m pytest -q tests 2>&1
$summary = ($result | Select-Object -Last 1)
if ($LASTEXITCODE -eq 0) { Write-Ok "$summary" } else { $result | Write-Host; Stop-Setup "Some tests failed (see above). Please report this." }
$ErrorActionPreference = "Stop"

# ---------------------------------------------------------------- 5. shortcuts
Write-Step "5/5  Shortcuts"
if ($NoShortcut) {
    Write-Ok "Skipped (start PaperScope with run.bat)"
} else {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($l in @($DesktopLink, $StartMenu)) {
        $s = $shell.CreateShortcut($l)
        $s.TargetPath = Join-Path $AppDir "run.bat"
        $s.WorkingDirectory = $AppDir
        $s.Description = "PaperScope research paper explorer"
        $s.IconLocation = "$env:SystemRoot\System32\imageres.dll,-1023"
        $s.Save()
    }
    Write-Ok "Added PaperScope to your Desktop and Start menu"
}

Write-Host ""
Write-Host "PaperScope is ready." -ForegroundColor Cyan
Write-Host "  Start it any time from the Desktop or Start menu shortcut, or with run.bat."
Write-Host "  It opens in your browser at http://localhost:8501."
if (-not $NoLaunch) {
    $answer = Read-Host "Start PaperScope now? [Y/n]"
    if ($answer -notmatch "^[Nn]") { Start-Process (Join-Path $AppDir "run.bat") -WorkingDirectory $AppDir }
}
