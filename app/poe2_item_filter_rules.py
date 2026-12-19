"""The player's own layer over a FilterBlade filter: rules, colours, and the filter file the game loads.

FilterBlade's easy mode stops where Fabi's wishes start (19.12.2026): "show only tier 4 and 5" also shows weapons and
armour/evasion gear he never picks up, and "only relevant for my build" hides weapons the market would still pay for.
The Runbook keeps what he decides as a small list of rules (`Rule`), stored apart from the filter. Each time
FilterBlade exports anew, or the online filter syncs, the same rules go over the new export again (`build_filter`):

- they stand together as one section right before FilterBlade's own "[[0600]] Normal, Magic, Rare Hiding Rules", the
  place FilterBlade gives its optional hiders. Gold, exotic bases, exceptional items (quality, sockets), identified
  recombinator mods and the rare decorators come before and stay visible; everything else comes after;
- they only ever name Normal, Magic and Rare items (or one base), never uniques;
- a colour set (`PALETTES`) recolours FilterBlade's styles by how strongly each one stands out, so the order of
  importance stays FilterBlade's while the colours are the Runbook's.

The result is written as a filter of its own next to the game's filters, "<source> (Runbook).filter"; the source is
never touched, and the file written before is kept as a backup.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
import colorsys
import json
import os
from pathlib import Path
import glob
import re
import shutil
import threading

from poe2_item_filter import (RUNBOOK_MARK, FilterDocument, base_info, bases_of_class, class_name, parse_color,
                              read_filter)

ANCHOR_SECTION = "0600"
SECTION_NUMBER = "0590"
SECTION_TITLE = "Buildschmiede Runbook - eigene Regeln"
OUTPUT_SUFFIX = " (Runbook)"
LAYER_FILE = "poe2_item_filter.json"
BACKUPS = 5

# Item classes by group, in English filter names; "armour" are the classes with armour, evasion or energy shield.
ARMOUR_CLASSES = ("Body Armours", "Helmets", "Gloves", "Boots", "Bucklers", "Targes", "Crest Shields",
                  "Tower Shields", "Foci")
WEAPON_CLASSES = ("Bows", "Crossbows", "Daggers", "Claws", "Flails", "One Hand Axes", "One Hand Maces",
                  "One Hand Swords", "Quarterstaves", "Sceptres", "Spears", "Staves", "Talismans", "Traps",
                  "Two Hand Axes", "Two Hand Maces", "Two Hand Swords", "Wands", "Quivers")
JEWELLERY_CLASSES = ("Amulets", "Rings", "Belts")
GEAR_RARITIES = ("Normal", "Magic", "Rare")
DEFENCES = ("ar", "ev", "es", "ar_ev", "ar_es", "ev_es", "ar_ev_es")
DEFENCE_CONDITIONS = {"ar": "BaseArmour", "ev": "BaseEvasion", "es": "BaseEnergyShield"}


TUPLE_FIELDS = ("classes", "bases", "keep_bases", "drop_bases", "exceptions", "rarities")


@dataclass
class Rule:
    """One decision of the player. kind "hide" takes items out of the filter, "show" brings hidden ones back,
    "style" gives items the look of another step of their kind (Fabi, 19.12.2026: "eine Stufe auffälliger", "ab 20
    Stück wie Divine"): colours, size, sound, beam and minimap icon of a FilterBlade block."""
    id: str
    kind: str = "hide"
    classes: tuple[str, ...] = ()
    bases: tuple[str, ...] = ()
    keep_bases: tuple[str, ...] = ()  # FilterBlade's top bases a class rule leaves (they follow each export)
    drop_bases: tuple[str, ...] = ()  # top bases the player hid anyway (pressed on one of them)
    exceptions: tuple[str, ...] = ()  # bases the player keeps by name: "all two-hand maces out, but this one"
    rarities: tuple[str, ...] = GEAR_RARITIES
    defence: str = ""
    max_tier: int | None = None  # only up to this Unidentified Item Tier
    min_tier: int | None = None  # only from this Unidentified Item Tier
    min_item_level: int | None = None
    min_stack: int | None = None  # only stacks of at least this size
    endgame: bool = True  # AreaLevel >= 65
    style: str = ""  # show and style: the FilterBlade style whose look it borrows
    look: str = ""  # style: "type->path|tier" of the FilterBlade block whose look it takes
    like: str = ""  # style: the look of the block that shows this item (English name), "Divine Orb"
    shift: int = 0  # style: every step of a kind stepped by stack size moves this many steps (+1: more prominent)
    label: str = ""
    created: str = ""
    enabled: bool = True

    @classmethod
    def load(cls, data):
        known = {name: data[name] for name in cls.__dataclass_fields__ if name in data}
        for name in TUPLE_FIELDS:
            if name in known:
                known[name] = tuple(known[name])
        return cls(**known)

    def dump(self):
        data = asdict(self)
        for name in TUPLE_FIELDS:
            data[name] = list(data[name])
        return data

    def scope(self):
        """What the rule is about, without what it does: a new rule of the same scope replaces the old one."""
        return (self.classes, self.bases, self.exceptions, self.rarities, self.defence, self.max_tier, self.min_tier,
                self.min_item_level, self.min_stack, self.endgame)


@dataclass
class Layer:
    """Everything the Runbook adds to a filter, kept between sessions (userdata/poe2_item_filter.json)."""
    source: str = ""  # FilterSource.key of the filter the rules go over
    source_path: str = ""
    palette: str = ""
    rules: list[Rule] = field(default_factory=list)
    written: str = ""  # path of the last filter written
    source_stamp: str = ""  # lastUpdate / mtime of the source when it was last written
    game_folder: str = ""
    area_level: int = 80

    @classmethod
    def load(cls, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        layer = cls(**{name: data[name] for name in ("source", "source_path", "palette", "written", "source_stamp",
                                                      "game_folder", "area_level") if name in data})
        layer.rules = [Rule.load(rule) for rule in data.get("rules", ()) if isinstance(rule, dict) and rule.get("id")]
        return layer

    def save(self, path):
        data = {"source": self.source, "source_path": self.source_path, "palette": self.palette,
                "written": self.written, "source_stamp": self.source_stamp, "game_folder": self.game_folder,
                "area_level": self.area_level, "rules": [rule.dump() for rule in self.rules]}
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        temporary.replace(path)

    def next_id(self):
        numbers = [int(rule.id[1:]) for rule in self.rules if re.fullmatch(r"r\d+", rule.id)]
        return f"r{max(numbers, default=0) + 1}"

    def add(self, rule):
        if not rule.id:
            rule.id = self.next_id()
        if not rule.created:
            rule.created = datetime.now().isoformat(timespec="seconds")
        self.rules.append(rule)
        return rule


# ---------------------------------------------------------------------------------------------- rules -> text


def _quoted(values):
    """Filter values in quotes. A few quest bases carry quotes in their name ("The Kiss Goodnight"); the filter
    cannot escape them, so those go without and match as part of a name."""
    return " ".join(f'"{value.replace(chr(34), "")}"' for value in values)


def rule_bases(rule):
    """The BaseType list of a rule: its own bases, or every base of its classes except those it keeps; None when
    the rule keeps every base it names, so it has nothing left to do (an empty list would mean "every base")."""
    kept = set(rule.keep_bases) | set(rule.exceptions)
    if rule.bases:
        found = tuple(base for base in rule.bases if base not in kept)
        return found or None
    if not kept:
        return ()
    found = []
    for klass in rule.classes:
        found += [base for base in bases_of_class(klass) if base not in kept]
    return tuple(sorted(set(found))) or None


def with_current_top(rule, document):
    """A class rule that keeps FilterBlade's top bases keeps those of the export at hand: when a new export ranks
    other bases at the top, they stay, too."""
    if not rule.keep_bases or rule.bases or not rule.classes or document is None:
        return rule
    top = tuple(sorted({base for klass in rule.classes for base in top_bases(document, klass)}
                       - set(rule.drop_bases)))
    return replace(rule, keep_bases=top) if top else rule


def rule_lines(rule, style_actions=None):
    """The filter block of a rule, as lines without line endings."""
    tag = f"$type->runbook->{rule.kind} $tier->{rule.id}"
    look = f" !{rule.style}" if rule.kind != "hide" and rule.style else " !runbook"
    lines = [f"{'Hide' if rule.kind == 'hide' else 'Show'} # {tag}{look}"]
    if rule.label:
        lines[0] += f" | {rule.label}"
    if rule.label:
        lines[0] = lines[0].replace("\r", " ").replace("\n", " ")
    if rule.rarities and set(rule.rarities) != set(("Normal", "Magic", "Rare", "Unique")):
        lines.append("\tRarity " + " ".join(rule.rarities))
    # "==" with a name the game does not know stops the whole filter from loading (NeverSink issue #121): exact
    # matches only for names of the client's tables, anything else as the plain (substring) match.
    if rule.classes:
        exact = all(klass in known_classes() for klass in rule.classes)
        lines.append(f"\tClass {'== ' if exact else ''}" + _quoted(rule.classes))
    bases = rule_bases(rule) or ()
    if bases:
        exact = all(base_info(base) and '"' not in base for base in bases)
        kept_names = rule.keep_bases + rule.exceptions
        if exact and kept_names and not rule.bases:
            # The long list of a class without its top bases comes from the Runbook's base tables, not from the
            # game at hand: a name a later patch dropped would stop the whole filter after "==". As parts of names
            # they cannot, unless one is part of a kept base's name.
            exact = any(base in kept for base in bases for kept in kept_names)
        lines.append(f"\tBaseType {'== ' if exact else ''}" + _quoted(bases))
    if rule.defence:
        parts = rule.defence.split("_")
        for key, keyword in DEFENCE_CONDITIONS.items():
            lines.append(f"\t{keyword} {'> 0' if key in parts else '0'}")
    if rule.min_tier and rule.min_tier == rule.max_tier:
        lines.append(f"\tUnidentifiedItemTier == {rule.min_tier}")
    else:
        if rule.max_tier:
            lines.append(f"\tUnidentifiedItemTier <= {rule.max_tier}")
        if rule.min_tier:
            lines.append(f"\tUnidentifiedItemTier >= {rule.min_tier}")
    if rule.min_stack:
        lines.append(f"\tStackSize >= {rule.min_stack}")
    if rule.min_item_level:
        lines.append(f"\tItemLevel >= {rule.min_item_level}")
    if rule.endgame:
        lines.append("\tAreaLevel >= 65")
    if rule.kind == "hide":
        lines.append("\tDisableDropSound True")
    else:
        for action in style_actions or ("SetFontSize 40", "SetTextColor 240 237 231 255",
                                        "SetBorderColor 185 164 130 255", "SetBackgroundColor 26 29 34 240"):
            lines.append("\t" + action)
    return lines


def known_classes():
    from poe2_item_filter import base_data

    return {english for english, _ in base_data()[0]["classes"].values()}


def rule_valid(rule):
    """A rule names at least a class or a base (a rule without either would hide every gear item), and keeps not
    every base it names."""
    return bool(rule.classes or rule.bases) and rule_bases(rule) is not None


def _action_lines(document, block, edits=None):
    """A block's actions as lines, in the colours of the chosen set (edits) where it recolours them."""
    edits = edits or {}
    return [edits.get(action.line, document.lines[action.line]).strip() for action in block.actions
            if action.keyword != "Continue"]


def _style_actions(document, style, edits=None):
    """The look of a FilterBlade style (size, colours, sound, beam, icon), as action lines, from its first block."""
    if not style or document is None:
        return None
    for block in document.blocks:
        if block.enabled and block.style == style and not block.continues and block.kind == "Show" \
                and not block.runbook:
            return _action_lines(document, block, edits)
    return None


def look_block(document, rule):
    """The FilterBlade block whose look a style rule takes: the one that shows the item it is "like", the block of
    its type and tier, or the first of its style. A new export that renamed a tier still finds the style."""
    if document is None:
        return None
    if rule.like:
        block = like_block(document, rule.like)
        if block is not None:
            return block
    if rule.look:
        type_path, _, tier = rule.look.partition("|")
        for block in document.blocks:
            if block.enabled and not block.runbook and not block.continues and block.kind == "Show" \
                    and block.type_path == type_path and block.tier == tier:
                return block
    for block in document.blocks:
        if block.enabled and block.style == rule.style and rule.style and not block.continues \
                and block.kind == "Show" and not block.runbook:
            return block
    return None


def like_block(document, name):
    """The block that shows one stack of a currency (or one item of a base), as FilterBlade has it: "Divine Orb"."""
    from poe2_item_filter import ItemFacts, evaluate

    info = base_info(name)
    klass = class_name(info[1]) if info else "Stackable Currency"
    rarity = "Currency" if "Currency" in klass or "Gem" in klass else "Normal"
    item = ItemFacts(item_class=klass, base=name, rarity=rarity, resolved=bool(info))
    verdict = evaluate(document, item, 80)
    block = verdict.block
    # Only a block that names it: a catch-all at the end of a filter is no look of its own.
    if block is None or block.runbook or block.kind == "Hide" or name not in block.names("BaseType"):
        return None
    return block


def look_actions(document, rule, edits=None):
    """The action lines of a show or style rule: the look it borrows, or None for the Runbook's own."""
    if rule.kind == "style":
        block = look_block(document, rule)
        return _action_lines(document, block, edits) if block is not None else None
    if rule.kind == "show":
        return _style_actions(document, rule.style, edits)
    return None


# ---------------------------------------------------------------------------------------------- colour sets


@dataclass(frozen=True)
class Palette:
    key: str
    names: tuple[str, str, str]  # de, hybrid, en
    hues: dict  # family -> accent colour "#rrggbb"
    ground: str = "#1a1d22"  # label background of the quieter steps
    dark: str = "#111214"  # text on a light background
    light: str = "#f0ede7"
    readable: float = 5.0  # least contrast of text and label (WCAG ratio)


# Families as FilterBlade names its styles ("currency_a", "uniques_b", "exotics_btier" ...).
FAMILIES = ("currency", "uniques", "gear", "exotics", "maps", "fragments", "gems", "xeno", "apex", "gold", "utility",
            "other")
FAMILY_NAMES = {
    "currency": ("Währung", "Currency", "Currency"), "uniques": ("Uniques", "Uniques", "Uniques"),
    "gear": ("Ausrüstung", "Gear", "Gear"), "exotics": ("Besondere Items", "Exotics", "Exotics"),
    "maps": ("Wegsteine", "Waystones", "Waystones"), "fragments": ("Fragmente", "Fragments", "Fragments"),
    "gems": ("Gemmen", "Gems", "Gems"), "xeno": ("Liga-Items", "League Items", "League items"),
    "apex": ("Spitze", "Top Tier", "Top tier"), "gold": ("Gold", "Gold", "Gold"),
    "utility": ("Sonstiges", "Utility", "Utility"), "other": ("Sonstiges", "Other", "Other"),
}
PALETTES = {
    "": Palette("", ("FilterBlade (unverändert)", "FilterBlade (unverändert)", "FilterBlade (unchanged)"), {}),
    # Colour direction B of the Runbook (Fabi, 18.12.2026): grey ground, the website's sand for what matters most,
    # calm blue for gear, no yellow surfaces.
    "runbook": Palette("runbook", ("Runbook (Richtung B)", "Runbook (Richtung B)", "Runbook (direction B)"), {
        "apex": "#b9a482", "currency": "#d4bf94", "gold": "#c9b48f", "uniques": "#e0875a", "gear": "#6da9ff",
        "exotics": "#4f8fdc", "maps": "#a0c3ff", "fragments": "#c4a9f5", "gems": "#56dc88", "xeno": "#d88ac4",
        "utility": "#d9dce0", "other": "#d9dce0"}),
    "cobalt": Palette("cobalt", ("Kobalt", "Cobalt", "Cobalt"), {
        "apex": "#90e0ff", "currency": "#f4fcff", "gold": "#cfe9ff", "uniques": "#ffb27a", "gear": "#5fb8ff",
        "exotics": "#2fd5ff", "maps": "#9fd0ff", "fragments": "#b4a8ff", "gems": "#7be0b8", "xeno": "#ff9fd6",
        "utility": "#c8d6e4", "other": "#c8d6e4"}, ground="#14263c", dark="#0e1928", light="#e7f1fb"),
    "vaal": Palette("vaal", ("Vaal", "Vaal", "Vaal"), {
        "apex": "#efbf7b", "currency": "#f2e1cb", "gold": "#e8c48a", "uniques": "#ff7a4d", "gear": "#d9a066",
        "exotics": "#ff5c5c", "maps": "#e6b8a2", "fragments": "#d78fb4", "gems": "#9fd18b", "xeno": "#c792ea",
        "utility": "#cbb8a6", "other": "#cbb8a6"}, ground="#25141b", dark="#190f14", light="#f2e1cb"),
    "contrast": Palette("contrast", ("Klar (hoher Kontrast)", "Klar (High Contrast)", "Clear (high contrast)"), {
        "apex": "#ffffff", "currency": "#ffe14d", "gold": "#ffd24d", "uniques": "#ff8c1a", "gear": "#33ccff",
        "exotics": "#00ffcc", "maps": "#e6e6e6", "fragments": "#cc99ff", "gems": "#33ff66", "xeno": "#ff66cc",
        "utility": "#bfbfbf", "other": "#bfbfbf"}, ground="#000000", dark="#000000", light="#ffffff", readable=7.0),
}


def style_family(style):
    head = style.split("_", 1)[0]
    if head in ("typebased",) and "gem" in style:
        return "gems"
    if head in ("itemproperty", "typebased"):
        return "utility"
    return head if head in FAMILIES else "other"


def _luminance(color):
    r, g, b = (value / 255 for value in color[:3])
    return .2126 * r + .7152 * g + .0722 * b


def style_strength(colors, size=None):
    """How strongly a style stands out, 0 (top: a light background) to 4 (quiet), from its colours alone."""
    background = colors.get("SetBackgroundColor")
    border = colors.get("SetBorderColor")
    text = colors.get("SetTextColor")
    if background and background[3] > 120 and _luminance(background) > .45:
        return 0
    if background and border and background[3] > 200 and max(background[:3]) - min(background[:3]) > 40:
        return 1
    if border and border[3] > 100:
        return 2
    if text and (_luminance(text) > .35 or (size or 0) >= 38):
        return 3
    return 4


def _rgb(hexcolor):
    hexcolor = hexcolor.lstrip("#")
    return tuple(int(hexcolor[index:index + 2], 16) for index in (0, 2, 4))


def _mix(first, second, share):
    return tuple(round(a + (b - a) * share) for a, b in zip(first, second))


def _lighter(color, amount):
    h, l, s = colorsys.rgb_to_hls(*(value / 255 for value in color))
    return tuple(round(value * 255) for value in colorsys.hls_to_rgb(h, min(1, l + amount), s))


def _contrast(first, second):
    """WCAG contrast ratio of two RGB colours (1 to 21)."""
    def luminance(color):
        def channel(value):
            value /= 255
            return value / 12.92 if value <= .03928 else ((value + .055) / 1.055) ** 2.4
        red, green, blue = (channel(value) for value in color[:3])
        return .2126 * red + .7152 * green + .0722 * blue
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + .05) / (low + .05)


SCENE = (24, 24, 24)  # what a label's alpha lets through: the dark ground of most areas


def _readable(text, background, alpha, palette):
    """(text, background) that read well: the text moves toward the set's light or dark first; a label of middle
    brightness, where neither reads, moves toward the set's ground or light as well."""
    def seen(color):
        return tuple(round(c * alpha / 255 + s * (1 - alpha / 255)) for c, s in zip(color, SCENE))

    if _contrast(text, seen(background)) >= palette.readable:
        return text, background
    light, dark = _rgb(palette.light), _rgb(palette.dark)
    target = light if _contrast(light, seen(background)) >= _contrast(dark, seen(background)) else dark
    for step in range(1, 11):
        moved = _mix(text, target, step / 10)
        if _contrast(moved, seen(background)) >= palette.readable:
            return moved, background
    away = _rgb(palette.ground) if target == light else light
    for step in range(1, 11):
        moved = _mix(background, away, step / 10)
        if _contrast(target, seen(moved)) >= palette.readable:
            return target, moved
    return target, away


def palette_colors(palette, family, strength, original):
    """New (text, border, background) RGBA of a style; alpha stays as FilterBlade set it."""
    accent = _rgb(palette.hues.get(family) or palette.hues.get("other", "#d9dce0"))
    ground, dark, light = _rgb(palette.ground), _rgb(palette.dark), _rgb(palette.light)
    if strength == 0:
        text, border, background = dark, light, accent
    elif strength == 1:
        text, border, background = _lighter(accent, .18), accent, _mix(ground, accent, .38)
    elif strength == 2:
        text, border, background = accent, accent, ground
    elif strength == 3:
        text, border, background = _lighter(accent, .08), _mix(ground, accent, .5), ground
    else:
        text, border, background = _mix(light, ground, .35), _mix(ground, light, .2), ground
    old_background = original.get("SetBackgroundColor")
    if old_background is not None:
        text, background = _readable(text, background, old_background[3] if len(old_background) > 3 else 255,
                                     palette)
    else:
        text, _ = _readable(text, (0, 0, 0), 240, palette)  # the game's own label: dark, nearly opaque
    found = {}
    for keyword, color in (("SetTextColor", text), ("SetBorderColor", border), ("SetBackgroundColor", background)):
        old = original.get(keyword)
        if old is not None:
            found[keyword] = (*color, old[3] if len(old) > 3 else 255)
    return found


def style_overview(document):
    """[(style, family, strength, colors, size, block count)] of the enabled styles, in filter order."""
    rows = []
    for style, blocks in document.styles().items():
        first = next((block for block in blocks if not block.continues), None)
        if first is None:
            continue  # only decorators (Continue): corruption, item level 82, salvage ... keep FilterBlade's look
        colors = first.colors()
        size_action = first.action("SetFontSize")
        size = int(size_action.values[0]) if size_action and size_action.values[0].isdigit() else None
        rows.append((style, style_family(style), style_strength(colors, size), colors, size, len(blocks)))
    return rows


def palette_edits(document, palette_key):
    """{line index: new line} that recolour every styled block in the chosen set; {} for FilterBlade's own."""
    palette = PALETTES.get(palette_key)
    if palette is None or not palette.hues:
        return {}
    looks = {style: (family, strength) for style, family, strength, *_ in style_overview(document)}
    edits = {}
    for block in document.blocks:
        # Decorators (Continue) mark something on the way: a red frame for corrupted, magic blue back on endgame
        # gear. Their colours carry meaning, so a set leaves them as FilterBlade made them.
        if not block.enabled or block.style not in looks or block.runbook or block.continues:
            continue
        family, strength = looks[block.style]
        colors = block.colors()
        if not colors:
            continue
        new = palette_colors(palette, family, strength, colors)
        for action in block.actions:
            if action.keyword in new:
                line = document.lines[action.line]
                indent = line[:len(line) - len(line.lstrip())]
                values = new[action.keyword][:max(3, len(action.values))]  # no alpha where FilterBlade wrote none
                edits[action.line] = f"{indent}{action.keyword} {' '.join(str(value) for value in values)}"
    return edits


# ---------------------------------------------------------------------------------------------- the written filter


def _insert_at(document):
    """Line index before which the Runbook's section goes: the heading block of [[0600]] (or of the first section
    after the Runbook's number, when an export has no [[0600]]), else the first rule."""
    line = document.section_line(ANCHOR_SECTION)
    if line is None:
        later = [start for number, _, start in document.sections if number > SECTION_NUMBER]
        line = min(later) if later else None
    if line is not None:
        while line > 0 and document.lines[line - 1].startswith("#="):
            line -= 1
        return line
    first = next((block.start for block in document.blocks), len(document.lines))
    return first


def insert_place(document):
    """Where the rules stand when the export has no [[0600]]: "" when it has (all as planned), else the number of
    the section they go before, or "top" when the filter has no FilterBlade sections at all. Then earlier sections
    may be reached by the rules, so the pop-up says so."""
    if document is None or document.section_line(ANCHOR_SECTION) is not None:
        return ""
    later = sorted(number for number, _, _ in document.sections if number > SECTION_NUMBER)
    return later[0] if later else "top"


def _rule_number(rule):
    return int(rule.id[1:]) if re.fullmatch(r"r\d+", rule.id) else 0


def rule_order(rules):
    """The order the game reads the rules in, the first that fits decides: rules for single bases before rules for
    whole classes (an exception stays one: "all daggers out, but this base"); rules for large stacks before the rest
    ("from 20 like Divine" before "one step up"), the largest first; then the newest first (the player's last word
    counts). The ids keep it when a rule comes back by undo."""
    return sorted(rules, key=lambda rule: (0 if rule.bases else 1, -(rule.min_stack or 0), -_rule_number(rule)))


def section_lines(layer, document, edits=None):
    rules = rule_order(rule for rule in layer.rules if rule.enabled and rule_valid(rule))
    bar = "#" + "=" * 111
    lines = [bar, f"# [[{SECTION_NUMBER}]] {SECTION_TITLE}", bar,
             "# Diese Regeln stammen aus dem Buildschmiede Runbook. Es setzt sie bei jedem neuen FilterBlade-Export",
             "# hier wieder ein. Änderungen bitte im Runbook machen, nicht in dieser Datei.", ""]
    for rule in rules:
        rule = with_current_top(rule, document)
        if rule_bases(rule) is None:
            continue
        if rule.kind == "style" and rule.shift:
            for block_lines in shift_blocks(document, rule, edits):
                lines += block_lines + [""]
            continue
        if rule.kind == "style" and look_block(document, rule) is None:
            continue  # the look it takes is gone from this export: the item keeps FilterBlade's own
        lines += rule_lines(rule, look_actions(document, rule, edits)) + [""]
    return lines


def kind_blocks(document, rule):
    """FilterBlade's blocks of the kind a shift rule moves (rule.look names it), that can show its bases: the
    steps of Breach and Simulacrum Splinter by stack size, most prominent first, as the filter lists them."""
    type_path = rule.look.partition("|")[0]
    found = []
    for block in document.blocks if document is not None else ():
        if not block.enabled or block.runbook or block.continues or block.kind == "Hide" \
                or block.type_path != type_path:
            continue
        names = block.names("BaseType")
        if names and not any(base in names for base in rule.bases):
            continue
        found.append(block)
    return found


def shift_blocks(document, rule, edits=None):
    """The blocks of a shift rule: each step of the kind again, for the rule's bases only, with the look the given
    number of steps up (or down, the bottom hides). "Simulacrum Splinter one step up": 3 look like 4, 20 like a
    Divine Orb, Breach Splinter stays (Fabi, 19.12.2026)."""
    blocks = kind_blocks(document, rule)
    if not blocks:
        return []
    anchor = next((block for block in blocks if f"{block.type_path}|{block.tier}" == rule.look), blocks[0])
    steps = look_ladder(document, anchor)
    found = []
    for block in blocks:
        index = step_of(steps, block)
        if index is None:
            continue
        step = steps[max(0, min(len(steps) - 1, index + rule.shift))]
        moved = replace(rule, kind="hide" if step.block is None else "style", style=step.style, shift=0,
                        min_stack=_stack_from(block))
        actions = _action_lines(document, step.block, edits) if step.block is not None else None
        found.append(rule_lines(moved, actions))
    return found


def build_filter(document, layer, source_name=""):
    """The text of the Runbook's filter: the source with the layer's rules and colours."""
    edits = palette_edits(document, layer.palette)
    lines = [edits.get(index, line) for index, line in enumerate(document.lines)]
    at = _insert_at(document)
    stamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    head = [f"{RUNBOOK_MARK} {source_name or 'Filter'} mit {len([r for r in layer.rules if r.enabled])} eigenen "
            f"Regeln, Farben: {PALETTES.get(layer.palette, PALETTES['']).names[2]}, geschrieben {stamp}",
            "# Quelle: " + (layer.source_path or source_name), ""]
    body = lines[:at] + section_lines(layer, document, edits) + lines[at:]
    newline = document.newline
    return newline.join(head + body) + newline


def output_path(folder, source_name):
    """Where the Runbook writes its filter: next to the game's filters, never over a file it did not write."""
    folder = Path(folder)
    stem = re.sub(r'[<>:"/\\|?*]+', "", source_name).strip() or "Filter"
    for number in range(1, 20):
        suffix = OUTPUT_SUFFIX if number == 1 else f" (Runbook {number})"
        path = folder / f"{stem}{suffix}.filter"
        if not path.exists():
            return path
        try:
            with open(path, "rb") as stream:
                if RUNBOOK_MARK.encode() in stream.read(400):
                    return path
        except OSError:
            continue
    raise OSError("Kein freier Dateiname für den Runbook-Filter.")


def write_filter(path, text, backups_dir=None):
    """Write the filter (UTF-8), keeping the file written before in backups_dir; returns the path."""
    path = Path(path)
    if path.exists() and backups_dir is not None:
        backups = Path(backups_dir)
        backups.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, backups / f"{path.stem}.{stamp}.filter")
        old = sorted(backups.glob(f"{glob.escape(path.stem)}.*.filter"))
        for extra in old[:-BACKUPS]:
            extra.unlink(missing_ok=True)
    # Its own temporary name per writer: the start's sync and a pop-up must not write into one file.
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        temporary.write_bytes(text.encode("utf-8"))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def source_stamp(source):
    try:
        return f"{source.updated}|{source.path.stat().st_size}|{int(source.path.stat().st_mtime)}"
    except OSError:
        return source.updated


