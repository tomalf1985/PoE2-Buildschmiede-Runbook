"""The Map Device strip of design D: the tablets for the shown Atlas goal in one narrow strip.

It stands in the Atlas planner above the trees, on the HUD's Atlas tree page and on top of the Map Device page: the
slots as round tablet pictures (the fourth one only for City maps), what goes in them, the tablet nodes of the own
tree and the stash search, the trade link and the way on. A click on a slot shows its starred modifiers below.

The HUD's Map Device page shows the strip compact (Fabi, 18.12.2026: only what is set, configured in the Atlas
planner; the Atlas tree page shows no tablets): the tablet pictures over the width without the line beside them and
without the chips. The hover over a tablet shows its game card: its modifiers in the game's blue, the ones that count
for the goal marked when not all of them do, one line why, what it costs and, only when something does not work,
what is missing. A click shows our description of it under the strip (slot_content, TabletCard).

With a farming strategy chosen in the Atlas planner its Tablets pillar decides what the slots carry, which modifiers
count (★) and what the tablets cost, as on the planner's Tablets board (device_setup); else the goal's tablet plan.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import SimpleNamespace

from poe2_atlas_looks import (ICON_LIGHT, SELECT, SELECT_LINE, STATUS_COLORS, TEXT_LIGHT, LookCanvas, fit, measure,
                               wrap_lines)
from poe2_atlas_tree import GOAL_BY_KEY
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_tablets import (CITY_PENALTY, RARE_NODES, REGULAR_SLOTS, base_name, base_value, load_tablets, market_value,
                          mod_lines, mods_of, needs_rare, own_stars, price_label, sought_after, stash_search, summary,
                          tablet_art, text as tablet_text, tree_nodes)

TEXT = {
    "copy": ("⧉ Suche kopieren", "⧉ Suche kopieren", "⧉ Copy search"),
    "copied": ("✓ Kopiert", "✓ Kopiert", "✓ Copied"),
    "trade": ("Trade ↗", "Trade ↗", "Trade ↗"),
    "device": ("Farm ↗", "Farm ↗", "Farm ↗"),  # the HUD's Farm tab with the tablets (it replaced the Device tab)
    "planner": ("Planer ↗", "Planer ↗", "Planner ↗"),
    "own": ("eigene", "eigene", "own"),
    "prefix": ("Präfix", "Prefix", "Prefix"),
    "suffix": ("Suffix", "Suffix", "Suffix"),
    "sought": ("begehrt", "begehrt", "sought"),
    "cost": ("≈ {value} für alle Plätze", "≈ {value} für alle Slots", "≈ {value} for all slots"),
    "cost_unique": ("≈ {value} + Unique", "≈ {value} + Unique", "≈ {value} + unique"),
    "slot_cost": ("ab ≈ {value}", "ab ≈ {value}", "from ≈ {value}"),
    "why_all": ("Alle Mods zählen für dein Ziel {goal}.", "Alle Mods zählen für dein Ziel {goal}.",
                "Every modifier counts for your goal {goal}."),
    "why_some": ("★ {count} von {total} Mods zählen für dein Ziel {goal}.",
                 "★ {count} von {total} Mods zählen für dein Ziel {goal}.",
                 "★ {count} of {total} modifiers count for your goal {goal}."),
    "spare": ("Kein Platz mehr auf den Tafeln: {mod}", "Kein Platz mehr auf den Tablets: {mod}",
              "No room left on the tablets: {mod}"),
    "rare_blocked": ("Muss selten sein, dein Atlasbaum erlaubt aber noch keine seltenen Tafeln (dafür {node}).",
                     "Muss Rare sein, dein Atlas Tree erlaubt aber noch keine Rare Tablets (dafür {node}).",
                     "Must be rare, but your Atlas tree allows no rare tablets yet (needs {node})."),
}


# The planner's wide head (Fabi, 18.12.2026): from this width the strip is one row, at most BAND_WIDTH wide, centred
# under the centred rows above it.
BAND_MIN, BAND_WIDTH = 860, 1100


def text(key, language, **values):
    if key in TEXT:
        return display_label(TEXT[key], language).format(**values)
    return tablet_text(key, language, **values)


def number(value):
    return f"{value:.0f}" if value >= 10 else f"{value:.1f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class DeviceView:
    title: str
    slots: tuple  # (number, art, selected, own, active): active is False for the City slot while it is off
    summary: str
    note: str
    chips: tuple  # (key, label, colour)
    heading: str = ""  # the open slot
    rows: tuple = ()  # (starred, side, line, sought)
    warning: str = ""


def slot_cost(slot, data=None):
    """What the slot's tablet costs at least: the cheapest tablets with one of its own stars, else the plain base."""
    data = data or load_tablets()
    values = [value for mod in own_stars(slot, data) if (value := market_value(mod, data)) is not None]
    return min(values) if values else base_value(slot.base, data)


