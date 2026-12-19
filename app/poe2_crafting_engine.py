"""Crafting engine of the website's workbench, rebuilt in Python for the Runbook's crafting helper.

The rules follow the website plugin's modules/site/modules/crafting (roll.js, materials.js, rules.js, route-info.js,
compare.js, plan.js) and shared-ui/craft-item.js, item-import.js. The data comes from poe2_crafting_bench.json.gz
(tools/import_crafting_bench.py): the Build Editor's gear catalogue with weights, tier IDs and texts, the guaranteed
modifiers of essences, alloys and liquids, and the workbench's currency list.

Items are plain dicts, copied on every change, so a step never alters the item it started from:
    {"base", "level", "rarity", "mods": [row], "omens": [names], "pending": reveal or None, "quality"}
A row is {"group", "tier", "t", "side", "kind", "rolls", "ignoresLevel"?, "pendingReveal"?, "currency"?}.
Randomness comes from an injected random.Random, so tests replay a fixed seed.
"""

from copy import deepcopy
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import random
import re

DATA = Path(__file__).with_name("poe2_crafting_bench.json.gz")
EXPLICIT = ("explicit", "crafted", "fractured", "desecrated", "unknown")
SIDES = ("prefix", "suffix")
# The client's item class names (ItemClasses, 1.0.0.5.2) in German and English; a base's class is its "type"
# (the crafting window's classes, the Well of Souls helper's guesses).
TYPE_LABELS = {
    "Amulet": ("Amulette", "Amulets"), "Ring": ("Ringe", "Rings"), "Belt": ("Gürtel", "Belts"),
    "Body Armour": ("Körperrüstungen", "Body Armours"), "Helmet": ("Helme", "Helmets"),
    "Gloves": ("Handschuhe", "Gloves"), "Boots": ("Stiefel", "Boots"), "Shield": ("Schilde", "Shields"),
    "Buckler": ("Faustschilde", "Bucklers"), "Focus": ("Fokusse", "Foci"), "Quiver": ("Köcher", "Quivers"),
    "Bow": ("Bögen", "Bows"), "Crossbow": ("Armbrüste", "Crossbows"), "Claw": ("Klauen", "Claws"),
    "Dagger": ("Dolche", "Daggers"), "Flail": ("Flegel", "Flails"), "Spear": ("Speere", "Spears"),
    "One Hand Axe": ("Einhandäxte", "One Hand Axes"), "One Hand Mace": ("Einhandstreitkolben", "One Hand Maces"),
    "One Hand Sword": ("Einhandschwerter", "One Hand Swords"), "Two Hand Axe": ("Zweihandäxte", "Two Hand Axes"),
    "Two Hand Mace": ("Zweihandstreitkolben", "Two Hand Maces"),
    "Two Hand Sword": ("Zweihandschwerter", "Two Hand Swords"), "Quarterstaff": ("Kampfstäbe", "Quarterstaves"),
    "Staff": ("Stäbe", "Staves"), "Wand": ("Zauberstäbe", "Wands"), "Sceptre": ("Zepter", "Sceptres"),
    "Talisman": ("Talismane", "Talismans"), "TrapTool": ("Fallen", "Traps"), "Jewel": ("Juwelen", "Jewels"),
    "Charm": ("Phiolen", "Charms"), "Life Flask": ("Lebensfläschchen", "Life Flasks"),
    "Mana Flask": ("Manafläschchen", "Mana Flasks"),
}
RARITY_ORDER = ("normal", "magic", "rare")
FLOORS = {"alchemy": (0,), "transmute": (0, 44, 70), "augment": (0, 44, 70), "regal": (0, 35, 50),
          "exalt": (0, 35, 50), "annul": (0,), "chaos": (0, 35, 50)}
ALLOWED_RARITY = {"transmute": ("normal",), "augment": ("magic",), "regal": ("magic",), "alchemy": ("normal", "magic"),
                  "exalt": ("rare",), "chaos": ("rare",), "annul": ("magic", "rare")}
BASIC = {"transmute": "Orb of Transmutation", "augment": "Orb of Augmentation", "alchemy": "Orb of Alchemy",
         "regal": "Regal Orb", "exalt": "Exalted Orb", "annul": "Orb of Annulment", "chaos": "Chaos Orb"}
GRADES = ("", "Greater ", "Perfect ")
MOD_SOURCES = ("Essence", "Perfect Essence / Alloy", "Liquid Emotions")
RITUAL = {"Annulment": "annul", "Coronation": "regal", "Erasure": "chaos", "Exaltation": "exalt",
          "Alchemy": "alchemy", "Crystallisation": "essence", "Necromancy": "bone"}
SPECIAL_OMENS = {
    "Omen of Light": {"step": "annul", "removeKind": "desecrated"},
    "Omen of Whittling": {"step": "chaos", "lowest": True},
    "Omen of Greater Annulment": {"step": "annul", "count": 2},
    "Omen of Greater Exaltation": {"step": "exalt", "count": 2},
    "Omen of Homogenising Coronation": {"step": "regal", "homogeneous": True},
    "Omen of Homogenising Exaltation": {"step": "exalt", "homogeneous": True},
    "Omen of the Liege": {"step": "bone", "abyssTag": "amanamu_mod"},
    "Omen of the Sovereign": {"step": "bone", "abyssTag": "ulaman_mod"},
    "Omen of the Blackblooded": {"step": "bone", "abyssTag": "kurgal_mod"},
}
ECHO = "Omen of Abyssal Echoes"
LICH_TAGS = ("amanamu_mod", "kurgal_mod", "ulaman_mod")
LEGACY_OMENS = {"Omen of Sinistral Alchemy", "Omen of Dextral Alchemy", "Omen of Sinistral Coronation",
                "Omen of Dextral Coronation", "Omen of Greater Annulment"}
ORB_STEPS = {"transmute", "augment", "regal", "exalt", "chaos", "alchemy"}
SUPPORTED_OMEN_STEPS = {"regal", "exalt", "annul", "chaos", "alchemy", "essence", "bone"}
STATUS_ORDER = {"reveal": 0, "guaranteed": 0, "revealRoll": 1, "random": 2, "divine": 2, "echo": 3, "desecrate": 3,
                "setup": 4, "retryReveal": 5}
# plan.js: the material groups the helper may suggest; "premium" covers rare and expensive materials.
CATEGORIES = ("Currency", "Essences", "Abyss", "Ritual", "Expedition", "premium")
PREMIUM = re.compile(r"^(Greater |Perfect |Ancient |Altered )")
RANGE = re.compile(r"\(([+−-]?\d+(?:\.\d+)?)\s*(?:—|–|to|-)\s*([+−-]?\d+(?:\.\d+)?)\)", re.I)
LIQUID_JEWEL = re.compile(r"^(?:Time-Lost )?(?:Ruby|Emerald|Sapphire|Diamond)$")
ARMOUR = {"Body Armour", "Helmet", "Gloves", "Boots", "Shield", "Buckler", "Focus"}
MARTIAL = {"Bow", "Crossbow", "Claw", "Dagger", "Flail", "Quarterstaff", "Spear", "Talisman", "One Hand Axe",
           "One Hand Mace", "One Hand Sword", "Two Hand Axe", "Two Hand Mace", "Two Hand Sword"}


class CraftError(Exception):
    """A craft the item's state does not allow; the reason is a short code as on the website."""


@lru_cache(maxsize=1)
def bench():
    with gzip.open(DATA, "rt", encoding="utf-8") as source:
        return Bench(json.load(source))


class Bench:
    def __init__(self, data):
        self.data = data
        self.bases = data["bases"]
        self.profiles = {name: tuple(ids) for name, ids in data["profiles"].items()}
        self.families = data["families"]
        # Per profile: the families a Breach desecration adds to the Well of Souls (tools/import_breach_desecration.py).
        self.breach = {name: tuple(ids) for name, ids in data.get("breach", {}).items()}
        self.guaranteed = data["guaranteed"]
        self.currencies = data["currencies"]
        self.version = data.get("catalogue", {}).get("version", "")
        # Per profile: "estimated" (every tier has the community's estimate as PoE2DB shows it for 1.0), "partial" or
        # "unknown" (tiers without an estimate roll with the placeholder 1; tools/import_poe2db_weights.py).
        self.weights = data.get("profileWeights", {})
        # Where the pools and weights come from: client version, weight source and when its pages were fetched.
        self.client = data.get("client", {})

    def family(self, ident):
        return self.families.get(ident)

    def tier(self, group, tier_id, rank=None):
        family = self.families.get(group)
        if not family:
            return None
        choices = [tier for tier in family["tiers"] if str(tier["id"]) == str(tier_id) and (rank is None or tier["t"] == rank)]
        return choices[0] if len(choices) == 1 else None


# ---------------------------------------------------------------- values

def _number(text):
    return float(text.replace("−", "-").replace(",", "."))


def _decimals(text):
    return len(text.partition(".")[2])


