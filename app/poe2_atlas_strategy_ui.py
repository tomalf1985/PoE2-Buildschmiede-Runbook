"""Farming strategies and the Atlas masters in the Atlas planner (layout B, Fabi's choice of 20.12.2026 on the draft
page Doku/Entwurf-Atlas-Planer-Layout).

Everything stands in the planner's page, no pop-ups (direction B: grey ground, the dark blue only for what is chosen,
sand only for the main button, no frames or rings, chips instead of free text):

  StrategyStrip   on top beside the goals: the strategies of the shown goal as cards (targets, name, budget, status
                  and a dot per pillar); the shown one in the Runbook's blue.
  1 Verstehen     what the strategy farms (TargetsLine), Atlas tree | league tree (Segments), the tree's values as one
                  row of chips (StatLine), below the tree the Atlas master: faces to switch (MasterHead), the grid as
                  in the game (MasterGrid) and the chosen choices (ChoiceCard).
  2 Besorgen      the Waystone (WaystoneCard) and the Tablets as in the Map Device (TabletBoard), with Trade and the
                  stash search; prices from the tablets' market values (poe2_tablets), the strategy's own price only
                  as its upper limit.
  3 Loslegen      the maps that suit it (MapList, from the map data) and what to set before one opens the map
                  (Checklist) with "Übernehmen".

The chips of a mechanic take its colour from poe2_atlas_looks.MECHANIC_COLORS (mechanic_chip); a pillar names its
mechanic in the data (poe2_farming_strategies.pillar_mechanic), never by comparing texts. SetupCard (C) stays as the
compact overview for the HUD. The *_view functions turn a strategy into what the panels draw, without drawing; the
tests check them.
"""

from __future__ import annotations

from dataclasses import dataclass

from poe2_atlas_looks import (DISC, ICON_LIGHT, SAND, SAND_TEXT, SELECT, TEXT_LIGHT, TREE_ART, LookCanvas, fit,
                              linespace, measure, mechanic_chip, wrap_lines)
from poe2_atlas_tree import GOAL_BY_KEY, MAIN_TREE, load_tree, map_title
from poe2_build_art import build_icon
from poe2_farming_strategies import (ANY_TABLET, PILLARS, UNIQUE_PREFIX, game_language, grid_position, load_grid,
                                     load_masters, load_rules, load_strategies, location_maps, market_checked,
                                     master_color, master_entry, master_grid, master_options, pillar_mechanic,
                                     slot_name, status, strategy, tablet_costs, tablet_mods, tablet_search,
                                     tablet_trade, text as data_text)
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_tablets import ART_ROOT, load_tablets, mod_lines, price_label, short_name, tablet_art

ART = "ui/atlas-masters/"  # tools/import_atlas_master_art.py
WAYSTONE_ART = "topics/waystones.webp"
IRRADIATED_ART = "atlas/tree/66"  # the Atlas node of irradiated maps
FORTRESS_ART = "topics/precursor-fortress.webp"  # the city maps
TABLET_GENERIC = f"{ART_ROOT}/tablet-generic.webp"
UNIQUE_TABLETS = "topics/market/UniqueTablets"
CHIP_WORDS = 32  # letters of an option's words that still make a chip
# Quiet chips of the four statuses: a hint of colour on the card, the writing a little lighter. The blue stays the
# chosen entry's (Fabi, 18.12.2026).
STATUS_CHIPS = {"generisch": ("#2b2e34", "#a7abb2"), "community": ("#28303a", "#aebfd2"),
                "fabi-erklaert": ("#332d22", "#d3c19c"), "fabi-geprueft": ("#25321f", "#a8cf94")}
FIELD_NAMES = {"nodes": ("Knoten", "Nodes", "Nodes"), "choices": ("Wahlen", "Choices", "Choices"),
               "options": ("Wahlen", "Choices", "Choices"), "extra": ("weitere Werte", "weitere Stats", "more stats"),
               "tier_min": ("Mindeststufe", "Min Tier", "minimum tier"), "slots": ("Plätze", "Slots", "Slots"),
               "mods": ("Werte", "Stats", "stats"), "master": ("Meister", "Master", "master")}
# The modifiers of a tablet in the game's blue (the item card's magic colour), the wanted ones lighter.
MAGIC, MAGIC_LIGHT = "#8888ff", "#a3a3ff"
CHECKED = "#5f8f4e"  # the tick of a done step
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

