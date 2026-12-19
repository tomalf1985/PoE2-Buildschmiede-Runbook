"""An item copied in the game (Ctrl+C or Ctrl+Alt+C, English or German) as the workbench's starting point.

The text gives the base, rarity, item level and modifier lines. Each line is matched against the tiers of the base's
families: numbers stand in as "#", the tier whose ranges hold the values wins, a hybrid tier takes two lines.
"""

from dataclasses import dataclass, field
import re

import poe2_crafting_engine as engine

RARITY = re.compile(r"^(?:Rarity|Seltenheit):\s*(\w+)", re.I)
RARITIES = {"normal": "normal", "magic": "magic", "magisch": "magic", "rare": "rare", "selten": "rare",
            "unique": "unique", "einzigartig": "unique", "currency": "currency", "währung": "currency"}
ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):\s*(\d+)", re.I)
SEPARATOR = re.compile(r"^-{4,}$")
# Ctrl+Alt+C: { Prefix Modifier "Swift" (Tier: 1) — Speed } above the lines of one modifier.
ADVANCED = re.compile(r'^\{\s*(?P<kind>[^"{}()—]+?)\s*(?:"[^"{}]*"\s*)?(?:\((?:Tier|Stufe|Rang):\s*(?P<tier>\d+)\)\s*)?'
                      r"(?:[—-][^{}]*)?\}$", re.I)
ADVANCED_ROLL = re.compile(r"(?<=\d)\([+−-]?\d+(?:\.\d+)?\s*[-–—]\s*[+−-]?\d+(?:\.\d+)?\)")
TAG = re.compile(r"\s*\((implicit|enchant|rune|crafted|fractured|desecrated|augmented|mutated)\)\s*$", re.I)
NUMBER = re.compile(r"[+−-]?\d+(?:[.,]\d+)?")
PLACEHOLDER = 731000
SLOTS = re.compile(engine.RANGE.pattern + r"|" + NUMBER.pattern, re.I)
SUPERIOR = re.compile(r"^(?:Superior|Hochwertige?[nrsm]?)\s+", re.I)
SIDE_WORDS = {"prefix": "prefix", "präfix": "prefix", "suffix": "suffix"}
# Property lines ("Quality: +20%", "Requires: Level 58") and states the item text carries besides its modifiers.
PROPERTY = re.compile(r"^[A-ZÄÖÜ][\w' -]{1,40}: \S")
SKIPPED = re.compile(r"^(?:Corrupted|Verderbt|Unidentified|Nicht identifiziert|Mirrored|Gespiegelt|Note:|Notiz:|"
                     r"Sockets?:|Fassungen?:|Requires|Benötigt|Requirements|Anforderungen|Item Class|Gegenstandsklasse|"
                     r"Quality|Qualität|Twice Corrupted|Doppelt verderbt)", re.I)


class ImportProblem(ValueError):
    """The text is no item the workbench can take: "empty", "unique", "base" or "unsupported"."""


@dataclass
class Imported:
    item: dict
    unread: list = field(default_factory=list)


def _plain_number(text):
    return float(text.replace("−", "-").replace(",", "."))