def roll_fields(tier):
    fields = []
    for line in tier["lines"]:
        for match in RANGE.finditer(line):
            a, b = match.group(1), match.group(2)
            low, high = sorted((_number(a), _number(b)))
            places = max(_decimals(a), _decimals(b))
            step = 10 ** -places
            value = round(round((low + high) / (2 * step)) * step, places)
            fields.append({"min": low, "max": high, "step": step, "places": places, "value": value})
    return fields


def _plain(value):
    return str(int(value)) if float(value).is_integer() else str(value)


def rolled(lines, values):
    index = 0

    def replace(match):
        nonlocal index
        value = values[index] if values and index < len(values) else None
        index += 1
        return _plain(value) if value is not None else match.group(0)

    return [RANGE.sub(replace, line) for line in lines]


def roll_field(field, rng):
    count = 1 + round((field["max"] - field["min"]) / field["step"])
    return round(field["min"] + math.floor(rng.random() * count) * field["step"], field["places"])


def valid_rolls(rolls, fields):
    if not isinstance(rolls, (list, tuple)) or len(rolls) != len(fields):
        return False
    for value, field in zip(rolls, fields):
        if not (field["min"] - 1e-9 <= value <= field["max"] + 1e-9):
            return False
        index = (value - field["min"]) / field["step"]
        if abs(index - round(index)) > 1e-7:
            return False
    return True


def target_range(tier):
    """craft-item.js targetRange: the bounds of a single-line tier with one fixed value or one range."""
    if not tier or len(tier["lines"]) != 1:
        return None
    line = tier["lines"][0]
    if re.search(r"(?:^|\s)[−-]\d|\([−-]", line):
        return None
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", line)]
    if len(numbers) == 1:
        return numbers[0], numbers[0]
    if len(numbers) == 2 and re.search(r"\([\d.]+\s*[-–—]\s*[\d.]+\)", line):
        return numbers[0], numbers[1]
    return None


def row_lines(row, db=None):
    """The modifier text of a row with its rolled values."""
    if row.get("pendingReveal"):
        return ["Unrevealed modifier"]
    tier = (db or bench()).tier(row["group"], row["tier"], row.get("t"))
    return rolled(tier["lines"], row.get("rolls")) if tier else []


# ---------------------------------------------------------------- item model (craft-item.js)

def new_item(base, level, db=None):
    db = db or bench()
    if base not in db.bases:
        raise CraftError("base")
    return {"base": base, "level": int(level), "rarity": "normal", "mods": [], "omens": [], "pending": None, "quality": 0}


def _base(item, db):
    return db.bases.get(item["base"])


def locked(item, db):
    base = _base(item, db)
    return not base or base.get("craftable") is False or item["rarity"] not in ("normal", "magic", "rare")


def changeable(row, item, db):
    return bool(row) and not locked(item, db) and row["kind"] in EXPLICIT and row["kind"] != "fractured"


def limits(item, db, rarity=None):
    rarity = rarity or item["rarity"]
    base = _base(item, db)
    if not base:
        return None
    if rarity == "normal":
        return [0, 0]
    caps = base.get("caps")
    cap = None
    if rarity == "rare" and base.get("rarity") != "magic":
        cap = list(caps) if caps else None
    if rarity == "magic" and (base.get("rarity") == "magic" or (caps and all(n == 3 for n in caps))
                              or (base.get("slot") == "jewel" and caps and all(n == 2 for n in caps))):
        cap = [1, 1]
    if not cap or rarity != "rare" or not LIQUID_JEWEL.match(item["base"]):
        return cap
    profile = db.profiles.get(base.get("profile"), ())
    for row in item["mods"]:
        family = db.family(row["group"])
        if not family or family["group"] != "PrefixSuffixAllowed" or row["group"] not in profile:
            continue
        if row["tier"] == "CraftedJewelAdditionalSuffixAllowed":
            return [cap[0], cap[1] + 1]
        if row["tier"] == "CraftedJewelAdditionalPrefixAllowed":
            return [cap[0] + 1, cap[1]]
    return cap


def _free_slots(item, rarity, cap, prefixes, suffixes):
    if not cap:
        return None
    free = [cap[0] - prefixes, cap[1] - suffixes]
    if all(n >= 0 for n in free):
        return free
    if (rarity == "rare" and LIQUID_JEWEL.match(item["base"]) and cap == [2, 2] and prefixes <= 3 and suffixes <= 3
            and prefixes + suffixes <= 5):
        return [max(0, n) for n in free]
    return None


def inspect(item, db):
    mods = [row for row in item["mods"] if row["kind"] in EXPLICIT]
    prefixes = sum(1 for row in mods if row["side"] == "prefix")
    suffixes = sum(1 for row in mods if row["side"] == "suffix")
    free = _free_slots(item, item["rarity"], limits(item, db), prefixes, suffixes)
    return {"rarity": item["rarity"], "prefixes": prefixes, "suffixes": suffixes,
            "freePrefixes": free[0] if free else None, "freeSuffixes": free[1] if free else None}


def _space(item, db, side, index=-1, rarity=None):
    rarity = rarity or item["rarity"]
    retained = [row for i, row in enumerate(item["mods"]) if i != index]
    remaining = {**item, "mods": retained}
    cap = limits(remaining, db, rarity)
    if not cap:
        return "capacity"
    rows = [row for row in retained if row["kind"] in EXPLICIT]
    if any(not row["side"] for row in rows):
        return "unresolved"
    free = _free_slots(item, rarity, cap, sum(1 for r in rows if r["side"] == "prefix"),
                       sum(1 for r in rows if r["side"] == "suffix"))
    if not free:
        return "capacity"
    if not side or (0 <= index < len(item["mods"]) and item["mods"][index]["side"] == side):
        return ""
    return "" if free[SIDES.index(side)] > 0 else "capacity"


def _group_conflict(item, db, ident, index=-1):
    key = (db.family(ident) or {}).get("group")
    for i, row in enumerate(item["mods"]):
        if i == index or row["kind"] not in EXPLICIT or not row["group"]:
            continue
        if row["group"] == ident or (key and key == (db.family(row["group"]) or {}).get("group")):
            return True
    return False


def family_list(item, db, side, index=-1, manual=False):
    """craft-item.js list: the families of a side the item can take, with their tiers up to its level."""
    if locked(item, db) or not item.get("level") or side not in SIDES or _space(item, db, side, index):
        return []
    if index != -1 and not changeable(item["mods"][index], item, db):
        return []
    result = []
    for ident in db.profiles.get(_base(item, db).get("profile"), ()):
        family = db.family(ident)
        if not family or family["side"] != side or _group_conflict(item, db, ident, index):
            continue
        tiers = [tier for tier in family["tiers"] if tier["ilvl"] <= item["level"] or manual]
        if tiers:
            result.append({"id": ident, "family": family, "tiers": tiers})
    return result


def level_requirement(item, db):
    base = _base(item, db) or {}
    affix = 0
    for row in item["mods"]:
        if row["kind"] not in EXPLICIT or not row["group"] or row.get("ignoresLevel"):
            continue
        tier = db.tier(row["group"], row["tier"], row.get("t"))
        if tier:
            affix = max(affix, tier["ilvl"])
    return max(1, base.get("dropLevel") or 1, affix)


def set_level(item, db, level):
    if not isinstance(level, int) or not 1 <= level <= 100:
        raise CraftError("level")
    for row in item["mods"]:
        tier = db.tier(row["group"], row["tier"], row.get("t")) if row["group"] else None
        if tier and not row.get("ignoresLevel") and tier["ilvl"] > level:
            raise CraftError("tier-level")
    return {**deepcopy(item), "level": level}


def set_rarity(item, db, value):
    if value == item["rarity"]:
        return deepcopy(item)
    if locked(item, db):
        raise CraftError("locked")
    if value not in ("normal", "magic", "rare") or (value == "rare" and _base(item, db).get("rarity") == "magic"):
        raise CraftError("rarity")
    if error := _space(item, db, "", -1, value):
        raise CraftError(error)
    result = deepcopy(item)
    result["rarity"] = value
    return result


def set_mod(item, db, group, tier_id, rank=None, rolls=None, index=-1, guaranteed=False, kind=None):
    if locked(item, db):
        raise CraftError("locked")
    if not item.get("level"):
        raise CraftError("level")
    previous = item["mods"][index] if 0 <= index < len(item["mods"]) else None
    if previous and not changeable(previous, item, db):
        raise CraftError("locked")
    family = db.family(group)
    if (not family or group not in db.profiles.get(_base(item, db).get("profile"), ())
            or _group_conflict(item, db, group, index)):
        raise CraftError("group")
    tier = db.tier(group, tier_id, rank)
    if not tier:
        raise CraftError("tier")
    if not guaranteed and tier["ilvl"] > item["level"]:
        raise CraftError("tier-level")
    if error := _space(item, db, family["side"], index):
        raise CraftError(error)
    fields = roll_fields(tier)
    rolls = list(rolls) if rolls is not None else [field["value"] for field in fields]
    if not valid_rolls(rolls, fields):
        raise CraftError("roll")
    if guaranteed:
        kind = "desecrated" if kind == "desecrated" else "crafted"
    elif not kind:
        kind = (previous["kind"] if previous and previous["group"] == group
                else "desecrated" if family["source"] == "Desecrated Modifiers" else "explicit")
    row = {"group": group, "tier": tier["id"], "t": tier["t"], "side": family["side"], "kind": kind, "rolls": rolls}
    if guaranteed:
        row["ignoresLevel"] = True
    result = deepcopy(item)
    if previous:
        result["mods"][index] = row
    else:
        result["mods"].append(row)
    return result


