"""Verdict, the price check that chooses its own search: which values say what an item sells for, how far the
listings can be trusted, and what a free affix could add. Plain data, no Tk; poe2_price_views.VerdictView shows it.

The rules (Fabi, 17.12.2026; draft in Doku/ENTWURF_VERDICT_2026-12-17.html):

1. Totals first. An armour piece searches its total Armour, Evasion and Energy Shield, a weapon its total DPS; each
   stands in for the lines that give it, flat and increased. Life and elemental resistance as pseudo totals.
   Fabi's Swiftstalker Coat (1206 Evasion after the Well of Souls) showed why: the old choice searched "54% increased
   Evasion Rating" and left the total out, so every coat with a similar line matched, and the price read 2-23 Chaos.
2. Defences count at 20% quality, as GGG indexes physical DPS and Exiled Exchange 2 compares, unless the item can no
   longer take quality (corrupted, sanctified). Quality multiplies a defence on its own, as it does physical damage.
3. Key modifiers always (poe2_trade_interest.KEY_MODIFIERS).
4. Then the strongest other modifiers the item class is bought for (interest weight 3), SEARCH_LIMIT values in all.
   Base implicits stay out: every item of the base has them.
5. The estimate: quick sale at the cheapest serious listing, patient sale at the fourth cheapest within the cheaper
   half. A listing below OUTLIER of the next one is a lure and stays out. Sure from SURE listings within TIGHT, fair
   from FAIR within WIDE (SURE listings wider are fair), else uncertain.
6. A free affix: a modifier the item class is bought for (weight 3) that the item does not have yet, from the
   ordinary pool its item level reaches (poe2_crafting_engine.family_list), at the median tier of the item's own
   modifiers, rolled to the middle of its range. The modifiers that raise a searched total come first.
7. A unique compares by every line that rolls within a range, in every view (Fabi, 18.12.2026): from the own roll
   less the tolerance of the range, as Exiled Exchange 2 searches a roll; a top roll searches exactly its value, since
   30 of 30 sells for more than 29. Exiled Exchange 2 checks them by itself only on uniques of up to three lines; the
   Runbook always does. Fixed lines stay out, every copy has them: unique_selection, roll_bounds. A line that names
   the variant ("… as though it was Boots" on Darkness Enthroned) is checked as well: each variant has its own price.
8. The Well of Souls (Fabi, 18.12.2026): the up to three offers for a hidden desecrated modifier are tried as a free
   affix is, each rolled to the middle of its tier in place of the placeholder. The offer the listings value most
   wins; before the search the one buyers of the class look for, then the one raising a searched total, then the
   better tier.
9. What the night runs learned (Fabi, 19.12.2026; poe2_price_rules): a weapon of nearly one kind of damage compares by
   that kind's DPS (market_dps_choice), searched in a narrower span where its price rises steeply with it; two or more
   flat attack modifiers are searched together where a third one was found to raise the price; a free affix whose
   modifier a night run found raising the price comes first. Every reason the Verdict gives names what it saw, with
   the night run's searches; it never claims that buyers look for something nobody checked.
10. Increased Rarity of Items found is always in the search, implicit and explicit, on every class it rolls on (Fabi,
    19.12.2026): a Gold Ring with 19% and 15% and a 13% implicit came to "1 Exalted, sure" without them, to 10-15
    Chaos with them. Prefix and suffix together (double rarity) are searched as the sum GGG indexes, the implicit
    beside it (GGG's Trade has no pseudo total of rarity), and the Verdict says so. Left out, rarity is a warning and
    the Verdict at best fair: rarity_reason.
11. Three or more different resistances, chaos and those of implicit and rune lines counted, a line for two
    resistances for both, are searched each by its line with its own span; total elemental resistance stays unchecked
    (Fabi, 20.12.2026: a Lazuli Ring with 14 % lightning, 22 % fire and 35 % cold came to 1 Exalted by its "+71% total
    Elemental Resistance", to 4-10 Exalted by its three lines). Fewer keep the total: market_separate_resistances.
    One resistance of more than 75 %, all its lines summed, is searched by its own total, the elemental total
    unchecked; from 66 % the Verdict suggests it, above 72 % it urges it (market_high_resistances): a single very high
    resistance is rare, the total undervalues it. Both rules may hold at once: every resistance on its own, the high
    one by its total.
"""

from dataclasses import dataclass, field, replace
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
import gzip
import json
import math
import re
import statistics
from types import SimpleNamespace

import poe2_crafting_engine as engine
import poe2_price_rules as price_rules
from poe2_build_interchange import _pob_item
from poe2_build_items import RANGE, RARITY_HEADER
from poe2_affinities import affinity_rank, is_affinity_stat
from poe2_item_actions import (ADVANCED_HEADER, AFFIX_LIMITS, CORRUPTION_STATES, DEFENCE_FILTERS, DEFENCE_LINES,
                               ELEMENTAL_TOTAL, PRESELECTED_TOTALS, TRADE_STATS, _gear_data, _header_traits, _market_modifier,
                               _market_roll_text, _market_stat_patterns, _stat_template, market_affix_details,
                               market_affix_slots, market_defence_covers, market_defence_filters, market_dps_choice,
                               market_dps_covers, market_dps_shares, market_key_rows, market_pseudo_totals,
                               market_alone_resistances, market_high_resistances, market_separate_resistances,
                               market_summed_parts, market_summed_slots, market_without_elemental_total,
                               market_trade_bounds, market_trade_filters, market_weapon_filters, trade_item,
                               trade_stat_name)
from poe2_price_summary import listed_text, price_text, sale_prices, summarize_prices, unit_label
from poe2_trade_interest import CHECK_SCORE, EXPLICIT_GROUPS, interest, rarity_row, tier_quality
from poe2_well_of_souls import _german_lines, _occupied, veiled_side, veiled_sides

QUALITY = 20
SEARCH_LIMIT = 5
# Item classes whose value the rules know: equipment. Jewels, flasks, waystones, tablets and relics keep the item
# check's own choice.
SMART_CLASSES = ("armour.", "weapon.", "accessory.")
# How sure a price is (rule 5), stricter since 21.12.2026 (Fabi: many players rely on the price, in doubt rather
# "Mittel" or "Unsicher"): "sure" needs 8 listings whose patient price stays within 1.5 times the quick one, "fair"
# 4 within 3 times; 8 listings spread wider are fair, fewer spread wider unsure.
SURE, FAIR = 8, 4
TIGHT, WIDE = 1.5, 3.0
OUTLIER = .5
OUTLIERS = 2
# Lures are told apart only among this many listings.
LURE_COMPARE = 3
# From this many listings at the cheapest price the verdict calls it a price wall.
WALL = 4
# The tolerances a search too narrow for enough listings widens to, one step a click: a check starts at ±5 %
# (poe2_item_actions_ui.DEFAULT_TOLERANCE), then 10, then 20 (Fabi, 20.12.2026).
TOLERANCE_STEPS = (10, 20)
# How much a filter is worth keeping when the search has to loosen: totals that carry the price last.
TOTAL_SCORES = {"dps": 12, "pdps": 12, "edps": 12, "ar": 12, "ev": 12, "es": 12, "pseudo.pseudo_total_life": 9,
                "pseudo.pseudo_total_elemental_resistance": 8}
# The totals a free affix can raise, as the verdict names them: (German, English game term).
TOTAL_NAMES = {**{key: (german, english) for key, english, german in DEFENCE_FILTERS},
               "dps": ("DPS", "DPS"), "pseudo.pseudo_total_life": ("Leben", "Life"),
               "pseudo.pseudo_total_elemental_resistance": ("Elementarwiderstand", "Elemental Resistance")}
DEFENCE_LABELS = {"ar": ("Armour", "Rüstung"), "ev": ("Evasion Rating", "Ausweichwert"),
                  "es": ("Energy Shield", "Energieschild")}
ITEM_LEVEL = re.compile(r"^(?:Item Level|Gegenstandsstufe):", re.I)
TAGGED = re.compile(r"\((?:implicit|enchant|rune)\)\s*$", re.I)
STATUS = frozenset({"corrupted", "verderbt", "twice corrupted", "doppelt verderbt", "mirrored", "gespiegelt",
                    "unidentified", "nicht identifiziert", "sanctified", "geheiligt", "fractured item", "brüchiges item"})


# ---- the search

@dataclass(frozen=True)
class Selection:
    """The filters Verdict searches, the item's own lines a checked total counts, and the defences at 20% quality
    where they differ from the item's ({filter: value})."""
    checked: frozenset
    covered: frozenset
    scaled: dict
    # {filter: tolerance in percent} where a night run found the price rising steeply with the value (rule 9).
    tolerances: dict = field(default_factory=dict)
    # Filter ids chosen because a night run found their combination raising the price (rule 9).
    combined: frozenset = frozenset()


def smart_class(item):
    return bool(item and not item.unique and item.market_modifiers is not None
                and item.category.startswith(SMART_CLASSES))


