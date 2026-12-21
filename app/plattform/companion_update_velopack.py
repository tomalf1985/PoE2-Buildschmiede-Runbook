"""Updates of the Velopack build: check, download and apply them through Velopack's UpdateManager.

The build writes where updates come from into packaging.json next to the modules:
    {"channel": "velopack", "updates": "https://github.com/<owner>/<repo>", "prerelease": true}
"updates" may also be a web folder or a local folder holding releases.<channel>.json (for tests).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re

from poe2_companion_update import UpdateRelease


MARKER = Path(__file__).resolve().parents[1] / "packaging.json"
GITHUB = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/?")
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

_manager = None


def update_source(marker: Path = MARKER) -> tuple[str, bool] | None:
    """(updates, prerelease) from packaging.json; None without a source."""
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("channel") != "velopack":
        return None
    updates = data.get("updates")
    if not isinstance(updates, str) or not updates.strip():
        return None
    return updates.strip(), data.get("prerelease") is True


def version_order(version: str) -> int:
    """A number that grows with the version ("2.2.1" -> 2002001). It stands in for the release build where the
    Runbook compares releases, such as an update line put off until the next start."""
    match = VERSION.match(version or "")
    if not match:
        return 0
    major, minor, patch = (int(part) for part in match.groups())
    return major * 1_000_000 + minor * 1_000 + patch


def manager():
    """The UpdateManager of this install, made once."""
    global _manager
    if _manager is None:
        import velopack

        # Velopack logs every check at INFO through Python's logging; the Runbook's log keeps its warnings only.
        logging.getLogger("velopack").setLevel(logging.WARNING)
        found = update_source()
        if found is None:
            raise RuntimeError("packaging.json names no update source")
        updates, prerelease = found
        source = velopack.GithubSource(updates.rstrip("/"), None, prerelease) if GITHUB.fullmatch(updates) else updates
        _manager = velopack.UpdateManager(source)
    return _manager


def check_for_update() -> tuple[UpdateRelease, object] | None:
    """(release, update) for a newer version, None while this one is the newest. update is Velopack's UpdateInfo."""
    update = manager().check_for_updates()
    if update is None or update.IsDowngrade:
        return None
    version = update.TargetFullRelease.Version
    return UpdateRelease(build=version_order(version), version=version, packages={}), update


def download(update) -> None:
    """Download the update (a delta package where Velopack has one); runs off the Tk thread."""
    manager().download_updates(update)


def apply_after_exit(update) -> None:
    """Hand the downloaded update to Velopack's updater: it waits for this process to end, installs the update
    and starts the Runbook again."""
    manager().wait_exit_then_apply_updates(update, silent=True, restart=True)