def apply_layer(layer, source, folder, backups_dir=None, document=None):
    """Read the source, lay the layer over it and write the Runbook filter; returns (path, document)."""
    document = document or read_filter(source.path)
    layer.source_path = str(source.path)  # the head of the written file names this source
    text = build_filter(document, layer, source.name)
    path = output_path(folder, source.name)
    write_filter(path, text, backups_dir)
    layer.written = str(path)
    layer.source = source.key
    layer.source_path = str(source.path)
    layer.source_stamp = source_stamp(source)
    return path, document


def pick_source(layer, sources):
    """The filter the rules go over: the one chosen before, else the active one (unless it is the Runbook's)."""
    if layer.source:
        for source in sources:
            if source.key == layer.source:
                return source
    for source in sources:
        if source.active and not source.runbook:
            return source
    active_runbook = next((source for source in sources if source.active and source.runbook), None)
    if active_runbook is not None and layer.source_path:
        for source in sources:
            if str(source.path) == layer.source_path:
                return source
    return next((source for source in sources if not source.runbook), None)


def needs_update(layer, source):
    """True when FilterBlade exported or synced anew since the Runbook last wrote its filter."""
    if source is None or not layer.written:
        return False
    if not Path(layer.written).exists():
        return True
    return source_stamp(source) != layer.source_stamp


