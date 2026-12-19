"""The Map Device page of the Endgame reader (design D, Fabi's choice of 18.12.2026); the former Tablets tab lives here.

On top the sub-trees and goals the Atlas tree page and the planner share, then the Map Device for the goal: its
tablets over the width, each with its game card on the hover and our description below on a click (Fabi, 18.12.2026:
as the node card of the Atlas tree), and the way to the Atlas planner. The HUD only shows what the planner set (Fabi,
18.12.2026: "nur noch zum Lesen von Sachen, die man woanders schon ausgewählt hat"); the Atlas tree page shows no
tablets, the planner brings both together.

The tools to set tablets wait off (DevicePage.tools) for a window of their own: another base per slot, the own tablets
brought in by the game's copied text (Ctrl+C) with what they are worth (the market values of their modifiers and, on a
click, GGG's cheapest listings like them) and the goals they serve, every modifier of every base, the strategies, the
rules and the crafting of tablets.
"""

from __future__ import annotations

import threading
import tkinter as tk
from queue import Empty, SimpleQueue

from poe2_atlas_looks import GoalGrid, LeagueBar, TabletCard, TREE_COLORS
from poe2_atlas_tree import GOAL_BY_KEY, MAIN_TREE, TREE_ORDER
from poe2_atlas_tree_ui import (FONT_STEP, GOAL_ICON, LEAGUE_ICON, SLOT_ICON, goal_items, goal_tip,
                                place_planner_button, planner_button)
from poe2_device_strip import (DeviceActions, DeviceStrip, device_view, number, slot_card, slot_content,
                               text as strip_text, trade_league)
from poe2_language import display_label
from poe2_tablets import (base_name, estimate, fits, load_tablets, market_value, mod_lines, mods_of, parse_tablet,
                          sought_after, tablet_art)

TEXT = {
    "pick": ("Wähle oben ein Ziel, dann zeigt der Apparat die Tafeln dafür.",
             "Wähle oben ein Ziel, dann zeigt der Apparat die Tablets dafür.",
             "Pick a goal above and the Device shows its tablets."),
    "planner": ("Atlas-Planer öffnen ↗", "Atlas-Planer öffnen ↗", "Open Atlas planner ↗"),
    "swap": ("Tafel in Platz {number}", "Tablet in Slot {number}", "Tablet in slot {number}"),
    "own": ("Eigene Tafeln", "Eigene Tablets", "Own tablets"),
    "paste": ("Tafel aus Zwischenablage einfügen", "Tablet aus Zwischenablage einfügen", "Paste a tablet"),
    "paste_hint": ("Im Spiel mit der Maus über die Tafel und Strg+C drücken, dann hier einfügen.",
                   "Im Spiel mit der Maus über das Tablet und Strg+C drücken, dann hier einfügen.",
                   "Hover the tablet in the game and press Ctrl+C, then paste it here."),
    "no_tablet": ("In der Zwischenablage liegt keine Tafel.", "In der Zwischenablage liegt kein Tablet.",
                  "The clipboard holds no tablet."),
    "into": ("In Platz {number}", "In Slot {number}", "Into slot {number}"),
    "out": ("Aus Platz {number}", "Aus Slot {number}", "Out of slot {number}"),
    "remove": ("Entfernen", "Entfernen", "Remove"),
    "valuable": ("Wertvoll", "Wertvoll", "Valuable"),
    "normal": ("Normal", "Normal", "Normal"),
    "market": ("Marktwert ab ≈ {value} Ex", "Marktwert ab ≈ {value} Ex", "Market value from ≈ {value} ex"),
    "sought": ("begehrt: {mods}", "begehrt: {mods}", "sought: {mods}"),
    "trade": ("Trade jetzt: ab {price} ({count} Angebote)", "Trade jetzt: ab {price} ({count} Angebote)",
              "Trade now: from {price} ({count} listings)"),
    "trade_none": ("Trade jetzt: keine gleichen Angebote", "Trade jetzt: keine gleichen Angebote",
                   "Trade now: no listings like it"),
    "trade_wait": ("Trade-Preis wird geprüft …", "Trade-Preis wird geprüft …", "Checking the trade price …"),
    "trade_check": ("Trade-Preis prüfen (1 Suche)", "Trade-Preis prüfen (1 Suche)", "Check trade price (1 search)"),
    "trade_off": ("Trade-Preis gerade nicht abrufbar", "Trade-Preis gerade nicht abrufbar",
                  "Trade price not available right now"),
    "fits": ("Passt zu {goals}", "Passt zu {goals}", "Fits {goals}"),
    "explore": ("Affixe erkunden", "Affixe erkunden", "Explore affixes"),
    "explore_hint": ("★ zählt für {goal}, ◆ ist auf dem Markt begehrt, Preise ab den billigsten Sofortkäufen.",
                     "★ zählt für {goal}, ◆ ist auf dem Markt begehrt, Preise ab den billigsten Instant Buyouts.",
                     "★ counts for {goal}, ◆ is sought on the market, prices from the cheapest instant buyouts."),
    "strategies": ("Strategien", "Strategien", "Strategies"),
    "craft": ("Tafeln craften", "Tablets craften", "Crafting tablets"),
    "market_stand": ("Marktstand {date} · {league}", "Marktstand {date} · {league}", "Market data {date} · {league}"),
}
RARITIES = {"normal": ("Normal", "Normal", "Normal"), "magic": ("Magisch", "Magic", "Magic"),
            "rare": ("Selten", "Rare", "Rare"), "unique": ("Einzigartig", "Unique", "Unique")}
