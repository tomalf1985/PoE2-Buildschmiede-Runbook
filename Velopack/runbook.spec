# PyInstaller spec for the Velopack build of the Buildschmiede Runbook (folder build, --onedir).
# Run through build-windows.ps1 or build-linux.sh, not directly: they pass RUNBOOK_PACKAGING_JSON.
#
# The Runbook finds its data next to its modules (Path(__file__).with_name(...)). In a PyInstaller folder build the
# modules live in _internal/, so every data file of app/ goes there with its relative path.

import os
import sys
from pathlib import Path

HERE = Path(SPECPATH).resolve()
APP = (HERE.parent / "app").resolve()
SKIP_DIRS = {"userdata", "__pycache__"}
SKIP_SUFFIXES = {".py", ".pyc", ".pyo"}
IS_WINDOWS = sys.platform == "win32"


def data_files():
    files = []
    for path in sorted(APP.rglob("*")):
        relative = path.relative_to(APP)
        if not path.is_file() or SKIP_DIRS.intersection(relative.parts) or path.suffix in SKIP_SUFFIXES:
            continue
        files.append((str(path), str(relative.parent)))
    return files


def app_modules():
    modules = [path.stem for path in APP.glob("*.py")]
    modules += ["plattform"] + [f"plattform.{path.stem}" for path in (APP / "plattform").glob("*.py")
                                if path.stem != "__init__"]
    return sorted(modules)


datas = data_files()
# packaging.json marks the build as "velopack": the Runbook then keeps its own Setup and AppImage updaters out of the
# way, and problem reports name the package kind.
packaging = os.environ.get("RUNBOOK_PACKAGING_JSON")
if not packaging or not Path(packaging).is_file():
    raise SystemExit("RUNBOOK_PACKAGING_JSON fehlt: bitte build-windows.ps1 oder build-linux.sh verwenden.")
datas.append((packaging, "."))

a = Analysis(
    [str(HERE / "runbook_entry.py")],
    pathex=[str(APP)],
    datas=datas,
    hiddenimports=app_modules(),
    excludes=["pytest", "unittest", "pydoc_data"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PoE2-Companion",
    icon=str(APP / "runbook.ico") if IS_WINDOWS else None,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PoE2-Companion", upx=False)