def describe_rule(rule, language="de"):
    """A rule in a few words for the list: "Ausblenden: Rüstung/Ausweichwert · Helme, Handschuhe … · bis T4"."""
    from poe2_item_filter import german_class

    english = language == "en"
    words = []
    if rule.label:
        return rule.label
    if rule.bases:
        names = rule.bases if english else [base_info(base)[0] if base_info(base) else base for base in rule.bases]
        names = list(dict.fromkeys(names))  # bases of one German name once
        words.append(", ".join(names[:3]) + (" …" if len(names) > 3 else ""))
    elif rule.classes:
        names = rule.classes if english else [german_class(klass) for klass in rule.classes]
        words.append(", ".join(names[:3]) + (" …" if len(names) > 3 else ""))
    if rule.defence:
        words.append(defence_label(rule.defence, language))
    if rule.min_tier and rule.min_tier == rule.max_tier:
        words.append(f"T{rule.min_tier}")
    else:
        if rule.max_tier:
            words.append(f"≤ T{rule.max_tier}")
        if rule.min_tier:
            words.append(f"≥ T{rule.min_tier}")
    if rule.min_stack:
        words.append(("ab {n} Stück", "ab {n} Stück", "from {n}")[language_index(language)].format(n=rule.min_stack))
    if rule.exceptions:
        names = rule.exceptions if english else [base_info(base)[0] if base_info(base) else base
                                                 for base in rule.exceptions]
        names = list(dict.fromkeys(names))
        words.append(("außer ", "außer ", "except ")[language_index(language)] + ", ".join(names[:2])
                     + (" …" if len(names) > 2 else ""))
    return " · ".join(words)