def modifier_score(item, row, details=None):
    """(score, weight) of a modifier row as poe2_trade_interest.preselected rates it; (0, 0) for rows it skips:
    base implicits, runes and enchantments."""
    group = row.id.partition(".")[0]
    _, tier = (details if details is not None else market_affix_details(item)).get(row.id, ("other", None))
    if not (group in EXPLICIT_GROUPS or group == "implicit" and tier == "corrupted"):
        return 0, 0
    weight = interest(item.category, trade_stat_name(row.id) or row.text)
    return round(weight * weight * tier_quality(tier), 3), weight


def filter_score(item, ident, details=None):
    """How much a filter is worth keeping: a total by TOTAL_SCORES, a modifier by its interest score."""
    if ident in TOTAL_SCORES:
        return TOTAL_SCORES[ident]
    if rarity_row(ident):
        # Rarity carries the price as a total does (rule 10): loosening takes it out last.
        return TOTAL_SCORES["dps"]
    if ident.startswith("pseudo."):
        return 6
    row = next((row for row in market_trade_filters(item) if row.id == ident), None)
    return modifier_score(item, row, details)[0] if row else 0


def quality_scaled(item):
    """{defence filter: value at 20% quality} of an armour piece below it that can still take quality."""
    quality = item.quality or 0
    if quality >= QUALITY or any(state in item.states for state in (*CORRUPTION_STATES, "sanctified")):
        return {}
    factor = Decimal(100 + QUALITY) / (100 + quality)
    return {row.id: int((Decimal(row.text.rpartition(": ")[2]) * factor).quantize(Decimal(1), ROUND_HALF_UP))
            for row in market_defence_filters(item)}


def smart_selection(item):
    """The Verdict's search for an equipment item (rules 1 to 4), None for an item it leaves to the defaults."""
    if not smart_class(item):
        return None
    rows = market_trade_filters(item)
    details = market_affix_details(item)
    chosen, covered = [], set()
    compared = market_dps_choice(item)
    for row in market_weapon_filters(item):
        if row.id == compared:
            chosen.append(row.id)
            covered.update(market_dps_covers(item))
    for row in market_defence_filters(item):
        chosen.append(row.id)
        covered.update(market_defence_covers(item, row.id))
    # Three or more different resistances are searched each by its line, never by their sum; a resistance above
    # 75 % by its own total (rule 11).
    separate, alone = market_separate_resistances(item), market_alone_resistances(item)
    without = market_without_elemental_total(item)
    for total in market_pseudo_totals(item):
        if (total.row.id in alone
                or total.row.id in PRESELECTED_TOTALS and not (without and total.row.id == ELEMENTAL_TOTAL)):
            chosen.append(total.row.id)
            covered.update(total.covers)
    chosen.extend(ident for ident in (*alone, *separate) if ident not in chosen and ident not in covered)
    keys = market_key_rows(item)
    chosen.extend(row.id for row in rows if row.id in keys and row.id not in covered)
    # Increased Rarity of Items found always, implicit and explicit (rule 10, Fabi 19.12.2026).
    chosen.extend(row.id for row in rows if rarity_row(row.id) and row.id not in chosen and row.id not in covered)
    combined = combined_rows(item)
    chosen.extend(ident for ident in combined if ident not in chosen and ident not in covered)
    scored = []
    for row in rows:
        if row.id in covered or row.id in chosen:
            continue
        score, weight = modifier_score(item, row, details)
        if score:
            scored.append((score, weight, row.id))
    scored.sort(key=lambda entry: (-entry[0], -entry[1]))
    for score, weight, ident in scored:
        if len(chosen) >= SEARCH_LIMIT:
            break
        if weight == 3 and score >= CHECK_SCORE:
            chosen.append(ident)
    if not chosen and scored:
        # An item without totals or class modifiers still compares by its best line.
        chosen.append(scored[0][2])
    tolerances = {}
    if compared in chosen and (learned := price_rules.tolerance(item.category, compared, None,
                                                                dict(item.dps or ()).get(compared))) is not None:
        tolerances[compared] = learned
    return Selection(frozenset(chosen), frozenset(covered), quality_scaled(item), tolerances, frozenset(combined))


# The factor by which a night run's comparison must raise the price before the rules act on it.
STRONG = 1.5


def combined_rows(item):
    """Filter ids of the item's flat attack modifiers where it has two or more and a night run found the number of
    them raising the class's price (rule 9): a ring with three flat attack modifiers compares with rings that have
    them, not with every ring of the same life and resistances."""
    values = {row.id: _row_value(row) for row in market_trade_filters(item) if row.id in price_rules.FLAT_ATTACK}
    minimums = price_rules.flat_minimums(item.category)
    rows = [ident for ident, value in values.items() if value is None or value >= minimums.get(ident, 0)]
    if len(rows) < 2:
        return ()
    evidence = price_rules.flat_evidence(item.category, len(rows) - 1)
    if evidence is None or evidence.factor < STRONG:
        return ()
    return tuple(rows)


def _row_value(row):
    """The value GGG indexes for a modifier row (the average of "Adds # to #"), None if it has none."""
    try:
        value, _ = market_trade_bounds(row, 0)
    except ValueError:
        return None
    return float(value) if value is not None else None


# Pseudo totals GGG's Trade sums of one explicit line the item's text gives no total for (market_pseudo_totals).
PSEUDO_OF_LINE = {"pseudo.pseudo_increased_movement_speed": "explicit.stat_2250533757"}


def kombi_values(item):
    """The item's values by Trade filter id, lines and pseudo totals, and of each total the lines that, all checked,
    search it as well ({id: value}, {total: {line ids}}): what a combination rule of a night run reads."""
    values, lines = {}, {}
    for row in market_trade_filters(item):
        if (value := _row_value(row)) is not None:
            values[row.id] = value
    for total in market_pseudo_totals(item):
        if (value := _row_value(total.row)) is not None:
            values[total.row.id] = value
            lines[total.row.id] = set(total.covers)
    for pseudo, line in PSEUDO_OF_LINE.items():
        if pseudo not in values and line in values:
            values[pseudo] = values[line]
            lines[pseudo] = {line}
    return values, lines


def kombi_reason(item, checked, language):
    """The combination of sought-after modifiers a night run found raising the price of the item's class (rule 9):
    "kombi" while the search holds it, a "missing" warning once one of them is out; None without such a finding."""
    # The night's probes were uncorrupted rares (tools/preis_rechenkern.query): a magic or corrupted item compares
    # with other listings (review, 19.12.2026).
    if (item is None or item.unique or item.rarity != "rare" or not item.category
            or {"corrupted", "twice_corrupted"} & set(item.states or ())
            or not price_rules.kombi_rules(item.category, STRONG)):
        return None
    values, lines = kombi_values(item)
    found = price_rules.kombi_evidence(item.category, values, STRONG)
    if found is None:
        return None
    evidence, idents = found
    english = language == "en"
    checked = set(checked)

    def searched(ident):
        # A total is searched by itself, or by every line it sums each kept in the search (review, 19.12.2026: one
        # of two resistances does not search their total).
        return ident in checked or bool(lines.get(ident)) and lines[ident] <= checked

    missing = price_rules.kombi_unsearched(evidence.rule, values, searched)
    if not missing:
        return Reason("kombi", ("Compared with items that have the same sought-after combination. " if english else
                                "Verglichen mit Items, die dieselbe gesuchte Kombination haben. ")
                      + evidence.text(language), idents)
    # Flat attack modifiers as a group (their Trade texts have two numbers), the others in GGG's words.
    flats = [ident for ident in missing if ident in price_rules.FLAT_ATTACK]
    named = price_rules.need_text({ident: values[ident] for ident in missing if ident not in flats}, language)
    if flats:
        group = "the good flat attack modifiers" if english else "die guten Flat-Angriffsmods"
        named = f"{named} {'and' if english else 'und'} {group}" if named else group[0].upper() + group[1:]
    plural = len(missing) > 1
    return Reason("missing", (f"{named} {'are' if plural else 'is'} not in the search, the price is likely too low. "
                              if english else
                              f"{named} {'sind' if plural else 'ist'} nicht in der Suche, der Preis liegt wohl zu "
                              f"tief. ") + evidence.text(language), tuple(missing))


@dataclass(frozen=True)
class Reason:
    """One reason for the price, as the Verdict tells it: "basis" (by which DPS it compares), "span" (a narrower
    tolerance), "combo" (modifiers searched together) or "craft" (a free affix)."""
    kind: str
    text: str
    # The filters the reason speaks of: it holds while they stay in the search.
    idents: tuple = ()


