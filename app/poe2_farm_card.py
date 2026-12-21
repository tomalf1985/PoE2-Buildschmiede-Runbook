"""The card of the HUD's Farm tab (Fabi's choice of 20.12.2026): the chosen farming strategy at one glance.

Card C of Doku/Entwurf-Atlas-HUD-Karte with the ticks of B: the master as the eye-catcher with his four choices, the
pillars beside him as chips in their mechanic's colour (poe2_atlas_looks.MECHANIC_COLORS) and below them the steps of
a map with ticks: Verstehen (what is set once: the league nodes that count, the master), Kaufen (Waystone and Tablets,
per map) and Öffnen (where, with the regex for fitting Waystones). A click on the Tablets chip unfolds the Tablets
(TabletPanel): each one big as in the Map Device, the modifiers wanted, the price per tablet, Trade ↗ and the stash
search. poe2_farm_page puts the cards into the reader.

Grey is the ground, the website's blue only behind the current step, sand only on "Regex kopieren"; no frames or rings
in the card, chips instead of free text, game art wherever there is some. farm_view() reads a strategy without Tk.

The card reads the same data as the Atlas planner (layout B) and through the same functions: the targets' art
(targets[].art, poe2_atlas_strategy_ui.target_art), the league nodes that count with the pillar's sentence on each
(node_notes, poe2_farming_strategies.node_note), the market value of a tablet in its budget (tablet_costs,
tablet_budgets; in Chaos Orbs from one on, poe2_tablets.price_label), Trade and stash search of a tablet
(tablet_trade, tablet_search) and the Waystone regex with the wanted and avoided stats (waystone_search).
"""

from __future__ import annotations

from poe2_atlas_looks import (DISC, ICON_LIGHT, MECHANIC_COLORS, SAND, SAND_TEXT, SELECT, SELECT_LINE, TEXT_LIGHT,
                               LookCanvas, fit, linespace, mechanic_chip, measure)
from poe2_atlas_strategy_ui import target_art as strategy_target_art, text as planner_text
from poe2_atlas_tree import GOAL_BY_KEY
from poe2_build_art import build_icon
from poe2_farming_strategies import (ANY_TABLET, BUDGET_BONUS, UNIQUE_PREFIX, budget_trade, game_language,
                                     load_masters, load_rules, master_options, node_note, slot_name, tablet_budgets,
                                     tablet_costs, tablet_mods, tablet_search, tablet_trade, text as data_text,
                                     waystone_search)
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_tablets import fragment, load_tablets, mod_lines, price_label, price_span, tablet_art

MASTER_ART = "ui/atlas-masters/"  # the masters and their choices from the client (tools/import_atlas_master_art.py)
ATLAS_ART = "topics/atlas-tree-button.png"
WAYSTONE_ART = "topics/waystones.webp"
MAP_ART = "topics/area-jungle-ruins.webp"
TABLET_FALLBACK = "atlas/tablet-generic.webp"
OK_FILL, OK_TEXT = "#25321f", "#a8cf94"  # a done step and a ticked box: calm green, as the planner's verified chip
KEY_NODE_LIMIT = 2  # "die ~2 wirklich wichtigen Knoten" of the league tree (Fabi, 20.12.2026)
STEPS = ("understand", "buy", "open")
BUDGET_LEVELS = tuple(level for level, _bonus in BUDGET_BONUS)
PER_MAP = ("buy", "open")  # these ticks start again with every map

FLOW = {"de": ("Verstehen", "Kaufen", "Wegstein öffnen"), "hybrid": ("Verstehen", "Kaufen", "Waystone öffnen"),
        "en": ("Understand", "Buy", "Open Waystone")}