def rule_look_name(rule, language="de"):
    """What a style rule makes its items look like, in a word: "T3", "Divine Orb"."""
    if rule.kind != "style":
        return ""
    if rule.shift:
        return f"{'+' if rule.shift > 0 else '−'}{abs(rule.shift)}"
    if rule.like:
        info = base_info(rule.like)
        return info[0] if info and language == "de" else rule.like
    return step_label(rule.style, rule.look.partition("|")[2])


DEFENCE_LABELS = {
    "ar": ("Rüstung", "Armour", "Armour"), "ev": ("Ausweichwert", "Evasion", "Evasion"),
    "es": ("Energieschild", "Energy Shield", "Energy Shield"),
    "ar_ev": ("Rüstung/Ausweichwert", "Armour/Evasion", "Armour/Evasion"),
    "ar_es": ("Rüstung/Energieschild", "Armour/Energy Shield", "Armour/Energy Shield"),
    "ev_es": ("Ausweichwert/Energieschild", "Evasion/Energy Shield", "Evasion/Energy Shield"),
    "ar_ev_es": ("Rüstung/Ausweichwert/Energieschild", "Armour/Evasion/Energy Shield",
                 "Armour/Evasion/Energy Shield"),
}


def defence_label(defence, language="de"):
    labels = DEFENCE_LABELS.get(defence)
    if not labels:
        return ""
    return labels[{"de": 0, "hybrid": 1}.get(language, 2)]


