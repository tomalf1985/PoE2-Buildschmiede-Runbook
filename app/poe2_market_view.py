"""The market page of the HUD: leagues, categories, price lists, and links into the Lexicon."""

from __future__ import annotations

from dataclasses import replace
import tkinter as tk
import webbrowser
from datetime import datetime
from urllib.parse import quote

from poe2_build_art import build_icon
from poe2_language import display_label
from poe2_market import (
    FALLBACK_LEAGUES, MARKET_ICONS, PAGE_SIZE as MARKET_PAGE_SIZE, MARKET_TYPES, MARKET_UNITS,
    MarketLeague, MarketState, format_price, market_active_league, market_art, market_league_matrix,
    market_league_options, market_rows, market_unit_art, market_url,
)
from poe2_market_history_ui import open_market_history, render_row_trend, row_series
from poe2_overlay_controls import FlowRow
from poe2_overlay_lookup import QUERY_LIMIT, catalogue_entries, lexicon_terms_and_items, search_text
from poe2_overlay_theme_art import mix_color
from poe2_round_art import PILL_RADIUS, disc_icon, pill_image


class MarketViewMixin:
    """Methods of GuideWindow, kept apart to keep the HUD module readable."""

    def _open_market_item_check(self, item_text=None):
        from poe2_item_actions_ui import open_trade_dialog
        from poe2_map_tips_ui import remember_waystone

        if item_text:
            # A copied Waystone tells the map card the tier of the next map (Fabi, 18.12.2026).
            remember_waystone(self.app, item_text)
        open_trade_dialog(self.window, self.theme, self.display_language, self.layout.px, self.app,
                          item_text=item_text)

    def _market_item_check_tile(self, language):
        return ("Check item" if language == "en" else "Item prüfen", "lookup", None, self._open_market_item_check)

    def _market_tiles(self, language, *, start=False):
        # The start page shows every category, so it needs no "Alle Kategorien" tile (Fabi, 18.12.2026, L48).
        for market in MARKET_TYPES:
            label = display_label(MARKET_TYPES[market], language)
            if start and market == "Fragments":
                label = "Endgame"
            elif start and market == "LineageSupportGems" and language == "de":
                label = "Abstammung"
            elif start and market == "PrecursorTablets":
                label = "Tafeln" if language == "de" else "Tablets"
            yield (label, MARKET_ICONS[market], None,
                   lambda market=market: self._set_lookup("market", subcategory=market),
                   None, f"topics/market/{market}")
        if not start and self.desktop_mode and self.allows("endgame"):
            yield self._market_item_check_tile(language)

    def _market_view(self, *, online, refresh=False):
        leagues = self.app.market.get_leagues(online=online, refresh=refresh)
        league_options = market_league_options(leagues)
        available = {league.id for league in league_options}
        # Standard chosen only because the list lacked the current league gives way once that league arrives.
        if self.market_league not in available or getattr(self, "market_league_auto", False) and "" in available:
            self.market_league = league_options[0].id
            self.market_league_auto = bool(self.market_league)
        active = market_active_league(leagues)
        league_id = self.market_league or (active.id if active else "")
        current = not self.market_league and (not leagues or league_id == leagues[0].id)
        state = self.app.market.get(self.market_type, online=online, league=league_id, current=current,
                                    refresh=refresh, unit=self.market_unit)
        if current and not leagues and state.snapshot and state.snapshot.league_id:
            observed = MarketLeague(state.snapshot.league_id, state.snapshot.league_id)
            if market_active_league((observed,)) is None:
                status = "loading" if self.app.market.leagues_pending or state.status == "loading" else "unavailable"
                state = MarketState(None, status)
            elif observed.id != FALLBACK_LEAGUES[0].id:
                league_options = market_league_options((observed,))
        if state.snapshot is not None:
            # The website's price history of the last 48 hours; the list shows its prices without waiting for it.
            history, history_loading = self.app.market.get_history(self.market_type, state.snapshot, online=online,
                                                                   refresh=refresh)
            if history is not None or history_loading:
                state = replace(state, history=history, history_loading=history_loading)
        if ((state.status == "loading" or state.history_loading or self.app.market.leagues_pending)
                and self.market_poll_job is None
                and self.window.winfo_ismapped() and not self.content_hidden):
            self.market_poll_job = self.window.after(80, self._poll_market)
        return state, league_options, "" if current else league_id

    def _market_switch_only(self, key):
        """Whether the market page on screen differs from the next one only in league or price currency."""
        previous = self.last_content
        if previous is None or len(previous) != len(key) or key[:-1] != previous[:-1]:
            return False
        before, after = previous[-1], key[-1]
        if before is None or after is None:
            return False
        # (league options and source league, online, category, league, unit, query, show all)
        return before[0][0] == after[0][0] and before[1:3] == after[1:3] and before[5:] == after[5:]

    def _poll_market(self):
        self.market_poll_job = None
        if (self.guide_section == "lookup" and self.lookup_category == "market" and self.market_type
                and self.window.winfo_ismapped() and not self.content_hidden):
            self.update(self.app.state)

    def _style_market_icon_button(self, button, icon):
        px = self.layout.px
        size = self._icon_pixels(17)
        self._set_hud_icon(button, icon, size, self.theme.accent)
        button.configure(compound="none", width=size + 2 * px(3), height=size + 2 * px(3), padx=0, pady=0)

    def _market_panel(self, parent):
        px, theme = self.layout.px, self.theme
        return self.card_shell(parent, fill=mix_color(theme.control, theme.panel, .22), radius=px(5), inset=px(5))

    def _market_choice_colors(self, selected):
        theme = self.theme
        # Colour direction B (Fabi, 18.12.2026): no frame, the chosen pill in the theme's active colour.
        if selected:
            return theme.active, theme.active, theme.text
        return theme.control, theme.control, theme.text

    def _market_choice(self, parent, label, action, selected=False):
        theme, px = self.theme, self.layout.px
        fill, border, text = self._market_choice_colors(selected)
        # Design C: league and currency choices are round pills.
        surface = self.card_shell(parent, fill=fill, border=border, radius=px(PILL_RADIUS + 2), inset=px(2))
        button = self.small_button(surface.body, label, action)
        button.configure(bg=surface.fill, fg=text, activebackground=surface.fill,
                         activeforeground=theme.accent, highlightthickness=0, padx=px(4), pady=px(3),
                         bd=0, relief="flat", overrelief="flat")
        button.pack(side="right", fill="both", expand=True)
        surface.activate(button)
        button.market_surface = surface
        return button

    def _select_market_choice(self, button, selected):
        fill, border, text = self._market_choice_colors(selected)
        surface = button.market_surface
        self.set_card_shell(surface, fill=fill, border=border)
        if button.cget("bg") != surface.fill or button.cget("fg") != text:
            button.configure(bg=surface.fill, fg=text, activebackground=surface.fill)

    def _market_league_controls(self, parent, leagues, language, on_select):
        theme, px = self.theme, self.layout.px
        panel = self._market_panel(parent)
        panel.pack(fill="x", pady=(0, px(5)))
        group = tk.Frame(panel.body, bg=panel.fill)
        columns = market_league_matrix(leagues)
        heading = "League" if language == "en" else "Liga"
        label = tk.Label(panel.body, text=heading, bg=panel.fill, fg=theme.text, font=self.ui_font(9, "bold"), anchor="w")
        label.grid(row=0, column=0, sticky="nw", padx=(px(3), px(7)), pady=px(4))
        group.grid(row=0, column=1, sticky="ew")
        panel.body.columnconfigure(1, weight=1)
        fonts = (self.ui_font(9), self.ui_font(8))
        cell_width = 0
        tiles = {}
        for column, (name, softcore, hardcore) in enumerate(columns):
            group.columnconfigure(column, weight=1, uniform="market-leagues")
            widths = tuple(font.measure(name) for font in fonts)

            def fit_label(event, widths=widths):
                available = max(1, event.width - px(8))
                fitting = next((font for font, width in zip(fonts, widths) if width <= available), None)
                font = fitting or fonts[-1]
                wrap = 0 if fitting else available
                current = event.widget.winfo_pixels(event.widget.cget("wraplength"))
                if current != wrap or str(event.widget.cget("font")) != str(font):
                    event.widget.configure(wraplength=wrap, font=font)

            for row, (mode, option, tint) in enumerate((("SC", softcore, "#56779d"), ("HC", hardcore, "#a16a45"))):
                if option is None:
                    continue
                button = self._market_choice(group, name, lambda ident=option.id: on_select(ident),
                                             option.id == self.market_league)
                tiles[option.id] = button
                button.configure(width=1, font=fonts[0], anchor="w", justify="left")
                button.bind("<Configure>", fit_label)
                tile = button.market_surface
                badge_color = mix_color(theme.control, tint, .42)
                font = self.ui_font(7, "bold")
                # A round chip: its capsule is a picture behind the text.
                pill = pill_image(tile.body, font.measure(mode) + 2 * px(5), font.metrics("linespace") + 2 * px(1),
                                  self._card_surface(badge_color))
                badge = tk.Label(tile.body, text=mode, image=pill, compound="center", bg=tile.fill, fg=theme.text,
                                 font=font, padx=0, pady=0, bd=0, cursor="hand2")
                badge.pill = pill
                badge.pack(side="left", padx=(px(3), 0))
                badge.bind("<ButtonRelease-1>", lambda _, button=button: button.invoke())
                tile.grid(row=row, column=column, sticky="nsew", padx=px(2), pady=px(2))
                cell_width = max(cell_width, widths[0] + badge.winfo_reqwidth() + px(3) + 2 * (px(2) + px(4) + tile.inset))

        inline_width = len(columns) * cell_width + label.winfo_reqwidth() + px(10)
        stacked = False

        def place_label(width):
            nonlocal stacked
            narrow = width < inline_width
            if stacked != narrow:
                stacked = narrow
                panel.body.columnconfigure(1, weight=int(not narrow))
                panel.body.columnconfigure(0, weight=int(narrow))
                group.grid_configure(row=int(narrow), column=int(not narrow))

        panel.body.bind("<Configure>", lambda event: place_label(event.width))
        place_label(self.route_canvas.winfo_width() - 2 * panel.inset)
        return tiles

    def _render_market(self, parent, market, language):
        state, leagues, source_league = market
        english = language == "en"
        px, theme = self.layout.px, self.theme

        def select_league(league):
            self.market_league, self.market_league_auto = league, False
            self.lookup_page = 0
            self.update(self.app.state)

        def select_unit(unit):
            self.market_unit = unit
            self.update(self.app.state)

        def sync_prices():
            self._market_view(online=self.app.website_enabled, refresh=True)
            self.update(self.app.state)

        choices = tk.Frame(parent, bg=self.hud_bg)
        choices.pack(fill="x", pady=(px(2), px(4)))
        heading = tk.Frame(choices, bg=self.hud_bg)
        heading.pack(fill="x", pady=(0, px(6)))
        heading.columnconfigure(0, weight=1)
        category_art = f"topics/market/{self.market_type}"
        title = tk.Label(heading, text=display_label(MARKET_TYPES[self.market_type], language),
                         bg=self.hud_bg, fg=theme.accent, compound="left", padx=px(2),
                         font=self.ui_font(13, "bold"), anchor="w")
        self._set_hud_icon(title, MARKET_ICONS[self.market_type], self._icon_pixels(20), theme.accent,
                           artwork=category_art)
        title.grid(row=0, column=0, sticky="w")
        stamp_font = self.ui_font(8)
        price_stand = tk.Label(heading, bg=self.hud_bg, fg=mix_color(theme.text, self.hud_bg, .18),
                               font=stamp_font, bd=0, padx=px(2), pady=px(1))
        stamps = ()

        def place_price_stand(width):
            if not stamps:
                price_stand.grid_remove()
                return
            available = width - title.winfo_reqwidth() - px(10)
            inline = next((stamp for stamp, length in stamps if length <= available), None)
            if inline:
                price_stand.configure(text=inline, anchor="e", justify="right", wraplength=0)
                price_stand.grid(row=0, column=1, columnspan=1, sticky="e", padx=(px(6), 0))
            else:
                price_stand.configure(text=stamps[0][0], anchor="w", justify="left", wraplength=max(1, width - px(4)))
                price_stand.grid(row=1, column=0, columnspan=2, sticky="ew", padx=0)

        heading.bind("<Configure>", lambda event: place_price_stand(event.width))
        league_controls = self._market_league_controls(choices, leagues, language, select_league)
        unit_panel = self._market_panel(choices)
        unit_panel.pack(fill="x")
        tk.Label(unit_panel.body, text="Price in" if english else "Preis in", bg=unit_panel.fill, fg=theme.text,
                 font=self.ui_font(9, "bold"), anchor="w").pack(side="left", padx=(px(3), px(7)))
        units = tk.Frame(unit_panel.body, bg=unit_panel.fill, width=1)
        units.pack(side="left", fill="x", expand=True)
        names = {
            "Divine Orb": ("Göttlich", "Divine"),
            "Exalted Orb": ("Erhaben", "Exalted"),
            "Chaos Orb": ("Chaos", "Chaos"),
            "Orb of Annulment": ("Annullierung", "Annulment"),
        }
        unit_controls = []
        unit_tiles = {}
        unit_font = self.ui_font(9)
        unit_icon_size = self._icon_pixels(18)
        gap = px(4)
        for column, unit in enumerate(MARKET_UNITS):
            button = self._market_choice(units, names[unit][language != "de"],
                                         lambda unit=unit: select_unit(unit), unit == self.market_unit)
            self._set_hud_icon(button, "market_currency", unit_icon_size, theme.accent,
                               artwork=market_unit_art(unit))
            button.configure(compound="none", font=unit_font)
            tile = button.market_surface
            units.columnconfigure(column, weight=1, uniform="market-units")
            tile.grid(row=0, column=column, sticky="nsew", padx=(0, gap if column < len(MARKET_UNITS) - 1 else 0))
            unit_controls.append(button)
            unit_tiles[unit] = button

        # The sign comes beside the name only where the whole button fits: measured with the sign, plus the round
        # pill's inset on both sides.
        for button in unit_controls:
            button.configure(compound="left")
        full = max(button.winfo_reqwidth() for button in unit_controls) + 2 * px(2) + px(2)
        for button in unit_controls:
            button.configure(compound="none")

        def fit_unit_labels(event):
            count = len(unit_controls)
            available = (event.width - (count - 1) * gap) // count
            compound = "left" if available >= full else "none"
            for button in unit_controls:
                if str(button.cget("compound")) != compound:
                    button.configure(compound=compound)

        units.bind("<Configure>", fit_unit_labels)
        unit_actions = tuple((button, str(button.cget("text"))) for button in unit_controls)
        unit_image = build_icon(choices, market_unit_art(self.market_unit), self._icon_pixels(13))

        def filter_prices(query):
            self.market_query = query[:QUERY_LIMIT]
            self._set_lookup(page=0)

        filter_bar = tk.Frame(parent, bg=self.hud_bg)
        filter_bar.pack(fill="x")
        if self.app.website_enabled:
            sync_label = "Sync now" if english else "Jetzt synchronisieren"
        else:
            sync_label = "Reload cache" if english else "Cache neu laden"
        sync_button = self._market_choice(filter_bar, sync_label, sync_prices)
        self._style_market_icon_button(sync_button, "refresh")
        sync_button.market_surface.pack(side="right", padx=(px(6), 0))
        search_panel = tk.Frame(filter_bar, bg=self.hud_bg)
        search_panel.pack(side="left", fill="x", expand=True)
        self.inline_search(search_panel, "Search items" if english else "Item suchen", self.market_query,
                           filter_prices, compact=True)

        results, displayed, pending = None, None, None
        date_format = "%Y-%m-%d · %H:%M" if english else "%d.%m.%Y · %H:%M"

        def update_results(next_state, *, force=False):
            nonlocal results, displayed, stamps, pending
            loading = next_state.status == "loading"
            button_state = "disabled" if loading else "normal"
            if sync_button["state"] != button_state:
                sync_button.configure(state=button_state)
            snapshot = next_state.snapshot
            if loading and snapshot is not None and snapshot.rate(self.market_unit) is not None:
                cached = displayed is not None and displayed.status == "cached" and displayed.snapshot == snapshot
                next_state = replace(next_state, status="cached" if cached else "ready")
            if not force and next_state == (pending[1] if pending else displayed):
                return False
            if pending is not None:
                # A newer price list replaces the one still being arranged.
                staged = self.frame_stage[0] if self.frame_stage else None
                self._retire_route_frame(self._cancel_frame_stage() if staged is pending[0] else pending[0])
                pending = None
                if not force and next_state == displayed:
                    return False
            stamps = ()
            if snapshot is not None:
                updated_at = datetime.fromtimestamp(snapshot.timestamp).strftime(date_format)
                stamp = f"{'Price data' if english else 'Preisstand'} {updated_at}"
                frequencies = ("Hourly price data", "Hourly") if english else ("Stündliche Preisdaten", "Stündlich")
                if not self.app.website_enabled:
                    frequencies = ("",)
                cache = "Cache" if next_state.status == "cached" or not self.app.website_enabled else ""
                stamp_texts = [" · ".join(filter(None, (stamp, frequency, cache)))
                               for frequency in frequencies]
                stamps = tuple((value, stamp_font.measure(value)) for value in stamp_texts)
            heading_width = heading.winfo_width()
            place_price_stand(heading_width if heading_width > 1 else self.route_canvas.winfo_width())
            updated = tk.Frame(parent, bg=self.hud_bg)
            self._render_market_results(updated, next_state, language, unit_image, source_league)

            def show():
                nonlocal results, displayed, pending
                pending = None
                if updated.winfo_manager() == "place":
                    updated.place_forget()
                parent.hover_actions = (*unit_actions, *getattr(updated, "hover_actions", ()))
                updated.pack(fill="x")
                if results is not None:
                    self._retire_route_frame(results)
                results, displayed = updated, next_state

            if (results is not None and self._menu_layout_delay() and parent is self.shown_rows
                    and parent.winfo_ismapped()):
                # Keep the current prices in view until the new list is arranged.
                pending = updated, next_state
                self._stage_frame(updated, show)
            else:
                show()
            return True

        def retarget(next_market):
            nonlocal unit_image, source_league
            next_state, _, source_league = next_market
            for unit, button in unit_tiles.items():
                self._select_market_choice(button, unit == self.market_unit)
            for ident, button in league_controls.items():
                self._select_market_choice(button, ident == self.market_league)
            unit_image = build_icon(choices, market_unit_art(self.market_unit), self._icon_pixels(13))
            if self.market_render_job is not None:
                self.window.after_cancel(self.market_render_job)
                self.market_render_job = None

            def render():
                self.market_render_job = None
                if parent is self.route_rows:
                    # Prices are converted into the selected currency even for an unchanged snapshot.
                    update_results(next_state, force=True)

            if self._menu_layout_delay():
                # Tk paints the selected tile in the same idle round, before the new price list keeps it busy.
                self.market_render_job = self.window.after_idle(render)
            else:
                render()

        parent.update_market_results = update_results
        parent.retarget_market = retarget
        update_results(state)

    def _render_market_reference_rates(self, parent, rates, language):
        # Only the exchange factors, without the word "Richtkurs", in larger bold figures: so "Alle Items zeigen" fits
        # beside them (Fabi, 18.12.2026: "Hier verschwenden wir zu viel Platz").
        px, theme = self.layout.px, self.theme
        line = FlowRow(parent, bg=self.hud_bg, gap=px(4))
        line.market_rates = True
        ink = mix_color(theme.text, self.hud_bg, .08)
        size = self._icon_pixels(16)
        font = self.ui_font(10, "bold")
        prefixes = ("", "≈ ", "· ", "· ")
        for prefix, (unit, value) in zip(prefixes, ((self.market_unit, 1), *rates)):
            cell = tk.Label(line, text=prefix + format_price(value, language, unit), font=font,
                            bg=self.hud_bg, fg=ink, compound="right", padx=px(2), pady=px(1), anchor="w")
            cell.image = build_icon(cell, market_unit_art(unit), size)
            if cell.image:
                cell.configure(image=cell.image)
            else:
                name = MARKET_UNITS[unit] if language == "de" else unit
                cell.configure(text=cell["text"] + " " + name)
        return line

    def _render_market_results(self, parent, state, language, unit_image, source_league):
        english = language == "en"
        px, theme = self.layout.px, self.theme
        snapshot = state.snapshot

        def wrap_label(event, inset=0):
            width = max(1, event.width - 2 * inset)
            if event.widget.winfo_pixels(event.widget["wraplength"]) != width:
                event.widget.configure(wraplength=width)

        if snapshot is None and state.status == "loading":
            panel = self._market_panel(parent)
            panel.pack(fill="x", pady=(px(4), 0))
            label = ("Loading market prices…" if english else "Marktpreise werden geladen…") if self.app.website_enabled else (
                "Loading cached prices…" if english else "Preis-Cache wird geladen…")
            message = tk.Label(panel.body, text=label, bg=panel.fill, fg=theme.text, font=self.ui_font(10),
                               anchor="w", justify="left", width=1, padx=px(3), pady=px(5))
            message.pack(fill="x")
            message.bind("<Configure>", lambda event: wrap_label(event, px(3)))
            return

        def toggle_all_prices():
            self.market_show_all = not self.market_show_all
            self._set_lookup(page=0)

        rates = snapshot.reference_rates(self.market_unit) if snapshot is not None else ()
        if rates or not self.market_query:
            metadata = tk.Frame(parent, bg=self.hud_bg)
            metadata.pack(fill="x", pady=(0, px(4)))
            metadata.columnconfigure(0, weight=1)
            line = self._render_market_reference_rates(metadata, rates, language) if rates else None
            if line is not None:
                line.grid(row=0, column=0, sticky="ew")
            if not self.market_query:
                label = ("Popular items" if english else "Wichtige Items") if self.market_show_all else (
                    "All items" if english else "Alle Items zeigen")
                button = self._market_choice(metadata, label, toggle_all_prices)
                button.configure(font=self.ui_font(8, "bold"))
                tile = button.market_surface
                tile.grid(row=0, column=1, sticky="e", padx=(px(4), 0))
                if line is not None:
                    cells = line.winfo_children()
                    line_width = sum(cell.winfo_reqwidth() for cell in cells) + (len(cells) - 1) * line.gap

                    def place_toggle(event):
                        stacked = event.width < line_width + tile.winfo_reqwidth() + px(4)
                        line.grid_configure(columnspan=2 if stacked else 1)
                        tile.grid_configure(row=int(stacked), padx=0 if stacked else (px(4), 0),
                                            pady=(px(2), 0) if stacked else 0)

                    metadata.bind("<Configure>", place_toggle)
        if snapshot is not None and snapshot.rate(self.market_unit) is None:
            if state.status == "loading":
                text = "Loading exchange rate." if english else "Umrechnungskurs wird geladen."
            else:
                text = "Exchange rate unavailable." if english else "Umrechnungskurs nicht verfügbar."
            self.pack_message(parent, text, points=9, padding=2)
        if not self.app.website_enabled and snapshot is None:
            status = "Website content is disabled in Settings." if english else "Website-Inhalte sind in den Optionen deaktiviert."
        elif state.status == "unavailable":
            status = ("Market prices for this league are currently unavailable." if english else
                      "Marktpreise für diese Liga sind derzeit nicht verfügbar.")
        elif snapshot is not None and not snapshot.rows:
            status = "No exchange prices for this league." if english else "Für diese Liga liegen keine Marktpreise vor."
        else:
            status = ""
        if status:
            self.pack_message(parent, status, points=9, padding=2)
        rows = market_rows(self.market_type, snapshot, self.market_query, show_all=self.market_show_all)
        if not rows:
            message = ("No matching items." if english else "Keine passenden Items.") if self.market_query else (
                "No items in this category." if english else "Keine Items in dieser Kategorie.")
            self.pack_message(parent, message, points=10)
        pages = max(1, (len(rows) + MARKET_PAGE_SIZE - 1) // MARKET_PAGE_SIZE)
        page = min(self.lookup_page, pages - 1)
        start = page * MARKET_PAGE_SIZE
        page_rows = rows[start:start + MARKET_PAGE_SIZE]
        history = state.history
        trends = {item.id: row_series(history, item.id, self.market_unit) for item in page_rows} if history else {}
        # A graph column only when one row of the page has a line, then for every row so the prices stay aligned.
        show_trends = any(len(series) >= 2 for series in trends.values())
        trend_actions = []
        lexicon_links = self.lookup_category_available("lexicon")
        list_frame = tk.Frame(parent, bg=parent.cget("bg"))
        if page_rows:
            list_frame.pack(fill="x")
        for index, item in enumerate(page_rows):
            # Design C: every price is a round card of its own.
            quotes = self.card_shell(list_frame, fill=theme.control, border=theme.edge, radius=px(12), inset=px(3))
            quotes.pack(fill="x", pady=(0, px(4)))
            row = tk.Frame(quotes.body, bg=quotes.fill)
            row.pack(fill="x", pady=px(1))
            row.market_card = quotes
            label = item.label(language)
            if self.favorites_visible:
                self.favorite_button(row, ("market", self.market_type, item.id), label).pack(side="left")
            quote = snapshot.quote(item, self.market_unit) if snapshot else None
            price = format_price(quote, language, self.market_unit)
            # The price closes the row on the right; the graph of the last 48 hours stands to the left of it.
            tk.Label(row, text=price, font=self.ui_font(10), bg=quotes.fill, fg=theme.text,
                     image=unit_image if quote is not None else "", compound="right", padx=px(2),
                     anchor="e").pack(side="right", padx=(px(4), px(1)))
            if show_trends:
                chart, hint = render_row_trend(
                    self, row, item, trends.get(item.id, ()), quotes.fill, language,
                    lambda item=item, quote=quote: self._open_market_history(item, quote, history))
                if hint:
                    trend_actions.append((chart, hint))
            artwork = tk.Label(row, bg=quotes.fill, bd=0)
            icon_size = self._icon_pixels(24)
            # The item's picture sits in a dark disc with a thin gold ring.
            ground, edge = mix_color(theme.control, "#000000", .3), mix_color(theme.control, theme.accent, .4)
            artwork.image = disc_icon(artwork, self._icon_pixels(30), art=market_art(item), ground=ground, edge=edge) \
                if build_icon(artwork, market_art(item), icon_size) else None
            if artwork.image:
                artwork.configure(image=artwork.image)
            else:
                fallback = MARKET_ICONS[self.market_type]
                artwork.image = disc_icon(artwork, self._icon_pixels(30), art=f"topics/market/{self.market_type}",
                                          glyph=fallback, color=theme.accent, ground=ground, edge=edge)
                artwork.configure(image=artwork.image)
            artwork.pack(side="left", padx=(px(2), px(4)))
            if lexicon_links:
                self._market_name_link(row, label, item, quotes.fill)
            else:
                name = tk.Label(row, text=label, font=self.ui_font(10), bg=quotes.fill, fg=theme.text,
                                anchor="w", justify="left", width=1)
                name.pack(side="left", fill="x", expand=True)
                name.bind("<Configure>", wrap_label)
        parent.hover_actions = tuple(trend_actions)
        footer = FlowRow(parent, bg=self.hud_bg, gap=px(4))
        footer.pack(fill="x", pady=(px(4), 0))
        if page:
            self.small_button(footer, "‹", lambda: self._set_lookup(page=page - 1))
        if pages > 1:
            tk.Label(footer, text=f"{page + 1} / {pages}", bg=self.hud_bg, fg=theme.text, font=self.ui_font(9))
        if page + 1 < pages:
            self.small_button(footer, "›", lambda: self._set_lookup(page=page + 1))
        source = "On Buildschmiede ↗" if english else "Auf Buildschmiede ↗"
        self.small_button(footer, source, lambda: webbrowser.open(
            market_url(language, self.market_type, source_league)))

    def _open_market_history(self, item, price, history):
        """The detail window of an item's price history, beside the HUD at the height of the pointer."""
        if self.app.locked_mouse_passthrough:
            return None
        league = history.league_id if history is not None else self.market_league
        return open_market_history(self, item, self.market_type, league, self.market_unit, history, price,
                                   anchor=self.window.winfo_pointerxy())

    def _market_name_link(self, row, label, item, fill):
        """The item name opens its lexicon entry: no marker, it turns gold and underlined under the pointer."""
        px = self.layout.px
        cell = tk.Frame(row, bg=fill, width=1)
        cell.pack(side="left", fill="x", expand=True)
        plain, hover = self.ui_font(10), self.ui_font(10, underline=True)
        name = tk.Label(cell, text=label, font=plain, bg=fill, fg=self.theme.text,
                        anchor="w", justify="left", wraplength=px(160), cursor="hand2")
        name.pack(side="left")

        def fit(event):
            width = max(1, event.width)
            if name.winfo_pixels(name["wraplength"]) != width:
                name.configure(wraplength=width)

        cell.bind("<Configure>", fit)
        name.bind("<Button-1>", lambda _event: self._open_market_lexicon(item))
        name.bind("<Enter>", lambda _event: name.configure(fg=self.theme.accent, font=hover))
        name.bind("<Leave>", lambda _event: name.configure(fg=self.theme.text, font=plain))
        if self.desktop_mode:
            self._bind_new_page_tab(name, lambda: self._open_market_lexicon(item))

    def _market_lexicon_entry(self, item):
        language = self.app.language
        key = search_text(item.name)
        _, items = lexicon_terms_and_items(language, self.app.website_lexicon())
        entry = next((entry for entry in items if search_text(entry.target["row"]["name"]) == key), None)
        if entry is None:
            entry = next((entry for entry in catalogue_entries(language, "nodes")
                          if entry.target["facet"] == "support" and search_text(entry.target["row"]["name"]) == key), None)
        return entry

    def _open_market_lexicon(self, item):
        if self.app.locked_mouse_passthrough:
            return
        entry = self._market_lexicon_entry(item)
        if entry is not None:
            self._set_lookup("lexicon", entry=entry)
