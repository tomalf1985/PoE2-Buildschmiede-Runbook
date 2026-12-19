"""Pop-up: build your own Pale Sovereign's Demand and search it on the Trade.

Fabi's choice of 19.12.2026 (L135): all three drafts as big tabs, as the item filter's window has them.
  Frei wählen      the three places of the jewel as tiles, the open one's affinities as round chips, its bonuses below
  Nach Ausrüstung  the tag the own gear carries (Energy Shield …), then the matching affinities of every tier
  Suchen           a search over name, tag and bonus
Every tab sets the same three places. The footer shows the price of that choice, the number in bold text colour with
the currency's picture behind it (Brunnen der Seelen, round 3), and opens the Trade search.

The lexicon card of the jewel opens it ("Selbst zusammenstellen", an affinity chip). Data: app/poe2_affinities.json;
the Trade lists every affinity as a stat of its own, searched without a value (poe2_affinities.search_payload).
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import font as tkfont
import webbrowser

from poe2_affinities import (TIER_WORDS, AffinityPrices, affinity_data, effect_line, matches, search_payload,
                             short_name, tag_label, unique_affinities)
from poe2_build_art import build_icon, item_art_ref
from poe2_hud_icons import hud_icon
from poe2_item_filter_ui import _Looks
from poe2_language import display_label
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon

JEWEL = "Pale Sovereign's Demand"
WIDTH = 460  # logical pixels, as the item filter's pop-up
SHOWN_HITS = 6
PRICE_DELAY = 700  # ms after the last change before the price is asked
PRICE_POLL = 400
PRICE_ICON = 22
TABS = ("pick", "gear", "search")
TEXT = {
    "tab_pick": ("Frei wählen", "Frei wählen", "Pick"),
    "tab_gear": ("Nach Ausrüstung", "Nach Ausrüstung", "By gear"),
    "tab_search": ("Suchen", "Suchen", "Search"),
    "jewel": ("Juwel", "Jewel", "Jewel"),
    "any": ("Beliebig", "Beliebig", "Any"),
    "gear": ("Was trägt deine Ausrüstung?", "Was trägt deine Ausrüstung?", "What does your gear carry?"),
    "items": ("Items mit {tag}", "Items mit {tag}", "Items with {tag}"),
    "placeholder": ("Name, Tag oder Bonus", "Name, Tag oder Bonus", "Name, tag or bonus"),
    "more": ("+{n} weitere", "+{n} weitere", "+{n} more"),
    "nothing": ("Keine Affinität passt", "Keine Affinität passt", "No affinity matches"),
    "price": ("Preis", "Preis", "Price"),
    "no_listing": ("kein Angebot", "kein Angebot", "no listing"),
    "no_price": ("kein Preis", "kein Preis", "no price"),
    "trade": ("Auf Trade suchen", "Auf Trade suchen", "Search on trade"),
}


def say(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def jewel_names(name, language):
    """(title, "Diamant · Juwel") of the unique in the HUD's language: German client names in German, else English."""
    base = affinity_data().get("uniques", {}).get(name, {}).get("base", "")
    title, base_name = name, base
    if language == "de":
        try:
            from poe2_lexicon import base_items, catalogue

            record = next((row for row in catalogue()["items"]
                           if row.get("kind") == "unique" and row.get("name") == name), {})
            title = record.get("de") or name
            base_name = base_items().get(base, {}).get("de") or base
        except Exception:  # noqa: BLE001 - the English names stand in
            logging.debug("Affinitäten: deutsche Namen fehlen.", exc_info=True)
    return title, " · ".join(part for part in (base_name, say("jewel", language)) if part)


def prices_of(app):
    """The app's one AffinityPrices, made on first use."""
    found = getattr(app, "affinity_prices", None)
    if found is None:
        found = AffinityPrices()
        app.affinity_prices = found
    return found


def trade_rates(app):
    """(league, rates) of the price check's Trade league: the currency prices, as the Runebook reads them."""
    from poe2_device_strip import trade_league
    from poe2_market import market_exchange_rates

    league = trade_league(app)
    market = getattr(app, "market", None)
    rates = {}
    if market is not None:
        try:
            state = market.get("Currency", online=True, league=league, current=True)
            rates = market_exchange_rates(state.snapshot, league)
        except (OSError, ValueError, AttributeError):
            rates = {}
    return league, rates


