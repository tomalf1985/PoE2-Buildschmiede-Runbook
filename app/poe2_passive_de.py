"""Overlay verified German passive records on the English, ID-based build catalogue."""

from functools import lru_cache
import gzip
import json
from pathlib import Path
import re


_LINK = re.compile(r"\[([^\[\]]+)\]")
_NUMBER = re.compile(r"(-?\d+(?:[.,]\d+)?)(\s*%)?")


def effect_numbers(lines):
    """Compare displayed rolls, including percentage units, across both languages: equal when both carry the same
    numbers, in any order."""
    # A sorted list compares like the Counter it replaces, in less time: building the Lexicon catalogue calls this
    # some 35,000 times.
    text = " ".join(lines)
    if "[" in text:
        text = _LINK.sub(lambda m: m[1].split("|")[-1], text)
    return sorted((amount.replace(",", "."), bool(percent)) for amount, percent in _NUMBER.findall(text))


def passive_records(data):
    for ident, row in data["nodes"].items():
        yield str(ident), row
    for position in data.get("plannerTree", {}).get("nodes", {}).values():
        for row in position.get("variants", {}).values():
            yield str(row["id"]), row
        for row in position.get("choices", ()):
            yield str(row["id"]), row


@lru_cache(maxsize=1)
def _bundled():
    with gzip.open(Path(__file__).with_name("poe2_passive_de.json.gz"), "rt", encoding="utf-8") as stream:
        return json.load(stream)


def apply_passive_de(data, supplement=None):
    supplement = supplement or _bundled()
    for ident, row in passive_records(data):
        entry = supplement["nodes"].get(ident)
        if not entry or row.get("name") != entry["name"]:
            continue
        if entry.get("de"):
            previous = row.get("de")
            if previous and previous != entry["de"]:
                row["aliases"] = list(dict.fromkeys((*row.get("aliases", ()), previous)))
            row["de"] = entry["de"]
        # German names GGG has since changed stay findable.
        older = [name for name in entry.get("aliases", ()) if name != row.get("de")]
        if older:
            row["aliases"] = list(dict.fromkeys((*row.get("aliases", ()), *older)))
        stats = row.get("stats", [])
        for profile in entry.get("effects", ()):
            if stats == profile[0] and effect_numbers(stats) == effect_numbers(profile[1]):
                row["statsDe"] = profile[1]
                break


def keep_client_names(data, supplement=None):
    """Put the game client's German names back where the website's shared translations are outdated.

    The shared data can still carry German names from before a patch. Where it holds a name GGG has
    since changed (an alias of the entry), the name the client confirmed (tools/import_client_passive_names.py)
    wins and the old one stays findable. A name edited on purpose, unknown to the supplement, stays.
    """
    supplement = supplement or _bundled()
    for ident, row in passive_records(data):
        entry = supplement["nodes"].get(ident)
        if not entry or not entry.get("client") or row.get("name") != entry["name"]:
            continue
        previous = row.get("de")
        if not previous or previous in entry.get("aliases", ()):
            row["de"] = entry["de"]