def remove(item, db, index):
    if not 0 <= index < len(item["mods"]):
        raise CraftError("index")
    row = item["mods"][index]
    if not changeable(row, item, db):
        raise CraftError("locked")
    result = deepcopy(item)
    del result["mods"][index]
    if row.get("pendingReveal"):
        result["pending"] = None
    return result


def manual_rarity(item, side_to_add=""):
    counts = {"prefix": 0, "suffix": 0}
    for row in item["mods"]:
        if row["kind"] in EXPLICIT:
            if row["side"] not in counts:
                return None
            counts[row["side"]] += 1
    if side_to_add:
        counts[side_to_add] += 1
    if counts["prefix"] > 1 or counts["suffix"] > 1:
        return "rare"
    return "magic" if counts["prefix"] + counts["suffix"] else "normal"


def _manual_target(item, db, side):
    """The rarity an item needs to take one more modifier of this side by hand: it only rises, so a rarity set by hand
    stays while it holds the modifiers ("unresolved" or "capacity" when no rarity fits)."""
    needed = manual_rarity(item, side)
    if needed is None:
        raise CraftError("unresolved")
    current = item["rarity"] if item["rarity"] in RARITY_ORDER else needed
    rarity = max(needed, current, key=RARITY_ORDER.index)
    if rarity == "rare" and _base(item, db).get("rarity") == "magic":
        raise CraftError("capacity")
    return rarity


def manual_add(item, db, group, tier_id, rank=None, rolls=None):
    """Manual crafting: the item rises to the rarity its affix count needs, as on the website's "+ Prefix"."""
    family = db.family(group)
    if not family:
        raise CraftError("group")
    draft = set_rarity(item, db, _manual_target(item, db, family["side"]))
    return set_mod(draft, db, group, tier_id, rank, rolls)


def manual_families(item, db, side):
    """The families "+ Prefix" and "+ Suffix" offer: those the item could take at the rarity the new modifier needs.
    A normal item thus offers both sides, though it has no free slot yet."""
    if locked(item, db) or side not in SIDES:
        return []
    try:
        draft = set_rarity(item, db, _manual_target(item, db, side))
    except CraftError:
        return []
    return family_list(draft, db, side)


def manual_remove(item, db, index):
    """Removing a modifier by hand keeps the rarity: a rare item with one modifier left stays rare, as after an
    Orb of Annulment."""
    return remove(item, db, index)


def manual_set_rarity(item, db, value):
    """The rarity chosen by hand, to start from an item one already has. Normal takes the explicit modifiers off; magic
    and rare keep them while they fit (else "capacity")."""
    if value == "normal" and item["rarity"] != "normal":
        if locked(item, db):
            raise CraftError("locked")
        result = deepcopy(item)
        result["mods"] = [row for row in result["mods"] if row["kind"] not in EXPLICIT]
        result["pending"] = None
        result["rarity"] = "normal"
        return result
    return set_rarity(item, db, value)


def rows(item, db):
    return [{**row, "index": index, "editable": changeable(row, item, db)} for index, row in enumerate(item["mods"])]


# ---------------------------------------------------------------- rolling (roll.js)

def eligible_tiers(tiers, floor):
    allowed = [tier for tier in tiers if (tier.get("weight") or 0) > 0]
    if not allowed:
        return []
    effective = min(floor, max(tier["ilvl"] for tier in allowed))
    return [tier for tier in allowed if tier["ilvl"] >= effective]


def addition_pool(item, db, floor, side="", tags=()):
    pool = []
    for key in (side,) if side else SIDES:
        for entry in family_list(item, db, key):
            family = entry["family"]
            if family["source"] != "Base" or (tags and not any(tag in tags for tag in family["tags"])):
                continue
            for tier in eligible_tiers(entry["tiers"], floor):
                pool.append({"group": entry["id"], "tier": tier})
    return pool


def choose_weighted(pool, rng):
    total = sum(row["tier"].get("weight") or 0 for row in pool)
    if not total > 0:
        return None
    value = rng.random() * total
    for row in pool:
        value -= row["tier"].get("weight") or 0
        if value < 0:
            return row
    return pool[-1]


def insert(item, db, row, rng, kind="", guaranteed=False):
    if not row:
        raise CraftError("pool")
    tier = row["tier"]
    rolls = [roll_field(field, rng) for field in roll_fields(tier)]
    result = set_mod(item, db, row["group"], tier["id"], tier["t"], rolls, guaranteed=guaranteed,
                     kind=kind if guaranteed else None)
    if kind and not guaranteed:
        result["mods"][-1]["kind"] = kind
    return result


def eligible_removals(item, db, rule=None):
    rule = rule or {}
    found = [row for row in rows(item, db) if row["editable"]
             and (not rule.get("removeSide") or row["side"] == rule["removeSide"])
             and (not rule.get("removeKind") or row["kind"] == rule["removeKind"])]
    if rule.get("lowest"):
        levels = []
        for row in found:
            tier = None if row.get("pendingReveal") else db.tier(row["group"], row["tier"], row.get("t"))
            levels.append(1 if row.get("pendingReveal") else tier["ilvl"] if tier else None)
        if any(level is None for level in levels):
            return []
        lowest = min(levels) if levels else 0
        found = [row for row, level in zip(found, levels) if level == lowest]
    return found


def prepare(item, db, step, grade=0, rule=None):
    rule = rule or {}
    if step not in FLOORS or grade >= len(FLOORS[step]):
        raise CraftError("unavailable")
    base = _base(item, db)
    info = inspect(item, db)
    if (not base or base.get("craftable") is False or unidentified(item, db) or info["freePrefixes"] is None
            or not item.get("level")):
        raise CraftError("unavailable")
    floor = FLOORS[step][grade]
    if item["level"] < floor:
        raise CraftError("level")
    if item["rarity"] not in ALLOWED_RARITY[step]:
        raise CraftError("rarity")
    count = rule.get("count") or 1
    draft = item
    if step in ("annul", "chaos"):
        removable = eligible_removals(draft, db, rule)
        if len(removable) < count:
            raise CraftError("capacity")
        if step == "annul":
            return {"draft": draft, "removable": removable, "count": count}
        branches = []
        for row in removable:
            removed = remove(draft, db, row["index"])
            pool = addition_pool(removed, db, floor)
            branches.append({"draft": removed, "pool": pool, "count": 1} if pool else None)
        if not any(branches):
            raise CraftError("pool")
        return {"branches": branches}
    if step == "alchemy":
        for row in reversed(eligible_removals(draft, db)):
            draft = remove(draft, db, row["index"])
        count = 4 - sum(1 for row in draft["mods"] if row["kind"] == "fractured")
    if step in ("transmute", "regal", "alchemy"):
        draft = set_rarity(draft, db, "magic" if step == "transmute" else "rare")
    after = inspect(draft, db)
    if (after["freePrefixes"] or 0) + (after["freeSuffixes"] or 0) < count:
        raise CraftError("capacity")
    side = rule.get("addSide") or ""
    free_side = lambda key: after["freePrefixes"] if key == "prefix" else after["freeSuffixes"]
    if step == "exalt" and side and free_side(side) < count:
        raise CraftError("capacity")
    if step == "alchemy" and side and not free_side(side):
        side = ""
    tags = ()
    if rule.get("homogeneous"):
        tags = tuple(dict.fromkeys(tag for row in draft["mods"] if row["side"] and row["group"]
                                   for tag in (db.family(row["group"]) or {}).get("tags", ())))
        if not tags:
            raise CraftError("pool")
    pool = addition_pool(draft, db, floor, side, tags)
    if step == "exalt" and side and count > 1 and len({db.family(r["group"])["group"] for r in pool}) < count:
        raise CraftError("pool")
    if not pool:
        raise CraftError("pool")
    return {"draft": draft, "pool": pool, "count": count}


def can_apply(item, db, step, grade=0, rule=None):
    try:
        prepare(item, db, step, grade, rule)
    except CraftError:
        return False
    return True