TEXT = {
    "masters": ("Atlas-Meister", "Atlas Master", "Atlas masters"),
    "strategies": ("Farming-Strategien", "Farming-Strategien", "Farming strategies"),
    "strategy": ("Farming-Strategie", "Farming-Strategie", "Farming strategy"),
    "points": ("Punkte: {free} ({total})", "Points: {free} ({total})", "Points: {free} ({total})"),
    "place": ("Reihe {row} · Nr. {column}", "Reihe {row} · Nr. {column}", "Row {row} · no. {column}"),
    "full": ("Alle {total} Punkte vergeben: erst eine Wahl abwählen.",
             "Alle {total} Points vergeben: erst eine Wahl abwählen.",
             "All {total} points are spent: turn a choice off first."),
    "none_chosen": ("Noch keine Wahl.", "Noch keine Choice.", "No choice yet."),
    "in": ("in: {name}", "in: {name}", "in: {name}"),
    "goal": ("Ziel", "Ziel", "Goal"),
    "beginner": ("Einsteiger", "Einsteiger", "Beginner"),
    "low": ("wenig Budget", "Low Budget", "low budget"),
    "mid": ("mittleres Budget", "Mid Budget", "mid budget"),
    "high": ("viel Budget", "High Budget", "high budget"),
    "apply": ("Übernehmen", "Übernehmen", "Apply"),
    "applied": ("✓ übernommen", "✓ übernommen", "✓ applied"),
    "applied_note": ("Strategie übernommen: {name}. Ziele, Meister und Kartenapparat sind gesetzt.",
                     "Strategie übernommen: {name}. Ziele, Master und Map Device sind gesetzt.",
                     "Strategy applied: {name}. Goals, master and Map Device are set."),
    "nodes": ("{count} Knoten", "{count} Nodes", "{count} nodes"),
    "whole_tree": ("ganzer Baum", "ganzer Tree", "whole tree"),
    "choices": ("{count} Wahlen", "{count} Choices", "{count} choices"),
    "irradiated": ("bestrahlt", "Irradiated", "irradiated"),
    "irradiated_tablet": ("bestrahlt per Tafel", "Irradiated per Tablet", "irradiated by Tablet"),
    "tier_min": ("ab T{tier}", "ab T{tier}", "from T{tier}"),
    "any": ("beliebige Karten", "beliebige Maps", "any maps"),
    "city": ("Stadtkarten", "City Maps", "City maps"),
    "biome": ("Biom", "Biome", "biome"),
    "map": ("Karte", "Map", "map"),
    "fourth": ("4. Tafel", "4. Tablet", "4th Tablet"),
    # The planner's columns (layout B).
    "understand": ("Verstehen", "Verstehen", "Understand"),
    "understand_sub": ("Bäume und Atlas-Meister", "Trees und Atlas Master", "Trees and Atlas master"),
    "obtain": ("Besorgen", "Besorgen", "Get"),
    "obtain_sub": ("kaufen oder farmen", "kaufen oder farmen", "buy or farm"),
    "start": ("Loslegen", "Loslegen", "Go"),
    "start_sub": ("Karte öffnen", "Map öffnen", "open a map"),
    "one_strategy": ("1 Strategie", "1 Strategie", "1 strategy"),
    "many_strategies": ("{count} Strategien", "{count} Strategien", "{count} strategies"),
    "no_strategy": ("noch keine Strategie", "noch keine Strategie", "no strategy yet"),
    "irradiated_chip": ("Bestrahlt", "Irradiated", "Irradiated"),
    "irradiated_tablet_chip": ("Bestrahlt per Tafel", "Irradiated per Tablet", "Irradiated by Tablet"),
    "or_master": ("oder {master}: {choice}", "oder {master}: {choice}", "or {master}: {choice}"),
    "waystone_name": ("Wegstein · Stufe {tier}", "Waystone · Tier {tier}", "Waystone · tier {tier}"),
    "wanted": ("Gewünschte Werte", "Gewünschte Mods", "Wanted mods"),
    "trade": ("Trade ↗", "Trade ↗", "Trade ↗"),
    "copy": ("Suche kopieren", "Suche kopieren", "Copy search"),
    "copied": ("Suche kopiert: im Lager mit Strg+F einfügen.", "Suche kopiert: im Stash mit Strg+F einfügen.",
               "Search copied: paste it into the stash with Ctrl+F."),
    "any_tablet": ("Tafel nach Wahl", "Tablet nach Wahl", "Tablet of your choice"),
    "market_one": ("≈ {value}", "≈ {value}", "≈ {value}"),
    "market_each": ("≈ {value} je Tafel", "≈ {value} je Tablet", "≈ {value} each"),
    "market_total": ("≈ {value} für alle · Markt vom {date}", "≈ {value} für alle · Markt vom {date}",
                     "≈ {value} for all · market of {date}"),
    "market_unique": ("≈ {value} + Unique · Markt vom {date}", "≈ {value} + Unique · Markt vom {date}",
                      "≈ {value} + unique · market of {date}"),
    "extra_each": ("dazu auf jeder normalen Tafel:", "dazu auf jedem normalen Tablet:", "on every normal Tablet:"),
    "most_pits": ("am meisten {mechanic}-Gruben:", "am meisten {mechanic}-Pits:", "most {mechanic} pits:"),
    "pits": ("{count} Gruben", "{count} Pits", "{count} pits"),
    "source_pits": ("Gruben je Karte aus den Kartendaten (Stand {patch})",
                    "Pits je Map aus den Kartendaten (Stand {patch})",
                    "pits per map from the map data (patch {patch})"),
    "source_city": ("Stadtkarten im Atlas, nach {mechanic}-Gruben (Stand {patch})",
                    "City Maps im Atlas, nach {mechanic}-Pits (Stand {patch})",
                    "city maps of the Atlas, by {mechanic} pits (patch {patch})"),
    "source_maps": ("Karten aus dem Kartenlexikon", "Maps aus dem Map-Lexikon", "maps of the map lexicon"),
    "fourth_slot": ("4. Tafelplatz", "4. Tablet-Slot", "4th Tablet slot"),
    "top": ("Top", "Top", "top"),
    "map_tips": ("Karten-Tipps ↗", "Map-Tipps ↗", "Map tips ↗"),
    "before": ("Vor dem Öffnen", "Vor dem Öffnen", "Before you open"),
    "all_trade": ("Alles auf Trade ↗", "Alles auf Trade ↗", "All on trade ↗"),
    "atlas_tree": ("Atlasbaum", "Atlas Tree", "Atlas tree"),
    "league_tree": ("Liga-Baum · {tree}", "League Tree · {tree}", "League tree · {tree}"),
    "check_own": ("{tree}: eigener Baum", "{tree}: eigener Tree", "{tree}: your own"),
    "check_suggestion": ("{tree}: eigener oder {goal}", "{tree}: eigener oder {goal}", "{tree}: own or {goal}"),
    "check_goal": ("{tree}: {goal}", "{tree}: {goal}", "{tree}: {goal}"),
    "check_all": ("{tree} ganz", "{tree} ganz", "{tree} complete"),
    "check_nodes": ("{tree}: {count} Knoten der Strategie", "{tree}: {count} Nodes der Strategie",
                    "{tree}: the strategy's {count} nodes"),
    "check_master": ("{master}: {count} Wahlen", "{master}: {count} Choices", "{master}: {count} choices"),
    "check_tablets": ("{tablets} in den Kartenapparat", "{tablets} ins Map Device", "{tablets} into the Map Device"),
    "tablet_count": ("{count} Tafeln", "{count} Tablets", "{count} Tablets"),
    "check_waystone": ("Wegstein Stufe {tier}", "Waystone T{tier}", "Waystone tier {tier}"),
    "check_map": ("Karte wählen, Wegstein öffnen", "Map wählen, Waystone öffnen", "Pick a map, open the Waystone"),
    "check_city": ("Stadtkarte wählen, öffnen", "City Map wählen, öffnen", "Pick a city map, open it"),
    "unique_count": ("1 Unique", "1 Unique", "1 unique"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def option_art(ident, active=False):
    return f"{ART}{ident}{'-active' if active else ''}.png"


def master_art(master, face=False):
    return f"{ART}{master}{'-face' if face else ''}.png"


def ex_value(value):
    """An Exalted Orb value as the strip writes it: whole above 10, one decimal below. Tablet prices read in Chaos
    Orbs from one on (poe2_tablets.price_label)."""
    return f"{value:.0f}" if value >= 10 else f"{value:.1f}".rstrip("0").rstrip(".")


def day_label(day, language):
    """"2026-12-18" as "18.12." (de, hybrid) or "Dec 18" (en)."""
    parts = str(day).split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return str(day)
    year, month, date = (int(part) for part in parts)
    if language == "en":
        return f"{MONTHS[month - 1]} {date}"
    return f"{date}.{month}."


# The data ------------------------------------------------------------------------------------------------------
class StrategyBook:
    """The data of strategies and masters, read once per planner window."""

    def __init__(self, tree=None):
        self.data = load_strategies()
        self.rules = load_rules()
        self.masters = load_masters()
        self.grid = load_grid()
        self.tablets = load_tablets()
        self.tree = tree or load_tree()
        self.options = master_options(self.masters)

    @property
    def strategies(self):
        return self.data["strategies"]

    def entry(self, ident):
        return strategy(self.data, ident) if ident else None

    def title(self, entry, language):
        return data_text(entry["title"], language)

    def status_label(self, key, language):
        return data_text(self.data["status"][key], language)

    def pillar_label(self, pillar, language):
        return data_text(self.data["pillars"][pillar], language)

    def master(self, ident):
        return master_entry(self.masters, ident)

    def master_ids(self):
        return [entry["id"] for entry in self.masters["masters"]]

    def master_name(self, ident, language):
        return self.master(ident)["name"][game_language(language)]

    def rows(self, master):
        return master_grid(self.masters, self.grid, master)

    def color(self, master):
        return master_color(self.grid, master)

    def position(self, option):
        return grid_position(self.masters, self.grid, option)

    def option(self, ident):
        return self.options[ident][1]

    def option_name(self, ident, language):
        return self.option(ident)["name"][game_language(language)]

    def option_lines(self, ident, language):
        return list(self.option(ident)["stats"][game_language(language)])

    def strategies_with(self, option):
        """Strategies whose master pillar takes the choice."""
        return [entry for entry in self.strategies if option in entry["pillars"]["master"].get("options", ())]


@dataclass(frozen=True)
class Item:
    """One piece of a pillar's row: big (a name with its art), chip, strike (a value to avoid), icon (art alone),
    glow (a master's active icon on its colour), muted (a quiet word). mechanic colours a chip (MECHANIC_COLORS)."""
    kind: str
    text: str = ""
    art: str = ""
    color: str = ""
    mechanic: str = ""


@dataclass(frozen=True)
class Row:
    pillar: str
    label: str
    status: str
    summary: str
    items: tuple
    parts: tuple  # (name, status) of parts whose status differs from the pillar's
    note: str


def _labels(part, language):
    return {key: data_text(value, language) for key, value in part.get("labels", {}).items()}


def _tree_items(book, part, language, league, mechanic=""):
    tree, labels, items = book.tree, _labels(part, language), []
    goal = GOAL_BY_KEY.get(part.get("goal") or "")
    if goal is not None:
        items.append(Item("chip", display_label(goal.labels, language)))
    for ident, option in part.get("choices", {}).items():
        if ident not in tree.nodes or not option:
            continue
        # A short name of the pillar, else the option's words while they fit a chip, else the node's name.
        words = tree.option_text(ident, option, language)
        items.append(Item("chip", labels.get(option) or (words if len(words) <= CHIP_WORDS else
                                                          tree.name(ident, language)), mechanic=mechanic))
    nodes = [ident for ident in part.get("nodes", ()) if ident in tree.nodes]
    open_choices = [ident for ident, option in part.get("choices", {}).items() if not option and ident in tree.nodes]
    if league:
        items.extend(Item("chip", labels.get(ident) or tree.name(ident, language), mechanic=mechanic)
                     for ident in nodes)
        if part.get("all"):
            items.append(Item("muted", text("whole_tree", language)))
    elif nodes or open_choices:
        items.append(Item("chip", text("nodes", language, count=len(nodes) + len(part.get("choices", {})))))
    return items


def _summary(book, pillar, part, items, language):
    chips = [item.text for item in items if item.kind in ("chip", "big") and item.text]
    if pillar == "league_tree":
        name = book.tree.tree_name(part.get("tree"), language) if part.get("tree") in book.tree.trees else ""
        return " · ".join(filter(None, [name, *chips[:1]]))
    if pillar == "master":
        return " · ".join(filter(None, [chips[0] if chips else "",
                                        text("choices", language, count=len(part.get("options", ())))]))
    if pillar == "tablets":
        return ", ".join(f"{slot.get('count', 1)}× {slot_name(slot, language, book.tablets)}"
                         for slot in part.get("slots", ()))
    return " · ".join(chips[:2])


def setup_rows(book, entry, language):
    """[Row] of a strategy in the order of the pillars: what B and C show."""
    rows = []
    kinds = book.rules.get("stat_kinds", {})
    for pillar in PILLARS:
        part = entry["pillars"][pillar]
        mechanic = pillar_mechanic(entry, pillar)
        items = []
        if pillar in ("atlas_tree", "league_tree"):
            items = _tree_items(book, part, language, pillar == "league_tree", mechanic)
        elif pillar == "master":
            master = part["master"]
            color = book.color(master)
            items.append(Item("big", master, master_art(master, face=True), mechanic=mechanic))
            items.extend(Item("glow", book.option_name(ident, language), option_art(ident, True), color)
                         for ident in part.get("options", ()))
        elif pillar == "waystone":
            heat = {"preferred": "irradiated", "required": "irradiated", "tablet": "irradiated_tablet"}.get(
                part.get("irradiated", "no"))
            big = " · ".join(filter(None, [f"T{part['tier']}", text(heat, language) if heat else ""]))
            items.append(Item("big", big, WAYSTONE_ART, mechanic="irradiated" if heat else ""))
            if part.get("tier_min") and part["tier_min"] != part["tier"]:
                items.append(Item("muted", text("tier_min", language, tier=part["tier_min"])))
            items.extend(Item("chip", data_text(kinds[kind], language), kinds[kind].get("art", ""))
                         for kind in part.get("mods", {}).get("want", ()) if kind in kinds)
            items.extend(Item("strike", data_text(kinds[kind], language), kinds[kind].get("art", ""))
                         for kind in part.get("mods", {}).get("avoid", ()) if kind in kinds)
        elif pillar == "tablets":
            for slot in part.get("slots", ()):
                base = slot.get("tablet") or slot["base"]
                art = tablet_art(base, book.tablets) if base in book.tablets["bases"] else \
                    f"{ART_ROOT}/tablet-generic.webp"
                name = slot_name(slot, language, book.tablets)
                for _ in range(slot.get("count", 1)):
                    items.append(Item("icon", name, art))
            labels = _labels(part, language)
            own_mods = set(part.get("mods", ()))
            for mod in dict.fromkeys([*part.get("mods", ()), *part.get("extra", ())]):
                kind = _kind_of(kinds, mod)
                label = labels.get(mod) or (data_text(kinds[kind], language) if kind else "")
                # The pillar's own mods (why the tablets are there) in its mechanic's colour, the others plain.
                items.append(Item("chip", label or short_name(mod, language, book.tablets),
                                  mechanic=mechanic if mod in own_mods else ""))
        elif pillar == "location":
            kind = part.get("kind", "any")
            value = part.get("value")
            label = data_text(value, language) if isinstance(value, dict) else value or text(kind, language)
            items.append(Item("chip", label, mechanic=mechanic))
            if kind == "city":
                items.append(Item("chip", text("fourth", language), mechanic=mechanic))
        own = status(entry, pillar)
        parts = [(display_label(FIELD_NAMES.get(field, (field,) * 3), language), value)
                 for field, value in part.get("field_status", {}).items() if value != own]
        if pillar == "tablets":
            parts += [(slot_name(slot, language, book.tablets), slot["status"]) for slot in part.get("slots", ())
                      if slot.get("status") and slot["status"] != own]
        rows.append(Row(pillar, book.pillar_label(pillar, language), own,
                        _summary(book, pillar, part, items, language), tuple(items), tuple(parts),
                        data_text(part.get("note"), language)))
    return rows


def goal_line(entry, language):
    """What a strategy farms, in the game's names of the language (hybrid: English)."""
    return " · ".join(data_text(target, game_language(language)) for target in entry.get("goal", {}).get("targets", ()))


# Drawing helpers ---------------------------------------------------------------------------------------------------
def status_chip(canvas, x, y, label, key, font, *, anchor="w", tags=()):
    """A quiet chip of a status at x (its left or right edge by anchor), centred at y; returns its width."""
    px = canvas.px
    fill, ink = STATUS_CHIPS.get(key, STATUS_CHIPS["generisch"])
    width = measure(canvas, font, label) + px(18)
    height = linespace(canvas, font) + px(6)
    left = x - width if anchor == "e" else x
    canvas.paint.box(left, y - height / 2, left + width, y + height / 2, height // 2, fill, tags=tags)
    canvas.create_text(left + width / 2, y, text=label, fill=ink, font=font, tags=tags)
    return width


def glow(paint, x, y, size, ground, color, reach, *, tags=()):
    """The glow of a chosen master choice around a square icon at x, y: rounded steps of the colour, stronger
    towards the icon, as the game lights an active choice."""
    steps = 4
    for step in range(steps):
        grow = reach * (steps - step) / steps
        paint.box(x - grow, y - grow, x + size + grow, y + size + grow, grow + paint.canvas.px(4),
                  mix_color(ground, color, .1 + .12 * step), tags=tags)


class ChipRow(LookCanvas):
    """Chips to pick from, flowing over rows: the chosen one in the Runbook's blue, the others plain; a chip may lead
    with a small round picture (a master's face)."""

    def __init__(self, parent, *, ground, text, muted, px, font, size=10):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(34))
        self.text_color, self.muted, self.points = text, muted, size
        self.chips = ()

    def show(self, chips):
        """chips: (key, label, art, chosen, command)."""
        self.chips = tuple(chips)
        self.draw()

    def render(self, width):
        px, paint = self.px, self.paint
        font = self.font(self.points, "bold")
        height, gap = linespace(self, font) + px(14), px(8)
        icon = height - px(8)
        x = y = 0
        for key, label, art, chosen, command in self.chips:
            shown = fit(self, font, label, width - px(28) - (icon if art else 0))
            chip = measure(self, font, shown) + px(26) + (icon + px(2) if art else 0)
            if x and x + chip > width:
                x, y = 0, y + height + gap
            tag = f"chip:{key}"
            fill = SELECT if chosen else mix_color(self.ground, "#ffffff", .06)
            paint.box(x, y, x + chip, y + height, height // 2, fill, tags=(tag,))
            left = x + px(13)
            if art:
                paint.image(build_icon(self, art, icon, circle=True), x + px(4) + icon / 2, y + height / 2,
                            tags=(tag,))
                left = x + px(8) + icon + px(4)
            self.create_text(left, y + height / 2, text=shown, anchor="w", font=font, tags=(tag,),
                             fill=TEXT_LIGHT if chosen else self.text_color)
            if command:
                self.click(tag, command)
            x += chip + gap
        return y + height if self.chips else 1


def flow_items(canvas, items, left, right, top, *, text_color, muted, ground):
    """Draws a row's items from left to right, breaking into lines; returns the bottom."""
    px, paint = canvas.px, canvas.paint
    chip_font, big_font = canvas.font(10), canvas.font(12, "bold")
    strike_font = (*canvas.font(10)[:2], "overstrike")
    chip_height = linespace(canvas, chip_font) + px(10)
    big_icon, icon = px(34), px(34)
    x, y, line = left, top, 0

    def place(width, height):
        nonlocal x, y, line
        if x > left and x + width > right:
            x, y, line = left, y + line + px(7), 0
        line = max(line, height)
        start = x
        x += width + px(7)
        return start

    for item in items:
        if item.kind == "big":
            shown = fit(canvas, big_font, item.text, right - left - big_icon - px(10))
            width = big_icon + px(10) + measure(canvas, big_font, shown)
            start = place(width + px(6), big_icon)
            if item.art:
                paint.image(build_icon(canvas, item.art, big_icon, circle=item.art.endswith("-face.png")),
                            start + big_icon / 2, y + big_icon / 2)
            canvas.create_text(start + big_icon + px(10), y + big_icon / 2, text=shown, anchor="w", fill=TEXT_LIGHT,
                               font=big_font)
        elif item.kind in ("icon", "glow"):
            start = place(icon, icon)
            if item.kind == "glow":
                glow(paint, start, y, icon, ground, item.color, px(4))
            paint.image(build_icon(canvas, item.art, icon, limit=124), start + icon / 2, y + icon / 2)
        elif item.kind == "muted":
            shown = fit(canvas, chip_font, item.text, right - left)
            start = place(measure(canvas, chip_font, shown), chip_height)
            canvas.create_text(start, y + chip_height / 2, text=shown, anchor="w", fill=muted, font=chip_font)
        else:
            font = strike_font if item.kind == "strike" else chip_font
            small = chip_height - px(6) if item.art else 0
            shown = fit(canvas, font, item.text, right - left - px(22) - small)
            width = measure(canvas, font, shown) + px(22) + (small + px(3) if small else 0)
            start = place(width, chip_height)
            if item.mechanic:
                # A mechanic's chip: its colour at 17 % on the card, the writing in the colour.
                fill, ink = mechanic_chip(item.mechanic, ground)
            else:
                fill = mix_color(ground, "#ffffff", .07 if item.kind == "chip" else .04)
                ink = text_color if item.kind == "chip" else muted
            paint.box(start, y, start + width, y + chip_height, chip_height // 2, fill)
            if small:
                paint.image(build_icon(canvas, item.art, small, circle=item.art.startswith("atlas/tree"), limit=124),
                            start + px(3) + small / 2, y + chip_height / 2)
            canvas.create_text(start + (width + small + (px(3) if small else 0)) / 2, y + chip_height / 2,
                               text=shown, font=font, fill=ink)
    return y + line


class SetupCard(LookCanvas):
    """C: a strategy's setup at a glance, a row per pillar with its chips and a quiet status chip; a click on a row
    goes to that pillar (on_pillar). Below a narrow width the label stands above the chips."""

    def __init__(self, parent, *, ground, card, text, muted, px, font, on_pillar=None):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(200))
        self.card, self.text_color, self.muted, self.on_pillar = card, text, muted, on_pillar
        self.view = None

    def show(self, view):
        """view: title, tag (budget), goal, rows [Row], statuses {key: label}, actions [(label, command, primary)]."""
        self.view = view
        self.draw()

    def render(self, width):
        view, px, paint = self.view, self.px, self.paint
        if view is None:
            return 1
        pad = px(16)
        compact = width < px(470)
        title_font, label_font, small = self.font(13, "bold"), self.font(10), self.font(9, "bold")
        right = width - pad
        if view.get("tag"):
            tag_width = measure(self, self.font(10), view["tag"]) + px(20)
            height = linespace(self, self.font(10)) + px(8)
            paint.box(right - tag_width, pad, right, pad + height, height // 2, mix_color(self.card, "#ffffff", .07))
            self.create_text(right - tag_width / 2, pad + height / 2, text=view["tag"], fill=self.text_color,
                             font=self.font(10))
            right_title = right - tag_width - px(8)
        else:
            right_title = right
        title = self.create_text(pad, pad, text=view["title"], anchor="nw", fill=TEXT_LIGHT, font=title_font,
                                 width=right_title - pad)
        y = self.bbox(title)[3] + px(2)
        if view.get("goal"):
            goal = self.create_text(pad, y, text=view["goal"], anchor="nw", fill=self.muted, font=self.font(10),
                                    width=width - 2 * pad)
            y = self.bbox(goal)[3]
        y += px(12)
        label_width = max(measure(self, label_font, row.label) for row in view["rows"]) + px(18)
        for row in view["rows"]:
            tag = f"row:{row.pillar}"
            top = y
            status_label = view["statuses"][row.status]
            chip_width = measure(self, small, status_label) + px(18)
            first = linespace(self, self.font(10)) + px(10)
            if compact:
                self.create_text(pad, y + first / 2, text=row.label, anchor="w", fill=self.muted, font=label_font,
                                 tags=(tag,))
                status_chip(self, right, y + first / 2, status_label, row.status, small, anchor="e", tags=(tag,))
                bottom = flow_items(self, row.items, pad, right, y + first + px(4), text_color=self.text_color,
                                    muted=self.muted, ground=self.card)
            else:
                self.create_text(pad, y + first / 2, text=row.label, anchor="w", fill=self.muted, font=label_font,
                                 tags=(tag,))
                status_chip(self, right, y + first / 2, status_label, row.status, small, anchor="e", tags=(tag,))
                bottom = flow_items(self, row.items, pad + label_width, right - chip_width - px(10), y,
                                    text_color=self.text_color, muted=self.muted, ground=self.card)
                bottom = max(bottom, y + first)
            # The whole row answers a click, under its pieces.
            hit = self.create_rectangle(0, top - px(4), width, bottom + px(4), fill=self.card, width=0, tags=(tag,))
            self.tag_lower(hit)
            if self.on_pillar:
                self.click(tag, lambda pillar=row.pillar: self.on_pillar(pillar))
            y = bottom + px(12)
        x = pad
        for index, (label, command, primary) in enumerate(view.get("actions", ())):
            tag = f"action:{index}"
            font = self.font(10, "bold")
            height = linespace(self, font) + px(14)
            button = measure(self, font, label) + px(30)
            if x > pad and x + button > right:
                x, y = pad, y + height + px(8)
            fill = SAND if primary else mix_color(self.card, "#ffffff", .08)
            paint.box(x, y, x + button, y + height, height // 2, fill, tags=(tag,))
            self.create_text(x + button / 2, y + height / 2, text=label, font=font, tags=(tag,),
                             fill=SAND_TEXT if primary else self.text_color)
            self.click(tag, command)
            x += button + px(8)
            if index == len(view["actions"]) - 1:
                y += height + px(12)
        bottom = y - px(12) + pad
        paint.box(0, 0, width, bottom, px(12), self.card, tags=("backdrop",))
        self.tag_lower("backdrop")
        return bottom


class MasterGrid(LookCanvas):
    """A master's grid as in the game: the art on the left, four rows of three choices on the right. A chosen choice
    shows the game's active icon on a glow of the master's colour (Fabi's screenshots, 20.12.2026), the hovered one
    lies on a light ground. on_hover(option or None) follows the pointer, on_toggle(option) a click (None: no
    clicks)."""

    def __init__(self, parent, *, ground, px, font, on_hover=None, on_toggle=None, icon=60, gap=14, art=True):
        self.icon, self.gap, self.art = icon, gap, art
        super().__init__(parent, ground=ground, px=px, font=font, height=px(4 * icon + 3 * gap + 12))
        self.on_hover, self.on_toggle = on_hover, on_toggle
        # master_id: a Tk widget's own master is its parent.
        self.master_id, self.rows, self.chosen, self.color, self.hovered = None, [], set(), SAND, None
        self.bind("<Motion>", self._pointer, add="+")
        self.bind("<Leave>", lambda _event: self._hover(None), add="+")

    def show(self, master, rows, chosen, color):
        self.master_id, self.rows, self.chosen, self.color = master, rows, set(chosen), color
        self.draw()

    def wanted_width(self):
        """The width of the art and the grid, which render() draws from the left."""
        px = self.px
        icon, gap, rim = px(self.icon), px(self.gap), px(6)
        count = max(1, len(self.rows))
        side = count * icon + (count - 1) * gap + 2 * rim
        return (side + px(26) if self.art else 0) + 3 * icon + 2 * gap + 2 * rim

    def _pointer(self, event):
        tag = self.tag_at(event.x, event.y)
        self._hover(tag[4:] if tag and tag.startswith("opt:") else None)

    def _hover(self, option):
        if option != self.hovered:
            self.hovered = option
            self.draw()
            if self.on_hover:
                self.on_hover(option)

    def render(self, width):
        px, paint = self.px, self.paint
        icon, gap, rim = px(self.icon), px(self.gap), px(6)
        count = max(1, len(self.rows))
        side = count * icon + (count - 1) * gap + 2 * rim
        left = 0
        if self.art and self.master_id:
            image = build_icon(self, master_art(self.master_id), side, limit=max(240, side))
            paint.box(0, 0, side, side, px(12), DISC)
            paint.image(image, side / 2, side / 2)
            left = side + px(26)
        for row_index, row in enumerate(self.rows):
            for column, option in enumerate(row):
                ident = option["id"]
                x, y = left + rim + column * (icon + gap), rim + row_index * (icon + gap)
                tag = f"opt:{ident}"
                on, hovered = ident in self.chosen, ident == self.hovered
                if on:
                    # The game's glow: the active icon on soft steps of the master's colour, light inside.
                    glow(paint, x, y, icon, self.ground, self.color, rim, tags=(tag,))
                elif hovered:
                    paint.box(x - rim, y - rim, x + icon + rim, y + icon + rim, px(12),
                              mix_color(self.ground, "#ffffff", .12), tags=(tag,))
                image = build_icon(self, option_art(ident, on), icon, limit=124,
                                   shade=1.0 if on or hovered else .78)
                paint.image(image, x + icon / 2, y + icon / 2, tags=(tag,))
                if self.on_toggle:
                    self.click(tag, lambda ident=ident: self.on_toggle(ident))
                elif self.on_hover:
                    self.click(tag, lambda ident=ident: self._hover(ident))
        return side


class ChoiceCard(LookCanvas):
    """A master's choice in words beside the grid: its icon, name, place in the grid, the game's lines, the flavour
    text and chips (the status of a strategy that takes it). Without a choice the chosen ones in a list."""

    def __init__(self, parent, *, ground, card, text, muted, px, font):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(160))
        self.card, self.text_color, self.muted = card, text, muted
        self.content = None

    def show(self, content):
        """content: {"one": (ident, name, place, lines, flavour, chips, active, color)} or {"list": [(ident, name,
        lines, color)], "empty": text}; chips: (label, status or None)."""
        self.content = content
        self.draw()

    def render(self, width):
        px, paint, content = self.px, self.paint, self.content
        if not content:
            return 1
        pad = px(16)
        y = pad
        name_font, body, small = self.font(12, "bold"), self.font(11), self.font(10)
        if "one" in content:
            ident, name, place, lines, flavour, chips, active, color = content["one"]
            icon = px(52)
            if active:
                glow(paint, pad, y, icon, self.card, color, px(5))
            paint.image(build_icon(self, option_art(ident, active), icon, limit=124), pad + icon / 2, y + icon / 2)
            left = pad + icon + px(14)
            title = self.create_text(left, y + px(2), text=name, anchor="nw", fill=TEXT_LIGHT, font=name_font,
                                     width=width - left - pad)
            low = self.create_text(left, self.bbox(title)[3] + px(2), text=place, anchor="nw", fill=self.muted,
                                   font=small)
            y = max(self.bbox(low)[3], y + icon) + px(12)
            for line in lines:
                item = self.create_text(pad, y, text=line, anchor="nw", fill=self.text_color, font=body,
                                        width=width - 2 * pad)
                y = self.bbox(item)[3] + px(4)
            if flavour:
                item = self.create_text(pad, y + px(6), text=flavour, anchor="nw", fill=self.muted,
                                        font=(*self.font(10)[:2], "italic"), width=width - 2 * pad)
                y = self.bbox(item)[3] + px(4)
            x, y = pad, y + px(10)
            chip_font = self.font(9, "bold")
            for label, key in chips:
                height = linespace(self, chip_font) + px(6)
                if key:
                    x += status_chip(self, x, y + height / 2, label, key, chip_font) + px(6)
                else:
                    chip = measure(self, chip_font, label) + px(18)
                    paint.box(x, y, x + chip, y + height, height // 2, mix_color(self.card, "#ffffff", .07))
                    self.create_text(x + chip / 2, y + height / 2, text=label, fill=self.text_color, font=chip_font)
                    x += chip + px(6)
            if chips:
                y += linespace(self, chip_font) + px(6)
        else:
            icon = px(36)
            rows = content.get("list", ())
            if not rows:
                item = self.create_text(pad, y, text=content.get("empty", ""), anchor="nw", fill=self.muted,
                                        font=body, width=width - 2 * pad)
                y = self.bbox(item)[3]
            for ident, name, lines, color in rows:
                glow(paint, pad, y, icon, self.card, color, px(4))
                paint.image(build_icon(self, option_art(ident, True), icon, limit=124), pad + icon / 2, y + icon / 2)
                left = pad + icon + px(12)
                title = self.create_text(left, y, text=name, anchor="nw", fill=TEXT_LIGHT, font=self.font(11, "bold"),
                                         width=width - left - pad)
                bottom = self.bbox(title)[3]
                for line in lines:
                    item = self.create_text(left, bottom + px(1), text=line, anchor="nw", fill=self.text_color,
                                            font=small, width=width - left - pad)
                    bottom = self.bbox(item)[3]
                y = max(bottom, y + icon) + px(12)
            y -= px(12) if rows else 0
        bottom = y + pad
        paint.box(0, 0, width, bottom, px(12), self.card, tags=("backdrop",))
        self.tag_lower("backdrop")
        return bottom

def setup_view(book, entry, language, actions=()):
    """What SetupCard shows of a strategy."""
    return {"title": book.title(entry, language), "tag": text(entry["budget"], language),
            "goal": f"{text('goal', language)}: {goal_line(entry, language)}",
            "rows": setup_rows(book, entry, language),
            "statuses": {key: book.status_label(key, language) for key in book.data["status"]},
            "actions": list(actions)}


# The planner's columns (layout B) ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Chip:
    """A chip of the planner's columns: plain, in a mechanic's colour (mechanic_chip) or a colour of its own (a
    verdict), with art from the client, struck through (a stat to avoid) or a quiet word (muted). A key makes it
    answer a click (Panel.on_action)."""
    label: str
    mechanic: str = ""
    art: str = ""
    circle: bool = False
    strike: bool = False
    bold: bool = False
    muted: bool = False
    key: str = ""
    color: str = ""


NEWLINE = Chip("\n")  # flow_chips starts a new row here


def _chip_font(canvas, chip, points):
    if chip.strike:
        return (canvas.font(points)[0], points, "overstrike")
    return canvas.font(points, "bold" if chip.bold else "normal")


def chip_size(canvas, chip, points=10, height=None):
    px = canvas.px
    font = _chip_font(canvas, chip, points)
    height = height or linespace(canvas, font) + px(12)
    if chip.muted and not chip.art:
        return measure(canvas, font, chip.label) + px(4), height
    icon = height - px(6) if chip.art else 0
    return measure(canvas, font, chip.label) + px(24) + (icon + px(3) if chip.art else 0), height


def chip_colors(canvas, chip, ground):
    """(fill, text) of a chip on the ground."""
    if chip.mechanic:
        fill, ink = mechanic_chip(chip.mechanic, ground)
        return (mix_color(ground, ink, .09) if chip.strike else fill), ink
    if chip.color:
        return mix_color(ground, chip.color, .17), chip.color
    if chip.strike:
        return mix_color(ground, "#ffffff", .04), canvas.muted
    return mix_color(ground, "#ffffff", .075), canvas.text_color


def draw_chip(canvas, x, y, chip, ground, points=10, height=None, *, room=None):
    """Draws the chip with its top left at x, y; returns (width, height)."""
    px, paint = canvas.px, canvas.paint
    font = _chip_font(canvas, chip, points)
    width, height = chip_size(canvas, chip, points, height)
    label = chip.label
    if room is not None and width > room:
        label = fit(canvas, font, label, max(px(20), room - (width - measure(canvas, font, label))))
        width = room
    tags = (f"act:{chip.key}",) if chip.key else ()
    if chip.muted and not chip.art:
        canvas.create_text(x, y + height / 2, text=label, anchor="w", fill=canvas.muted, font=font, tags=tags)
    else:
        fill, ink = chip_colors(canvas, chip, ground)
        paint.box(x, y, x + width, y + height, height // 2, fill, tags=tags)
        left = x + px(12)
        if chip.art:
            icon = height - px(6)
            paint.image(build_icon(canvas, chip.art, icon, circle=chip.circle, limit=124), x + px(3) + icon / 2,
                        y + height / 2, tags=tags)
            left = x + px(3) + icon + px(7)
        canvas.create_text(left, y + height / 2, text=label, anchor="w", fill=ink, font=font, tags=tags)
    if chip.key:
        canvas.act(tags[0], chip.key)
    return width, height


class Flow:
    """Places boxes from left to right and breaks into rows: place(width, height) gives the top left corner."""

    def __init__(self, left, right, top, gap):
        self.left, self.right, self.x, self.y, self.line, self.gap = left, right, left, top, 0, gap

    def place(self, width, height):
        if self.x > self.left and self.x + width > self.right:
            self.newline()
        start = (self.x, self.y)
        self.x += width + self.gap
        self.line = max(self.line, height)
        return start

    def newline(self):
        if self.x > self.left:
            self.x, self.y, self.line = self.left, self.y + self.line + self.gap, 0

    @property
    def bottom(self):
        return self.y + self.line


def flow_chips(canvas, chips, left, right, top, ground, points=10, gap=7, height=None):
    """Draws chips over rows; returns the bottom (top when there are none)."""
    flow = Flow(left, right, top, canvas.px(gap))
    for chip in chips:
        if chip.label == "\n":
            flow.newline()
            continue
        width, tall = chip_size(canvas, chip, points, height)
        width = min(width, right - left)
        x, y = flow.place(width, tall)
        draw_chip(canvas, x, y, chip, ground, points, height, room=right - left)
    return flow.bottom


def button(canvas, x, y, label, ground, *, key="", primary=False, points=10, anchor="w"):
    """A button as in the planner: sand only for the main one, else light on the card; returns (width, height)."""
    px, paint = canvas.px, canvas.paint
    font = canvas.font(points, "bold")
    height = linespace(canvas, font) + px(14)
    width = measure(canvas, font, label) + px(30)
    if anchor == "e":
        x -= width
    tags = (f"act:{key}",) if key else ()
    paint.box(x, y, x + width, y + height, height // 2, SAND if primary else mix_color(ground, "#ffffff", .09),
              tags=tags)
    canvas.create_text(x + width / 2, y + height / 2, text=label, font=font, tags=tags,
                       fill=SAND_TEXT if primary else canvas.text_color if key else canvas.muted)
    if key:
        canvas.act(tags[0], key)
    return width, height


def buttons(canvas, items, left, right, top, ground, points=10):
    """A row of buttons (label, key, primary) breaking at right; returns the bottom."""
    x, y, bottom = left, top, top
    for label, key, primary in items:
        font = canvas.font(points, "bold")
        width = measure(canvas, font, label) + canvas.px(30)
        if x > left and x + width > right:
            x, y = left, bottom + canvas.px(8)
        width, height = button(canvas, x, y, label, ground, key=key, primary=primary, points=points)
        bottom = y + height
        x += width + canvas.px(8)
    return bottom


def tile(canvas, x, y, size, art, *, ground=DISC, inner=None, circle=False):
    """A picture on a dark tile like the Map Device's slots."""
    px = canvas.px
    canvas.paint.box(x, y, x + size, y + size, px(14), ground)
    inner = inner or size - px(10)
    canvas.paint.image(build_icon(canvas, art, inner, limit=200, circle=circle), x + size / 2, y + size / 2)


class Panel(LookCanvas):
    """A part of the planner's columns: draws its view at its width; on_action(key) answers a click on a chip or a
    button with a key (tag "act:<key>")."""

    def __init__(self, parent, *, ground, card, text, muted, px, font, on_action=None, height=40):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(height))
        self.card, self.text_color, self.muted, self.on_action = card, text, muted, on_action
        self.view = None

    def show(self, view):
        self.view = view
        self.draw()

    def act(self, tag, key):
        if self.on_action is not None:
            self.click(tag, lambda key=key: self.on_action(key))

    def render(self, width):
        return self.paint_view(width) if self.view else 1

    def paint_view(self, width):  # pragma: no cover - every panel has its own
        return 1

    def backdrop(self, width, bottom):
        self.paint.box(0, 0, width, bottom, self.px(12), self.card, tags=("backdrop",))
        self.tag_lower("backdrop")

    def status(self, right, y, view):
        """The pillar's quiet status chip with its right edge at right, centred at y; returns its width."""
        if not view.get("status"):
            return 0
        return status_chip(self, right, y, view["statuses"][view["status"]], view["status"], self.font(9, "bold"),
                           anchor="e")


class ColumnHead(Panel):
    """A column's head in the order Verstehen → Besorgen → Loslegen: its number, title and a quiet word."""

    def paint_view(self, width):
        view, px = self.view, self.px
        font = self.font(14, "bold")
        size = px(28)
        middle = size / 2 + px(2)
        self.paint.disc(size / 2, middle, size, mix_color(self.ground, "#ffffff", .12))
        self.create_text(size / 2, middle, text=str(view["number"]), fill=TEXT_LIGHT, font=self.font(11, "bold"))
        self.create_text(size + px(10), middle, text=view["title"], anchor="w", fill=TEXT_LIGHT, font=font)
        if view.get("sub"):
            left = size + px(16) + measure(self, font, view["title"])
            self.create_text(left, middle + px(1), text=fit(self, self.font(10), view["sub"], width - left),
                             anchor="w", fill=self.muted, font=self.font(10))
        return size + px(6)


class StrategyStrip(Panel):
    """The strategies of the shown goal side by side: the targets as coins, the name, budget, status and a dot per
    pillar in the colour of its status; the shown one in the Runbook's blue. A click on a card shows it."""

    def paint_view(self, width):
        view, px, paint = self.view, self.px, self.paint
        height = px(70)
        x = 0
        if view.get("label"):
            font, small = self.font(10, "bold"), self.font(9)
            label = fit(self, font, view["label"], px(170))
            sub = fit(self, small, view.get("sub", ""), px(170))
            self.create_text(0, height / 2 - px(9), text=label, anchor="w", fill=self.text_color, font=font)
            self.create_text(0, height / 2 + px(10), text=sub, anchor="w", fill=self.muted, font=small)
            x = max(measure(self, font, label), measure(self, small, sub)) + px(18)
        cards = view.get("cards", ())
        if not cards:
            return height
        gap = px(10)
        card_width = min(px(440), (width - x - gap * (len(cards) - 1)) / len(cards))
        for card in cards:
            on = card["id"] == view.get("selected")
            fill = SELECT if on else self.card
            tag = f"act:card:{card['id']}"
            paint.box(x, 0, x + card_width, height, px(12), fill, tags=(tag,))
            icon, step = px(38), px(22)
            arts = card["targets"][:3]
            left = x + px(12)
            for index, art in enumerate(arts):
                paint.icon(art, left + icon / 2 + index * step, height / 2, icon, over=fill, tags=(tag,))
            left += icon + step * max(0, len(arts) - 1) + px(12)
            dot, dot_gap = px(8), px(5)
            dots = len(card["pillars"]) * (dot + dot_gap)
            title_font = self.font(12, "bold")
            self.create_text(left, px(12), text=fit(self, title_font, card["title"], x + card_width - left - dots
                                                    - px(20)),
                             anchor="nw", fill=TEXT_LIGHT if on else self.text_color, font=title_font, tags=(tag,))
            cx, cy = left, px(16) + linespace(self, title_font)
            for chip in card["chips"]:
                chip_width, _ = draw_chip(self, cx, cy, chip, fill, points=9, height=px(22))
                cx += chip_width + px(5)
            if cx + px(60) < x + card_width:
                status_chip(self, cx + px(2), cy + px(11), card["status_label"], card["status"], self.font(9, "bold"),
                            tags=(tag,))
            dx = x + card_width - px(14) - dots + dot_gap
            for index, key in enumerate(card["pillars"]):
                paint.disc(dx + dot / 2 + index * (dot + dot_gap), px(20), dot, STATUS_CHIPS.get(
                    key, STATUS_CHIPS["generisch"])[1], over=fill, tags=(tag,))
            self.act(tag, f"card:{card['id']}")
            x += card_width + gap
        return height


class Segments(Panel):
    """A switch in one row (League tree | Atlas tree): art, name and a dot in the colour of the pillar's status."""

    def paint_view(self, width):
        view, px, paint = self.view, self.px, self.paint
        font = self.font(10, "bold")
        height = px(34)
        x = 0
        for key, label, art, status_key in view["items"]:
            item_width = px(38) + measure(self, font, label) + (px(26) if status_key else px(14))
            on = key == view.get("selected")
            fill = SELECT if on else mix_color(self.ground, "#ffffff", .05)
            tag = f"act:seg:{key}"
            paint.box(x, 0, x + item_width, height, height // 2, fill, tags=(tag,))
            paint.image(build_icon(self, art, px(24), circle=True, limit=124), x + px(18), height / 2, tags=(tag,))
            self.create_text(x + px(38), height / 2, text=label, anchor="w", font=font, tags=(tag,),
                             fill=TEXT_LIGHT if on else self.text_color)
            if status_key:
                paint.disc(x + item_width - px(12), height / 2, px(7), STATUS_CHIPS.get(
                    status_key, STATUS_CHIPS["generisch"])[1], over=fill, tags=(tag,))
            self.act(tag, f"seg:{key}")
            x += item_width + px(6)
        return height


class StatLine(Panel):
    """What the shown tree does, in one flow of chips instead of the rings and the stack card: points, verdict, fit,
    choices, what it stacks and "All values"."""

    def paint_view(self, width):
        return flow_chips(self, self.view["chips"], 0, width, 0, self.ground, points=self.view.get("points", 10),
                          gap=6, height=self.px(28))


class TargetsLine(Panel):
    """What the strategy farms: its targets with their art and its summary."""

    def paint_view(self, width):
        view, px = self.view, self.px
        # Smaller than before (Fabi, 21.12.2026: "kleiner"): the three targets in one row.
        y = flow_chips(self, view["chips"], 0, width, 0, self.ground, points=9, height=px(26))
        font = self.font(10)
        for line in wrap_lines(self, font, view.get("text", ""), width)[:3]:
            y += px(3)
            self.create_text(0, y, text=line, anchor="nw", fill=self.muted, font=font)
            y += linespace(self, font)
        return y + px(2)


class WaystoneCard(Panel):
    """The Waystone: its picture with the tier, Irradiated as a chip, the wanted stats with their icons, the one to
    avoid struck through, Trade and the stash search."""

    def paint_view(self, width):
        view, px, paint = self.view, self.px, self.paint
        pad = px(16)
        y = pad
        size = px(76)
        tile(self, pad, y, size, WAYSTONE_ART, inner=size - px(14))
        tier_font = self.font(13, "bold")
        label = f"T{view['tier']}"
        plate_width, plate_height = measure(self, tier_font, label) + px(14), linespace(self, tier_font) + px(4)
        right, bottom = pad + size + px(6), y + size + px(6)
        paint.box(right - plate_width, bottom - plate_height, right, bottom, plate_height // 2, ICON_LIGHT)
        self.create_text(right - plate_width / 2, bottom - plate_height / 2, text=label, fill=SAND_TEXT, font=tier_font)
        left = pad + size + px(18)
        name_font = self.font(13, "bold")
        chip = self.status(width - pad, y + px(2) + linespace(self, name_font) / 2, view)
        self.create_text(left, y + px(2), text=fit(self, name_font, view["name"], width - pad - left - chip - px(8)),
                         anchor="nw", fill=TEXT_LIGHT, font=name_font)
        top = y + px(8) + linespace(self, name_font)
        bottom = flow_chips(self, view["head"], left, width - pad, top, self.card, height=px(28)) if view["head"] \
            else top
        y = max(y + size + px(8), bottom) + px(12)
        small = self.font(9, "bold")
        self.create_text(pad, y, text=view["label"], anchor="nw", fill=self.muted, font=small)
        y += linespace(self, small) + px(6)
        y = flow_chips(self, view["mods"], pad, width - pad, y, self.card, height=px(30)) + px(14)
        bottom = buttons(self, view["buttons"], pad, width - pad, y, self.card)
        if view.get("hint"):
            hint_font = self.font(9)
            x = pad + sum(measure(self, self.font(10, "bold"), label) + px(38) for label, _, _ in view["buttons"])
            if x + measure(self, hint_font, view["hint"]) <= width - pad and bottom - y < px(40):
                self.create_text(x, (y + bottom) / 2, text=view["hint"], anchor="w", fill=self.muted, font=hint_font)
            else:
                self.create_text(pad, bottom + px(6), text=view["hint"], anchor="nw", fill=self.muted, font=hint_font,
                                 width=width - 2 * pad)
                bottom += px(6) + linespace(self, hint_font)
        y = bottom + pad
        self.backdrop(width, y)
        return y


class TabletBoard(Panel):
    """The Tablets big as in the Map Device: one tile per tablet, numbered; by each kind its wanted modifiers in the
    game's blue (★ the ones it is there for), its market price and Trade; at the end what every tablet adds and what
    the strategy notes about them. Kinds side by side while they fit, else one row each with the text beside the
    tiles."""

    def paint_view(self, width):
        view, px = self.view, self.px
        pad = px(16)
        groups = view["groups"]
        size, gap, between = px(64), px(10), px(18)
        room = width - 2 * pad
        tiles = [group["count"] * size + (group["count"] - 1) * gap for group in groups]
        widths = [max(part, px(104)) for part in tiles]
        rows = False
        if len(groups) == 1:
            widths = [room]
        elif sum(widths) + between * (len(groups) - 1) > room:
            share = (room - between * (len(groups) - 1)) / len(groups)
            rows = share < px(150)
            widths = [room] * len(groups) if rows else [share] * len(groups)
        # The status at the top right where the tiles leave room, else under the footer.
        chip = measure(self, self.font(9, "bold"), view["statuses"][view["status"]]) + px(18) \
            if view.get("status") else 0
        first_row = (tiles[0] + px(180)) if rows else sum(widths[:-1]) + between * (len(groups) - 1) + tiles[-1]
        status_on_top = chip and pad + first_row + px(12) + chip <= width - pad
        if status_on_top:
            self.status(width - pad, pad + px(10), view)
        x, top, number, bottoms = pad, pad, 1, []
        for index, (group, group_width) in enumerate(zip(groups, widths)):
            if rows and index:
                x, top = pad, max(bottoms) + px(16)
            for slot in range(group["count"]):
                tile_x = x + slot * (size + gap)
                tile(self, tile_x, top, size, group["art"], inner=size - px(8))
                self.paint.disc(tile_x + px(10), top + px(10), px(20), ICON_LIGHT)
                self.create_text(tile_x + px(10), top + px(10), text=str(number), fill=SAND_TEXT,
                                 font=self.font(9, "bold"))
                number += 1
            beside = rows and room - tiles[index] - px(14) >= px(200)
            if beside:
                # One row per kind: the words right of the tiles, beside the status chip of the first.
                left = x + tiles[index] + px(14)
                right = width - pad - (chip + px(8) if index == 0 and status_on_top else 0)
                bottom = self.group_text(group, left, top, right - left)
                bottoms.append(max(bottom, top + size))
            else:
                bottoms.append(self.group_text(group, x, top + size + px(8), group_width))
            if not rows:
                x += group_width + between
        y = max(bottoms) + px(12)
        if view.get("footer"):
            y = flow_chips(self, view["footer"], pad, width - pad, y, self.card, points=10, height=px(28)) + px(4)
        if chip and not status_on_top:
            self.status(width - pad, y + px(12), view)
            y += px(24)
        y += pad - px(4)
        self.backdrop(width, y)
        return y

    def group_text(self, group, x, y, room):
        """A kind's name, modifiers, price chips and buttons from x, y in room; returns the bottom."""
        px = self.px
        mod_font, must_font, name_font = self.font(10), self.font(10, "bold"), self.font(11, "bold")
        for part in wrap_lines(self, name_font, group["name"], room):
            self.create_text(x, y, text=part, anchor="nw", fill=TEXT_LIGHT, font=name_font)
            y += linespace(self, name_font)
        y += px(3)
        for line, must in group["mods"]:
            font = must_font if must else mod_font
            for part in wrap_lines(self, font, ("★ " if must else "") + line, room):
                self.create_text(x, y, text=part, anchor="nw", fill=MAGIC_LIGHT if must else MAGIC, font=font)
                y += linespace(self, font)
            y += px(2)
        chips, actions = group.get("chips", ()), group.get("buttons", ())
        if chips and actions:
            # Price and Trade in one line while they fit.
            bold = self.font(9, "bold")
            tall = linespace(self, bold) + px(14)
            sizes = [chip_size(self, chip, 9, px(24))[0] for chip in chips]
            need = sum(sizes) + px(7) * len(sizes) + px(3) + sum(measure(self, bold, label) + px(38)
                                                                  for label, _key, _primary in actions)
            if need <= room:
                y += px(6)
                left = x
                for chip, chip_width in zip(chips, sizes):
                    draw_chip(self, left, y + (tall - px(24)) / 2, chip, self.card, 9, px(24))
                    left += chip_width + px(7)
                return buttons(self, actions, left + px(3), x + room, y, self.card, points=9)
        if chips:
            y = flow_chips(self, chips, x, x + room, y + px(6), self.card, points=9, height=px(24)) + px(4)
        if group.get("buttons"):
            y = buttons(self, group["buttons"], x, x + room, y + px(6), self.card, points=9)
        return y


class MapList(Panel):
    """The location: the maps that suit the strategy, best first, from the map data (for Abyss the pits per map)
    with a bar, the number and a chip (Top, the layout or the city); a click opens the map's tips."""

    def paint_view(self, width):
        view, px, paint = self.view, self.px, self.paint
        pad = px(16)
        y = pad
        chip = self.status(width - pad, y + px(14), view)
        if view.get("chips"):
            y = flow_chips(self, view["chips"], pad, width - pad - chip - px(8), y, self.card, height=px(28)) + px(8)
        if view.get("note"):
            small = self.font(9)
            self.create_text(pad, y, text=fit(self, small, view["note"], width - 2 * pad), anchor="nw",
                             fill=self.muted, font=small)
            y += linespace(self, small) + px(6)
        rows = view["rows"]
        name_font, small = self.font(10, "bold"), self.font(9)
        row_height = px(30)
        tag_width = max((chip_size(self, row["tag"], 9, px(22))[0] for row in rows if row.get("tag")), default=0)
        value_width = max((measure(self, small, row["value_label"]) for row in rows), default=0) + px(14)
        name_width = min(max((measure(self, name_font, row["name"]) for row in rows), default=0) + px(14),
                         (width - 2 * pad) // 3)
        bar_left = pad + px(26) + name_width
        bar_right = width - pad - tag_width - value_width - px(8)
        top = max((row.get("value") or 0 for row in rows), default=0) or 1
        color = mechanic_chip(view.get("mechanic", ""), self.card)[1]
        for index, row in enumerate(rows, 1):
            middle = y + row_height / 2
            tag = f"act:map:{row['key']}" if view.get("clickable") else ""
            tags = (tag,) if tag else ()
            fill = mix_color(self.card, "#ffffff", .025) if index % 2 else self.card
            paint.box(pad - px(6), y + px(1), width - pad + px(6), y + row_height - px(1), px(8), fill, tags=tags)
            self.create_text(pad + px(6), middle, text=str(index), anchor="w", fill=self.muted, font=small, tags=tags)
            self.create_text(pad + px(26), middle, text=fit(self, name_font, row["name"], name_width - px(6)),
                             anchor="w", fill=self.text_color, font=name_font, tags=tags)
            if row.get("value") and bar_right > bar_left + px(30):
                share = row["value"] / top
                paint.box(bar_left, middle - px(4), bar_right, middle + px(4), px(4), mix_color(self.card, color, .1),
                          tags=tags)
                paint.box(bar_left, middle - px(4), bar_left + max(px(8), (bar_right - bar_left) * share),
                          middle + px(4), px(4), mix_color(self.card, color, .75), tags=tags)
            self.create_text(width - pad - tag_width - px(8), middle, text=row["value_label"], anchor="e",
                             fill=self.text_color, font=small, tags=tags)
            if row.get("tag"):
                chip_width, _ = chip_size(self, row["tag"], 9, px(22))
                draw_chip(self, width - pad - chip_width, middle - px(11), row["tag"], fill, points=9, height=px(22))
            if tag:
                self.act(tag, f"map:{row['key']}")
            y += row_height
        if view.get("buttons"):
            y = buttons(self, view["buttons"], pad, width - pad, y + px(10), self.card, points=9)
        y += pad
        self.backdrop(width, y)
        return y


class Checklist(Panel):
    """Before one opens the map: what the planner has set (ticked by itself) and what one does in the game (ticked by
    a click, for this session), with "Übernehmen" and the trade searches."""

    def paint_view(self, width):
        view, px, paint = self.view, self.px, self.paint
        pad = px(16)
        title_font = self.font(12, "bold")
        self.create_text(pad, pad, text=view["title"], anchor="nw", fill=TEXT_LIGHT, font=title_font)
        y = pad + linespace(self, title_font) + px(10)
        font, bold, small = self.font(10), self.font(10, "bold"), self.font(9)
        for key, label, done, detail, tickable in view["rows"]:
            middle = y + px(13)
            tag = f"act:tick:{key}" if tickable else ""
            tags = (tag,) if tag else ()
            if tag:
                self.create_rectangle(pad - px(4), y, width - pad + px(4), y + px(26), fill=self.card, width=0,
                                      tags=tags)
            paint.disc(pad + px(10), middle, px(20), CHECKED if done else mix_color(self.card, "#ffffff", .1),
                       tags=tags)
            if done:
                self.create_text(pad + px(10), middle, text="✓", fill="#ffffff", font=self.font(9, "bold"), tags=tags)
            detail_width = measure(self, small, detail) + px(10) if detail else 0
            self.create_text(pad + px(30), middle, text=fit(self, font if done else bold, label,
                                                            width - 2 * pad - px(30) - detail_width),
                             anchor="w", fill=self.text_color if done else TEXT_LIGHT, font=font if done else bold,
                             tags=tags)
            if detail:
                self.create_text(width - pad, middle, text=detail, anchor="e", fill=self.muted, font=small, tags=tags)
            if tag:
                self.act(tag, f"tick:{key}")
            y += px(28)
        if view.get("note"):
            for line in wrap_lines(self, small, view["note"], width - 2 * pad):
                self.create_text(pad, y + px(2), text=line, anchor="nw", fill=self.muted, font=small)
                y += linespace(self, small)
            y += px(6)
        if view.get("buttons"):
            y = buttons(self, view["buttons"], pad, width - pad, y + px(8), self.card)
        y += pad
        self.backdrop(width, y)
        return y


class MasterHead(Panel):
    """The Atlas master's head: the masters as faces to switch, the shown one with its name, the points as the game
    counts them and the pillar's status."""

    def paint_view(self, width):
        view, px, paint = self.view, self.px, self.paint
        height = px(36)
        font = self.font(11, "bold")
        right = width - self.status(width, height / 2, view)
        if view.get("points"):
            right -= px(10) if view.get("status") else 0
            self.create_text(right, height / 2, text=view["points"], anchor="e", fill=self.text_color,
                             font=self.font(10, "bold"))
            right -= measure(self, self.font(10, "bold"), view["points"]) + px(10)
        x = 0
        for ident, name, chosen in view["masters"]:
            tag = f"act:master:{ident}"
            if chosen:
                shown = fit(self, font, name, max(px(40), right - x - px(60)))
                box = px(44) + measure(self, font, shown) + px(16)
                paint.box(x, 0, x + box, height, height // 2, SELECT, tags=(tag,))
                paint.image(build_icon(self, master_art(ident, face=True), px(30), circle=True), x + px(19),
                            height / 2, tags=(tag,))
                self.create_text(x + px(40), height / 2, text=shown, anchor="w", fill=TEXT_LIGHT, font=font,
                                 tags=(tag,))
            else:
                box = height
                paint.disc(x + height / 2, height / 2, height, mix_color(self.ground, "#ffffff", .05), tags=(tag,))
                paint.image(build_icon(self, master_art(ident, face=True), px(30), circle=True, shade=.7),
                            x + height / 2, height / 2, tags=(tag,))
            self.act(tag, f"master:{ident}")
            x += box + px(6)
        return height


# What the panels show of a strategy ---------------------------------------------------------------------------------
def statuses(book, language):
    return {key: book.status_label(key, language) for key in book.data["status"]}


def target_art(entry):
    """The targets' pictures; the league's art where a target has none."""
    return [target.get("art") or TREE_ART.get(entry.get("league"), TREE_ART[MAIN_TREE])
            for target in entry.get("goal", {}).get("targets", ())]


def strip_card(book, entry, language):
    """A strategy's card in the StrategyStrip."""
    chips = [Chip(text(entry["budget"], language))]
    if entry.get("beginner"):
        chips.append(Chip(text("beginner", language)))
    return {"id": entry["id"], "title": book.title(entry, language), "targets": target_art(entry), "chips": chips,
            "status": entry["status"], "status_label": book.status_label(entry["status"], language),
            "pillars": [status(entry, pillar) for pillar in PILLARS]}


def targets_view(book, entry, language):
    names = [data_text(target, game_language(language)) for target in entry.get("goal", {}).get("targets", ())]
    return {"chips": [Chip(name, art=art) for name, art in zip(names, target_art(entry))],
            "text": data_text(entry.get("summary"), language)}


def waystone_view(book, entry, language):
    """The WaystoneCard of a strategy."""
    part = entry["pillars"]["waystone"]
    kinds = book.rules.get("stat_kinds", {})
    heat = part.get("irradiated", "no")
    head = []
    if part.get("tier_min") and part["tier_min"] != part["tier"]:
        head.append(Chip(text("tier_min", language, tier=part["tier_min"])))
    if heat in ("preferred", "required"):
        head.append(Chip(text("irradiated_chip", language), mechanic="irradiated", art=IRRADIATED_ART, circle=True))
        choice = part.get("irradiated_by")
        if choice in book.options:
            # The master by its short name as the strategies name it ("Doryani"), the choice as the game does.
            head.append(Chip(text("or_master", language, master=book.options[choice][0],
                                  choice=book.option_name(choice, language)), art=option_art(choice, True)))
    elif heat == "tablet":
        head.append(Chip(text("irradiated_tablet_chip", language), mechanic="irradiated", art=IRRADIATED_ART,
                         circle=True))

    def kind_chip(kind, strike=False):
        art = kinds[kind].get("art", "")
        return Chip(data_text(kinds[kind], language), art=art, circle=art.startswith("atlas/tree"), strike=strike)

    mods = [kind_chip(kind) for kind in part.get("mods", {}).get("want", ()) if kind in kinds]
    mods += [kind_chip(kind, True) for kind in part.get("mods", {}).get("avoid", ()) if kind in kinds]
    return {"tier": part["tier"], "name": text("waystone_name", language, tier=part["tier"]), "head": head,
            "label": text("wanted", language), "mods": mods,
            "buttons": [(text("trade", language), "waystone:trade", False),
                        (text("copy", language), "waystone:copy", False)],
            "hint": data_text(part.get("hint"), language), "status": status(entry, "waystone"),
            "statuses": statuses(book, language)}


def _kind_of(kinds, mod):
    return next((key for key, value in kinds.items() if mod in value.get("tablet_mods", ())), None)


def tablet_view(book, entry, language):
    """The TabletBoard of a strategy: a group per slot of the pillar with its tiles, the wanted modifiers, the market
    price (the strategy's price only as its upper limit) and Trade; the footer with what every tablet adds, the
    pillar's facts and the market price of them all."""
    part = entry["pillars"]["tablets"]
    tablets, kinds = book.tablets, book.rules.get("stat_kinds", {})
    mechanic = pillar_mechanic(entry, "tablets")
    labels = _labels(part, language)
    slots = part.get("slots", ())
    single = len(slots) == 1
    groups, total, unknown = [], 0.0, False
    for index, (slot, (base, count, mods, extra), (_base, _count, value)) in enumerate(
            zip(slots, tablet_mods(part), tablet_costs(part, tablets))):
        unique = base.startswith(UNIQUE_PREFIX)
        real = slot.get("tablet") or base
        art = UNIQUE_TABLETS if unique else tablet_art(real, tablets) if real in tablets["bases"] else TABLET_GENERIC
        name = text("any_tablet", language) if base == ANY_TABLET else slot_name(slot, language, tablets)
        lines = [(line, True) for line in (slot.get("lines") or {}).get(game_language(language), ())]
        lines += [(mod_lines(mod, language, tablets)[0], True) for mod in mods]
        if single:
            lines += [(mod_lines(mod, language, tablets)[0], False) for mod in extra]
        chips = []
        if value is not None:
            total += value * count
            chips.append(Chip(text("market_each" if count > 1 else "market_one", language,
                                   value=price_label(value, tablets))))
        else:
            unknown = True
        actions = []
        if tablet_trade(part, index, tablets) is not None:
            actions.append((text("trade", language), f"tablet:trade:{index}", False))
        if not unique and tablet_search(part, index, language, tablets) is not None and (single or count > 1):
            actions.append((text("copy", language), f"tablet:copy:{index}", False))
        groups.append({"count": count, "art": art, "name": (f"{count}× " if count > 1 else "") + name,
                       "mods": lines, "chips": chips, "buttons": actions})
    footer = []
    extra = list(dict.fromkeys(mod for _base, _count, _mods, more in tablet_mods(part) for mod in more))
    if extra and not single:
        footer.append(Chip(text("extra_each", language), muted=True))
        for mod in extra:
            kind = _kind_of(kinds, mod)
            art = kinds[kind].get("art", "") if kind else ""
            footer.append(Chip(labels.get(mod) or (data_text(kinds[kind], language) if kind else
                                                   short_name(mod, language, tablets)),
                               art=art, circle=art.startswith("atlas/tree")))
        footer.append(NEWLINE)
    facts = part.get("facts", {})
    if facts.get("lead"):
        footer.append(Chip(data_text(facts["lead"], language), muted=True))
    for fact in facts.get("chips", ()):
        art = fact.get("art", "")
        footer.append(Chip(data_text(fact, language), mechanic=fact.get("mechanic", ""), art=art,
                           circle=art.startswith("atlas/tree")))
    if facts:
        footer.append(NEWLINE)
    if total:
        day = day_label(market_checked(tablets), language)
        footer.append(Chip(text("market_unique" if unknown else "market_total", language,
                                value=price_label(total, tablets), date=day), muted=True))
    return {"groups": groups, "footer": footer, "mechanic": mechanic, "status": status(entry, "tablets"),
            "statuses": statuses(book, language)}


def _region_short(region, language):
    from poe2_map_advice import region_label
    name = region_label(region, language)
    for tail in ("-Stadt", " City"):
        if name.endswith(tail):
            return name[:-len(tail)]
    return name


LAYOUT_SHORT = {"narrow": ("eng", "eng", "narrow"), "some-narrow": ("teils eng", "teils eng", "partly narrow"),
                "very-narrow": ("sehr eng", "sehr eng", "very narrow"), "narrow-long": ("lang, schmal", "lang, schmal",
                                                                                       "long, narrow"),
                "cramped": ("eng", "eng", "cramped"), "awkward": ("verwinkelt", "verwinkelt", "awkward"),
                "long": ("lang", "lang", "long"), "ledges": ("Kanten", "Kanten", "ledges"),
                "hallways": ("Gänge", "Gänge", "hallways"), "chokepoints": ("Engstellen", "Engstellen", "chokepoints")}
RATING_SHORT = {"very-good": ("sehr gut", "sehr gut", "very good"), "good": ("gut", "gut", "good"),
                "mid": ("mittel", "mittel", "middling"), "bad": ("wenig", "wenig", "few")}


def location_view(book, entry, language, limit=8, clickable=False):
    """The MapList of a strategy: the maps of poe2_farming_strategies.location_maps with their pits and a chip."""
    part = entry["pillars"]["location"]
    kind = part.get("kind", "any")
    league = entry.get("league", "")
    name = book.tree.tree_name(league, language) if league in book.tree.trees else ""
    rows, source = location_maps(entry, limit=limit)
    patch = source.get("patch", "")
    if kind == "city":
        chips = [Chip(text("city", language), mechanic="city", art=FORTRESS_ART, circle=True),
                 Chip(text("fourth_slot", language))]
        note = text("source_city", language, mechanic=name, patch=patch) if patch else text("source_maps", language)
    else:
        label = data_text(part.get("value"), language) if isinstance(part.get("value"), dict) else text(
            kind if kind in TEXT else "any", language)
        chips = [Chip(label, art=WAYSTONE_ART)]
        if any(row["value"] for row in rows):
            chips.append(Chip(text("most_pits", language, mechanic=name), muted=True))
        note = text("source_pits", language, patch=patch) if patch else text("source_maps", language)
    shown = []
    for row in rows:
        if row["region"]:
            tag = Chip(_region_short(row["region"], language), mechanic="city")
        elif row["layout"] in LAYOUT_SHORT:
            tag = Chip(display_label(LAYOUT_SHORT[row["layout"]], language))
        elif row["rating"] == "outstanding":
            tag = Chip(text("top", language), mechanic=league)
        elif row["rating"] in RATING_SHORT:
            tag = Chip(display_label(RATING_SHORT[row["rating"]], language))
        else:
            tag = None
        shown.append({"key": row["map"], "name": map_title(row["map"], language) or row["map"],
                      "value": row["value"], "value_label": text("pits", language, count=row["value"])
                      if row["value"] else "–", "tag": tag})
    return {"chips": chips, "note": note, "rows": shown, "mechanic": league, "clickable": clickable,
            "buttons": [(text("map_tips", language), "maps:tips", False)] if clickable else [],
            "status": status(entry, "location"), "statuses": statuses(book, language)}
