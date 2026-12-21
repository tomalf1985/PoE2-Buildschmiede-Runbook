<#
.SYNOPSIS
    Baut das Buildschmiede Runbook fuer Windows als Velopack-Paket (Setup.exe, portables ZIP, Update-Pakete).

.DESCRIPTION
    1. Legt in Velopack\.venv eine eigene Python-Umgebung mit PyInstaller und velopack an (Versionen aus
       requirements-build.txt).
    2. Baut mit PyInstaller einen Ordner-Build (PoE2-Companion.exe mit _internal\).
    3. Packt ihn mit vpk (Version aus .config\dotnet-tools.json) nach Velopack\Releases.
    Optional: laedt vorher das letzte Release von GitHub fuer Delta-Updates und laedt danach das neue hoch.

    Der GitHub-Token kommt nur aus der Umgebungsvariable GITHUB_TOKEN, nie als Parameter.

.EXAMPLE
    .\build-windows.ps1
    Baut die Version aus app\poe2_overlay_version.py nach Velopack\Releases.

.EXAMPLE
    $env:GITHUB_TOKEN = '...'; .\build-windows.ps1 -Delta -Upload -Pre
    Holt das letzte Release fuer Delta-Updates, baut und laedt als Vorabversion (Entwurf) auf GitHub hoch.
#>
[CmdletBinding()]
param(
    # Paketversion (SemVer). Standard: VERSION aus app\poe2_overlay_version.py.
    [string]$Version,
    # Velopack-Kanal. Die App sucht Updates im selben Kanal.
    [string]$Channel = 'win',
    [string]$RepoUrl = 'https://github.com/tomalf1985/PoE2-Buildschmiede-Runbook',
    # Wo die installierte App nach Updates sucht. Standard: RepoUrl (GitHub Releases). Fuer Tests auch eine
    # Web-Adresse oder ein lokaler Ordner mit releases.<Kanal>.json, z. B. Velopack\Releases.
    [string]$UpdateUrl,
    # Letztes Release von GitHub holen, damit vpk ein Delta-Paket bauen kann.
    [switch]$Delta,
    # Nach dem Bauen auf GitHub hochladen (als Entwurf, ausser mit -Publish).
    [switch]$Upload,
    [switch]$Publish,
    # Als Vorabversion (Pre-Release) markieren und beim Delta die letzte Vorabversion holen.
    [switch]$Pre,
    # Velopack\Releases vorher leeren, z. B. um dieselbe Version neu zu bauen. vpk packt sonst keine Version,
    # die dort schon gleich oder neuer liegt.
    [switch]$Clean,
    # Markdown-Datei mit Release Notes.
    [string]$ReleaseNotes,
    # Parameter fuer signtool.exe, z. B. '/fd sha256 /tr http://timestamp.digicert.com /td sha256 /f cert.pfx'.
    [string]$SignParams,
    # Python 3.10+ mit Tkinter. Standard: py -3 oder python aus dem PATH.
    [string]$Python
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$Here = $PSScriptRoot
$Root = Split-Path -Parent $Here
$App = Join-Path $Root 'app'
$Work = Join-Path $Here '.work'
$Venv = Join-Path $Here '.venv'
$Releases = Join-Path $Here 'Releases'
$PackId = 'Buildschmiede.Runbook'
$MainExe = 'PoE2-Companion.exe'

function Invoke-Checked {
    param([string]$File, [string[]]$Arguments)
    # Windows PowerShell 5.1 turns any stderr line of a native tool into an error under 'Stop'; PyInstaller and
    # pip log there. Only the exit code decides.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $File @Arguments 2>&1 | ForEach-Object { "$_" }
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($LASTEXITCODE -ne 0) { throw "Fehlgeschlagen ($LASTEXITCODE): $File $($Arguments -join ' ')" }
}

function Get-RunbookVersion {
    $source = Get-Content -LiteralPath (Join-Path $App 'poe2_overlay_version.py') -Raw
    if ($source -notmatch '(?m)^VERSION\s*=\s*"([^"]+)"') { throw 'VERSION in poe2_overlay_version.py nicht gefunden.' }
    return $Matches[1]
}

function Find-BuildPython {
    $probe = 'import sys, tkinter; assert sys.version_info >= (3, 10); print(sys.executable)'
    $candidates = @()
    if ($Python) { $candidates += , @($Python) }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) { $candidates += , @('py.exe', '-3') }
    if (Get-Command python.exe -ErrorAction SilentlyContinue) { $candidates += , @('python.exe') }
    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $flags = @($candidate | Select-Object -Skip 1)
        try {
            $found = & $exe @flags -c $probe 2>$null
            if ($LASTEXITCODE -eq 0 -and $found -and (Test-Path -LiteralPath $found -PathType Leaf)) { return $found }
        } catch { continue }
    }
    throw 'Python 3.10+ mit Tkinter nicht gefunden. Installieren (python.org, mit Tcl/Tk) oder -Python <Pfad> angeben.'
}

function Get-PinnedVersion {
    param([string]$Pattern, [string]$Text, [string]$What)
    if ($Text -notmatch $Pattern) { throw "Version von $What nicht gefunden." }
    return $Matches[1]
}

if (-not $Version) { $Version = Get-RunbookVersion }
if ($Version -notmatch '^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$') { throw "Keine gueltige SemVer-Version: $Version" }
if (($Upload -or $Delta) -and -not $env:GITHUB_TOKEN) {
    throw 'Fuer -Upload und -Delta die Umgebungsvariable GITHUB_TOKEN setzen.'
}
if ($ReleaseNotes) { $ReleaseNotes = (Resolve-Path -LiteralPath $ReleaseNotes).Path }