def class_of_base(base):
    info = base_info(base)
    return class_name(info[1]) if info else ""


# ---------------------------------------------------------------------------------------------- understanding


# What a FilterBlade rule is about, in a few words (type path prefix -> de, hybrid, en). The longest prefix wins.
TYPE_WORDS = {
    "ut->rare": ("Seltene Items nach Unidentified-Tier", "Rare Items nach Unidentified Tier",
                 "Rare items by unidentified tier"),
    "ut->magic": ("Magische Items nach Unidentified-Tier", "Magic Items nach Unidentified Tier",
                  "Magic items by unidentified tier"),
    "rr->jewellery": ("Seltener Schmuck nach Basis", "Rare Jewellery nach Base", "Rare jewellery by base"),
    "rr->jewelleryeg": ("Seltener Schmuck ab Gegenstandsstufe 82", "Rare Jewellery ab Item Level 82",
                        "Rare jewellery from item level 82"),
    "rr": ("Seltene Ausrüstung nach Basis", "Rare Gear nach Base", "Rare gear by base"),
    "hidelayer": ("Ausblende-Ebene", "Hide Layer", "Hide layer"),
    "conditionalhide": ("Optionales Ausblenden", "Optionales Hiding", "Optional hiding"),
    "endgame->conditionalhiders": ("Optionales Ausblenden nach Typ", "Optionales Hiding nach Typ",
                                   "Optional hiding by type"),
    "exotic->exceptional": ("Außergewöhnliche Items (Qualität, Sockel)", "Exceptional Items (Quality, Sockets)",
                            "Exceptional items (quality, sockets)"),
    "exoticbases": ("Besondere Basen", "Exotic Bases", "Exotic bases"),
    "exoticmods": ("Besondere Mods", "Exotic Mods", "Exotic mods"),
    "endgame->normalcraft": ("Basen zum Craften", "Crafting Bases", "Crafting bases"),
    "endgame->salvagable": ("Zum Zerlegen", "Salvage", "Salvage"),
    "rare->salvagable": ("Zum Zerlegen", "Salvage", "Salvage"),
    "anyremaining": ("Auffangregel am Ende", "Catch-all am Ende", "Catch-all at the end"),
    "leveling": ("Kampagne", "Kampagne", "Campaign"),
    "currency": ("Währung", "Currency", "Currency"),
    "uniques": ("Uniques", "Uniques", "Uniques"),
    "waystones": ("Wegsteine", "Waystones", "Waystones"),
    "gems": ("Gemmen", "Gems", "Gems"),
    "jewels": ("Juwelen", "Jewels", "Jewels"),
    "decorators": ("Hervorhebung", "Decorator", "Decorator"),
    "runbook->hide": ("Deine Runbook-Regel", "Deine Runbook-Regel", "Your Runbook rule"),
    "runbook->show": ("Deine Runbook-Regel", "Deine Runbook-Regel", "Your Runbook rule"),
    "runbook->style": ("Deine Runbook-Regel", "Deine Runbook-Regel", "Your Runbook rule"),
}


