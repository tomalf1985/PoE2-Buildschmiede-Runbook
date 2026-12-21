"""The price check views the options offer. All share TradeDialog's search state; each lays it out differently.

classic  everything by section (TradeDialog itself)
compact  one card for item and modifiers, folds for free affixes and filters, the listings below
columns  modifiers left, listings right, searching again by itself after a change
price    the cheapest price first, the search folded below the listings
tabs     listings, modifiers and filters as tabs, the chosen modifiers as chips
quick    a small window beside the mouse, the full view on request
table    the listings as a table of the chosen modifiers' values
compare  each listing's values against the item's own
verdict  what the item sells for, with its own search, how sure it is and what a free affix adds
market   an item the market prices know, whatever the options name: its price in a currency of choice
sidebar  a strip at the screen edge that keeps every check of the session
toast    one line beside the mouse that closes by itself
"""

from dataclasses import replace
import math
from pathlib import Path
import re
from threading import Thread
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from types import SimpleNamespace

from poe2_atlas_looks import LEVEL_COLORS, STATUS_COLORS as STATUS_TONES, LookCanvas, disc, fit, measure
from poe2_build_import_interface_controls import Pill, RoundCard, ground_of
from poe2_build_art import build_icon
from poe2_build_items import item_card, rarity_color
from poe2_hud_icons import hud_icon
from poe2_item_actions import (ATTRIBUTE_BASES, BASE_RARITIES, listing_age, market_archetype, market_archetype_first,
                               market_base_pair, market_exceptional, market_high_resistances, market_own_base,
                               market_socket_limit, trade_item, trade_league_name)
from poe2_item_actions_ui import DEFAULT_TOLERANCE, TradeDialog
from poe2_market import MARKET_UNITS, market_art, market_exchange_rates, market_unit_art
from poe2_market_history import DETAIL_HOURS, HOUR, ROW_HOURS, history_series, series_stats
from poe2_market_history_ui import draw_line, open_market_history, row_series
from poe2_overlay_base import DANGER, GOLD, MUTED, SUCCESS
from poe2_overlay_controls import FlowRow, brand_icon
from poe2_overlay_theme_art import mix_color
from poe2_prose import prose_label
from poe2_round_art import pill_image
import poe2_price_log as price_log
from poe2_price_summary import (count_text, listed_text, modifier_values, price_text, row_value, sale_prices,
                                sale_range, short_label, shown_quote, shown_text, summarize_prices, unit_label,
                                value_of)
from poe2_price_verdict import (BONE_PARTS, STRONG_ROLL, TOTAL_NAMES, TOTAL_SCORES, Loosen, Reason, affix_upgrades,
                                assess,
                                desecrate_text, filter_score, loosen_choices, missing_drivers, price_reasons, slam_text,
                                kombi_reason, rarity_reason, resistance_name, smart_selection, socket_reason,
                                verdict_sentences)
from poe2_stack_amounts import stack_amounts, stacks
from poe2_trade_interest import every_line, tier_quality
from poe2_tablets import chip_text, parse_tablet, sell_tip, text as tablet_text, tablet_chip
from poe2_well_of_souls import veiled_sides

DEFAULT_VIEW = "classic"
# Opened without a copied item, a small view opens this full one instead; "Full view" opens it, too.
# Every other view hands over to the detailed one: all modifiers, filters and ways to refine the search.
FULL_VIEW = "classic"
# A change of the search runs it again after this pause, so typing a bound does not search on every key.
AUTO_DELAY = 700
# Columns of the chosen modifiers in the table and comparison; more would not fit the window.
VALUE_COLUMNS = 4
TOAST_SECONDS = 4
HISTORY_LIMIT = 20
# Verdict's chips by the kind of value, from the colours the Runbook already gives them: white for totals and the
# base (Fabi, 18.12.2026: no gold), blue and violet for prefix and suffix, the rune teal for implicits, the abyss
# green for desecrated modifiers and the item card's colours for fractured, crafted and corrupted ones. The colour
# marks the dot and the bounds; a chosen chip itself is the theme's blue.
CHIP_COLORS = {"total": "#ece8e1", "Prefix": "#7fa6ea", "Suffix": "#b9a3f0", "implicit": "#8bd4dd",
               "desecrated": "#b8d77d", "fractured": "#e4c782", "crafted": "#b8daf2", "rune": "#b8daf2",
               "corrupted": "#e36a62", "other": "#b9b5ad", "base": "#d6dbe2", "unique": "#d38b52"}
NUMBER_TEXT = re.compile(r"\d+(?:\.\d+)?")
# A copied tablet's chips (Fabi's choice A, 20.12.2026): as large as in the design under the name, smaller in the quick
# look; blue for a good tablet and green for a great one, the colours of "good" and of the top level of the Atlas
# planner's ratings.
TABLET_CHIP = {"points": 13, "tall": 34, "icon": 18}
SMALL_TABLET_CHIP = {"points": 11, "tall": 27, "icon": 14}
TABLET_COLORS = {"good": LEVEL_COLORS[2], "great": LEVEL_COLORS[3]}
# The two prices to list for as tiles, each captioned by a small chip (Fabi's choice A, 20.12.2026: "Schnell weg wird
# dann grün und Mit Geduld wird gelb"): "Schnell weg" in the green of "Sicher", "Mit Geduld" in the HUD's gold. The
# website's sand (#b9a482) reads beige beside that green, the amber of "Mittel" (#e3a84c) as a warning in the same box.
SALE_TONES = {"quick": STATUS_TONES["ok"], "patient": GOLD}
SALE_ICONS = {"quick": "bolt", "patient": "hourglass"}
# Logical pixels between the tiles and inside each.
SALE_GAP, SALE_TILE_PAD = 10, (12, 10)
TIP_DELAY = 400  # ms over the i before its tooltip shows, as over a term in the HUD (poe2_term_tooltip.DELAY_MS)
TIP_WIDTH = 340  # logical pixels a tooltip line wraps at, as in the HUD (poe2_term_tooltip.MAX_WIDTH)


class _Fold:
    """A bar that opens and closes a part of a view; the part is built on its first opening. A `headless` fold keeps
    its bar out of sight: a button elsewhere opens it (the verdict's "Ergebnis verbessern" row), and its part opens
    with a gap above it."""

    OPEN_GAP = 14

    def __init__(self, dialog, parent, caption, summary, build, *, shown=False, eager=False, pady=(4, 0),
                 headless=False):
        self.dialog, self.parent, self.caption, self.summary, self.build = dialog, parent, caption, summary, build
        self.headless = headless
        px = dialog.px
        self.bar = tk.Frame(parent, bg=dialog.panel)
        if not headless:
            self.bar.pack(fill="x", pady=tuple(px(value) for value in pady))
        self.button = ttk.Button(self.bar, command=self.toggle, cursor="hand2", takefocus=False,
                                 style=dialog._link(dialog.panel, points=getattr(dialog, "FOLD_POINTS", 10)))
        self.button.pack(side="left")
        self.note = dialog._label(self.bar, color=dialog.colors.muted, points=getattr(dialog, "FOLD_NOTE_POINTS", 9))
        self.note.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        dialog._wrap(self.note)
        self.body = None
        self.shown = False
        if eager:
            self._build()
        self.show(shown)
        dialog.folds.append(self)

    def _build(self):
        self.body = tk.Frame(self.parent, bg=self.dialog.panel)
        self.build(self.body)

    def show(self, shown):
        self.shown = shown
        if shown and self.body is None:
            self._build()
        if self.body is not None:
            if shown and self.headless:
                self.body.pack(fill="x", pady=(self.dialog.px(self.OPEN_GAP), 0))
            elif shown:
                self.body.pack(fill="x", after=self.bar)
            else:
                self.body.pack_forget()
                if not self.parent.pack_slaves() and not self.parent.grid_slaves():
                    # Tk keeps the size of a frame whose last part left: the closed part's room stayed below the
                    # buttons, and the window could not shrink (Fabi, 21.12.2026). Asked for anew, it is empty.
                    self.parent.configure(height=1)
        self.refresh()

    def toggle(self):
        """Opened or closed by its bar, the window takes the part's height and gives it back."""
        self.show(not self.shown)
        if self.dialog.shown and self.dialog.window.winfo_exists():
            self.dialog._fit_to_content()

    def refresh(self):
        if not self.button.winfo_exists():
            return
        caption = self.caption() if callable(self.caption) else self.dialog.text(*self.caption)
        self.button.configure(text=f"{caption}  {'▾' if self.shown else '▸'}")
        # A summary may end in a picture: (text, picture), such as the cheapest price and its currency.
        summary = "" if self.shown else self.summary()
        text, art = summary if isinstance(summary, tuple) else (summary, None)
        self.note.configure(text=text, image=art or "", compound="right" if art else "none")
        self.note.image = art
        # A view whose buttons open its folds names their state there as well (VerdictView._folds_changed).
        changed = getattr(self.dialog, "_folds_changed", None)
        if changed is not None:
            changed()


class CompactView(TradeDialog):
    """One card for item and modifiers without section captions; free affixes and filters fold away."""
    VIEW = "compact"
    WIDTH = 600
    MORE_CAPTION = ("Filter", "Filters")
    # Search again by itself once a search ran and the search changed.
    AUTO_SEARCH = False
    # The currency icon beside the price as a part of the price's line height (_price_icon_px); the orbs' art
    # leaves a margin, so a little more than the line stands as tall as the digits.
    PRICE_ICON_LINE = 1.1

    def __init__(self, *args, **options):
        self.folds = []
        self.auto_job = None
        self.searched = False
        # A copied tablet's chips (_draw_tablet): their row, what it shows, the i's tooltip and its timer.
        self.tablet_row = self.tablet_shown = None
        self.tip = self.tip_job = None
        # True while a search is being started: its listings are cleared before its request is on its way.
        self.search_starting = False
        super().__init__(*args, **options)

    # ---- layout pieces shared by the views

    def _compose(self):
        self.folds = []
        item = self._card(self.form)
        self._item_header(item.body, tolerance=False, icon=40, points=15)
        with self._filter_part(item.body):
            self._compact_mods(item.body)
            self._more_filters(item.body, prices=True, tolerance=True)
        offers = self._card(self.form, pady=(0, 0))
        self._offer_panel(offers.body, title=self._offers_caption(), prices=False)
        self._small_caption(self.offer_title)
        self._compact_footer()

    def _compact_footer(self):
        footer = self._footer(search=self.text("Neu suchen", "Search again"), trade=self.text("Trade ↗", "Trade ↗"),
                              crafter=self.text("Crafter ↗", "Crafter ↗"))
        self._detailed_button(footer).pack(side="right", padx=(0, self.px(8)))
        return footer

    def _detailed_button(self, parent, *, primary=False, close=True):
        """The way into the detailed view, with this item and the modifiers chosen here."""
        px = self.px
        self.detailed_button = ttk.Button(
            parent, text=self.text("Ausführlich", "Detailed"), command=lambda: self._open_full(close=close),
            style="Primary.Trade.TButton" if primary else "Outline.Trade.TButton", cursor="hand2",
            padding=(px(12), px(4)) if primary else (px(14), px(5)))
        return self.detailed_button

    def _small_caption(self, label):
        label.configure(font=(self.family, 8, "bold"), fg=self.colors.muted)

    def _offers_caption(self):
        order = self.price_order.get().upper()
        return f"{self.text('ANGEBOTE', 'LISTINGS')} · {order}"

    def _compact_mods(self, parent):
        """The modifier rows without captions and the free affixes behind "+ Add modifier"."""
        self._filters(parent, compact=True)
        if not self.listing.unique:
            self.slot_fold = _Fold(self, parent, ("+ Mod hinzufügen", "+ Add modifier"), self._slot_summary,
                                   lambda _: None)
            self.slot_fold.button.configure(command=self._toggle_slots)
            # The free slots stay open for the next item of the same window.
            self.slot_fold.shown = self.show_empty.get()
            self.slot_fold.refresh()
        else:
            self.slot_fold = None

    def _toggle_slots(self):
        self.show_empty.set(not self.show_empty.get())
        self.slot_fold.shown = self.show_empty.get()
        self._render_empty_slots()

    def _slot_summary(self):
        free = self._free_slots()
        parts = []
        for side, one, many, one_en, many_en in (("Prefix", "freies Präfix", "freie Präfixe", "open prefix",
                                                  "open prefixes"),
                                                 ("Suffix", "freies Suffix", "freie Suffixe", "open suffix",
                                                  "open suffixes")):
            if count := free.get(side):
                parts.append(f"{count} " + self.text(one if count == 1 else many, one_en if count == 1 else many_en))
        return " · ".join(parts) or self.text("Kein Slot frei", "No open slot")

    def _slots_changed(self):
        fold = getattr(self, "slot_fold", None)
        if fold is not None:
            fold.refresh()

    def _more_filter_parts(self):
        """The fold names rarity and status, and everything else that differs from the defaults."""
        parts = [self.rarity.get(), self.availability.get()]
        if self._choice_key(self.LISTED, self.listed):
            parts.append(self.listed.get())
        if self._base_value():
            parts.append(self.base_choice.get())
        for choices, ranges in ((self.LEVELS, self.level_filters), (self.TRAITS, self.trait_filters)):
            for key, german, english in choices:
                checked, lower, upper = ranges[key]
                if checked.get():
                    parts.append(f"{self.text(german, english)} {lower.get().strip() or '…'}–{upper.get().strip() or '…'}")
        if not self._corruption_shown() and (scope := self._corruption_note()):
            parts.append(scope)
        parts.extend(self.terms(german, english, english) for key, german, english in self.STATES
                     if key in self.state_filters and self.state_filters[key].get())
        if self.tolerance.get().strip() not in (DEFAULT_TOLERANCE, ""):
            parts.append(f"± {self.tolerance.get().strip()} %")
        if self.currency:
            parts.append(next(self.terms(german, unit, unit) for ident, unit, german in self.CURRENCIES
                              if ident == self.currency))
        if self.price_minimum.get().strip() or self.price_maximum.get().strip():
            parts.append(f"{self.text('Preis', 'Price')} {self.price_minimum.get().strip() or '…'}–"
                         f"{self.price_maximum.get().strip() or '…'}")
        return parts

    def _filters_refreshed(self):
        title = getattr(self, "offer_title", None)
        if title is not None and title.winfo_exists():
            title.configure(text=self._offers_caption())
        for fold in self.folds:
            fold.refresh()

    def _mod_chips(self, parent, *, chosen_only=False, add=None):
        """The modifiers as chips; `chosen_only` lists only those in the search, `add` ends with "+ Mod"."""
        for child in parent.winfo_children():
            child.destroy()
        for controls in self.filter_rows:
            # A total the search leaves out would repeat its lines as a chip of its own.
            if not controls.checked.get() and (chosen_only or controls.total):
                continue
            label = short_label(self._row_text(controls.modifier))
            self._chip(parent, controls, f"Σ {label}" if controls.total else label)
        if add:
            more = tk.Label(parent, text=self.text("+ Mod", "+ Mod"), bd=0, padx=self.px(8), pady=self.px(2),
                            font=(self.family, 9), cursor="hand2", bg=self.panel, fg=self.colors.text)
            more.bind("<Button-1>", lambda _: add())
        parent.reflow()

    # ---- prices

    def _summary(self):
        rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        return summarize_prices(((offer.amount, offer.currency) for offer, _, _ in self.offers), rates)

    def _shown(self, amount, currency, rates=None):
        """(text, currency) of a price the listings give, as the HUD writes prices (shown_text): 1,43 Chaos Orbs
        "10" Exalted Orbs."""
        rates = rates or self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        return shown_text(amount, currency, rates, self.language)

    def _price_line(self, parent, *, points=26, wrap=True, note=9):
        """"ab 1 ⬤ Exalted · 7 ähnliche Angebote" with the cheapest listing's currency icon. `wrap` breaks the note
        to the width it gets; a line in a row of its own (the notice) keeps it on one line, as breaking it there
        would change the row's width again and again."""
        line = tk.Frame(parent, bg=ground_of(parent))
        self.price_big = tk.Label(line, text="…", bg=line.cget("bg"), fg=self.colors.text, bd=0,
                                  font=(self.heading_family, points, "bold"))
        self.price_big.pack(side="left")
        self.price_icon = tk.Label(line, bg=line.cget("bg"), bd=0)
        self.price_icon.pack(side="left", padx=(self.px(5), self.px(8)))
        self.price_note = self._label(line, "", color=self.colors.muted, points=note)
        self.price_note.pack(side="left", fill="x", expand=True)
        if wrap:
            self._wrap(self.price_note)
        return line

    def _price_icon_px(self, icon):
        """The currency icon's size in pixels: at least `icon`, and a little more than the price's line, so the orb
        (its art leaves a margin) stands as tall as the digits whatever the screen's scale makes of the font
        (Fabi, 18.12.2026: the Regal Orb read smaller than "1–1,2")."""
        try:
            line = tkfont.Font(font=self.price_big.cget("font")).metrics("linespace")
        except tk.TclError:
            line = 0
        return max(self.px(icon), round(line * self.PRICE_ICON_LINE))

    def _show_price(self, summary, *, icon=22):
        if summary is None and self.market_quote is not None:
            # An item the market prices know: their price, until a search finds listings.
            quote = self.market_quote[0]
            self.price_big.configure(text=price_text(quote.value, self.language, quote.unit))
            art = build_icon(self.price_icon, market_unit_art(quote.unit), self._price_icon_px(icon))
            self.price_icon.configure(image=art or "")
            self.price_icon.image = art
            self.price_note.configure(text=self._market_note())
            return
        if summary is None:
            self.price_big.configure(text="–" if self.searched and self.request_job is None else "…")
            self.price_icon.configure(image="")
            self.price_note.configure(text=self.message.cget("text"))
            return
        amount, unit = self._shown(summary.amount, summary.currency)
        self.price_big.configure(text=f"{self.text('ab', 'from')} {amount}")
        art = build_icon(self.price_icon, market_unit_art(unit), self._price_icon_px(icon))
        self.price_icon.configure(image=art or "")
        self.price_icon.image = art
        # The currency is the picture beside the price, not a word as well (Fabi, 20.12.2026).
        note = [self.text(f"{summary.count} ähnliche Angebote" if summary.count != 1 else "1 ähnliches Angebot",
                          f"{summary.count} similar listings" if summary.count != 1 else "1 similar listing")]
        if summary.alike > 1:
            note.append(self.text(f"{summary.alike} davon für {amount}", f"{summary.alike} of them at {amount}"))
        if scope := self._corruption_note():
            note.append(scope)
        self.price_note.configure(text=" · ".join(note))

    def _status(self, message):
        super()._status(message)
        if getattr(self, "price_note", None) is not None and self.price_note.winfo_exists() and not self.offers:
            self._show_price(None)

    # ---- searching again by itself

    def _search_offers(self, cursor=None, reason=None):
        self.searched = True
        if self.auto_job is not None:
            self.window.after_cancel(self.auto_job)
            self.auto_job = None
        self.search_starting = True
        try:
            super()._search_offers(cursor, reason)
        finally:
            self.search_starting = False
        if self.tablet_row is not None and self.request_job is None:
            # The search did not start (no league, website content off): the tablet's chips go by what stands.
            self._offers_changed()

    def _offer_error(self, code, wait=None):
        super()._offer_error(code, wait)
        if self.tablet_row is not None:
            # GGG answered with no listings (busy, limit, offline): the tablet's chips go by what stands, a full
            # Delirium tablet by its base.
            self._offers_changed()

    def _take_over(self, handover):
        taken = super()._take_over(handover)
        self.searched = self.searched or taken
        return taken

    def _query_changed(self, *_):
        super()._query_changed()
        if self.AUTO_SEARCH and self.searched and self.listing:
            if self.auto_job is not None:
                self.window.after_cancel(self.auto_job)
            self.auto_job = self.window.after(AUTO_DELAY, self._auto_search)

    def _auto_search(self):
        self.auto_job = None
        if self.request_job is not None:
            self.auto_job = self.window.after(AUTO_DELAY // 2, self._auto_search)
            return
        self._search_offers(reason="Filter geändert, Ansicht sucht selbst")

    def _on_destroy(self, event):
        if event.widget is self.window and self.auto_job is not None:
            self.window.after_cancel(self.auto_job)
            self.auto_job = None
        if event.widget is self.window and self.tip_job is not None:
            try:
                self.window.after_cancel(self.tip_job)
            except tk.TclError:
                pass
            self.tip_job = None
        super()._on_destroy(event)

    # ---- a copied tablet's worth

    def _tablet_row(self, parent, place, *, small=False):
        """The row of a copied tablet's chips in `parent`, None for any other item; `place(row)` shows it there.
        Empty and unshown until the price check, or a Delirium tablet's base, has a word on it."""
        self.tablet_row = self.tablet_shown = None
        if getattr(self.listing, "category", "") != "map.tablet" or not self.raw:
            return None
        row = FlowRow(parent, bg=ground_of(parent), gap=self.px(8))
        row.place_row, row.small = place, small
        self.tablet_row, self.tablet_shown = row, None
        return row

    def _tablet_searching(self):
        """True while a search for this check runs, starts or waits to start by itself."""
        return (self.request_job is not None or self.auto_job is not None or self.open_search_waits
                or self.search_starting)

    def _draw_tablet(self, found, rates):
        """The chips of a copied tablet by what the price check found for it (`found`, its Assessment or None),
        Fabi's choice A of 20.12.2026: "Gutes Tablet" from about 10 Chaos Orbs, "Sehr gutes Tablet" from 1 Divine Orb
        with "Lieber verkaufen" and its i beside it, the reason after a dot (poe2_tablets.tablet_chip). None while a
        free affix is tried: that price is not this item's."""
        row = self.tablet_row
        if row is None or not row.winfo_exists():
            return
        tablet = parse_tablet(self.raw) if self.raw and getattr(self, "trial", None) is None else None
        price = (found.low, found.summary.currency) if found is not None else None
        chip = tablet_chip(tablet, price, rates, reliable=found is not None and found.level != "unsure",
                           searching=self._tablet_searching())
        if chip == self.tablet_shown:
            return
        self.tablet_shown = chip
        self._hide_tip()
        for child in row.winfo_children():
            child.destroy()
        if chip is None:
            if row.winfo_manager() == "grid":
                row.grid_remove()
            elif row.winfo_manager():
                row.pack_forget()
            return
        color, sizes = TABLET_COLORS[chip.tier], SMALL_TABLET_CHIP if row.small else TABLET_CHIP
        ground = row.cget("bg")
        label, reason = chip_text(chip, self.language)
        _TabletChip(row, ground=ground, px=self.px, font=self._tablet_font, **sizes).show(label, color, reason=reason)
        if chip.sell:
            title = tablet_text("chip_sell", self.language)
            tip = (title, sell_tip(chip, self.language))
            advice = _TabletChip(row, ground=ground, px=self.px, font=self._tablet_font, **sizes)
            advice.show(title, color, info=True, command=lambda: self._show_tip(advice, tip))
            advice.bind("<Enter>", lambda _event: self._tip_later(advice, tip), add="+")
            advice.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        if not row.winfo_manager():
            row.place_row(row)
        row.reflow()

    def _tablet_font(self, points, *style):
        return (self.family, points, *style)

    def _tip_later(self, widget, tip):
        self._hide_tip()
        self.tip_job = self.window.after(TIP_DELAY, lambda: self._show_tip(widget, tip))

    def _show_tip(self, widget, tip):
        """A tooltip as the HUD draws its own (poe2_term_tooltip) and the item filter's i does: a thin edge, the title
        in the accent colour, the text below, under the widget and inside the screen. It lets clicks through and
        leaves the keyboard with the game."""
        if self.tip_job is not None:
            self.window.after_cancel(self.tip_job)
            self.tip_job = None
        if not widget.winfo_exists():
            return
        px, theme = self.px, self.theme
        window = self.tip
        if window is None or not window.winfo_exists():
            window = self.tip = tk.Toplevel(self.window)
            window.withdraw()
            window.overrideredirect(True)
            window.attributes("-topmost", True)
            window.frame = tk.Frame(window, padx=px(10), pady=px(7))
            window.frame.pack(fill="both", expand=True)
            window.title_label = tk.Label(window.frame, anchor="w", justify="left", bd=0)
            window.title_label.pack(anchor="w")
            window.body_label = tk.Label(window.frame, anchor="w", justify="left", bd=0)
            window.body_label.pack(anchor="w", pady=(px(3), 0))
        title, body = tip
        control = getattr(theme, "control", None) or self.panel
        window.configure(bg=getattr(theme, "edge", None) or self.edge, padx=1, pady=1)
        window.frame.configure(bg=control)
        window.title_label.configure(text=title, bg=control, fg=getattr(theme, "accent", None) or self.colors.text,
                                     font=(self.heading_family, 10, "bold"), wraplength=px(TIP_WIDTH))
        window.body_label.configure(text=body, bg=control, fg=getattr(theme, "text", None) or self.colors.text,
                                    font=(self.family, 10), wraplength=px(TIP_WIDTH))
        # A name alone (the currencies of "Preis in") needs no line below it.
        if body:
            window.body_label.pack(anchor="w", pady=(px(3), 0))
        else:
            window.body_label.pack_forget()
        window.update_idletasks()
        width, height = window.winfo_reqwidth(), window.winfo_reqheight()
        x, y = widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height() + px(6)
        native = getattr(self.app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        if x + width > right:
            x = max(left, widget.winfo_rootx() + widget.winfo_width() - width)
        if y + height > bottom:
            y = max(top, widget.winfo_rooty() - px(6) - height)
        window.geometry(f"+{x}+{y}")
        window.deiconify()
        window.lift()
        if native is not None and hasattr(native, "set_click_mode"):
            try:
                window.update_idletasks()
                native.set_click_mode(window, True, no_activate=True)
            except (OSError, tk.TclError):
                pass

    def _hide_tip(self):
        if self.tip_job is not None:
            try:
                self.window.after_cancel(self.tip_job)
            except tk.TclError:
                pass
            self.tip_job = None
        if self.tip is not None and self.tip.winfo_exists():
            self.tip.withdraw()

    def _elsewhere(self, raw, listing):
        from poe2_item_actions_ui import market_item, open_trade_dialog

        if veiled_sides(listing):
            # The detailed view, or at the Well of Souls its helper: open_trade_dialog decides.
            view = None
        elif market_item(self.app, listing, raw) != isinstance(self, MarketView):
            # Into the market view, or out of it into the view the options name; a full window stays a full one.
            view = view_key(self.app) if isinstance(self, MarketView) else None
            if view in SMALL_VIEWS:
                view = FULL_VIEW
        else:
            return False
        parent, theme, language, px, app = self.parent, self.theme, self.language, self.px, self.app
        self.window.destroy()
        open_trade_dialog(parent, theme, language, px, app, item_text=raw, view=view)
        return True

    def _open_full(self, view=FULL_VIEW, *, close=True):
        """The full window with this item and the modifiers chosen here; returns it."""
        from poe2_item_actions_ui import open_trade_dialog

        raw, selection, handover = self._handed_item()
        if not raw:
            return
        parent, theme, language, px, app = self.parent, self.theme, self.language, self.px, self.app
        if close:
            self.window.destroy()
            return open_trade_dialog(parent, theme, language, px, app, item_text=raw, view=view, selection=selection,
                                     handover=handover)
        # Beside a window that stays (the sidebar): its own window, not the one the hotkey fills.
        copied = self._copied_gear(raw)
        from poe2_item_actions import trade_item
        from poe2_build_items import item_card

        listing = trade_item(copied) if copied else None
        if listing is None:
            return
        dialog = view_class(app, view, small=False)(parent, listing, theme, language, px, app,
                                                    item_card(copied, language), gear=copied, checked=True, raw=raw,
                                                    selection=selection)
        dialog.window.attributes("-topmost", True)
        dialog.search_on_open(handover)
        return dialog.window


class ColumnsView(CompactView):
    """Modifiers and filters on the left, the listings on the right; every change searches again by itself."""
    VIEW = "columns"
    WIDTH = 1000
    AUTO_SEARCH = True

    def _compose(self):
        self.folds = []
        px = self.px
        grid = tk.Frame(self.form, bg=self.shell)
        grid.pack(fill="both", expand=True)
        for column in (0, 1):
            grid.columnconfigure(column, weight=1, uniform="half")
        left = RoundCard(grid, self.looks, fill=self.colors.card, ground=self.colors.shell, padx=16, pady=13)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(5)))
        right = RoundCard(grid, self.looks, fill=self.colors.card, ground=self.colors.shell, padx=16, pady=13)
        right.grid(row=0, column=1, sticky="nsew", padx=(px(5), 0))
        self._item_header(left.body, tolerance=False, icon=40, points=15)
        with self._filter_part(left.body):
            self._compact_mods(left.body)
            self._more_filters(left.body, prices=True, tolerance=True)
        self._offer_panel(right.body, title=self._offers_caption(), prices=False)
        self._small_caption(self.offer_title)
        self._compact_footer()

    def _offers_caption(self):
        caption = super()._offers_caption()
        return caption + (self.text(" · SUCHT NACH JEDER ÄNDERUNG NEU", " · SEARCHES AGAIN ON EVERY CHANGE")
                          if self.searched else "")