def apply_step(item, db, step, rng, grade=0, rule=None):
    rule = rule or {}
    plan = prepare(item, db, step, grade, rule)
    if "branches" in plan:
        plan = rng.choice(plan["branches"])
        if not plan:
            raise CraftError("pool")
    draft = plan["draft"]
    if "removable" in plan:
        for _ in range(plan["count"]):
            choices = eligible_removals(draft, db, rule)
            if not choices:
                raise CraftError("capacity")
            draft = remove(draft, db, rng.choice(choices)["index"])
        return draft
    pool = plan["pool"]
    floor = FLOORS[step][grade]
    for index in range(plan["count"]):
        if index:
            remaining = inspect(draft, db)
            side = rule.get("addSide")
            force = side and (remaining["freePrefixes"] if side == "prefix" else remaining["freeSuffixes"]) > 0
            pool = addition_pool(draft, db, floor, side if force else "")
        draft = insert(draft, db, choose_weighted(pool, rng), rng)
    return draft


def can_roll_target(item, db, action, accepts):
    try:
        plan = prepare(item, db, action.step, action.grade, action.rule)
    except CraftError:
        return False
    branches = plan.get("branches") or [plan]
    if any(branch and any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"]) for row in branch.get("pool", ()))
           for branch in branches):
        return True
    side = action.rule.get("addSide")
    if action.step != "alchemy" or not side or "pool" not in plan:
        return False
    info = inspect(plan["draft"], db)
    forced = info["freePrefixes"] if side == "prefix" else info["freeSuffixes"]
    distinct = {db.family(row["group"])["group"] for row in plan["pool"]}
    if plan["count"] <= forced or len(distinct) < forced:
        return False
    other = "suffix" if side == "prefix" else "prefix"
    return any(len(distinct) - (db.family(row["group"])["group"] in distinct) >= forced
               and accepts(row["group"], row["tier"]["t"], row["tier"]["id"])
               for row in addition_pool(plan["draft"], db, FLOORS["alchemy"][action.grade], other))


def unidentified(item, db):
    for row in item["mods"]:
        if row["kind"] not in EXPLICIT or (row["kind"] == "desecrated" and row.get("pendingReveal") and row["side"] in SIDES):
            continue
        family = db.family(row["group"])
        if row["kind"] == "unknown" or not family or family["side"] != row["side"] or not family["group"]:
            return True
    return False


# ---------------------------------------------------------------- materials (materials.js)

class Action:
    """A craft the item allows now. apply(rng) returns the new item or raises CraftError."""

    def __init__(self, category, name, step="", detail="", apply=None, **params):
        self.category, self.name, self.step, self.detail = category, name, step, detail
        self._apply = apply
        self.grade = params.pop("grade", 0)
        self.rule = params.pop("rule", None) or {}
        self.min_level = params.pop("minLevel", 0)
        self.outcomes = params.pop("outcomes", None)
        self.removals = params.pop("removals", ())
        self.sides = params.pop("sides", ())
        self.candidates = params.pop("candidates", ())
        self.can_reveal_target = params.pop("canRevealTarget", None)
        self.removes_existing = params.pop("removesExisting", False)
        self.skip_omen = params.pop("skipOmen", False)
        self.disabled = params.pop("disabled", False)
        self.omens = params.pop("omens", ())
        self.ident = params.pop("ident", "")
        self.next_category = params.pop("nextCategory", "")
        if params:
            raise TypeError("Unknown action fields: " + ", ".join(params))

    def apply(self, rng=None):
        return self._apply(rng or random.Random())

    def __repr__(self):
        return f"Action({self.name!r}, {self.step!r})"


def omen_rule(name):
    match = re.match(r"^Omen of (Dextral|Sinistral) (\w+)$", name)
    if match and match.group(2) in RITUAL:
        step, side = RITUAL[match.group(2)], "suffix" if match.group(1) == "Dextral" else "prefix"
        return {"step": step, **({"removeSide": side} if step in ("annul", "chaos", "essence") else {"addSide": side})}
    rule = SPECIAL_OMENS.get(name)
    return dict(rule) if rule else None


def combined_rule(names):
    if not names:
        return {}
    if len(names) == 1:
        return omen_rule(names[0])
    if len(names) != 2:
        return None
    first, second = omen_rule(names[0]), omen_rule(names[1])
    if not first or not second or first["step"] != second["step"]:
        return None
    side = first if first.get("removeSide") or first.get("addSide") else second
    other = second if side is first else first
    valid = ((side["step"] == "annul" and side.get("removeSide") and other.get("count") == 2)
             or (side["step"] == "exalt" and side.get("addSide") and other.get("count") == 2)
             or (side["step"] == "chaos" and side.get("removeSide") and other.get("lowest")))
    return {**side, **other} if valid else None


def _explicit_rows(item):
    return [row for row in item["mods"] if row["side"]]


def _upgrades_magic(record):
    return record["family"] == "Essences" and re.match(r"^Upgrades a Magic item", record.get("effect") or "", re.I)


def _guaranteed_plan(item, db, record, entries, rule):
    natural = _upgrades_magic(record)
    if item["rarity"] != ("magic" if natural else "rare"):
        return None
    if record["name"] == "Essence of the Abyss" and any(r["kind"] == "desecrated" for r in _explicit_rows(item)):
        return None
    crafted = sum(1 for r in _explicit_rows(item) if r["kind"] == "crafted"
                  or (db.family(r["group"]) or {}).get("source") in MOD_SOURCES)
    if crafted >= 1:
        return None
    profile = db.profiles.get(_base(item, db).get("profile"), ())
    candidates = []
    for ref in entries:
        family = db.family(ref["group"])
        tier = next((t for t in family["tiers"] if t["id"] == ref["tier"]), None) if family else None
        if family and tier and ref["group"] in profile:
            candidates.append({"group": ref["group"], "tier": tier, "side": family["side"], "exclusion": family["group"]})
    if not candidates:
        return None
    try:
        draft = set_rarity(item, db, "rare") if natural else item
    except CraftError:
        return None
    removable = [] if natural else eligible_removals(item, db, rule)
    caps = limits(draft, db)
    if not caps:
        return None
    pathways = []
    for candidate in candidates:
        groups = _explicit_rows(draft)
        if any((db.family(r["group"]) or {}).get("group") == candidate["exclusion"] for r in groups):
            continue
        count = sum(1 for r in groups if r["side"] == candidate["side"])
        limit = caps[SIDES.index(candidate["side"])]
        eligible = [row for row in removable if count - (row["side"] == candidate["side"]) < limit]
        if (count < limit) if natural else eligible:
            pathways.append((candidate, eligible))
    if not pathways:
        return None
    outcomes = [{"group": c["group"], "rank": c["tier"]["t"], "tier": c["tier"]["id"]} for c, _ in pathways]
    effects = list(dict.fromkeys(" / ".join(c["tier"]["lines"]) for c, _ in pathways))
    removals = sorted({row["index"] for _, eligible in pathways for row in eligible})

    def apply(rng):
        candidate, eligible = rng.choice(pathways)
        before = draft if natural else remove(draft, db, rng.choice(eligible)["index"])
        return insert(before, db, candidate, rng, "crafted", guaranteed=True)

    return {"outcomes": outcomes, "effects": effects, "removals": removals, "apply": apply}


def bone_kind(base, name):
    if name.endswith("Collarbone"):
        return base.get("slot") in ("ring", "amulet", "belt")
    if name.endswith("Jawbone"):
        return base.get("slot") == "main" or base.get("type") == "Quiver"
    if name.endswith("Rib"):
        return base.get("slot") in ("helm", "gloves", "body", "boots") or base.get("type") in ("Shield", "Buckler", "Focus")
    return name == "Preserved Cranium" and base.get("type") == "Jewel"


def _reveal_pool(item, db, side, floor, altered, breach=False):
    """The rows the Well of Souls draws from for a hidden side; `breach` adds the Breach desecration's own modifiers
    (bench["breach"]), which only the Well of Souls helper asks for."""
    pool = []
    sources = ("Base", "Desecrated Modifiers", *(("Otherworldly",) if altered else ()))
    for entry in family_list(item, db, side):
        family = entry["family"]
        if family["source"] not in sources:
            continue
        for tier in eligible_tiers(entry["tiers"], floor):
            tags = list(family["tags"])
            lich = [tag for tag in tags if tag in LICH_TAGS]
            if len(lich) > 1:
                match = re.search(r"Amanamu|Kurgal|Ulaman", str(tier["id"]), re.I)
                own = (match.group(0).lower() + "_mod") if match else ""
                tags = [tag for tag in tags if tag not in lich or tag == own]
            pool.append({"group": entry["id"], "tier": tier, "source": family["source"], "tags": tags})
    if breach and not locked(item, db) and item.get("level") and side in SIDES and not _space(item, db, side):
        for ident in db.breach.get((_base(item, db) or {}).get("profile"), ()):
            family = db.family(ident)
            if not family or family["side"] != side or _group_conflict(item, db, ident):
                continue
            tiers = [tier for tier in family["tiers"] if tier["ilvl"] <= item["level"]]
            for tier in eligible_tiers(tiers, floor):
                pool.append({"group": ident, "tier": tier, "source": family["source"], "tags": list(family["tags"])})
    return pool