def price_reasons(item, selection, language):
    """Why the Verdict searches as it does, each reason with what a night run saw (rule 9); () for an item the
    rules do not touch."""
    def text(german, english):
        return english if language == "en" else german

    if item is None or selection is None:
        return ()
    english = language == "en"
    reasons = []
    compared = market_dps_choice(item)
    values = dict(item.dps or ())
    if compared in ("pdps", "edps") and compared in selection.checked:
        physical, elemental = market_dps_shares(item)
        share = round(100 * (physical if compared == "pdps" else elemental))
        name = price_rules.DPS_NAMES[compared][english]
        value = _number_text(values[compared], language)
        sentence = (text(f"Verglichen nach {name} {value}: {share} % des Schadens sind physisch.",
                         f"Compared by {name} {value}: {share}% of the damage is physical.") if compared == "pdps" else
                    text(f"Verglichen nach {name} {value}: {share} % des Schadens sind elementar.",
                         f"Compared by {name} {value}: {share}% of the damage is elemental."))
        if (evidence := price_rules.dps_evidence(item.category, compared, values[compared])) is not None:
            sentence += " " + evidence.text(language)
        reasons.append(Reason("basis", sentence, (compared,)))
    for ident, percent in selection.tolerances.items():
        if (learned := price_rules.tolerance_rule(item.category, ident)) is not None:
            name = price_rules.DPS_NAMES.get(ident, (ident, ident))[english]
            reasons.append(Reason("span", text(
                f"{name} mit ±{percent} % gesucht statt der üblichen Toleranz. {price_rules.rule_text(learned, language)}",
                f"{name} searched within ±{percent}% instead of the usual tolerance. "
                f"{price_rules.rule_text(learned, language)}"), (ident,)))
            continue
        found = price_rules.slope(item.category, ident, values.get(ident))
        if found is None:
            continue
        factor, rule = found
        name = price_rules.DPS_NAMES.get(ident, (ident, ident))[english]
        rise = _number_text(round(factor, 1), language)
        reasons.append(Reason("span", text(
            f"{name} mit ±{percent} % gesucht statt der üblichen Toleranz, denn 10 % mehr {name} kosten hier etwa "
            f"{rise}-mal so viel. {price_rules.rule_text(rule, language)}",
            f"{name} searched within ±{percent}% instead of the usual tolerance: here 10% more {name} cost about "
            f"{rise} times as much. {price_rules.rule_text(rule, language)}"), (ident,)))
    for high in market_high_resistances(item):
        if high.level == "alone" and high.ident in selection.checked:
            reasons.append(Reason("resistance", resistance_sentence(high, language), (high.ident,)))
    if selection.combined:
        count = len(selection.combined)
        if (evidence := price_rules.flat_evidence(item.category, count - 1)) is not None:
            reasons.append(Reason("combo", text(
                f"Verglichen mit Items, die dieselben {count} guten Flat-Angriffsmods haben. "
                f"{evidence.text(language)}",
                f"Compared with items that have the same {count} good flat attack modifiers. "
                f"{evidence.text(language)}"), tuple(selection.combined)))
    return tuple(reasons)


# The resistances by their game names: (German, English); hybrid writes German with the English name.
RESISTANCE_NAMES = {"fire": ("Feuerwiderstand", "Fire Resistance"), "cold": ("Kältewiderstand", "Cold Resistance"),
                    "lightning": ("Blitzwiderstand", "Lightning Resistance"),
                    "chaos": ("Chaoswiderstand", "Chaos Resistance")}


def resistance_name(part, language):
    german, english = RESISTANCE_NAMES[part]
    return german if language == "de" else english


def resistance_sentence(high, language):
    """Why a resistance above 75 % is searched on its own (rule 11)."""
    name, value = resistance_name(high.part, language), _number_text(high.value, language)
    if language == "en":
        return (f"{name} {value}% searched on its own, not only in the total: a single resistance this high is rare "
                "and worth more than the total shows.")
    return (f"{name} {value} % für sich gesucht, nicht nur in der Summe: ein einzelner Widerstand so hoch ist selten "
            "und mehr wert, als die Summe zeigt.")


def rarity_reason(item, checked, language):
    """Increased Rarity of Items found (rule 10, Fabi 19.12.2026): "rarity" for double rarity (a prefix and a
    suffix, with the implicit where the base has it) while all of it is in the search, a "missing" warning while any
    rarity line is out of it, None otherwise. Stacked rarity drives the price: a Gold Ring with 19% and 15% and its
    13% implicit came to 1 Exalted Orb without them in the search, to 10-15 Chaos with them."""
    if not smart_class(item):
        return None
    rows = [row for row in market_trade_filters(item) if rarity_row(row.id)]
    if not rows:
        return None
    hybrid, english = language == "hybrid", language == "en"
    name = "Rarity" if hybrid or english else "Gegenstandsseltenheit"
    implicit_word = "implicit" if hybrid or english else "implizit"

    def percent(value):
        return f"{_number_text(value, language)}%" if english else f"{_number_text(value, language)} %"

    def described(row):
        value = _row_value(row) or 0
        if row.id.startswith("implicit."):
            return f"{percent(value)} {implicit_word}"
        return f"{percent(value)} {'explicit' if hybrid or english else 'explizit'}"

    missing = [row for row in rows if row.id not in checked]
    if missing:
        parts = ", ".join(map(described, missing))
        whole = len(missing) == len(rows)
        return Reason("missing", f"{name} is {'not' if whole else 'not all'} in the search ({parts}): the price is "
                                 "likely too low, rarity drives it." if english else
                      f"{name} ist {'nicht' if whole else 'nicht ganz'} in der Suche ({parts}), der Preis liegt wohl "
                      f"zu tief: {'Rarity' if hybrid else 'Seltenheit'} treibt den Preis.",
                      tuple(row.id for row in missing))
    explicit = next((row for row in rows if not row.id.startswith("implicit.")), None)
    sides = [(side, ROLL_NUMBER.search(line)) for side, _, line in market_summed_parts(item).get(
        getattr(explicit, "id", None), ())]
    prefix = next((found.group() for side, found in sides if side == "Prefix" and found), None)
    suffix = next((found.group() for side, found in sides if side == "Suffix" and found), None)
    if prefix is None or suffix is None:
        return None
    implicit = next((row for row in rows if row.id.startswith("implicit.")), None)
    total, extra = _row_value(explicit) or 0, ""
    if implicit is not None:
        total += _row_value(implicit) or 0
        extra = (f", plus {described(implicit)}, {percent(total)} in all" if english else
                 f", dazu {described(implicit)}, zusammen {percent(total)}")
    prefix, suffix, both = percent(float(prefix)), percent(float(suffix)), percent(_row_value(explicit) or 0)
    if english:
        text = (f"Double Rarity: prefix {prefix} and suffix {suffix} make {both}{extra}. Stacked rarity drives the "
                "price: the search compares with items that have it too.")
    elif hybrid:
        text = (f"Doppelte Rarity: Prefix {prefix} und Suffix {suffix} ergeben {both}{extra}. Gestapelte Rarity "
                "treibt den Preis, die Suche vergleicht mit Items, die sie auch haben.")
    else:
        text = (f"Doppelte Gegenstandsseltenheit: Präfix {prefix} und Suffix {suffix} ergeben {both}{extra}. "
                "Gestapelte Seltenheit treibt den Preis, die Suche vergleicht mit Items, die sie auch haben.")
    return Reason("rarity", text, tuple(row.id for row in rows))


def socket_reason(item, checked, language):
    """The rune sockets' reason for a normal base a night run compared by its sockets: "sockets" while the sockets
    filter is in the search, a "missing" warning once it is out; None without such a finding (Fabi, 18.12.2026: an
    Exceptional Trarthan Cannon with three sockets came to 1 Exalted without the filter, 18-20 with it)."""
    count = getattr(item, "sockets", 0) or 0
    if item is None or item.rarity != "normal" or count < 2:
        return None
    evidence = price_rules.socket_evidence(item.category, count - 1)
    if evidence is None or (evidence.factor or 0) < STRONG:
        return None
    english = language == "en"
    if checked:
        return Reason("sockets", (f"Compared with bases with at least {count} rune sockets. " if english else
                                  f"Verglichen mit Basen mit mindestens {count} Sockeln. ") + evidence.text(language),
                      ("sockets",))
    return Reason("missing", (f"“Sockets ({count})” is not in the search, the price is likely too low. " if english
                              else f"„Sockel ({count})“ ist nicht in der Suche, der Preis liegt wohl zu tief. ")
                  + evidence.text(language), ("sockets",))


