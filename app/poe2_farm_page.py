"""The Farm tab of the Endgame reader (Fabi's choice of 20.12.2026); it takes the place of the Map Device tab.

It shows the farming strategy chosen in the Atlas planner (AtlasTreeState.strategy) as one card (poe2_farm_card):
the master, the pillars as chips and the steps of a map with ticks, remembered per strategy in the profile
(FARM_CHECKS). The ticks of Kaufen and Öffnen start again with every map (EndgamePanel.farm_map_changed); in a map the
card folds to one line. A click on the Tablets chip unfolds the Tablets with the modifiers wanted, Trade ↗ and the
stash search, and below them the check of an own tablet: copied in the game with Ctrl+C, it shows what it is worth
(the market values of its modifiers and, on a click, GGG's cheapest listings like it) and whether it fits the farm.

Without a strategy the tab says so and leads into the Atlas planner's strategies. A link into the former Map Device's
parts (a tablet base's affixes, the tablet strategies and rules, crafting) still opens that part below, to read.
"""

from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from queue import Empty, SimpleQueue

from poe2_atlas_looks import SELECT
from poe2_atlas_tree_ui import FONT_STEP
from poe2_device_strip import trade_league
from poe2_farm_card import (EmptyFarm, FarmCard, TabletPanel, farm_view, per_map_key, text as card_text)
from poe2_farming_strategies import load_strategies, strategy as find_strategy
from poe2_language import display_label
from poe2_tablets import (base_name, estimate, load_tablets, market_value, mod_lines, mods_of, parse_tablet,
                          price_label, sought_after, tablet_art)

FARM_CHECKS = "farm_checks"  # profile preference: strategy id -> ticked rows
TEXT = {
    "own": ("Eigene Tafel prüfen", "Eigenes Tablet prüfen", "Check an own tablet"),
    "paste": ("Tafel aus Zwischenablage einfügen", "Tablet aus Zwischenablage einfügen", "Paste a tablet"),
    "paste_hint": ("Im Spiel mit der Maus über die Tafel und Strg+C drücken, dann hier einfügen.",
                   "Im Spiel mit der Maus über das Tablet und Strg+C drücken, dann hier einfügen.",
                   "Hover the tablet in the game and press Ctrl+C, then paste it here."),
    "no_tablet": ("In der Zwischenablage liegt keine Tafel.", "In der Zwischenablage liegt kein Tablet.",
                  "The clipboard holds no tablet."),
    "remove": ("Entfernen", "Entfernen", "Remove"),
    "valuable": ("Wertvoll", "Wertvoll", "Valuable"),
    "normal": ("Normal", "Normal", "Normal"),
    "uses": ("{uses} Nutzungen", "{uses} Nutzungen", "{uses} uses"),
    "market": ("Marktwert ab ≈ {value}", "Marktwert ab ≈ {value}", "Market value from ≈ {value}"),
    "sought": ("begehrt: {mods}", "begehrt: {mods}", "sought: {mods}"),
    "trade_now": ("Trade jetzt: ab {price} ({count} Angebote)", "Trade jetzt: ab {price} ({count} Angebote)",
              "Trade now: from {price} ({count} listings)"),
    "trade_none": ("Trade jetzt: keine gleichen Angebote", "Trade jetzt: keine gleichen Angebote",
                   "Trade now: no listings like it"),
    "trade_wait": ("Trade-Preis wird geprüft …", "Trade-Preis wird geprüft …", "Checking the trade price …"),
    "trade_check": ("Trade-Preis prüfen (1 Suche)", "Trade-Preis prüfen (1 Suche)", "Check trade price (1 search)"),
    "trade_off": ("Trade-Preis gerade nicht abrufbar", "Trade-Preis gerade nicht abrufbar",
                  "Trade price not available right now"),
    "fit_ok": ("Passt zur Farm: {name}", "Passt zur Farm: {name}", "Fits the farm: {name}"),
    "fit_missing": ("Für die Farm fehlt: {mods}", "Für die Farm fehlt: {mods}", "Missing for the farm: {mods}"),
    "fit_other": ("Keine Tafel dieser Farm", "Kein Tablet dieser Farm", "Not a tablet of this farm"),
    "explore": ("Affixe erkunden", "Affixe erkunden", "Explore affixes"),
    "explore_hint": ("★ zählt für {goal}, ◆ ist auf dem Markt begehrt, Preise ab den billigsten Sofortkäufen.",
                     "★ zählt für {goal}, ◆ ist auf dem Markt begehrt, Preise ab den billigsten Instant Buyouts.",
                     "★ counts for {goal}, ◆ is sought on the market, prices from the cheapest instant buyouts."),
    "strategies": ("Strategien", "Strategien", "Strategies"),
    "craft": ("Tafeln craften", "Tablets craften", "Crafting tablets"),
    "market_stand": ("Marktstand {date} · {league}", "Marktstand {date} · {league}", "Market data {date} · {league}"),
    "prefix": ("Präfix", "Prefix", "Prefix"),
    "suffix": ("Suffix", "Suffix", "Suffix"),
}
RARITIES = {"normal": ("Normal", "Normal", "Normal"), "magic": ("Magisch", "Magic", "Magic"),
            "rare": ("Selten", "Rare", "Rare"), "unique": ("Einzigartig", "Unique", "Unique")}