def strategy_slots(state, data=None):
    """The Tablets pillar of the strategy chosen in the planner (AtlasTreeState.strategy), numbered as
    AtlasTreeState.choose_strategy puts it into the device: (entry, {number: (index, base, stars, counting, value)}).
    index is the pillar's slot, base its tablet's base, stars its mods (poe2_farming_strategies.tablet_mods; none for
    a unique), counting its mods and extras, value what one such tablet costs as on the planner's Tablets board
    (tablet_costs). (None, {}) without a strategy."""
    ident = getattr(state, "strategy", "")
    if not ident:
        return None, {}
    from poe2_farming_strategies import UNIQUE_PREFIX, load_strategies, strategy, tablet_costs, tablet_mods
    entry = strategy(load_strategies(), ident)
    if entry is None:
        return None, {}
    data = data or load_tablets()
    part = entry["pillars"]["tablets"]
    found, number = {}, 0
    for index, (slot, (base, count, mods, extra), (_base, _count, value)) in enumerate(
            zip(part.get("slots", ()), tablet_mods(part), tablet_costs(part, data))):
        stars = () if base.startswith(UNIQUE_PREFIX) else tuple(mod for mod in mods if mod in data["mods"])
        counting = frozenset(mod for mod in (*stars, *extra) if mod in data["mods"])
        for _ in range(count):
            number += 1
            if number <= REGULAR_SLOTS + 1:
                found[number] = (index, slot.get("tablet") or base, stars, counting, value)
    return entry, found


def device_setup(state, data=None):
    """What the device holds: filled [(Slot, own tablet or None)], stars {number: the modifiers that count (★)}, costs
    {number: what a planned slot's tablet costs, None while unknown}, picks {number: the strategy's slot index} and
    entry, the chosen strategy or None. A slot that still holds the strategy's base (any base for its "any tablet")
    takes the strategy's mods that roll on it, its extras count too and it costs what the planner says
    (strategy_slots); the other slots keep the goal's tablet plan (state.device_plan, slot_cost)."""
    data = data or load_tablets()
    filled = state.device_slots()
    plan = state.device_plan()
    planned = frozenset(plan.stars) if plan is not None else frozenset()
    stars = {slot.number: planned for slot, _own in filled}
    costs = {slot.number: slot_cost(slot, data) for slot, own in filled if own is None}
    entry, chosen = strategy_slots(state, data)
    picks = {}
    if chosen:
        from poe2_farming_strategies import ANY_TABLET
        result = []
        for slot, own in filled:
            mine = chosen.get(slot.number)
            if mine is not None and (own is not None or mine[1] in (slot.base, ANY_TABLET)):
                index, _base, mods, counting, value = mine
                rolls = set(mods_of(slot.base, data))
                slot = replace(slot, stars=tuple(mod for mod in mods if mod in rolls), spare=())
                stars[slot.number] = frozenset(mod for mod in counting if mod in rolls)
                picks[slot.number] = index
                if own is None:
                    costs[slot.number] = value
            result.append((slot, own))
        filled = result
    return SimpleNamespace(filled=filled, stars=stars, costs=costs, picks=picks, entry=entry)


def strategy_unique(setup, number):
    """The strategy's unique tablet in the slot (its slot of the Tablets pillar), else None."""
    from poe2_farming_strategies import UNIQUE_PREFIX
    if setup.entry is None or number not in setup.picks:
        return None
    slot = setup.entry["pillars"]["tablets"]["slots"][setup.picks[number]]
    return slot if slot["base"].startswith(UNIQUE_PREFIX) else None


