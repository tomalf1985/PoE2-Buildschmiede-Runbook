<#
.SYNOPSIS
    Builds the Runbook for Windows as a Velopack package (Setup.exe, portable ZIP, update packages).
    The GitHub token for -Delta and -Upload is read from $env:GITHUB_TOKEN only.

.EXAMPLE
    $env:GITHUB_TOKEN = '...'; .\build-windows.ps1 -Delta -Upload -Pre
#>
[CmdletBinding()]
param(
    # Defaults to VERSION in app\poe2_overlay_version.py.
    [string]$Version,
    [string]$Channel = 'win',
    # Defaults to the GitHub repository of the git remote "origin".
    [string]$RepoUrl,
    # Where the installed app looks for updates; defaults to RepoUrl. For tests a local folder such as .\Releases.
    [string]$UpdateUrl,
    # Fetches the latest GitHub release first so vpk can build a delta package.
    [switch]$Delta,
    # Uploads as a draft unless -Publish is given.
    [switch]$Upload,
    [switch]$Publish,
    [switch]$Pre,
    # vpk refuses a version that is not newer than the one already in Releases; -Clean empties it first.
    [switch]$Clean,
    [string]$ReleaseNotes,
    # Passed to signtool.exe.
    [string]$SignParams,
    # Python 3.10+ with Tkinter; defaults to py -3, then python on PATH.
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
    # Windows PowerShell 5.1 turns stderr output of native tools into errors under 'Stop', and PyInstaller
    # logs to stderr. Only the exit code counts.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $File @Arguments 2>&1 | ForEach-Object { "$_" }
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($LASTEXITCODE -ne 0) {
        $shown = $Arguments -join ' '
        if ($env:GITHUB_TOKEN) { $shown = $shown.Replace($env:GITHUB_TOKEN, '***') }
        throw "Fehlgeschlagen ($LASTEXITCODE): $File $shown"
    }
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

function ConvertTo-GitHubUrl {
    param([string]$Remote)
    if ($Remote -match '^(?:https://|ssh://git@|git@)github\.com[/:]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$') {
        return "https://github.com/$($Matches[1])/$($Matches[2])"
    }
}

function Get-OriginRepoUrl {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $remote = & git -C $Root remote get-url origin 2>$null
    } catch {
        $remote = $null
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($LASTEXITCODE -eq 0 -and $remote) { return ConvertTo-GitHubUrl "$remote".Trim() }
}

function Get-PinnedVersion {
    param([string]$Pattern, [string]$Text, [string]$What)
    if ($Text -notmatch $Pattern) { throw "Version von $What nicht gefunden." }
    return $Matches[1]
}

if (-not $Version) { $Version = Get-RunbookVersion }
# The Runbook names a release "2.3"; its tag keeps that name, Velopack needs three parts.
$Release = $Version
if ($Version -match '^\d+\.\d+$') { $Version = "$Version.0" }
if ($Version -notmatch '^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$') { throw "Keine gueltige SemVer-Version: $Version" }
if (($Upload -or $Delta) -and -not $env:GITHUB_TOKEN) {
    throw 'Fuer -Upload und -Delta die Umgebungsvariable GITHUB_TOKEN setzen.'
}
if ($ReleaseNotes) { $ReleaseNotes = (Resolve-Path -LiteralPath $ReleaseNotes).Path }
if (-not $RepoUrl) { $RepoUrl = Get-OriginRepoUrl }
if (-not $RepoUrl -and ($Upload -or $Delta -or -not $UpdateUrl)) {
    throw 'GitHub-Repository nicht erkannt: Der git-Remote "origin" fehlt oder zeigt nicht auf github.com. -RepoUrl angeben.'
}

# Velopack requires the SDK and vpk versions to match.
$pyVelopack = Get-PinnedVersion '(?m)^velopack==(\S+)' (Get-Content -Raw (Join-Path $Here 'requirements-build.txt')) 'velopack'
$vpkVersion = Get-PinnedVersion '"vpk"\s*:\s*\{\s*"version"\s*:\s*"([^"]+)"' (Get-Content -Raw (Join-Path $Here '.config\dotnet-tools.json')) 'vpk'
if ($pyVelopack -ne $vpkVersion) { throw "velopack ($pyVelopack) und vpk ($vpkVersion) muessen dieselbe Version haben." }

$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$Runtime = switch ($arch) { 'AMD64' { 'win-x64' } 'ARM64' { 'win-arm64' } 'x86' { 'win-x86' } default { throw "Unbekannte Architektur: $arch" } }

Write-Host "== Buildschmiede Runbook $Version - Kanal $Channel - $Runtime"

$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $basePython = Find-BuildPython
    Write-Host "== Python-Umgebung anlegen mit $basePython"
    Invoke-Checked $basePython @('-m', 'venv', $Venv)
}
Invoke-Checked $venvPython @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '-r', (Join-Path $Here 'requirements-build.txt'))