class PriceFirstView(CompactView):
    """The cheapest price large at the top, the listings below it and the search folded at the bottom."""
    VIEW = "price"
    WIDTH = 560

    def _compose(self):
        self.folds = []
        px = self.px
        item = self.item_card = self._card(self.form)
        self._item_header(item.body, tolerance=False, icon=40, points=15)
        self._price_line(item.body).pack(fill="x", pady=(px(10), 0))
        self.strip = tk.Canvas(item.body, bg=self.panel, height=px(30), bd=0, highlightthickness=0)
        self.strip.pack(fill="x", pady=(px(6), 0))
        self.strip.bind("<Configure>", lambda _: self._draw_strip())
        self.strip_hint = self._label(item.body, "", color=self.colors.muted, points=8)
        self.strip_hint.pack(fill="x", pady=(px(2), 0))
        offers = self.offer_card = self._card(self.form)
        self._offer_panel(offers.body, title="", prices=False)
        refine = self._card(self.form, pady=(0, 0))
        self.refine = _Fold(self, refine.body, ("Suche verfeinern", "Refine search"), self._refine_summary,
                            self._build_refine, pady=(0, 0))
        # The listings' price strip has nothing to show beside a market price.
        self.filter_parts.extend((self.strip, self.strip_hint, refine))
        self._compact_footer()
        self._show_price(None)

    def _build_refine(self, body):
        self._compact_mods(body)
        self._more_filters(body, prices=True, tolerance=True)
        self._refresh_filters()

    def _refine_summary(self):
        chosen = sum(controls.checked.get() for controls in self.filter_rows)
        mods = self.text(f"{chosen} von {len(self.filter_rows)} Mods", f"{chosen} of {len(self.filter_rows)} mods")
        return " · ".join([mods, *self._more_filter_parts()])

    def _reveal_filters(self):
        if not self.refine.shown:
            self.refine.show(True)
        if self.more_summary is not None and not self.more_shown:
            self._toggle_more_filters()

    def _offers_changed(self):
        summary = self._summary()
        self._show_price(summary)
        self._draw_strip(summary)

    def _draw_strip(self, summary=None):
        """One bar per listing, its height the price; white where it matches the cheapest."""
        canvas = getattr(self, "strip", None)
        if canvas is None or not canvas.winfo_exists():
            return
        summary = summary if summary is not None else self._summary()
        canvas.delete("all")
        known = [value for value in summary.values] if summary else []
        if not known or not any(value is not None for value in known):
            self.strip_hint.configure(text="")
            return
        width, height, px = max(1, canvas.winfo_width()), int(canvas.cget("height")), self.px
        top = max(value for value in known if value is not None)
        low = min(value for value in known if value is not None)
        # On a log scale one Divine among Exalted listings leaves the others readable.
        spread = math.log(top / low) if top > low * 1.01 else 0
        gap = px(3)
        bar = max(px(4), (width - gap * (len(known) - 1)) // max(1, len(known)))
        for index, value in enumerate(known):
            x = index * (bar + gap)
            if value is None:
                canvas.create_rectangle(x, height - px(3), x + bar, height, fill=self.edge, width=0)
                continue
            share = math.log(value / low) / spread if spread else 1
            tall = px(5) + round((height - px(5)) * share)
            cheap = value <= summary.amount * 1.01
            canvas.create_rectangle(x, height - tall, x + bar, height, width=0,
                                    fill=self.colors.text if cheap else mix_color(self.colors.muted, self.panel, .35))
        self.strip_hint.configure(text=self.text("Jeder Balken ist ein Angebot, höher heißt teurer.",
                                                 "Each bar is a listing; taller means more expensive."))


class _QuietChip(LookCanvas):
    """A calm chip of numbers and currency pictures side by side (Fabi, 20.12.2026: no colour, it only sums up): the
    field's colour with a fine edge. parts: ("t", text, colour, points, bold) | ("i", picture) | ("g", gap in px)."""

    def __init__(self, parent, *, ground, px, font, tall, fill, edge, pad=11):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.tall, self.fill, self.edge, self.pad = tall, fill, edge, pad
        self.parts = ()
        self.inline_links = False

    def _width(self, part):
        if part[0] == "t":
            return measure(self, self.font(part[3], *(("bold",) if part[4] else ())), part[1])
        if part[0] == "i":
            return part[1].width() if part[1] else 0
        return self.px(part[1])

    def show(self, parts):
        self.parts = tuple(parts)
        self.configure(width=self.px(self.pad) * 2 + sum(self._width(part) for part in self.parts))
        self.draw()
        return self

    def render(self, width):
        height = self.px(self.tall)
        self.paint.box(0, 0, width, height, height // 2, self.fill, self.edge)
        x = self.px(self.pad)
        for part in self.parts:
            if part[0] == "t":
                self.create_text(x, height / 2, text=part[1], anchor="w", fill=part[2], tags=("chip_text",),
                                 font=self.font(part[3], *(("bold",) if part[4] else ())))
            elif part[0] == "i" and part[1]:
                self.paint.image(part[1], x, height / 2, anchor="w", tags=("chip_image",))
            x += self._width(part)
        return height


class _AmountSwitch(LookCanvas):
    """×1 · ×10 beside the market price (Fabi's choice C, 20.12.2026): a calm pill, the chosen amount on the field's
    colour in bold white, the others in a softer tone. on_pick(count) chooses."""

    def __init__(self, parent, *, ground, px, font, tall, fill, chosen_fill, edge, text, muted, points, on_pick):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.tall, self.fill, self.chosen_fill, self.edge = tall, fill, chosen_fill, edge
        self.text_color, self.muted, self.points, self.on_pick = text, muted, points, on_pick
        self.amounts, self.chosen, self.cells = (), 1, ()

    def show(self, amounts, chosen):
        self.amounts, self.chosen = tuple(amounts), chosen
        self.cells = tuple(measure(self, self.font(self.points, "bold"), self.label(count)) + self.px(24)
                           for count in self.amounts)
        self.configure(width=sum(self.cells) + self.px(4))
        self.draw()
        return self

    @staticmethod
    def label(count):
        return f"×{count:,}".replace(",", ".")

    def render(self, width):
        height = self.px(self.tall)
        self.paint.box(0, 0, width, height, height // 2, self.fill, self.edge)
        x = self.px(2)
        for count, cell in zip(self.amounts, self.cells):
            tag, chosen = f"amount_{count}", count == self.chosen
            if chosen:
                self.paint.box(x, self.px(2), x + cell, height - self.px(2), (height - self.px(4)) // 2,
                               self.chosen_fill, self.edge, over=self.fill, tags=(tag,))
            else:
                self.create_rectangle(x, 0, x + cell, height, outline="", fill="", tags=(tag,))
            self.create_text(x + cell / 2, height / 2, text=self.label(count), tags=(tag, "amount_label"),
                             fill=self.text_color if chosen else self.muted,
                             font=self.font(self.points, "bold" if chosen else "normal"))
            self.click(tag, lambda count=count: self.on_pick(count))
            x += cell
        return height


class MarketView(PriceFirstView):
    """An item the market prices know (currency, runes, essences, omens …), whatever view the options name: its price
    large at the top in a currency of choice, "Auto" picking the one it reads best in (Fabi, 17.12.2026). The other
    views' modifiers and filters have nothing to do for such an item. Once its market price is there, the window shows
    only that, the currency choice and the price history (Fabi, 18.12.2026): no listings, no search, no other item. An
    item the market has no price for searches the Trade as in "Price first".

    The price line (Fabi's choice C, 20.12.2026): the price of the amount chosen in the switch beside it, ×1 and the
    stacks that make sense for the item (poe2_stack_amounts); the currency only as its picture, and for an item worth
    less than one orb a chip "310 [Exalted] = 1 [Divine]" below."""
    VIEW = "market"
    # Currency, runes, essences, omens: what the market prices know (Fabi, 20.12.2026: "Currency Price Check").
    FUNCTION = ("Währungs-Check", "Currency-Check", "Currency Check")
    MARKET_SOURCE = False
    # The currency chosen by hand, for the rest of the session or until "Auto" again; None: Auto.
    unit = None
    # The amount chosen, for the rest of the session; an item without it shows ×1.
    amount = 1
    UNIT_NAMES = {"": ("Auto", "Auto"), "Divine Orb": ("Göttlich", "Divine"), "Exalted Orb": ("Erhaben", "Exalted"),
                  "Chaos Orb": ("Chaos", "Chaos"), "Orb of Annulment": ("Annullierung", "Annulment")}
    # The calm chips: numbers a little larger than the words beside them, pictures as large as the digits.
    CHIP_NUMBER, CHIP_WORD, CHIP_TALL, CHIP_ICON, UNIT_ICON = 14, 13, 36, 24, 24
    # The price history in a card of its own below the price (Fabi, 18.12.2026, draft 1): its change as a chip,
    # 48 hours or the two weeks the website keeps, low and high at the axis, each price under the pointer; a click
    # opens the HUD's history window. While the website's history loads it is asked again.
    HISTORY_HEIGHT = 150
    HISTORY_SPANS = ((ROW_HOURS, "48 h", "48 h"), (DETAIL_HOURS, "2 Wochen", "2 weeks"))
    # The span chosen, for the rest of the session.
    span = ROW_HOURS
    HISTORY_POLL, HISTORY_TRIES = 150, 40
    history_job = None
    history_tries = 0
    history_series = ()
    history_points = ()
    history_shown = None
    # The window shows once price and history stand (TradeDialog.SHOW_WHEN_READY).
    SHOW_WHEN_READY = True

    def search_on_open(self, handover=None):
        super().search_on_open(handover)
        if self.market_quote is None and self.market_job is None:
            # No market price on its way: the window shows what it has.
            self._reveal()

    def _search_on_open(self):
        self._reveal()
        super()._search_on_open()

    def _compose(self):
        super()._compose()
        px = self.px
        line = self.price_big.master
        theme = self.theme
        self.chip_colors = SimpleNamespace(
            field=getattr(theme, "field_color", None) or mix_color(self.panel, self.colors.text, .06),
            edge=getattr(theme, "edge", None) or self.edge, quiet=getattr(theme, "control", None) or self.panel,
            soft=mix_color(self.colors.text, self.colors.muted, .45))
        chips = self.chip_colors
        self.amount_switch = _AmountSwitch(
            line, ground=line.cget("bg"), px=px, font=self._chip_font, tall=self.CHIP_TALL - 2, fill=chips.quiet,
            chosen_fill=chips.field, edge=chips.edge, text=self.colors.text, muted=chips.soft, points=self.CHIP_WORD,
            on_pick=self._pick_amount)
        self.rate_row = tk.Frame(line.master, bg=line.cget("bg"))
        self.rate_chip = None
        row = self.unit_row = tk.Frame(line.nametowidget(line.winfo_parent()), bg=self.panel)
        self._label(row, self.text("Preis in", "Price in"), color=self.colors.muted, points=9).pack(
            side="left", padx=(0, px(8)))
        self.unit_choices = {}
        units = ("", *MARKET_UNITS)
        for position, unit in enumerate(units):
            segment = "start" if position == 0 else "end" if position == len(units) - 1 else "middle"
            # Currency names are game terms: English in Hybrid, as the HUD's market prices name them. A currency shows
            # only its picture, a little larger, and names itself as a tooltip (Fabi, 20.12.2026); "Auto" stays a word.
            german, english = self.UNIT_NAMES[unit]
            name = german if self.language == "de" else english
            art = build_icon(row, market_unit_art(unit), px(self.UNIT_ICON)) if unit else None
            button = ttk.Button(row, text="" if art else name, image=art or "",
                                compound="image" if art else "text", command=lambda unit=unit: self._pick_unit(unit),
                                cursor="hand2", takefocus=False, style=self._unit_style(False, segment),
                                padding=(px(7), px(1)) if art else (px(8), px(3)))
            button.image, button.segment, button.name = art, segment, name
            button.pack(side="left", fill="y")
            if art:
                button.tip = (name, "")
                button.bind("<Enter>", lambda _event, button=button: self._tip_later(button, button.tip), add="+")
                button.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
            self.unit_choices[unit] = button
        self._history_card()

    def _chip_font(self, points, *style):
        return (self.family, points, *style)

    def _amounts(self):
        """The amounts the switch offers for the item of the market price: (1,) offers none."""
        if self.market_quote is None:
            return (1,)
        quote = self.market_quote[0]
        return stack_amounts(quote.row.name, quote.category)

    def _show_amount(self, shown):
        """The switch beside the price and the rate's chip below it, or neither."""
        switch, rate = getattr(self, "amount_switch", None), getattr(self, "rate_row", None)
        if switch is None or not switch.winfo_exists():
            return
        quote = self.market_quote[0] if shown and self.market_quote is not None else None
        amounts = self._amounts() if quote is not None else (1,)
        count = MarketView.amount if MarketView.amount in amounts else 1
        if quote is not None:
            self.price_big.configure(text=price_text(quote.value * count, self.language, quote.unit))
        if len(amounts) > 1:
            switch.show(amounts, count)
            if not switch.winfo_manager():
                switch.pack(side="left", before=self.price_note, padx=(0, self.px(8)))
        elif switch.winfo_manager():
            switch.pack_forget()
        for child in rate.winfo_children():
            child.destroy()
        self.rate_chip = None
        if quote is not None and 0 < quote.value < 1 and stacks(quote.row.name, quote.category):
            # Worth less than one orb: how many of it one orb buys, "310 [Exalted] = 1 [Divine]", reads better than
            # 0,003 (it stood as "310 Stück je Göttliche" in the note before); "2,5" rather than a rounded 2. Only
            # for an item that stacks: "300 Gems für eine Divine ist halt absurd" (Fabi, 20.12.2026).
            px, chips = self.px, self.chip_colors
            icon = px(self.CHIP_ICON)
            parts = (("t", count_text(1 / quote.value, self.language), self.colors.text, self.CHIP_NUMBER, True),
                     ("g", 6), ("i", build_icon(rate, market_art(quote.row), icon)), ("g", 8),
                     ("t", "=", chips.soft, self.CHIP_WORD, False), ("g", 8),
                     ("t", "1", self.colors.text, self.CHIP_NUMBER, True), ("g", 6),
                     ("i", build_icon(rate, market_unit_art(quote.unit), icon)))
            self.rate_chip = _QuietChip(rate, ground=rate.cget("bg"), px=px, font=self._chip_font,
                                        tall=self.CHIP_TALL, fill=chips.field, edge=chips.edge).show(parts)
            self.rate_chip.pack(side="left")
            if not rate.winfo_manager():
                rate.pack(fill="x", pady=(px(8), 0), after=self.price_big.master)
        elif rate.winfo_manager():
            rate.pack_forget()

    def _pick_amount(self, count):
        MarketView.amount = count
        self._show_amount(True)
        self._fit_to_content()

    def _market_note(self, *, short=False):
        """Only an old price's age and "zuletzt gehandelt": the amount stands in the switch, the rate in its chip."""
        return " · ".join(self._market_parts())

    def _compact_footer(self):
        """Without the number of chosen modifiers and the crafter: a currency item has neither."""
        footer = self._footer(search=self.text("Neu suchen", "Search again"), trade=self.text("Trade ↗", "Trade ↗"),
                              crafter=False, count=False)
        self._detailed_button(footer).pack(side="right", padx=(0, self.px(8)))
        return footer

    def _history_card(self):
        """The card of the price history, below the item's card once a history is there."""
        px = self.px
        card = self.history_card = self._card(self.form)
        card.pack_forget()
        head = tk.Frame(card.body, bg=self.panel)
        head.pack(fill="x")
        self._label(head, self.text("Preisverlauf", "Price history"), bold=True, points=11).pack(side="left")
        spans = tk.Frame(head, bg=self.panel)
        spans.pack(side="right")
        self.span_choices = {}
        for position, (hours, german, english) in enumerate(self.HISTORY_SPANS):
            segment = "start" if position == 0 else "end"
            button = ttk.Button(spans, text=self.text(german, english), command=lambda hours=hours: self._pick_span(hours),
                                cursor="hand2", takefocus=False, style=self._unit_style(hours == MarketView.span, segment),
                                padding=(px(9), px(2)))
            button.segment = segment
            button.pack(side="left", fill="y")
            self.span_choices[hours] = button
        self.history_trend = tk.Label(head, text="", compound="center", bd=0, padx=0, pady=0, bg=self.panel,
                                      font=(self.family, 10, "bold"))
        self.history_trend.pack(side="right", padx=(0, px(10)))
        chart = self.history_chart = tk.Canvas(card.body, height=px(self.HISTORY_HEIGHT), bg=self.panel, bd=0,
                                               highlightthickness=0, cursor="hand2")
        chart.pack(fill="x", pady=(px(8), 0))
        chart.bind("<Configure>", lambda _event: self._paint_history())
        chart.bind("<Motion>", self._hover_history)
        chart.bind("<Leave>", lambda _event: chart.delete("hover"))
        chart.bind("<ButtonRelease-1>", lambda _event: self._open_history(self.history_shown))
        # The HUD's click layer calls invoke() when the HUD lets clicks through to the game.
        chart.invoke = lambda: self._open_history(self.history_shown)
        self.history_text = self._label(card.body, self.text("Klicken öffnet den großen Verlauf",
                                                             "Click for the large history"),
                                        color=self.colors.muted, points=9)
        self.history_text.configure(cursor="hand2")
        self.history_text.bind("<ButtonRelease-1>", lambda _event: self._open_history(self.history_shown))
        self.history_text.pack(fill="x", pady=(px(4), 0))

    @staticmethod
    def _priced(quote):
        """The quote in the currency chosen by hand; in "Auto" in the one it reads in as the HUD writes prices
        (shown_price, Fabi 20.12.2026): 1,43 Chaos Orbs as "10 [Exalted]", not "1 [Chaos]"."""
        return quote.priced_in(MarketView.unit) if MarketView.unit is not None else shown_quote(quote)

    def _show_market_quote(self, quote, stack):
        quote = self._priced(quote)
        # A price the market knows needs neither a search nor another item (Fabi, 18.12.2026): the listings' card,
        # the footer with Search, Trade and Detailed and "Change item" step aside before the window fits itself,
        # once for all of it, and only then the window shows.
        with self._one_fit():
            if self.offer_card not in self.filter_parts:
                self.filter_parts.append(self.offer_card)
            self.actions.pack_forget()
            self.change_item.pack_forget()
            self._fit_brand()
            self.market_quote = (quote, stack)
            self.history_tries = 0
            # The currency choice takes its room before the window fits itself to the market price.
            self._show_price(self._summary())
            super()._show_market_quote(quote, stack)
        self._reveal()

    def _show_price(self, summary, *, icon=22):
        super()._show_price(summary, icon=icon)
        self._show_amount(summary is None and self.market_quote is not None)
        row = getattr(self, "unit_row", None)
        if row is None or not row.winfo_exists():
            return
        if summary is None and self.market_quote is not None:
            if not row.winfo_manager():
                # Below the price and the rate's chip.
                rate = self.rate_row
                row.pack(fill="x", pady=(self.px(10), 0), after=rate if rate.winfo_manager() else self.price_big.master)
            self._mark_units()
        elif row.winfo_manager():
            row.pack_forget()
        self._draw_history(summary is None and self.market_quote is not None)

    def _market_history(self):
        """(history, loading) of the quote's category: the website's last 48 hours, as the HUD's price list asks."""
        snapshot, market = getattr(self, "market_snapshot", None), getattr(self.app, "market", None)
        if snapshot is None or market is None or not hasattr(market, "get_history"):
            return None, False
        try:
            history, loading = market.get_history(self.market_quote[0].category, snapshot,
                                                  online=getattr(self.app, "website_enabled", True))
        except (TypeError, ValueError):
            # A market without a history (a test's or a preview's) shows none.
            return None, False
        return history, bool(loading)

    def _draw_history(self, shown=True):
        """The history card: shown while the market price is, once its history has two prices or more."""
        card = getattr(self, "history_card", None)
        if card is None or not card.winfo_exists():
            return
        if self.history_job is not None:
            self.window.after_cancel(self.history_job)
            self.history_job = None
        quote = self.market_quote[0] if shown and self.market_quote is not None else None
        history, loading = self._market_history() if quote is not None else (None, False)
        series = row_series(history, quote.row.id, quote.unit) if quote is not None else ()
        if quote is not None and history is not None and MarketView.span > ROW_HOURS:
            longer, more = self._long_history(history, quote)
            series, loading = longer or series, loading or more
        if loading and self.history_tries < self.HISTORY_TRIES:
            self.history_tries += 1
            self.history_job = self.window.after(self.HISTORY_POLL, self._draw_history)
        if len(series) < 2 and self.history_job is not None:
            # The website's history is on its way: its card holds the room it needs, so the window does not grow
            # when the history comes.
            self.history_series, self.history_shown = (), None
            self._show_trend(None)
            if not card.winfo_manager():
                card.pack(fill="x", pady=(0, self.px(10)), after=self.item_card)
                self._fit_to_content()
            self._paint_history()
            return
        if len(series) < 2:
            self.history_series, self.history_shown = (), None
            if card.winfo_manager():
                card.pack_forget()
                self._fit_to_content()
            return
        self.history_series, self.history_shown = series, history
        self._show_trend(series_stats(series))
        if not card.winfo_manager():
            card.pack(fill="x", pady=(0, self.px(10)), after=self.item_card)
            self._fit_to_content()
        self._paint_history()

    def _long_history(self, history, quote):
        """(series, loading) of the two weeks the HUD's history window asks for."""
        market = getattr(self.app, "market", None)
        if market is None or not hasattr(market, "get_history_detail"):
            return (), False
        ident = quote.row.id
        try:
            detail, loading = market.get_history_detail(history.source(ident), history.league_id, ident,
                                                        online=getattr(self.app, "website_enabled", True))
        except (TypeError, ValueError):
            return (), False
        if detail is None or not detail.newest:
            return (), bool(loading)
        end = detail.newest
        return history_series(detail.points(ident), quote.unit, end - MarketView.span * HOUR, end), bool(loading)

    def _pick_span(self, hours):
        MarketView.span = hours
        for key, button in self.span_choices.items():
            button.configure(style=self._unit_style(key == hours, button.segment))
        self.history_tries = 0
        self._draw_history()

    def _show_trend(self, stats):
        """The change over the span as a chip: green rising, red falling, grey within half a percent."""
        label, px = self.history_trend, self.px
        percent = stats.percent if stats is not None else None
        if percent is None:
            label.configure(text="", image="")
            return
        direction = 0 if abs(percent) < .5 else 1 if percent > 0 else -1
        amount = f"{abs(percent):.0f}" if abs(percent) >= 10 else f"{abs(percent):.1f}".replace(".", self.text(",", "."))
        text = {1: f"▲ +{amount} %", -1: f"▼ −{amount} %", 0: f"≈ {amount} %"}[direction]
        tone = {1: SUCCESS, -1: DANGER, 0: MUTED}[direction]
        font = tkfont.Font(font=label.cget("font"))
        width, height = font.measure(text) + 2 * px(9), font.metrics("linespace") + 2 * px(2)
        picture = pill_image(label, width, height, mix_color(tone, self.panel, .8))
        label.configure(text=text, image=picture, fg=tone if direction else self.colors.text)
        label.picture = picture

    def _ago(self, moment, end):
        hours = round((end - moment) / HOUR)
        if hours < 1:
            return self.text("jetzt", "now")
        if hours < 72:
            return self.text(f"vor {hours} Std.", f"{hours} h ago")
        days = round(hours / 24)
        return self.text(f"vor {days} Tagen", f"{days} days ago")

    def _paint_history(self):
        """Line and area of the span, low and high at the axis, the time below: draft 1 of 18.12.2026."""
        chart = getattr(self, "history_chart", None)
        if chart is None or not chart.winfo_exists():
            return
        chart.delete("all")
        series = self.history_series
        if len(series) < 2:
            self.history_points = ()
            if self.history_job is not None:
                chart.create_text(max(1, chart.winfo_width()) // 2, int(chart.cget("height")) // 2,
                                  text=self.text("Preisverlauf wird geladen …", "Loading the price history …"),
                                  fill=self.colors.muted, font=(self.family, 9), tags="loading")
            return
        px = self.px
        width, height = max(1, chart.winfo_width()), int(chart.cget("height"))
        font = (self.family, 9)
        measure = tkfont.Font(font=font)
        low, high = min(value for _, value in series), max(value for _, value in series)
        # The prices as the window writes them (Fabi, 20.12.2026: "0,569" had too many decimals); where low and high
        # read alike, the top line alone carries its number.
        labels = self._history_price(low), self._history_price(high)
        left = max(measure.measure(text) for text in labels) + px(10)
        right, top, bottom = width - px(6), px(8), height - measure.metrics("linespace") - px(6)
        pad = (high - low) * .12 or abs(high) * .05 or 1
        floor, ceiling = low - pad, high + pad
        self.history_box = (left, top, right, bottom)
        grid = mix_color(self.panel, self.colors.text, .1)
        for value, text in zip((low, high), labels):
            y = top + (ceiling - value) / (ceiling - floor) * (bottom - top)
            chart.create_line(left, y, right, y, fill=grid, tags="grid")
            if value == low and labels[0] == labels[1] and high > low:
                continue
            chart.create_text(left - px(6), y, text=text, anchor="e", fill=self.colors.muted, font=font, tags="axis")
        start, end = series[0][0], series[-1][0]
        for moment, anchor in ((start, "sw"), ((start + end) / 2, "s"), (end, "se")):
            x = left + (moment - start) / max(1, end - start) * (right - left)
            chart.create_text(x, height - px(1), text=self._ago(moment, end), anchor=anchor, fill=self.colors.muted,
                              font=font, tags="axis")
        stats = series_stats(series)
        tone = SUCCESS if stats.percent and stats.percent >= .5 else DANGER if stats.percent and stats.percent <= -.5 \
            else MUTED
        self.history_color = tone
        self.history_points = draw_line(chart, series, start, end, (left, top, right, bottom), tone, self.panel,
                                        width=max(1.0, px(20) / 10), dot=max(2, px(4)), low=floor, high=ceiling)

    def _hover_history(self, event):
        """Line, dot and price of the stand under the pointer, with its age."""
        chart, points = self.history_chart, self.history_points
        chart.delete("hover")
        if len(points) < 2:
            return
        px = self.px
        index = min(range(len(points)), key=lambda position: abs(points[position][0] - event.x))
        x, y = points[index]
        moment, value = self.history_series[index]
        left, top, right, bottom = self.history_box
        chart.create_line(x, top, x, bottom, fill=mix_color(self.colors.text, self.panel, .55), dash=(3, 3),
                          tags="hover")
        radius = max(3, px(5))
        chart.create_oval(x - radius, y - radius, x + radius, y + radius, fill=self.history_color, outline=self.panel,
                          width=max(1, px(2)), tags="hover")
        # "2,53 [Chaos] · jetzt": the currency as its picture, not its name (Fabi, 20.12.2026).
        font = tkfont.Font(font=(self.family, 9, "bold"))
        price, ago = self._history_price(value), f"· {self._ago(moment, self.history_series[-1][0])}"
        unit = self.market_quote[0].unit if self.market_quote is not None else ""
        art = self.history_unit_art = build_icon(chart, market_unit_art(unit), px(15)) if unit else None
        gap = px(4)
        wide = font.measure(price) + gap + (art.width() + gap if art else 0) + font.measure(ago)
        tall = max(font.metrics("linespace"), art.height() if art else 0)
        place_x = min(max(left, x - wide / 2), right - wide)
        place_y = y - tall - px(12) if y - tall - px(12) >= 0 else y + px(12)
        pad = px(5)
        chart.create_rectangle(place_x - pad, place_y - pad // 2, place_x + wide + pad, place_y + tall + pad // 2,
                               fill=mix_color(self.panel, "#000000", .35), outline="", tags="hover")
        middle = place_y + tall / 2
        chart.create_text(place_x, middle, text=price, fill=self.colors.text, anchor="w", font=font,
                          tags=("hover", "hover_value"))
        cursor = place_x + font.measure(price) + gap
        if art:
            chart.create_image(cursor, middle, image=art, anchor="w", tags=("hover", "hover_unit"))
            cursor += art.width() + gap
        chart.create_text(cursor, middle, text=ago, fill=self.colors.text, anchor="w", font=font,
                          tags=("hover", "hover_age"))

    def _history_price(self, value):
        """A price of the history in the quote's currency, as the price above it reads."""
        unit = self.market_quote[0].unit if self.market_quote is not None else "Divine Orb"
        return price_text(value, self.language, unit)

    def _open_history(self, history):
        """The HUD's detail window of the price history, as a click on the graph in its price list opens it."""
        guide = self.guide or getattr(self.app, "current", None)
        if self.market_quote is None or getattr(guide, "window", None) is None:
            return None
        quote = self.market_quote[0]
        return open_market_history(guide, quote.row, quote.category, history.league_id, quote.unit, history,
                                   quote.value, anchor=self.window.winfo_pointerxy())

    def _mark_units(self):
        """"Auto" or the currency chosen by hand; a currency without a rate, or the item itself, cannot be chosen."""
        values = dict(self.market_quote[0].values)
        chosen = MarketView.unit if MarketView.unit in values else ""
        for unit, button in self.unit_choices.items():
            button.configure(style=self._unit_style(unit == chosen, button.segment))
            button.state(["!disabled"] if not unit or unit in values else ["disabled"])

    def _pick_unit(self, unit):
        MarketView.unit = unit or None
        if self.market_quote is not None:
            quote, stack = self.market_quote
            self.market_quote = (self._priced(quote), stack)
        self._offers_changed()


class TabsView(CompactView):
    """Listings, modifiers and filters as tabs; the chosen modifiers stay visible as chips."""
    VIEW = "tabs"
    WIDTH = 600

    def _compose(self):
        self.folds = []
        px = self.px
        item = self._card(self.form)
        self._item_header(item.body, tolerance=False, icon=40, points=15)
        self.chip_row = FlowRow(item.body, bg=self.panel, gap=px(5))
        self.chip_row.pack(fill="x", pady=(px(8), 0))
        self.filter_parts.append(self.chip_row)
        card = self._card(self.form, pady=(0, 0))
        with self._filter_part(card.body):
            bar = tk.Frame(card.body, bg=self.panel)
            bar.pack(fill="x")
            tk.Frame(card.body, bg=self.edge, height=max(1, px(1))).pack(fill="x", pady=(0, px(8)))
        self.tab_pages, self.tab_buttons, self.tab_lines = {}, {}, {}
        for key, german, english in (("offers", "Angebote", "Listings"), ("mods", "Mods", "Mods"),
                                     ("filters", "Filter", "Filters")):
            cell = tk.Frame(bar, bg=self.panel)
            cell.pack(side="left", padx=(0, px(14)))
            button = ttk.Button(cell, text=self.text(german, english), command=lambda key=key: self._show_tab(key),
                                style=self._link(self.panel), cursor="hand2", takefocus=False)
            button.pack(pady=(0, px(5)))
            line = tk.Frame(cell, bg=self.panel, height=max(2, px(2)))
            line.pack(fill="x")
            self.tab_buttons[key], self.tab_lines[key] = button, line
            self.tab_pages[key] = tk.Frame(card.body, bg=self.panel)
        self.tab_built = {"offers"}
        self._offer_panel(self.tab_pages["offers"], title="", prices=False)
        self._compact_footer()
        self._show_tab("offers")

    def _show_tab(self, key):
        page = self.tab_pages[key]
        if key not in self.tab_built:
            self.tab_built.add(key)
            if key == "mods":
                self._compact_mods(page)
            else:
                self.more_extras = (True, True)
                self.more_summary = None
                self._fill_more_filters(page)
            self._refresh_filters()
        for other, frame in self.tab_pages.items():
            frame.pack_forget()
            self.tab_lines[other].configure(bg=self.colors.text if other == key else self.panel)
            self.tab_buttons[other].configure(style=self._link(self.panel, None if other == key else self.colors.muted))
        page.pack(fill="x")
        self.tab = key

    def _reveal_filters(self):
        self._show_tab("filters")

    def _filters_refreshed(self):
        super()._filters_refreshed()
        if getattr(self, "chip_row", None) is not None and self.chip_row.winfo_exists():
            self._mod_chips(self.chip_row, chosen_only=True, add=lambda: self._show_tab("mods"))

    def _offers_changed(self):
        button = getattr(self, "tab_buttons", {}).get("offers")
        if button is not None and button.winfo_exists():
            count = len(self.offers)
            button.configure(text=self.text("Angebote", "Listings") + (f" ({count})" if count else ""))


class TableView(CompactView):
    """The listings as a table: one column per chosen modifier with each listing's value, the item's own on top."""
    VIEW = "table"
    WIDTH = 680

    def _draw_offer(self, offer, gear, card, status, **_):
        """Drawn as a whole in _offers_changed, so the columns follow the chosen modifiers."""

    def _columns(self):
        return [controls for controls in self.filter_rows if controls.checked.get()][:VALUE_COLUMNS]

    def _filters_refreshed(self):
        """A modifier taken out of the search or added to it changes the columns at once."""
        super()._filters_refreshed()
        if self.offers and self._columns() != getattr(self, "drawn_columns", None):
            self._offers_changed()

    def _offers_changed(self):
        results = self.results
        for child in results.winfo_children():
            child.destroy()
        self.drawn_columns = self._columns()
        if not self.offers:
            return
        px, muted = self.px, self.colors.muted
        columns = self._columns()
        status = self._choice_key(self.STATUSES, self.availability)
        results.columnconfigure(0, weight=1)
        heading = self._label(results, self.text("Angebot", "Listing"), color=muted, points=8, bold=True)
        heading.grid(row=0, column=0, sticky="w", pady=(0, px(4)))
        for index, controls in enumerate(columns, 1):
            # Wide enough for one long German word ("Elementarwiderstand"); Tk breaks a word that is wider.
            label = self._label(results, short_label(self._row_text(controls.modifier), 30), color=self.colors.text,
                                points=8, bold=True)
            label.configure(cursor="hand2", anchor="e", justify="right", wraplength=px(135))
            label.bind("<Button-1>", lambda _, controls=controls: self._flip(controls))
            label.grid(row=0, column=index, sticky="e", padx=(px(10), 0), pady=(0, px(4)))
        self._label(results, self.text("Preis", "Price"), color=muted, points=8,
                    bold=True).grid(row=0, column=len(columns) + 1, sticky="e", padx=(px(10), 0), pady=(0, px(4)))
        # The item itself first, as the line to compare with.
        self._label(results, self.text("Dein Item", "Your item"), color=self.colors.text, points=9,
                    bold=True).grid(row=1, column=0, sticky="w")
        for index, controls in enumerate(columns, 1):
            own = row_value(controls.modifier)
            self._label(results, "" if own is None else f"{own:g}", color=self.colors.text,
                        points=9, bold=True).grid(row=1, column=index, sticky="e", padx=(px(10), 0))
        for position, (offer, gear, card) in enumerate(self.offers, 2):
            values = self._values(offer, gear)
            cell = tk.Frame(results, bg=self.panel)
            cell.grid(row=position, column=0, sticky="ew", pady=(px(5), 0))
            name = ttk.Button(cell, text=card.title or card.base, style=self._link(self.panel, rarity_color(card.rarity)),
                              command=lambda cell=cell, card=card, offer=offer: self._inspect_offer(cell, card, offer),
                              cursor="hand2", takefocus=False)
            name.pack(anchor="w")
            name.trade_card, name.trade_offer, name.trade_row = card, offer, cell
            self._label(cell, self._offer_details(offer, card, status), color=muted, points=8).pack(anchor="w")
            self._hover_target(cell, card, offer)
            for index, controls in enumerate(columns, 1):
                found = value_of(values, controls.modifier.id)
                self._label(results, found[1] if found else "–", color=self.colors.text if found else muted,
                            points=9).grid(row=position, column=index, sticky="e", padx=(px(10), 0), pady=(px(5), 0))
            self._price_label(results, offer, points=9, icon=19).grid(row=position, column=len(columns) + 1,
                                                                     sticky="e", padx=(px(10), 0), pady=(px(5), 0))

    def _values(self, offer, gear):
        cache = self.__dict__.setdefault("value_cache", {})
        if offer.id not in cache:
            cache[offer.id] = modifier_values(gear)
        return cache[offer.id]


class CompareView(TableView):
    """Each listing with green and red marks: how its values of the chosen modifiers compare with the item's."""
    VIEW = "compare"
    WIDTH = 620

    def _offers_changed(self):
        results = self.results
        for child in results.winfo_children():
            child.destroy()
        self.drawn_columns = self._columns()
        status = self._choice_key(self.STATUSES, self.availability)
        for offer, gear, card in self.offers:
            row = TradeDialog._draw_offer(self, offer, gear, card, status, compact=True)
            marks = FlowRow(row, bg=self.panel, gap=self.px(4))
            marks.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(self.px(3), 0))
            self._marks(marks, self._values(offer, gear))
            marks.reflow()

    def _marks(self, parent, values):
        good, bad = "#6fd07a", "#ff8f80"
        for controls in self._columns():
            own = row_value(controls.modifier)
            found = value_of(values, controls.modifier.id)
            name = short_label(self._row_text(controls.modifier), 24)
            if found is None:
                text, color = f"{name} " + self.text("fehlt", "missing"), bad
            elif own is None:
                text, color = f"{name} {found[1]}", self.colors.muted
            else:
                delta = found[0] - own
                if abs(delta) < 1e-9:
                    shown = self.text("gleich", "equal")
                else:
                    shown = f"{round(delta, 2):+g}"
                    shown = shown if self.language == "en" else shown.replace(".", ",")
                text, color = f"{name} {shown}", good if delta >= 0 else bad
            tk.Label(parent, text=text, bg=mix_color(color, self.panel, .82), fg=color, bd=0, padx=self.px(6),
                     pady=0, font=(self.family, 8, "bold"))


class FilterChips(LookCanvas):
    """The search as round chips, coloured by the kind of value: a click takes a value in or out of the search, the
    padlock at its end searches the item's own value without tolerance."""

    def __init__(self, parent, *, ground, colors, px, font, chosen, points=9):
        self.points = points
        super().__init__(parent, ground=ground, px=px, font=font, height=px(points * 3 + 1))
        self.colors = colors
        # Fill and line of a chosen chip: the theme's blue (TradeDialog._chosen_colors).
        self.chosen = chosen
        self.chips = ()

    def show(self, chips):
        """chips: (label, bounds, colour, checked, locked, flip, lock); locked is None for a value without a fixed
        roll, colour None for the "+ Mod" chip at the end."""
        self.chips = tuple(chips)
        self.draw()

    def render(self, width):
        px, paint, colors = self.px, self.paint, self.colors
        points = self.points
        height, gap, dot, lock_size = px(points * 3 - 1), px(6), px(7), px(points * 2)
        font, bold = self.font(points), self.font(points, "bold")
        x = y = 0
        for index, (label, bounds, color, checked, locked, flip, lock) in enumerate(self.chips):
            if color is None:
                # "+ Mod": opens the folded search, where every modifier and free affix waits.
                shown = fit(self, font, label, width - px(20))
                chip = measure(self, font, shown) + px(20)
                fill, edge, ink = self.ground, mix_color(self.ground, colors.muted, .35), colors.text
            else:
                padlock = locked is not None and checked
                bounds = bounds if checked else ""
                extra = (measure(self, bold, bounds) + px(6) if bounds else 0) + (lock_size + px(6) if padlock else 0)
                shown = fit(self, font, label, max(px(40), width - px(24) - dot - px(6) - extra))
                chip = px(10) + dot + px(6) + measure(self, font, shown) + extra + (px(5) if padlock else px(10))
                if checked:
                    (fill, edge), ink = self.chosen, colors.text
                else:
                    fill, edge, ink = colors.field, mix_color(colors.field, colors.muted, .22), colors.muted
            if x and x + chip > width:
                x, y = 0, y + height + gap
            tag, middle = f"chip:{index}", y + height / 2
            paint.box(x, y, x + chip, y + height, height // 2, fill, edge, tags=(tag,))
            if color is None:
                self.create_text(x + px(10), middle, text=shown, anchor="w", fill=ink, font=font, tags=(tag,))
            else:
                paint.image(disc(self, dot, color if checked else mix_color(colors.field, color, .45)),
                            x + px(10) + dot / 2, middle, tags=(tag,))
                text_x = x + px(10) + dot + px(6)
                self.create_text(text_x, middle, text=shown, anchor="w", fill=ink, font=font, tags=(tag,))
                text_x += measure(self, font, shown)
                if bounds:
                    self.create_text(text_x + px(6), middle, text=bounds, anchor="w", fill=color, font=bold,
                                     tags=(tag,))
                if padlock:
                    centre = x + chip - px(5) - lock_size / 2
                    lock_tag = f"lock:{index}"
                    paint.image(disc(self, lock_size, color if locked else mix_color(self.ground, color, .28)),
                                centre, middle, tags=(lock_tag,))
                    paint.image(hud_icon(self, "locked" if locked else "unlocked", px(11),
                                         mix_color(color, "#000000", .7) if locked else colors.text),
                                centre, middle, tags=(lock_tag,))
                    self.click(lock_tag, lock)
            self.click(tag, flip)
            x += chip + gap
        return y + height if self.chips else 1


class _Badge(LookCanvas):
    """A small round label, such as how sure the verdict is."""

    def __init__(self, parent, *, ground, px, font, points=8):
        self.points, self.tall = points, round(points * 2.5)
        super().__init__(parent, ground=ground, px=px, font=font, height=px(self.tall))
        self.value = None
        self.inline_links = False

    def show(self, text, color):
        self.value = (text, color) if text else None
        self.configure(width=measure(self, self.font(self.points, "bold"), text) + self.px(27) if text else 1)
        self.draw()

    def render(self, width):
        if not self.value:
            return 1
        text, color = self.value
        px, height = self.px, self.px(self.tall)
        self.paint.box(0, 0, width, height, height // 2, mix_color(self.ground, color, .15),
                       mix_color(self.ground, color, .45))
        self.paint.image(disc(self, px(6), color), px(11), height / 2)
        self.create_text(px(18), height / 2, text=text, anchor="w", fill=color, font=self.font(self.points, "bold"))
        return height


class _TabletChip(LookCanvas):
    """A copied tablet's worth as a chip (Fabi's choice A, 20.12.2026): a tinted pill like the badge "Mittel", only
    larger, the diamond that marks sought-after modifiers in the Map Device, the tier bold in its colour and the reason
    after a dot in a lighter tint. With `info` it is the second chip: "Lieber verkaufen" with a small i, its tooltip
    names what to do instead."""

    def __init__(self, parent, *, ground, px, font, points=13, tall=34, icon=18):
        self.points, self.tall, self.icon = points, tall, icon
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.value = None
        self.command = None
        self.inline_links = False

    def show(self, text, color, *, reason="", info=False, command=None):
        self.value = (text, color, reason, info) if text else None
        self.command = command
        width = 1
        if text:
            px = self.px
            width = measure(self, self.font(self.points, "bold"), text)
            if reason:
                width += measure(self, self.font(self.points), f" · {reason}")
            # Before the text the diamond, or room; after it the i with its room, or room.
            width += px(13) if info else px(self.icon + 15)
            width += px(self.points + 22) if info else px(15)
        self.configure(width=width)
        self.draw()

    def render(self, width):
        if not self.value:
            return 1
        text, color, reason, info = self.value
        px, height = self.px, self.px(self.tall)
        tags = ("chip",) if self.command else ()
        fill = mix_color(self.ground, color, .06 if info else .16)
        self.paint.box(0, 0, width, height, height // 2, fill, mix_color(self.ground, color, .45 if info else .5),
                       tags=tags)
        if info:
            x = px(13)
        else:
            self.paint.image(hud_icon(self, "gem", px(self.icon), color), px(8 + self.icon / 2), height / 2, tags=tags)
            x = px(self.icon + 15)
        bold = self.font(self.points, "bold")
        self.create_text(x, height / 2, text=text, anchor="w", fill=color, font=bold, tags=tags)
        if reason:
            self.create_text(x + measure(self, bold, text), height / 2, text=f" · {reason}", anchor="w",
                             fill=mix_color(color, "#ffffff", .45), font=self.font(self.points), tags=tags)
        if info:
            size = px(self.points + 4)
            middle = width - px(10) - size / 2
            self.paint.disc(middle, height / 2, size, fill, mix_color(fill, color, .8), max(1, px(1.2)), over=fill,
                            tags=tags)
            self.create_text(middle, height / 2, text="i", fill=color, font=self.font(max(7, self.points - 3), "bold"),
                             tags=tags)
        if self.command:
            self.click("chip", self.command)
        return height


class _SaleChip(LookCanvas):
    """The caption of a price tile, "Schnell weg" or "Mit Geduld" (Fabi's choice A, 20.12.2026): a small pill
    tinted in its tone without an edge, its symbol and word in the tone itself, as large as the badge "Sicher"."""

    def __init__(self, parent, *, ground, px, font, points=10):
        self.points, self.tall = points, round(points * 2.5)
        super().__init__(parent, ground=ground, px=px, font=font, height=px(self.tall))
        self.value = None
        self.inline_links = False

    def _symbol(self):
        """(size, room) of the symbol before the word: its pixels and the space it takes with the gap after it."""
        size = self.px(self.points + 3)
        return size, size + self.px(5)

    def show(self, text, color, icon=None):
        self.value = (text, color, icon) if text else None
        width = 1
        if text:
            width = measure(self, self.font(self.points, "bold"), text) + 2 * self.px(10)
            if icon:
                width += self._symbol()[1]
        self.configure(width=width)
        self.draw()

    def render(self, width):
        if not self.value:
            return 1
        text, color, icon = self.value
        px, height = self.px, self.px(self.tall)
        self.paint.box(0, 0, width, height, height // 2, mix_color(self.ground, color, .16))
        x = px(10)
        if icon:
            size, room = self._symbol()
            self.paint.image(hud_icon(self, icon, size, color), x + size / 2, height / 2)
            x += room
        self.create_text(x, height / 2, text=text, anchor="w", fill=color, font=self.font(self.points, "bold"))
        return height


def _refine_glyph(master, shape, size, color, gap):
    """A small sign drawn pixel by pixel (no font has the same ◆ and ☰), with room after it for the text."""
    image = tk.PhotoImage(master=master, width=size + gap, height=size)
    middle = (size - 1) / 2
    if shape == "diamond":
        for y in range(size):
            reach = middle - abs(y - middle)
            left, right = round(middle - reach), round(middle + reach)
            if right >= left:
                image.put(color, to=(left, y, right + 1, y + 1))
    else:
        bar = max(1, round(size / 5))
        for index in range(3):
            top = round(index * (size - bar) / 2)
            image.put(color, to=(0, top, size, top + bar))
    return image

class VerdictView(CompactView):
    """What the item sells for, in a few sentences: Verdict picks its own search (poe2_price_verdict), reads the
    listings without lures, says how sure the range is and how to loosen a search that finds too few. A free affix
    can be tried: the view searches the item as if it had a fitting modifier and compares. Listings and the full
    search wait in folds."""
    VIEW = "verdict"
    # Wide enough for the footer's four buttons beside "1 / 7 Mods gewählt" at 11 pt.
    WIDTH = 620
    # The item, its price and the verdict near the size the game draws them; the rest waits folded (Dom via Fabi,
    # 18.12.2026: icons and writing were too small to read beside the game). One small size, 10 pt, is left for side
    # notes; captions and summaries take 11, the verdict 12 (Fabi, 18.12.2026: "nicht mehr so viele kleine Schriften").
    # The item free on the card; the currency at least as tall as the price's digits; a thin socket ring around
    # a large rune (Fabi, 18.12.2026).
    ITEM_ICON, ITEM_POINTS = 90, 18
    PRICE_POINTS, PRICE_ICON = 30, 42
    SOCKET_ICON, TRAIT_POINTS = 32, 11
    SOCKET_RIM, SOCKET_ART = .05, .92
    FOLD_POINTS, FOLD_NOTE_POINTS, FOOTER_POINTS = 11, 11, 11
    SMALL, BODY, VERDICT = 10, 11, 12
    CONFIDENCE = {"sure": (("Sicher", "Reliable"), STATUS_TONES["ok"]),
              "fair": (("Mittel", "Fair"), STATUS_TONES["change"]),
              "unsure": (("Unsicher", "Uncertain"), STATUS_TONES["open"])}

    def __init__(self, *args, **options):
        self.smart = None
        self.assessment = None
        self.answered = None
        self.upgrades = ()
        # The free affix being tried: SimpleNamespace(upgrade, original) with the item as it was.
        self.trial = None
        super().__init__(*args, **options)

    def _look_font(self, points, *style):
        return (self.family, points, *style)

    # ---- the search Verdict chooses

    def _build_controls(self):
        chosen, self.selection = self.selection, {}
        self.smart = smart_selection(self.listing)
        super()._build_controls()
        if self.smart is None:
            # A unique whose lines roll compares by its rolls, not only by its name (rule 7); the base checked them.
            self.smart = self.unique_choice
        self.selection = chosen
        if self.smart is not None:
            rows = {controls.modifier.id: controls for controls in self.filter_rows}
            for controls in self.filter_rows:
                controls.checked.set(controls.modifier.id in self.smart.checked)
                controls.replaced = ()
                # A value whose price rises steeply is searched in the narrower span a night run found (rule 9).
                # Only one narrower than the window's: at ±5 % a learned ±5 % is the usual span, no other.
                learned = self._learned_span(controls.modifier.id)
                if learned is not None and not controls.tolerance.get().strip():
                    # Set while the view is built: no search waits for it yet.
                    controls.updating = True
                    controls.tolerance.set(str(learned))
                    controls.updating = False
                    self._set_bounds(controls)
            for controls in self.filter_rows:
                if controls.checked.get() and controls.covers:
                    controls.replaced = tuple(rows[ident] for ident in controls.covers
                                              if ident in rows and rows[ident] is not controls)
        # The item's lines the Verdict searches on its own: one of them left out makes the price at best fair
        # (_left_out_reason).
        self.default_lines = frozenset(controls.modifier.id for controls in self.filter_rows
                                       if controls.checked.get() and controls.side not in self.COMPUTED)
        for controls in self.filter_rows:
            if controls.side != "defence":
                continue
            name, _, value = controls.modifier.text.rpartition(": ")
            scaled = self.smart.scaled.get(controls.modifier.id) if self.smart else None
            if scaled is not None:
                controls.modifier = replace(controls.modifier, text=f"{name}: {scaled}")
                self._set_bounds(controls)
            # A defence total can be fixed, too: the lock searches at least the item's own value.
            controls.roll = int(scaled if scaled is not None else value)
        for controls in self.filter_rows:
            if controls.modifier.id in chosen:
                controls.checked.set(chosen[controls.modifier.id])

    def _toggle_lock(self, controls):
        # A top roll already searches exactly its value.
        roll = self.rolls.get(controls.modifier.id)
        if ((controls.modifier.at_least or roll is not None and not roll.perfect) and controls.saved_bounds is None
                and controls.roll is not None):
            controls.saved_bounds = controls.minimum.get(), controls.maximum.get()
            self._write_bounds(controls, self._number(controls.roll), "")
            self._query_changed()
            return
        super()._toggle_lock(controls)

    # ---- layout

    def _compose(self):
        self.folds = []
        item = self._card(self.form)
        self._item_header(item.body, tolerance=False, icon=self.ITEM_ICON, points=self.ITEM_POINTS)
        # A tablet's chips stand right under its name, first after it and before the price (Fabi's choice A,
        # 20.12.2026): a tablet has no quality or sockets, their line is free.
        upper = self.title_label.master
        strip = getattr(self, "traits_strip", None)
        line = 2 if strip is not None and strip.winfo_exists() and strip.master is upper else 1
        self._tablet_row(upper, lambda row: row.grid(row=line, column=1, sticky="ew", pady=(self.px(8), 0)))
        below = line + (self.tablet_row is not None)
        self._exceptional_chip(upper, below)
        self._resistance_hints(upper, below + (self.exceptional_chip is not None))
        self._compose_sale(item.body)
        if self.trial is None:
            self.upgrades = affix_upgrades(self.listing, self.raw) if self.raw else ()
        # Only the result shows at first. Below it, under "Ergebnis verbessern", three buttons side by side open the
        # listings, the search and its refinement, one at a time (Terence via Fabi, choice C of 21.12.2026: clear,
        # inviting buttons instead of folded lines; before, a line each, one under the other, Fabi 18.12.2026).
        folded = self._card(self.form, pady=(0, 0))
        self._fold_buttons(folded.body)
        offers, search, refine = (self._fold_holder(folded.body) for _ in range(3))
        self.offer_fold = _Fold(self, offers, self._offers_fold_caption, self._offers_fold_summary,
                                lambda body: self._offer_panel(body, title="", prices=False), eager=True,
                                headless=True)
        self.search_fold = _Fold(self, search, ("Suche", "Search"), self._search_summary, self._compose_search,
                                 eager=True, headless=True)
        self.refine = _Fold(self, refine, ("Suche verfeinern", "Refine search"), self._refine_summary,
                            self._build_refine, headless=True)
        self.filter_parts.extend((search, self.craft_holder, refine))
        self._compact_footer()
        self._offers_changed()
        self._folds_changed()

    # ---- "Ergebnis verbessern": the folds behind three buttons

    # (fold, HUD icon) of each button, in their order.
    FOLD_BUTTONS = (("offer_fold", "checklist"), ("search_fold", "lookup"), ("refine", "modifier"))
    # Larger writing and taller than in the draft (11 pt, icon 15, padding 11×6) and than the footer's buttons (Fabi,
    # 21.12.2026: "die Knöpfe noch etwas größer"); all three still side by side in the window's 620 px.
    FOLD_BUTTON_POINTS, FOLD_BUTTON_ICON, FOLD_BUTTON_PADDING, FOLD_BUTTON_GAP = 12, 16, (10, 8), 6

    def _fold_holder(self, parent):
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        return holder

    def _fold_buttons(self, parent):
        """The caption, the three buttons (grey; the open one in the chosen blue, Fabi's colour direction B) and one
        quiet line of what the search compares. The buttons wrap to a second line in a narrow window."""
        px, colors = self.px, self.colors
        block = self.fold_block = tk.Frame(parent, bg=self.panel)
        block.pack(fill="x")
        tk.Label(block, text=self.text("ERGEBNIS VERBESSERN", "IMPROVE THE RESULT"), bg=self.panel, fg=colors.text, bd=0,
                 anchor="w", font=(self.family, self.BODY, "bold")).pack(fill="x")
        tones = self.looks.palette.tones
        fill, hover = mix_color(self.panel, colors.text, .07), tones["plain"][3]
        chosen, _ = self._chosen_colors()
        tones["fold-button"] = (fill, fill, colors.text, hover)
        tones["fold-button-open"] = (chosen, chosen, colors.text, hover)
        self.fold_lines = [tk.Frame(block, bg=self.panel) for _ in self.FOLD_BUTTONS]
        self.fold_pills = []
        padx, pady = self.FOLD_BUTTON_PADDING
        for index, (_, icon) in enumerate(self.FOLD_BUTTONS):
            picture = hud_icon(block, icon, px(self.FOLD_BUTTON_ICON), colors.text)
            pill = Pill(block, "", lambda index=index: self._fold_pressed(index), looks=self.looks, tone="fold-button",
                        size=self.FOLD_BUTTON_POINTS, image=picture, padx=padx, pady=pady, ground=self.panel)
            pill.picture = picture
            self.fold_pills.append(pill)
        self.fold_summary = tk.Label(block, bg=self.panel, fg=colors.muted, bd=0, anchor="w", justify="left",
                                     font=(self.family, self.SMALL))
        self._wrap(self.fold_summary)
        self.fold_layout = None
        block.bind("<Configure>", lambda _event: self._layout_fold_buttons(), add="+")

    def _fold_available(self, name):
        """A fold's button shows while its part has a place: the search and its refinement step aside while a market
        price stands alone (_market_alone)."""
        fold = getattr(self, name, None)
        # While the view builds itself anew, a fold may still be the one of the card before.
        return fold is not None and fold.parent.winfo_exists() and bool(fold.parent.winfo_manager())

    def _layout_fold_buttons(self):
        block = getattr(self, "fold_block", None)
        if block is None or not block.winfo_exists():
            return
        px = self.px
        width = block.winfo_width()
        shown = [pill for pill, (name, _) in zip(self.fold_pills, self.FOLD_BUTTONS) if self._fold_available(name)]
        summary = bool(self.fold_summary.cget("text")) and self._fold_available("search_fold")
        key = (width, tuple(str(pill) for pill in shown), summary,
               tuple(pill.winfo_reqwidth() for pill in shown))
        if key == self.fold_layout:
            return
        self.fold_layout = key
        gap = px(self.FOLD_BUTTON_GAP)
        for widget in (*self.fold_pills, *self.fold_lines, self.fold_summary):
            widget.pack_forget()
        line, used = 0, 0
        for pill in shown:
            need = pill.winfo_reqwidth()
            if used and width > 1 and used + need > width:
                line, used = line + 1, 0
            pill.pack(in_=self.fold_lines[line], side="left", padx=(0, gap))
            used += need + gap
        for index in range(line + 1 if shown else 0):
            self.fold_lines[index].pack(fill="x", pady=(px(10) if index == 0 else px(6), 0))
        if summary:
            self.fold_summary.pack(fill="x", pady=(px(9), 0))

    def _folds_changed(self):
        """Each button names its part, the open one turns blue; the line below names what the search compares."""
        pills = getattr(self, "fold_pills", None)
        if not pills or not pills[0].winfo_exists():
            return
        count = len(self.offers)
        titles = (self.text(f"{count} Angebote ansehen" if count != 1 else "1 Angebot ansehen",
                            f"See {count} listings" if count != 1 else "See 1 listing") if count
                  else self.text("Angebote ansehen", "See listings"),
                  self.text("Suche anpassen", "Adjust search"), self.text("Mods & Filter", "Mods & filters"))
        for pill, (name, _), title in zip(pills, self.FOLD_BUTTONS, titles):
            fold = getattr(self, name, None)
            if pill.button.cget("text") != title:
                pill.button.configure(text=title)
            pill.set_tone("fold-button-open" if fold is not None and fold.shown else "fold-button")
        parts = []
        if getattr(self, "search_fold", None) is not None:
            parts.append(self._search_summary())
        if getattr(self, "refine", None) is not None:
            parts.extend(self._refine_summary().split(" · ")[1:])
        text = " · ".join(part for part in parts if part)
        self.fold_summary.configure(text=self.text("Gesucht: ", "Searched: ") + text if text else "")
        self._layout_fold_buttons()
        self._paint_refine_buttons()

    def _fold_pressed(self, index):
        """One part open at a time: a button opens its part and closes the one open before; pressed again, it
        closes its part."""
        self.refine_auto = False
        folds = [getattr(self, name) for name, _ in self.FOLD_BUTTONS]
        target = folds[index]
        opening = not target.shown
        with self._one_fit():
            for fold in folds:
                if fold is not target and fold.shown:
                    fold.show(False)
            target.show(opening)
            self._fit_to_content()

    def _market_alone(self, alone):
        super()._market_alone(alone)
        self._layout_fold_buttons()

    def _exceptional_chip(self, upper, below):
        """"Exceptional" right after the name of an Exceptional base (Fabi, 20.12.2026: his rare Tasalian Focus with
        two sockets), a quiet grey chip whose i says why and how the search compares (market_exceptional)."""
        self.exceptional_chip = self.exceptional_fit = None
        self.exceptional = market_exceptional(self.listing, self.raw or "")
        title = self.title_label
        if not self.exceptional or title is None or not title.winfo_exists():
            return None
        # The line under the name spans the name and the chip.
        strip = getattr(self, "traits_strip", None)
        if strip is not None and strip.winfo_exists() and strip.master is upper:
            strip.grid_configure(columnspan=2)
        soft = mix_color(self.colors.text, self.colors.muted, .45)
        chip = self.exceptional_chip = _TabletChip(upper, ground=self.panel, px=self.px, font=self._tablet_font,
                                                   **SMALL_TABLET_CHIP)
        chip.show(self.terms("Außergewöhnlich", "Exceptional", "Exceptional"), soft, info=True,
                  command=lambda: self._show_tip(chip, self._exceptional_tip()))
        chip.bind("<Enter>", lambda _event: self._tip_later(chip, self._exceptional_tip()), add="+")
        chip.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        cell = getattr(self, "whatif_cell", None)

        def fit(_event=None):
            # Right after the name while both fit. When "Was wäre wenn" stands in the next column and the line runs
            # short, the chip goes under the sockets, whole, and the name keeps its line.
            if not chip.winfo_exists() or not title.winfo_exists():
                return
            beside = cell.winfo_reqwidth() + self.px(10) if cell is not None and cell.winfo_exists() \
                and cell.winfo_children() else 0
            name = tkfont.Font(font=title.cget("font")).measure(title.cget("text"))
            room = upper.winfo_width() - upper.grid_bbox(1, 0)[0]
            tight = name + chip.winfo_reqwidth() + self.px(12) + beside > room
            upper.columnconfigure(1, weight=int(tight))
            upper.columnconfigure(2, weight=int(not tight))
            title.grid_configure(sticky="ew" if tight else "w")
            place = chip.grid_info()
            if (place.get("row"), place.get("column")) == ((below, 1) if tight else (0, 2)):
                return
            if tight:
                chip.grid(row=below, column=1, columnspan=2, sticky="w", padx=0, pady=(self.px(6), 0))
            else:
                chip.grid(row=0, column=2, columnspan=1, sticky="w", padx=(self.px(12), 0), pady=0)

        self.exceptional_fit = fit
        fit()
        upper.bind("<Configure>", fit, add="+")
        return chip

    def _whatif_paint_header(self):
        # "Was wäre wenn" came or went: the Exceptional chip finds its place again once the header is laid out.
        super()._whatif_paint_header()
        fit = getattr(self, "exceptional_fit", None)
        if fit is not None:
            self.window.after_idle(fit)

    def _exceptional_tip(self):
        """(title, text) of the Exceptional chip's tooltip: what makes the base exceptional and what the search does
        about it, as it stands when the mouse comes."""
        item = self.listing
        if "sockets" in self.exceptional:
            limit = market_socket_limit(item)
            parts = [self.text(f"{item.sockets} Sockel, wo die Basis sonst höchstens {limit} hat.",
                               f"{item.sockets} sockets where the base otherwise has at most {limit}.")]
        else:
            parts = [self.text("So nennt das Spiel eine Basis mit einem Sockel mehr oder mehr Qualität als sonst.",
                               "The game's name for a base with one socket more or more quality than usual.")]
        checked, lower, _ = self.trait_filters["sockets"]
        if checked.get() and lower.get().strip():
            parts.append(self.text(f"Verglichen wird nur mit Angeboten ab {lower.get().strip()} Sockeln.",
                                   f"It compares only with listings with at least {lower.get().strip()} sockets."))
        else:
            parts.append(self.text("Die Sockel stehen nicht in der Suche, der Preis kann zu tief liegen.",
                                   "The sockets are not in the search, the price may be too low."))
        return self.terms("Außergewöhnlich", "Exceptional", "Exceptional"), " ".join(parts)

    def _resistance_hints(self, upper, line):
        """Under the name a chip for each resistance of 66 % and more that the search leaves to the total (Fabi,
        20.12.2026; market_high_resistances): quiet grey from 66 %, in the colour of "Mittel" above 72 %; a click adds
        its own total to the search, the i tells why. Above 75 % the Verdict searches it on its own from the start."""
        self.resistance_row = None
        highs = [high for high in market_high_resistances(self.listing) if high.level != "alone"]
        if not highs or self.trial is not None:
            return None
        row = self.resistance_row = FlowRow(upper, bg=self.panel, gap=self.px(8))
        row.highs, row.line = highs, line
        self._refresh_resistance_hints()
        return row

    def _refresh_resistance_hints(self):
        """The chips of the resistances not in the search yet; none, the row goes."""
        row = getattr(self, "resistance_row", None)
        if row is None or not row.winfo_exists():
            return
        checked = {controls.modifier.id for controls in self.filter_rows if controls.checked.get()}
        shown = tuple(high for high in row.highs if high.ident not in checked)
        if shown == getattr(row, "shown", None):
            return
        row.shown = shown
        self._hide_tip()
        for child in row.winfo_children():
            child.destroy()
        if not shown:
            row.grid_remove()
            return
        quiet = mix_color(self.colors.text, self.colors.muted, .45)
        for high in shown:
            chip = _TabletChip(row, ground=self.panel, px=self.px, font=self._tablet_font, **SMALL_TABLET_CHIP)
            name = resistance_name(high.part, self.language)
            value = f"{high.value:f}"
            chip.show(self.text(f"{name} {value} %", f"{name} {value}%"),
                      STATUS_TONES["change"] if high.level == "urge" else quiet,
                      reason=self.text("Auch einzeln prüfen?", "Check it on its own too?"), info=True,
                      command=lambda high=high: self._search_resistance(high))
            tip = self._resistance_tip(high)
            chip.bind("<Enter>", lambda _event, chip=chip, tip=tip: self._tip_later(chip, tip), add="+")
            chip.bind("<Leave>", lambda _event: self._hide_tip(), add="+")
        if not row.winfo_manager():
            row.grid(row=row.line, column=1, columnspan=2, sticky="ew", pady=(self.px(8), 0))
        row.reflow()

    def _resistance_tip(self, high):
        name, value = resistance_name(high.part, self.language), f"{high.value:f}"
        return (self.text("Auch einzeln prüfen?", "Check it on its own too?"), self.text(
            f"{name} kommt aus allen Zeilen zusammen auf {value} %. Ein einzelner Widerstand so hoch ist selten, die "
            "Summe aller Elementarwiderstände bewertet ihn zu niedrig. Ein Klick nimmt ihn als eigenen Wert in die "
            "Suche.",
            f"All lines together give {value}% {name}. A single resistance this high is rare, the total of all "
            "elemental resistances undervalues it. A click adds it to the search as a value of its own."))

    def _search_resistance(self, high):
        """The chip's click: the resistance's own total in the search; the search waits for its button."""
        controls = next((controls for controls in self.filter_rows if controls.modifier.id == high.ident), None)
        if controls is None or controls.checked.get():
            return
        controls.checked.set(True)
        self._checked_changed(controls)

    def _fold_row(self, parent):
        """A further fold of the card of folds, under a rule."""
        row = tk.Frame(parent, bg=self.panel)
        row.pack(fill="x")
        self._rule(row, pady=(self.px(10), self.px(10)))
        return row

    def _show_price(self, summary, *, icon=None):
        super()._show_price(summary, icon=icon or self.PRICE_ICON)
        if summary is None:
            self._show_sale(None)
        if summary is None and self.market_quote is None:
            # The status stands once, in the verdict's sentence below (Fabi, 18.12.2026: it stood twice).
            self.price_note.configure(text="")
        # The currency is the large picture beside the price; its name no longer stands beside it as well (Fabi,
        # 20.12.2026: "1,5–1,6 [Divine]" instead of "1,5–1,6 [Divine] Divine").
        self._show_start()

    def _awaits_search(self):
        """No price yet and nothing on the way: the search has not started, or a changed search waits for it."""
        return (not self.offers and self.market_quote is None and self.request_job is None
                and self.auto_job is None and not self.open_search_waits
                and self.message.cget("text") == self._initial_message())

    def _show_start(self):
        """The start button in the price's place while a search waits. "Neu suchen" below shows from the first
        search on, and wherever the start button does not stand (a market price, a message)."""
        button, text = getattr(self, "start_button", None), getattr(self, "verdict_text", None)
        if button is None or not button.winfo_exists() or text is None or not text.winfo_exists():
            return
        waiting = self._awaits_search()
        if waiting and not button.winfo_manager():
            for part in (self.price_big, self.price_icon, self.range_rest, self.range_icon):
                part.pack_forget()
            button.pack(side="left", before=self.price_note, pady=(self.px(4), self.px(4)))
            # The button says it all: no empty line of the verdict's sentence below it.
            text.pack_forget()
        elif not waiting and button.winfo_manager():
            button.pack_forget()
            self.price_big.pack(side="left", before=self.price_note)
            self.price_icon.pack(side="left", after=self.price_big, padx=(self.px(5), self.px(8)))
            text.pack(fill="x", pady=(self.px(6), 0), after=self.price_big.master)
            if not self.offers:
                text.configure(text=self.message.cget("text"))
        footer = getattr(self, "search_button", None)
        if footer is None or not footer.winfo_exists():
            return
        # Not while the search of the copied item waits for the league list: it starts by itself.
        again = self.searched or not (waiting or self.open_search_waits)
        self._footer_show(footer, again)

    def _search_offers(self, cursor=None, reason=None):
        super()._search_offers(cursor, reason)
        self._show_start()

    def _query_changed(self, *_):
        super()._query_changed(*_)
        # A changed search that the view runs again by itself shows no start button meanwhile.
        self._show_start()
        self._refresh_resistance_hints()

    def _search_fold(self, parent):
        """The search as chips, folded under a rule in `parent`; returns its row."""
        row = self._fold_row(parent)
        self.search_fold = _Fold(self, row, ("Suche", "Search"), self._search_summary, self._compose_search,
                                 eager=True, pady=(0, 0))
        return row

    def _span_of(self, controls):
        """The span in percent a row is searched with, its own or the window's; None for a fixed or hand-set row."""
        if controls.saved_bounds is not None or controls.manual_bounds:
            return None
        value = controls.tolerance.get().strip() or self.tolerance.get().strip()
        return float(value.replace(",", ".")) if self._valid_tolerance(value) else None

    def _learned_span(self, ident):
        """The span a night run learned for the filter `ident` (rule 9) as the rules give it, only where it is
        narrower than the window's tolerance: with the check's ±5 % a learned ±5 % is no narrower span; None
        otherwise."""
        learned = getattr(self.smart, "tolerances", {}).get(ident) if self.smart else None
        if learned is None:
            return None
        window = self.tolerance.get().strip()
        if self._valid_tolerance(window) and float(learned) >= float(window.replace(",", ".")):
            return None
        return learned

    def _search_summary(self):
        """The folded search in a few words: by base, how many values and the tolerance."""
        chosen = sum(controls.checked.get() for controls in self.filter_rows)
        by_base = self._sells_by_base()
        # "Basis" while the own base is searched; every base of the archetype is the usual search and goes unsaid.
        parts = [self.text("Basis", "Base")] if self._own_base_chosen() else []
        if chosen:
            parts.append(self.text(f"{chosen} Werte" if chosen != 1 else "1 Wert",
                                   f"{chosen} values" if chosen != 1 else "1 value"))
            tolerance = self.tolerance.get().strip()
            # A row's own tolerance (learned at night or set by hand) counts as well: else the summary says ±10 %
            # while the reason above says ±3 % (screenshot, 19.12.2026).
            numbers = sorted({span for controls in self.filter_rows
                              if controls.checked.get() and (span := self._span_of(controls)) is not None})

            def shown(value):
                # A decimal comma wherever the text is German, hybrid included (second review, 19.12.2026).
                return f"{value:g}".replace(".", ",") if self.language != "en" else f"{value:g}"

            if len(numbers) > 1:
                low, high = shown(numbers[0]), shown(numbers[-1])
                parts.append(self.text(f"Toleranz ±{low}–{high} %", f"tolerance ±{low}–{high}%"))
            elif numbers or tolerance:
                span = shown(numbers[0]) if numbers else tolerance
                parts.append(self.text(f"Toleranz ±{span} %", f"tolerance ±{span}%"))
        elif not by_base:
            parts.append(self.text("nur nach Name", "by name only"))
        return " · ".join(parts)

    def _compose_sale(self, parent):
        """The verdict and the free affix below it."""
        px, colors = self.px, self.colors
        fill = mix_color(self.panel, "#ffffff", .035)
        box = RoundCard(parent, self.looks, fill=fill, ground=self.panel, padx=14, pady=12)
        box.pack(fill="x", pady=(px(10), 0))
        ground = self.verdict_ground = box.body.cget("bg")
        top = tk.Frame(box.body, bg=ground)
        top.pack(fill="x")
        self.verdict_caption = tk.Label(top, bg=ground, fg=colors.text, bd=0, font=(self.family, self.BODY, "bold"),
                                        anchor="w")
        self.verdict_caption.pack(side="left")
        self.badge = _Badge(top, ground=ground, px=px, font=self._look_font, points=self.SMALL)
        self.badge.pack(side="right")
        self.verdict_top = top
        line = self._price_line(box.body, points=self.PRICE_POINTS, note=self.BODY)
        line.pack(fill="x", pady=(px(4), 0))
        # The range's upper end where it lists in another currency (option "Spanne", Fabi, 20.12.2026):
        # "10 [Exalted] – 2 [Chaos]". It stands in the price line behind the first currency's picture (_show_sale).
        self.range_rest = tk.Label(line, text="", bg=ground, fg=colors.text, bd=0,
                                   font=(self.heading_family, self.PRICE_POINTS, "bold"))
        self.range_icon = tk.Label(line, bg=ground, bd=0)
        # Two prices a player can list instead of the listings' range (Fabi's variant C, 20.12.2026): "Schnell weg"
        # and "Mit Geduld", each a whole number with its currency's picture, as two tiles side by side (his choice A
        # of the same day). They take the price line's place where they differ (_show_sale); the listings' own price
        # stands small below them.
        self.sale_row = tk.Frame(box.body, bg=ground)
        self.sale_quick = self._sale_price(self.sale_row, "quick", self.text("Schnell weg", "Sells fast"))
        self.sale_patient = self._sale_price(self.sale_row, "patient", self.text("Mit Geduld", "With patience"))
        self.sale_apart = None
        self._fit_sale()
        self.sale_row.bind("<Configure>", self._fit_sale)
        self.offers_from = prose_label(box.body, self.app, self.language, bg=ground, fg=colors.muted,
                                       font=(self.family, self.BODY))
        self._wrap(self.offers_from)
        # Before the first search the price's place holds the button that starts it, in the Buildschmiede blue of
        # the main buttons; "Neu suchen" below is for searching again (Fabi, 18.12.2026).
        tone = "trade-search" if "trade-search" in self.looks.palette.tones else "primary"
        self.start_button = Pill(line, self.text("Suche starten", "Start search"),
                                 lambda: self._search_offers(reason="Suche-starten-Knopf"), looks=self.looks,
                                 tone=tone, size=self.VERDICT, padx=16, pady=5, ground=ground)
        # The sentence in the term look of the HUD: terms in their colour, numbers bold, a price as its number with
        # the currency's picture (poe2_prose, Fabi's choice B, L144, 19.12.2026).
        self.verdict_text = prose_label(box.body, self.app, self.language, bg=ground, fg=colors.text,
                                        font=(self.family, self.VERDICT))
        self.verdict_text.pack(fill="x", pady=(px(6), 0))
        self._wrap(self.verdict_text)
        # Why the search compares as it does, with what a night run saw (rule 9); empty where no rule applies.
        self.reason_text = tk.Label(box.body, bg=ground, fg=colors.muted, bd=0, anchor="w", justify="left",
                                    font=(self.family, self.BODY))
        self._wrap(self.reason_text)
        self.notice = tk.Frame(box.body, bg=ground)
        self.disclaimer = tk.Label(box.body, bg=ground, fg=mix_color(colors.muted, ground, .2), bd=0, anchor="w",
                                   justify="left", font=(self.family, self.SMALL),
                                   text=self.text("Schätzung aus aktuellen Angeboten, keine Verkaufspreise.",
                                                  "An estimate from current listings, not sales."))
        self.disclaimer.pack(fill="x", pady=(px(10), 0))
        self._wrap(self.disclaimer)
        self.craft_holder = tk.Frame(parent, bg=self.panel)
        self.craft_holder.pack(fill="x")

    def _sale_price(self, parent, key, caption):
        """One price of the sale as a tile (Fabi's choice A, 20.12.2026): a grey card without an edge, the caption
        as a small chip in the price's tone (SALE_TONES), below it the number as large as the price line's with the
        currency's picture. The chip says it all: no line of text under the number."""
        px, ground = self.px, parent.cget("bg")
        fill = mix_color(ground, "#ffffff", .045)
        tile = RoundCard(parent, self.looks, fill=fill, edge=fill, ground=ground, padx=SALE_TILE_PAD[0],
                         pady=SALE_TILE_PAD[1], radius=px(12))
        chip = _SaleChip(tile.body, ground=fill, px=px, font=self._look_font, points=self.SMALL)
        chip.pack(anchor="w")
        chip.show(caption, SALE_TONES[key], SALE_ICONS[key])
        row = tk.Frame(tile.body, bg=fill)
        row.pack(anchor="w", pady=(px(6), 0))
        big = tk.Label(row, text="", bg=fill, fg=self.colors.text, bd=0,
                       font=(self.heading_family, self.PRICE_POINTS, "bold"))
        big.pack(side="left")
        icon = tk.Label(row, bg=fill, bd=0)
        icon.pack(side="left", padx=(px(5), 0))
        return SimpleNamespace(tile=tile, chip=chip, big=big, icon=icon)

    def _tile_width(self, shown):
        """The pixels a price tile needs for its chip, or its number and picture, whichever is wider."""
        price = shown.big.winfo_reqwidth() + self.px(5) + shown.icon.winfo_reqwidth()
        return max(shown.chip.winfo_reqwidth(), price) + 2 * self.px(SALE_TILE_PAD[0])

    def _fit_sale(self, _event=None):
        """The two tiles side by side as equal halves, or one under the other where the window is too narrow for
        both: stacked rather than cut off (Fabi, 20.12.2026)."""
        row = getattr(self, "sale_row", None)
        if row is None or not row.winfo_exists():
            return
        gap, width = self.px(SALE_GAP), row.master.winfo_width()
        shown = (self.sale_quick, self.sale_patient)
        # Before the box has its width it stands side by side; its first <Configure> checks again.
        apart = width <= 1 or tiles_side_by_side(width, [self._tile_width(price) for price in shown], gap)
        if apart == self.sale_apart:
            return
        self.sale_apart = apart
        quick, patient = (price.tile for price in shown)
        if apart:
            for column in (0, 1):
                row.columnconfigure(column, weight=1, uniform="sale")
            quick.grid(row=0, column=0, sticky="nsew", padx=(0, gap // 2), pady=0)
            patient.grid(row=0, column=1, sticky="nsew", padx=(gap - gap // 2, 0), pady=0)
        else:
            row.columnconfigure(0, weight=1, uniform="")
            row.columnconfigure(1, weight=0, uniform="")
            quick.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
            patient.grid(row=1, column=0, sticky="ew", padx=0, pady=(gap, 0))

    def _set_sale_price(self, shown, price):
        big, icon = shown
        big.configure(text=str(price[0]))
        art = build_icon(icon, market_unit_art(price[1]), self._price_icon_px(self.PRICE_ICON))
        icon.configure(image=art or "")
        icon.image = art

    def _show_sale(self, found, rates=None):
        """The price to list the item for, from the Assessment `found` (Fabi's variant C, 20.12.2026: "1,4–2 Chaos"
        cannot be listed). One price stands in the price line; two take its place side by side as "Schnell weg" and
        "Mit Geduld". Below, small, the listings' own price where it reads otherwise: "Angebote ab 1,4 [Chaos]".
        With the option "Spanne" both stand in the price line as the old range, in the same whole numbers: "10–14
        [Exalted]" or "10 [Exalted] – 2 [Chaos]" (Fabi, 20.12.2026). Without `found` the price line shows what it shows
        before a search or with a market price."""
        row, line, below = getattr(self, "sale_row", None), self.price_big.master, getattr(self, "offers_from", None)
        if row is None or not row.winfo_exists():
            return
        top, pady = self.verdict_top, (self.px(4), 0)
        currency = found.summary.currency if found is not None else None
        quick, patient = sale_prices(found.low, found.high, currency, rates) if found is not None else (None, None)
        self.sale_shown = (quick, patient) if found is not None else None
        # Two prices side by side, or one line: a single price, or both as a range.
        apart = patient is not None and price_style(self.app) == "sale"
        if not apart:
            row.pack_forget()
            if not line.winfo_manager():
                line.pack(fill="x", pady=pady, after=top)
        else:
            line.pack_forget()
            if not row.winfo_manager():
                row.pack(fill="x", pady=pady, after=top)
            self._set_sale_price((self.sale_quick.big, self.sale_quick.icon), quick)
            self._set_sale_price((self.sale_patient.big, self.sale_patient.icon), patient)
            # Longer numbers may no longer fit side by side, shorter ones again.
            self._fit_sale()
        ends = sale_range(quick, None if apart else patient) if quick is not None else ()
        if ends:
            self._set_sale_price((self.price_big, self.price_icon), ends[0])
        if len(ends) > 1:
            self._set_sale_price((self.range_rest, self.range_icon), (f"– {ends[1][0]}", ends[1][1]))
            self.range_rest.pack(side="left", after=self.price_icon)
            self.range_icon.pack(side="left", after=self.range_rest, padx=(self.px(5), self.px(8)))
        else:
            self.range_rest.pack_forget()
            self.range_icon.pack_forget()
        parts = []
        # The cheapest listing as the HUD writes prices: 1,43 Chaos Orbs read "10 [Exalted]" like the quick price and
        # go unsaid, 1,5 Divine Orbs beside "30 [Chaos]" stand below (Fabi, 20.12.2026: fewer decimals).
        shown = self._shown(found.low, currency, rates) if quick is not None else None
        if shown is not None and shown != (price_text(quick[0], self.language, quick[1]), quick[1]):
            listed = f"{shown[0]} {unit_label(shown[1], self.language)}"
            parts.append(self.text(f"Angebote ab {listed}", f"Listings from {listed}"))
        if apart and (scope := self._corruption_note()):
            # Beside a single price or a range it stands in the price line.
            parts.append(scope)
        if not parts:
            below.pack_forget()
            return
        below.configure(text=" · ".join(parts))
        if not below.winfo_manager():
            below.pack(fill="x", pady=(self.px(2), 0), after=row if apart else line)

    def _compose_search(self, search):
        """The search as chips with the tolerance, in the search's fold."""
        px, colors = self.px, self.colors
        self.chip_row = FilterChips(search, ground=self.panel, colors=colors, px=px, font=self._look_font,
                                    chosen=self._chosen_colors(), points=self.SMALL)
        self.chip_row.pack(fill="x", pady=(px(8), 0))
        head, self.tolerance_entry = self._tolerance_field(search)
        head.pack(fill="x", pady=(px(8), 0))
        self.search_note = self._label(head, self._search_note(), color=colors.muted, points=self.SMALL)
        self.search_note.pack(side="left", padx=(px(14), 0))
        self.chip_hint = self._label(search, self._chip_hint_text(self._sells_by_base()),
                                     color=mix_color(colors.muted, self.panel, .2), points=self.SMALL)
        self.chip_hint.pack(fill="x", pady=(px(5), 0))
        self._wrap(self.chip_hint)

    def _tolerance_field(self, parent):
        """"Toleranz ± [5] %" in a row of its own in `parent`: (row, entry). Every field is the window's one
        tolerance; a change waits for "Suche starten" like any other change of the search."""
        px, muted = self.px, self.colors.muted
        row = tk.Frame(parent, bg=self.panel)
        self._label(row, self.text("Toleranz ±", "Tolerance ±"), color=muted, points=self.BODY).pack(
            side="left", padx=(0, px(6)))
        entry = self._entry(row, self.tolerance, width=4)
        entry.configure(font=(self.family, self.BODY))
        entry.pack(side="left")
        self._label(row, "%", color=muted, points=self.BODY).pack(side="left", padx=(px(4), 0))
        return row, entry

    # ---- "Mods & Filter": a row of buttons above the modifiers

    # (key, German, hybrid, English) of the buttons above the modifiers, in their order.
    REFINE_BUTTONS = (("slots", "+ Mod hinzufügen", "+ Mod hinzufügen", "+ Add modifier"),
                      ("base", "Nur diese Basis", "Nur diese Base", "This base only"),
                      ("more", "Weitere Filter", "Weitere Filter", "More filters"))
    REFINE_POINTS, REFINE_PADDING, REFINE_GAP = 10, (8, 4), 6

    def _build_refine(self, body):
        """Under the buttons everything tidy, the actions as buttons of their own (Fabi, 21.12.2026: "+ Mod
        hinzufügen", "nur Base anzeigen"): one row with "+ Mod hinzufügen", "Nur diese Basis" and "Weitere Filter",
        the tolerance at its end, above the values it widens (Fabi, 20.12.2026). Below it the modifiers; free slots
        open among them, the further filters below them with "Auch verderbte" (_item_states). Before, two blue chips
        with quiet summaries stood under the list."""
        px = self.px
        actions = self.refine_actions = tk.Frame(body, bg=self.panel)
        actions.pack(fill="x", pady=(px(8), px(4)))
        row, self.refine_tolerance = self._tolerance_field(actions)
        self.refine_tolerance_row, self.refine_wide = row, None
        self.refine_line = tk.Frame(actions, bg=self.panel)
        self._fit_refine_actions()
        actions.bind("<Configure>", lambda _event: self._fit_refine_actions(), add="+")
        padx, pady = self.REFINE_PADDING
        commands = {"slots": self._toggle_slots, "base": self._toggle_own_base, "more": self._toggle_more_filters}
        # A sign before two of them (Fabi's choice B, 21.12.2026): the sand of "yours" for the item's own base, a
        # quiet ☰ for the filters; "+ Mod hinzufügen" says its sign in its text.
        glyphs = {"base": _refine_glyph(actions, "diamond", px(11) | 1, self.theme.accent, px(6)),
                  "more": _refine_glyph(actions, "bars", px(10), self.colors.muted, px(6))}
        self.refine_pills = {key: Pill(self.refine_line, "", commands[key], looks=self.looks, tone="fold-button",
                                       size=self.REFINE_POINTS, padx=padx, pady=pady, ground=self.panel,
                                       image=glyphs.get(key))
                             for key, *_ in self.REFINE_BUTTONS}
        self.refine_glyphs = glyphs
        self.refine_shown = None
        self._filters(body, compact=True)
        self.slot_fold = None
        self._more_filters(body, prices=True, tolerance=False)
        self._refresh_filters()

    def _fit_refine_actions(self):
        """The tolerance at the end of the buttons' row, or below them on the right where the row is too narrow
        for both (a German window of 620 px)."""
        actions, row, line = self.refine_actions, self.refine_tolerance_row, self.refine_line
        if not actions.winfo_exists():
            return
        need = line.winfo_reqwidth() + row.winfo_reqwidth() + self.px(12)
        wide = actions.winfo_width() <= 1 or actions.winfo_width() >= need
        if wide == self.refine_wide:
            return
        self.refine_wide = wide
        row.pack_forget()
        line.pack_forget()
        if wide:
            row.pack(side="right", anchor="n", pady=(self.px(3), 0))
            line.pack(side="left", fill="x", expand=True)
        else:
            line.pack(side="top", fill="x")
            row.pack(side="top", anchor="e", pady=(self.px(2), 0))

    def _more_filters(self, parent, *, prices=False, tolerance=False):
        """No bar of their own: "Weitere Filter" above the modifiers opens the further filters below them."""
        self.more_bar = tk.Frame(parent, bg=self.panel, height=1)
        self.more_bar.pack(fill="x")
        self.more_toggle = self.more_summary = None
        self.more_parent, self.more_extras, self.more_box = parent, (prices, tolerance), None
        self._show_more_filters(False)

    def _show_more_filters(self, shown):
        self.more_shown = shown
        if shown:
            if self.more_box is None:
                self.more_box = tk.Frame(self.more_parent, bg=self.panel)
                self._fill_more_filters(self.more_box)
            self.more_box.pack(fill="x", after=self.more_bar, pady=(self.px(6), 0))
        elif self.more_box is not None:
            self.more_box.pack_forget()
        # The search line names "Auch verderbte" only while the further filters are folded.
        self._folds_changed()

    def _more_filter_parts(self):
        """The search line names the tolerance already ("Toleranz ±10 %")."""
        return [part for part in super()._more_filter_parts() if not part.startswith("± ")]

    def _toggle_slots(self):
        """Free slots open among the modifiers; with none free the button says so and stays."""
        if not any(self._free_slots().values()) and not self.show_empty.get():
            return
        self.show_empty.set(not self.show_empty.get())
        self._render_empty_slots()

    def _slots_changed(self):
        self._paint_refine_buttons()

    def _toggle_own_base(self):
        """Only listings of the item's own base, or again every base of its archetype."""
        pair = self._base_pair()
        if not pair:
            return
        own = market_own_base(self.listing)
        labels = dict(pair)
        if self._own_base_chosen():
            self.base_choice.set(next(label for key, label in pair if key != own))
        elif own in labels:
            self.base_choice.set(labels[own])

    def _refine_buttons(self):
        """{key: (title, open)} of the buttons the item has: no free slots for a unique, no base button without a
        pair of bases to switch between."""
        buttons = {}
        if not self.listing.unique:
            free = any(self._free_slots().values())
            title = self.text("+ Mod hinzufügen", "+ Add modifier") if free or self.show_empty.get() else \
                self.text("Kein Slot frei", "No open slot")
            buttons["slots"] = (title, free and self.show_empty.get())
        if self._base_pair():
            buttons["base"] = (self.terms("Nur diese Basis", "Nur diese Base", "This base only"),
                               self._own_base_chosen())
        buttons["more"] = (self.text("Weitere Filter", "More filters"), bool(getattr(self, "more_shown", False)))
        return buttons

    def _paint_refine_buttons(self):
        pills = getattr(self, "refine_pills", None)
        if not pills or not pills["more"].winfo_exists():
            return
        buttons = self._refine_buttons()
        for key, (title, opened) in buttons.items():
            pill = pills[key]
            if pill.button.cget("text") != title:
                pill.button.configure(text=title)
            pill.set_tone("fold-button-open" if opened else "fold-button")
        shown = tuple(key for key, *_ in self.REFINE_BUTTONS if key in buttons)
        if shown != self.refine_shown:
            self.refine_shown = shown
            for pill in pills.values():
                pill.pack_forget()
            for key in shown:
                pills[key].pack(side="left", padx=(0, self.px(self.REFINE_GAP)), pady=(0, self.px(4)))
            # Another set of buttons may need the room of the tolerance, once they are laid out.
            self.window.after_idle(self._fit_refine_actions)

    _refine_summary = PriceFirstView._refine_summary

    def _reveal_filters(self):
        if not self.refine.shown:
            self.refine.show(True)
        if not self.more_shown:
            self._show_more_filters(True)

    def _corruption_shown(self):
        """"Auch verderbte" stands in the further filters: while they are folded, the search line names it."""
        return super()._corruption_shown() and bool(getattr(self, "more_shown", False))

    def _search_note(self):
        if not self.smart or not self.smart.scaled:
            return ""
        return self.text("Verteidigung bei 20 % Qualität, wie GGG sie vergleicht",
                         "Defences at 20% quality, as GGG compares them")

    def _offers_fold_caption(self):
        count = len(self.offers)
        return self.text(f"{count} Angebote" if count != 1 else "1 Angebot",
                         f"{count} listings" if count != 1 else "1 listing") if count else self.text("Angebote", "Listings")

    def _offers_fold_summary(self):
        summary = self._summary()
        if summary is None:
            return ""
        # "günstigstes 1,5 [Divine]": the currency as its picture behind the number (Fabi, 20.12.2026).
        cheapest, unit = self._shown(summary.amount, summary.currency)
        art = build_icon(self.window, market_unit_art(unit), self.px(18))
        return self.text(f"günstigstes {cheapest} ", f"cheapest {cheapest} "), art

    def _reveal_mods(self):
        if not self.refine.shown:
            self.refine.show(True)

    # ---- the chips

    def _chip_kind(self, controls):
        if controls.side in self.COMPUTED:
            return "total"
        group = controls.modifier.id.partition(".")[0]
        if self.listing.unique and group == "explicit":
            return "unique"
        if group in ("desecrated", "fractured", "crafted", "rune"):
            return group
        if controls.tier == "corrupted":
            return "corrupted"
        return controls.side if controls.side in CHIP_COLORS else "other"

    def _chip_name(self, controls, *, value=True):
        """"Σ Ausweichwert 833" for a total, the short line for a modifier."""
        row = controls.modifier
        if controls.side in self.COMPUTED and row.id in TOTAL_NAMES:
            name = TOTAL_NAMES[row.id][self.language != "de"]
            number = NUMBER_TEXT.search(row.text.rpartition(": ")[2] if ": " in row.text else row.text)
            shown = f"Σ {name}"
            return f"{shown} {number[0].replace('.', ',') if self.language != 'en' else number[0]}" \
                if value and number else shown
        label = short_label(self._row_text(row))
        if value and (roll := self.rolls.get(row.id)) is not None:
            # A unique's roll beside its best: "Ausweichwert 125/125".
            return f"{label} {self._number(roll.value)}/{self._number(roll.high)}"
        return f"Σ {label}" if controls.total else label

    def _chip_bounds(self, controls):
        lower, upper = controls.minimum.get().strip(), controls.maximum.get().strip()
        if lower and not upper:
            return f"≥ {lower}"
        if upper and not lower:
            return f"≤ {upper}"
        if lower and lower == upper:
            return f"= {lower}"
        return f"{lower}–{upper}" if lower else ""

    def _filters_refreshed(self):
        super()._filters_refreshed()
        chips = getattr(self, "chip_row", None)
        if chips is None or not chips.winfo_exists():
            return
        covered = {ident for controls in self.filter_rows if controls.checked.get() for ident in controls.covers}
        shown = []
        by_base = self._sells_by_base()
        bases = self._base_chips()
        if by_base:
            # A normal item, magic jewellery, a jewel or a flask: base and item level come first, they are most of its
            # price.
            shown.extend(bases)
        hint = getattr(self, "chip_hint", None)
        if hint is not None and hint.winfo_exists():
            hint.configure(text=self._chip_hint_text(by_base))
        own_base = self._own_base_chosen()
        # Totals first, then the item's lines in their order; a click never moves a chip.
        for controls in sorted(self.filter_rows, key=lambda controls: controls.side not in self.COMPUTED):
            checked = controls.checked.get()
            # An unchecked total and the lines a checked total counts would say the same twice. The base's own
            # implicit comes with the base.
            # A rolling unique's fixed lines are on every copy of it.
            if not checked and (controls.side in self.COMPUTED or controls.added
                                or controls.modifier.id in covered
                                or own_base and self._chip_kind(controls) == "implicit"
                                or self.rolls and controls.modifier.id not in self.rolls):
                continue
            locked = None if controls.roll is None else controls.saved_bounds is not None
            shown.append((self._chip_name(controls), self._chip_bounds(controls),
                          CHIP_COLORS[self._chip_kind(controls)], checked, locked,
                          lambda controls=controls: self._flip(controls),
                          lambda controls=controls: self._toggle_lock(controls)))
        if not by_base:
            # Magic and rare armour and weapons: the values lead, the bases they are compared across follow.
            shown.extend(bases)
        shown.append((self.text("+ Mod", "+ Mod"), "", None, True, None, self._reveal_mods, None))
        chips.show(shown)
        for fold in self.folds:
            fold.refresh()

    def _chip_hint_text(self, by_base):
        if self.rolls:
            return self.text("Ein Unique zählt nach seinen Würfen: Wurf/Bestwert, gesucht ab dem eigenen Wurf minus "
                             "Toleranz der Spanne, ein Höchstwurf genau mit seinem Wert. Feste Zeilen hat jedes "
                             "Exemplar, sie bleiben aus.",
                             "A unique counts by its rolls: roll/best, searched from the own roll less the tolerance "
                             "of the range, a top roll at exactly its value. Every copy has the fixed lines; they stay "
                             "out.")
        if by_base:
            return self.text("Normale und magische Items handelt man nach Basis und Gegenstandsstufe. Ein Klick "
                             "nimmt einen Wert in die Suche oder heraus.",
                             "Normal and magic items trade by base and item level. A click takes a value in or out "
                             "of the search.")
        if self._archetype_chosen():
            return self.text("Verglichen wird mit allen Basen derselben Art, bei guten Werten zählt die Basis kaum. Σ "
                             "zählt alle Zeilen des Items, die den Wert geben, das Schloss sucht genau deinen Wert.",
                             "Compared with every base of the same kind: with good values the base hardly matters. "
                             "Σ counts every line of the item that gives the value, the padlock searches your exact "
                             "value.")
        return self.text("Σ zählt alle Zeilen des Items, die den Wert geben. Ein Klick nimmt einen Wert in die Suche "
                         "oder heraus, das Schloss sucht genau deinen Wert.",
                         "Σ counts every line of the item that gives the value. A click takes a value in or out of "
                         "the search, the padlock searches your exact value.")

    # ---- the base: every base of the archetype or the own one

    def _sells_by_base(self):
        """Normal items, magic jewellery, jewels and flasks sell by their base and item level (Fabi, 17.12.2026):
        their own base leads the search (market_trade_bases puts it first) and a search across the whole class is
        never "reliable". Magic armour and weapons start on their archetype instead (Fabi, 20.12.2026)."""
        values = getattr(self, "base_values", ())
        return (self.listing.rarity in BASE_RARITIES and not self.listing.unique and len(values) > 1
                and bool(values[0][0]) and not values[0][0].startswith(ATTRIBUTE_BASES))

    def _whole_class(self):
        """True while a normal or magic item is compared with every base of its class, or of one attribute type."""
        if not self._sells_by_base():
            return False
        key = self._base_value()
        return not key or key.startswith(ATTRIBUTE_BASES)

    def _base_pair(self):
        """(choice, choice) the base chips flip between, the search's first; None without (market_base_pair)."""
        return market_base_pair(self.listing, self.language) if getattr(self, "base_values", ()) else None

    def _own_base_chosen(self):
        return self._base_value() == market_own_base(self.listing) if self._base_pair() else False

    def _archetype_chosen(self):
        """True while the search spans every base of the archetype, as it starts for magic and rare armour and
        weapons."""
        return bool(self._base_pair()) and market_archetype_first(self.listing) and \
            self._base_value() == market_archetype(self.listing)

    def _base_chips(self):
        """Every base of the archetype ("Alle Handschuhe (Intelligenz)", "Alle Kampfstäbe") and the own base ("Basis
        Vaal-Handschuhe") as two chips, the chosen one blue: a click on the other searches its bases, on the chosen
        one the other's. A normal or magic item adds its item level."""
        pair = self._base_pair()
        if not pair:
            return []
        chosen, own = self._base_value(), market_own_base(self.listing)
        chips = [(self.text(f"Basis {label}", f"Base {label}") if key == own else label, "", CHIP_COLORS["base"],
                  chosen == key, None, lambda key=key: self._pick_base(key), None) for key, label in pair]
        checked, lower, _ = self.level_filters["item_level"]
        if self.listing.item_level and self.listing.rarity in BASE_RARITIES:
            level = lower.get().strip()
            chips.append((self.text("Gegenstandsstufe", "Item level"), f"≥ {level}" if level else "",
                          CHIP_COLORS["base"], checked.get(), None, self._flip_item_level, None))
        return chips

    def _pick_base(self, key):
        """Search the bases of a base chip; a click on the chosen one searches the other of the pair."""
        pair = self._base_pair()
        if not pair:
            return
        if self._base_value() == key:
            key = next(other for other, _ in pair if other != key)
        self.base_choice.set(dict(pair)[key])

    def _flip_item_level(self):
        checked = self.level_filters["item_level"][0]
        checked.set(not checked.get())
        self._query_changed()

    # ---- the verdict

    def _publish_offers(self, page, levels=({}, {}), status="securable"):
        # The listings of this search: a notice below the verdict may speak of them.
        self.answered = self.generation
        return super()._publish_offers(page, levels, status)

    # ---- a unique's rolls

    def _name_only(self):
        """True while a unique whose lines roll is searched without any of its rolls."""
        return bool(self.rolls) and not any(controls.checked.get() for controls in self.filter_rows
                                            if controls.modifier.id in self.rolls)

    def _roll_sentence(self):
        """The strong rolls by name: a unique's price follows them."""
        strong = [(controls, self.rolls[controls.modifier.id]) for controls in self.filter_rows
                  if controls.modifier.id in self.rolls and self.rolls[controls.modifier.id].quality >= STRONG_ROLL]
        if not strong:
            return ""
        parts = []
        for controls, roll in strong:
            name = self._chip_name(controls, value=False)
            best = self.text(" (perfekt)", " (perfect)") if roll.perfect else ""
            parts.append(f"{name} {self._number(roll.value)}/{self._number(roll.high)}{best}")
        listed = ", ".join(parts)
        return self.text(f"Der Preis richtet sich nach den Würfen: {listed}.",
                         f"The price follows the rolls: {listed}.")

    def _offers_changed(self):
        if getattr(self, "verdict_text", None) is None or not self.verdict_text.winfo_exists():
            return
        rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        found = said = assess([(offer.amount, offer.currency) for offer, _, _ in self.offers], rates)
        if found is not None and (self._whole_class() or self._name_only()):
            # Among every base of its class, a normal or magic item's price says little; a rolling unique by its
            # name alone neither: never more than unsure.
            found = replace(found, level="unsure")
        if found is not None and found.level == "sure" and self._missing_drivers():
            # A price driver a night run found, or rarity (rule 10), is out of the search: the listings miss it
            # (Fabi, 19.12.2026).
            found = replace(found, level="fair")
        self.assessment = found
        self._log_check(found)
        self.verdict_caption.configure(text=self.text("MIT DEM MOD ETWA", "WITH THE MODIFIER ABOUT") if self.trial
                                       else self.text("SO GEÄNDERT ETWA", "AS CHANGED, ABOUT") if self.whatif
                                       else self.text("VERKAUFEN FÜR", "SELL FOR"))
        if found is None:
            self._show_price(None, icon=self.PRICE_ICON)
            if self.market_quote is None:
                # The status stands once, in the verdict's sentence below; before a search the start button says it.
                self.price_note.configure(text="")
            self.verdict_text.configure(text="" if self.offers or self._awaits_search() else self.message.cget("text"))
            self.badge.show("", "")
        else:
            self._show_price(found.summary, icon=self.PRICE_ICON)
            # Whole numbers a player can list for, not the listings' range (Fabi's variant C, 20.12.2026).
            self._show_sale(found, rates)
            # The currency is the picture beside the price; the note only says what differs from the default search.
            self.price_note.configure(text=self._corruption_note())
            # The sentences tell the listings as they are; only the badge says how far they compare.
            ranged = price_style(self.app) == "range"
            self.verdict_text.configure(text=" ".join(filter(None, (verdict_sentences(said, self.language, rates,
                                                                                      ranged=ranged),
                                                                     self._roll_sentence()))))
            label, color = self.CONFIDENCE[found.level]
            self.badge.show(self.text(*label), color)
        self._draw_reasons(found is not None)
        self._draw_notice()
        self._draw_craft()
        self._draw_recipes()
        self._draw_tablet(found, rates)
        for fold in self.folds:
            fold.refresh()
        self._open_refine_if_unsure(found)
        if self.offers:
            self._watch_height()

    def _open_refine_if_unsure(self, found):
        """A price that is not sure opens "Mods & Filter" once per search, so the player sees what it compared and
        can change it (Fabi, 21.12.2026); not while another part is open, a free affix or a what-if is tried."""
        if (not getattr(self, "fold_pills", None) or self.trial is not None
                or getattr(self, "whatif", None) is not None
                or self.answered != self.generation or self.request_job is not None
                or getattr(self, "refine_opened", None) == self.generation):
            return
        if found is not None and found.level == "sure":
            return
        self.refine_opened = self.generation
        if any(getattr(self, name).shown for name, _ in self.FOLD_BUTTONS):
            return
        self._fold_pressed(2)
        self.refine_auto = True

    def _log_check(self, found):
        """Keep the Verdict of the player's own search on this computer (poe2_price_log), once per item, search and
        answer; not a free affix being tried, not a what-if, not the Well helper's offers."""
        folder = getattr(getattr(self.app, "market", None), "directory", None)
        if (found is None or self.trial is not None or self.whatif is not None or self.VIEW != "verdict"
                or not isinstance(folder, Path) or not self.raw):
            return
        filters = tuple((controls.modifier.id, controls.minimum.get().strip(), controls.maximum.get().strip())
                        for controls in self.filter_rows if controls.checked.get())
        said = (self.raw, filters, found.level, round(found.low, 3), round(found.high, 3), found.count)
        if said == getattr(self, "_logged", None):
            return
        self._logged = said
        entry = price_log.check_entry(self.raw, league=trade_league_name(self.league.get()),
                                      category=getattr(self.listing, "category", ""),
                                      rarity=getattr(self.listing, "rarity", ""), filters=filters, assessment=found)
        # <data>/website/market is the market's folder; the log sits in <data>.
        Thread(target=price_log.record, args=(folder.parent.parent, entry), daemon=True).start()

    def _opening_height(self, height):
        """At least the height of the last Verdict window that showed listings (Fabi, 19.12.2026: the window
        flickered: it opened at its height before the search and grew in four or five steps once listings, reasons
        and the craft card stood, moving up each time as it stays centred). The next check opens at its finished
        size, also after a restart (the settings keep it); a shorter item leaves room below."""
        known = self._known_heights().get(self.VIEW)
        return max(height, known) if isinstance(known, int) else height

    def _known_heights(self):
        prefs = getattr(self.app, "prefs", None)
        stored = prefs.get("item_check_heights") if isinstance(prefs, dict) else None
        return stored if isinstance(stored, dict) else {}

    def _on_destroy(self, event):
        save = getattr(self.app, "save_preferences", None)
        if event.widget is self.window and self.offers and callable(save):
            # Read while the check stood: by now its body is gone.
            heights, height = self._known_heights(), getattr(self, "finished_height", None)
            if height is not None and height > 1 and heights.get(self.VIEW) != height:
                save(item_check_heights={**heights, self.VIEW: height})
        if event.widget is self.window and getattr(self, "height_job", None) is not None:
            # Else Tk runs it after the window is gone: "invalid command name" (second review, 19.12.2026).
            try:
                self.window.after_cancel(self.height_job)
            except tk.TclError:
                pass
            self.height_job = None
        super()._on_destroy(event)

    def _watch_height(self):
        """From the first listings on, keep the height this check needs (_natural_height) as its body or the window
        changes: a fold opened, the craft card drawn, the window resized."""
        if not getattr(self, "height_watched", False):
            self.height_watched = True
            for widget in (self.body, self.canvas):
                widget.bind("<Configure>", lambda _: self._remember_height(), add="+")
        if getattr(self, "height_job", None) is None:
            self.height_job = self.window.after_idle(self._remember_height)

    def _remember_height(self):
        """The tallest check this window showed: items switched in it vary, and the next window opens at the
        tallest, so it does not grow again (measured 19.12.2026: kept the last, smaller item, it grew twice on
        reopening). A later window keeps its own, so the height also shrinks again."""
        self.height_job = None
        if self.offers and self.window.winfo_exists() and (height := self._natural_height()) is not None:
            # The parts behind the three buttons are left out: a check opens with them closed, and with an open one
            # kept every later check opened as tall, with empty room below (Fabi, 21.12.2026).
            height -= self._open_parts()
            self.finished_height = max(height, getattr(self, "finished_height", None) or 0)

    def _open_parts(self):
        """The height of the parts open behind the buttons ("Mods & Filter" also when the view opened it itself,
        _open_refine_if_unsure), else 0."""
        return sum(fold.body.winfo_reqheight() + self.px(fold.OPEN_GAP)
                   for fold in getattr(self, "folds", ()) if fold.headless and fold.shown and fold.body is not None)

    def _natural_height(self):
        """The window height that shows this check whole, without scrolling and without room below it: the window's
        own height corrected by what its scrolled body lacks or leaves empty. A maximised or hand-sized window, or a
        tall check before, so leaves no larger height behind (review, 19.12.2026). None once the body is gone."""
        try:
            return self.window.winfo_height() + self.body.winfo_reqheight() - self.canvas.winfo_height()
        except tk.TclError:
            return None

    def _craft_rates(self, league):
        """The exchange rates of the listings or the league, with the Abyss bones' prices from Buildschmiede's market
        data in the same unit; None while unknown. The market loads in the background, a first card may lack bones."""
        rates = dict(self.offer_rates or self._exchange_rates(league) or {})
        market = getattr(self.app, "market", None)
        if market is None or not league or not rates.get("Divine Orb"):
            return rates or None
        try:
            state = market.get("Abyss", online=getattr(self.app, "website_enabled", True), league=league)
            abyss = market_exchange_rates(state.snapshot, league)
        except (ValueError, AttributeError):
            abyss = {}
        if abyss.get("Divine Orb"):
            for name, value in abyss.items():
                if isinstance(name, str) and name.endswith(BONE_PARTS):
                    rates.setdefault(name, value / abyss["Divine Orb"] * rates["Divine Orb"])
        return rates

    def _missing_drivers(self):
        checked = {controls.modifier.id for controls in self.filter_rows if controls.checked.get()}
        found = missing_drivers(self.listing, self.smart, checked, self.language) if self.smart else ()
        sockets = socket_reason(self.listing, self._sockets_checked(), self.language)
        found += (sockets,) if sockets is not None and sockets.kind == "missing" else ()
        # Rarity out of the search: the price misses what drives it, never "sure" (rule 10, Fabi 19.12.2026).
        rarity = rarity_reason(self.listing, checked, self.language)
        found += (rarity,) if rarity is not None and rarity.kind == "missing" else ()
        # A combination a night run found raising the price, partly out of the search (round 3, 19.12.2026).
        kombi = kombi_reason(self.listing, checked, self.language) if self.smart else None
        # Flat modifiers another warning names already stay out of it.
        named = {ident for reason in found for ident in reason.idents}
        found += (kombi,) if kombi is not None and kombi.kind == "missing" and not set(kombi.idents) <= named else ()
        named.update(ident for reason in found for ident in reason.idents)
        left = self._left_out_reason(named)
        wide = self._wide_tolerance_reason()
        return found + tuple(reason for reason in (left, wide) if reason is not None)

    # From this tolerance on, the listings' values differ too far for a sure price (Fabi, 21.12.2026).
    SURE_TOLERANCE = 10

    def _left_out_reason(self, named=()):
        """A line the Verdict searches on its own is out of the search (the player, or "Ohne … suchen"): the
        listings need not have it, so the price is at best fair (Fabi, 21.12.2026: in doubt "Mittel"). Not while a
        free affix or a what-if is tried: their rows follow the changed item."""
        if self.trial is not None or getattr(self, "whatif", None) is not None:
            return None
        covered = {ident for controls in self.filter_rows if controls.checked.get() for ident in controls.covers}
        left = [controls for controls in self.filter_rows
                if controls.modifier.id in getattr(self, "default_lines", ()) and not controls.checked.get()
                and controls.modifier.id not in covered and controls.modifier.id not in named]
        if not left:
            return None
        names = ", ".join(f"„{self._chip_name(controls, value=False)}“" if self.language != "en"
                          else f"“{self._chip_name(controls, value=False)}”" for controls in left)
        one = len(left) == 1
        return Reason("missing", self.text(
            f"Ohne {names} gesucht: Die Angebote haben {'diesen Mod' if one else 'diese Mods'} nicht unbedingt, "
            "dein Item ist eher mehr wert.",
            f"Searched without {names}: the listings need not have {'it' if one else 'them'}, your item is likely "
            "worth more."), tuple(controls.modifier.id for controls in left))

    def _wide_tolerance_reason(self):
        """A checked value searched wider than SURE_TOLERANCE: the listings' rolls differ, the price is at best
        fair."""
        spans = [span for controls in self.filter_rows
                 if controls.checked.get() and (span := self._span_of(controls)) is not None]
        widest = max(spans, default=0)
        if widest <= self.SURE_TOLERANCE:
            return None
        shown = f"{widest:g}" if self.language == "en" else f"{widest:g}".replace(".", ",")
        return Reason("missing", self.text(f"Toleranz ±{shown} %: Die Werte der Angebote weichen stärker ab.",
                                           f"Tolerance ±{shown}%: the listings' values differ more."))

    def _sockets_checked(self):
        sockets = getattr(self, "trait_filters", {}).get("sockets")
        return bool(sockets and sockets[0].get())

    def _draw_reasons(self, shown):
        """The reasons for the search below the verdict, one line each, once listings stand; none for a trial or an
        item no learned rule touches."""
        label = getattr(self, "reason_text", None)
        if label is None or not label.winfo_exists():
            return
        reasons = price_reasons(self.listing, self.smart, self.language) if shown and self.trial is None else ()
        # Only what still holds: a reason for a value the player took out of the search goes, a warning takes its
        # place.
        checked = {controls.modifier.id for controls in self.filter_rows if controls.checked.get()}
        reasons = [reason for reason in reasons if set(reason.idents) <= checked]
        # The span stands only while the row keeps it: set to another tolerance, the sentence would name the wrong
        # one (review, 19.12.2026).
        # Compared as numbers: "5,0" typed again is still 5 (second review, 19.12.2026).
        own = {controls.modifier.id: self._span_of(controls) for controls in self.filter_rows}
        # And only while it is narrower than the window's: "statt der üblichen Toleranz" (20.12.2026).
        reasons = [reason for reason in reasons if reason.kind != "span"
                   or all((learned := self._learned_span(ident)) is not None and own.get(ident) == float(learned)
                          for ident in reason.idents)]
        if shown and self.trial is None:
            sockets = socket_reason(self.listing, self._sockets_checked(), self.language)
            reasons += [sockets] if sockets is not None and sockets.kind == "sockets" else []
            kombi = kombi_reason(self.listing, checked, self.language) if self.smart else None
            reasons += [kombi] if kombi is not None and kombi.kind == "kombi" else []
            rarity = rarity_reason(self.listing, checked, self.language)
            reasons += [rarity] if rarity is not None and rarity.kind == "rarity" else []
        if shown:
            # The warnings also stand while a free affix is tried: they hold for its search, and they are why the
            # badge says at best "fair" (review, 19.12.2026).
            reasons += list(self._missing_drivers())
        label.configure(text="\n".join(f"· {reason.text}" for reason in reasons))
        if reasons and not label.winfo_manager():
            label.pack(fill="x", pady=(self.px(6), 0), after=self.verdict_text)
        elif not reasons and label.winfo_manager():
            label.pack_forget()

    def _draw_notice(self):
        """Too few listings: why the range is unsure, and the ways to compare more, each one click."""
        notice = self.notice
        for child in notice.winfo_children():
            child.destroy()
        found = self.assessment
        answered = self.answered == self.generation and self.request_job is None
        if not answered or (found is not None and found.level != "unsure"):
            notice.pack_forget()
            return
        # What a night run found raising the price (a combination of flat attack modifiers) is never the weakest
        # filter: left out, it would only bring the warning that the price is likely too low (review, 19.12.2026).
        backed = set(self.smart.combined) if self.smart else set()
        rows = [(controls.modifier.id, controls.checked.get(), controls.saved_bounds is not None,
                 max(filter_score(self.listing, controls.modifier.id), TOTAL_SCORES["dps"])
                 if controls.modifier.id in backed else self._drop_score(controls))
                for controls in self.filter_rows]
        whole, by_name = self._whole_class(), self._name_only()
        if found is not None and found.level != "unsure":
            choices = []
        elif whole:
            choices = [Loosen("base", value=self.base_values[0][1])]
        elif by_name:
            choices = [Loosen("rolls")]
        else:
            # The narrowest span a checked free row is searched with: a learned ±3 % is still narrow when the
            # window's own field says 20 (second review, 19.12.2026).
            narrowest = min((span for controls in self.filter_rows
                             if controls.checked.get() and (span := self._span_of(controls)) is not None), default=None)
            choices = list(loosen_choices(rows, self.tolerance.get() if narrowest is None else f"{narrowest:g}"))
            if found is None and every_line(self.listing.category):
                # A jewel searches every line (Fabi, 21.12.2026): without any listing, leaving out its weakest line
                # comes first.
                choices.sort(key=lambda choice: choice.kind != "drop")
            if self._own_base_chosen() and market_archetype_first(self.listing):
                # Searched by its own base, an item that starts on its archetype finds its way back first (Fabi,
                # 20.12.2026): every base of the same kind.
                wide = next(label for key, label in self._base_pair() if key != market_own_base(self.listing))
                choices.insert(0, Loosen("archetype", value=wide))
        if not choices:
            notice.pack_forget()
            return
        px, warn = self.px, STATUS_TONES["change"]
        ground = self.verdict_ground
        card = RoundCard(notice, self.looks, fill=mix_color(ground, warn, .1), edge=mix_color(ground, warn, .4),
                         ground=ground, padx=12, pady=10)
        card.pack(fill="x")
        body = card.body
        if whole:
            title = self.text("Basis wählen", "Choose the base")
            scope = self.base_choice.get()
            hint = self.text(f"Verglichen wurde mit „{scope}“. Normale und magische Items handelt man nach ihrer "
                             "Basis:", f"Compared with “{scope}”. Normal and magic items trade by their base:")
        elif by_name:
            title = self.text("Nur nach dem Namen verglichen", "Compared by name only")
            hint = self.text("Bei diesem Unique richtet sich der Preis nach den Würfen:",
                             "This unique's price follows its rolls:")
        elif found is None and choices[0].kind == "drop" and every_line(self.listing.category):
            by_id = {controls.modifier.id: controls for controls in self.filter_rows}
            weakest = self._chip_name(by_id[choices[0].idents[0]], value=False).removeprefix("Σ ")
            title = self.text("Keine Angebote mit allen Mods", "No listings with every modifier")
            hint = self.text(f"Am wenigsten zählt „{weakest}“. Ohne diesen Mod findet die Suche eher Angebote. Jeder "
                             "Knopf sucht einmal bei GGG:", f"“{weakest}” counts least. Without it the search finds "
                             "listings more likely. Each button searches GGG once:")
        else:
            title = (self.text("Keine Angebote zum Vergleich", "No listings to compare") if found is None else
                     self.text("Spanne unsicher", "Range uncertain"))
            # Offered, never done by itself: each way is one more search at GGG (Fabi, 18.12.2026).
            hint = self.text("Lockere die Suche, dann vergleicht der Preis mehr Angebote. Jeder Knopf sucht einmal "
                             "bei GGG:", "Loosen the search to compare more listings. Each button searches GGG once:")
        self._label(body, title, color=warn, points=self.BODY, bold=True).pack(fill="x")
        hint = self._label(body, hint, color=self.colors.muted, points=self.SMALL)
        hint.pack(fill="x", pady=(px(2), px(6)))
        self._wrap(hint)
        row = FlowRow(body, bg=body.cget("bg"), gap=px(6))
        row.pack(fill="x")
        by_id = {controls.modifier.id: controls for controls in self.filter_rows}
        for choice in choices:
            names = [self._chip_name(by_id[ident], value=False).removeprefix("Σ ")
                     for ident in choice.idents if ident in by_id]
            name = names[0] if len(names) == 1 else ""
            text = {"unlock": self.text(f"{name} mit Toleranz", f"{name} with tolerance") if name else
                    self.text("Feste Werte mit Toleranz", "Fixed values with tolerance"),
                    "tolerance": self.text(f"Toleranz {choice.value} %", f"Tolerance {choice.value}%"),
                    "drop": self.text(f"Ohne {name} suchen", f"Search without {name}"),
                    "base": self.text(f"Nur {choice.value} suchen", f"Search {choice.value} only"),
                    "archetype": self.text(f"{choice.value} suchen",
                                           f"Search {choice.value[:1].lower()}{choice.value[1:]}"),
                    "rolls": self.text("Nach Würfen suchen", "Search by rolls")}[choice.kind]
            Pill(row, text, lambda choice=choice: self._loosen(choice), looks=self.looks, tone="plain", size=self.SMALL,
                 padx=8, pady=2, ground=body.cget("bg"))
        row.reflow()
        notice.pack(fill="x", pady=(self.px(10), 0), before=self.disclaimer)

    def _drop_score(self, controls):
        """How much a row is worth keeping when the search loosens; among lines worth the same the lower tier goes
        first (a tenth of a point at most, below any difference of interest)."""
        score = filter_score(self.listing, controls.modifier.id)
        if controls.side in self.COMPUTED:
            return score
        tier = self.affix_details.get(controls.modifier.id, ("other", None))[1]
        return score + tier_quality(tier) / 10

    def _loosen(self, choice):
        chosen = [controls for controls in self.filter_rows if controls.modifier.id in choice.idents]
        if choice.kind == "tolerance":
            self.tolerance.set(choice.value)
            # A row with its own narrower tolerance (a span a night run learned) widens along, or the button would
            # leave the search as it was.
            for controls in self.filter_rows:
                own = controls.tolerance.get().strip()
                # A fixed or hand-set row stays as it is (second review, 19.12.2026).
                if (controls.checked.get() and own and self._valid_tolerance(own)
                        and controls.saved_bounds is None and not controls.manual_bounds
                        and float(own.replace(",", ".")) < float(choice.value)):
                    controls.tolerance.set(choice.value)
        elif choice.kind in ("base", "archetype"):
            self.base_choice.set(choice.value)
        elif choice.kind == "rolls":
            for controls in self.filter_rows:
                if controls.modifier.id in self.smart.checked and not controls.checked.get():
                    controls.checked.set(True)
                    self._set_bounds(controls)
            self._query_changed()
        for controls in chosen:
            if choice.kind == "unlock" and controls.saved_bounds is not None:
                self._toggle_lock(controls)
            elif choice.kind == "drop":
                # Left out, a total does not bring back the lines it stood in for.
                controls.replaced = ()
                controls.checked.set(False)
                self._query_changed()
        self._search_offers(reason=f"Lockern ({choice.kind})")

    # ---- a free affix

    def _draw_craft(self):
        holder = getattr(self, "craft_holder", None)
        if holder is None or not holder.winfo_exists():
            return
        trial = self.trial
        upgrade = trial.upgrade if trial else (self.upgrades[0] if self.upgrades else None)
        if upgrade is None:
            for child in holder.winfo_children():
                child.destroy()
            self.craft_drawn = None
            return
        px, colors = self.px, self.colors
        color = CHIP_COLORS[upgrade.side]
        side = self.text("Präfix" if upgrade.side == "Prefix" else "Suffix", upgrade.side)
        line = upgrade.german if self.language == "de" else upgrade.line
        mod = f"T{upgrade.tier} „{line}“" if self.language != "en" else f"T{upgrade.tier} “{line}”"
        if trial is None:
            free = upgrade.free
            caption = self.text(f"{free} {side.upper()} FREI" if free == 1 else f"{free} {side.upper()}E FREI",
                                f"{free} OPEN {side.upper()}" + ("" if free == 1 else "ES"))
            gain = self._gain_text(upgrade)
            text = self.text(f"Ein passender Mod in der Stufe deiner übrigen Mods: {mod} ({upgrade.values}){gain}.",
                             f"A fitting modifier at the tier of your other modifiers: {mod} ({upgrade.values})"
                             f"{gain}.")
            # What a night run saw such a modifier add on the class (rule 9), never a guess.
            if getattr(upgrade, "evidence", None) is not None:
                text += " " + upgrade.evidence.text(self.language)
                # And how likely the crafting bench's weights make it with an Exalted Orb, and an Abyss bone the Well
                # of Souls offer one (Fabi, 19.12.2026): each its own paragraph, one way of crafting each.
                rates = self._craft_rates(trade_league_name(self.league.get()))
                # Both weigh the crafting bench's pools (~20 ms together) and change with the item and the rates,
                # not with the listings: worked out once, not on every answer (Phase 2, 19.12.2026).
                key = (upgrade.raw, upgrade.line, self.language, repr(sorted((rates or {}).items())))
                cached = getattr(self, "craft_cache", None)
                if cached is None or cached[0] != key:
                    cached = self.craft_cache = (key, (slam_text(self.listing, upgrade, self.language, rates),
                                                       desecrate_text(self.listing, upgrade, self.language, rates)))
                text = "\n".join(filter(None, (text, *cached[1])))
            button = (self.text("Passenden Mod einsetzen und nachsehen", "Insert a fitting modifier and check"),
                      self._try_upgrade, "plain")
        else:
            caption = self.text(f"PROBE MIT {side.upper()}", f"TRIAL WITH {side.upper()}")
            text = self._trial_text(trial)
            button = (self.text("Zurück zum Original", "Back to the original"), self._back_to_original, "plain")
        # Every answer redraws the Verdict; the card only when it says something else (Phase 2, 19.12.2026: its
        # frame and images cost ~12 ms each time).
        drawn = (caption, text, button[0], color)
        if drawn == getattr(self, "craft_drawn", None) and holder.winfo_children():
            return
        for child in holder.winfo_children():
            child.destroy()
        self.craft_drawn = drawn
        card = RoundCard(holder, self.looks, fill=mix_color(self.panel, color, .07),
                         edge=mix_color(self.panel, color, .32), ground=self.panel, padx=14, pady=11)
        card.pack(fill="x", pady=(px(12), 0))
        body = card.body
        ground = body.cget("bg")
        self._label(body, caption, color=color, points=self.SMALL, bold=True).pack(fill="x")
        paragraphs = text.split("\n")
        for index, paragraph in enumerate(paragraphs):
            # In the term look of the verdict's sentence: a price such as "1,5–2 Divine" as its number with the
            # currency's picture instead of its name (Fabi, 20.12.2026).
            label = prose_label(body, self.app, self.language, text=paragraph, bg=ground, fg=colors.text,
                                font=(self.family, self.BODY))
            label.pack(fill="x", pady=(px(3) if index == 0 else px(6), px(8) if index == len(paragraphs) - 1 else 0))
            self._wrap(label)
        Pill(body, button[0], button[1], looks=self.looks, tone=button[2], size=self.SMALL, padx=10, pady=3,
             ground=ground).pack(anchor="w")

    def _gain_text(self, upgrade):
        parts = []
        for key, before, after in upgrade.changes:
            name = TOTAL_NAMES[key][self.language != "de"]
            parts.append(self.text(f"etwa {self._number(after)} {name} statt {self._number(before)}",
                                   f"about {self._number(after)} {name} instead of {self._number(before)}"))
        return f", {', '.join(parts)}" if parts else ""

    def _trial_text(self, trial):
        line = trial.upgrade.german if self.language == "de" else trial.upgrade.line
        now, before = self.assessment, trial.original.assessment
        if now is None:
            return self.text(f"Das Item mit „{line}“, so wie es mit dem Mod aussähe.",
                             f"The item with “{line}”, as it would be with the modifier.")
        side = self.text("Ein Präfix" if trial.upgrade.side == "Prefix" else "Ein Suffix",
                         f"An {trial.upgrade.side.lower()}")
        worth = self._range_text(now)
        if before is None:
            return self.text(f"{side} ist frei: Mit „{line}“ könnte das Item etwa {worth} wert sein.",
                             f"{side} is open: with “{line}” the item could be worth about {worth}.")
        return self.text(f"{side} ist frei: Mit „{line}“ könnte das Item etwa {worth} wert sein, statt "
                         f"{self._range_text(before)} heute.",
                         f"{side} is open: with “{line}” the item could be worth about {worth}, instead of "
                         f"{self._range_text(before)} now.")

    def _range_text(self, found):
        """"10–11 Erhabene" or "10 Erhabene bis 2 Chaos": what the item lists for, as the verdict above shows it
        (_show_sale)."""
        rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
        quick, patient = sale_prices(found.low, found.high, found.summary.currency, rates)
        if patient is None:
            return listed_text(quick, self.language)
        if patient[1] == quick[1]:
            return f"{quick[0]}–{listed_text(patient, self.language)}"
        return self.text(f"{listed_text(quick, self.language)} bis {listed_text(patient, self.language)}",
                         f"{listed_text(quick, self.language)} to {listed_text(patient, self.language)}")

    def _try_upgrade(self):
        if not self.upgrades or self.request_job is not None:
            return
        upgrade = self.upgrades[0]
        gear = self._copied_gear(upgrade.raw)
        listing = trade_item(gear) if gear else None
        if listing is None:
            return
        original = SimpleNamespace(raw=self.raw, gear=self.gear, listing=self.listing, card=self.card,
                                   offers=list(self.offers), rates=self.offer_rates, assessment=self.assessment,
                                   selection=self.selected_modifiers(), tolerance=self.tolerance.get(),
                                   upgrades=self.upgrades, spans=self._row_spans())
        self.trial = SimpleNamespace(upgrade=upgrade, original=original)
        self._swap_item(upgrade.raw, gear, listing, original.selection, original.tolerance, original.spans)
        self._search_offers(reason="Probe: freies Affix")

    def _back_to_original(self):
        """The item as it is, with the listings it had: no second request."""
        if self.trial is None:
            return
        original, self.trial = self.trial.original, None
        self.upgrades = original.upgrades
        self._swap_item(original.raw, original.gear, original.listing, original.selection, original.tolerance,
                        original.spans)
        self.offer_rates = original.rates
        for offer, gear, card in original.offers:
            self.seen_offers.add(offer.id)
            self.offers.append((offer, gear, card))
            self._draw_offer(offer, gear, card, "securable")
        if original.offers:
            self.searched = True
            self.answered = self.generation
            self._status("")
        self._offers_changed()

    def _swap_item(self, raw, gear, listing, selection, tolerance, spans=None):
        self.listing, self.gear, self.raw = listing, gear, raw
        self.selection = dict(selection)
        self.card = item_card(gear, self.language)
        self._render_item()
        if tolerance != self.tolerance.get():
            self.tolerance.set(tolerance)
        # The rows' own spans as they were, loosened or typed: else the trial searches ±5 % where the original
        # searched ±20, and back at the original its listings stand beside a ±5 the row says (second review).
        for controls in self.filter_rows:
            span = (spans or {}).get(controls.modifier.id)
            if (span is None or span == controls.tolerance.get().strip() or controls.saved_bounds is not None
                    or controls.manual_bounds):
                continue
            controls.updating = True
            controls.tolerance.set(span)
            controls.updating = False
            self._set_bounds(controls)

    def _row_spans(self):
        """Each free row's own span as typed (learned, loosened or by hand; "" for the window's)."""
        return {controls.modifier.id: controls.tolerance.get().strip() for controls in self.filter_rows
                if controls.saved_bounds is None and not controls.manual_bounds}

    def _item_changed(self):
        super()._item_changed()
        # A new item from the game ends a trial.
        self.trial = None

    def _status(self, message):
        super()._status(message)
        text = getattr(self, "verdict_text", None)
        if text is not None and text.winfo_exists() and not self.offers:
            # The start button says it already.
            text.configure(text="" if self._awaits_search() else message)


class _SmallWindow(CompactView):
    """A view that opens beside the mouse instead of in the middle of the screen and lists only the cheapest few."""
    SHOW_MORE = False

    def _place(self, width, height):
        window, px = self.window, self.px
        x, y = window.winfo_pointerxy()
        left, top, right, bottom = self._work_area(window)
        native = getattr(self.app, "native", None)
        if native is not None:
            area = native.work_area(point=(x, y))
            if area:
                left, top, right, bottom = area
        place_x = x + px(24) if x + px(24) + width <= right else x - px(24) - width
        place_y = min(max(top, y - px(40)), bottom - height - px(8))
        return max(left, place_x), max(top, place_y)

    def _show(self, owner):
        window, px = self.window, self.px
        width = px(self.WIDTH)
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        window.update_idletasks()
        self.canvas.configure(height=self.body.winfo_reqheight())
        window.update_idletasks()
        _, top, _, bottom = self._work_area(window)
        height = min(self.content.winfo_reqheight(), max(1, bottom - top - px(52)))
        x, y = self._place(width, height)
        self.centered_at = None
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        self.looks.dress(window, caption=self.colors.bar)


class QuickView(_SmallWindow):
    """A small card beside the mouse: chips to choose the modifiers, the price and the cheapest listings."""
    VIEW = "quick"
    WIDTH = 400
    AUTO_SEARCH = True
    SHOWN_OFFERS = 4

    def _compose(self):
        self.folds = []
        px = self.px
        # The item's name in the quiet line under the brand, before its league.
        if getattr(self, "item_name", None) is None:
            self.item_name = self._label(self.brand.detail, points=9, bold=True)
            self.item_name.pack(side="left", before=self.league_dot)
            self.league_dot.configure(text="·")
            self.league_dot.pack_configure(padx=px(5))
        self.item_name.configure(text=self._item_title(), fg=self._title_color())
        self.change_item.pack_forget()
        self._fit_brand()
        self.body.configure(padx=px(10), pady=px(10))
        card = self._card(self.form, pady=(0, 0))
        self.chip_row = FlowRow(card.body, bg=self.panel, gap=px(5))
        self.chip_row.pack(fill="x")
        # A tablet's chips, smaller, above its modifiers (Fabi's choice A, 20.12.2026).
        self._tablet_row(card.body, lambda row: row.pack(fill="x", pady=(0, px(8)), before=self.chip_row),
                         small=True)
        self.filter_parts.append(self.chip_row)
        self._price_line(card.body, points=20).pack(fill="x", pady=(px(10), px(2)))
        self._offer_panel(card.body, title="", prices=False)
        footer = self._footer_bar()
        self.search_button = ttk.Button(footer, text=self.text("Neu suchen", "Search again"),
                                        command=self._search_offers)
        self._detailed_button(footer, primary=True).pack(side="right")
        ttk.Button(footer, text="Trade ↗", command=self._open_trade, style="Outline.Trade.TButton", cursor="hand2",
                   padding=(px(12), px(4))).pack(side="right", padx=(0, px(8)))
        self._show_price(None)

    def _filters_refreshed(self):
        super()._filters_refreshed()
        if getattr(self, "chip_row", None) is not None and self.chip_row.winfo_exists() and not self.chip_row.winfo_children():
            self._mod_chips(self.chip_row)

    def _draw_offer(self, offer, gear, card, status, **_):
        if len(self.offers) <= self.SHOWN_OFFERS:
            TradeDialog._draw_offer(self, offer, gear, card, status, compact=True)

    def _offers_changed(self):
        self._show_price(self._summary(), icon=20)
        if self.tablet_row is not None:
            # The tablet's chips follow the Verdict's reading of the listings: without lures, reliable from a few.
            rates = self.offer_rates or self._exchange_rates(trade_league_name(self.league.get()))
            self._draw_tablet(assess([(offer.amount, offer.currency) for offer, _, _ in self.offers], rates), rates)


class SidebarView(_SmallWindow):
    """A strip at the edge of the screen that keeps the checks of this session: the newest on top."""
    VIEW = "sidebar"
    WIDTH = 360
    SHOWN_OFFERS = 3
    # The strip stays beside the game while the player plays on.
    CLOSE_ON_LEAVE = False
    # The checks of this session, newest first: (time, name, rarity colour, (price text, currency or None), item
    # text, base). The currency shows as its picture behind the price (Fabi, 20.12.2026).
    # A subclass may keep its own list, such as the tutorial's example.
    history = []

    def _compose(self):
        self.folds = []
        px = self.px
        self.change_item.pack_forget()
        self._set_function(self.text("Preis-Verlauf", "Price history"))
        self.body.configure(padx=px(10), pady=px(10))
        card = self._card(self.form)
        self._item_header(card.body, tolerance=False, icon=34, points=13)
        self._price_line(card.body, points=18).pack(fill="x", pady=(px(8), px(2)))
        self._offer_panel(card.body, title="", prices=False)
        # The sidebar stays: the detailed view opens as a window of its own.
        self._detailed_button(card.body, close=False).pack(anchor="e", pady=(px(6), 0))
        self.history_box = tk.Frame(self.form, bg=self.shell)
        self.history_box.pack(fill="x")
        footer = self._footer_bar()
        self.search_button = ttk.Button(footer, text=self.text("Neu suchen", "Search again"),
                                        command=self._search_offers)
        ttk.Button(footer, text=self.text("Verlauf leeren", "Clear history"), command=self._clear_history,
                   style="Outline.Trade.TButton", cursor="hand2", padding=(px(12), px(4))).pack(side="right")
        self.count = None
        self._show_price(None)
        self._draw_history()

    def _draw_offer(self, offer, gear, card, status, **_):
        if len(self.offers) <= self.SHOWN_OFFERS:
            TradeDialog._draw_offer(self, offer, gear, card, status, compact=True)

    def _offers_changed(self):
        self._show_price(self._summary(), icon=18)

    def _on_destroy(self, event):
        if event.widget is self.window:
            # Closing keeps the last check in the history of the session.
            self._item_changed()
        super()._on_destroy(event)

    def _item_changed(self):
        """The item shown so far moves into the history with its price."""
        if not self.listing or not self.raw:
            return
        summary = self._summary()
        shown = self._shown(summary.amount, summary.currency) if summary else None
        price = ((f"{self.text('ab', 'from')} {shown[0]}", shown[1])
                 if summary else (self.text("kein Angebot", "no listing"), None))
        if not summary and self.market_quote is not None:
            quote = self.market_quote[0]
            price = price_text(quote.value, self.language, quote.unit), quote.unit
        base = self._item_title()
        entry = (time.time(), self.card.title or base if self.card else base, self._title_color(), price, self.raw, base)
        history = [old for old in self.history if old[4] != self.raw]
        self.history[:] = [entry, *history][:HISTORY_LIMIT]

    def _draw_history(self):
        box = getattr(self, "history_box", None)
        if box is None or not box.winfo_exists():
            return
        for child in box.winfo_children():
            child.destroy()
        px = self.px
        entries = [entry for entry in self.history if entry[4] != self.raw]
        if not entries:
            return
        self._label(box, self.text("FRÜHER GEPRÜFT", "CHECKED BEFORE"), color=self.colors.muted, points=8,
                    bold=True).pack(fill="x", pady=(px(4), px(4)), padx=px(4))
        for when, title, color, price, raw, base in entries:
            row = tk.Frame(box, bg=self.shell, cursor="hand2")
            row.pack(fill="x", pady=(0, px(2)))
            row.columnconfigure(0, weight=1)
            name = self._label(row, title, color=color, points=10, bold=True)
            name.grid(row=0, column=0, sticky="w", padx=(px(4), 0))
            age = listing_age(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when)), self.language)
            # A rare's name tells two rings apart, its base what it is.
            line = age if base == title else f"{base} · {age}"
            self._label(row, line, color=self.colors.muted, points=8).grid(row=1, column=0, sticky="w",
                                                                           padx=(px(4), 0))
            text, unit = price
            amount = self._label(row, text, points=9)
            if unit and (art := build_icon(row, market_unit_art(unit), px(16))):
                amount.configure(text=f"{text} ", image=art, compound="right")
                amount.image = art
            amount.grid(row=0, column=1, rowspan=2, sticky="e", padx=(0, px(4)))
            for widget in (row, *row.winfo_children()):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _, raw=raw: self.load_item_text(raw))
            tk.Frame(box, bg=self.edge, height=max(1, px(1))).pack(fill="x", pady=(px(2), px(4)))

    def _clear_history(self):
        self.history.clear()
        self._draw_history()

    def _show(self, owner):
        window, px = self.window, self.px
        width = px(self.WIDTH)
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        x, y = window.winfo_pointerxy()
        native = getattr(self.app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or self._work_area(owner)
        height = max(px(300), bottom - top - px(120))
        self.canvas.configure(height=max(1, height - px(110)))
        self.centered_at = None
        window.geometry(f"{width}x{height}+{right - width - px(16)}+{top + px(60)}")
        window.deiconify()
        self.looks.dress(window, caption=self.colors.bar)

    def _fit_height(self):
        """The strip keeps its height; its content scrolls."""
        self.fit_job = None


class ToastView(_SmallWindow):
    """One line beside the mouse: name, cheapest price and number of listings. It closes by itself."""
    VIEW = "toast"
    WIDTH = 440
    TAKES_FOCUS = False
    LIMIT_NOTE = False
    NAME_LENGTH = 28

    def _compose(self):
        self.folds = []
        px = self.px
        # A new item in an open notice: the countdown of the previous one stops, the new one starts after its search.
        if getattr(self, "timer_job", None) is not None:
            self.window.after_cancel(self.timer_job)
        self.timer_job = None
        self.counting = False
        self.window.overrideredirect(True)
        self.header.pack_forget()
        self.header_line.pack_forget()
        self.body.configure(padx=0, pady=0, bg=self.colors.bar)
        self.form.configure(bg=self.colors.bar)
        line = tk.Frame(self.form, bg=self.colors.bar, padx=px(12), pady=px(8),
                        highlightthickness=1, highlightbackground=self._chosen_colors()[1])
        line.pack(fill="x")
        self.panel_backup = self.panel
        self.panel = self.colors.bar
        # The packer squeezes what it packs last: the buttons go first, so a long name or note never hides them.
        self.toast_close = close = tk.Label(line, text="✕", bg=self.colors.bar, fg=self.colors.muted,
                                            cursor="hand2", bd=0, font=(self.family, 9))
        close.pack(side="right")
        close.bind("<Button-1>", lambda _: self.window.destroy())
        self.toast_more = more = ttk.Button(line, text=self.text("mehr", "more"), command=self._open_full,
                                            style=self.looks.button("card", self.colors.bar, size=9),
                                            cursor="hand2", padding=(px(8), px(2)))
        more.pack(side="right", padx=(px(8), px(8)))
        # The Runbook's icon before the name: the notice over the game names the tool, too (Fabi, 20.12.2026).
        self.toast_mark = mark = tk.Label(line, bg=self.colors.bar, bd=0)
        mark.image = brand_icon(mark, px(26))
        if mark.image is not None:
            mark.configure(image=mark.image)
            mark.pack(side="left", padx=(0, px(8)))
        title = self._item_title()
        if len(title) > self.NAME_LENGTH:
            title = title[:self.NAME_LENGTH - 1].rstrip() + "…"
        name = self._label(line, title, color=self._title_color(), points=10, bold=True)
        name.pack(side="left")
        self._price_line(line, points=12, wrap=False).pack(side="left", padx=(px(10), 0))
        self.timer = tk.Canvas(self.form, bg=self.colors.bar, height=max(2, px(2)), bd=0, highlightthickness=0)
        self.timer.pack(fill="x")
        hidden = tk.Frame(self.form, bg=self.colors.bar)
        self._offer_panel(hidden, title="", prices=False)
        self.search_button = ttk.Button(hidden, command=self._search_offers)
        # The mouse on the notice holds the countdown; leaving it starts it again once the price is there.
        self.window.bind("<Enter>", lambda _: self._pause())
        self.window.bind("<Leave>", lambda _: self._countdown() if self.counting else None)
        self._show_price(None)
        self.panel = self.panel_backup

    def _draw_offer(self, offer, gear, card, status, **_):
        """The notice names only the price; the full view lists the offers."""

    def _show_price(self, summary, *, icon=22):
        """One line, the currency only as its picture: "ab 1 ⬤ · 8 Angebote" (Fabi, 20.12.2026)."""
        super()._show_price(summary, icon=icon)
        if summary is not None:
            count = self.text(f"{summary.count} Angebote" if summary.count != 1 else "1 Angebot",
                              f"{summary.count} listings" if summary.count != 1 else "1 listing")
            self.price_note.configure(text=f"· {count}")
        elif self.market_quote is not None:
            self.price_note.configure(text=f"· {self._market_note(short=True)}")

    def _market_shown(self):
        # The market price is the result: the notice counts down as after a search.
        self._countdown()

    def _offers_changed(self):
        self._show_price(self._summary(), icon=16)
        if self.offers:
            self._countdown()

    def _status(self, message):
        super()._status(message)
        # A search that ended without listings: the notice names the reason and closes, too. While the search
        # runs its button is disabled; the message a new search starts with is no result either.
        if (not self.offers and message and self.searched and message != self._initial_message()
                and str(self.search_button.cget("state")) == "normal"):
            self._countdown()

    def _pause(self):
        if getattr(self, "timer_job", None) is not None:
            self.window.after_cancel(self.timer_job)
            self.timer_job = None
        if self.timer.winfo_exists():
            self.timer.delete("all")

    def _countdown(self, started=None):
        """A line that shrinks over TOAST_SECONDS; the mouse on the notice holds it."""
        if not self.timer.winfo_exists():
            return
        if started is None:
            self._pause()
            self.counting = True
            started = time.monotonic()
        left = 1 - (time.monotonic() - started) / TOAST_SECONDS
        if left <= 0:
            self.window.destroy()
            return
        width = max(1, self.timer.winfo_width())
        self.timer.delete("all")
        self.timer.create_rectangle(0, 0, width * left, self.timer.winfo_height(), fill=self.colors.muted, width=0)
        self.timer_job = self.window.after(50, lambda: self._countdown(started))

    def _on_destroy(self, event):
        if event.widget is self.window and getattr(self, "timer_job", None) is not None:
            self.window.after_cancel(self.timer_job)
            self.timer_job = None
        super()._on_destroy(event)

    def _show(self, owner):
        window = self.window
        window.update_idletasks()
        width = max(self.px(260), self.form.winfo_reqwidth())
        self.canvas.itemconfigure(self.contents, width=width)
        window.update_idletasks()
        height = self.form.winfo_reqheight()
        self.canvas.configure(height=height, width=width)
        x, y = self._place(width, height)
        self.centered_at = None
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.attributes("-topmost", True)
        window.deiconify()

    def _fit_height(self):
        self.fit_job = None


# key: (class, German name, English name, German description, English description)
VIEWS = {
    "classic": (TradeDialog, "Ausführlich", "Detailed",
                "Alle Mods nach Abschnitten, darunter Filter und Angebote. Die bisherige Ansicht.",
                "Every modifier by section, filters and listings below. The previous view."),
    "compact": (CompactView, "Kompakt", "Compact",
                "Item und Mods in einer Karte, Filter und freie Affixe eingeklappt, die Angebote darunter.",
                "Item and modifiers in one card, filters and open affixes folded, the listings below."),
    "columns": (ColumnsView, "Zwei Spalten", "Two columns",
                "Mods links, Angebote rechts. Jede Änderung sucht nach kurzer Pause von selbst neu.",
                "Modifiers left, listings right. Every change searches again after a short pause."),
    "price": (PriceFirstView, "Preis zuerst", "Price first",
              "Der günstigste Preis groß oben, die Suche zum Aufklappen unten.",
              "The cheapest price large at the top, the search folded at the bottom."),
    "tabs": (TabsView, "Reiter", "Tabs",
             "Angebote, Mods und Filter als Reiter, die gewählten Mods als Chips.",
             "Listings, modifiers and filters as tabs, the chosen modifiers as chips."),
    "quick": (QuickView, "Schnellblick", "Quick look",
              "Kleine Karte neben der Maus mit Preis und den günstigsten Angeboten. „Ausführlich“ öffnet alle "
              "Mods und Filter.", "A small card beside the mouse with the price and the cheapest listings. "
              "“Detailed” opens every modifier and filter."),
    "table": (TableView, "Tabelle", "Table",
              "Die Angebote als Tabelle: je gewähltem Mod eine Spalte mit den Werten der Angebote.",
              "The listings as a table: a column with the listings' values per chosen modifier."),
    "compare": (CompareView, "Vergleich", "Comparison",
                "Jedes Angebot zeigt grün oder rot, ob seine Werte besser oder schlechter sind als deine.",
                "Each listing shows in green or red whether its values beat yours."),
    "verdict": (VerdictView, "Verdikt", "Verdict",
                "Der Preis groß oben, ein Satz, wie schnell es weggeht, und welcher freie Affix sich lohnt. "
                "Angebote und Suche klappst du bei Bedarf auf.",
                "The price large at the top, one sentence on how fast it sells, and which open affix pays off. "
                "Listings and search fold out when you need them."),
    "sidebar": (SidebarView, "Seitenleiste", "Sidebar",
                "Bleibt am Bildschirmrand offen und sammelt alle Checks dieser Sitzung mit Preis.",
                "Stays open at the screen edge and keeps every check of this session with its price."),
    "toast": (ToastView, "Mini-Hinweis", "Mini notice",
              "Eine Zeile neben der Maus mit Name und Preis. Schließt sich nach 4 Sekunden von selbst, „mehr“ "
              "zeigt alle Details.", "One line beside the mouse with name and price. Closes by itself after "
              "4 seconds, “more” shows every detail."),
}
SMALL_VIEWS = {"quick", "sidebar", "toast"}


def view_key(app, view=None):
    key = view or getattr(app, "prefs", {}).get("item_check_view") or DEFAULT_VIEW
    return key if key in VIEWS else DEFAULT_VIEW


def view_class(app, view=None, *, small=False, veiled=False, market=False):
    """The class of the chosen view. Without an item copied in game a small view gives way to the full one; an
    item that still hides a desecrated modifier always opens the full one, where its Well of Souls pool shows what
    it can get; an item the market prices know opens the market view, as the other views' filters do nothing for
    it."""
    key = view_key(app, view)
    if veiled or (key in SMALL_VIEWS and not small and not market):
        key = FULL_VIEW
    elif market:
        return MarketView
    return VIEWS[key][0]


def view_choices(language):
    """(key, name, description) of each view for the options."""
    english = language == "en"
    return tuple((key, entry[1 + english], entry[3 + english]) for key, entry in VIEWS.items())


# How Verdict shows what an item sells for (option "Verkaufspreis", Fabi, 20.12.2026): two prices to list for side by
# side, "Schnell weg" and "Mit Geduld" (variant C), or the old range in the same whole numbers.
PRICE_STYLES = {"sale": ("Zwei Preise", "Two prices"), "range": ("Spanne", "Range")}
DEFAULT_PRICE_STYLE = "sale"


def price_style(app):
    """The chosen way to show the selling price, "sale" or "range"."""
    style = getattr(app, "prefs", {}).get("item_check_price_style")
    return style if style in PRICE_STYLES else DEFAULT_PRICE_STYLE


def tiles_side_by_side(width, needs, gap):
    """True where tiles that need `needs` pixels each fit side by side into `width` pixels as equal columns with
    `gap` between them: each column is as wide as the widest tile needs."""
    return bool(needs) and len(needs) * max(needs) + gap * (len(needs) - 1) <= width
