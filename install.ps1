# Pērkons Mod Matrix installer for Windows (PowerShell):
#
#   irm https://raw.githubusercontent.com/kiteless/perkons-re/main/install.ps1 | iex
#
# Everything goes into %LOCALAPPDATA%\perkons; running it again updates perkons-re. It uses
# a Python 3.9 or newer that is already installed, else downloads one (python-build-
# standalone, checked against its SHA-256 below). Then start_modmatrix.py --install sets up
# the rest (the Python packages, the Arm compiler if none is installed, a Start menu entry)
# and starts the Mod Matrix. It asks before each large download.
#
# Settings: PERKONS_HOME (the folder), PERKONS_REPO (owner/name) and PERKONS_REF (branch,
# tag or commit) of perkons-re, PERKONS_YES=1 (don't ask), PERKONS_NO_START=1 (set up
# only), PERKONS_PRIVATE_PYTHON=1 (download Python even if one is installed).

# pins: begin (tools/pin.py writes this block)
$PyVersion = '3.12.16'
$PyPin = @{ Url = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'; Sha256 = '1f2ab53880fc67ea323398c6388e05af28addc99a8e389209f08a51fdff4b149'; Size = 22014416 }
# pins: end

function Install-PerkonsModMatrix {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'      # Windows PowerShell's progress bar makes downloads crawl
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $Repo = if ($env:PERKONS_REPO) { $env:PERKONS_REPO } else { 'kiteless/perkons-re' }
    $Ref = if ($env:PERKONS_REF) { $env:PERKONS_REF } else { 'main' }
    $Dir = if ($env:PERKONS_HOME) { $env:PERKONS_HOME } else { Join-Path $env:LOCALAPPDATA 'perkons' }
    $Yes = [bool]$env:PERKONS_YES

    function Say($msg) { Write-Host "[mod matrix] $msg" }
    function Stop-Install($msg) { Write-Host ''; Write-Host "[mod matrix] $msg" -ForegroundColor Red; Write-Host ''; throw 'install stopped' }
    function Ask($question) {
        if ($Yes) { return $true }
        $answer = Read-Host "[mod matrix] $question [Y/n]"
        return -not ($answer -match '^[nN]')
    }
    function Get-File($url, $file) {
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            & curl.exe -fsSL --retry 3 -o $file $url
            if ($LASTEXITCODE -ne 0) { throw "download failed: $url" }
        } else {
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file
        }
    }

    function Get-PythonProblem($exe, $pre) {
        # empty if it is a Python 3.9+ with venv. The Microsoft Store's python.exe stub fails here.
        & $exe @pre -c 'import sys; sys.exit(sys.version_info < (3, 9))' *> $null
        if ($LASTEXITCODE -ne 0) { return 'not Python 3.9 or newer' }
        & $exe @pre -c 'import venv, ensurepip' *> $null
        if ($LASTEXITCODE -ne 0) { return 'no venv module' }
        return ''
    }

    function Find-Python {
        if ($env:PERKONS_PRIVATE_PYTHON) { return $null }
        foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
            $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
            if (-not $cmd) { continue }
            $pre = @($c | Select-Object -Skip 1)
            $problem = Get-PythonProblem $cmd.Source $pre
            if (-not $problem) {
                return (& $cmd.Source @pre -c 'import sys; print(sys.executable)').Trim()
            }
            if ($problem -ne 'not Python 3.9 or newer' -or $c[0] -eq 'py') { Say "Python at $($cmd.Source): $problem" }
        }
        return $null
    }

    function Get-PrivatePython {
        $mb = [math]::Floor($PyPin.Size / 1MB)
        if (-not (Ask "No Python 3.9 or newer found. Download Python $PyVersion ($mb MB) into $Dir\python?")) {
            Stop-Install 'Install Python 3.9 or newer from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this again.'
        }
        Say "downloading Python $PyVersion"
        $tgz = Join-Path $Dir 'python.tar.gz'
        Get-File $PyPin.Url $tgz
        $got = (Get-FileHash -Algorithm SHA256 $tgz).Hash.ToLower()
        if ($got -ne $PyPin.Sha256) {
            Remove-Item $tgz -Force
            Stop-Install "The Python download doesn't match its pinned SHA-256 (got $got): not installed."
        }
        $new = Join-Path $Dir 'python.new'
        Remove-Item -Recurse -Force (Join-Path $Dir 'python'), $new -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force $new | Out-Null
        & tar.exe -xzf $tgz -C $new
        if ($LASTEXITCODE -ne 0) { Stop-Install 'Unpacking Python failed.' }
        Move-Item (Join-Path $new 'python') (Join-Path $Dir 'python')
        Remove-Item -Recurse -Force $new, $tgz
    }

    function Get-Perkons {
        $commit = $Ref
        try {
            $sha = Invoke-RestMethod -UseBasicParsing -Uri "https://api.github.com/repos/$Repo/commits/$Ref" -Headers @{ Accept = 'application/vnd.github.sha' }
            if ("$sha" -match '^[0-9a-f]{40}$') { $commit = "$sha" }
        } catch { }
        $short = if ($commit.Length -gt 10) { $commit.Substring(0, 10) } else { $commit }
        Say "perkons-re: $Repo $Ref ($short)"
        $zip = Join-Path $Dir 'app.zip'
        try { Get-File "https://codeload.github.com/$Repo/zip/$commit" $zip }
        catch { Stop-Install "Couldn't download perkons-re ($Repo $Ref) from GitHub." }
        $new = Join-Path $Dir 'app.new'
        Remove-Item -Recurse -Force $new -ErrorAction SilentlyContinue
        Expand-Archive -Path $zip -DestinationPath $new
        Remove-Item -Force $zip
        $top = Get-ChildItem $new -Directory | Select-Object -First 1
        if (-not (Test-Path (Join-Path $top.FullName 'tools\modmatrix.py'))) { Stop-Install 'The perkons-re download has no tools\modmatrix.py.' }
        Set-Content -Path (Join-Path $top.FullName '.installed') -Value "$Repo $Ref $commit" -Encoding ascii
        $app = Join-Path $Dir 'app'
        Remove-Item -Recurse -Force $app -ErrorAction SilentlyContinue
        Move-Item $top.FullName $app
        Remove-Item -Recurse -Force $new
    }

    New-Item -ItemType Directory -Force $Dir | Out-Null
    Say "installing into $Dir"
    Get-Perkons

    $py = Find-Python
    $own = Join-Path $Dir 'python\python.exe'
    if (-not $py -and (Test-Path $own) -and -not (Get-PythonProblem $own @())) { $py = $own }
    if (-not $py) { Get-PrivatePython; $py = $own }
    $ver = (& $py -c 'import platform; print(platform.python_version())').Trim()
    Say "Python ${ver}: $py"

    $env:PERKONS_HOME = $Dir
    $env:PERKONS_PYTHON = $py
    $opts = @('--install')
    if ($Yes) { $opts += '--yes' }
    # Python's own messages (curl's progress bar, pip) go to stderr: not errors here.
    $ErrorActionPreference = 'Continue'
    & $py (Join-Path $Dir 'app\start_modmatrix.py') @opts
}

try { Install-PerkonsModMatrix } catch { if ("$_" -ne 'install stopped') { Write-Host "[mod matrix] $_" -ForegroundColor Red } }