def _skeleton(text):
    """A line with its numbers as "#": the same for a tier line and for a rolled line of that tier."""
    text = engine.RANGE.sub("#", text)
    text = NUMBER.sub("#", text)
    text = re.sub(r"[+−-]#", "#", text)  # "+(120—139)" in a tier, "+125" on the item
    text = re.sub(r"\s*%", "%", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


def _values(line):
    return [_plain_number(number) for number in NUMBER.findall(line)]


class _Lines:
    """The tier lines of a base's families in the language of the copied text, by skeleton."""

    def __init__(self, db, base, language):
        self.by_shape = {}
        translate = None
        if language == "de":
            from poe2_build_items import _display_line

            translate = _display_line
        for ident in db.profiles.get(base.get("profile"), ()):
            family = db.family(ident)
            if not family:
                continue
            for tier in family["tiers"]:
                lines = tuple(self.shown(line, translate) for line in tier["lines"])
                if lines:
                    shape = tuple(_skeleton(line) for line in lines)
                    self.by_shape.setdefault(shape, []).append((ident, family, tier, lines))

    @staticmethod
    def shown(line, translate):
        if translate is None:
            return line
        ranges = []

        def hold(match):
            ranges.append(match.group(0))
            return str(PLACEHOLDER + len(ranges) - 1)

        text = translate(engine.RANGE.sub(hold, line), "de")
        for index, value in enumerate(ranges):
            text = text.replace(str(PLACEHOLDER + index), value, 1)
        return text


def _fit(tier_lines, rolled_lines):
    """How far a tier misses the rolled values (0 when every value lies in its ranges) and the rolls to keep."""
    rolls, miss = [], 0.0
    for template, line in zip(tier_lines, rolled_lines):
        values = _values(line)
        parts = list(SLOTS.finditer(template))
        if len(parts) != len(values):
            return None, None
        for match, value in zip(parts, values):
            if match.group(1) is not None:
                low, high = sorted((_plain_number(match.group(1)), _plain_number(match.group(2))))
                rolls.append(min(max(value, low), high))
                miss += max(0.0, low - value, value - high)
            elif abs(_plain_number(match.group(0)) - value) > 1e-9:
                miss += abs(_plain_number(match.group(0)) - value)
    return miss, rolls


def _base_key(db, name, rarity, kind_line=""):
    """The workbench's key of a base named in the game: 1.0 name first, then the German and the 0.5 name; a magic
    item's name holds the base between its affix words."""
    from poe2_build_items import _items

    names = {}
    german = _items()
    for key, base in db.bases.items():
        if base.get("release", "released") != "released" or base.get("hidden"):
            continue
        for label in (base.get("name10"), (german.get(key) or {}).get("de"), key):
            if label:
                names.setdefault(label.casefold(), key)
    plain = SUPERIOR.sub("", name.strip()).casefold()
    if plain in names:
        return names[plain]
    if rarity == "magic":
        found = [label for label in names if f" {label} " in f" {plain} "]
        if found:
            return names[max(found, key=len)]
    return None


def read_item(raw, db=None, language=""):
    """The copied text as a workbench item; ImportProblem if it is none. Lines it cannot place come back in unread."""
    db = db or engine.bench()
    lines = [line.strip() for line in (raw or "").lstrip("\ufeff").splitlines()]
    start = next((index for index, line in enumerate(lines) if RARITY.match(line)), None)
    if start is None or start + 1 >= len(lines):
        raise ImportProblem("empty")
    rarity = RARITIES.get(RARITY.match(lines[start]).group(1).casefold())
    if rarity == "unique":
        raise ImportProblem("unique")
    if rarity not in engine.RARITY_ORDER:
        raise ImportProblem("unsupported")
    german = language == "de" or any(line.lower().startswith(("seltenheit", "gegenstandsklasse")) for line in lines)
    name = lines[start + 1]
    following = lines[start + 2] if start + 2 < len(lines) else ""
    base_line = following if rarity == "rare" and following and not SEPARATOR.match(following) else name
    key = _base_key(db, base_line, rarity)
    if key is None:
        raise ImportProblem("base")
    base = db.bases[key]
    level = next((int(match.group(1)) for line in lines if (match := ITEM_LEVEL.match(line))), None)
    level = max(1, min(100, level or 82), base.get("dropLevel") or 1)
    item = engine.new_item(key, level, db)
    item["rarity"] = rarity

    # The modifier lines: everything after the item level that is no property, with the advanced headers as hints.
    level_index = next((index for index, line in enumerate(lines) if ITEM_LEVEL.match(line)), start + 1)
    candidates = []
    hint = None
    for line in lines[level_index + 1:]:
        if not line or SEPARATOR.match(line):
            continue
        if header := ADVANCED.match(line):
            words = header.group("kind").casefold().split()
            hint = {"side": next((SIDE_WORDS[word] for word in words if word in SIDE_WORDS), ""),
                    "tier": int(header.group("tier")) if header.group("tier") else None,
                    "implicit": any(word in ("implicit", "implizit") for word in words)}
            continue
        if SKIPPED.match(line) or PROPERTY.match(line):
            continue
        tag = TAG.search(line)
        kind = tag.group(1).casefold() if tag else ""
        text = ADVANCED_ROLL.sub("", TAG.sub("", line)).strip()
        if kind in ("implicit", "enchant", "rune", "augmented", "mutated") or (hint and hint["implicit"]):
            continue
        candidates.append((text, kind, hint, line))

    table = _Lines(db, base, "de" if german else "en")
    unread = []
    index = 0
    while index < len(candidates):
        placed = False
        for size in (2, 1):
            group = candidates[index:index + size]
            if len(group) < size or len({entry[2] and id(entry[2]) for entry in group}) > 1:
                continue
            shape = tuple(_skeleton(entry[0]) for entry in group)
            options = table.by_shape.get(shape)
            if not options:
                continue
            kind = group[0][1]
            hint = group[0][2] or {}
            ranked = []
            for ident, family, tier, tier_lines in options:
                miss, rolls = _fit(tier_lines, [entry[0] for entry in group])
                if miss is None:
                    continue
                source = family.get("source", "")
                penalty = (0 if (kind == "desecrated") == (source == "Desecrated Modifiers") else 2,
                           0 if source == "Base" else 1,
                           0 if not hint.get("side") or hint["side"] == family["side"] else 3,
                           0 if hint.get("tier") is None or hint["tier"] == tier["t"] else 1)
                ranked.append((miss > 0, sum(penalty), miss, ident, family, tier, rolls))
            # Two lines are one hybrid modifier only when both fit a tier exactly; else they stay two modifiers.
            ranked = [entry for entry in ranked if size == 1 or not entry[0]]
            for *_, ident, family, tier, rolls in sorted(ranked, key=lambda entry: entry[:3]):
                fields = engine.roll_fields(tier)
                rolls = [round(value, field["places"]) for value, field in zip(rolls, fields)]
                row_kind = kind if kind in ("crafted", "fractured", "desecrated") else None
                try:
                    item = engine.set_mod(item, db, ident, tier["id"], tier["t"], rolls, kind=row_kind)
                except engine.CraftError as error:
                    if str(error) == "tier-level":
                        # The copied item is the truth: its level reaches the tier it holds.
                        item = engine.set_mod({**item, "level": max(item["level"], tier["ilvl"])}, db, ident,
                                              tier["id"], tier["t"], rolls, kind=row_kind)
                    else:
                        continue
                placed = True
                break
            if placed:
                index += size
                break
        if not placed:
            unread.append(candidates[index][3])
            index += 1
    return Imported(item, unread)
