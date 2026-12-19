"""The tablets of the Map Device in 1.0: what fits an Atlas goal, what a copied tablet is good for and worth.

The bases and rollable modifiers come from the game client 1.0.0.5.2 (poe2_tablets.json); their market values from
GGG's Trade API (tools/tafel_marktwerte.py). Which modifiers serve a goal is the Runbook's reading of their texts: a
star marks them. Fabi's decisions of 18.12.2026: three tablets by default, the fourth only on City maps through the
Atlas choice that weakens every tablet; own tablets come in by the game's copied text, prefab ones have a trade link.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from poe2_language import display_label

DATA_PATH = Path(__file__).with_name("poe2_tablets.json")
REGULAR_SLOTS = 3
# What one tablet carries (PoE2DB's modifier pool for 1.0, "Tablet · Rare: Prefixes (2) · Suffixes (2)"; a magic item
# one of each): the plan's stars beyond that go on the next tablet of the same base or stay an alternative (Fabi,
# 18.12.2026: "4 Suffixe und 2 Präfixe" on one Ritual tablet cannot be).
SIDE_LIMIT = {"magic": 1, "rare": 2}
# "History of the Precursors" (City maps): the choice "An additional Tablet may be used, 25% reduced effect of
# Explicit Modifiers on Tablets" (PoE2DB 1.0.0c). It is one of three choices there, so the fourth slot is an option.
CITY_NODE, CITY_CHOICE = "45829", "22776"
CITY_PENALTY = 25
# Atlas nodes whose lines name tablets: rare tablets with one more modifier, more effect per tablet, rarity from
# tablets, Waystone effect per tablet, where Irradiated and Overseer tablets come from and more tablets found.
RARE_NODES = ("23554", "58273")
EFFECT_NODES = ("56668", "46509", "29194")
TABLET_NODES = (*RARE_NODES, *EFFECT_NODES)
STASH_LIMIT = 250
ART_ROOT = "market/modules/site/images/topics"

TEXT = {
    "device": ("Kartenapparat", "Map Device", "Map Device"),
    "suggestion": ("Vorschlag", "Vorschlag", "Suggestion"),
    "fourth": ("Platz 4 nur auf Stadtkarten · −{penalty} % Wirkung",
               "Slot 4 nur auf City Maps · −{penalty} % Wirkung",
               "Slot 4 on City maps only · −{penalty}% effect"),
    "fourth_on": ("4. Tafel auf Stadtkarten", "4. Tablet auf City Maps", "4th Tablet on City maps"),
    "slot": ("Platz {number}", "Slot {number}", "Slot {number}"),
    "uses": ("{uses} Nutzungen", "{uses} Uses", "{uses} uses"),
    "rare": ("Mehrere ★ auf derselben Seite gehen nur auf einer seltenen Tafel.",
             "Mehrere ★ auf derselben Seite gehen nur auf einem Rare Tablet.",
             "Several ★ on the same side need a rare Tablet."),
    "rare_ok": ("Dein Baum erlaubt seltene Tafeln ({node} ✓).", "Dein Tree erlaubt Rare Tablets ({node} ✓).",
                "Your tree allows rare Tablets ({node} ✓)."),
    "rare_missing": ("Seltene Tafeln brauchen {node} im Atlasbaum.", "Rare Tablets brauchen {node} im Atlas Tree.",
                     "Rare Tablets need {node} in the Atlas tree."),
    "nodes": ("Tafel-Knoten {count}", "Tablet-Nodes {count}", "Tablet nodes {count}"),
    "fits": ("Passt zu {goal}", "Passt zu {goal}", "Fits {goal}"),
    "fits_none": ("Kein ★ für ein Atlas-Ziel", "Kein ★ für ein Atlas-Ziel", "No ★ for an Atlas goal"),
    "valuable": ("Wertvoll", "Wertvoll", "Valuable"),
    "normal": ("Normal", "Normal", "Normal"),
    "from": ("ab ≈ {value} Ex", "ab ≈ {value} Ex", "from ≈ {value} ex"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


@lru_cache(maxsize=2)
def load_tablets(path=DATA_PATH):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data.get("bases"), dict) or not isinstance(data.get("mods"), dict):
        raise ValueError("invalid_tablets")
    return data


def english(language):
    return language != "de"


def base_name(base, language, data=None):
    entry = (data or load_tablets())["bases"][base]
    return entry["en" if english(language) else "de"]


def tablet_art(base, data=None):
    """The tablet's picture in the Runbook's art packs."""
    return f"{ART_ROOT}/tablet-{(data or load_tablets())['bases'][base]['art']}.webp"


def mod_lines(mod, language, data=None):
    entry = (data or load_tablets())["mods"][mod]
    return tuple(entry["en" if english(language) else "de"])


def mods_of(base, data=None):
    """The modifiers a base can roll, prefixes first, in the client's order."""
    data = data or load_tablets()
    found = [ident for ident, mod in data["mods"].items() if mod["pool"] in ("all", base)]
    return tuple(sorted(found, key=lambda ident: data["mods"][ident]["side"] != "prefix"))