VALUABLE = 2.0  # an own tablet is valuable once a sought-after modifier or GGG's listings put it this far over its base


def text(key, language, **values):
    if key in TEXT:
        return display_label(TEXT[key], language).format(**values)
    return strip_text(key, language, **values)


class DevicePage:
    """One render of the Map Device page into the panel's reader text."""

    # Trade prices of own tablets for this run of the Runbook: raw text -> ("ok", price, count) / ("none",) /
    # ("off",) / ("wait",). GGG counts every search of the computer, so a tablet is checked only on a click
    # (Fabi, 18.12.2026), one after another by a single worker and within the item check's limits.
    prices = {}
    price_jobs = None
    paste_failed = False
    # The tools to set tablets (see the module's text): off in the HUD, which shows only what the planner set.
    tools = False

    def __init__(self, panel, state, on_change=None):
        self.panel, self.state, self.on_change = panel, state, on_change
        self.tree = state.tree
        self.language = panel.get_language()
        self.px, self.palette = panel.px, panel.palette
        self.tone = panel.tab_colors.get("device", panel.palette["gold"])
        self.data = load_tablets()
        self.device_strip = self.tablet_card = None
        panel.device_page = self
        self._build()
        state.watch("hud", self._external_change)

    # Layout -----------------------------------------------------------------------------------------------------
    def _font(self, size, weight="normal", title=False):
        # The letters of the Atlas tree page's quick view (Fabi, 18.12.2026: the same style here).
        panel = self.panel
        return panel.make_font(panel.title_font if title else panel.ui_font, size + FONT_STEP, weight)

    def _tips(self, canvas, detail):
        """Hover text for a drawn row of icons, through the reader's term tooltips."""
        panel = self.panel
        canvas.detail_at_point = detail
        canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(canvas)

    def _band(self):
        frame = tk.Frame(self.panel.text, bg=self.panel.text["bg"])
        frame.detail_inset = frame.detail_right = 0
        frame.columnconfigure(0, weight=1)
        self.panel.card_grids.append((frame, 1, []))
        self.panel._embed_line(frame)
        return frame

    def _build(self):
        panel, state, language, palette = self.panel, self.state, self.language, self.palette
        ground = panel.text["bg"]
        state.device_goal()
        band = self._band()
        self.league_bar = LeagueBar(band, ground=ground, surface=panel.card_fill(palette["control"]),
                                    line=palette["edge"], text=palette["text"], muted=palette["muted"], px=self.px,
                                    font=self._font, on_pick=self._choose_subtree, names=True, icon=LEAGUE_ICON)
        self.league_bar.grid(row=0, column=0, sticky="ew", pady=(self.px(2), 0))
        band = self._band()
        self.goal_grid = GoalGrid(band, ground=ground, text=palette["text"], muted=palette["muted"], px=self.px,
                                  font=self._font, on_pick=self._choose_goal, size=GOAL_ICON, smallest=32, widest=76,
                                  labels=False)
        self.goal_grid.grid(row=0, column=0, sticky="ew")
        self._tips(self.goal_grid, self._goal_tip)
        spent = state.spent_by_tree()
        self.league_bar.show(TREE_ORDER, state.subtree, spent, {key: self.tree.size(key) for key in TREE_ORDER},
                             {key: self.tree.tree_name(key, language) for key in TREE_ORDER})
        self.goal_grid.show(goal_items(state, language), state.goal)

        band = self._band()
        links = {"highlight": self._highlight}
        if getattr(panel, "open_atlas_planner", None):
            links["planner"] = panel.open_atlas_planner
        self.actions = DeviceActions(state, panel, app=getattr(panel, "app", None), changed=self._device_changed,
                                     redraw=self._fill_device, links=links, language=panel.get_language)
        tools = self.tools
        self.device_strip = DeviceStrip(band, ground=ground, text=palette["text"], muted=palette["muted"], px=self.px,
                                        font=self._font, on_slot=self.actions.slot if tools else self._slot_click,
                                        on_city=self.actions.city if tools else None, on_chip=self.actions.chip,
                                        warning=palette["gold"], size=SLOT_ICON, compact=not tools, spread=True)
        self.device_strip.grid(row=0, column=0, sticky="ew", pady=(self.px(6), self.px(2)))
        self._tips(self.device_strip, self._slot_tip)
        self._fill_device()
        self.planner_button = None
        if state.device_plan() is None:
            panel._line(text("pick", language), "muted", checkable=False, color_terms=False, glossary=False)
        elif not tools and "planner" in links:
            # The way to where the tablets are set, beside the Device's title (Fabi, 18.12.2026: blue, no room
            # wasted).
            self.planner_button = planner_button(band, text("planner", language), links["planner"], ground=ground,
                                                 palette=palette, px=self.px, font=self._font)
            place_planner_button(self.device_strip, self.planner_button, self.px)
        if not tools and (content := slot_content(state, state.device_slot, language)) is not None:
            # The open tablet in our words under the strip, as the node card under the Atlas tree.
            band = self._band()
            self.tablet_card = TabletCard(band, ground=ground, card=panel.card_fill(palette["control"]),
                                          line=palette["edge"], text=palette["text"], muted=palette["muted"],
                                          px=self.px, font=self._font,
                                          on_close=lambda: self._slot_click(state.device_slot))
            self.tablet_card.grid(row=0, column=0, sticky="ew", pady=(self.px(4), self.px(2)))
            self.tablet_card.show(content)
        if not tools:
            # A link into a part of the tools (a strategy, the rules, the affixes) still opens that part below, to
            # read; the page itself offers none of them.
            linked = panel.guide_sections.get(("device",), "")
            if linked in ("explore", "strategies", "craft"):
                self._explore(only=linked)
            return
        self._swap_row()
        self._own_tablets()
        self._explore()
        panel._web_guide("guide-tablets", label="Tablet guide on website ↗" if language == "en" else "Tafeln im Web ↗")

    def _fill_device(self):
        if self.device_strip is None or not self.device_strip.winfo_exists():
            return
        extra = (("planner", strip_text("planner", self.language), TREE_COLORS[MAIN_TREE]),) \
            if self.tools and "planner" in self.actions.links else ()
        view = device_view(self.state, self.language, extra=extra, copied=self.actions.copied, suggestion=False)
        self.device_strip.show(view)
        self.panel._fit_card_grids()
        self.panel._schedule_fit()

    def _swap_row(self):
        """The open slot can take another base: the eight tablets as round pictures, the slot's base chosen."""
        state, language, panel = self.state, self.language, self.panel
        filled = dict((slot.number, (slot, own)) for slot, own in state.device_slots())
        if state.device_slot not in filled:
            return
        slot, own = filled[state.device_slot]
        panel._line(text("swap", language, number=slot.number), "heading", color_terms=False, glossary=False)
        choices = [(base_name(base, language, self.data), self.tone, base == slot.base and own is None,
                    lambda base=base: self._set_base(slot.number, base), tablet_art(base, self.data), "atlas_tablets")
                   for base in self.data["bases"]]
        panel._goal_icons(choices, 4, size=38)

    # Own tablets ------------------------------------------------------------------------------------------------
    def _own_tablets(self):
        state, language, panel, tone = self.state, self.language, self.panel, self.tone
        count = len(state.own_tablets)
        panel._line(text("own", language) + (f" · {count}" if count else ""), "heading", color_terms=False,
                    glossary=False)
        panel._text_cards(((text("paste", language), tone, False, self._paste),), 1)
        if DevicePage.paste_failed:
            DevicePage.paste_failed = False
            panel._line(text("no_tablet", language), "warning", checkable=False, color_terms=False, glossary=False)
        if not count:
            panel._line(text("paste_hint", language), "muted", checkable=False, color_terms=False, glossary=False)
        plan = state.device_plan()
        stars = set(plan.stars) if plan is not None else set()
        slot_of = {index: number for number, index in state.device_own.items()}
        for index, raw in enumerate(state.own_tablets):
            tablet = parse_tablet(raw)
            if tablet is None:
                continue
            with panel._detail_block(tone):
                self._own_tablet(tablet, stars, language)
            actions = []
            chosen = state.device_slot
            if index in slot_of:
                actions.append((text("out", language, number=slot_of[index]), tone, True,
                                lambda index=index: self._put(slot_of[index], None)))
            elif chosen:
                actions.append((text("into", language, number=chosen), tone, False,
                                lambda index=index: self._put(chosen, index)))
            trade = self.prices.get(tablet.raw)
            if self._can_check() and (trade is None or trade[0] == "off"):
                actions.append((text("trade_check", language), tone, False,
                                lambda tablet=tablet: self._check_price(tablet)))
            actions.append((text("remove", language), self.palette["muted"], False,
                            lambda index=index: self._remove(index)))
            panel._attach_next()
            panel._text_cards(actions, len(actions), bold=False)

    def _own_tablet(self, tablet, stars, language):
        panel, data = self.panel, self.data
        name = tablet.name if tablet.rarity == "rare" and tablet.name else ""
        head = " · ".join(part for part in (name, base_name(tablet.base, language, data),
                                            display_label(RARITIES.get(tablet.rarity, RARITIES["normal"]), language),
                                            text("uses", language, uses=tablet.uses) if tablet.uses else "") if part)
        panel._line(head, "atlas-affix-title", checkable=False, color_terms=False, glossary=False)
        value, sought = estimate(tablet, data)
        trade = self.prices.get(tablet.raw)
        # The website's price of the plain base first (no GGG search), else the stored market data.
        base = self._site_base(tablet.base) or data.get("market", {}).get("base", {}).get(tablet.base, {}).get("median")
        if value is None:
            value = base
        traded = trade[1] if trade and trade[0] == "ok" else None
        valuable = bool(sought) or (traded is not None and base and traded >= VALUABLE * base)
        verdict = [display_label(TEXT["valuable" if valuable else "normal"], language)]
        if value is not None:
            verdict.append(text("market", language, value=number(value)))
        if sought:
            verdict.append(text("sought", language, mods=", ".join(
                short_line(mod, language, data) for mod in sought)))
        panel._line(" · ".join(verdict), "decision" if valuable else "muted", checkable=False, color_terms=False,
                    glossary=False)
        state_line = {"ok": lambda: text("trade", language, price=f"{number(trade[1])} Ex", count=trade[2]),
                      "none": lambda: text("trade_none", language), "off": lambda: text("trade_off", language),
                      "wait": lambda: text("trade_wait", language)}.get(trade[0] if trade else "", lambda: "")()
        if state_line:
            panel._line(state_line, "muted", checkable=False, color_terms=False, glossary=False)
        goals = fits(tablet)[:3]
        if goals:
            names = ", ".join(f"{display_label(GOAL_BY_KEY[goal].labels, language)}" + (f" ({count} ★)" if count else "")
                              for goal, count in goals)
            panel._line(text("fits", language, goals=names), checkable=False, color_terms=False, glossary=False)
        else:
            panel._line(text("fits_none", language), "muted", checkable=False, color_terms=False, glossary=False)
        for position, mod in enumerate(tablet.mods):
            mark = "★ " if mod in stars else "·  "
            # The tablet's own roll as the game copied it, else the modifier's range.
            own = tablet.lines[position] if position < len(tablet.lines) else " · ".join(mod_lines(mod, language, data))
            line = mark + own + ("  ◆" if sought_after(mod, data) else "")
            panel._line(line, "list", checkable=False, color_terms=False, glossary=False)

    def _can_check(self):
        app = getattr(self.panel, "app", None)
        return app is not None and bool(getattr(app, "website_enabled", True))

    def _site_base(self, base):
        """The website's price of the plain base in Exalted Orbs, once its market snapshot is there; no GGG search."""
        app = getattr(self.panel, "app", None)
        market = getattr(app, "market", None)
        if market is None or base not in self.data["bases"]:
            return None
        try:
            snapshot = market.get("PrecursorTablets", online=self._can_check(), league=trade_league(app)).snapshot
        except Exception:  # noqa: BLE001 - no website prices: the stored market data stands in
            return None
        name = self.data["bases"][base]["en"].casefold()
        row = next((row for row in getattr(snapshot, "rows", ()) if row.name.casefold() == name), None)
        value = snapshot.quote(row, "Exalted Orb") if row is not None else None
        return round(value, 2) if value else None

    def _check_price(self, tablet):
        """GGG's cheapest listings like the tablet, on the click of its button: one worker checks the clicked tablets
        one after another, through the item check's search, so its limits and lock-outs hold for the whole Runbook."""
        app = getattr(self.panel, "app", None)
        if not self._can_check():
            return
        raw = tablet.raw
        DevicePage.prices[raw] = ("wait",)
        if DevicePage.price_jobs is None:
            DevicePage.price_jobs = SimpleQueue()
            threading.Thread(target=_price_worker, args=(DevicePage.price_jobs,), daemon=True).start()
        outcome = SimpleQueue()
        DevicePage.price_jobs.put((raw, trade_league(app), getattr(app, "market", None), outcome))
        self.panel.render(top_index=self.panel.text.index("@0,0"))
        self._poll_price(raw, outcome)

    def _poll_price(self, raw, outcome):
        try:
            DevicePage.prices[raw] = outcome.get_nowait()
        except Empty:
            self.panel.after(400, self._poll_price, raw, outcome)
            return
        if self.panel.tab == "device" and self.panel.text.winfo_exists():
            self.panel.render(top_index=self.panel.text.index("@0,0"))

    # Exploring --------------------------------------------------------------------------------------------------
    def _explore(self, only=None):
        """Three folded parts below the own tablets: the affixes of every base, the strategies, the crafting; only
        the one named when a link opened it."""
        panel, language, tone = self.panel, self.language, self.tone
        presets = panel.data["tablets"]["presets"]

        def crafting():
            with panel._detail_block(tone):
                panel._device_crafting()
        for key, show in (("explore", self._explore_rows),
                          ("strategies", lambda: panel._device_strategies(presets, tone)), ("craft", crafting)):
            if only in (None, key):
                self._section(key, text(key, language), show)

    def _section(self, key, title, show):
        """A card that folds its part open below it; one part is open at a time."""
        panel, scope = self.panel, ("device",)
        expanded = panel.guide_sections.get(scope, "") == key

        def toggle():
            panel.guide_sections[scope] = "" if expanded else key
            panel.render(top_index=panel.text.index("@0,0"))

        if expanded and title == panel.focus_title:
            panel.guide_section_index = panel.text.index("end-1c")
        panel._text_cards(((title + ("  ▾" if expanded else "  ▸"), self.tone, expanded, toggle),), 1)
        if expanded:
            panel._attach_next()
            show()

    def _explore_rows(self):
        panel, language, data, state = self.panel, self.language, self.data, self.state
        plan = state.device_plan()
        goal = state.device_goal()
        stars = set(plan.stars) if plan is not None else set()
        bases = list(data["bases"])
        filled = dict((slot.number, slot) for slot, _ in state.device_slots())
        base = filled[state.device_slot].base if state.device_slot in filled else panel.device_explore
        base = base if base in data["bases"] else bases[0]
        panel.device_explore = base
        panel._goal_icons([(base_name(key, language, data), self.tone, key == base,
                            lambda key=key: self._explore_base(key), tablet_art(key, data), "atlas_tablets")
                           for key in bases], 4, size=34)
        with panel._detail_block(self.tone):
            self._explore_lines(base, goal, stars)

    def _explore_lines(self, base, goal, stars):
        panel, language, data = self.panel, self.language, self.data
        if goal is not None:
            panel._line(text("explore_hint", language, goal=display_label(goal.labels, language)), "muted",
                        checkable=False, color_terms=False, glossary=False)
        for mod in mods_of(base, data):
            entry = data["mods"][mod]
            value = market_value(mod, data)
            mark = "★ " if mod in stars else "·  "
            side = strip_text(entry["side"], language)
            price = f"  ·  ≈ {number(value)} Ex" if value is not None else ""
            panel._line(f"{mark}{side} · " + " · ".join(mod_lines(mod, language, data)) + price
                        + ("  ◆" if sought_after(mod, data) else ""), "list", checkable=False, color_terms=False,
                        glossary=False)
        market = data.get("market")
        if market:
            panel._line(text("market_stand", language, date=market.get("checked", ""), league=market.get("league", "")),
                        "muted", checkable=False, color_terms=False, glossary=False)

    # Changes ----------------------------------------------------------------------------------------------------
    def _alive(self):
        return self.panel.device_page is self and self.panel.tab == "device" and self.panel.text.winfo_exists()

    def _save(self):
        if self.on_change:
            self.on_change(self.state)

    def _rerender(self, kind):
        self._save()
        self.state.notify("hud", kind)
        self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _device_changed(self, kind="device"):
        # A slot opens or closes its base choice below the strip: the page is built again.
        self._rerender(kind)

    def _external_change(self, kind):
        if self._alive():
            self.panel.after_idle(lambda: self._alive() and self.panel.render(
                top_index=self.panel.text.index("@0,0")))

    def _goal_tip(self, x, y):
        key = self.goal_grid.goal_at(x, y)
        if key is None:
            return None
        title, summary, art = goal_tip(self.state, key, self.language)
        return f"atlas-goal:{key}", (title, summary, None, art)

    def _slot_click(self, slot_number):
        """A click on a tablet opens our description of it under the strip, a second one closes it; the planner
        opens the same slot."""
        self.state.device_slot = None if self.state.device_slot == slot_number else slot_number
        self._device_changed()

    def _slot_tip(self, x, y):
        """A tablet's game card: its modifiers, the ★ ones for the goal and why."""
        slot = self.device_strip.slot_at(x, y)
        card = slot_card(self.state, slot, self.language) if slot is not None else None
        if card is None:
            return None
        return f"device-slot:{slot}", (card.title, card.summary, None, card.icon, card)

    def _choose_goal(self, key):
        self.state.choose_goal(key)
        self.state.device_slot = None
        self._rerender("goal")

    def _choose_subtree(self, key):
        if self.state.choose_subtree(key):
            self.state.device_slot = None
            self._rerender("subtree")

    def _highlight(self, nodes):
        """The tablet nodes ringed in the Atlas tree, on the Atlas tree page."""
        self.state.choose_subtree(MAIN_TREE, highlight=nodes)
        self._save()
        self.state.notify("hud", "subtree")
        if getattr(self.panel, "on_tab_select", None):
            self.panel.on_tab_select("tree")

    def _set_base(self, number_, base):
        self.state.set_device_base(number_, base)
        self._rerender("device")

    def _explore_base(self, base):
        self.panel.device_explore = base
        self.state.device_slot = None
        self._rerender("device")

    def _paste(self):
        try:
            raw = self.panel.clipboard_get()
        except tk.TclError:
            raw = ""
        if self.state.add_own_tablet(raw) is None:
            DevicePage.paste_failed = True
            self.panel.render(top_index=self.panel.text.index("@0,0"))
            return
        self._rerender("device")

    def _put(self, number_, index):
        self.state.put_own_tablet(number_, index)
        self._rerender("device")

    def _remove(self, index):
        self.state.remove_own_tablet(index)
        self._rerender("device")


