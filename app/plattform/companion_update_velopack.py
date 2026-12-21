"""Updates of the Velopack build.

The build script names the update source in packaging.json next to the modules:
    {"channel": "velopack", "updates": "https://github.com/<owner>/<repo>", "prerelease": false}
"updates" may also be a web or local folder holding releases.<channel>.json.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import threading

from poe2_companion_update import UpdateRelease


MARKER = Path(__file__).resolve().parents[1] / "packaging.json"
GITHUB = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/?")
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

_manager = None


def update_source(marker: Path = MARKER) -> tuple[str, bool] | None:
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
    """Stands in for the release build number, which Velopack releases do not carry ("2.2.1" -> 2002001)."""
    match = VERSION.match(version or "")
    if not match:
        return 0
    major, minor, patch = (int(part) for part in match.groups())
    return major * 1_000_000 + minor * 1_000 + patch


def manager():
    global _manager
    if _manager is None:
        import velopack

        # Velopack logs every check at INFO, which would fill the Runbook's error log.
        logging.getLogger("velopack").setLevel(logging.WARNING)
        found = update_source()
        if found is None:
            raise RuntimeError("packaging.json names no update source")
        updates, prerelease = found
        source = velopack.GithubSource(updates.rstrip("/"), None, prerelease) if GITHUB.fullmatch(updates) else updates
        _manager = velopack.UpdateManager(source)
    return _manager


def check_for_update() -> tuple[UpdateRelease, object] | None:
    """(release, Velopack UpdateInfo) for a newer version, else None."""
    update = manager().check_for_updates()
    if update is None or update.IsDowngrade:
        return None
    version = update.TargetFullRelease.Version
    return UpdateRelease(build=version_order(version), version=version, packages={}), update


def download(update) -> None:
    manager().download_updates(update)


def update_on_start(wait_seconds: float = 10.0) -> None:
    """Installs a newer version before the Runbook opens and restarts into it; returns when there is none.

    A download that takes longer than wait_seconds goes on in the background and is installed at the next start.
    """
    try:
        pending = manager().get_update_pending_restart()
        if pending is not None:
            _restart_into(pending)
        found = []
        worker = threading.Thread(target=_fetch, args=(found,), name="velopack-start-update", daemon=True)
        worker.start()
        worker.join(wait_seconds)
        if found:
            _restart_into(found[0])
        if worker.is_alive():
            logging.info("Runbook-Update: Download läuft weiter und wird beim nächsten Start installiert.")
    except Exception:
        logging.warning("Runbook-Update beim Start fehlgeschlagen.", exc_info=True)


def _fetch(found: list) -> None:
    try:
        update = manager().check_for_updates()
        if update is None or update.IsDowngrade:
            return
        manager().download_updates(update)
        found.append(update)
    except Exception:
        logging.warning("Runbook-Update: Prüfung oder Download fehlgeschlagen.", exc_info=True)


def _restart_into(update) -> None:
    logging.info("Runbook-Update: installiere und starte neu.")
    manager().apply_updates_and_restart(update)
    raise SystemExit(0)


def apply_after_exit(update) -> None:
    """Velopack's updater waits for this process to exit, then installs the update and restarts the Runbook."""
    manager().wait_exit_then_apply_updates(update, silent=True, restart=True)