# ---------------------------------------------------------------------------------------------------- suggestions

@dataclass(frozen=True)
class Plan:
    """Tablets for a goal: the bases of the three regular slots, the base of the City slot and the starred mods."""
    slots: tuple
    city: str
    stars: tuple
    note: tuple = ()  # why, short, (de, hybrid, en)


LEAGUE_SECOND = "irradiated"  # Fabi (18.12.): "2x Abyss 1x irradiated ist gängig"
GENERAL = ("TowerPackSizeIncrease1", "TowerDroppedItemRarityIncrease1")


def _league(base, *stars, third=LEAGUE_SECOND, extra=GENERAL):
    return Plan((base, base, third), base, (*stars, *extra))


PLANS = {
    # The Atlas goals: the Overseer tablet where the goal is the Map Boss's loot, Irradiated tablets for +1 area level
    # and the general modifiers of the goal.
    "currency": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                     ("TowerMapBossRarity", "TowerMapBossQuantity", "TowerDroppedItemRarityIncrease1",
                      "TowerMonsterRarityIncrease1", "TowerRarePackIncrease1")),
    "runes": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                  ("TowerMapBossAdditionalStrongbox", "TowerAdditionalStrongbox1", "TowerAdditionalStrongboxChance")),
    "bases": Plan(("irradiated", "irradiated", "irradiated"), "irradiated",
                  ("TowerAdditionalExile1", "TowerAdditionalExileChance", "TowerAdditionalStrongbox1",
                   "TowerAdditionalStrongboxChance")),
    "levelling": Plan(("irradiated", "irradiated", "overseer"), "irradiated",
                      ("TowerExperienceGainIncrease1", "TowerPackSizeIncrease1", "TowerMagicPackIncrease1",
                       "TowerRarePackIncrease1", "TowerMapBossExperience")),
    "waystones": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                      ("TowerMapBossWaystoneChance", "TowerMapDroppedMapsIncrease")),
    "tablets": Plan(("irradiated", "irradiated", "irradiated"), "irradiated",
                    ("TowerAdditionalExile1", "TowerAdditionalExileChance", "TowerDroppedItemRarityIncrease1")),
    "essences": Plan(("overseer", "irradiated", "irradiated"), "irradiated",
                     ("TowerMapBossAdditionalEssence", "TowerAdditionalEssence1", "TowerAdditionalEssenceChance")),
    # The league goals: two tablets of the league for its suffixes, one Irradiated tablet.
    "breach-wombgifts": _league("breach", "TowerBreachWombgiftQuantity", "TowerBreachWombgiftLevelChance",
                                "TowerBreachMonsterQuantity"),
    "breach-hiveblood": _league("breach", "TowerBreachHivebloodQuantity", "TowerBreachMonsterQuantity"),
    "breach-genesis": _league("breach", "TowerBreachWombgiftQuantity", "TowerBreachHivebloodQuantity"),
    "breach-vruun": _league("breach", "TowerBreachBossChance", "TowerBreachAdditionalRares"),
    "delirium-emotions": _league("delirium", "TowerDeliriumPackSizeIncrease", "TowerDeliriumBossChance",
                                 "TowerDeliriumFogDissipationDelayNew"),
    "delirium-simulacrum": _league("delirium", "TowerDeliriumMonsterSplinterIncrease",
                                   "TowerDeliriumFogDissipationDelayNew", "TowerDeliriumFogPersistence"),
    "delirium-fog": _league("delirium", "TowerDeliriumDoodadsIncrease", "TowerDeliriumFogDissipationDelayNew",
                            "TowerDeliriumFogPersistence", "TowerDeliriumRareMonsterPause"),
    "delirium-bosses": _league("delirium", "TowerDeliriumBossChance", "TowerDeliriumAdditionalShardsChance",
                               third="overseer", extra=("TowerMapBossRarity", "TowerMapBossQuantity")),
    "ritual-omens": _league("ritual", "TowerRitualOmenChance", "TowerRitualDeferCostIncrease",
                            "TowerRitualAdditionalReroll", "TowerRitualRerollCostIncrease"),
    "ritual-uniques": _league("ritual", "TowerRitualTributeIncrease", "TowerRitualAdditionalReroll",
                              "TowerRitualChanceForNoCost"),
    "ritual-tribute": _league("ritual", "TowerRitualTributeIncrease", "TowerRitualRareMonsters",
                              "TowerRitualMagicMonsters"),
    "expedition-logbooks": _league("expedition", "TowerExpeditionLogbookIncrease", "TowerExpeditionRunicMonsters",
                                   "TowerExpeditionChanceForTwinnedElites"),
    "expedition-grand": _league("expedition", "TowerExpeditionFrozenBosses",
                                "TowerExpeditionChanceForVerisiumRemnant", "TowerExpeditionExplosionRadius"),
    "expedition-loot": _league("expedition", "TowerExpeditionIncreasedMonsterRarity",
                               "TowerExpedition2RunicModPassoverChance", "TowerExpeditionChanceForVerisiumRemnant",
                               "TowerExpeditionIncreasedVerisium"),
    "abyss-omens": _league("abyss", "TowerAbyssAdditionalChance", "TowerAbyss4AdditionalChance",
                           "TowerAbyssIncreasedRewards"),
    "abyss-chests": _league("abyss", "TowerAbyssIncreasedRewards", "TowerAbyssAdditionalChance",
                            "TowerAbyss4AdditionalChance"),
    "abyss-desecrated": _league("abyss", "TowerAbyssExtraTickets", "TowerAbyssExtraModifiers",
                                "TowerAbyssRareMonsterIncrease"),
    "abyss-depths": _league("abyss", "TowerAbyssDepthsChance", "TowerAbyssAdditionalChance",
                            "TowerAbyss4AdditionalChance"),
    "temple-currency": _league("temple", "TowerIncursionTokenChance", "TowerIncursionRareChestChance"),
    "temple-medallions": _league("temple", "TowerIncursionBossChance", "TowerIncursionSecondaryEncounters"),
    "temple-atziri": _league("temple", "TowerIncursionBossChance", "TowerIncursionRareChestChance"),
    "temple-rooms": _league("temple", "TowerIncursionTokenChance", "TowerIncursionExtraPacks"),
}
# Without a goal of its own a league tree uses its first goal's tablets.
TREE_PLANS = {"breach": "breach-wombgifts", "delirium": "delirium-emotions", "ritual": "ritual-omens",
              "expedition": "expedition-logbooks", "abyss": "abyss-omens", "temple": "temple-currency"}