def _generate_reveal(item, db, side, floor, special, altered, rng):
    pool = _reveal_pool(item, db, side, floor, altered)
    result = []
    for index in range(3):
        if not pool:
            break
        allowed = [row for row in pool if special in row["tags"]] if special and index == 0 else pool
        selected = choose_weighted(allowed, rng)
        if not selected:
            return []
        result.append({"group": selected["group"], "tier": selected["tier"]["id"], "t": selected["tier"]["t"]})
        group = db.family(selected["group"])["group"]
        pool = [row for row in pool if db.family(row["group"])["group"] != group]
    return result


def _bone_plan(item, db, base, name, rule):
    if not bone_kind(base, name) or item["rarity"] != "rare" or any(r["kind"] == "desecrated" for r in _explicit_rows(item)):
        return None
    if rule.get("abyssTag") and not re.search(r"Jawbone|Collarbone", name):
        return None
    if name.startswith("Gnawed ") and item["level"] > 64:
        return None
    floor = 40 if name.startswith("Ancient ") else 0
    mark = next((row for row in rows(item, db) if (db.family(row["group"]) or {}).get("group") == "AbyssTargetMod"), None)
    if mark and not mark["editable"]:
        return None
    origin = remove(item, db, mark["index"]) if mark else item
    info = inspect(origin, db)
    available = [side for side in SIDES if (info["freePrefixes"] if side == "prefix" else info["freeSuffixes"]) > 0]
    target_side = (mark or {}).get("side") or rule.get("addSide")
    new_sides = [side for side in available if not target_side or side == target_side]
    removals = [] if available else eligible_removals(origin, db, {"removeSide": rule.get("addSide")})
    if not new_sides and not removals:
        return None
    reveal_floor = max(floor, math.ceil(item["level"] * 0.4)) if mark else floor
    altered = name.startswith("Altered ")

    def branches():
        if new_sides:
            return [(side, origin) for side in new_sides]
        return [(row["side"], remove(origin, db, row["index"])) for row in removals]

    def can_reveal_target(accepts):
        if item["level"] < floor:
            return False
        for side, branch in branches():
            pool = _reveal_pool(branch, db, side, reveal_floor, altered)
            if not rule.get("abyssTag"):
                if any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"]) for row in pool):
                    return True
                continue
            first = [row for row in pool if rule["abyssTag"] in row["tags"]]
            if any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"])
                   and (rule["abyssTag"] in row["tags"]
                        or any(db.family(o["group"])["group"] != db.family(row["group"])["group"] for o in first))
                   for row in pool):
                return True
        return False

    def apply(rng):
        if item["level"] < floor:
            raise CraftError("unavailable")
        if new_sides:
            side, draft = rng.choice(new_sides), deepcopy(origin)
        else:
            row = rng.choice(removals)
            side, draft = row["side"], remove(origin, db, row["index"])
        options = _generate_reveal(draft, db, side, reveal_floor, rule.get("abyssTag") or "", altered, rng)
        if not options:
            raise CraftError("unavailable")
        draft["pending"] = {"options": options, "currency": name, "side": side, "floor": reveal_floor,
                            "altered": altered, "special": rule.get("abyssTag") or "", "echoUsed": False}
        draft["mods"].append({"group": "", "tier": "", "t": None, "side": side, "kind": "desecrated", "rolls": [],
                              "pendingReveal": True, "currency": name})
        return draft

    return {"minLevel": floor, "sides": new_sides or sorted({row["side"] for row in removals}),
            "removals": [mark["index"]] if mark else [] if new_sides else [row["index"] for row in removals],
            "skipOmen": bool(mark and rule.get("addSide")), "removesExisting": bool(mark or not new_sides),
            "canRevealTarget": can_reveal_target, "apply": apply}


def _reveal_choices(item, db, display):
    pending = item.get("pending")
    reserved = [row for row in item["mods"] if row.get("pendingReveal")]
    if (not pending or len(reserved) != 1 or reserved[0]["kind"] != "desecrated" or reserved[0]["side"] != pending["side"]
            or pending["side"] not in SIDES):
        return []
    released = deepcopy(item)
    released["pending"] = None
    released["mods"] = [row for row in released["mods"] if not row.get("pendingReveal")]
    legal = _reveal_pool(released, db, pending["side"], pending.get("floor") or 0, pending.get("altered"))
    result = []
    for index, option in enumerate(pending["options"]):
        variants = [row for row in legal if row["group"] == option["group"] and row["tier"]["id"] == option["tier"]
                    and (option.get("t") is None or row["tier"]["t"] == option["t"])]
        if len(variants) != 1:
            continue
        tier = variants[0]["tier"]

        def apply(rng, option=option, tier=tier):
            result_item = insert(released, db, {"group": option["group"], "tier": tier}, rng, "desecrated")
            result_item["mods"][-1]["currency"] = reserved[0].get("currency", "")
            return result_item

        result.append(Action("Abyss", " / ".join(display(line) for line in tier["lines"]), "reveal",
                             apply=apply, outcomes=[{"group": option["group"], "rank": tier["t"], "tier": tier["id"]}],
                             ident=f"reveal-{index}"))
    return result


def fracture_uncertain(item, db):
    return any((db.family(row["group"]) or {}).get("source") == "Perfect Essence / Alloy"
               or (not row["group"] and not row.get("pendingReveal")) for row in _explicit_rows(item))


def fracture_candidates(item, db):
    return [row for row in eligible_removals(item, db) if row["side"] and row["group"] and row["kind"] in ("explicit", "crafted")]


def quality_currency(base):
    kind = base.get("type")
    if kind in ARMOUR:
        return "Armourer's Scrap"
    if kind in MARTIAL:
        return "Blacksmith's Whetstone"
    if kind in ("Wand", "Staff", "Sceptre"):
        return "Arcanist's Etcher"
    if kind in ("Life Flask", "Mana Flask"):
        return "Glassblower's Bauble"
    return None