def _strategy_setup(state, setup=None):
    """The device's setup where a strategy may put its unique into a slot: the given one, else device_setup; None
    without a chosen strategy (strategy_slots), where every slot keeps the goal's tablet and nothing needs the
    device's slots."""
    if setup is not None:
        return setup
    return device_setup(state) if getattr(state, "strategy", "") else None


def device_view(state, language, *, extra=(), copied=False, suggestion=True):
    """What the strip shows for the state's goal; None while there is no plan (the bare Atlas tree). The HUD shows
    the plan as what is set, not as a suggestion (suggestion=False, Fabi 18.12.2026)."""
    data = load_tablets()
    setup = device_setup(state, data)
    filled, costs = setup.filled, setup.costs
    goal = state.device_goal()
    if not filled or goal is None:
        return None
    title = " · ".join((tablet_text("device", language), display_label(goal.labels, language))
                       + ((tablet_text("suggestion", language),) if suggestion else ()))
    slots = [(slot.number, tablet_art(slot.base, data), slot.number == state.device_slot, own is not None, True)
             for slot, own in filled]
    if not state.device_city:
        slots.append((len(slots) + 1, None, False, False, False))
    planned = [slot.number for slot, own in filled if own is None]
    known = [costs[number] for number in planned if costs.get(number) is not None]
    unknown = [number for number in planned if costs.get(number) is None]
    line = summary([slot for slot, _ in filled], language, data)
    if planned and not unknown:
        line += "  ·  " + text("cost", language, value=price_label(sum(known), data))
    elif known and all(strategy_unique(setup, slot) is not None for slot in unknown):
        # The planner's sum: what the market knows, the strategy's unique beside it (market_unique).
        line += "  ·  " + text("cost_unique", language, value=price_label(sum(known), data))
    taken, wanted = tree_nodes(state.mine, state.device_city)
    complete = len(taken) == len(wanted)
    chips = [("nodes", text("nodes", language, count=f"{len(taken)}/{len(wanted)}") + (" ✓" if complete else ""),
              STATUS_COLORS["ok" if complete else "change"]),
             ("copy", text("copied" if copied else "copy", language), ICON_LIGHT),
             ("trade", text("trade", language), "#96cfc1"), *extra]
    view = DeviceView(title, tuple(slots), line, text("fourth", language, penalty=CITY_PENALTY), tuple(chips))
    chosen = next(((slot, own) for slot, own in filled if slot.number == state.device_slot), None)
    if chosen is None:
        return view
    slot, own = chosen
    stars = setup.stars.get(slot.number, frozenset())
    mods = own.mods if own is not None else slot.stars
    rows = tuple((mod in stars, text(data["mods"][mod]["side"], language), " · ".join(mod_lines(mod, language, data)),
                  sought_after(mod, data)) for mod in mods)
    uses = own.uses if own is not None and own.uses is not None else data.get("uses", 10)
    cost = costs.get(slot.number) if own is None else None
    name = _slot_name(setup, slot, own, own is not None and own.rarity == "rare", language, data)
    parts = (text("slot", language, number=slot.number), name, text("uses", language, uses=uses),
             text("own", language) if own is not None else
             text("slot_cost", language, value=price_label(cost, data)) if cost is not None else "")
    heading = " · ".join(part for part in parts if part)
    warning = rare_warning(state, slot, own, language, data)
    return DeviceView(view.title, view.slots, view.summary, view.note, view.chips, heading, rows, warning)


def _slot_name(setup, slot, own, rare, language, data):
    """An own rare tablet by its name, the strategy's unique by its own, else the base."""
    if own is not None and own.name and rare:
        return own.name
    unique = strategy_unique(setup, slot.number) if own is None else None
    if unique is not None:
        from poe2_farming_strategies import slot_name
        return slot_name(unique, language, data)
    return base_name(slot.base, language, data)