def short_line(mod, language, data=None):
    """A modifier's line without its numbers, short enough for a list."""
    import re
    line = " · ".join(mod_lines(mod, language, data))
    plain = re.sub(r"\s+", " ", re.sub(r"[+−-]?\(?\d+(?:[.,]\d+)?(?:-\d+(?:[.,]\d+)?)?\)?%?", "", line)).strip()
    return plain if len(plain) <= 48 else plain[:47].rstrip() + "…"


def _price_worker(jobs):
    while True:
        raw, league, market, outcome = jobs.get()
        outcome.put(_trade_price(raw, league, market))


def _trade_price(raw, league, market):
    """("ok", cheapest in Exalted Orbs, listings) / ("none",) / ("off",) for the copied tablet: one search and one
    fetch with the item check's default filters."""
    try:
        from types import SimpleNamespace

        from poe2_build_interchange import _pob_item
        from poe2_item_actions import fetch_trade_offers, market_default_filters, market_search_payload, trade_item
        from poe2_market import market_exchange_rates
        item = trade_item(_pob_item(SimpleNamespace(text=raw)))
        selected = {row.id for row in market_default_filters(item) if row.selected}
        payload = market_search_payload(item, selected, status="securable")
        rates = None
        if market is not None:
            try:
                rates = market_exchange_rates(market.get("Currency", online=True, league=league).snapshot,
                                              league) or None
            except ValueError:
                rates = None
        page = fetch_trade_offers(league, payload, rates=rates)
        values = []
        for offer in page.offers[:5]:
            if rates and offer.currency in rates and "Exalted Orb" in rates:
                values.append(offer.amount * rates[offer.currency] / rates["Exalted Orb"])
            elif offer.currency == "Exalted Orb":
                values.append(offer.amount)
        return ("ok", min(values), len(page.offers)) if values else ("none",)
    except Exception:  # noqa: BLE001 - busy, offline or an item GGG cannot search: say so, nothing more
        return ("off",)