class AffinityPopup(_Looks):
    """Beside the HUD: the jewel, three big tabs, the three places, the price and the Trade search."""

    def __init__(self, app, unique=JEWEL, *, choose=None):
        self.app, self.unique = app, unique
        guide = app.current
        self.guide = guide
        self.language = getattr(app, "language", None) or "hybrid"
        self.window = window = tk.Toplevel(guide.window)
        window.withdraw()
        window.overrideredirect(True)
        family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
        self.setup_looks(window, guide.theme, family, max(1.0, guide.layout.px(100) / 100))
        window.configure(bg=self.colors.shell)
        self.tiers = {tier: rows for tier, _, rows in unique_affinities(unique)}
        self.rows = {row["id"]: row for rows in self.tiers.values() for row in rows}
        self.chosen = dict.fromkeys(self.tiers)
        self.tab = "pick"
        self.open_tier = next(iter(self.tiers), None)
        self.tag = None
        self.keep = []  # pictures of the drawn widgets
        self.price_job = self.poll_job = None
        self.query = tk.StringVar(master=window)
        self.query.trace_add("write", lambda *_: self.fill_results())
        self.entry = None
        self.build()
        if choose in self.rows:
            self.choose(choose, toggle=False, ask=False)
        self.refresh()
        self.place()
        self.ask_price()
        window.bind("<Escape>", lambda _event: self.close())

    # ---------------------------------------------------------------------------------------- words and state

    def t(self, key, **values):
        return say(key, self.language, **values)

    def chosen_ids(self):
        return [row["trade"] for row in self.chosen.values() if row]

    def choose(self, ident, *, toggle=True, ask=True):
        """Sets the affinity on the place of its tier; chosen again it leaves it (toggle)."""
        row = self.rows.get(ident)
        if row is None:
            return
        tier = row["tier"]
        self.chosen[tier] = None if toggle and self.chosen[tier] is row else row
        self.open_tier = tier
        if ask:
            self.refresh(keep_entry=True)
            self.ask_price()

    def show_tab(self, tab):
        self.tab = tab
        self.refresh()
        if tab == "search" and self.entry is not None:
            self.entry.focus_set()

    def open_place(self, tier):
        """A place's tile: opens its affinities on the first tab."""
        self.open_tier = tier
        self.tab = "pick"
        self.refresh()

    def pick_tag(self, tag):
        self.tag = None if tag == self.tag else tag
        self.refresh()

    # ---------------------------------------------------------------------------------------- layout

    def build(self):
        px, colors = self.px, self.colors
        self.shell = tk.Frame(self.window, bg=colors.shell)
        self.shell.pack(fill="both", expand=True, padx=px(14), pady=(px(14), px(12)))
        self.head = tk.Frame(self.shell, bg=colors.shell)
        self.head.pack(fill="x")
        self.fill_head()
        self.tabs = tk.Frame(self.shell, bg=colors.shell)
        self.tabs.pack(fill="x", pady=(px(12), 0))
        self.places = tk.Frame(self.shell, bg=colors.shell)
        self.places.pack(fill="x", pady=(px(10), 0))
        for column in range(len(self.tiers)):
            self.places.columnconfigure(column, weight=1, uniform="places")
        self.footer = tk.Frame(self.shell, bg=colors.shell)
        self.footer.pack(fill="x", side="bottom", pady=(px(12), 0))
        self.page = tk.Frame(self.shell, bg=colors.shell)
        self.page.pack(fill="both", expand=True, pady=(px(10), 0))

    def refresh(self, *, keep_entry=False):
        self.fill_tabs()
        self.fill_places()
        if keep_entry and self.tab == "search" and self.entry is not None and self.entry.winfo_exists():
            self.fill_results()
        else:
            self.fill_page()
        self.fill_footer()
        self.fit()

    def clear(self, frame):
        for child in frame.winfo_children():
            child.destroy()

    def fill_head(self):
        """The jewel like an Atlas map: its picture in the round disc, the name bold, the base below; ✕ at the right."""
        px, colors = self.px, self.colors
        card = self.card(self.head, padx=12, pady=10)
        card.pack(fill="x")
        row = tk.Frame(card.body, bg=card.body.cget("bg"))
        row.pack(fill="x")
        close = self.label(row, "✕", color=colors.muted, points=13, side="right", anchor="n")
        close.configure(cursor="hand2")
        close.bind("<Button-1>", lambda _event: self.close())
        self.close_button = close
        art = item_art_ref(self.unique)
        image = disc_icon(self.window, px(52), art=art or None, glyph=None if art else "inventory",
                          color=colors.text)
        self.keep.append(image)
        tk.Label(row, image=image, bg=row.cget("bg"), bd=0).pack(side="left", padx=(0, px(12)))
        words = tk.Frame(row, bg=row.cget("bg"))
        words.pack(side="left", fill="x", expand=True)
        title, subtitle = jewel_names(self.unique, self.language)
        self.label(words, title, points=14, weight="bold", fill="x", wrap=WIDTH - 140)
        self.label(words, subtitle, color=colors.muted, points=10, fill="x", pady=(px(2), 0))

    def fill_tabs(self):
        """Three big tabs, as the item filter's window has two."""
        self.clear(self.tabs)
        self.tab_pills = {}
        for tab in TABS:
            pill = self.pill(self.tabs, self.t("tab_" + tab), lambda tab=tab: self.show_tab(tab),
                             tone="selected" if tab == self.tab else "plain", size=11, padx=12, pady=5)
            pill.pack(side="left", padx=(0, self.px(6)))
            self.tab_pills[tab] = pill

    def fill_places(self):
        """The jewel's three places as tiles: the tier above, the chosen affinity bold below (or "Beliebig"). The open
        one of the first tab stands in the blue of the chosen."""
        px, colors = self.px, self.colors
        self.clear(self.places)
        self.place_tiles = {}
        selected = self.looks.palette.tones["selected"][0]
        for column, tier in enumerate(self.tiers):
            row = self.chosen[tier]
            lit = self.tab == "pick" and tier == self.open_tier
            card = self.card(self.places, fill=selected if lit else colors.card, padx=10, pady=7)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else px(3), 0))
            surface = card.body.cget("bg")
            self.label(card.body, TIER_WORDS[tier], color=colors.muted, points=9, weight="bold", fill="x")
            name = short_name(row) if row else self.t("any")
            self.label(card.body, name, color=colors.text if row else colors.muted, points=11,
                       weight="bold" if row else "normal", fill="x")
            for widget in (card, card.body, *card.body.winfo_children()):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _event, tier=tier: self.open_place(tier), add="+")
            card.invoke = lambda tier=tier: self.open_place(tier)
            card.surface = surface
            self.place_tiles[tier] = card

    def fill_page(self):
        self.clear(self.page)
        self.entry = None
        getattr(self, "page_" + self.tab)(self.page)

    # ---------------------------------------------------------------------------------------- tab 1: pick freely

    def page_pick(self, parent):
        """The open place's affinities as round chips, the chosen one in blue; its bonuses below."""
        px = self.px
        tier = self.open_tier
        rows = self.tiers.get(tier, ())
        chosen = self.chosen.get(tier)
        entries = [(row["id"], short_name(row)) for row in rows]
        self.chips = []
        flow = self.flow(parent, entries, {chosen["id"]} if chosen else set(), self.choose, width=WIDTH - 28, size=10,
                         into=self.chips)
        flow.pack(fill="x")
        if chosen:
            self.bonuses(parent, chosen).pack(fill="x", pady=(px(8), 0))

    # ---------------------------------------------------------------------------------------- tab 2: by gear

    def page_gear(self, parent):
        """The tags of the own gear as chips; the chosen tag's affinities of every tier as tiles to tick."""
        px, colors = self.px, self.colors
        self.label(parent, self.t("gear"), points=11, weight="bold", fill="x", pady=(0, px(6)))
        tags = list(affinity_data().get("tags", {}))
        entries = [(tag, tag_label({"tag": tag}, self.language)) for tag in tags]
        self.tag_chips = []
        self.flow(parent, entries, {self.tag} if self.tag else set(), self.pick_tag, width=WIDTH - 28, size=10,
                  into=self.tag_chips).pack(fill="x")
        if not self.tag:
            return
        self.gear_tiles = {}
        for tier, rows in self.tiers.items():
            for row in rows:
                if row["tag"] != self.tag:
                    continue
                on = self.chosen[tier] is row
                card = self.card(parent, padx=10, pady=7)
                card.pack(fill="x", pady=(px(6), 0))
                top = tk.Frame(card.body, bg=card.body.cget("bg"))
                top.pack(fill="x")
                icon = hud_icon(top, "checked" if on else "checkbox", px(18), colors.accent if on else colors.muted)
                self.keep.append(icon)
                tk.Label(top, image=icon, bg=top.cget("bg"), bd=0).pack(side="left", padx=(0, px(8)))
                self.label(top, row["name"], points=11, weight="bold", side="left")
                if on:
                    self.bonuses(card.body, row, wrap=WIDTH - 110, framed=False).pack(fill="x", pady=(px(6), 0))
                self._clickable(card, lambda ident=row["id"]: self.choose(ident))
                self.gear_tiles[row["id"]] = card

    # ---------------------------------------------------------------------------------------- tab 3: search

    def page_search(self, parent):
        """A search field over name, tag and bonus; the hits as tiles, a click sets one on its place."""
        px, colors = self.px, self.colors
        field = self.card(parent, fill=colors.field, padx=10, pady=6)
        field.pack(fill="x")
        icon = hud_icon(field.body, "lookup", px(16), colors.muted)
        self.keep.append(icon)
        tk.Label(field.body, image=icon, bg=field.body.cget("bg"), bd=0).pack(side="left", padx=(0, px(8)))
        self.entry = entry = tk.Entry(field.body, textvariable=self.query, bg=field.body.cget("bg"), fg=colors.text,
                                      insertbackground=colors.text, relief="flat", bd=0, highlightthickness=0,
                                      font=self.font(11))
        entry.pack(side="left", fill="x", expand=True)
        self.placeholder = self.label(field.body, self.t("placeholder"), color=colors.muted, points=11)
        self.placeholder.bind("<Button-1>", lambda _event: entry.focus_set())
        self.results = tk.Frame(parent, bg=colors.shell)
        self.results.pack(fill="x")
        self.fill_results()

    def hits(self):
        """[(affinity, line that matched or "")], those of the chosen tag and the lower tiers first."""
        needle = self.query.get()
        found = []
        for tier, rows in self.tiers.items():
            for row in rows:
                line = matches(row, needle, self.language)
                if line is not None:
                    found.append((row, line))
        return found

    def fill_results(self):
        if getattr(self, "results", None) is None or not self.results.winfo_exists():
            return
        px, colors = self.px, self.colors
        if self.placeholder.winfo_exists():
            if self.query.get():
                self.placeholder.place_forget()
            else:
                self.placeholder.place(in_=self.entry, x=0, rely=.5, anchor="w")
        self.clear(self.results)
        self.hit_tiles = {}
        if not self.query.get().strip():
            self.fit()
            return
        hits = self.hits()
        if not hits:
            self.label(self.results, self.t("nothing"), color=colors.muted, points=10, fill="x", pady=(px(8), 0))
        selected = self.looks.palette.tones["selected"][0]
        for row, line in hits[:SHOWN_HITS]:
            on = self.chosen[row["tier"]] is row
            card = self.card(self.results, fill=selected if on else colors.card, padx=10, pady=6)
            card.pack(fill="x", pady=(px(6), 0))
            top = tk.Frame(card.body, bg=card.body.cget("bg"))
            top.pack(fill="x")
            self.label(top, TIER_WORDS[row["tier"]], color=colors.muted, points=9, weight="bold", side="left",
                       padx=(0, px(8)))
            self.label(top, short_name(row), points=11, weight="bold", side="left")
            self.label(top, tag_label(row, self.language), color=colors.muted, points=9, side="right")
            shown = line or effect_line(row["effects"][0], self.language)
            self.label(card.body, shown, color=colors.muted, points=9, wrap=WIDTH - 60, fill="x", pady=(px(2), 0))
            self._clickable(card, lambda ident=row["id"]: self.choose(ident))
            self.hit_tiles[row["id"]] = card
        if len(hits) > SHOWN_HITS:
            self.label(self.results, self.t("more", n=len(hits) - SHOWN_HITS), color=colors.muted, points=9,
                       fill="x", pady=(px(6), 0))
        self.fit()

    # ---------------------------------------------------------------------------------------- shared pieces

    def _clickable(self, card, action):
        def bind(widget):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _event: action(), add="+")
            for child in widget.winfo_children():
                bind(child)
        bind(card)
        card.invoke = action

    def number_disc(self, parent, value):
        size = self.px(20)
        surface = parent.cget("bg")
        canvas = tk.Canvas(parent, width=size, height=size, bg=surface, highlightthickness=0, bd=0)
        canvas.create_oval(1, 1, size - 1, size - 1, fill=mix_color(surface, self.colors.text, .14), width=0)
        canvas.create_text(size / 2, size / 2, text=str(value), fill=self.colors.text, font=self.font(9, "bold"))
        return canvas

    def bonuses(self, parent, row, *, wrap=WIDTH - 90, framed=True):
        """The affinity's bonuses, each with the number of items with a matching modifier in a small disc."""
        px = self.px
        if framed:
            box = self.card(parent, fill=self.colors.field, padx=10, pady=8)
            holder = box.body
        else:
            box = holder = tk.Frame(parent, bg=parent.cget("bg"))
        surface = holder.cget("bg")
        self.label(holder, self.t("items", tag=tag_label(row, self.language)), color=self.colors.muted, points=9,
                   weight="bold", fill="x", pady=(0, px(4)))
        for effect in row["effects"]:
            line = tk.Frame(holder, bg=surface)
            line.pack(fill="x", pady=px(1))
            self.number_disc(line, effect["items"]).pack(side="left", anchor="n", padx=(0, px(8)))
            self.label(line, effect_line(effect, self.language), points=10, wrap=wrap, side="left", fill="x",
                       expand=True)
        return box

    # ---------------------------------------------------------------------------------------- price and Trade

    def price_key(self):
        return AffinityPrices.key(self.unique, self.chosen_ids())

    def price_state(self):
        return prices_of(self.app).price(self.price_key())

    def fill_footer(self):
        """The price at the left, the number bold in text colour with the currency behind it; the Trade at the right."""
        px, colors = self.px, self.colors
        self.clear(self.footer)
        self.trade_button = self.pill(self.footer, self.t("trade"), self.open_trade, tone="primary", size=11,
                                      padx=14, pady=5)
        self.trade_button.pack(side="right")
        online = getattr(self.app, "website_enabled", True) is True
        if not online:
            return
        price = tk.Frame(self.footer, bg=colors.shell)
        price.pack(side="left", pady=(px(4), 0))
        state = self.price_state()
        self.label(price, self.t("price"), color=colors.muted, points=10, side="left", padx=(0, px(6)))
        if state is None or state[0] == "wait":
            self.price_label = self.label(price, "…", points=13, weight="bold", side="left")
        elif state[0] == "ok":
            from poe2_market import market_unit_art
            from poe2_price_summary import price_text

            quote = state[2].priced_in() if state[2] is not None else None
            text = price_text(quote.value, self.language) if quote else "…"
            self.price_label = label = self.label(price, text + " ", points=13, weight="bold", side="left")
            if quote and (art := build_icon(label, market_unit_art(quote.unit), px(PRICE_ICON))):
                label.configure(image=art, compound="right")
                self.keep.append(art)
        else:
            word = "no_listing" if state[0] == "none" else "no_price"
            self.price_label = self.label(price, self.t(word), color=colors.muted, points=10, side="left")

    def ask_price(self):
        """The price of the choice a moment after the last click, through the price check's limits."""
        if getattr(self.app, "website_enabled", True) is not True:
            return
        if self.price_job is not None:
            self.window.after_cancel(self.price_job)
        self.price_job = self.window.after(PRICE_DELAY, self._ask_now)

    def _ask_now(self):
        self.price_job = None
        if not self.window.winfo_exists():
            return
        league, rates = trade_rates(self.app)
        key = self.price_key()
        prices = prices_of(self.app)
        if not rates:
            prices.settle(key, ("off",))
        elif prices.ask(key, league, rates):
            self._poll(key)
            return
        self.fill_footer()

    def _poll(self, key):
        self.poll_job = None
        if not self.window.winfo_exists():
            return
        state = prices_of(self.app).price(key)
        if state is not None and state[0] == "wait":
            self.poll_job = self.window.after(PRICE_POLL, self._poll, key)
        if key == self.price_key():
            self.fill_footer()

    def trade_url(self):
        from poe2_device_strip import trade_league
        from poe2_item_actions import market_trade_url

        return market_trade_url(trade_league(self.app), search_payload(self.unique, self.chosen_ids()))

    def open_trade(self):
        try:
            url = self.trade_url()
        except ValueError:
            logging.warning("Affinitäten: keine Trade-Liga.", exc_info=True)
            return
        webbrowser.open(url)

    # ---------------------------------------------------------------------------------------- window

    def fit(self):
        """As tall as the content, at most the work area; the footer stays visible."""
        window = self.window
        if not window.winfo_exists() or not window.winfo_viewable():
            return
        window.update_idletasks()
        x, y = window.winfo_x(), window.winfo_y()
        area = self.area((x, y))
        height = min(self.shell.winfo_reqheight() + self.px(26), area[3] - area[1] - self.px(16))
        y = min(y, area[3] - height - self.px(8))
        window.geometry(f"{self.px(WIDTH)}x{height}+{x}+{max(area[1], y)}")

    def area(self, point):
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "work_area"):
            try:
                found = native.work_area(point=point)
                if found:
                    return found
            except (OSError, tk.TclError):
                pass
        return 0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight()

    def place(self):
        """Beside the HUD, on the side with room; topmost, taking clicks and the keyboard (the search field)."""
        window, px = self.window, self.px
        hud = self.guide.window
        window.update_idletasks()
        hud_x, hud_y, hud_width = hud.winfo_rootx(), hud.winfo_rooty(), hud.winfo_width()
        left, top, right, bottom = self.area((hud_x, hud_y))
        width = px(WIDTH)
        height = min(self.shell.winfo_reqheight() + px(26), bottom - top - px(16))
        x = hud_x - width - px(10)
        if x < left:
            x = min(hud_x + hud_width + px(10), right - width)
        y = min(max(top, hud_y), bottom - height - px(8))
        window.geometry(f"{width}x{height}+{max(left, x)}+{max(top, y)}")
        window.deiconify()
        window.lift()
        window.attributes("-topmost", True)
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "set_click_mode"):
            try:
                window.update_idletasks()
                native.set_click_mode(window, False)
            except (OSError, tk.TclError):
                logging.debug("Affinitäten: Pop-up nimmt keine Klicks.", exc_info=True)
        track = getattr(self.app, "track_price_window", None)
        if callable(track):
            track(window)
        window.focus_force()

    def lift(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self):
        for job in (self.price_job, self.poll_job):
            if job is not None:
                try:
                    self.window.after_cancel(job)
                except tk.TclError:
                    pass
        if self.window.winfo_exists():
            self.window.destroy()


def open_popup(app, unique=JEWEL, choose=None):
    """The pop-up for the unique; an open one takes the affinity and comes to the front."""
    popup = getattr(app, "affinity_popup", None)
    if popup is not None and popup.window.winfo_exists() and popup.unique == unique:
        if choose:
            popup.tab = "pick"
            popup.choose(choose, toggle=False)
        popup.lift()
        return popup
    if popup is not None:
        popup.close()
    popup = AffinityPopup(app, unique, choose=choose)
    app.affinity_popup = popup
    return popup