def choices(item, db, language="de"):
    """materials.js choices: every craft the item's state allows, with the active omens applied."""
    t = lambda de, en: en if language == "en" else de
    base = _base(item, db)
    records = db.currencies
    if not base:
        return []
    info = inspect(item, db)
    if (base.get("craftable") is False or unidentified(item, db) or info["freePrefixes"] is None or not item.get("level")):
        return []
    display = lambda line: line
    pending = any(row.get("pendingReveal") for row in item["mods"])
    result = _reveal_choices(item, db, display) if pending else []
    reveal = item.get("pending")
    if pending and reveal and ECHO in records and reveal.get("echoUsed") is False:
        base_for_reveal = deepcopy(item)
        base_for_reveal["mods"] = [row for row in base_for_reveal["mods"] if not row.get("pendingReveal")]
        pool = _reveal_pool(base_for_reveal, db, reveal["side"], reveal["floor"], reveal.get("altered"))
        special_rows = [row for row in pool if reveal.get("special") in row["tags"]]

        def can_reveal(accepts):
            return any(accepts(row["group"], row["tier"]["t"], row["tier"]["id"]) and (
                not reveal.get("special") or reveal["special"] in row["tags"]
                or any(db.family(o["group"])["group"] != db.family(row["group"])["group"] for o in special_rows))
                for row in pool)

        def echo(rng):
            options = _generate_reveal(base_for_reveal, db, reveal["side"], reveal["floor"], reveal.get("special"),
                                       reveal.get("altered"), rng)
            if not options:
                raise CraftError("unavailable")
            refreshed = deepcopy(item)
            refreshed["pending"] = {**reveal, "options": options, "echoUsed": True}
            return refreshed

        result.append(Action("Abyss", ECHO, "echo", t("Die aktuelle Enthüllung einmal neu würfeln.",
                                                       "Reroll the current reveal options once."),
                             echo, canRevealTarget=can_reveal))
    recipes = db.guaranteed.get(base.get("profile"), {})
    active_names = list(item.get("omens") or ())
    active = combined_rule(active_names)
    if active is None:
        return []
    rule_for = lambda step: active if active.get("step") == step else {}

    def clears_pending(rule):
        if not pending or not rule or not rule.get("lowest"):
            return False
        pool = eligible_removals(item, db, rule)
        return bool(pool) and all(row.get("pendingReveal") for row in pool)

    effects = {
        "transmute": t("Wird magisch · +1 Mod", "Magic · +1 modifier"),
        "augment": t("Fügt einen Mod hinzu.", "Adds one modifier."),
        "regal": t("Wird selten · +1 Mod", "Rare · +1 modifier"),
        "exalt": t("Fügt einen Mod hinzu.", "Adds one modifier."),
        "alchemy": t("Wird selten · 4 Mods neu würfeln", "Rare · reroll 4 modifiers"),
        "annul": t("Verlustrisiko · Entfernt einen zufälligen Mod.", "Risk of loss · removes a random modifier."),
        "chaos": t("Alternative mit Verlustrisiko · Ersetzt einen zufälligen entfernbaren Mod.",
                   "Risk of loss · replaces a random removable modifier."),
    }
    for step, key in BASIC.items():
        rule = rule_for(step)
        if pending and step != "annul" and not (step == "chaos" and clears_pending(rule)):
            continue
        if not can_apply(item, db, step, 0, rule):
            continue
        for grade, floor in enumerate(FLOORS[step]):
            name = GRADES[grade] + key
            if name not in records:
                continue
            effect = effects[step]
            if rule.get("count") == 2:
                effect = (t("Entfernt zwei zufällige Mods.", "Removes two random modifiers.") if step == "annul"
                          else t("Fügt zwei zufällige Mods hinzu.", "Adds two random modifiers."))
            result.append(Action("Currency", name, step, effect,
                                  lambda rng, step=step, grade=grade, rule=rule: apply_step(item, db, step, rng, grade, rule),
                                  grade=grade, minLevel=floor, rule=rule))
    for name, record in ({} if pending else records).items():
        if name in recipes:
            step = "essence" if record["family"] == "Essences" and not _upgrades_magic(record) else "guaranteed"
            rule = rule_for(step)
            plan = _guaranteed_plan(item, db, record, recipes[name], rule)
            if plan:
                lines = plan["effects"]
                effect = (t("Einer dieser Mods: ", "One of these modifiers: ") + " · ".join(lines)) if len(lines) > 1 else lines[0]
                detail = effect + " · " + (t("Wird selten. Vorhandene Mods bleiben erhalten.",
                                             "Becomes rare. Existing modifiers are kept.") if _upgrades_magic(record)
                                           else t("Ersetzt einen zufälligen entfernbaren Mod.",
                                                  "Replaces one random removable modifier."))
                result.append(Action(record["family"], name, step, detail, plan["apply"], outcomes=plan["outcomes"],
                                     removals=plan["removals"], rule=rule))
        elif record["family"] == "Abyss":
            plan = _bone_plan(item, db, base, name, rule_for("bone"))
            if plan:
                result.append(Action("Abyss", name, "bone", _record_text(record, language), plan["apply"],
                                     minLevel=plan["minLevel"], sides=plan["sides"], removals=plan["removals"],
                                     skipOmen=plan["skipOmen"], rule=rule_for("bone"),
                                     canRevealTarget=plan["canRevealTarget"], removesExisting=plan["removesExisting"]))
    explicit = _explicit_rows(item)
    if ("Fracturing Orb" in records and not fracture_uncertain(item, db) and info["rarity"] == "rare"
            and len(explicit) >= 4 and not any(row["kind"] == "fractured" for row in explicit)):
        eligible = fracture_candidates(item, db)
        if eligible:
            def fracture(rng, eligible=eligible):
                draft = deepcopy(item)
                draft["mods"][rng.choice(eligible)["index"]]["kind"] = "fractured"
                return draft

            result.append(Action("Currency", "Fracturing Orb", "fracture",
                                 t("Fixiert einen zufälligen geeigneten Mod dauerhaft.",
                                   "Permanently locks one random eligible modifier."), fracture,
                                 sides=sorted({row["side"] for row in eligible}), candidates=[row["index"] for row in eligible]))
    if not pending:
        result.extend(_extra_choices(item, db, records, language))
    for name, record in records.items():
        spec = omen_rule(name)
        if not spec or name in active_names:
            continue
        matching = [a for a in result if a.step == spec["step"] and (not a.min_level or a.min_level <= item["level"])]
        combined = combined_rule([*active_names, name])
        if not matching and not (spec["step"] == "chaos" and clears_pending(combined)):
            continue
        if not combined:
            result.append(Action("Ritual", name, "", t("Für diese Kombination fehlt eine bestätigte Wirkung. Aktives Omen "
                                                       "zuerst deaktivieren.", "This combination has no confirmed effect "
                                                       "here. Deactivate the current omen first."),
                                 _unavailable, disabled=True))
            continue
        if spec["step"] in BASIC:
            valid = can_apply(item, db, spec["step"], 0, combined)
        elif spec["step"] == "essence":
            valid = any(_guaranteed_plan(item, db, records[a.name], recipes.get(a.name, ()), spec) for a in matching)
        elif spec["step"] == "bone":
            valid = any((plan := _bone_plan(item, db, base, a.name, spec)) and not plan["skipOmen"] for a in matching)
        else:
            valid = False
        detail = (t("Legacy-Omen aus Altbeständen. ", "Legacy omen from existing stock. ")
                  if name == "Omen of Greater Annulment" else "") + _record_text(record, language)
        if valid:
            def activate(rng, name=name):
                draft = deepcopy(item)
                draft["omens"] = [*active_names, name]
                return draft

            result.append(Action("Ritual", name, "", detail, activate,
                                 nextCategory={"essence": "Essences", "bone": "Abyss"}.get(spec["step"], "Currency")))
        elif active_names:
            result.append(Action("Ritual", name, "", t("Für diese Kombination fehlen passende Mods oder freie Plätze auf "
                                                       "der Zielseite.", "This combination needs eligible modifiers or "
                                                       "open slots on the selected side."), _unavailable, disabled=True))
    if active.get("step"):
        for action in result:
            if action.step != active["step"] or action.skip_omen:
                continue
            action.omens = tuple(active_names)
            action._apply = _consuming(action._apply, active_names, active["step"])
    return result


def _consuming(apply, names, step):
    def wrapped(rng):
        out = apply(rng)
        out["omens"] = [name for name in names if (omen_rule(name) or {}).get("step") != step]
        return out
    return wrapped


def _unavailable(rng):
    raise CraftError("unavailable")


def _record_text(record, language):
    description = record.get("description") or {}
    return description.get(language) or description.get("en") or record.get("effect") or ""


def _extra_choices(item, db, records, language):
    """extra.js: quality to the cap and a Divine Orb over every roll."""
    t = lambda de, en: en if language == "en" else de
    base = _base(item, db)
    result = []
    name = quality_currency(base)
    if name and name in records and (item.get("quality") or 0) < 20:
        def quality(rng):
            draft = deepcopy(item)
            draft["quality"] = 20
            return draft

        result.append(Action("Currency", name, "quality", t("Wiederholte Anwendung bis 20 % Ausrüstungsqualität simulieren.",
                                                             "Simulate repeated use up to 20% equipment quality."), quality))
    if "Divine Orb" in records and item["rarity"] in ("magic", "rare") and not base.get("implicit") and not item.get("pending"):
        changes = []
        possible = True
        for row in rows(item, db):
            if row["kind"] == "fractured":
                continue
            if not row["editable"] or row["kind"] not in ("explicit", "crafted", "desecrated"):
                possible = False
                break
            tier = db.tier(row["group"], row["tier"], row.get("t"))
            if not tier:
                possible = False
                break
            if fields := roll_fields(tier):
                changes.append((row["index"], fields))
        if possible and changes:
            def divine(rng, changes=changes):
                draft = deepcopy(item)
                for index, fields in changes:
                    draft["mods"][index]["rolls"] = [roll_field(field, rng) for field in fields]
                return draft

            result.append(Action("Currency", "Divine Orb", "divine",
                                 t("Würfelt Werte innerhalb ihrer Stufe neu. Werte können sinken. Frakturierte Mods "
                                   "bleiben erhalten.", "Rerolls values within their current tiers. Values can "
                                   "decrease. Fractured modifiers stay fixed."), divine))
    return result


# ---------------------------------------------------------------- targets and routes (rules.js, route-info.js, compare.js)

def matches_target(row, wish_id, db, kind=None):
    kind = kind or row.get("kind")
    if not wish_id or row.get("group") != wish_id:
        return False
    source = (db.family(wish_id) or {}).get("source")
    if source in ("Desecrated Modifiers", "Otherworldly"):
        return kind == "desecrated"
    if kind == "desecrated":
        return False
    if source in MOD_SOURCES:
        return kind in ("crafted", "fractured")
    if kind == "crafted" and source == "Base":
        return False
    return bool(source)


def tier_eligible(tier, wish):
    if not tier:
        return False
    rank = wish.get("rank")
    if rank and not (tier["t"] <= rank if wish.get("minimum") else tier["t"] == rank):
        return False
    if wish.get("value") is not None:
        bounds = target_range(tier)
        return bool(bounds) and bounds[1] >= wish["value"]
    return True


def wish_reached(item, db, wish):
    """The wish's family is on the item at an accepted tier and, with a minimum, at that value."""
    for row in item["mods"]:
        if not matches_target(row, wish["id"], db):
            continue
        tier = db.tier(row["group"], row["tier"], row.get("t"))
        rank = wish.get("rank")
        if rank and not (row.get("t") is not None and (row["t"] <= rank if wish.get("minimum") else row["t"] == rank)):
            continue
        if wish.get("value") is not None:
            values = [float(n) for n in re.findall(r"[+-]?\d+(?:\.\d+)?", rolled(tier["lines"], row["rolls"])[0])] if tier else []
            if len(values) != 1 or values[0] < wish["value"]:
                continue
        return row
    return None