TEXT = {
    "low": ("wenig Budget", "Low Budget", "low budget"),
    "mid": ("mittleres Budget", "Mid Budget", "mid budget"),
    "high": ("viel Budget", "High Budget", "high budget"),
    "irradiated": ("bestrahlt", "Irradiated", "irradiated"),
    "waystone": ("T{tier}-Wegstein", "T{tier} Waystone", "T{tier} Waystone"),
    "any": ("beliebige Karten", "beliebige Maps", "any maps"),
    "city": ("Stadtkarten", "City Maps", "City maps"),
    "nodes": ("{count} Knoten", "{count} Nodes", "{count} nodes"),
    "tablets": ("{count} Tafeln", "{count} Tablets", "{count} tablets"),
    "choices": ("{count} Wahlen", "{count} Choices", "{count} choices"),
    "any_tablet": ("beliebige Tafel", "beliebiges Tablet", "any tablet"),
    "regex": ("Regex kopieren", "Regex kopieren", "Copy regex"),
    "copied": ("✓ Kopiert", "✓ Kopiert", "✓ Copied"),
    "copy": ("⧉ Suche kopieren", "⧉ Suche kopieren", "⧉ Copy search"),
    "trade": ("Trade ↗", "Trade ↗", "Trade ↗"),
    "required": ("Pflicht", "Pflicht", "Required"),
    "bonus": ("Bonus", "Bonus", "Bonus"),
    "running": ("Läuft · in der Karte", "Läuft · in der Map", "Running · in the map"),
    "ready": ("✓ Bereit", "✓ Bereit", "✓ Ready"),
    "tablets_title": ("Tafeln für diese Farm", "Tablets für diese Farm", "Tablets for this farm"),
    # What each step answers, beside its name (Fabi, 21.12.2026).
    "sub_understand": ("Welche Knoten, welcher Meister?", "Welche Nodes, welcher Master?", "Which nodes, which master?"),
    "sub_buy": ("Wegstein, Tafeln & Co.", "Waystone, Tablets & Co.", "Waystone, tablets & co."),
    "sub_open": ("Bestimmte Karten oder egal?", "Bestimmte Maps oder egal?", "Specific maps or any?"),
    "change": ("Strategie ändern ↗", "Strategie ändern ↗", "Change strategy ↗"),
    # The tablets' budgets (Fabi, 21.12.2026): the required modifier alone, one bonus besides, two.
    "level_low": ("Wenig", "Low", "Low"),
    "level_mid": ("Mittel", "Mid", "Mid"),
    "level_high": ("Viel", "High", "High"),
    "need_low": ("nur Pflicht-Mod", "nur Pflicht-Mod", "required mod only"),
    "need_mid": ("Pflicht + 1 Bonus", "Pflicht + 1 Bonus", "required + 1 bonus"),
    "need_high": ("Pflicht + 2 Bonus", "Pflicht + 2 Bonus", "required + 2 bonus"),
    "per_map": ("Tafeln je Karte, ohne Wegstein", "Tablets je Map, ohne Waystone", "tablets per map, Waystone aside"),
    "range_tip": ("Tafeln je Karte: von Wenig (nur Pflicht-Mod) bis Viel (Pflicht + 2 Bonus), ohne Wegstein. "
                  "Die Stufen wählst du unten bei den Tafeln.",
                  "Tablets je Map: von Low (nur Pflicht-Mod) bis High (Pflicht + 2 Bonus), ohne Waystone. "
                  "Die Stufe wählst du unten bei den Tablets.",
                  "Tablets per map: from Low (required mod only) to High (required + 2 bonus), Waystone aside. "
                  "Pick the level below with the tablets."),
    "budget_tip": ("Budget", "Budget", "Budget"),
    "choose": ("Strategie wählen ↗", "Strategie wählen ↗", "Choose a strategy ↗"),
    "empty_title": ("Noch keine Farm gewählt", "Noch keine Farm gewählt", "No farm chosen yet"),
    "empty": ("Wähle im Atlas-Planer eine Farming-Strategie, dann steht sie hier mit allem, was du je Karte brauchst.",
              "Wähle im Atlas-Planer eine Farming-Strategie, dann steht sie hier mit allem, was du je Map brauchst.",
              "Pick a farming strategy in the Atlas planner and it shows here with all you need per map."),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def master_art(master, face=False):
    return f"{MASTER_ART}{master}{'-face' if face else ''}.png"


def option_art(option):
    return f"{MASTER_ART}{option}-active.png"


def client_language(language):
    return "de" if language == "de" else "en"


def group_level(group, level):
    """The budget a group's tablet takes: the chosen one where it has it, else the nearest below."""
    levels = BUDGET_LEVELS[:BUDGET_LEVELS.index(level) + 1] if level in BUDGET_LEVELS else BUDGET_LEVELS[:1]
    return next((own for own in reversed(levels) if own in group["budgets"]), "low")


def group_value(group, level):
    """The market value of one tablet of the group in the budget; a budget nobody sells (no listings) takes the
    nearest one below that has a value, else the group's market value."""
    own = group_level(group, level)
    for lower in reversed(BUDGET_LEVELS[:BUDGET_LEVELS.index(own) + 1]):
        if (value := group["budgets"].get(lower)) is not None:
            return value
    return group["market"]


def price_chips(group, language, level="low", data=None):
    """The price of a group's tablet as the planner's Tablets board writes it: the market value of one tablet in the
    chosen budget (poe2_farming_strategies.tablet_budgets, else tablet_costs). The strategy's old limit is gone
    (Fabi, 21.12.2026: "das Limit 4c rausnehmen ist ja jetzt nicht mehr so"). Each chip is (label, mechanic, art,
    muted)."""
    chips = []
    value = group_value(group, level)
    if value is not None:
        key = "market_each" if group["count"] > 1 else "market_one"
        chips.append((planner_text(key, language, value=price_label(value, data)), None, None, False))
    return tuple(chips)


def tablet_groups(part, language, data=None):
    """The farm's Tablets per slot of the strategy: name, art, how many, the modifiers wanted (required and bonus,
    each (mod, line, label)), the market value of one tablet in each budget, the stash search and GGG's
    trade query. Trade and the stash search are the planner's (tablet_trade, tablet_search); a unique tablet is
    searched by its name, any tablet by its modifiers alone."""
    data = data or load_tablets()
    client = client_language(language)
    labels = {mod: data_text(value, language) for mod, value in part.get("labels", {}).items()}
    groups = []
    budgets = tablet_budgets(part, data)
    for index, (slot, (base, count, mods, extra), (_base, _count, value)) in enumerate(
            zip(part.get("slots", ()), tablet_mods(part), tablet_costs(part, data))):
        art_base = slot.get("tablet") or base
        known = art_base in data["bases"]
        unique = base.startswith(UNIQUE_PREFIX)
        required = [mod for mod in mods if mod in data["mods"]]
        bonus = [mod for mod in extra if mod in data["mods"] and mod not in required]

        def rows(found):
            return [(mod, " · ".join(mod_lines(mod, language, data)), labels.get(mod, "")) for mod in found]

        search = tablet_search(part, index, language, data)
        payload = tablet_trade(part, index, data)
        if unique:
            search = f'"{slot_name(slot, client, data).lower()}"'
        elif search is None:
            parts = [part_ for mod in required if (part_ := fragment(mod, client, data))]
            word = '"tafel"' if client == "de" else '"tablet"'
            search = f'{word} "{"|".join(parts)}"' if parts else word
            # As poe2_tablets.trade_payload, the alternative stat ids included.
            payload = budget_trade(part, index, 0, data)
        own = budgets[index] if index < len(budgets) else {}
        trades = {level: budget_trade(part, index, bonus, data) for level, bonus in BUDGET_BONUS if level in own}
        groups.append({
            "index": index, "base": base, "count": max(1, int(count)),
            "name": text("any_tablet", language) if base == ANY_TABLET else slot_name(slot, language, data),
            "art": tablet_art(art_base, data) if known else TABLET_FALLBACK,
            "color": art_base if art_base in MECHANIC_COLORS else None,
            "required": rows(required), "bonus": rows(bonus),
            "market": value,
            "search": search, "payload": payload, "budgets": own,
            "trades": {level: query for level, query in trades.items() if query is not None},
        })
    for group in groups:
        group["price"] = price_chips(group, language, data=data)
    return groups


def budget_total(groups, level):
    """What the farm's tablets with budgets cost per map in the budget, None while no value is known."""
    known = [value * group["count"] for group in groups
             if group["budgets"] and (value := group_value(group, level)) is not None]
    return sum(known) if known else None


def budget_options(groups, language, level, data=None):
    """The budgets the farm's tablets have: [(level, label with the total per map, chosen)]."""
    options = []
    for own in BUDGET_LEVELS:
        if any(own in group["budgets"] for group in groups):
            total = budget_total(groups, own)
            label = text(f"level_{own}", language)
            options.append((own, f"{label} · {price_label(total, data)}" if total else label, own == level))
    return options


def budget_range(groups):
    """(cheapest, dearest) of the farm's tablets per map over their budgets, None while unknown."""
    totals = [total for own in BUDGET_LEVELS if (total := budget_total(groups, own)) is not None]
    return (min(totals), max(totals)) if totals else None


def per_map_keys(entry):
    """The ticks of Kaufen and Öffnen: they start again with every map."""
    tablets = entry["pillars"].get("tablets", {}).get("slots", ())
    return {"waystone", "location", *(f"tablet:{index}" for index in range(len(tablets)))}


def per_map_key(key):
    """Whether a tick is one of Kaufen and Öffnen, of any strategy."""
    return key in ("waystone", "location") or key.startswith("tablet:")


def _key_nodes(tree, part, language):
    """(node, option) of the league tree that count most: those the pillar explains (node_notes) first, then the
    strategy's nodes and choices in their order; at most KEY_NODE_LIMIT."""
    found = [(ident, None) for ident in part.get("nodes", ()) if ident in tree.nodes]
    found += [(ident, option) for ident, option in part.get("choices", {}).items() if ident in tree.nodes and option]
    found.sort(key=lambda pick: not node_note(part, pick[0], language))
    return found[:KEY_NODE_LIMIT]


def _node_row(tree, part, ident, option, labels, language):
    node = tree.nodes[ident]
    name = tree.name(ident, language)
    game = game_language(language)
    lines = list(node.get("stats", {}).get(game) or node.get("stats", {}).get("en") or ())
    if option:
        chosen = labels.get(option) or tree.option_text(ident, option, language)
        name = f"{name}: {chosen}" if chosen else name
        lines = [tree.option_text(ident, option, language)] if not lines else lines
    note = node_note(part, ident, language) or (lines[0] if lines else "")
    art = f"atlas/tree/{node['icon']}" if "icon" in node else ""
    return {"key": f"node:{ident}", "art": art, "name": name, "note": note, "chips": (),
            "tip": (tree.name(ident, language), "\n".join(lines), art)}


def farm_view(entry, tree, language, *, checks=(), in_map=False, folded=None, tablets_open=False, data=None,
              masters=None, rules=None, copied="", steps_folded=(), budget_level=None):
    """What the card shows for a strategy (poe2_farming_strategies) in the language: no Tk needed.

    checks are the ticked rows of this strategy; in a map the steps of the map count as done and the card folds,
    unless folded says otherwise. steps_folded are the steps folded by hand (STEPS), budget_level the tablets' budget
    picked below them (BUDGET_LEVELS; else the strategy's own). A row's chips are (label, mechanic, art, muted)."""
    data = data or load_tablets()
    masters = masters or load_masters()
    rules = rules or load_rules()
    game = game_language(language)
    pillars = entry["pillars"]
    checks = set(checks)

    # The master and his choices: the hero.
    part = pillars["master"]
    master = part["master"]
    known = master_options(masters)
    options = [(known[ident][1]["name"][game], option_art(ident),
                "\n".join(known[ident][1].get("stats", {}).get(game, ()))) for ident in part.get("options", ())
               if ident in known]
    waystone = pillars["waystone"]
    # A Waystone the master's choice irradiates is bought as any (Fabi, 21.12.2026: "T16 ist halt T16 und Irradiated
    # kommt über Doryani"): the choice says so, not the Waystone.
    by_master = waystone.get("irradiated_by") if waystone.get("irradiated_by") in part.get("options", ()) else None
    if by_master:
        options = [(f"{name} ({text('irradiated', language)})" if ident == by_master else name, art, lines)
                   for ident, (name, art, lines) in zip([ident for ident in part.get("options", ()) if ident in known],
                                                        options)]
    master_color = MECHANIC_COLORS.get(master.casefold(), ICON_LIGHT)
    title_of = next((row["name"][game] for row in masters.get("masters", ()) if row["id"] == master), master)

    # The pillars as chips (key, label, mechanic, art, square art).
    atlas = pillars["atlas_tree"]
    goal = GOAL_BY_KEY.get(atlas.get("goal") or "")
    atlas_label = display_label(goal.labels, language) if goal is not None else \
        text("nodes", language, count=len(atlas.get("nodes", ())) + len(atlas.get("choices", {})))
    league = pillars["league_tree"]
    league_key = league.get("tree") if league.get("tree") in tree.trees else None
    labels = {key: data_text(value, language) for key, value in league.get("labels", {}).items()}
    first = next(((ident, option) for ident, option in league.get("choices", {}).items()
                  if option and ident in tree.nodes), None)
    league_label = (labels.get(first[1]) or tree.option_text(*first, language)) if first else \
        (tree.tree_name(league_key, language) if league_key else "")
    league_art = f"atlas/tree/{tree.nodes[first[0]]['icon']}" if first and "icon" in tree.nodes[first[0]] else None
    irradiated = waystone.get("irradiated") in ("preferred", "required") and not by_master
    tablets = pillars["tablets"]
    groups = tablet_groups(tablets, language, data)
    budget = entry.get("budget")
    level = budget_level if budget_level in BUDGET_LEVELS else budget if budget in BUDGET_LEVELS else "low"
    for group in groups:
        group["level"] = group_level(group, level)
        group["price"] = price_chips(group, language, level, data)
    total = sum(group["count"] for group in groups)
    if len(groups) == 1:
        tablet_label = f"{groups[0]['count']}× {groups[0]['name']}"
    else:
        tablet_label = text("tablets", language, count=total)
    tablet_color = next((group["color"] for group in groups if group["color"]), None)
    location = pillars["location"]
    value = location.get("value")
    kind = location.get("kind", "any")
    location_label = data_text(value, language) if isinstance(value, dict) else value or \
        text(kind if kind in ("any", "city") else "any", language)
    chips = [("atlas_tree", atlas_label, None, ATLAS_ART, False)]
    if league_label:
        chips.append(("league_tree", league_label, league_key, league_art or ATLAS_ART, False))
    chips.append(("waystone", " · ".join(filter(None, (f"T{waystone.get('tier', 16)}",
                                                       text("irradiated", language) if irradiated else ""))),
                  "irradiated" if irradiated else None, WAYSTONE_ART, True))
    if groups:
        chips.append(("tablets", f"{tablet_label} {'▾' if tablets_open else '▸'}", tablet_color,
                      groups[0]["art"], True))
    chips.append(("location", location_label, None, MAP_ART, False))

    # The steps of a map with their rows.
    understand = [_node_row(tree, league, ident, option, labels, language)
                  for ident, option in _key_nodes(tree, league, language)]
    understand.append({"key": "master", "art": master_art(master, face=True),
                       "name": f"{master} · {text('choices', language, count=len(options))}",
                       "note": " · ".join(name for name, _, _ in options), "chips": (),
                       "tip": (title_of, "\n".join(name for name, _, _ in options), master_art(master, face=True))})
    hint = waystone.get("hint")
    buy = [{"key": "waystone", "art": WAYSTONE_ART, "name": text("waystone", language, tier=waystone.get("tier", 16)),
            "note": data_text(hint, language) if isinstance(hint, dict) else "",
            "chips": ((text("irradiated", language), "irradiated", None, False),) if irradiated else ()}]
    for group in groups:
        buy.append({"key": f"tablet:{group['index']}", "art": group["art"], "name": group["name"], "note": "",
                    "chips": group["price"], "badge": f"×{group['count']}" if group["count"] > 1 else "",
                    "color": group["color"], "toggle": True})
    regex = waystone_search(waystone, language, rules)
    open_rows = [{"key": "location", "art": MAP_ART, "name": location_label, "note": "", "chips": (),
                  "action": text("copied" if copied == "regex" else "regex", language)}]
    flow = FLOW.get(language, FLOW["hybrid"])
    steps = []
    for key, label, rows in zip(STEPS, flow, (understand, buy, open_rows)):
        for row in rows:
            row["checked"] = row["key"] in checks or (in_map and key in PER_MAP)
        steps.append({"key": key, "label": label, "sub": text(f"sub_{key}", language), "rows": rows,
                      "done": all(row["checked"] for row in rows), "folded": key in steps_folded,
                      "ticked": f"{sum(row['checked'] for row in rows)}/{len(rows)}"})
    current = next((index for index, step in enumerate(steps) if not step["done"]), None)
    for index, step in enumerate(steps):
        step["state"] = "done" if step["done"] else "now" if index == current else "open"
    if in_map:
        status = text("running", language)
    elif current is not None:
        status = f"{current + 1} · {steps[current]['label']}"
    else:
        status = text("ready", language)

    # The budget with what the tablets cost per map from the cheapest budget to the dearest (Fabi, 21.12.2026).
    spread = budget_range(groups)
    budget_label = text(budget, language) if budget in ("low", "mid", "high") else ""
    if budget_label and spread:
        low, high = spread
        span = price_span(low, high, data)
        budget_label += " · " + (span if "–" in span else f"≈ {span}")
    options_ = budget_options(groups, language, level, data)
    return {
        "id": entry["id"], "title": data_text(entry["title"], language),
        "budget": budget_label, "budget_tip": text("range_tip", language) if spread else "",
        "budget_level": level, "budget_options": options_,
        "budget_need": " · ".join((text(f"need_{level}", language), text("per_map", language))) if options_ else "",
        "change": text("change", language),
        "targets": [(data_text(target, game), art) for target, art in
                    zip(entry.get("goal", {}).get("targets", ()), strategy_target_art(entry))],
        "master": master, "master_title": title_of, "master_color": master_color,
        "master_art": master_art(master), "master_face": master_art(master, face=True), "options": options,
        "chips": chips, "steps": steps, "current": current, "status": status, "in_map": in_map,
        "folded": in_map if folded is None else bool(folded), "tablets_open": tablets_open,
        "groups": groups, "regex": regex, "league": league_key, "language": language,
    }


# Drawing ----------------------------------------------------------------------------------------------------------
class _FarmCanvas(LookCanvas):
    """The shared parts of the Farm cards: chips, art in a dark disc, the card's surface and hover tips."""

    def __init__(self, parent, *, ground, card, line, text, muted, px, font, on=None, height=160):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(height))
        self.card, self.line, self.text_color, self.muted = card, line, text, muted
        self.on = dict(on or {})
        self.tips = []  # (x0, y0, x1, y1, key, title, summary, art)

    def act(self, tag, name, *args):
        command = self.on.get(name)
        if command:
            self.click(tag, lambda: command(*args))

    def tip(self, box, key, title, summary="", art=None):
        if title:
            self.tips.append((*box, key, title, summary, art))

    def tip_at(self, x, y):
        """The hover of what lies under the pointer: (key, (title, summary, None, art)), else None."""
        for x0, y0, x1, y1, key, title, summary, art in reversed(self.tips):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return key, (title, summary, None, art)
        return None

    def chip_width(self, label, *, art=False, font=None, height=None):
        px = self.px
        font = font or self.font(9, "bold")
        height = height or linespace(self, font) + px(8)
        return measure(self, font, label) + px(18) + ((height - px(6)) + px(3) if art else 0)

    def chip(self, x, y, label, *, color=None, art=None, font=None, height=None, square=False, surface=None,
             fill=None, ink=None, tags=()):
        """A chip from x with its top at y, tinted in its mechanic's colour; returns its width."""
        px, paint = self.px, self.paint
        surface = surface or self.card
        font = font or self.font(9, "bold")
        height = height or linespace(self, font) + px(8)
        icon = height - px(6) if art else 0
        width = self.chip_width(label, art=bool(art), font=font, height=height)
        if fill is None:
            fill, ink_ = mechanic_chip(color, surface) if color else (mix_color(surface, "#ffffff", .07),
                                                                      self.text_color)
            ink = ink or ink_
        paint.box(x, y, x + width, y + height, height // 2, fill, over=surface, tags=tags)
        left = x + px(9)
        if art:
            paint.image(build_icon(self, art, icon, circle=not square), x + px(3) + icon / 2, y + height / 2,
                        tags=tags)
            left = x + px(3) + icon + px(4)
        self.create_text(left, y + height / 2, text=label, anchor="w", fill=ink or self.text_color, font=font,
                         tags=tags)
        return width

    def art_disc(self, ref, x, y, size, *, surface=None, zoom=1.0, tags=()):
        """Game art in a dark disc, without a ring."""
        self.paint.disc(x, y, size, DISC, over=surface or self.card, tags=tags)
        inner = size - max(2, size // 9) - 2
        if ref:
            self.paint.image(build_icon(self, ref, round(inner), circle=True, zoom=zoom, limit=224), x, y, tags=tags)

    def badge(self, x, y, label, fill, *, surface=None, tags=()):
        px = self.px
        font = self.font(7, "bold")
        size = max(px(17), measure(self, font, label) + px(8))
        self.paint.box(x - size / 2, y - px(17) / 2, x + size / 2, y + px(17) / 2, px(17) // 2, fill,
                       over=surface or self.card, tags=tags)
        self.create_text(x, y, text=label, fill=TEXT_LIGHT, font=font, tags=tags)

    def backdrop(self, width, bottom, tags=()):
        self.paint.box(0, 0, width, bottom, self.px(10), self.card, self.line, tags=("backdrop", *tags))
        self.tag_lower("backdrop")

    def round_button(self, x, y, glyph, tag, size=None):
        size = size or self.px(24)
        self.paint.disc(x, y, size, mix_color(self.card, "#ffffff", .07), over=self.card, tags=(tag,))
        self.create_text(x, y, text=glyph, fill=self.text_color, font=self.font(9, "bold"), tags=(tag,))

    def pill(self, right, middle, label, tag, *, fill, ink, surface=None, font=None):
        """A round button ending at right, centred on middle; returns its width."""
        px = self.px
        font = font or self.font(9, "bold")
        height = linespace(self, font) + px(12)
        width = measure(self, font, label) + px(26)
        self.paint.box(right - width, middle - height / 2, right, middle + height / 2, height // 2, fill,
                       over=surface or self.card, tags=(tag,))
        self.create_text(right - width / 2, middle, text=label, fill=ink, font=font, tags=(tag,))
        return width


class FarmCard(_FarmCanvas):
    """C with the ticks of B: the master with his choices, the title, the targets and the pillar chips beside him,
    the steps of a map below; folded one line with the step one is at."""

    def __init__(self, parent, **values):
        super().__init__(parent, **values)
        self.view = None

    def show(self, view):
        self.view = view
        self.draw()

    def render(self, width):
        view, px = self.view, self.px
        self.tips = []
        if view is None:
            return 1
        pad = px(12)
        if view["folded"]:
            return self._folded(width, pad)
        hero = px(96) if width < px(440) else px(112)
        hero_bottom = self._hero(pad, hero)
        left, right = pad + hero + px(14), width - pad
        fold = px(24)
        title_font = self.font(12, "bold")
        title = self.create_text(left, pad, text=view["title"], anchor="nw", fill=TEXT_LIGHT, font=title_font,
                                 width=max(px(40), right - fold - px(6) - left), tags=("title",))
        self.round_button(right - fold / 2, pad + linespace(self, title_font) / 2, "▾", "fold", fold)
        self.act("fold", "fold")
        y = self.bbox(title)[3] + px(4)
        # The targets as game art with the budget beside them.
        icon = px(22)
        x = left
        for name, art in view["targets"]:
            if not art:
                continue
            if x + icon > right:
                x, y = left, y + icon + px(4)
            self.paint.image(build_icon(self, art, icon), x + icon / 2, y + icon / 2)
            self.tip((x, y, x + icon, y + icon), f"farm-target:{name}", name, "", art)
            x += icon + px(3)
        if view["budget"]:
            chip_h = linespace(self, self.font(9, "bold")) + px(8)
            gap = px(6) if x > left else 0
            label = fit(self, self.font(9, "bold"), view["budget"], right - left - px(18))
            if x + gap + self.chip_width(label) > right:
                x, y, gap = left, y + icon + px(4), 0
            top = y + icon / 2 - chip_h / 2
            chip = self.chip(x + gap, top, label)
            self.tip((x + gap, top, x + gap + chip, top + chip_h), "farm-budget", view["budget"],
                     view.get("budget_tip", ""))
            x += 1
        if x > left:
            y += icon + px(8)
        # The pillars as chips in their mechanic's colour; a click on the Tablets unfolds them.
        font = self.font(9, "bold")
        height = linespace(self, font) + px(10)
        x = left
        for key, label, color, art, square in view["chips"]:
            label = fit(self, font, label, right - left - height - px(24))
            chip = self.chip_width(label, art=True, font=font, height=height)
            if x > left and x + chip > right:
                x, y = left, y + height + px(6)
            tag = f"pillar:{key}"
            self.chip(x, y, label, color=color, art=art, font=font, height=height, square=square, tags=(tag,))
            # The Tablets chip unfolds the Tablets and goes there (Fabi, 21.12.2026: else one clicks and clicks).
            self.act(tag, "show_tablets" if key == "tablets" else "pillar", *(() if key == "tablets" else (key,)))
            x += chip + px(6)
        y = max(y + height, hero_bottom) + px(14)
        y = self._steps(width, pad, y)
        # Back into the Atlas planner's strategies (Fabi, 21.12.2026: "ein Strategie ändern Button").
        font = self.font(9, "bold")
        middle = y + (linespace(self, font) + px(12)) / 2
        self.pill(width - pad, middle, view["change"], "change", fill=mix_color(self.card, "#ffffff", .07),
                  ink=self.text_color, font=font)
        self.act("change", "change")
        bottom = middle + (linespace(self, font) + px(12)) / 2 + pad
        self.backdrop(width, bottom)
        return bottom

    def _hero(self, pad, hero):
        """The master from the game, round, his name as a chip in his colour and his choices below; returns the
        bottom."""
        view, px = self.view, self.px
        x = y = pad
        tag = ("pillar:master",)
        self.paint.image(build_icon(self, view["master_art"], hero, circle=True, zoom=1.16, limit=224),
                         x + hero / 2, y + hero / 2, tags=tag)
        self.tip((x, y, x + hero, y + hero), "farm-master", view["master_title"],
                 "\n".join(name for name, _, _ in view["options"]), view["master_face"])
        font = self.font(9, "bold")
        name_w = measure(self, font, view["master"]) + px(16)
        name_h = linespace(self, font) + px(4)
        middle = y + hero - name_h / 2 + px(2)
        fill, ink = mechanic_chip(view["master"].casefold(), self.card)
        self.paint.box(x + hero / 2 - name_w / 2, middle - name_h / 2, x + hero / 2 + name_w / 2, middle + name_h / 2,
                       name_h // 2, fill, over=self.card, tags=tag)
        self.create_text(x + hero / 2, middle, text=view["master"], fill=ink, font=font, tags=tag)
        self.act("pillar:master", "pillar", "master")
        bottom = middle + name_h / 2
        options = view["options"][:4]
        if options:
            gap = px(4)
            small = (hero - 3 * gap) / 4
            top = bottom + px(8)
            for number, (name, art, lines) in enumerate(options):
                left = x + number * (small + gap)
                self.paint.image(build_icon(self, art, round(small), limit=124), left + small / 2, top + small / 2,
                                 tags=tag)
                self.tip((left, top, left + small, top + small), f"farm-option:{number}", name, lines, art)
            bottom = top + small
        return bottom

    def _steps(self, width, pad, y):
        px = self.px
        for index, step in enumerate(self.view["steps"]):
            top = y
            surface = SELECT if step["state"] == "now" else self.card
            y = self._step_head(width, pad, y + (px(6) if surface == SELECT else 0), index, step, surface)
            for row in () if step["folded"] else step["rows"]:
                y = self._check_row(width, pad, y, row, surface)
            if surface == SELECT:
                # The step one is at on the website's blue, the only blue of the card.
                tag = f"now:{index}"
                self.paint.box(px(6), top, width - px(6), y + px(2), px(8), SELECT, over=self.card, tags=(tag,))
                self.tag_lower(tag)
                y += px(4)
            y += px(8)
        return y

    def _step_head(self, width, pad, y, index, step, surface):
        """The step's number (a click ticks all its rows), its name with what it answers and the fold at the right:
        a click on the name folds the step (Fabi, 21.12.2026: "einzeln auf und zu klappen")."""
        px = self.px
        font = self.font(10, "bold")
        height = linespace(self, font)
        tag = f"step:{index}"
        fold = f"stepfold:{index}"
        size = px(20)
        state = step["state"]
        if state == "done":
            fill, ink, glyph = OK_FILL, OK_TEXT, "✓"
        elif state == "now":
            fill, ink, glyph = SELECT_LINE, TEXT_LIGHT, str(index + 1)
        else:
            fill, ink, glyph = mix_color(surface, "#ffffff", .1), self.muted, str(index + 1)
        self.paint.disc(pad + px(10), y + height / 2, size, fill, over=surface, tags=(tag,))
        self.create_text(pad + px(10), y + height / 2, text=glyph, fill=ink, font=self.font(8, "bold"), tags=(tag,))
        self.act(tag, "step", index)
        middle = y + height / 2
        right = width - pad - px(4)
        self.create_rectangle(pad + px(22), y - px(3), right, y + height + px(3), fill="", outline="", tags=(fold,))
        label = self.create_text(pad + px(26), middle, text=step["label"], anchor="w", font=font, tags=(fold,),
                                 fill=TEXT_LIGHT if state != "open" else self.text_color)
        arrow = self.create_text(right, middle, text="▸" if step["folded"] else "▾", anchor="e", fill=self.muted,
                                 font=self.font(9, "bold"), tags=(fold,))
        end = self.bbox(arrow)[0] - px(8)
        if step["folded"]:
            count = self.create_text(end, middle, text=step["ticked"], anchor="e", fill=self.muted,
                                     font=self.font(8, "bold"), tags=(fold,))
            end = self.bbox(count)[0] - px(8)
        left = self.bbox(label)[2] + px(8)
        sub_font = self.font(9)
        if step.get("sub") and end - left > px(40):
            self.create_text(left, middle, text=fit(self, sub_font, step["sub"], end - left), anchor="w",
                             fill=self.muted, font=sub_font, tags=(fold,))
        self.act(fold, "fold_step", step["key"])
        return y + height + px(6)

    def _check_row(self, width, pad, y, row, surface):
        """A tick, the row's art, its name with its chips and the note below; the regex button at the right."""
        px = self.px
        size, box = px(30), px(18)
        left = pad + px(26)
        text_x = left + size + px(10)
        right = width - pad - px(4)
        name_font, note_font, chip_font = self.font(10, "bold"), self.font(9), self.font(9, "bold")
        action = row.get("action")
        action_font = self.font(9, "bold")
        action_w = measure(self, action_font, action) + px(26) if action else 0
        room = max(px(60), right - text_x - (action_w + px(8) if action_w else 0))
        tag = f"row:{row['key']}"
        ink = self.muted if row["checked"] else TEXT_LIGHT
        texts = f"text:{row['key']}"
        name = self.create_text(text_x, y, text=row["name"], anchor="nw", fill=ink, font=name_font, width=room,
                                tags=(tag, texts))
        x0, y0, x1, y1 = self.bbox(name)
        chip_h = linespace(self, chip_font) + px(6)
        widths = [self.chip_width(label, art=bool(art), font=chip_font, height=chip_h)
                  for label, _, art, _muted in row["chips"]]
        inline = row["chips"] and x1 + px(8) + sum(widths) + px(6) * (len(widths) - 1) <= text_x + room
        bottom = y1
        x = x1 + px(8) if inline else text_x
        chip_y = (y0 + y1) / 2 - chip_h / 2 if inline else y1 + px(3)
        for (label, color, art, muted), chip in zip(row["chips"], widths):
            if not inline and x > text_x and x + chip > text_x + room:
                x, chip_y = text_x, chip_y + chip_h + px(4)
            # A muted chip stays quiet, as on the planner's Tablets board.
            quiet = {"fill": mix_color(surface, "#ffffff", .04), "ink": self.muted} if muted else {}
            self.chip(x, chip_y, label, color=color, art=art, font=chip_font, height=chip_h, square=True,
                      surface=surface, tags=(texts,), **quiet)
            bottom = max(bottom, chip_y + chip_h)
            x += chip + px(6)
        if row.get("note"):
            note = self.create_text(text_x, bottom + px(1), text=row["note"], anchor="nw", fill=self.muted,
                                    font=note_font, width=room, tags=(tag, texts))
            bottom = self.bbox(note)[3]
        block = max(size, bottom - y)
        if bottom - y < size:
            self.move(texts, 0, (size - (bottom - y)) / 2)
        middle = y + block / 2
        check = f"check:{row['key']}"
        fill = OK_FILL if row["checked"] else mix_color(surface, "#ffffff", .1)
        self.paint.box(pad + px(10) - box / 2, middle - box / 2, pad + px(10) + box / 2, middle + box / 2, px(5),
                       fill, over=surface, tags=(check,))
        if row["checked"]:
            self.create_text(pad + px(10), middle, text="✓", fill=OK_TEXT, font=self.font(8, "bold"), tags=(check,))
        self.act(check, "check", row["key"])
        self.art_disc(row["art"], left + size / 2, middle, size, surface=surface, tags=(tag,))
        if row.get("badge"):
            color = MECHANIC_COLORS.get(row.get("color") or "", ICON_LIGHT)
            self.badge(left + size - px(3), middle + size / 2 - px(4), row["badge"], mix_color(surface, color, .45),
                       surface=surface, tags=(tag,))
        if row.get("toggle"):
            self.act(tag, "tablets")
        if action:
            self.pill(right + px(4), middle, action, "regex", fill=SAND, ink=SAND_TEXT, surface=surface,
                      font=action_font)
            self.act("regex", "regex")
        if row.get("tip"):
            title, summary, art = row["tip"]
            self.tip((left, middle - size / 2, left + size, middle + size / 2), f"farm-{row['key']}", title, summary,
                     art)
        return y + block + px(6)

    def _folded(self, width, pad):
        """One line: the master's face, the title, the step one is at and the button that opens the card."""
        view, px = self.view, self.px
        row = px(30)
        middle = pad + row / 2
        fold = px(24)
        self.art_disc(view["master_face"], pad + row / 2, middle, row, tags=("fold",))
        self.round_button(width - pad - fold / 2, middle, "▸", "fold", fold)
        status = view["status"]
        font = self.font(9, "bold")
        now = view["current"] is not None and not view["in_map"]
        status_w = self.pill(width - pad - fold - px(8), middle, status, "fold",
                             fill=SELECT if now else mix_color(self.card, "#ffffff", .07),
                             ink=TEXT_LIGHT if now else self.text_color, font=font)
        left = pad + row + px(10)
        title_font = self.font(11, "bold")
        room = width - pad - fold - px(8) - status_w - px(10) - left
        self.create_text(left, middle, text=fit(self, title_font, view["title"], max(px(20), room)), anchor="w",
                         fill=TEXT_LIGHT, font=title_font, tags=("fold",))
        self.act("fold", "fold")
        bottom = pad + row + pad
        self.backdrop(width, bottom, tags=("fold",))
        return bottom


class TabletPanel(_FarmCanvas):
    """The farm's Tablets, unfolded by the Tablets chip (Fabi, 20.12.2026: "dann werden mir die 3 Tablets angezeigt,
    mit den Modifiern, die ich haben möchte"): each tablet big as in the Map Device, then per kind the modifiers
    wanted (required on its mechanic's colour, bonus plain), what one tablet may cost, Trade ↗ and the stash search."""

    def __init__(self, parent, **values):
        super().__init__(parent, height=180, **values)
        self.groups, self.title, self.texts, self.copied = (), "", {}, ""
        self.options, self.need = (), ""

    def show(self, groups, title, texts, copied="", options=(), need=""):
        """texts: required, bonus, trade, copy, copied. options are the budgets (budget_options) and need what the
        chosen one asks of a tablet."""
        self.groups, self.title, self.texts, self.copied = tuple(groups), title, dict(texts), copied
        self.options, self.need = tuple(options), need
        self.draw()

    def render(self, width):
        px = self.px
        self.tips = []
        if not self.groups:
            return 1
        pad = px(12)
        close = px(22)
        title_font = self.font(11, "bold")
        self.create_text(pad, pad + close / 2, text=fit(self, title_font, self.title, width - 2 * pad - close - px(6)),
                         anchor="w", fill=TEXT_LIGHT, font=title_font)
        self.round_button(width - pad - close / 2, pad + close / 2, "×", "close", close)
        self.act("close", "tablets")
        y = pad + close + px(10)
        # Every tablet as in the Map Device: one picture per tablet over the width, numbered.
        shown = [group for group in self.groups for _ in range(group["count"])]
        cell = (width - 2 * pad) / max(1, len(shown))
        size = max(px(36), min(px(64), cell - px(12)))
        for number, group in enumerate(shown, 1):
            x = pad + cell * (number - .5)
            middle = y + size / 2
            self.art_disc(group["art"], x, middle, size)
            badge = px(18)
            self.paint.badge(x - size / 2 + badge / 2, y + badge / 2, badge, mix_color(self.card, "#ffffff", .28),
                             str(number), self.font(8, "bold"), color=TEXT_LIGHT, ground=self.card, over=self.card)
            self.tip((x - size / 2, y, x + size / 2, y + size), f"farm-tablet:{number}", group["name"],
                     "\n".join(line for _, line, _ in group["required"]), group["art"])
        y += size + px(12)
        if self.options:
            y = self._budgets(width, pad, y) + px(12)
        for group in self.groups:
            y = self._group(width, pad, y, group) + px(10)
        bottom = y - px(10) + pad
        self.backdrop(width, bottom)
        return bottom

    def _budgets(self, width, pad, y):
        """The tablets' budgets side by side with what they cost per map, the chosen one blue (Fabi, 21.12.2026: Low
        the required modifier alone, Mid one bonus besides, High two); below, what the chosen one asks. Each budget
        is one of equal fields with its name over its price, so the three stay in one row in the narrow HUD."""
        px = self.px
        font, small = self.font(9, "bold"), self.font(9)
        height = linespace(self, font) + linespace(self, small) + px(12)
        gap = px(6)
        count = max(1, len(self.options))
        field = (width - 2 * pad - gap * (count - 1)) / count
        x = pad
        for level, label, chosen in self.options:
            name, _, price = label.partition(" · ")
            tag = f"budget:{level}"
            fill = SELECT if chosen else mix_color(self.card, "#ffffff", .07)
            self.paint.box(x, y, x + field, y + height, px(10), fill, over=self.card, tags=(tag,))
            middle = x + field / 2
            top = y + px(6)
            self.create_text(middle, top, text=fit(self, font, name, field - px(12)), anchor="n",
                             fill=TEXT_LIGHT if chosen else self.text_color, font=font, tags=(tag,))
            if price:
                self.create_text(middle, top + linespace(self, font), text=fit(self, small, price, field - px(12)),
                                 anchor="n", fill=TEXT_LIGHT if chosen else self.muted, font=small, tags=(tag,))
            self.act(tag, "budget", level)
            x += field + gap
        y += height
        if self.need:
            note = self.create_text(pad, y + px(5), text=self.need, anchor="nw", fill=self.muted, font=self.font(9),
                                    width=width - 2 * pad)
            y = self.bbox(note)[3]
        return y

    def _group(self, width, pad, y, group):
        px = self.px
        font, small, tiny = self.font(10, "bold"), self.font(9), self.font(8, "bold")
        name = f"{group['count']}× {group['name']}" if group["count"] > 1 else group["name"]
        head = self.create_text(pad, y, text=name, anchor="nw", fill=TEXT_LIGHT, font=font,
                                width=width - 2 * pad)
        x0, y0, x1, y1 = self.bbox(head)
        # The market value of one tablet: beside the name while it fits, else below.
        chip_h = linespace(self, small) + px(6)
        widths = [self.chip_width(label, font=small, height=chip_h) for label, _, _, _ in group["price"]]
        inline = x1 + px(8) + sum(widths) + px(6) * max(0, len(widths) - 1) <= width - pad
        x = x1 + px(8) if inline else pad
        chip_y = (y0 + y1) / 2 - chip_h / 2 if inline else y1 + px(4)
        for (label, _color, _art, muted), chip in zip(group["price"], widths):
            if not inline and x > pad and x + chip > width - pad:
                x, chip_y = pad, chip_y + chip_h + px(4)
            quiet = {"fill": mix_color(self.card, "#ffffff", .04), "ink": self.muted} if muted else {}
            self.chip(x, chip_y, label, font=small, height=chip_h, **quiet)
            x += chip + px(6)
            y1 = max(y1, chip_y + chip_h)
        y = y1 + px(6)
        color = group["color"]
        for required, rows in ((True, group["required"]), (False, group["bonus"])):
            for mod, line, label in rows:
                side = self.texts["required" if required else "bonus"]
                chip = measure(self, tiny, side) + px(12)
                text_left = pad + px(10) + chip + px(8)
                text_right = width - pad - px(10)
                body = self.create_text(text_left, y + px(7), text=line, anchor="nw", width=text_right - text_left,
                                        fill=self.text_color if required else self.muted, font=small)
                bottom = self.bbox(body)[3] + px(7)
                if required and color:
                    fill, ink = mechanic_chip(color, self.card)
                else:
                    fill, ink = mix_color(self.card, "#ffffff", .04), self.muted
                tag = f"mod:{group['index']}:{mod}"
                self.paint.box(pad, y, width - pad, bottom, px(7), fill, over=self.card, tags=(tag,))
                self.tag_lower(tag)
                middle = y + px(7) + linespace(self, small) / 2
                self.paint.box(pad + px(8), middle - px(8.5), pad + px(8) + chip, middle + px(8.5), px(8),
                               mix_color(fill, "#ffffff", .08), over=fill)
                self.create_text(pad + px(8) + chip / 2, middle, text=side, fill=ink if required else self.muted,
                                 font=tiny)
                self.tag_raise(body)
                y = bottom + px(4)
        # Trade and the stash search as the Map Device's buttons.
        height, gap = px(28), px(8)
        x = pad
        buttons = []
        if group.get("trades", {}).get(group.get("level")) or group["payload"] is not None:
            buttons.append((f"trade:{group['index']}", self.texts["trade"], "trade"))
        if group["search"]:
            copied = self.copied == f"copy:{group['index']}"
            buttons.append((f"copy:{group['index']}", self.texts["copied" if copied else "copy"], "copy"))
        y += px(4)
        for tag, label, action in buttons:
            chip = measure(self, self.font(9, "bold"), label) + px(24)
            if x > pad and x + chip > width - pad:
                x, y = pad, y + height + gap
            self.paint.box(x, y, x + chip, y + height, height // 2, mix_color(self.card, "#ffffff", .08),
                           over=self.card, tags=(tag,))
            self.create_text(x + chip / 2, y + height / 2, text=label, fill=self.text_color, font=self.font(9, "bold"),
                             tags=(tag,))
            self.act(tag, action, group["index"])
            x += chip + gap
        return y + (height if buttons else 0)


class EmptyFarm(_FarmCanvas):
    """No farm chosen yet: what the tab shows then, and the way into the Atlas planner's strategies."""

    def __init__(self, parent, **values):
        super().__init__(parent, height=120, **values)
        self.content = None

    def show(self, title, body, button, art=None, fill=SELECT):
        self.content = (title, body, button, art, fill)
        self.draw()

    def render(self, width):
        if self.content is None:
            return 1
        px = self.px
        title, body, button, art, fill = self.content
        pad, size = px(14), px(48)
        self.art_disc(art or TABLET_FALLBACK, pad + size / 2, pad + size / 2, size)
        left = pad + size + px(12)
        room = width - left - pad
        heading = self.create_text(left, pad, text=title, anchor="nw", width=room, fill=TEXT_LIGHT,
                                   font=self.font(11, "bold"))
        y = self.bbox(heading)[3] + px(4)
        note = self.create_text(left, y, text=body, anchor="nw", width=room, fill=self.muted, font=self.font(9))
        y = max(self.bbox(note)[3], pad + size) + px(12)
        font = self.font(10, "bold")
        height = linespace(self, font) + px(14)
        label = fit(self, font, button, width - 2 * pad - px(26))
        self.pill(pad + measure(self, font, label) + px(26), y + height / 2, label, "choose", fill=fill,
                  ink=TEXT_LIGHT, font=font)
        self.act("choose", "choose")
        bottom = y + height + pad
        self.backdrop(width, bottom)
        return bottom