def slot_search(state, slot, language, setup=None):
    """The stash search for a slot's tablet: the strategy's unique by its name, else its base and stars."""
    from poe2_farming_strategies import game_language, slot_name
    setup = _strategy_setup(state, setup)
    unique = strategy_unique(setup, slot.number) if setup is not None else None
    if unique is not None:
        return f'"{slot_name(unique, game_language(language)).lower()}"'
    return stash_search(slot, language)


def slot_trade(state, slot, setup=None):
    """GGG's trade query for a slot's tablet: the strategy's unique by its name (as the planner's Trade), else the
    base with one of its stars."""
    from poe2_tablets import trade_payload
    setup = _strategy_setup(state, setup)
    if setup is not None and strategy_unique(setup, slot.number) is not None:
        from poe2_farming_strategies import tablet_trade
        return tablet_trade(setup.entry["pillars"]["tablets"], setup.picks[slot.number])
    return trade_payload(slot)


def rare_warning(state, slot, own, language, data=None):
    """Why the slot needs a rare tablet and whether the own tree allows one; "" when a magic one does."""
    data = data or load_tablets()
    if own is not None or not needs_rare(slot, data):
        return ""
    allowed = next((node for node in RARE_NODES if node in state.mine.nodes), None)
    names = [state.tree.name(node, language) for node in ((allowed,) if allowed else RARE_NODES)]
    key = "rare_ok" if allowed else "rare_missing"
    return tablet_text("rare", language) + " " + tablet_text(key, language, node=" / ".join(names))


def rare_blocked(state, slot, own, language, data=None):
    """What is missing when the slot needs a rare tablet the own tree does not allow yet; "" when it works."""
    data = data or load_tablets()
    if own is not None or not needs_rare(slot, data) or any(node in state.mine.nodes for node in RARE_NODES):
        return ""
    return text("rare_blocked", language, node=" / ".join(state.tree.name(node, language) for node in RARE_NODES))


def _slot_facts(state, slot_number, language, data):
    """What the game card and our description of a slot's tablet share; None for an empty slot."""
    setup = device_setup(state, data)
    found = next(((slot, own) for slot, own in setup.filled if slot.number == slot_number), None)
    if found is None:
        return None
    slot, own = found
    stars = setup.stars.get(slot.number, frozenset())
    mods = own.mods if own is not None else slot.stars
    counting = [mod in stars for mod in mods]
    every = all(counting)
    uses = own.uses if own is not None and own.uses is not None else data.get("uses", 10)
    unique = strategy_unique(setup, slot.number) if own is None else None
    rare = own.rarity == "rare" if own is not None else unique is None and needs_rare(slot, data)
    # The strategy's slots count for the strategy, the others for the goal.
    goal = state.device_goal()
    if slot.number in setup.picks:
        from poe2_farming_strategies import text as data_text
        aim = data_text(setup.entry["title"], language)
    else:
        aim = display_label(goal.labels, language) if goal is not None else ""
    why = text("why_all" if every else "why_some", language, goal=aim, count=sum(counting),
               total=len(mods)) if aim and any(counting) else ""
    return SimpleNamespace(
        slot=slot, own=own, mods=mods, rare=rare, unique=unique is not None, why=why,
        # A ★ only on those that count for the goal when not all of them do (Fabi, 18.12.2026: "nicht alles gelb").
        starred=[marked and not every for marked in counting],
        name=_slot_name(setup, slot, own, rare, language, data),
        subtitle=" · ".join(part for part in (text("slot", language, number=slot.number),
                                              text("uses", language, uses=uses),
                                              text("own", language) if own is not None else "") if part),
        cost=setup.costs.get(slot.number) if own is None else None)


