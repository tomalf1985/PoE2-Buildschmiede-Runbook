#!/bin/sh
# Builds the Runbook for Linux as a self-updating Velopack AppImage.
# Needs Python 3.10+ with Tkinter and venv, and the .NET SDK 8+ for vpk.
#
# Usage: sh Velopack/build-linux.sh [options]
#   --version X.Y.Z   default: VERSION in app/poe2_overlay_version.py
#   --channel NAME    default: linux
#   --repo URL        GitHub repository (default: the one of the git remote "origin")
#   --updates SOURCE  where the installed app looks for updates (default: --repo); for tests a local folder
#   --delta           fetch the latest GitHub release first so vpk can build a delta package
#   --upload          upload to GitHub as a draft
#   --publish         publish the upload instead of leaving a draft
#   --pre             mark as pre-release
#   --clean           empty Velopack/Releases first; vpk refuses a version that is not newer than one there
#   --notes FILE      Markdown release notes
# The GitHub token is read from GITHUB_TOKEN only.
#
# The AppImage runs only where glibc is at least as new as on the build system: build on an old distribution.

set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(dirname -- "$here")
app="$root/app"
work="$here/.work"
venv="$here/.venv"
releases="$here/Releases"
pack_id="Buildschmiede.Runbook"
main_exe="PoE2-Companion"

version=""
channel="linux"
repo=""
delta=0 upload=0 publish=0 pre=0 clean=0
notes=""
updates=""

fail() { printf 'Fehler: %s\n' "$1" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --version) version=${2:?}; shift 2 ;;
        --channel) channel=${2:?}; shift 2 ;;
        --repo) repo=${2:?}; shift 2 ;;
        --updates) updates=${2:?}; shift 2 ;;
        --delta) delta=1; shift ;;
        --upload) upload=1; shift ;;
        --publish) publish=1; shift ;;
        --pre) pre=1; shift ;;
        --clean) clean=1; shift ;;
        --notes) notes=$(CDPATH= cd -- "$(dirname -- "${2:?}")" && pwd)/$(basename -- "$2"); shift 2 ;;
        -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
        *) fail "Unbekannte Option: $1" ;;
    esac
done

if [ -z "$version" ]; then
    version=$(sed -n 's/^VERSION *= *"\([^"]*\)".*/\1/p' "$app/poe2_overlay_version.py" | head -n 1)
fi
# The Runbook names a release "2.3"; its tag keeps that name, Velopack needs three parts.
release=$version
printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+$' && version="$version.0"
printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$' ||
    fail "Keine gueltige SemVer-Version: $version"
if [ $((upload + delta)) -gt 0 ] && [ -z "${GITHUB_TOKEN:-}" ]; then
    fail "Fuer --upload und --delta die Umgebungsvariable GITHUB_TOKEN setzen."
fi
if [ -z "$repo" ]; then
    repo=$(git -C "$root" remote get-url origin 2>/dev/null |
        sed -nE 's#^(https://|ssh://git@|git@)github\.com[/:]([^/[:space:]]+)/([^/[:space:]]+)/?$#https://github.com/\2/\3#p' |
        sed 's/\.git$//') || repo=""
fi
if [ -z "$repo" ] && { [ $((upload + delta)) -gt 0 ] || [ -z "$updates" ]; }; then
    fail "GitHub-Repository nicht erkannt: Der git-Remote \"origin\" fehlt oder zeigt nicht auf github.com. --repo angeben."
fi

# Velopack requires the SDK and vpk versions to match.
py_velopack=$(sed -n 's/^velopack==\([^ ]*\).*/\1/p' "$here/requirements-build.txt")
vpk_version=$(tr -d ' \n' <"$here/.config/dotnet-tools.json" | sed -n 's/.*"vpk":{"version":"\([^"]*\)".*/\1/p')
[ -n "$py_velopack" ] && [ "$py_velopack" = "$vpk_version" ] ||
    fail "velopack ($py_velopack) und vpk ($vpk_version) muessen dieselbe Version haben."

case "$(uname -m)" in
    x86_64|amd64) runtime=linux-x64 ;;
    aarch64|arm64) runtime=linux-arm64 ;;
    *) fail "Unbekannte Architektur: $(uname -m)" ;;
esac

printf '== Buildschmiede Runbook %s - Kanal %s - %s\n' "$version" "$channel" "$runtime"

if [ ! -x "$venv/bin/python" ]; then
    python=""
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 &&
            "$candidate" -c "import sys, tkinter, venv; assert sys.version_info >= (3, 10)" >/dev/null 2>&1; then
            python=$candidate
            break
        fi
    done
    [ -n "$python" ] || fail "Python 3.10+ mit Tkinter und venv fehlt."
    printf '== Python-Umgebung anlegen mit %s\n' "$(command -v "$python")"
    "$python" -m venv "$venv"
fi
"$venv/bin/python" -m pip install --disable-pip-version-check --quiet -r "$here/requirements-build.txt"

rm -rf "$work"
mkdir -p "$work"
[ -n "$updates" ] || updates=$repo
case "$updates" in
    http://*|https://*) ;;
    *) updates=$(CDPATH= cd -- "$updates" && pwd) || fail "Update-Ordner nicht gefunden: $updates" ;;
esac
prerelease=false
[ "$pre" = 1 ] && prerelease=true
json_updates=$(printf '%s' "$updates" | sed 's/\\/\\\\/g; s/"/\\"/g')
printf '{"channel":"velopack","updates":"%s","prerelease":%s}' "$json_updates" "$prerelease" >"$work/packaging.json"
export RUNBOOK_PACKAGING_JSON="$work/packaging.json"
export PYTHONDONTWRITEBYTECODE=1
printf '== PyInstaller\n'
"$venv/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$work/dist" --workpath "$work/pyinstaller" "$here/runbook.spec"
pack_dir="$work/dist/PoE2-Companion"
[ -x "$pack_dir/$main_exe" ] || fail "$main_exe fehlt in $pack_dir."

cd "$here"
printf '== vpk %s\n' "$vpk_version"
dotnet tool restore

if [ "$clean" = 1 ]; then
    printf '== %s leeren\n' "$releases"
    rm -rf "$releases"
fi

if [ "$delta" = 1 ]; then
    printf '== Letztes Release fuer Delta-Updates holen\n'
    set -- download github --repoUrl "$repo" --channel "$channel" --outputDir "$releases" --token "$GITHUB_TOKEN"
    [ "$pre" = 1 ] && set -- "$@" --pre
    dotnet tool run vpk -- "$@"
fi

printf '== vpk pack\n'
set -- pack --packId "$pack_id" --packVersion "$version" --packDir "$pack_dir" --mainExe "$main_exe" \
    --packTitle "Buildschmiede Runbook" --packAuthors "Buildschmiede" \
    --icon "$app/web/images/buildschmiede-runbook.png" --channel "$channel" --outputDir "$releases" --runtime "$runtime"
[ -n "$notes" ] && set -- "$@" --releaseNotes "$notes"
dotnet tool run vpk -- "$@"

if [ "$upload" = 1 ]; then
    printf '== Hochladen nach %s\n' "$repo"
    set -- upload github --repoUrl "$repo" --channel "$channel" --outputDir "$releases" --token "$GITHUB_TOKEN" \
        --tag "v$release" --releaseName "Buildschmiede Runbook v.$release" --merge
    [ "$publish" = 1 ] && set -- "$@" --publish
    [ "$pre" = 1 ] && set -- "$@" --pre
    dotnet tool run vpk -- "$@"
fi

printf '== Fertig: %s\n' "$releases"
ls -la "$releases"