# The Python package and vpk must have the same version, or updates may fail to apply.
$pyVelopack = Get-PinnedVersion '(?m)^velopack==(\S+)' (Get-Content -Raw (Join-Path $Here 'requirements-build.txt')) 'velopack'
$vpkVersion = Get-PinnedVersion '"vpk"\s*:\s*\{\s*"version"\s*:\s*"([^"]+)"' (Get-Content -Raw (Join-Path $Here '.config\dotnet-tools.json')) 'vpk'
if ($pyVelopack -ne $vpkVersion) { throw "velopack ($pyVelopack) und vpk ($vpkVersion) muessen dieselbe Version haben." }

# PyInstaller builds for the architecture of the build Python, so the package targets the same.
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$Runtime = switch ($arch) { 'AMD64' { 'win-x64' } 'ARM64' { 'win-arm64' } 'x86' { 'win-x86' } default { throw "Unbekannte Architektur: $arch" } }

Write-Host "== Buildschmiede Runbook $Version - Kanal $Channel - $Runtime"

# 1. Python environment
$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $basePython = Find-BuildPython
    Write-Host "== Python-Umgebung anlegen mit $basePython"
    Invoke-Checked $basePython @('-m', 'venv', $Venv)
}
Invoke-Checked $venvPython @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '-r', (Join-Path $Here 'requirements-build.txt'))

# 2. PyInstaller folder build
if (Test-Path -LiteralPath $Work) { Remove-Item -LiteralPath $Work -Recurse -Force }
New-Item -ItemType Directory -Path $Work | Out-Null
$packaging = Join-Path $Work 'packaging.json'
if (-not $UpdateUrl) { $UpdateUrl = $RepoUrl }
if ($UpdateUrl -notmatch '^https?://') { $UpdateUrl = (Resolve-Path -LiteralPath $UpdateUrl).Path }
# Pre-release builds also look for pre-releases on GitHub; stable builds only for stable releases.
$marker = [ordered]@{ channel = 'velopack'; updates = $UpdateUrl; prerelease = [bool]$Pre }
[IO.File]::WriteAllText($packaging, ($marker | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
$env:RUNBOOK_PACKAGING_JSON = $packaging
$env:PYTHONDONTWRITEBYTECODE = '1'
Write-Host '== PyInstaller'
Invoke-Checked $venvPython @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
    '--distpath', (Join-Path $Work 'dist'), '--workpath', (Join-Path $Work 'pyinstaller'), (Join-Path $Here 'runbook.spec'))
$packDir = Join-Path $Work 'dist\PoE2-Companion'
if (-not (Test-Path -LiteralPath (Join-Path $packDir $MainExe))) { throw "$MainExe fehlt in $packDir." }

# 3. vpk from the local tool manifest
Push-Location $Here
try {
    Write-Host "== vpk $vpkVersion"
    Invoke-Checked 'dotnet' @('tool', 'restore')

    if ($Clean -and (Test-Path -LiteralPath $Releases)) {
        Write-Host "== $Releases leeren"
        Remove-Item -LiteralPath $Releases -Recurse -Force
    }

    if ($Delta) {
        Write-Host '== Letztes Release fuer Delta-Updates holen'
        $download = @('tool', 'run', 'vpk', '--', 'download', 'github', '--repoUrl', $RepoUrl, '--channel', $Channel,
            '--outputDir', $Releases, '--token', $env:GITHUB_TOKEN)
        if ($Pre) { $download += '--pre' }
        Invoke-Checked 'dotnet' $download
    }

    Write-Host '== vpk pack'
    $pack = @('tool', 'run', 'vpk', '--', 'pack', '--packId', $PackId, '--packVersion', $Version, '--packDir', $packDir,
        '--mainExe', $MainExe, '--packTitle', 'Buildschmiede Runbook', '--packAuthors', 'Buildschmiede',
        '--icon', (Join-Path $App 'runbook.ico'), '--channel', $Channel, '--outputDir', $Releases, '--runtime', $Runtime)
    if ($ReleaseNotes) { $pack += @('--releaseNotes', $ReleaseNotes) }
    if ($SignParams) { $pack += @('--signParams', $SignParams) }
    Invoke-Checked 'dotnet' $pack

    if ($Upload) {
        Write-Host "== Hochladen nach $RepoUrl"
        $upload = @('tool', 'run', 'vpk', '--', 'upload', 'github', '--repoUrl', $RepoUrl, '--channel', $Channel,
            '--outputDir', $Releases, '--token', $env:GITHUB_TOKEN, '--tag', "v$Version",
            '--releaseName', "Buildschmiede Runbook v.$Version", '--merge')
        if ($Publish) { $upload += '--publish' }
        if ($Pre) { $upload += '--pre' }
        Invoke-Checked 'dotnet' $upload
    }
} finally {
    Pop-Location
    Remove-Item Env:RUNBOOK_PACKAGING_JSON -ErrorAction SilentlyContinue
}

Write-Host "== Fertig: $Releases"
Get-ChildItem -LiteralPath $Releases -File | Where-Object { $_.Name -like "$PackId*" -or $_.Name -like '*.json' } |
    Sort-Object LastWriteTime | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } } | Format-Table -AutoSize