def slot_card(state, slot_number, language):
    """The game card of a slot's tablet for the hover (Fabi, 18.12.2026: "nicht alles gelb", less text): its
    modifiers in the game's blue, a ★ only on those that count for the goal when not all of them do, one line why,
    what it costs and, in red, only what does not work. None for an empty slot."""
    from poe2_atlas_tree_view import AtlasCard
    data = load_tablets()
    facts = _slot_facts(state, slot_number, language, data)
    if facts is None:
        return None
    lines = [(("★ " if starred else "") + " · ".join(mod_lines(mod, language, data)), "mod")
             for mod, starred in zip(facts.mods, facts.starred)]
    notes = [(facts.why, "plain")] if facts.why else []
    if facts.cost is not None:
        notes.append((text("slot_cost", language, value=price_label(facts.cost, data)), "status"))
    if blocked := rare_blocked(state, facts.slot, facts.own, language, data):
        notes.append((blocked, "danger"))
    return AtlasCard("unique" if facts.unique else "rare" if facts.rare else "magic", facts.name, facts.subtitle, tablet_art(facts.slot.base, data),
                     "", tuple(lines), tuple(notes))


def slot_content(state, slot_number, language):
    """Our description of a slot's tablet for the card under the Map Device page's strip (Fabi, 18.12.2026: the
    hover shows the game card, a click our description, as the node card of the Atlas tree): name, slot and uses, every
    modifier with the side it rolls on, ★ as on the game card, why, what it costs and whether the own tree allows the
    rare tablet it needs. None for an empty slot."""
    data = load_tablets()
    facts = _slot_facts(state, slot_number, language, data)
    if facts is None:
        return None
    rows = tuple((starred, text(data["mods"][mod]["side"], language), " · ".join(mod_lines(mod, language, data)))
                 for mod, starred in zip(facts.mods, facts.starred))
    notes = [(facts.why, "plain")] if facts.why else []
    if facts.cost is not None:
        notes.append((text("slot_cost", language, value=price_label(facts.cost, data)), "status"))
    if warning := rare_warning(state, facts.slot, facts.own, language, data):
        blocked = rare_blocked(state, facts.slot, facts.own, language, data)
        notes.append((warning, "danger" if blocked else "status"))
    # Stars no tablet has room for (Slot.spare) as alternatives, for the planned tablet only.
    for mod in facts.slot.spare if facts.own is None else ():
        notes.append((text("spare", language, mod=" · ".join(mod_lines(mod, language, data))), "status"))
    return {"slot": facts.slot.number, "name": facts.name, "subtitle": facts.subtitle,
            "icon": tablet_art(facts.slot.base, data), "rows": rows, "notes": tuple(notes)}