def _fraction(tier, wish):
    if wish.get("value") is None:
        return 1
    if len(tier["lines"]) != 1:
        return None
    fields = roll_fields(tier)
    if len(fields) == 1 and re.match(r"^\+?\([\d.]+[-–—][\d.]+\)(?:%|\s)", tier["lines"][0]):
        field = fields[0]
        n = round((field["max"] - field["min"]) / field["step"]) + 1
        return max(0, min(n, n - math.ceil((wish["value"] - field["min"]) / field["step"] - 1e-8))) / n
    values = re.findall(r"[+-]?[\d.]+", tier["lines"][0])
    return float(float(values[0]) >= wish["value"]) if not fields and len(values) == 1 else None


def route_info(item, db, action, wish, language="de"):
    """route-info.js: affected sides, threatened rows, the model chance and the signature that merges equal routes."""
    t = lambda de, en: en if language == "en" else de
    step, rule = action.step, action.rule
    item_rows = rows(item, db)
    ids = wish.get("ids") or [wish["id"]]
    eligible = lambda group, tier: group in ids and tier_eligible(tier, {**wish, "value": None})
    sides = list(action.sides)
    removed = [item_rows[i] for i in action.removals if i < len(item_rows)]
    plan = None
    if step in FLOORS:
        try:
            plan = prepare(item, db, step, action.grade, rule)
        except CraftError:
            plan = None
    if step in ("annul", "chaos", "alchemy"):
        removed = eligible_removals(item, db, rule)
    distinct = lambda values: sorted({v for v in values if v})
    if plan and plan.get("pool"):
        sides = distinct(db.family(row["group"])["side"] for row in plan["pool"])
    if action.outcomes:
        sides = distinct((db.family(out["group"]) or {}).get("side") for out in action.outcomes)
    if step in ("reveal", "echo"):
        sides = distinct([(item.get("pending") or {}).get("side")])
    if step in ("annul", "chaos"):
        sides = distinct(row["side"] for row in removed)
    valid = [branch for branch in ((plan or {}).get("branches") or [plan]) if branch and branch.get("pool")]
    pool_key = ""
    if valid:
        parts = []
        for branch in valid:
            total = sum(row["tier"]["weight"] for row in branch["pool"])
            if (branch.get("count") or 1) > 1:
                parts.append(",".join(f"{row['group']}@{row['tier']['id']}" for row in branch["pool"]))
                continue
            hits = [row for row in branch["pool"] if eligible(row["group"], row["tier"])]
            parts.append(",".join(sorted(f"{row['group']}@{row['tier']['id']}@{row['tier']['weight'] / total}" for row in hits)))
        pool_key = "/".join(parts)
    unscaled = not item.get("quality")
    chance = None

    def probability(branch):
        if not branch or not branch.get("pool") or branch.get("count") != 1:
            return None
        if not any(eligible(row["group"], row["tier"]) for row in branch["pool"]):
            return 0
        if len({db.family(row["group"])["side"] for row in branch["pool"]}) != 1:
            return None
        hits = total = 0
        for row in branch["pool"]:
            weight = row["tier"].get("rollWeight")
            if not isinstance(weight, (int, float)) or weight <= 0:
                return None
            total += weight
            if not eligible(row["group"], row["tier"]):
                continue
            value = _fraction(row["tier"], wish)
            if value is None:
                return None
            hits += weight * value
        return hits / total if total else None

    if unscaled and not rule.get("homogeneous") and step in ("exalt", "augment", "regal", "transmute", "chaos") and plan:
        odds = [probability(branch) for branch in (plan.get("branches") or [plan])]
        if odds and all(v is not None for v in odds):
            chance = 100 * sum(odds) / len(odds)
    if unscaled and action.outcomes and len(action.outcomes) == 1:
        outcome = action.outcomes[0]
        tier = db.tier(outcome["group"], outcome["tier"], outcome["rank"])
        if tier and eligible(outcome["group"], tier):
            value = _fraction(tier, wish)
            if value is not None:
                chance = 100 * value
    if action.name == "Divine Orb" and wish.get("value") is not None and unscaled:
        targets = [row for row in item_rows if row["editable"] and row["group"] in ids and len(row["rolls"]) == 1]
        if len(targets) == 1:
            row = targets[0]
            tier = db.tier(row["group"], row["tier"], row.get("t"))
            if tier and eligible(row["group"], tier) and matches_target(row, row["group"], db):
                value = _fraction(tier, wish)
                if value is not None:
                    chance = 100 * value
    count = rule.get("count") or 1
    per_removal = (100 * count / len(removed) if plan and removed and step in ("annul", "chaos")
                   and (not rule.get("lowest") or count == 1) and len(removed) >= count else None)
    if action.name == "Divine Orb":
        removed = [row for row in item_rows if row["side"] and row["editable"] and row["rolls"]]
    threatened = [row["index"] for row in removed]
    added = distinct(db.family(row["group"])["side"] for branch in valid for row in branch["pool"]) if step == "chaos" else []
    affected = distinct([*sides, *added, *(row["side"] for row in removed)])
    signature = "|".join(map(str, [step or action.name, count, pool_key, ",".join(affected),
                                   ",".join(map(str, threatened)), json.dumps(action.outcomes or [], sort_keys=True),
                                   "/".join(map(str, [action.min_level, action.name.startswith("Altered "),
                                                      rule.get("abyssTag", "")])) if step == "bone" else None]))
    return {"sides": affected, "threatened": threatened, "chance": chance, "perRemoval": per_removal,
            "signature": signature}


class Plan:
    """plan.js: what the helper may suggest. Kept per base like on the website, not saved."""

    def __init__(self):
        self.strategy = "auto"
        self.target = ""
        self.enabled = list(CATEGORIES)

    def accepts(self, action):
        enabled = self.enabled
        if action.step == "reveal":
            return True
        if (action.omens or action.step == "echo") and "Ritual" not in enabled:
            return False
        if action.category not in enabled:
            return False
        return "premium" in enabled or not (PREMIUM.match(action.name) or action.step in ("fracture", "divine")
                                            or action.name == "Divine Orb")


def _actions_for_omens(item, db, current, plan, language):
    states = [(item.get("omens") or [], current)]
    if "Ritual" not in plan.enabled or item.get("pending"):
        return states
    seen = {"|".join(sorted(states[0][0]))}

    def activation(actions):
        return [a for a in actions if a.category == "Ritual" and not a.disabled
                and (omen_rule(a.name) or {}).get("step") in SUPPORTED_OMEN_STEPS]

    def add(omens):
        key = "|".join(sorted(omens))
        if key in seen:
            return None
        seen.add(key)
        draft = {**item, "omens": list(omens)}
        actions = choices(draft, db, language)
        states.append((list(omens), actions))
        return actions

    original = list(item.get("omens") or ())
    for action in ([] if original else activation(current)):
        actions = add([action.name])
        if actions is None:
            continue
        for second in activation(actions):
            add([action.name, second.name])
    if len(original) == 1:
        for action in activation(current):
            add([*original, action.name])
    return states