def missing_drivers(item, selection, checked, language):
    """The reasons of price_reasons whose filters the player took out of the search, each as a warning: the listings
    then miss what a night run found raising the price, so the Verdict is at best fair."""
    def text(german, english):
        return english if language == "en" else german

    found = []
    for reason in price_reasons(item, selection, language):
        if reason.kind not in ("basis", "combo") or set(reason.idents) <= set(checked):
            continue
        if reason.kind == "basis":
            ident = reason.idents[0]
            name = price_rules.DPS_NAMES[ident][language == "en"]
            evidence = price_rules.dps_evidence(item.category, ident, dict(item.dps or ()).get(ident))
            # Only a finding that the kind of damage raises the price makes its absence a warning; the night's
            # floors say how far, not a factor (a warstaff's 2800 reads as nonsense).
            if evidence is None or (evidence.factor or 0) < STRONG:
                continue
            found.append(Reason("missing", text(
                f"{name} ist nicht in der Suche, der Preis liegt wohl zu tief. {evidence.text(language)}",
                f"{name} is not in the search, the price is likely too low. {evidence.text(language)}"),
                reason.idents))
        else:
            evidence = price_rules.flat_evidence(item.category, len(reason.idents) - 1)
            found.append(Reason("missing", text(
                "Die guten Flat-Angriffsmods sind nicht alle in der Suche, der Preis vergleicht mit billigeren Items.",
                "The good flat attack modifiers are not all in the search, the price compares with cheaper items.")
                + (" " + evidence.text(language) if evidence is not None else ""), reason.idents))
    return tuple(found)


def _number_text(value, language):
    text = f"{float(value):g}"
    return text.replace(".", ",") if language != "en" else text


# ---- a unique's rolls (rule 7)

ROLL_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")
# A roll in the top third of its range is a strong one: the price follows the rolls.
STRONG_ROLL = 2 / 3


@dataclass(frozen=True)
class Roll:
    """A unique's line that rolls within a range: the item's own value and the range, both averaged over the
    line's numbers as GGG's Trade averages "Adds # to #"."""
    value: float
    low: float
    high: float

    @property
    def quality(self):
        return 1.0 if self.high <= self.low else max(0.0, min(1.0, (self.value - self.low) / (self.high - self.low)))

    @property
    def perfect(self):
        return self.value >= self.high


def _mean(values):
    return sum(values) / len(values)


# A number of a catalogue line: a range, "-(20-5)" with its sign outside, or a fixed number ("Adds 1 to (193-207)").
LINE_NUMBER = re.compile(r"(?P<sign>[-−])?\((?P<low>[+−-]?\d+(?:\.\d+)?)\s*(?:—|–|to|-)\s*(?P<high>[+−-]?\d+(?:\.\d+)?)\)"
                         r"|(?P<fixed>[+−-]?\d+(?:\.\d+)?)")
TRADE_NUMBER = re.compile(r"#|[+-]?\d+(?:\.\d+)?")


def _signed(text):
    return float(text.replace("−", "-"))


def _line_numbers(line):
    """(low, high) of each number of a catalogue line, in order; a fixed number is its own range."""
    numbers = []
    for match in LINE_NUMBER.finditer(line):
        if match["fixed"] is not None:
            numbers.append((_signed(match["fixed"]),) * 2)
            continue
        low, high = _signed(match["low"]), _signed(match["high"])
        if match["sign"]:
            low, high = -low, -high
        numbers.append((min(low, high), max(low, high)))
    return numbers


@lru_cache(maxsize=1)
def _trade_texts():
    """{filter id: GGG's text of the stat}, "Adds # to # Lightning Damage"."""
    try:
        with gzip.open(TRADE_STATS, "rt", encoding="utf-8") as file:
            return dict(json.load(file)["stats"])
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _roll_of(line, ident, text):
    """(value, low, high) of a catalogue line with ranges against the item's line of the stat, averaged over the
    numbers GGG's Trade compares ("#" in its text); None when they do not line up."""
    numbers = _line_numbers(line)
    # Advanced item text attaches the tier's range to each roll ("86(50-100)% increased effect …"); only the roll
    # counts (Darkness Enthroned, Fabi 18.12.2026: no line was preselected).
    text = _market_roll_text(text)
    values = [float(number) for number in ROLL_NUMBER.findall(re.sub(r"(\d),(\d)", r"\1.\2", text))]
    places = [index for index, token in enumerate(TRADE_NUMBER.findall(_trade_texts().get(ident, "")))
              if token == "#"]
    if len(values) != len(numbers) or not places or max(places) >= len(numbers):
        # Without GGG's text: the ranges alone, where the line has no fixed number.
        ranged = [pair for pair, match in zip(numbers, LINE_NUMBER.finditer(line)) if match["fixed"] is None]
        if len(values) != len(ranged) or len(ranged) != len(numbers):
            return None
        places = range(len(numbers))
    picked = [numbers[index] for index in places]
    if all(low == high for low, high in picked):
        return None
    return (_mean([values[index] for index in places]), _mean([low for low, _ in picked]),
            _mean([high for _, high in picked]))


def _catalogue_roll(item, rows, patterns, kind, line):
    """(filter id, value, low, high) of one catalogue line among the item's rows, None if no row is its stat."""
    idents = [references.get(kind) for _, references, option, _ in patterns.get(_stat_template(line), ())
              if option is None]
    # The patterns miss some of GGG's stats ("+# to all Attributes" as an explicit): the item check's own match of
    # the line, its ranges at their middle, names them as the item's rows do.
    middle = RANGE.sub(lambda match: str(_mean([_signed(match[1]), _signed(match[2])])), line)
    if (modifier := _market_modifier(kind, middle, item.category)) is not None:
        idents += [modifier.id, *modifier.alternatives]
    for ident in dict.fromkeys(ident for ident in idents if ident):
        row = rows.get(ident)
        if row is not None and (roll := _roll_of(line, ident, row.text)) is not None:
            value, low, high = roll
            # "15% reduced Cold Damage" is -15 of GGG's "#% increased Cold Damage": the search compares that.
            return (ident, -value, -high, -low) if row.inverted else (ident, value, low, high)
    return None


# The roll in front of its range in an advanced copy: "212(200-300)%", "+6.71(5-7.5)%".
COPIED_ROLL = re.compile(r"([+-]?)\d+(?:\.\d+)?(?=\([+-]?\d)")


def unique_rolls(item):
    """{filter id: Roll} of a unique's lines that roll within a range, its base's implicit included (Fabi,
    18.12.2026: Death Rush read 1 Exalted Orb by its name, 4-6 Exalted Orbs by its rolls). The catalogue gives the
    ranges; lines meet by their Trade stat, so a German copy finds them as well."""
    if not item or not item.unique:
        return {}
    record = _gear_data()["uniques"].get(item.unique)
    rows = {row.id: row for row in market_trade_filters(item)}
    patterns = _market_stat_patterns()
    if record:
        implicits = list(_gear_data()["bases"].get(item.base, {}).get("implicit", ()))
        explicits = list(record.get("stats", ()))
        # The catalogue lists the base's implicit first among the unique's lines.
        listed = [line for line in implicits if line in explicits]
        for line in listed:
            explicits.remove(line)
        # A base of several variants (Two-Stone Ring, Dualstring Bow): the first line is the implicit of this variant
        # when the item has it as an implicit.
        if implicits and not listed and explicits and _catalogue_roll(item, rows, patterns, "implicit", explicits[0]):
            implicits = [explicits.pop(0)]
    else:
        # A unique the catalogue has no ranges of (new in 1.0, Belmund's Bane, Fabi 20.12.2026): an advanced copy
        # names each line's range itself, "212(200-300)% increased Physical Damage" reads as "(200-300)% …".
        copied = [(group, COPIED_ROLL.sub(r"\1", line)) for group, line in item.market_modifiers or ()
                  if RANGE.search(line)]
        implicits = [line for group, line in copied if group == "implicit"]
        explicits = [line for group, line in copied if group == "explicit"]
    # {filter id: [(value, low, high) of each catalogue line of that stat]}
    found = {}
    for kind, lines in (("implicit", implicits), ("explicit", explicits)):
        for index, line in enumerate(lines):
            if not RANGE.search(line):
                continue
            # A stat over two lines ("… Jewel Socket Passive Skills" / "containing Corrupted Magic Jewels").
            for text in (line, *(["\n".join(lines[index:index + 2])] if index + 1 < len(lines) else [])):
                if (roll := _catalogue_roll(item, rows, patterns, kind, text)) is not None:
                    found.setdefault(roll[0], []).append(roll[1:])
                    break
    rolls = {}
    for ident, candidates in found.items():
        value = candidates[0][0]
        # Two lines of one stat: the line whose range holds the value (a ring's implicit of another variant listed
        # among the lines), else both together.
        low, high = next(((low, high) for _, low, high in candidates if low <= value <= high),
                         (sum(low for _, low, _ in candidates), sum(high for _, _, high in candidates)))
        if not low <= value <= high:
            low, high = candidates[0][1:]
        rolls[ident] = Roll(value, low, high)
    return rolls


def roll_minimum(roll, tolerance=10):
    """The least a comparable listing rolls: the own value less the tolerance of the range's width, never below the
    range; a top roll searches its own value. As Exiled Exchange 2 does: 123 of 120-160 searches 120, 90 of 75-125
    searches 85, 125 of 75-125 searches 125."""
    try:
        percent = float(str(tolerance).replace(",", ".")) if str(tolerance).strip() else 10
    except ValueError:
        percent = 10
    if roll.perfect:
        return roll.value
    lower = max(roll.low, roll.value - (roll.high - roll.low) * percent / 100)
    whole = all(float(number).is_integer() for number in (roll.value, roll.low, roll.high))
    return float(math.floor(lower)) if whole else round(lower, 1)