def plan_for(goal=None, subtree=None):
    """The goal's plan; the shown league's first plan without a goal; None for the bare Atlas tree."""
    key = goal if goal in PLANS else TREE_PLANS.get(subtree)
    return PLANS.get(key)


@dataclass(frozen=True)
class Slot:
    number: int
    base: str
    stars: tuple  # the plan's starred modifiers this tablet carries, its own (league) ones first
    city: bool = False
    spare: tuple = ()  # stars the base could roll that no tablet of the device has room for: alternatives


def _turn(mods, count, start):
    """count of the mods from start on, round again at the end, each at most once."""
    count = min(count, len(mods))
    return tuple(mods[(start + offset) % len(mods)] for offset in range(count)) if mods else ()


def slots(plan, city=False, data=None):
    """The plan's slots: three, and the City map's fourth when it is switched on. Each tablet carries what its rarity
    allows (SIDE_LIMIT): rare when its own stars hold two of a side (needs_rare), else magic. The own stars of a base
    go round its tablets, so two Ritual tablets carry four Ritual suffixes between them; the general ones fill what is
    left on each."""
    if plan is None:
        return ()
    data = data or load_tablets()
    bases = (*plan.slots, plan.city) if city else plan.slots
    result, seen = [], {}
    for number, base in enumerate(bases, 1):
        pool = set(mods_of(base, data))
        # The base's own (league) modifiers first, they are why it is in the slot; then the general ones.
        wanted = sorted((mod for mod in plan.stars if mod in pool),
                        key=lambda mod: (data["mods"][mod]["pool"] != base, plan.stars.index(mod)))
        own = [mod for mod in wanted if data["mods"][mod]["pool"] == base] or wanted
        rest = [mod for mod in wanted if mod not in own]
        sides = [data["mods"][mod]["side"] for mod in own]
        limit = SIDE_LIMIT["rare" if sides.count("prefix") > 1 or sides.count("suffix") > 1 else "magic"]
        turn = seen.get(base, 0)
        seen[base] = turn + 1
        chosen = []
        for side in ("prefix", "suffix"):
            first = _turn([mod for mod in own if data["mods"][mod]["side"] == side], limit, turn * limit)
            chosen += [*first, *_turn([mod for mod in rest if data["mods"][mod]["side"] == side],
                                      limit - len(first), 0)]
        stars = tuple(mod for mod in wanted if mod in chosen)
        result.append(Slot(number, base, stars, number > REGULAR_SLOTS, tuple(wanted)))
    placed = {mod for slot in result for mod in slot.stars}
    return tuple(Slot(slot.number, slot.base, slot.stars, slot.city,
                      tuple(mod for mod in slot.spare if mod not in placed)) for slot in result)