if (Test-Path -LiteralPath $Work) { Remove-Item -LiteralPath $Work -Recurse -Force }
New-Item -ItemType Directory -Path $Work | Out-Null
$packaging = Join-Path $Work 'packaging.json'
if (-not $UpdateUrl) { $UpdateUrl = $RepoUrl }
if ($UpdateUrl -notmatch '^https?://') { $UpdateUrl = (Resolve-Path -LiteralPath $UpdateUrl).Path }
$marker = [ordered]@{ channel = 'velopack'; updates = $UpdateUrl; prerelease = [bool]$Pre }
[IO.File]::WriteAllText($packaging, ($marker | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
$env:RUNBOOK_PACKAGING_JSON = $packaging
$env:PYTHONDONTWRITEBYTECODE = '1'
Write-Host '== PyInstaller'
Invoke-Checked $venvPython @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
    '--distpath', (Join-Path $Work 'dist'), '--workpath', (Join-Path $Work 'pyinstaller'), (Join-Path $Here 'runbook.spec'))
$packDir = Join-Path $Work 'dist\PoE2-Companion'
if (-not (Test-Path -LiteralPath (Join-Path $packDir $MainExe))) { throw "$MainExe fehlt in $packDir." }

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
        $downloadArgs = @('tool', 'run', 'vpk', '--', 'download', 'github', '--repoUrl', $RepoUrl, '--channel', $Channel,
            '--outputDir', $Releases, '--token', $env:GITHUB_TOKEN)
        if ($Pre) { $downloadArgs += '--pre' }
        Invoke-Checked 'dotnet' $downloadArgs
    }

    Write-Host '== vpk pack'
    $packArgs = @('tool', 'run', 'vpk', '--', 'pack', '--packId', $PackId, '--packVersion', $Version, '--packDir', $packDir,
        '--mainExe', $MainExe, '--packTitle', 'Buildschmiede Runbook', '--packAuthors', 'Buildschmiede',
        '--icon', (Join-Path $App 'runbook.ico'), '--channel', $Channel, '--outputDir', $Releases, '--runtime', $Runtime)
    if ($ReleaseNotes) { $packArgs += @('--releaseNotes', $ReleaseNotes) }
    if ($SignParams) { $packArgs += @('--signParams', $SignParams) }
    Invoke-Checked 'dotnet' $packArgs

    if ($Upload) {
        Write-Host "== Hochladen nach $RepoUrl"
        $uploadArgs = @('tool', 'run', 'vpk', '--', 'upload', 'github', '--repoUrl', $RepoUrl, '--channel', $Channel,
            '--outputDir', $Releases, '--token', $env:GITHUB_TOKEN, '--tag', "v$Release",
            '--releaseName', "Buildschmiede Runbook v.$Release", '--merge')
        if ($Publish) { $uploadArgs += '--publish' }
        if ($Pre) { $uploadArgs += '--pre' }
        Invoke-Checked 'dotnet' $uploadArgs
    }
} finally {
    Pop-Location
    Remove-Item Env:RUNBOOK_PACKAGING_JSON -ErrorAction SilentlyContinue
}

Write-Host "== Fertig: $Releases"
Get-ChildItem -LiteralPath $Releases -File | Where-Object { $_.Name -like "$PackId*" -or $_.Name -like '*.json' } |
    Sort-Object LastWriteTime | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } } | Format-Table -AutoSize