def roll_bounds(roll, tolerance=10):
    """(least, most) a comparable listing rolls; most is None but for a top roll, which searches exactly its value:
    30 of 30 sells for more than 29 of 30 (Fabi, 18.12.2026)."""
    lower = roll_minimum(roll, tolerance)
    return lower, lower if roll.perfect else None


VARIANT_LINE = re.compile(r"^This item gains bonuses from Socketed (?:Items|Soul Cores) as though it was")


def unique_search(item):
    """({filter id: Roll}, ids of fixed lines) a unique is searched by (rule 7): every line that rolls within a
    range, the base's implicit included, a corrupted implicit and the line that names its variant."""
    rolls = {ident: roll for ident, roll in unique_rolls(item).items() if roll.high > roll.low}
    details = market_affix_details(item)
    corrupted = {ident for ident, (section, tier) in details.items() if section == "implicit" and tier == "corrupted"}
    # Darkness Enthroned rolls as Helmet, Body Armour, Gloves, Boots or Shield (Fabi, 18.12.2026); GGG's stat text
    # names it in either client language.
    corrupted |= {row.id for row in market_trade_filters(item) if VARIANT_LINE.search(trade_stat_name(row.id))}
    # Pale Sovereign's Demand is worth its highest affinity (19.12.2026: any 140 Chaos, with Moderate Aegis 15 Divine,
    # with Greater Aegis 47 Divine). All three together hardly a listing has (19 × 59 × 19); the others stay to check.
    if affinities := [row.id for row in market_trade_filters(item) if is_affinity_stat(row.id)]:
        corrupted.add(max(affinities, key=affinity_rank))
    if any(state in item.states for state in CORRUPTION_STATES):
        # A plain copy does not name the corrupted implicit: it is the implicit the base does not have.
        base = {references.get("implicit") for line in _gear_data()["bases"].get(item.base, {}).get("implicit", ())
                for _, references, _, _ in _market_stat_patterns().get(_stat_template(line), ())}
        corrupted |= {row.id for row in market_trade_filters(item) if row.id.startswith("implicit.") and row.id not in base}
    return rolls, frozenset(corrupted)


def unique_selection(item):
    """The search of a unique (rule 7) as a Selection: every rolled line and a corrupted implicit. None for a unique
    without either (or one the catalogue does not know): its name is its price."""
    rolls, corrupted = unique_search(item)
    if not rolls and not corrupted:
        return None
    return Selection(frozenset(rolls) | corrupted, frozenset(), {})


# ---- the estimate

@dataclass(frozen=True)
class Assessment:
    """The listings' prices without lures, in the currency of the cheapest serious listing; with exchange rates an
    Exalted price worth a Chaos Orb or more in Chaos Orbs (summarize_prices). A lure keeps the currency it is
    listed in."""
    summary: object
    low: float
    high: float
    following: float | None
    count: int
    outliers: tuple
    level: str


def assess(prices, rates=None):
    """An Assessment of (amount, currency) per listing (rule 5), None without a usable price."""
    prices = [(float(amount), currency) for amount, currency in prices
              if type(amount) in (int, float) and amount > 0 and currency]
    every = summarize_prices(prices, rates)
    if every is None:
        return None
    known = sorted((index for index, value in enumerate(every.values) if value is not None),
                   key=every.values.__getitem__)
    lures = []
    while len(lures) < OUTLIERS and len(known) - len(lures) >= LURE_COMPARE:
        first, second = known[len(lures)], known[len(lures) + 1]
        if every.values[first] >= OUTLIER * every.values[second]:
            break
        lures.append(first)
    summary = summarize_prices([price for index, price in enumerate(prices) if index not in lures], rates)
    low, high = summary.sell_range()
    count = len(summary.known)
    if count >= SURE:
        level = "sure" if high <= TIGHT * low else "fair"
    else:
        level = "fair" if count >= FAIR and high <= WIDE * low else "unsure"
    return Assessment(summary, low, high, summary.next_price(), count, tuple(prices[index] for index in lures), level)


def verdict_sentences(assessment, language, rates=None, *, ranged=False):
    """The verdict in a few sentences: lures first, then where the listings start and how many stand there. Every
    price in them as a player lists it, a whole number of a currency (poe2_price_summary.sale_prices, Fabi's variant
    C, 20.12.2026). "Schnell weg" and "Mit Geduld" stand above the sentences and are not said again; a single price
    is. `ranged`: a range stands above instead (option "Spanne"), the sentences say which end sells fast as before.
    `rates` as for assess."""
    def text(german, english):
        return english if language == "en" else german

    summary = assessment.summary
    quick, patient = sale_prices(assessment.low, assessment.high, summary.currency, rates)
    low = listed_text(quick, language)
    parts = []
    if outliers := assessment.outliers:
        amount, currency = outliers[0]
        lure = f"{price_text(amount, language, currency)} {unit_label(currency, language)}"
        parts.append(text(f"Ein Angebot steht für {lure}, wohl ein Lockpreis oder Fehler.",
                          f"One listing is at {lure}, likely a lure or a mistake.") if len(outliers) == 1 else
                     text(f"{len(outliers)} Angebote ab {lure} liegen weit darunter, wohl Lockpreise.",
                          f"{len(outliers)} listings from {lure} sit far below, likely lures."))
    count = assessment.count
    if assessment.level == "unsure":
        parts.append(text(f"Das einzige ähnliche Angebot steht für {low}.",
                          f"The only similar listing is at {low}.") if count == 1 else
                     text(f"Nur {count} ähnliche Angebote, das günstigste für {low}.",
                          f"Only {count} similar listings, the cheapest at {low}."))
        return " ".join(parts)
    alike = summary.alike
    if outliers:
        first = text(f"Die übrigen {count} beginnen bei {low}", f"The other {count} start at {low}")
    elif alike > 1:
        first = text(f"{alike} ähnliche Items stehen für {low}", f"{alike} similar items are listed at {low}")
    else:
        first = text(f"Das günstigste ähnliche Item steht für {low}", f"The cheapest similar item is listed at {low}")
    # The next listings only where they list for more than the cheapest.
    following = (sale_prices(assessment.low, assessment.following, summary.currency, rates)[1]
                 if assessment.following is not None else None)
    if following is not None:
        following = listed_text(following, language)
        first += text(f", die nächsten ab {following}", f", the next ones from {following}")
    parts.append(first + ".")
    # Beside a range the ends go with their currency where they differ in it: "für 10 Erhabene … für 2 Chaos".
    mixed = patient is not None and patient[1] != quick[1]
    fast = listed_text(quick, language) if mixed else quick[0]
    slow = (listed_text(patient, language) if mixed else patient[0]) if patient is not None else None
    if alike >= WALL:
        parts.append(text(f"Bei {quick[0]} stehen {alike} Angebote: Für einen schnellen Verkauf setzt du knapp "
                          f"darunter an.", f"{alike} listings sit at {quick[0]}: to sell fast, list just below."))
        if ranged and slow is not None:
            parts.append(text(f"Für {slow} brauchst du Geduld.", f"At {slow} it takes patience."))
    elif patient is None:
        parts.append(text(f"Für {quick[0]} geht es schnell weg.", f"At {quick[0]} it sells fast."))
    elif ranged:
        parts.append(text(f"Für {fast} geht es schnell weg, für {slow} brauchst du Geduld.",
                          f"At {fast} it sells fast, at {slow} it takes patience."))
    return " ".join(parts)


@dataclass(frozen=True)
class Loosen:
    """A way to compare more listings: "unlock" the fixed values (idents), widen the "tolerance" to value or "drop"
    the weakest filter (idents)."""
    kind: str
    idents: tuple = ()
    value: str = ""


def loosen_choices(rows, tolerance):
    """Up to three ways to loosen a search that found too few listings, each a different one: free the fixed values,
    widen the tolerance, leave out the weakest checked filter (never the only one). rows: (filter id, checked,
    locked, score) in the order of the search; `tolerance` the narrowest span a checked, free row is searched with."""
    choices = []
    if locked := tuple(ident for ident, checked, fixed, _ in rows if checked and fixed):
        choices.append(Loosen("unlock", locked))
    try:
        current = float(str(tolerance).replace(",", "."))
    except ValueError:
        current = TOLERANCE_STEPS[0]
    # The next step above the narrowest span: ±5 % offers 10, ±10 offers 20; a learned ±3 % offers 10 as well.
    if (wider := next((step for step in TOLERANCE_STEPS if step > current), None)) is not None:
        choices.append(Loosen("tolerance", value=str(wider)))
    checked = [(score, index, ident) for index, (ident, on, _, score) in enumerate(rows) if on]
    if len(checked) > 1:
        choices.append(Loosen("drop", (min(checked)[2],)))
    return tuple(choices)


# ---- a free affix (rule 6)