def own_stars(slot, data=None):
    """The starred modifiers that belong to the slot's base itself (its league suffixes), else all of them."""
    data = data or load_tablets()
    own = tuple(mod for mod in slot.stars if data["mods"][mod]["pool"] == slot.base)
    return own or slot.stars


def summary(found, language, data=None):
    """'2× Ritual-Tafel · 1× Bestrahlte Tafel' for the regular slots."""
    data = data or load_tablets()
    counts = {}
    for slot in found:
        if not slot.city:
            counts[slot.base] = counts.get(slot.base, 0) + 1
    return " · ".join(f"{count}× {base_name(base, language, data)}" for base, count in counts.items())


def needs_rare(slot, data=None):
    """True when the slot's own stars hold two prefixes or two suffixes: a magic tablet has one of each."""
    data = data or load_tablets()
    sides = [data["mods"][mod]["side"] for mod in own_stars(slot, data)]
    return sides.count("prefix") > 1 or sides.count("suffix") > 1


def tree_nodes(allocation, city=False):
    """(taken, wanted): the tablet nodes of the main tree one has, of those the plan wants (with the City choice)."""
    wanted = list(TABLET_NODES)
    nodes = allocation.nodes if allocation is not None else set()
    taken = [node for node in TABLET_NODES if node in nodes]
    if city:
        wanted.append(CITY_NODE)
        if CITY_NODE in nodes and allocation.choices.get(CITY_NODE) == CITY_CHOICE:
            taken.append(CITY_NODE)
    return tuple(taken), tuple(wanted)


# ---------------------------------------------------------------------------------------------- stash and trade

def _words(line):
    plain = re.sub(r"[+−-]?\(?\d+(?:[.,]\d+)?(?:-\d+(?:[.,]\d+)?)?\)?%?", " ", line.lower())
    return [word for word in re.split(r"\s+", plain) if word]


def fragment(mod, language, data=None):
    """The shortest run of words of a modifier no other tablet modifier contains: what the stash search looks for."""
    data = data or load_tablets()
    key = "en" if english(language) else "de"
    # lower(), not casefold(): the stash search reads "Gruppengröße", not "gruppengrösse".
    own = " ".join(data["mods"][mod][key]).lower()
    others = [" ".join(entry[key]).lower() for ident, entry in data["mods"].items() if ident != mod]
    words = _words(own)
    # Shortest first, then the earlier words: the same search on every run.
    candidates = sorted(dict.fromkeys(" ".join(words[start:start + size]) for size in range(1, 5)
                                      for start in range(len(words) - size + 1)), key=len)
    return next((part for part in candidates if len(part) >= 5 and part in own
                 and not any(part in other for other in others)), None)


def stash_search(slot, language, data=None):
    """The search for the slot's tablets in the stash: its base and any of its stars."""
    data = data or load_tablets()
    parts = [part for mod in own_stars(slot, data) if (part := fragment(mod, language, data))]
    name = f'"{base_name(slot.base, language, data).lower()}"'
    while parts and len(query := f'{name} "{"|".join(parts)}"') > STASH_LIMIT:
        parts.pop()
    return f'{name} "{"|".join(parts)}"' if parts else name


def trade_payload(slot, data=None):
    """GGG's trade query for the slot's tablet with at least one of its own stars, cheapest first."""
    data = data or load_tablets()
    query = {"status": {"option": "securable"}, "type": data["bases"][slot.base]["en"]}
    stars = own_stars(slot, data)
    if stars:
        ids = list(dict.fromkeys(ident for mod in stars
                                 for ident in (data["mods"][mod]["trade"], *data["mods"][mod].get("alt", ()))))
        query["stats"] = [{"type": "count", "value": {"min": 1}, "filters": [{"id": ident} for ident in ids]}]
    return {"query": query, "sort": {"price": "asc"}}


# ------------------------------------------------------------------------------------------------- market values

