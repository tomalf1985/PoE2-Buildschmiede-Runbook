"""Fabi's own price checks, kept on this computer (R1 of the learning price rules, Fabi 19.12.2026).

Each Verdict that found listings adds one line to <data>/preis-checks.jsonl: when, the league, the item's text as the
game copied it, which filters the search held with their bounds, and what the Verdict said (range, currency, how
sure, how many listings). No account names and nothing from the listings beyond their prices: a night run can later
search the same item again and see whether the Verdict held (tools/preis_rechenkern.py). Nothing leaves the computer.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

LOG_NAME = "preis-checks.jsonl"
# Some thousands of checks; past it the older half goes.
LIMIT = 8 * 1024 * 1024
_LOCK = Lock()


def log_path(directory):
    return Path(directory) / LOG_NAME


def check_entry(raw, *, league, category, rarity, filters, assessment, when=None):
    """One line of the log; `filters` holds (stat id, minimum text, maximum text) of each chosen filter."""
    summary = assessment.summary
    return {
        "when": (when or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "league": league,
        "category": category,
        "rarity": rarity,
        "item": raw.strip(),
        "filters": [{"id": ident, **({"min": low} if low else {}), **({"max": high} if high else {})}
                    for ident, low, high in filters],
        "low": round(assessment.low, 3),
        "high": round(assessment.high, 3),
        "currency": summary.currency,
        "level": assessment.level,
        "count": assessment.count,
    }


def entry_key(entry):
    """What makes two lines the same check: the item and its search, not the time or the listings' prices."""
    same = json.dumps([entry["item"], entry["league"], entry["filters"]], ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(same.encode("utf-8")).hexdigest()


def record(directory, entry, *, limit=LIMIT):
    """Append the entry; False where the file cannot be written. Past `limit` bytes the file is rewritten with each
    check's last line only, the newest half. Appending keeps it quick enough for the view's thread."""
    path = log_path(directory)
    with _LOCK:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            line = (json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
            with path.open("ab+") as target:
                # A line a crash cut off ends here, so the new one does not glue onto it (review, 19.12.2026).
                if target.seek(0, 2) and (target.seek(-1, 2), target.read(1))[1] != b"\n":
                    line = b"\n" + line
                target.write(line)
            if path.stat().st_size > limit:
                kept = [json.dumps(line, ensure_ascii=False, sort_keys=True) for line in checks(directory)]
                kept = kept[len(kept) // 2:]
                temporary = path.with_suffix(".tmp")
                temporary.write_bytes(("\n".join(kept) + "\n").encode("utf-8"))
                temporary.replace(path)
        except (OSError, ValueError):
            return False
    return True


def checks(directory):
    """Every logged check, oldest first; of a check logged again (the same item and search) only its last line."""
    path = log_path(directory)
    if not path.exists():
        return []
    found = {}
    # A line cut off in the middle of a character is skipped, not the whole file (review, 19.12.2026).
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
            key = entry_key(entry)
        except (ValueError, KeyError, TypeError):
            continue
        found.pop(key, None)
        found[key] = entry
    return list(found.values())