def compare(item, db, wish, current, plan, language="de"):
    """compare.js: every allowed action that can bring the wish closer, with its status and risk."""
    family = db.family(wish["id"])
    if not family:
        return []
    ids = wish.get("ids") or [wish["id"]]

    def matches(row, kind=None):
        return row.get("group") in ids and matches_target(row, row["group"], db, kind)

    def tier_at(group, rank, tier_id=None):
        found = [tier for tier in (db.family(group) or {}).get("tiers", ())
                 if tier["t"] == rank and (not tier_id or tier["id"] == tier_id)]
        return found[0] if len(found) == 1 else None

    def can_hit(group, rank, tier_id=None):
        return group in ids and tier_eligible(tier_at(group, rank, tier_id), wish)

    info = inspect(item, db)
    matched = next((row for row in item["mods"] if matches(row)), None)
    current_tier = db.tier(matched["group"], matched["tier"], matched.get("t")) if matched else None
    side_free = info["freePrefixes"] if family["side"] == "prefix" else info["freeSuffixes"]
    base_tier_available = any((tier.get("weight") or 0) > 0 and tier["ilvl"] <= item["level"] and tier_eligible(tier, wish)
                              for ident in ids if (db.family(ident) or {}).get("source") == "Base"
                              for tier in db.family(ident)["tiers"])
    routes = {}
    for omens, actions in _actions_for_omens(item, db, current, plan, language):
        state_item = {**item, "omens": omens}
        for action in actions:
            if omens and actions is not current and not action.omens:
                continue
            if not plan.accepts(action) or action.disabled or action.min_level > item["level"]:
                continue
            effect = (db.currencies.get(action.name) or {}).get("effect") or ""
            if action.outcomes:
                kind = "desecrated" if action.step == "reveal" else "crafted"
                hits = [out for out in action.outcomes if matches(out, kind) and can_hit(out["group"], out["rank"], out["tier"])]
                if not hits:
                    continue
                guaranteed = len(hits) == len(action.outcomes) and all(
                    wish.get("value") is None or (target_range(tier_at(out["group"], out["rank"], out["tier"])) or (0,))[0]
                    >= wish["value"] for out in hits)
                status = (("reveal" if guaranteed else "revealRoll") if action.step == "reveal"
                          else "guaranteed" if guaranteed else "random")
                risk = action.step != "reveal" and not re.match(r"^Upgrades a Magic item", effect, re.I)
            elif action.can_reveal_target and action.can_reveal_target(
                    lambda group, rank, tier_id: matches({"group": group}, "desecrated") and can_hit(group, rank, tier_id)):
                status, risk = ("echo" if action.step == "echo" else "desecrate"), action.removes_existing
            elif action.step in ORB_STEPS and can_roll_target(
                    state_item, db, action,
                    lambda group, rank, tier_id: matches({"group": group}, "explicit") and can_hit(group, rank, tier_id)):
                status = "random"
                risk = action.step == "chaos" or (action.step == "alchemy" and info["rarity"] != "normal")
            elif (action.name == "Divine Orb" and wish.get("value") is not None and matched
                  and matched["kind"] != "fractured" and tier_eligible(current_tier, wish)
                  and (target_range(current_tier) or (0, 0))[0] < (target_range(current_tier) or (0, 0))[1]):
                status, risk = "divine", True
            elif (action.step == "annul" and action.rule.get("removeKind") == "desecrated" and "Abyss" in plan.enabled
                  and not item.get("pending") and any(row["kind"] == "desecrated" for row in item["mods"])):
                removable = eligible_removals(state_item, db, action.rule)
                cleared = remove(state_item, db, removable[0]["index"]) if removable else None
                if not cleared or not any(
                        plan.accepts(a) and not a.disabled and a.step == "bone" and a.can_reveal_target
                        and a.can_reveal_target(lambda g, r, i: matches({"group": g}, "desecrated") and can_hit(g, r, i))
                        for a in choices({**cleared, "omens": []}, db, language)):
                    continue
                status, risk = "setup", True
            elif (action.step == "annul" and base_tier_available and action.rule.get("count") != 2
                  and (side_free == 0 or matched or any((db.family(row["group"]) or {}).get("group") == family["group"]
                                                        for row in item["mods"]))):
                if not any(any(entry["family"]["source"] == "Base" and entry["id"] in ids
                               and any(tier_eligible(tier, wish) for tier in entry["tiers"])
                               for entry in family_list(remove(state_item, db, row["index"]), db, family["side"]))
                           for row in eligible_removals(state_item, db, action.rule)):
                    continue
                status, risk = "setup", True
            else:
                continue
            names = [*action.omens, *([] if action.step == "reveal" else [action.name])]
            key = "|".join([action.ident or action.name, *sorted(action.omens)])
            routes.setdefault(key, {"action": action, "names": names, "status": status, "risk": bool(risk)})
    return list(routes.values())


def recommend(item, db, wish, plan=None, language="de", keep=(), limit=3):
    """compare.js ranked + recommend: the best routes for the wish, at most three, without market prices."""
    plan = plan or Plan()
    current = choices(item, db, language)
    routes = compare(item, db, wish, current, plan, language)
    for route in routes:
        route["info"] = route_info(item, db, route["action"], wish, language)
    side = db.family(wish["id"])["side"]
    info = inspect(item, db)
    full = (info["freeSuffixes"] == 0) if side == "suffix" else (info["freePrefixes"] == 0)
    directed = "Omen of Dextral Annulment" if side == "suffix" else "Omen of Sinistral Annulment"

    def danger(route):
        return int(route["risk"]) + 3 * int(any(i in keep for i in route["info"]["threatened"]))

    def rank(route):
        action = route["action"]
        if item["rarity"] == "magic" and action.step == "augment" and not action.grade and not action.omens \
                and route["status"] in ("random", "fill"):
            return -2
        if (not full and item["rarity"] == "rare" and action.step == "exalt" and route["status"] == "random"
                and route["info"]["sides"] == [side]):
            return -1
        if full and item["rarity"] == "rare" and route["status"] == "setup" and action.step == "annul" and directed in route["names"]:
            return -1
        return STATUS_ORDER.get(route["status"], 2)

    groups = {}
    for route in routes:
        key = route["status"] + "|" + route["info"]["signature"]
        old = groups.get(key)
        subset = lambda a, b: len(a["names"]) < len(b["names"]) and all(n in b["names"] for n in a["names"])
        if not old or subset(route, old) or (not subset(old, route) and len(route["names"]) < len(old["names"])):
            groups[key] = route
    ordered = sorted(groups.values(), key=lambda r: (danger(r) >= 3, rank(r), danger(r), -(r["info"]["chance"] or 0),
                                                     len(r["names"])))
    basic = [r for r in ordered if r["action"].step in ("augment", "transmute", "regal", "exalt")
             and not r["action"].grade and not r["action"].omens]
    selected, seen = [], set()
    for route in ([ordered[0], basic[0] if basic else None, *ordered[1:]] if ordered else []):
        if not route:
            continue
        kind = route["action"].step + "|" + route["action"].category
        if route in selected or kind in seen:
            continue
        seen.add(kind)
        selected.append(route)
        if len(selected) == limit:
            break
    return selected


def pick_wish(item, db, wishes, plan=None):
    """editor.js renderRecommendation: which open wish the helper works on now."""
    plan = plan or Plan()
    unfinished = [wish for wish in wishes if not wish_reached(item, db, wish)]
    if not unfinished:
        return None
    side = lambda wish: db.family(wish["id"])["side"]
    target_side = plan.strategy if plan.strategy in SIDES else ""
    chosen = next((wish for wish in unfinished if wish["id"] == plan.target), None)
    priority = next((wish for wish in unfinished if side(wish) == target_side), None)
    ongoing = next((wish for wish in unfinished
                    if any(wish_reached(item, db, other) and side(other) == side(wish) for other in wishes)), None)
    exclusive = next((wish for wish in unfinished
                      if not any((db.family(i) or {}).get("source") == "Base" for i in (wish.get("ids") or [wish["id"]]))), None)
    return priority or chosen or exclusive or ongoing or unfinished[0]


def wish_families(item, db, side=""):
    """The families a wish can name on this base: every family of its profile with a tier."""
    base = _base(item, db)
    result = []
    for ident in db.profiles.get(base.get("profile"), ()) if base else ():
        family = db.family(ident)
        if family and family["tiers"] and (not side or family["side"] == side) and family["group"] not in (
                "AbyssTargetMod", "PrefixSuffixAllowed"):
            result.append((ident, family))
    return result


def wish_label(family, rank=None):
    tier = next((tier for tier in family["tiers"] if tier["t"] == rank), None) if rank else None
    if tier:
        return tier["lines"][0]
    first = family["tiers"][0]["lines"][0]
    return RANGE.sub("#", first)

# A build guide's stat priority in English ("Movement Speed", "+ Levels to all Minion Skills") against a modifier's line.
GUIDE_STEMS = {"levels": "level", "resistances": "resistance", "skills": "skill", "allies": "ally", "charges": "charge",
               "attributes": "attribute"}
GUIDE_FILLERS = {"to", "of", "the", "your", "in", "a", "an"}


def _guide_words(text):
    return {GUIDE_STEMS.get(word, word) for word in re.findall(r"[a-z]+", text.lower())} - GUIDE_FILLERS


def guide_wish(item, db, text):
    """The desired affix a build guide's stat priority names, for the build guide's way into the workbench: the regular
    modifier of the base whose line holds every word of the priority with the fewest others (its name decides between
    equal lines). None when none does or two different lines fit equally well ("Missing Resistances")."""
    want = _guide_words(text or "")
    if not want:
        return None
    found = []
    for ident, family in wish_families(item, db):
        if family["source"] != "Base" or not any((tier.get("weight") or 0) > 0 and tier["ilvl"] <= item["level"]
                                                 for tier in family["tiers"]):
            continue
        label = wish_label(family)
        have = _guide_words(label)
        if want <= have:
            found.append((len(have - want), len(_guide_words(family.get("name", "")) - want), label, ident))
    found.sort()
    if not found or (len(found) > 1 and found[0][:2] == found[1][:2] and found[0][2] != found[1][2]):
        return None
    return found[0][3]


def transmute_chance(item, db, ident):
    """How often an Orb of Transmutation on the item's normal base rolls the family, from the roll weights of its pool;
    None where a modifier of the pool has no estimate (the profile's weights are partial or unknown)."""
    try:
        plan = prepare({**item, "rarity": "normal", "mods": [], "omens": [], "pending": None}, db, "transmute")
    except CraftError:
        return None
    total = hits = 0
    for row in plan.get("pool") or ():
        weight = row["tier"].get("rollWeight")
        if not isinstance(weight, (int, float)) or weight <= 0:
            return None
        total += weight
        hits += weight if row["group"] == ident else 0
    return hits / total if total else None