def market_value(mod, data=None):
    """Median of the cheapest buyable tablets with the modifier, in Exalted Orbs; None while unknown."""
    entry = (data or load_tablets()).get("market", {}).get("mods", {}).get(mod, {})
    value = entry.get("median")
    return value if isinstance(value, (int, float)) else None


def base_value(base, data=None):
    entry = (data or load_tablets()).get("market", {}).get("base", {}).get(base, {})
    value = entry.get("median")
    return value if isinstance(value, (int, float)) else None


SOUGHT = 2.0  # a modifier is sought after when its tablets cost at least this many times the plain base


def sought_after(mod, data=None):
    """True when the cheapest tablets with the modifier cost clearly more than the cheapest of its base(s)."""
    data = data or load_tablets()
    value = market_value(mod, data)
    pool = data["mods"][mod]["pool"]
    bases = [base_value(base, data) for base in (data["bases"] if pool == "all" else (pool,))]
    floor = min((value for value in bases if value), default=None)
    return value is not None and floor is not None and value >= SOUGHT * floor


def sought_mods(data=None):
    data = data or load_tablets()
    return frozenset(mod for mod in data["mods"] if sought_after(mod, data))


# --------------------------------------------------------------------------------------------- copied tablets

USES = re.compile(r"(\d+)\s+(?:uses? remaining|Nutzungen? übrig)", re.I)


@dataclass(frozen=True)
class OwnTablet:
    base: str
    rarity: str
    uses: int | None
    mods: tuple  # modifier ids in the item's order
    name: str = ""
    raw: str = field(default="", compare=False, repr=False)
    lines: tuple = field(default=(), compare=False, repr=False)  # the item's own line of each mod, as copied


def _trade_rows(raw):
    from poe2_build_interchange import _pob_item
    from poe2_item_actions import market_trade_filters, trade_item
    item = trade_item(_pob_item(SimpleNamespace(text=raw)))
    return item, market_trade_filters(item)


@lru_cache(maxsize=64)
def parse_tablet(raw):
    """A tablet from the text the game copies (Ctrl+C, English or German); None for anything else."""
    if not isinstance(raw, str) or len(raw) > 8000:
        return None
    data = load_tablets()
    try:
        item, rows = _trade_rows(raw)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if item.category != "map.tablet":
        return None
    base = next((key for key, entry in data["bases"].items() if entry["en"] == item.base), None)
    if base is None:
        return None
    by_trade = {}
    for ident, mod in data["mods"].items():
        for trade in (mod["trade"], *mod.get("alt", ())):
            by_trade.setdefault(trade, []).append(ident)
    mods, lines, uses = [], [], None
    for row in rows:
        if row.id.startswith("implicit."):
            found = USES.search(row.text)
            uses = int(found.group(1)) if found else uses
            continue
        options = by_trade.get(row.id, [])
        # The modifier whose own id the row names, of the base's own pool before the general one.
        options = sorted((mod for mod in options if data["mods"][mod]["pool"] in ("all", base)),
                         key=lambda mod: (data["mods"][mod]["trade"] != row.id, data["mods"][mod]["pool"] != base))
        if options and options[0] not in mods:
            mods.append(options[0])
            lines.append(row.text.splitlines()[0])
    if uses is None:
        found = USES.search(raw)
        uses = int(found.group(1)) if found else None
    return OwnTablet(base, item.rarity or "normal", uses, tuple(mods), item.title or "", raw, tuple(lines))


def fits(tablet, goals=None):
    """[(goal, stars)] for the goals whose plan uses the tablet's base, best first: by its starred modifiers, then
    the goals whose plan is built on that base (a plain league tablet still serves its league)."""
    result = []
    for order, (goal, plan) in enumerate(PLANS.items()):
        if goals is not None and goal not in goals or tablet.base not in (*plan.slots, plan.city):
            continue
        stars = sum(1 for mod in tablet.mods if mod in plan.stars)
        if stars or plan.slots[0] == tablet.base:
            result.append((goal, stars, plan.slots[0] == tablet.base, order))
    result.sort(key=lambda item: (-item[1], not item[2], item[3]))
    return [(goal, stars) for goal, stars, _, _ in result]


def estimate(tablet, data=None):
    """(value in Exalted Orbs or None, sought-after mods): the dearest known modifier sets what it is worth."""
    data = data or load_tablets()
    values = [value for mod in tablet.mods if (value := market_value(mod, data)) is not None]
    sought = tuple(mod for mod in tablet.mods if sought_after(mod, data))
    return (max(values) if values else base_value(tablet.base, data)), sought