VALUABLE = 2.0  # an own tablet is valuable once a sought-after modifier or GGG's listings put it this far over its base
COPY_FEEDBACK_MS = 1600


def text(key, language, **values):
    if key in TEXT:
        return display_label(TEXT[key], language).format(**values)
    return card_text(key, language, **values)


def chosen_strategy(state):
    """The strategy the Atlas planner set, else None."""
    return find_strategy(load_strategies(), state.strategy) if getattr(state, "strategy", "") else None


def stored_checks(preference, ident):
    """The ticked rows of a strategy from the profile."""
    stored = preference(FARM_CHECKS, {})
    rows = stored.get(ident) if isinstance(stored, dict) else None
    return {key for key in rows if isinstance(key, str)} if isinstance(rows, list) else set()


def own_fit(tablet, groups):
    """("ok", name) when the own tablet is one of the farm's with every required modifier, ("missing", labels) when
    its kind is but modifiers are missing, ("other", "") else."""
    missing = None
    for group in groups:
        base = group["base"]
        if base.startswith("unique:"):
            same = tablet.rarity == "unique" and (tablet.name or "").casefold() in {
                base.removeprefix("unique:").casefold(), group["name"].casefold()}
        else:
            same = base == "any" or base == tablet.base
        if not same:
            continue
        lacking = [label or line for mod, line, label in group["required"] if mod not in tablet.mods]
        if not lacking:
            return "ok", group["name"]
        if missing is None or len(lacking) < len(missing):
            missing = lacking
    return ("missing", missing) if missing else ("other", "")