@dataclass(frozen=True)
class Upgrade:
    """A modifier for a free affix and what it changes. `line` is the rolled English line, `german` the same in
    German, `values` the roll range ("235–261"); `raw` is the item text with the modifier and its defences, and
    `changes` ((filter, before, after), ...) the searched totals it raises."""
    side: str
    free: int
    tier: int
    line: str
    german: str
    values: str
    raw: str
    changes: tuple
    gain: float
    # What a night run found such a modifier adding on the class (poe2_price_rules.Evidence), None if unchecked.
    evidence: object = None


def free_affixes(item):
    """{"Prefix": n, "Suffix": n} free on a rare that can still be crafted; empty for any other item."""
    if (not item or item.unique or item.rarity != "rare"
            or any(state in item.states for state in (*CORRUPTION_STATES, "sanctified"))):
        return {}
    details = market_affix_details(item)
    free = {}
    for side in ("Prefix", "Suffix"):
        own = market_affix_slots(item, side)
        if own is None:
            own = (sum(1 for section, _ in details.values() if section == side)
                   + market_summed_slots(item).count(side) + veiled_sides(item).count(side.casefold()))
        free[side] = max(0, AFFIX_LIMITS["rare"] - own)
    return free


def target_tier(item):
    """The tier a new modifier gets: the median of the item's own tiers (T1, T2, T3 → T2), the worse of two."""
    tiers = [tier for section, tier in market_affix_details(item).values()
             if section in ("Prefix", "Suffix") and type(tier) is int]
    return statistics.median_high(tiers) if tiers else 3


def _defence_value(item, key):
    row = next((row for row in market_defence_filters(item) if row.id == key), None)
    return Decimal(row.text.rpartition(": ")[2]) if row else None


def _defence_parts(item, key):
    """(flat, increased) of the item's own lines that give the defence."""
    flat = increased = Decimal(0)
    for row in market_trade_filters(item):
        name = trade_stat_name(row.id) or ""
        if not DEFENCE_LINES[key].fullmatch(name):
            continue
        roll = market_trade_bounds(row, 0)[0]
        if roll is None:
            continue
        if name.startswith("#%"):
            increased += Decimal(str(roll))
        else:
            flat += Decimal(str(roll))
    return flat, increased


def defence_after(item, key, line):
    """The defence with one more modifier line, quality multiplying on its own; None if the line does not give it."""
    total = _defence_value(item, key)
    row = _market_modifier("explicit", line, item.category)
    name = trade_stat_name(row.id) if row else ""
    if total is None or not row or not DEFENCE_LINES[key].fullmatch(name or ""):
        return None
    value = Decimal(str(market_trade_bounds(row, 0)[0]))
    flat, increased = _defence_parts(item, key)
    quality = 1 + Decimal(item.quality or 0) / 100
    base = total / ((1 + increased / 100) * quality)
    if name.startswith("#%"):
        after = base * (1 + (increased + value) / 100) * quality
    else:
        after = (base + value) * (1 + increased / 100) * quality
    return int(after.quantize(Decimal(1), ROUND_HALF_UP))


def _explicit_section(lines):
    """Index of the line after the item's explicit modifiers, or None."""
    level = next((index for index, line in enumerate(lines) if ITEM_LEVEL.match(line.strip())), None)
    if level is None:
        return None
    cuts = [index for index, line in enumerate(lines) if line.strip().startswith("--------")]
    for start, end in zip([-1, *cuts], [*cuts, len(lines)]):
        body = [line.strip() for line in lines[start + 1:end] if line.strip()]
        if start < level or not body:
            continue
        header = ADVANCED_HEADER.match(body[0])
        if header and _header_traits(header["kind"])[1] != "explicit":
            continue
        plain = [line for line in body if not line.startswith("{")]
        if not plain or all(TAGGED.search(line) for line in plain) or any(line.casefold() in STATUS for line in plain):
            continue
        if any(line.endswith(":") or ": " in line and not line.startswith("{") for line in plain):
            continue
        return end
    return None


def with_modifier(raw, line, side, tier, defences=None, at=None):
    """The item text with one more explicit modifier at the end of its modifiers (or at line `at`) and the defences
    it changes ({filter: value}); None when the text has no place for it."""
    lines = raw.replace("\r\n", "\n").split("\n")
    end = _explicit_section(lines) if at is None else at
    if end is None:
        return None
    while at is None and end > 0 and not lines[end - 1].strip():
        end -= 1
    german = bool(re.search(r"^Seltenheit:", raw, re.M | re.I))
    added = [line]
    if any(ADVANCED_HEADER.match(text.strip()) for text in lines):
        kind = (("Präfix-Modifikator" if side == "Prefix" else "Suffix-Modifikator") if german else
                f"{side} Modifier")
        added.insert(0, f'{{ {kind} "" ({"Stufe" if german else "Tier"}: {tier}) }}')
    lines[end:end] = added
    for key, value in (defences or {}).items():
        english, german_label = DEFENCE_LABELS[key]
        pattern = re.compile(rf"^(\s*(?:{re.escape(english)}|{re.escape(german_label)}):\s*)\d[\d.,]*")
        lines = [pattern.sub(lambda match: f"{match[1]}{value}", text) for text in lines]
    return "\n".join(lines)


def _parsed(raw):
    if not raw or not RARITY_HEADER.search(raw):
        return None
    gear = _pob_item(SimpleNamespace(text=raw))
    return trade_item(gear) if gear else None


def _totals(item):
    values = {}
    for row in (*market_weapon_filters(item), *market_defence_filters(item),
                *(total.row for total in market_pseudo_totals(item))):
        if row.id in TOTAL_NAMES and (number := re.search(r"\d+(?:\.\d+)?", row.text.rpartition(": ")[2]
                                                           if ": " in row.text else row.text)):
            values[row.id] = Decimal(number[0])
    return values


def _german_line(profile, tier, values):
    german = _german_lines(profile).get(str(tier["id"]))
    if not german or len(german) != 1:
        return None
    return re.sub(r"(\d)\.(\d)", r"\1,\2", " ".join(engine.rolled(list(german), values)[0].split()))


def affix_upgrades(item, raw):
    """The modifiers that could fill a free affix of the item, the best first (rule 6). Each is an Upgrade whose
    `raw` the Verdict searches as if the item had it."""
    free = free_affixes(item)
    if not any(free.values()) or not item.item_level or not raw:
        return ()
    db = engine.bench()
    base = db.bases.get(item.base)
    if not base:
        return ()
    profile = base.get("profile")
    draft = _draft(item, db)
    target = target_tier(item)
    before = _totals(item)
    # No two modifiers of one stat: _occupied knows only the lines that name a single group of the base.
    own = {row.id.partition(".")[2] for row in market_trade_filters(item) if row.id.partition(".")[0] != "implicit"}
    have = {row.id: _row_value(row) for row in market_trade_filters(item)}
    upgrades = []
    for side, count in free.items():
        if not count:
            continue
        for entry in engine.family_list(draft, db, side.casefold()):
            family = entry["family"]
            tiers = sorted((tier for tier in entry["tiers"] if (tier.get("weight") or 0) > 0),
                           key=lambda tier: tier["t"])
            if family["source"] != "Base" or not tiers or len(tiers[0]["lines"]) != 1:
                continue
            tier = next((tier for tier in tiers if tier["t"] >= target), tiers[-1])
            values = [field["value"] for field in engine.roll_fields(tier)]
            line = engine.rolled(tier["lines"], values)[0]
            row = _market_modifier("explicit", line, item.category)
            if row is None or "|" in row.id or row.alternatives or row.id.partition(".")[2] in own:
                continue
            # A modifier a night run found raising the price in combination counts whatever the class's list says
            # (Fabi, 19.12.2026: a third flat attack modifier beside two).
            evidence = price_rules.combo_gain(item.category, have, row.id, _row_value(row))
            if evidence is not None and evidence.factor < STRONG:
                evidence = None
            if evidence is None and interest(item.category, trade_stat_name(row.id) or line) < 3:
                continue
            german = _german_line(profile, tier, values) or line
            upgrade = _trial(item, raw, side, count, tier["t"], (line,), (german,), tier["lines"], before)
            if upgrade is not None:
                upgrades.append(replace(upgrade, evidence=evidence) if evidence else upgrade)
    # Checked by a night run first, the larger factor first; then what raises the searched totals most.
    upgrades.sort(key=lambda upgrade: (-(upgrade.evidence.factor if upgrade.evidence else 0), -upgrade.gain,
                                       upgrade.side, upgrade.line))
    return tuple(upgrades)


def _draft(item, db):
    """The item as the crafting bench sees it: its base, item level and the groups its modifiers take."""
    profile = (db.bases.get(item.base) or {}).get("profile")
    members = {}
    for ident in db.profiles.get(profile, ()):
        members.setdefault(db.family(ident)["group"], ident)
    mods = [{"group": members[group], "tier": "", "t": None, "side": side, "kind": "explicit", "rolls": []}
            for group, side in _occupied(item, profile).items() if side in engine.SIDES and group in members]
    return {"base": item.base, "level": item.item_level, "rarity": "rare", "mods": mods, "omens": [],
            "pending": None, "quality": 0}