def language_index(language):
    return {"de": 0, "hybrid": 1}.get(language, 2)


def type_words(type_path, language="de"):
    best = ""
    for prefix in TYPE_WORDS:
        if (type_path == prefix or type_path.startswith(prefix + "->")) and len(prefix) > len(best):
            best = prefix
    if not best:
        return type_path or ("eigene Regel ohne Kennung" if language != "en" else "rule without tag")
    return TYPE_WORDS[best][language_index(language)]


def explain(block, language="de"):
    """(what the rule is about, where it stands) of the deciding block, for the pop-up."""
    if block is None:
        return ("Keine Regel greift: das Spiel zeigt das Item." if language != "en" else
                "No rule applies: the game shows the item."), ""
    words = type_words(block.type_path, language)
    tier = f" · {block.tier}" if block.tier else ""
    where = f"[{block.section}] {block.section_title}" if block.section else ""
    return words + tier, where


def top_bases(document, klass=""):
    """FilterBlade's best bases (rank A of its rare tiers, T1 of its base lists): the ones the market pays for.
    Only bases of the class, when one is given."""
    found = set()
    for block in document.blocks:
        if block.type_path not in ("ut->rare", "ut->magic", "rr"):
            continue
        if not (re.fullmatch(r"(gear|j)\d+a", block.tier) or block.tier.startswith("t1")):
            continue
        found.update(block.names("BaseType"))
    if klass:
        found = {base for base in found if class_of_base(base) == klass}
    return tuple(sorted(found))