class FarmPage:
    """One render of the Farm tab into the panel's reader text."""

    # Trade prices of own tablets for this run of the Runbook: raw text -> ("ok", price, count) / ("none",) /
    # ("off",) / ("wait",). GGG counts every search of the computer, so a tablet is checked only on a click
    # (Fabi, 18.12.2026), one after another by a single worker and within the item check's limits.
    prices = {}
    price_jobs = None
    paste_failed = False

    def __init__(self, panel, state, on_change=None):
        self.panel, self.state, self.on_change = panel, state, on_change
        self.language = panel.get_language()
        self.px, self.palette = panel.px, panel.palette
        self.tone = panel.tab_colors.get("farm", panel.palette["gold"])
        self.data = load_tablets()
        self.entry = chosen_strategy(state)
        self.view = None
        self.card = self.tablet_panel = self.empty = None
        self.copied, self.copy_job = "", None
        panel.farm_page = self
        self._build()
        state.watch("hud", self._external_change)

    # Layout -----------------------------------------------------------------------------------------------------
    def _font(self, size, weight="normal", title=False):
        panel = self.panel
        return panel.make_font(panel.title_font if title else panel.ui_font, size + FONT_STEP, weight)

    def _band(self):
        frame = tk.Frame(self.panel.text, bg=self.panel.text["bg"])
        frame.detail_inset = frame.detail_right = 0
        frame.columnconfigure(0, weight=1)
        self.panel.card_grids.append((frame, 1, []))
        self.panel._embed_line(frame)
        return frame

    def _canvas(self, cls, on):
        panel, palette = self.panel, self.palette
        band = self._band()
        canvas = cls(band, ground=panel.text["bg"], card=panel.card_fill(palette["control"]), line=palette["edge"],
                     text=palette["text"], muted=palette["muted"], px=self.px, font=self._font, on=on)
        canvas.grid(row=0, column=0, sticky="ew", pady=(self.px(2), self.px(2)))
        canvas.detail_at_point = canvas.tip_at
        canvas.detail_viewport = panel.text
        # A render after this one or the closed HUD: the "✓ Kopiert" of this one has nothing left to reset.
        canvas.bind("<Destroy>", lambda _event: self._cancel_copy(), add="+")
        if panel.term_tips:
            panel.term_tips.register(canvas)
        return canvas

    def _build(self):
        panel = self.panel
        if self.entry is None:
            self.empty = self._canvas(EmptyFarm, {"choose": self.choose_strategy})
            language = self.language
            self.empty.show(text("empty_title", language), text("empty", language), text("choose", language),
                            fill=self.palette.get("active") or SELECT)
        else:
            self.card = self._canvas(FarmCard, {"fold": self.toggle_fold, "check": self.toggle_check,
                                                "step": self.toggle_step, "fold_step": self.toggle_step_fold,
                                                "tablets": self.toggle_tablets, "show_tablets": self.show_tablets,
                                                "pillar": self.open_pillar, "regex": self.copy_regex,
                                                "change": lambda: self.choose_strategy()})
            self._fill_card()
            if panel.farm_tablets_open:
                if panel.farm_tablets_jump:
                    # Unfolded by a click: the reader goes to them, they may lie below the window.
                    panel.farm_tablets_jump = False
                    panel.guide_section_index = panel.text.index("end-1c")
                self.tablet_panel = self._canvas(TabletPanel, {"tablets": self.toggle_tablets,
                                                               "trade": self.open_trade, "copy": self.copy_search,
                                                               "budget": self.choose_budget})
                self._fill_tablets()
                self._own_tablets()
        linked = panel.guide_sections.get(("farm",), "")
        if linked in ("explore", "strategies", "craft"):
            self._explore(only=linked)

    def _in_map(self):
        return bool(getattr(getattr(self.panel, "app", None), "in_endgame_map", False))

    def checks(self):
        return stored_checks(self.panel._preference, self.entry["id"]) if self.entry else set()

    def _make_view(self):
        panel = self.panel
        return farm_view(self.entry, self.state.tree, self.language, checks=self.checks(), in_map=self._in_map(),
                         folded=panel.farm_folded, tablets_open=panel.farm_tablets_open, copied=self.copied,
                         steps_folded=panel.farm_steps_folded, budget_level=panel.farm_budget)

    def _fill_card(self):
        self.view = self._make_view()
        self.card.show(self.view)
        self._fit()

    def _fill_tablets(self):
        language = self.language
        self.tablet_panel.show(self.view["groups"], text("tablets_title", language),
                               {key: text(key, language) for key in ("required", "bonus", "trade", "copy", "copied")},
                               copied=self.copied, options=self.view["budget_options"], need=self.view["budget_need"])
        self._fit()

    def _fit(self):
        self.panel._fit_card_grids()
        self.panel._schedule_fit()

    # The card's actions -----------------------------------------------------------------------------------------
    def _alive(self):
        return self.panel.farm_page is self and self.panel.tab == "farm" and self.panel.text.winfo_exists()

    def _rerender(self):
        self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _store_checks(self, checks):
        stored = self.panel._preference(FARM_CHECKS, {})
        stored = dict(stored) if isinstance(stored, dict) else {}
        stored[self.entry["id"]] = sorted(checks)
        self.panel._save_preferences(**{FARM_CHECKS: stored})
        if self.card is not None and self.card.winfo_exists():
            self._fill_card()

    def toggle_check(self, key):
        checks = self.checks()
        checks.symmetric_difference_update({key})
        self._store_checks(checks)

    def toggle_step(self, index):
        """A click on a step ticks all of its rows, or clears them when all are ticked."""
        keys = {row["key"] for row in self.view["steps"][index]["rows"]}
        checks = self.checks()
        if keys <= checks:
            checks -= keys
        else:
            checks |= keys
        self._store_checks(checks)

    def toggle_fold(self):
        self.panel.farm_folded = not self.view["folded"]
        self._rerender()

    def toggle_tablets(self):
        """The Tablets row and the panel's ×: unfolds the Tablets and goes there, or folds them."""
        panel = self.panel
        panel.farm_tablets_open = not panel.farm_tablets_open
        panel.farm_tablets_jump = panel.farm_tablets_open
        self._rerender()

    def show_tablets(self):
        """The Tablets chip: unfolds the Tablets if need be and goes there."""
        self.panel.farm_tablets_open = self.panel.farm_tablets_jump = True
        self._rerender()

    def toggle_step_fold(self, key):
        """A click on a step's name folds it or opens it again (Fabi, 21.12.2026)."""
        self.panel.farm_steps_folded = set(self.panel.farm_steps_folded) ^ {key}
        self._rerender()

    def choose_budget(self, level):
        """The tablets' budget: their prices and the Trade button follow it."""
        self.panel.farm_budget = level
        self._rerender()

    def open_pillar(self, pillar):
        """A pillar's chip: the trees on the Atlas planner tab, the rest in the Atlas planner's strategy."""
        panel = self.panel
        if pillar in ("atlas_tree", "league_tree") and getattr(panel, "on_tab_select", None):
            league = self.view.get("league") if pillar == "league_tree" else None
            if self.state.choose_subtree(league or "atlas"):
                self._save()
                self.state.notify("hud", "subtree")
            panel.on_tab_select("tree")
            return
        self.choose_strategy(pillar)

    def choose_strategy(self, pillar=None):
        """The Atlas planner with its strategies, at the strategy and pillar; without the planner the planner tab."""
        panel = self.panel
        opener = getattr(panel, "open_atlas_planner", None)
        if not callable(opener):
            if getattr(panel, "on_tab_select", None):
                panel.on_tab_select("tree")
            return
        opener()
        planner = getattr(getattr(panel, "app", None), "atlas_planner", None)
        show = getattr(planner, "open_strategies", None)
        if callable(show):
            show(self.state.strategy or None, pillar)

    def _copy(self, value, key, redraw):
        try:
            self.panel.clipboard_clear()
            self.panel.clipboard_append(value)
        except tk.TclError:
            return
        self.copied = key
        redraw()
        self._cancel_copy()
        self.copy_job = self.panel.after(COPY_FEEDBACK_MS, lambda: self._copy_done(redraw))

    def _cancel_copy(self):
        if self.copy_job is not None:
            try:
                self.panel.after_cancel(self.copy_job)
            except tk.TclError:
                pass
            self.copy_job = None

    def _copy_done(self, redraw):
        self.copy_job = None
        self.copied = ""
        if self._alive():
            redraw()

    def copy_regex(self):
        self._copy(self.view["regex"], "regex", lambda: self.card.winfo_exists() and self._fill_card())

    def copy_search(self, index):
        group = self.view["groups"][index]
        self._copy(group["search"], f"copy:{index}",
                   lambda: self.tablet_panel is not None and self.tablet_panel.winfo_exists() and self._fill_tablets())

    def trade_url(self, index):
        from poe2_item_actions import market_trade_url
        from poe2_trade_site import trade_site_url
        app = getattr(self.panel, "app", None)
        group = self.view["groups"][index]
        # The chosen budget's query: with as many bonus modifiers as it asks.
        payload = group.get("trades", {}).get(group.get("level")) or group["payload"]
        return trade_site_url(market_trade_url(trade_league(app), payload), app) if payload else ""

    def open_trade(self, index):
        if url := self.trade_url(index):
            webbrowser.open(url)

    # Own tablets ------------------------------------------------------------------------------------------------
    def _own_tablets(self):
        state, language, panel, tone = self.state, self.language, self.panel, self.tone
        count = len(state.own_tablets)
        panel._line(text("own", language) + (f" · {count}" if count else ""), "heading", color_terms=False,
                    glossary=False)
        panel._text_cards(((text("paste", language), tone, False, self._paste),), 1)
        if FarmPage.paste_failed:
            FarmPage.paste_failed = False
            panel._line(text("no_tablet", language), "warning", checkable=False, color_terms=False, glossary=False)
        if not count:
            panel._line(text("paste_hint", language), "muted", checkable=False, color_terms=False, glossary=False)
        for index, raw in enumerate(state.own_tablets):
            tablet = parse_tablet(raw)
            if tablet is None:
                continue
            with panel._detail_block(tone):
                self._own_tablet(tablet, language)
            actions = []
            trade = self.prices.get(tablet.raw)
            if self._can_check() and (trade is None or trade[0] == "off"):
                actions.append((text("trade_check", language), tone, False,
                                lambda tablet=tablet: self._check_price(tablet)))
            actions.append((text("remove", language), self.palette["muted"], False,
                            lambda index=index: self._remove(index)))
            panel._attach_next()
            panel._text_cards(actions, len(actions), bold=False)

    def _own_tablet(self, tablet, language):
        panel, data = self.panel, self.data
        name = tablet.name if tablet.rarity in ("rare", "unique") and tablet.name else ""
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
            verdict.append(text("market", language, value=price_label(value, data)))
        if sought:
            verdict.append(text("sought", language, mods=", ".join(short_line(mod, language, data) for mod in sought)))
        panel._line(" · ".join(verdict), "decision" if valuable else "muted", checkable=False, color_terms=False,
                    glossary=False)
        state_line = {"ok": lambda: text("trade_now", language, price=price_label(trade[1], data), count=trade[2]),
                      "none": lambda: text("trade_none", language), "off": lambda: text("trade_off", language),
                      "wait": lambda: text("trade_wait", language)}.get(trade[0] if trade else "", lambda: "")()
        if state_line:
            panel._line(state_line, "muted", checkable=False, color_terms=False, glossary=False)
        groups = self.view["groups"] if self.view else ()
        verdict, detail = own_fit(tablet, groups)
        if verdict == "ok":
            panel._line(text("fit_ok", language, name=detail), "decision", checkable=False, color_terms=False,
                        glossary=False)
        elif verdict == "missing":
            panel._line(text("fit_missing", language, mods=", ".join(detail)), "warning", checkable=False,
                        color_terms=False, glossary=False)
        else:
            panel._line(text("fit_other", language), "muted", checkable=False, color_terms=False, glossary=False)
        required = {mod for group in groups for mod, _, _ in group["required"]}
        bonus = {mod for group in groups for mod, _, _ in group["bonus"]}
        for position, mod in enumerate(tablet.mods):
            mark = "★ " if mod in required else "+ " if mod in bonus else "·  "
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
        FarmPage.prices[raw] = ("wait",)
        if FarmPage.price_jobs is None:
            FarmPage.price_jobs = SimpleQueue()
            threading.Thread(target=_price_worker, args=(FarmPage.price_jobs,), daemon=True).start()
        outcome = SimpleQueue()
        FarmPage.price_jobs.put((raw, trade_league(app), getattr(app, "market", None), outcome))
        self._rerender()
        self._poll_price(raw, outcome)

    def _poll_price(self, raw, outcome):
        try:
            FarmPage.prices[raw] = outcome.get_nowait()
        except Empty:
            self.panel.after(400, self._poll_price, raw, outcome)
            return
        if self.panel.tab == "farm" and self.panel.text.winfo_exists():
            self._rerender()

    # The former Map Device's parts, opened by a link -------------------------------------------------------------
    def _explore(self, only):
        panel, language, tone = self.panel, self.language, self.tone
        presets = panel.data["tablets"]["presets"]

        def crafting():
            with panel._detail_block(tone):
                panel._device_crafting()
        for key, show in (("explore", self._explore_rows),
                          ("strategies", lambda: panel._device_strategies(presets, tone)), ("craft", crafting)):
            if only == key:
                self._section(key, text(key, language), show)

    def _section(self, key, title, show):
        """A card that folds its part open below it."""
        panel, scope = self.panel, ("farm",)
        expanded = panel.guide_sections.get(scope, "") == key

        def toggle():
            panel.guide_sections[scope] = "" if expanded else key
            self._rerender()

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
        if self.view:
            # The farm's tablets count with their required modifiers and their extras, as in the Map Device strip.
            stars |= {mod for group in self.view["groups"] for mod, _, _ in (*group["required"], *group["bonus"])}
        bases = list(data["bases"])
        base = panel.device_explore if panel.device_explore in data["bases"] else bases[0]
        panel.device_explore = base
        panel._goal_icons([(base_name(key, language, data), self.tone, key == base,
                            lambda key=key: self._explore_base(key), tablet_art(key, data), "atlas_tablets")
                           for key in bases], 4, size=34)
        with panel._detail_block(self.tone):
            if goal is not None:
                panel._line(text("explore_hint", language, goal=display_label(goal.labels, language)), "muted",
                            checkable=False, color_terms=False, glossary=False)
            for mod in mods_of(base, data):
                entry = data["mods"][mod]
                value = market_value(mod, data)
                mark = "★ " if mod in stars else "·  "
                side = text(entry["side"], language)
                price = f"  ·  ≈ {price_label(value, data)}" if value is not None else ""
                panel._line(f"{mark}{side} · " + " · ".join(mod_lines(mod, language, data)) + price
                            + ("  ◆" if sought_after(mod, data) else ""), "list", checkable=False, color_terms=False,
                            glossary=False)
            market = data.get("market")
            if market:
                panel._line(text("market_stand", language, date=market.get("checked", ""),
                                 league=market.get("league", "")),
                            "muted", checkable=False, color_terms=False, glossary=False)

    def _explore_base(self, base):
        self.panel.device_explore = base
        self._rerender()

    # Changes ----------------------------------------------------------------------------------------------------
    def _save(self):
        if self.on_change:
            self.on_change(self.state)

    def _external_change(self, kind):
        if self._alive():
            self.panel.after_idle(lambda: self._alive() and self._rerender())

    def _paste(self):
        try:
            raw = self.panel.clipboard_get()
        except tk.TclError:
            raw = ""
        if self.state.add_own_tablet(raw) is None:
            FarmPage.paste_failed = True
            self._rerender()
            return
        self._save()
        self.state.notify("hud", "device")
        self._rerender()

    def _remove(self, index):
        self.state.remove_own_tablet(index)
        self._save()
        self.state.notify("hud", "device")
        self._rerender()


def clear_map_checks(preference, save):
    """A new map: the ticks of Kaufen and Öffnen start again, of every strategy; Verstehen keeps its ticks."""
    stored = preference(FARM_CHECKS, {})
    if not isinstance(stored, dict):
        return False
    kept = {ident: [key for key in rows if isinstance(key, str) and not per_map_key(key)]
            for ident, rows in stored.items() if isinstance(rows, list)}
    if kept == stored:
        return False
    save(**{FARM_CHECKS: kept})
    return True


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