# Tier this good or better counts as a good flat attack modifier (tools/preis_rechenkern.GOOD_TIER).
GOOD_TIER = 3


def slam_chances(item, stats, side=""):
    """(Exalted, Greater Exalted, Perfect Exalted Orb) chance that the orb adds one of `stats` (trade stat ids) at
    tier GOOD_TIER or better, by the weights of the crafting bench (game data); `side` "prefix" or "suffix" as an
    omen of Sinistral or Dextral Exaltation limits it. None for a grade the item cannot take."""
    if not item or not item.item_level or item.rarity != "rare":
        return ()
    db = engine.bench()
    if not db.bases.get(item.base):
        return ()
    draft = _draft(item, db)
    found = []
    for grade in range(len(engine.FLOORS["exalt"])):
        try:
            plan = engine.prepare(draft, db, "exalt", grade, {"addSide": side} if side else None)
        except engine.CraftError:
            found.append(None)
            continue
        total = hit = 0
        for row in plan["pool"]:
            tier, weight = row["tier"], row["tier"].get("weight") or 0
            total += weight
            if tier["t"] > GOOD_TIER or len(tier["lines"]) != 1:
                continue
            line = engine.rolled(tier["lines"], [field["value"] for field in engine.roll_fields(tier)])[0]
            if (modifier := _market_modifier("explicit", line, item.category)) is not None and modifier.id in stats:
                hit += weight
        found.append(hit / total if total else None)
    return tuple(found)


SLAM_ORBS = ("Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb")


def slam_worth(item, upgrade, rates):
    """((orb, chance, value, cost) ...) of each Exalted Orb grade in Divine Orbs: the chance times what the
    evidence's further modifier adds to the floor (the cheapest listings of the night), against the orb's price."""
    evidence = getattr(upgrade, "evidence", None)
    if evidence is None or evidence.kind != "flat" or not rates or not rates.get("Divine Orb"):
        return ()
    gain = float(evidence.rule["floor"]) - float(evidence.rule["floor_against"])
    found = []
    for orb, chance in zip(SLAM_ORBS, slam_chances(item, price_rules.FLAT_ATTACK)):
        if chance is None or not rates.get(orb) or gain <= 0:
            continue
        found.append((orb, chance, chance * gain, rates[orb] / rates["Divine Orb"]))
    return tuple(found)


def slam_text(item, upgrade, language, rates=None):
    """How likely an Exalted Orb adds what the upgrade's evidence counts (a good flat attack modifier), by the
    crafting bench's weights, and with `rates` (currency name: value) whether a slam pays on average; "" where the
    upgrade has no such evidence or the bench knows no chance."""
    evidence = getattr(upgrade, "evidence", None)
    if evidence is None or evidence.kind != "flat":
        return ""
    plain = slam_chances(item, price_rules.FLAT_ATTACK)
    sided = slam_chances(item, price_rules.FLAT_ATTACK, upgrade.side.casefold())
    if not plain or plain[0] is None:
        return ""

    def share(value):
        if value is None:
            return "–"
        text = f"{value * 100:.0f}" if value >= .095 else f"{value * 100:.1f}".replace(".", "," if language != "en"
                                                                                       else ".")
        return text.removesuffix(",0").removesuffix(".0")

    greater, perfect = (share(value) for value in plain[1:3])
    omen = "/".join(share(value) for value in sided) if sided else ""
    if language == "en":
        text = (f"An Exalted Orb adds a good flat attack modifier with {share(plain[0])}%, a Greater one {greater}%, "
                f"a Perfect one {perfect}%")
        return (text + (f" (with an omen for {upgrade.side.lower()}es only {omen}%)" if omen else "")
                + " by the weights of the game data."
                + _worth_text(slam_worth(item, upgrade, rates), language, _per_divine(rates)))
    side = "Präfixe" if upgrade.side == "Prefix" else "Suffixe"
    # German names in German, the game's English ones in Hybrid; written so that no name needs an ending.
    orb, better, best = (currency_name(name, language) for name in
                         ("Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb"))
    text = (f"Chance auf einen guten Flat-Angriffsmod: {orb} {share(plain[0])} %, {better} {greater} %, "
            f"{best} {perfect} %")
    return (text + (f" (mit Omen nur für {side}: {omen} %)" if omen else "") + ", nach den Gewichten der Spieldaten."
            + _worth_text(slam_worth(item, upgrade, rates), language, _per_divine(rates)))


def currency_name(name, language):
    """The game's name of a currency: the German client's in German (Erhabene Sphäre, Erhaltenes Schlüsselbein), the
    English one in Hybrid and English (Regelwerk §3, 19.12.2026)."""
    if language != "de":
        return name
    from poe2_lexicon_explain import currency_names
    return (currency_names().get(name.casefold()) or {}).get("de") or name


def _per_divine(rates):
    """(Exalted Orbs, Chaos Orbs) per Divine Orb by today's `rates`, (None, None) without the Exalted rate: the
    costs come from today's prices, so the sentence writes all its Exalted and Chaos at today's rates (review,
    19.12.2026); without the Chaos rate the Chaos Orbs stay out."""
    if not rates or not rates.get("Divine Orb") or not rates.get("Exalted Orb"):
        return None, None
    chaos = rates["Divine Orb"] / rates["Chaos Orb"] if rates.get("Chaos Orb") else None
    return rates["Divine Orb"] / rates["Exalted Orb"], chaos


def _worth_text(worths, language, per_divine=(None, None)):
    """The slam's expected value per grade in one sentence, "" without prices."""
    if not worths:
        return ""
    names = {orb: currency_name(orb, language).split()[0]
             for orb in ("Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb")}
    english = language == "en"

    def short(value):
        return price_rules.price_short(value, language, *per_divine)

    parts = [(f"{names[orb]} {short(value)} for {short(cost)}" if english else f"{names[orb]} {short(value)} für "
              f"{short(cost)}") for orb, _, value, cost in worths]
    paying = [names[orb] for orb, _, value, cost in worths if value > cost]
    if english:
        verdict = f"Pays: {', '.join(paying)}." if paying else "None pays."
        return f" On average per slam (cheapest listings of the night): {', '.join(parts)}. {verdict}"
    verdict = f"Lohnt sich: {', '.join(paying)}." if paying else "Keiner lohnt sich."
    return f" Im Mittel je Slam (billigste Angebote der Nacht): {', '.join(parts)}. {verdict}"


# Abyss bones by grade: Gnawed ones only up to item level 64, Ancient ones reveal modifiers of level 40 or more
# (poe2_crafting_engine._bone_plan).
BONE_GRADES = (("Gnawed", 0), ("Preserved", 0), ("Ancient", 40))
BONE_PARTS = ("Collarbone", "Jawbone", "Rib")


def _offers_hit(pool, db, good):
    """The chance that the Well of Souls' three offers from `pool` hold at least one row `good` accepts: it draws by
    weight and leaves out the group of each offer (poe2_crafting_engine._generate_reveal), worked out exactly."""
    groups = {}
    for row in pool:
        key = (db.family(row["group"]) or {}).get("group", row["group"])
        weight = row["tier"].get("weight") or 0
        whole, hit = groups.get(key, (0, 0))
        groups[key] = (whole + weight, hit + (weight if good(row) else 0))
    rows = [(whole, whole - hit) for whole, hit in groups.values() if whole > 0]
    total, misses = sum(whole for whole, _ in rows), sum(miss for _, miss in rows)
    if not total:
        return None
    if misses in (0, total):
        return 1.0 if not misses else 0.0
    none = 0.0
    for index, (first, first_miss) in enumerate(rows):
        if not first_miss:
            continue
        rest = total - first
        if rest <= 0:
            none += first_miss / total
            continue
        second = 0.0
        for other, (whole, miss) in enumerate(rows):
            if other == index or not miss:
                continue
            left = rest - whole
            second += miss / rest * ((misses - first_miss - miss) / left if left > 0 else 1.0)
        none += first_miss / total * second
    return min(1.0, max(0.0, 1 - none))