@dataclass
class Choice:
    """One answer the pop-up offers for an item: what the rule would cover, and the rule itself."""
    key: str  # "base", "class", "defence", "show_base", "show_class"
    title: str
    detail: str
    rule: Rule


def choices_for(item, document, language="de", shown=True):
    """What the player may want for an item: hide just its base, its whole class, or every piece of its armour type
    (any tier, FilterBlade's easy mode cannot); or, for an item the filter hides, show it again."""
    from poe2_item_filter import german_class

    index = language_index(language)
    english = index == 2
    klass = item.item_class
    klass_name = klass if language != "de" else german_class(klass)
    info = base_info(item.base)
    base_name = item.base if language != "de" or not info else info[0]
    gear = item.rarity in GEAR_RARITIES
    # A unique's rule stays with uniques; currency, gems and the like have no rarity a filter asks for.
    rarities = GEAR_RARITIES if gear else ("Unique",) if item.rarity == "Unique" else ()
    # The base as the game names it: a base the Runbook does not know would be a name nothing matches. A German
    # name several bases share takes them all, as the player cannot tell them apart.
    bases = (item.base, *getattr(item, "alternatives", ())) if info else ()
    choices = []
    if shown:
        if bases:
            choices.append(Choice("base", ("Nur diese Basis", "Nur diese Base", "Just this base")[index],
                                  base_name, Rule("", bases=bases, rarities=rarities)))
        if klass and gear:
            top = top_bases(document, klass) if klass in WEAPON_CLASSES + ARMOUR_CLASSES + JEWELLERY_CLASSES else ()
            detail = ("jede Basis, jede Tierstufe", "jede Base, jedes Tier", "every base, every tier")[index]
            choices.append(Choice("class", (f"Alle {klass_name}", f"Alle {klass_name}", f"All {klass_name}")[index],
                                  detail, Rule("", classes=(klass,), rarities=rarities, keep_bases=top)))
        if gear and item.defence and klass in ARMOUR_CLASSES:
            label = defence_label(item.defence, language)
            pieces = ("Helme, Handschuhe, Stiefel, Körperrüstungen, Schilde", "Helmets, Gloves, Boots, Body Armours, "
                      "Shields", "helmets, gloves, boots, body armours, shields")[index]
            choices.append(Choice("defence", (f"Alle {label}-Teile", f"Alle {label}-Teile",
                                              f"All {label} pieces")[index], pieces,
                                  Rule("", classes=ARMOUR_CLASSES, defence=item.defence, rarities=rarities)))
        if klass and gear and bases and klass in WEAPON_CLASSES + ARMOUR_CLASSES + JEWELLERY_CLASSES:
            # Fabi's exception (19.12.2026): the whole class goes, the base in hand stays, by name and for good.
            top = top_bases(document, klass)
            choices.append(Choice("except", ("Alle weg, außer dieser", "Alle weg, außer dieser",
                                             "All out but this one")[index],
                                  (f"{base_name} bleibt", f"{base_name} bleibt", f"{base_name} stays")[index],
                                  Rule("", classes=(klass,), rarities=rarities, exceptions=bases, keep_bases=top)))
    else:
        if bases:
            choices.append(Choice("show_base", ("Diese Basis wieder zeigen", "Diese Base wieder zeigen",
                                                "Show this base again")[index], base_name,
                                  Rule("", kind="show", bases=bases, rarities=rarities)))
        if klass and gear:
            if item.identified or item.rarity == "Normal":
                # No Unidentified Item Tier to ask for: the class comes back in this rarity, every item of it.
                detail = (f"alle {display_rarity(item.rarity, 0)}", f"alle {display_rarity(item.rarity, 1)}",
                          f"every {display_rarity(item.rarity, 2)} one")[index]
                rule = Rule("", kind="show", classes=(klass,), rarities=(item.rarity,))
            else:
                detail = ("ab der gewählten Tierstufe", "ab der gewählten Tier", "from the chosen tier")[index]
                rule = Rule("", kind="show", classes=(klass,), rarities=rarities, min_tier=4)
            choices.append(Choice("show_class", (f"{klass_name} wieder zeigen", f"{klass_name} wieder zeigen",
                                                 f"Show {klass_name} again")[index], detail, rule))
    return choices