class DeviceStrip(LookCanvas):
    """The strip: slot pictures with the summary beside them, the chips below and the open slot's modifiers."""

    def __init__(self, parent, *, ground, text, muted, px, font, on_slot, on_city, on_chip, warning="#e3a84c",
                 size=40, compact=False, spread=False, band=False):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(96))
        self.text_color, self.muted, self.warning_color = text, muted, warning
        self.on_slot, self.on_city, self.on_chip = on_slot, on_city, on_chip
        # The HUD's quick view (Fabi, 18.12.2026): big slots alone, no line beside them, no chips, no City slot.
        # spread: the slots evenly over the whole width, as big as a share allows up to size (Fabi, 18.12.2026:
        # "Rechts daneben darf nichts leer bleiben").
        self.size, self.compact, self.spread = size, compact, spread
        # band: in a wide window one row over the width, as the Atlas planner's head (Fabi, 18.12.2026: "Der
        # Map-Device-Vorschlag ist irgendwie so reingeglitscht ... muss die Leiste nach rechts besser nutzen").
        self.band = band
        # Room at the right of the title for a button placed over the strip, such as the Atlas planner's.
        self.reserve = self.reserve_height = 0
        self.slot_boxes = {}  # number -> box, for the tooltip
        self.view = None

    def show(self, view):
        self.view = view
        self.draw()

    def render(self, width):
        view, px = self.view, self.px
        if view is None:
            return 1
        self.slot_boxes.clear()
        if self.band and width >= px(BAND_MIN):
            return self._band(view, width)
        bold, small = self.font(10, "bold"), self.font(9)
        y = 0
        row = max(px(22), self.reserve_height + px(6))
        title, room = view.title, width - self.reserve
        if measure(self, bold, title) > room and " · " in title:
            # Beside a button the goal alone: the page already says it is the Map Device.
            title = title.split(" · ", 1)[1]
        self.create_text(0, (row - px(4)) / 2, text=fit(self, bold, title, room), anchor="w", fill=TEXT_LIGHT,
                         font=bold)
        y += row
        size, gap = px(self.size), px(10 if self.compact else 8)
        shown = [slot for slot in view.slots if slot[4] or not self.compact]
        cell = width / max(1, len(shown))
        if self.spread:
            size = max(px(32), min(size, int(cell - gap)))
        x = (cell - size) / 2 if self.spread else 0
        for slot in shown:
            self._slot(slot, x, y, size)
            x += cell if self.spread else size + gap
        if self.spread:
            x = width
        if self.compact:
            # Only the tablets; their card is one click away.
            return y + size + px(6)
        room = width - x - px(4)
        lines = ((view.summary, self.font(9, "bold"), self.text_color), (view.note, small, self.muted))
        # Beside the slots only when nothing is cut there (Fabi, 18.12.2026: "2× Abyss Tablet · 1× Irra…").
        if room >= px(150) and all(measure(self, font, line) <= room for line, font, _ in lines):
            for index, (line, font, color) in enumerate(lines):
                self.create_text(x + px(4), y + px(8 if len(lines) > 1 else 20) + index * px(20),
                                 text=fit(self, font, line, room), anchor="w", fill=color, font=font)
            y += size + px(8)
        else:
            y += size + px(6)
            for line, font, color in lines:
                for part in wrap_lines(self, font, line, width):
                    self.create_text(0, y, text=part, anchor="nw", fill=color, font=font)
                    y += px(16)
            y += px(4)
        y = self._chips(view.chips, y, width)
        return self._details(view, y, 0, width) + px(2)

    def _slot(self, slot, x, y, size):
        """One slot: its tablet's picture, or a + for the City slot while it is off, with its number."""
        number, art, selected, own, active = slot
        px, paint = self.px, self.paint
        tag = f"slot:{number}"
        center = x + size / 2, y + size / 2 + px(2)
        self.slot_boxes[number] = (x, y, x + size, y + size + px(2))
        if active:
            paint.icon(art, *center, size, ground=SELECT if selected else mix_color(self.ground, "#000000", .35),
                       edge=SELECT_LINE if selected else mix_color(self.ground, "#ffffff", .25),
                       width=max(2, px(2)) if selected else 1, tags=(tag,))
            self.click(tag, lambda number=number: self.on_slot(number))
        else:
            paint.box(x + px(2), y + px(4), x + size - px(2), y + size, (size - px(4)) // 2,
                      mix_color(self.ground, "#ffffff", .04), mix_color(self.ground, "#ffffff", .2), tags=(tag,))
            self.create_text(*center, text="+", fill=self.muted, font=self.font(10, "bold"), tags=(tag,))
            self.click(tag, self.on_city)
        badge = px(15) if size < px(48) else px(19)
        # A chosen or own slot in the website's blue (Fabi, 18.12.2026).
        paint.badge(x + badge / 2, y + badge / 2, badge, SELECT if selected or own
                    else mix_color(self.ground, "#ffffff", .3), str(number),
                    self.font(8, "bold") if badge < px(19) else self.font(9, "bold"), color=TEXT_LIGHT,
                    ground=self.ground, tags=(tag,))

    def _details(self, view, y, x0, width):
        """The open slot's modifiers and, when one is missing, the warning; from x0 over width."""
        px, paint = self.px, self.paint
        small, tiny = self.font(9), self.font(8, "bold")
        if view.heading:
            y += px(8)
            self.create_text(x0, y, text=fit(self, self.font(9, "bold"), view.heading, width), anchor="nw",
                             fill=self.text_color, font=self.font(9, "bold"))
            y += px(18)
            for starred, side, line, sought in view.rows:
                mark = "★" if starred else "·"
                self.create_text(x0, y, text=mark, anchor="nw", fill=TEXT_LIGHT if starred else self.muted,
                                 font=small)
                side_width = measure(self, tiny, side) + px(10)
                paint.box(x0 + px(14), y, x0 + px(14) + side_width, y + px(15), px(7),
                          mix_color(self.ground, "#ffffff", .07))
                self.create_text(x0 + px(19), y + px(7), text=side, anchor="w", fill=self.muted, font=tiny)
                left = px(20) + side_width
                parts = wrap_lines(self, small, line, width - left - (px(16) if sought else 0))
                for index, part in enumerate(parts):
                    self.create_text(x0 + left, y + index * px(15), text=part, anchor="nw", fill=self.text_color,
                                     font=small)
                if sought:
                    self.create_text(x0 + width, y, text="◆", anchor="ne", fill="#96cfc1", font=small)
                y += max(1, len(parts)) * px(15) + px(4)
            if view.warning:
                for part in wrap_lines(self, small, "! " + view.warning, width):
                    self.create_text(x0, y, text=part, anchor="nw", fill=self.warning_color, font=small)
                    y += px(15)
        return y

    def _band(self, view, width):
        """One row over the width, centred like the rows above: title and slots at the left, what goes in them and
        what it costs in the middle, the buttons at the right; the open slot's modifiers below."""
        px, paint = self.px, self.paint
        bold, small, chip_font = self.font(10, "bold"), self.font(9), self.font(10, "bold")
        band = min(width, px(BAND_WIDTH))
        left = (width - band) / 2
        right = left + band
        size, gap, title_row = px(self.size), px(8), px(22)
        slots_width = len(view.slots) * size + max(0, len(view.slots) - 1) * gap
        block = max(slots_width, min(measure(self, bold, view.title), px(300)))
        # The buttons in as few rows as half the row allows, as even as they go, each row flush right.
        chip_height, chip_gap = px(30), px(8)
        chips = [(key, label, color, measure(self, chip_font, label) + px(24)) for key, label, color in view.chips]
        room = max([chip[3] for chip in chips] + [int(band * .5)])

        def span(row):
            return sum(item[3] for item in row) + chip_gap * max(0, len(row) - 1)

        rows = []
        for chip in chips:
            if rows and span(rows[-1] + [chip]) <= room:
                rows[-1].append(chip)
            else:
                rows.append([chip])
        if len(rows) > 1:
            share = -(-len(chips) // len(rows))
            even = [chips[index:index + share] for index in range(0, len(chips), share)]
            if len(even) == len(rows) and all(span(row) <= room for row in even):
                rows = even
        chips_width = max((span(row) for row in rows), default=0)
        # In the middle the summary and the note, centred, wrapped to the room between.
        middle = max(px(120), band - block - chips_width - 2 * px(32))
        # Too long for one line, summary and note break at their dots rather than inside a part.
        summary_font = self.font(9, "bold")

        def parts(line, font, joint):
            return line.split(joint) if measure(self, font, line) > middle else [line]

        texts = [*((part, summary_font, self.text_color) for part in parts(view.summary, summary_font, "  ·  ")),
                 *((part, small, self.muted) for part in parts(view.note, small, " · "))]
        lines = [(part, font, color) for line, font, color in texts if line
                 for part in wrap_lines(self, font, line, middle)]
        line_height = px(18)
        heights = (title_row + size + px(2), len(rows) * chip_height + chip_gap * max(0, len(rows) - 1),
                   len(lines) * line_height)
        height = max(heights)
        top = (height - heights[0]) / 2
        self.create_text(left, top + (title_row - px(4)) / 2, text=fit(self, bold, view.title, block), anchor="w",
                         fill=TEXT_LIGHT, font=bold)
        x = left
        for slot in view.slots:
            self._slot(slot, x, top + title_row, size)
            x += size + gap
        centre = left + block + px(32) + middle / 2
        y = (height - heights[2]) / 2
        for part, font, color in lines:
            self.create_text(centre, y + line_height / 2, text=part, anchor="center", fill=color, font=font)
            y += line_height
        y = (height - heights[1]) / 2
        for row in rows:
            x = right - span(row)
            for key, label, color, chip in row:
                tag = f"chip:{key}"
                paint.box(x, y, x + chip, y + chip_height, chip_height // 2, mix_color(self.ground, color, .13),
                          mix_color(self.ground, color, .42), tags=(tag,))
                self.create_text(x + chip / 2, y + chip_height / 2, text=label, fill=self.text_color, font=chip_font,
                                 tags=(tag,))
                self.click(tag, lambda key=key: self.on_chip(key))
                x += chip + chip_gap
            y += chip_height + chip_gap
        # The open slot's modifiers under the slots, in a width that keeps each line with its marks.
        return self._details(view, height + px(4), left, min(band, px(720))) + px(2)

    def slot_at(self, x, y):
        return next((number for number, (x0, y0, x1, y1) in self.slot_boxes.items()
                     if x0 <= x <= x1 and y0 <= y <= y1), None)

    def _chips(self, chips, y, width):
        px, paint = self.px, self.paint
        # Bigger buttons (Fabi, 18.12.2026).
        height, gap = px(30), px(8)
        font = self.font(10, "bold")
        x = 0
        for key, label, color in chips:
            shown = fit(self, font, label, width - px(20))
            chip = measure(self, font, shown) + px(24)
            if x and x + chip > width:
                x, y = 0, y + height + gap
            tag = f"chip:{key}"
            paint.box(x, y, x + chip, y + height, height // 2, mix_color(self.ground, color, .13),
                      mix_color(self.ground, color, .42), tags=(tag,))
            self.create_text(x + chip / 2, y + height / 2, text=shown, fill=self.text_color, font=font, tags=(tag,))
            self.click(tag, lambda key=key: self.on_chip(key))
            x += chip + gap
        return y + height


def trade_league(app):
    """The league of the item check's trade searches, else the first trade league the Runbook knows."""
    from poe2_item_actions import OFFLINE_TRADE_LEAGUES, trade_league_name
    prefs = getattr(app, "prefs", None) or {}
    return trade_league_name(prefs.get("item_trade_league")) or OFFLINE_TRADE_LEAGUES[0]


class DeviceActions:
    """What a click in the strip does; the same in the planner and on the HUD pages.

    changed(kind) stores the state, tells the other views and shows it again; redraw() draws only the strip."""

    def __init__(self, state, widget, *, app, changed, redraw, links=(), language=None):
        self.state, self.widget, self.app = state, widget, app
        # The client's language decides the stash search: the view's language, else the app's.
        self.language = language or (lambda: getattr(app, "language", "de"))
        self.changed, self.redraw = changed, redraw
        self.links = dict(links)  # chip key -> command, such as "device" or "planner"
        self.copied = False
        self.copy_job = None

    def slot(self, number):
        self.state.device_slot = None if self.state.device_slot == number else number
        self.changed("device")

    def city(self):
        self.state.device_city = not self.state.device_city
        if not self.state.device_city and (self.state.device_slot or 0) > 3:
            self.state.device_slot = None
        self.changed("device")

    def chosen(self):
        filled = device_setup(self.state).filled
        return next((slot for slot, _ in filled if slot.number == self.state.device_slot),
                    filled[0][0] if filled else None)

    def chip(self, key):
        state = self.state
        if key == "nodes":
            from poe2_tablets import CITY_NODE, TABLET_NODES
            wanted = (*TABLET_NODES, *((CITY_NODE,) if state.device_city else ()))
            command = self.links.get("highlight")
            if command:
                command(wanted)
            return
        slot = self.chosen()
        if key == "copy" and slot is not None:
            language = self.language()
            try:
                self.widget.clipboard_clear()
                self.widget.clipboard_append(slot_search(self.state, slot, language))
            except Exception:  # noqa: BLE001 - a busy clipboard is no error worth more than no feedback
                return
            self.copied = True
            if self.copy_job is not None:
                self.widget.after_cancel(self.copy_job)
            self.copy_job = self.widget.after(1600, self._copy_done)
            self.redraw()
        elif key == "trade" and slot is not None:
            import webbrowser
            from poe2_item_actions import market_trade_url
            from poe2_trade_site import trade_site_url
            payload = slot_trade(self.state, slot)
            webbrowser.open(trade_site_url(market_trade_url(trade_league(self.app), payload), self.app))
        elif key in self.links:
            self.links[key]()

    def _copy_done(self):
        self.copy_job = None
        self.copied = False
        if self.widget.winfo_exists():
            self.redraw()