def desecrate_chances(item, stats, side=""):
    """((bone, chance) ...) for each Abyss bone that desecrates the rare item: the chance that the Well of Souls
    offers at least one of `stats` (trade stat ids) at tier GOOD_TIER or better among its three, by the weights of the
    crafting bench (game data). Without `side` the bone picks one of the open sides at random; "prefix" or "suffix"
    as an omen of Sinistral or Dextral Necromancy limits it. () where no bone applies."""
    if not item or not item.item_level or item.rarity != "rare":
        return ()
    db = engine.bench()
    base = db.bases.get(item.base)
    if not base:
        return ()
    draft = _draft(item, db)
    part = next((part for part in BONE_PARTS if engine.bone_kind(base, f"Preserved {part}")), None)
    if part is None:
        return ()

    def good(row):
        tier = row["tier"]
        if tier["t"] > GOOD_TIER or len(tier["lines"]) != 1:
            return False
        line = engine.rolled(tier["lines"], [field["value"] for field in engine.roll_fields(tier)])[0]
        modifier = _market_modifier("explicit", line, item.category)
        return modifier is not None and modifier.id in stats

    found = []
    for grade, floor in BONE_GRADES:
        name = f"{grade} {part}"
        plan = engine._bone_plan(draft, db, base, name, {"addSide": side} if side else {})
        if plan is None or plan["removesExisting"] or item.item_level < plan["minLevel"]:
            continue
        chances = [_offers_hit(engine._reveal_pool(draft, db, open_side, floor, False), db, good)
                   for open_side in plan["sides"]]
        if chances and all(chance is not None for chance in chances):
            found.append((name, sum(chances) / len(chances)))
    return tuple(found)


def desecrate_text(item, upgrade, language, rates=None):
    """Like slam_text for Abyss bones: how likely the Well of Souls offers a good flat attack modifier among its
    three, and with `rates` (currency name: value) whether a bone pays on average; "" without such evidence."""
    evidence = getattr(upgrade, "evidence", None)
    if evidence is None or evidence.kind != "flat":
        return ""
    plain = desecrate_chances(item, price_rules.FLAT_ATTACK)
    sided = dict(desecrate_chances(item, price_rules.FLAT_ATTACK, upgrade.side.casefold()))
    if not plain:
        return ""
    english = language == "en"

    def share(value):
        text = f"{value * 100:.0f}" if value >= .095 else f"{value * 100:.1f}".replace(".", "." if english else ",")
        return text.removesuffix(",0").removesuffix(".0")

    def short(name):
        return currency_name(name, language).split()[0]

    parts = ", ".join(f"{currency_name(name, language)} {share(chance)} %" if not english else
                      f"{name} {share(chance)}%" for name, chance in plain)
    omen = "/".join(share(sided[name]) for name, _ in plain if name in sided)
    plain_differs = omen and any(abs(sided.get(name, chance) - chance) > .005 for name, chance in plain)
    gain = float(evidence.rule["floor"]) - float(evidence.rule["floor_against"])
    per_divine = _per_divine(rates)
    worths = [(short(name), chance * gain, rates[name] / rates["Divine Orb"]) for name, chance in plain
              if rates and rates.get("Divine Orb") and rates.get(name) and gain > 0]
    if english:
        side = "prefixes" if upgrade.side == "Prefix" else "suffixes"
        text = (f"Desecrating: among the Well of Souls' three offers a good flat attack modifier comes with {parts}"
                + (f" (with an omen for {side} only {omen}%)" if plain_differs else "") + " by the weights of the "
                "game data.")
        if worths:
            paying = [name for name, value, cost in worths if value > cost]
            text += (" On average per bone (cheapest listings of the night): " + ", ".join(
                f"{name} {price_rules.price_short(value, language, *per_divine)} for "
                f"{price_rules.price_short(cost, language, *per_divine)}"
                for name, value, cost in worths) + ". " + (f"Pays: {', '.join(paying)}." if paying else "None pays."))
        return text
    side = "Präfixe" if upgrade.side == "Prefix" else "Suffixe"
    # The game's words in German or, in Hybrid, in English (Desecrate, Well of Souls; 19.12.2026), written so that
    # no name needs an ending.
    verb, well = ("Entweihen", "Brunnen der Seelen") if language == "de" else ("Desecrate", "Well of Souls")
    text = (f"{verb}: Der {well} bietet drei Mods an. Chance, dass ein guter Flat-Angriffsmod dabei ist: {parts}"
            + (f" (mit Omen nur für {side}: {omen} %)" if plain_differs else "") + ", nach den Gewichten der "
            "Spieldaten.")
    if worths:
        paying = [name for name, value, cost in worths if value > cost]
        text += (" Im Mittel je Knochen (billigste Angebote der Nacht): " + ", ".join(
            f"{name} {price_rules.price_short(value, language, *per_divine)} für "
            f"{price_rules.price_short(cost, language, *per_divine)}"
            for name, value, cost in worths) + ". " + (f"Lohnt sich: {', '.join(paying)}." if paying
                                                         else "Keiner lohnt sich."))
    return text


def _trial(item, raw, side, free, number, lines, german, ranges, before, at=None):
    """The Upgrade of the item with the rolled modifier `lines` (English; `german` the same in German) at tier
    `number`, at the end of its modifiers or at line `at`; None when its text has no place for them."""
    defences = {key: value for key in DEFENCE_LABELS
                if len(lines) == 1 and (value := defence_after(item, key, lines[0])) is not None}
    shown = german if re.search(r"^Seltenheit:", raw, re.M | re.I) else lines
    changed = with_modifier(raw, "\n".join(shown), side, number, defences, at)
    after = _parsed(changed)
    if after is None or len(after.market_modifiers or ()) <= len(item.market_modifiers or ()):
        return None
    totals = _totals(after)
    changes = tuple((key, before[key], totals[key]) for key in TOTAL_NAMES
                    if key in before and key in totals and totals[key] > before[key])
    gain = float(sum((new - old) / old for _, old, new in changes if old))
    span = " / ".join(f"{low}–{high}" for low, high in engine.RANGE.findall(" ".join(ranges)))
    return Upgrade(side, free, number, " / ".join(lines), " / ".join(german), span, changed, changes, gain)


# ---- the Well of Souls (rule 8)

@dataclass(frozen=True)
class WellPick:
    """One of the well's offers as the Verdict sees it: the item as if it had it (`upgrade`, an Upgrade; None when
    the item text has no place for it), how much buyers of the class look for it (0-3) and, once searched, the
    listings' `estimate` (an Assessment)."""
    offer: object
    upgrade: object
    interest: int
    estimate: object = None


def without_veiled(raw, side):
    """The item text without the placeholder of its hidden `side` ("prefix" or "suffix") and the header above it."""
    return _without_veiled(raw, side)[0]


def _without_veiled(raw, side):
    """(text, line where the placeholder stood; None without one)."""
    lines = raw.replace("\r\n", "\n").split("\n")
    index = next((index for index, line in enumerate(lines) if veiled_side(line.strip()) == side), None)
    if index is None:
        return raw, None
    start = index - 1 if index and lines[index - 1].strip().startswith("{") else index
    del lines[start:index + 1]
    return "\n".join(lines), start


def well_picks(item, raw, offers):
    """A WellPick for each offer, in their order: the item with the offer rolled to the middle of its tier in place
    of the placeholder."""
    if not item or not raw or not offers:
        return ()
    db = engine.bench()
    profile = (db.bases.get(item.base) or {}).get("profile")
    german_tiers = _german_lines(profile) if profile else {}
    picks = []
    for offer in offers:
        plain, place = _without_veiled(raw, offer.side)
        # The placeholder was the only explicit modifier: the offer takes its place.
        at = place if place is not None and _explicit_section(plain.split("\n")) is None else None
        bare = _parsed(plain) or item
        values = [field["value"] for field in engine.roll_fields({"lines": list(offer.english)})]
        lines = tuple(" ".join(line.split()) for line in engine.rolled(list(offer.english), values))
        german = german_tiers.get(offer.tier_id)
        german = (tuple(re.sub(r"(\d)\.(\d)", r"\1,\2", " ".join(line.split()))
                        for line in engine.rolled(list(german), values)) if german and len(german) == len(lines)
                  else lines)
        upgrade = _trial(bare, plain, offer.side.capitalize(), 1, offer.tier, lines, german, offer.english,
                         _totals(bare), at) if lines else None
        weight = max((interest(item.category, trade_stat_name(row.id) or line) for line in lines
                      if (row := _market_modifier("explicit", line, item.category)) is not None), default=1)
        picks.append(WellPick(offer, upgrade, weight))
    return tuple(picks)


def _worth(estimate, rates):
    """The estimate's quick-sale price in one unit for all offers: rates name each currency's value."""
    if estimate is None:
        return None
    rate = (rates or {}).get(estimate.summary.currency)
    return estimate.low * rate if rate else estimate.low


def well_best(picks, rates=None):
    """Index of the pick worth most, None without picks. Once searched, the listings decide (in one unit by
    `rates`, the offers without listings last); before, buyers' interest, the raised totals, then the tier."""
    if not picks:
        return None
    worths = [_worth(pick.estimate, rates) for pick in picks]
    currencies = {pick.estimate.summary.currency for pick in picks if pick.estimate is not None}
    if any(worth is not None for worth in worths) and (rates or len(currencies) == 1):
        return max(range(len(picks)), key=lambda index: (worths[index] is not None, worths[index] or 0,
                                                         picks[index].interest, -picks[index].offer.tier))
    return max(range(len(picks)), key=lambda index: (
        picks[index].interest, picks[index].upgrade.gain if picks[index].upgrade else 0, -picks[index].offer.tier,
        -index))