def display_rarity(rarity, index):
    """Rarity as the pop-up says it: "normalen", "magischen", "seltenen" (de) or the English word."""
    words = {"Normal": ("normalen", "normalen", "normal"), "Magic": ("magischen", "magischen", "magic"),
             "Rare": ("seltenen", "seltenen", "rare")}
    return words.get(rarity, (rarity, rarity, rarity))[index]


def tier_outcomes(document, item, area_level=80):
    """{tier: Verdict} for the tiers 1 to 5 of an unidentified magic or rare item: the item copy does not say its
    tier, so the pop-up shows what the filter does at each."""
    from dataclasses import replace

    from poe2_item_filter import evaluate

    if item.identified or item.rarity not in ("Magic", "Rare"):
        return {}
    return {tier: evaluate(document, replace(item, unid_tier=tier), area_level) for tier in range(1, 6)}


# ---------------------------------------------------------------------------------------------- steps of a look


LETTERS = "fedcbas"  # FilterBlade's ranks, quiet to prominent ("exotics_ctier", "currency_a", "apex_stier")
TOP_LIKE = "Divine Orb"  # the top of every ladder: FilterBlade's look of a Divine Orb (Fabi, 19.12.2026)
STACKS = (20, 8, 4, 2)  # FilterBlade's splinter steps, the choice for "from N like Divine" without steps of its own


def style_rank(style):
    """(family, rank) of a FilterBlade style; the rank grows with how much the style stands out. "exotics_ctier" ->
    ("exotics", 3), "fragments_splinter3" -> ("fragments_splinter", -3); a style without a rank stands alone."""
    if not style:
        return "", 0
    found = re.fullmatch(r"(.+?)_([sabcdef])(?:tier)?", style)
    if found:
        return found.group(1), LETTERS.index(found.group(2))
    found = re.fullmatch(r"(.+?)_?(\d+)", style)
    if found:
        return found.group(1), -int(found.group(2))
    return style, 0


def step_label(style, tier=""):
    """The short name of a step: "T3" for FilterBlade's numbered tiers, "C" for its lettered ranks."""
    found = re.fullmatch(r"t(\d+)", tier or "")
    if found:
        return f"T{found.group(1)}"
    family, rank = style_rank(style)
    if rank < 0:
        return f"T{-rank}"
    if style and family != style:
        return LETTERS[rank].upper()
    return (tier or style or "").upper()


@dataclass
class Step:
    """One look on the ladder of a kind of item: hidden, one of FilterBlade's steps, or the top (Divine Orb)."""
    key: str  # "hide", a style, or "like:<name>"
    label: str
    block: object = None  # the FilterBlade block that carries the look; None: hidden
    stack: int | None = None  # the stack size from which FilterBlade gives it (splinters: from 4)

    @property
    def look(self):
        return f"{self.block.type_path}|{self.block.tier}" if self.block is not None else ""

    @property
    def style(self):
        return self.block.style if self.block is not None else ""


def _stack_from(block):
    statement = block.condition("StackSize") if block is not None else None
    if statement is not None and statement.operator in (">=", ">") and statement.values \
            and statement.values[0].isdigit():
        return int(statement.values[0]) + (1 if statement.operator == ">" else 0)
    return None


def look_ladder(document, block, family_style="", top=TOP_LIKE):
    """The steps of looks of the kind the block belongs to, from hidden to the most prominent, ending with the look
    FilterBlade gives the top currency: what "more" and "less prominent" move along. The block is FilterBlade's own
    for the item; family_style names the kind when FilterBlade hides the item."""
    steps = [Step("hide", "")]
    if document is None:
        return steps
    style = block.style if block is not None and block.kind != "Hide" and not block.runbook else family_style
    family = style_rank(style)[0]
    type_path = block.type_path if block is not None else ""
    found = {}
    for candidate in document.blocks:
        if not candidate.enabled or candidate.runbook or candidate.continues or candidate.kind == "Hide" \
                or not candidate.style or style_rank(candidate.style)[0] != family or not family:
            continue
        old = found.get(candidate.style)
        if old is None or (candidate.type_path == type_path and old.type_path != type_path):
            found[candidate.style] = candidate
    if not found and block is not None and block.kind != "Hide" and not block.runbook:
        found[block.style or f"{block.type_path}|{block.tier}"] = block
    for key, candidate in sorted(found.items(), key=lambda entry: style_rank(entry[1].style)[1]):
        stack = _stack_from(candidate) if candidate.type_path == type_path else None
        steps.append(Step(key, step_label(candidate.style, candidate.tier), candidate, stack))
    best = like_block(document, top)
    if best is not None and best.style not in found:
        steps.append(Step("like:" + top, top, best))
    return steps


def step_of(steps, block):
    """Index of the step a deciding block shows (its style); 0 for a hidden item, None for a look off the ladder."""
    if block is None or block.kind == "Hide":
        return 0
    for index, step in enumerate(steps):
        if step.block is not None and (step.style and step.style == block.style or step.block is block):
            return index
    return None


def stack_steps(document, block):
    """The stack sizes FilterBlade steps this kind by, largest first (splinters: 20, 8, 4, 2); the same for every
    other stack without steps of its own."""
    found = set()
    if document is not None and block is not None:
        for candidate in document.blocks:
            if candidate.enabled and not candidate.runbook and candidate.type_path == block.type_path:
                stack = _stack_from(candidate)
                if stack and stack > 1:
                    found.add(stack)
    return tuple(sorted(found, reverse=True)) or STACKS
