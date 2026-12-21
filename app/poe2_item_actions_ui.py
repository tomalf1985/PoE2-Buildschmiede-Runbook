"""Clipboard and price-check controls shared by the item cards."""

import math
import tkinter as tk
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic
from tkinter import ttk
from types import SimpleNamespace
import webbrowser

from poe2_build_art import build_icon, socket_icon
from poe2_build_import_interface_controls import (PlanLooks, PlanMenu, Pill, RoundCard, SteadyLayout, Switch,
                                                  bind_split, ground_of, photo, surface_grid)
from poe2_build_import_interface_workspace import plan_palette
from poe2_build_interchange import _pob_item
from poe2_build_items import RARITY_HEADER, _display_line, item_card, rarity_color, render_item_card
from poe2_hotkeys import ITEM_CHECK_ACTION, display_hotkey
from poe2_hud_icons import hud_icon
from poe2_item_actions import (AFFIX_LIMITS, BASE_LEVEL_CLASSES, BASE_RARITIES, CORRUPTION_STATES, EXACT_SEARCHES_PREF, TradeFilter, TradeOfferError, crafter_url,
                               fetch_trade_offers, market_corruption_scope,
                               item_clipboard_text, listing_age, listing_time,
                               market_affix_choices, market_affix_details, market_affix_slots,
                               market_default_filters, market_dps_choice, market_dps_covers, market_key_rows, market_preselected_totals, market_pseudo_totals, market_row_lines, market_search_payload,
                               market_summed_parts, market_summed_slots, market_total_label, market_weapon_filters, market_map_filters,
                               market_defence_filters, market_defence_covers,
                               market_tier_ladder, market_tier_of, market_trade_bases, market_trade_bounds,
                               market_trade_filters, market_trade_unmatched,
                               market_exceptional, market_level_bounds, market_runes, market_sockets, market_trade_url,
                               item_levels, market_price_lookup, trade_item, trade_league_name, trade_leagues,
                               trade_limit_state, trade_search_rules, warm_trade_tables, TradeOfferPage)
from poe2_market import (exchange_only, market_art, market_exchange_rates, market_item_key, market_quote, market_unique_key,
                         market_unit_art)
from poe2_price_summary import price_text, unit_label
from poe2_price_whatif_ui import WhatIfMixin
from poe2_stack_amounts import stacks
from poe2_stat_words import StatCaption, has_stat_word
from poe2_tier_ladder import TierLadder, bound_value, ladder_number, reachable
from poe2_trade_site import trade_site_url
from poe2_overlay_controls import AutoHideScrollbar, BrandTitle, FlowRow, brand_sand, brand_title, title_close
from poe2_overlay_theme_art import mix_color, theme_family
from poe2_well_of_souls import (in_well_of_souls, tier_color, tier_summary, tier_table, veiled_side, veiled_sides,
                                well_pool)
from poe2_website_content import TIMEOUT as WEBSITE_TIMEOUT
from plattform import place_window, window_origin

SAMPLES = tuple((step + .5) / 4 for step in range(4))
# The tolerance a check starts with, ± percent around each value. Fabi (20.12.2026): his Tasalian Focus came out at 4-5
# Divine Orbs with ±10 %, at 22-25 with its Energy Shield as the minimum. Too few listings at ±5 % offer 10, then 20
# (poe2_price_verdict.loosen_choices); nothing keeps a typed value beyond its window.
DEFAULT_TOLERANCE = "5"


def _plan_theme(theme):
    """The HUD theme with the surfaces the planner's palette reads; older themes lack some of them."""
    field = getattr(theme, "field_color", theme.control)
    return SimpleNamespace(panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
                           field_color=field, edge=getattr(theme, "edge", field),
                           active=getattr(theme, "active", theme.control), text=theme.text, accent=theme.accent)


def _family(app, *, heading=False):
    """The theme's font, as in the Blueprint planner; without a Runbook the neutral sans-serif font."""
    try:
        return theme_family(app, heading=heading) or "Segoe UI"
    except AttributeError:
        return "Segoe UI"


def _distance(x, y, start, end):
    (ax, ay), (bx, by) = start, end
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


@lru_cache(maxsize=None)
def _tick_cover(size):
    """How much of each pixel the tick of a checked box covers."""
    first, middle, last = ((x * size, y * size) for x, y in ((.27, .52), (.44, .69), (.75, .32)))
    half = max(.75, size * .08)
    return tuple(tuple(sum(min(_distance(x + dx, y + dy, first, middle), _distance(x + dx, y + dy, middle, last)) <= half
                           for dx in SAMPLES for dy in SAMPLES) / 16 for x in range(size)) for y in range(size))


def _box_photo(master, size, radius, fill, edge, ground, *, tick=None, gap=0):
    """A rounded check box, ticked in the given colour, with room for its caption on the right."""
    grid = surface_grid(size, size, radius, fill, edge, ground)
    if tick:
        grid = tuple(tuple(mix_color(color, tick, hit) if hit else color for color, hit in zip(row, hits))
                     for row, hits in zip(grid, _tick_cover(size)))
    if gap:
        grid = tuple(row + (ground,) * gap for row in grid)
    return photo(master, grid)


class _LeagueMenu(PlanMenu):
    """The league menu in the planner's look; closing it like a tk.Menu."""

    def destroy(self):
        self.unpost()


def at_the_well():
    """True while the game's log puts the player in the Well of Souls."""
    try:
        import server
        return in_well_of_souls(server.get_location_status())
    except Exception:
        return False


def open_trade_dialog(parent, theme, language, px, app=None, *, listing=None, card=None, existing=None,
                      item_text=None, gear=None, view=None, selection=None, handover=None, missed=False):
    """Open the price check in the view chosen in the options. An item copied in game may open a small view
    (quick look, sidebar, notice); a check without one, or of an item from a card, opens a full window.
    `selection` carries the checked modifiers over from a small view to the full one, `handover` its listings.
    `missed`: the key in game copied no item. The window waits empty and says so; an open one still showing the item
    before makes way for it (HotteMaxx, 20.12.2026: at a vendor every press showed the item checked before)."""
    from poe2_price_views import view_class

    # An item that still hides a desecrated modifier opens the detailed window, whatever view the options name for
    # other checks: its Well of Souls pool is where the search is put together, and it does not start by itself
    # (`search_on_open`). The next item opens in the chosen view again.
    veiled = bool(item_text) and any(veiled_side(line) for line in item_text.splitlines())
    copied = TradeDialog._copied_gear(item_text) if item_text and not listing else None
    found = trade_item(copied) if copied else None
    # An item the market prices know opens in the market view, unless a view was asked for by name ("Detailed").
    market = view is None and not veiled and market_item(app, found, item_text)
    kind = view_class(app, view, small=bool(item_text) and not veiled, veiled=veiled, market=market)
    if veiled and view is None and found is not None and at_the_well():
        # At the Well of Souls the item gets the helper made for it: the three offers first (Fabi, 18.12.2026).
        from poe2_well_view import WellView

        kind = WellView
    guide = getattr(app, "current", None)
    if getattr(guide, "window", None) is not parent.winfo_toplevel():
        guide = None
    active = guide.lookup_dialog if guide else existing
    if active and active.winfo_exists():
        current = getattr(active, "trade_dialog", None)
        stale = missed and current is not None and (current.listing is not None or type(current) is not kind)
        if not stale and not (item_text and current is not None and type(current) is not kind):
            if current is None or current.TAKES_FOCUS:
                active.lift()
                active.focus_force()
            if item_text and current is not None:
                current.load_item_text(item_text)
            elif missed and current is not None:
                current.copy_missed()
            return active
        # The view changed in the options since this window opened: the next item opens in the new one.
        active.destroy()
    if found:
        # The copied item is laid out before the window shows: it opens complete instead of filling in on screen.
        dialog = kind(parent, found, theme, language, px, app, item_card(copied, language), guide=guide,
                      gear=copied, checked=True, raw=item_text, selection=selection)
        dialog.search_on_open(handover)
        return dialog.window
    dialog = kind(parent, listing, theme, language, px, app, card, guide=guide, gear=gear)
    if item_text:
        dialog.load_item_text(item_text)
    elif missed:
        dialog.copy_missed()
    return dialog.window


def market_item(app, listing, raw):
    """True for an item the market prices may know by its name (currency, runes, essences, omens …), as long as
    the Runbook may load them: the price check shows their price instead of searching the Trade."""
    if getattr(app, "market", None) is None or not getattr(app, "website_enabled", True):
        return False
    lookup = market_price_lookup(listing, raw)
    return bool(lookup) and market_item_key(*lookup[:2]) is not None


# A rare weapon with prefixes, suffixes and damage lines: checking it reads every table "Item prüfen" needs.
WARM_ITEM = """Item Class: Daggers
Rarity: Rare
Gloom Sliver
Parrying Dagger
--------
Physical Damage: 59-102 (augmented)
Elemental Damage: 22-43 (lightning)
Critical Hit Chance: 6.50%
Attacks per Second: 1.45
--------
Item Level: 79
--------
120% increased Physical Damage
Adds 22 to 43 Lightning Damage
+24% to Cold Resistance
+60 to maximum Life"""
# The game copies in its own language: a German item reads the German stat names and GGG's English stat patterns,
# and its hidden suffix the pool of the Well of Souls (each 0.1 to 0.2 s the first time, 18.12.2026).
WARM_GERMAN_ITEM = """Gegenstandsklasse: Handschuhe
Seltenheit: Selten
Rachefäustlinge
Gebundene Armschienen
--------
Gegenstandsstufe: 24
--------
Fügt Angriffen 6 bis 9 Kälteschaden hinzu
Erhaltet 15 Leben pro getötetem Gegner
Entweihtes Suffix"""
# A unique: its rolls read the catalogue's ranges against GGG's stat texts.
WARM_UNIQUE = """Item Class: Rings
Rarity: Unique
Death Rush
Emerald Ring
--------
Item Level: 79
--------
+123 to Accuracy Rating (implicit)
--------
+90 to Accuracy Rating
+125 to Evasion Rating
Leech 5% of Physical Attack Damage as Life
You gain Onslaught for 4 seconds on Kill"""


def warm_item_check(language):
    """Read the lexicon, the affix database and the trade tables ahead of the first item check, so the first
    copied item opens as fast as the ones after it. Touches no widget: it may run off the Tk thread."""
    from poe2_price_verdict import unique_rolls

    for raw in (WARM_ITEM, WARM_GERMAN_ITEM, WARM_UNIQUE):
        gear = TradeDialog._copied_gear(raw)
        listing = trade_item(gear) if gear else None
        if not listing:
            continue
        item_card(gear, language)
        market_trade_bases(listing, language)
        market_default_filters(listing)
        market_key_rows(listing)
        market_pseudo_totals(listing)
        for side in ("Prefix", "Suffix"):
            market_affix_slots(listing, side)
            market_affix_choices(listing, side, language)
        for side in veiled_sides(listing):
            well_pool(listing, side, language)
        if listing.rarity == "unique":
            unique_rolls(listing)
    warm_trade_tables()


def render_item_actions(parent, gear, theme, language, px, app=None, *, card=None, footer=False):
    """Copy and trade for an item. footer=True draws them as the website card's footer: small coloured words."""
    def text(de, en):
        return en if language == "en" else de

    clipboard_text = item_clipboard_text(gear)
    listing = trade_item(gear)
    if not clipboard_text and listing is None:
        return None

    if footer:
        from poe2_item_frame import ACTION_COLORS, CARD

        ground = CARD["footer"]
        actions = FlowRow(parent, bg=ground, gap=px(1))
    else:
        actions = FlowRow(parent, bg=theme.control, gap=px(4))
    field = getattr(theme, "field_color", theme.control)
    active = getattr(theme, "active", theme.control)

    def button(label, command, role="copy"):
        if footer:
            ink = ACTION_COLORS[role]
            return tk.Button(actions, text=label, command=command, bg=ground, fg=ink, bd=0, pady=px(4),
                             activebackground=CARD["hover"], activeforeground=ink, relief="flat",
                             highlightthickness=0, cursor="hand2", padx=px(8),
                             font=(getattr(app, "neutral_family", None) or "TkDefaultFont", -px(12), "bold"))
        return tk.Button(actions, text=label, command=command, bg=field, fg=theme.text, bd=0, pady=px(3),
                         activebackground=active, activeforeground=theme.text, relief="flat",
                         highlightthickness=1, highlightbackground=theme.control, highlightcolor=theme.accent,
                         cursor="hand2", padx=px(8))

    if clipboard_text:
        copy_label = text("Item kopieren", "Copy item")
        notice = None

        def reset_caption():
            nonlocal notice
            notice = None
            copied.config(text=copy_label)
            actions.reflow()

        def copy():
            nonlocal notice
            try:
                actions.clipboard_clear()
                actions.clipboard_append(clipboard_text)
            except tk.TclError:
                copied.config(text=text("Kopieren fehlgeschlagen", "Copy failed"))
            else:
                copied.config(text=text("Für PoB kopiert", "Copied for PoB"))
            actions.reflow()
            if notice:
                copied.after_cancel(notice)
            notice = copied.after(1400, reset_caption)

        copied = button(copy_label, copy)
        copied.bind("<Destroy>", lambda _: copied.after_cancel(notice) if notice else None)
    if listing:
        def open_dialog():
            actions.trade_dialog = open_trade_dialog(parent, theme, language, px, app, listing=listing, card=card,
                                                     existing=getattr(actions, "trade_dialog", None), gear=gear)

        button(text("Handel …", "Trade …"), open_dialog, "trade")
    actions.reflow()
    return actions


@dataclass
class _ModifierControls:
    """The search state of one modifier. Its widgets appear only where a view draws the row: the adjust button,
    the Min/Max panel (on its first opening), the lock and a chip."""
    modifier: TradeFilter
    checked: tk.BooleanVar
    minimum: tk.StringVar
    maximum: tk.StringVar
    tolerance: tk.StringVar
    details: ttk.Button | None = None
    inputs: list = field(default_factory=list)
    lock: ttk.Button | None = None
    roll: int | float | None = None
    saved_bounds: tuple[str, str] | None = None
    manual_bounds: bool = False
    updating: bool = False
    side: str = ""
    added: bool = False
    holder: tk.Frame | None = None
    # A pseudo total: the filter ids of the lines it stands in for, and those it unchecked when it was checked.
    covers: tuple[str, ...] = ()
    replaced: tuple = ()
    # Tier column ("T3", "Impl.", "Σ" …), the pseudo total it shows and whether the roll can be locked.
    tier: object = None
    total: object = None
    bounds: object = None
    tile: object = None
    caption: object = None
    chips: list = field(default_factory=list)
    # "in Σ enthalten" below a line a checked total counts (_mark_covered).
    covered_tag: object = None
    # The tiers of the modifier on the base and the quiet line below them, in the Min/Max panel (_tier_ladder).
    ladder: object = None
    ladder_note: object = None


def _limit_duration(seconds, language):
    """"8 s", "4:12 Min." / "4:12 min" for a countdown."""
    seconds = max(0, math.ceil(seconds))
    if seconds < 60:
        return f"{seconds} s"
    return f"{seconds // 60}:{seconds % 60:02d} " + ("min" if language == "en" else "Min.")


def _limit_window(seconds, language):
    """A window of GGG's limits: "10 s", "5 Min.", "6 Std." / "10 s", "5 min", "6 h"."""
    english = language == "en"
    if seconds % 3600 == 0:
        return f"{seconds // 3600} " + ("h" if english else "Std.")
    if seconds % 60 == 0:
        return f"{seconds // 60} " + ("min" if english else "Min.")
    return f"{seconds} s"


def _sentence(text):
    """Ends the text with a full stop, unless an abbreviation ("5 Min.") already does."""
    return text if text.endswith(".") else text + "."


def _limit_kind(state, language):
    if state.kind == "fetch":
        return "listing fetches" if language == "en" else "Angebotsabrufen"
    return "searches" if language == "en" else "Suchen"


def _limit_usage(state, language):
    """"3 von 4 Suchen in 10 s" as the Runbook counts them, GGG's hits from other tools included."""
    used, window = min(state.used, state.allowed), _limit_window(state.seconds, language)
    if language == "en":
        return f"{used} of {state.allowed} {_limit_kind(state, language)} in {window}"
    return f"{used} von {state.allowed} {_limit_kind(state, language)} in {window}"


class TradeLimitPopup(tk.Toplevel):
    """GGG's trade limit was reached: how long the lock lasts, why, and how to stay clear of it next time. In the
    look of the Runbook's prompts, but neither modal nor taking the keyboard from the game unless the check had it.
    One at a time: a further lockout updates the open one."""
    WIDTH = 470
    current = None

    @classmethod
    def show(cls, dialog, wait=None):
        popup = cls.current
        try:
            alive = popup is not None and popup.winfo_exists()
        except tk.TclError:
            # Its Tk is gone (the Runbook restarted its interface).
            alive = False
        if alive:
            popup.extend(wait)
            popup.lift()
            return popup
        cls.current = popup = cls(dialog, wait)
        return popup

    def __init__(self, dialog, wait=None):
        # Beside the HUD, not the check: a notice that closes by itself does not take the explanation with it.
        super().__init__(dialog.parent)
        self.withdraw()
        self.language, self.px, self.job = dialog.language, dialog.px, None
        colors = self.colors = dialog.colors
        looks = self.looks = PlanLooks.of(self, colors, dialog.family, max(1.0, dialog.px(100) / 100),
                                          heading_family=dialog.heading_family,
                                          native=getattr(dialog.app, "native", None))
        self.deadline = monotonic() + (wait or 0)
        title = self.text("Trade-Limit erreicht", "Trade limit reached")
        self.title(brand_title(title))
        self.configure(bg=colors.shell)
        self.resizable(False, False)
        px, family, heading = self.px, dialog.family, dialog.heading_family
        wrap = px(self.WIDTH - 44)
        bar = tk.Frame(self, bg=colors.bar, padx=px(18), pady=px(12))
        bar.pack(side="bottom", fill="x")
        tk.Frame(self, bg=looks.edge_soft(colors.bar), height=1).pack(side="bottom", fill="x")
        body = self.body = tk.Frame(self, bg=colors.shell, padx=px(22), pady=px(18))
        body.pack(fill="both", expand=True)

        def label(text, *, color=colors.text, font=(family, 10), pady=(px(4), 0)):
            widget = tk.Label(body, text=text, bg=colors.shell, fg=color, anchor="w", justify="left",
                              wraplength=wrap, font=font)
            widget.pack(fill="x", pady=pady)
            return widget

        label(title, color=colors.accent, font=(heading, 13, "bold"), pady=0)
        self.countdown = label("", font=(heading, 20, "bold"), pady=(px(8), 0))
        self.detail = label("", color=colors.muted, font=(family, 9), pady=(px(2), 0))
        label(self.text("WARUM?", "WHY?"), color=colors.muted, font=(family, 8, "bold"), pady=(px(14), 0))
        rules = trade_search_rules()
        label(self.text(
            "Das Limit setzt die Trade-API von GGG, nicht das Runbook. GGG zählt alle Suchen deiner "
            "Internetverbindung, auch die der Trade-Seite im Browser und anderer Preistools, und sperrt bei zu "
            f"vielen schnellen Suchen überall gleich. {_sentence('GGG erlaubt gerade ' + self._rules(rules))} "
            "Das Runbook nutzt dieses Limit wie andere Preistools voll und wartet, sobald GGG ein Zeitfenster "
            "voll zählt, damit keine längere Sperre folgt.",
            "The limit comes from GGG's Trade API, not from the Runbook. GGG counts every search from your "
            "connection, including the trade site in your browser and other price tools, and locks all of them "
            f"alike when searches come too fast. {_sentence('GGG currently allows ' + self._rules(rules))} "
            "Like other price tools, the Runbook uses that limit in full and waits as soon as GGG counts a window "
            "full, so no longer lockout follows."))
        label(self.text("SO VERMEIDEST DU ES", "HOW TO AVOID IT"), color=colors.muted, font=(family, 8, "bold"),
              pady=(px(14), 0))
        for tip in (
                self.text("Items nicht schnell hintereinander prüfen: Zwischen zwei Suchen ein paar Sekunden lassen.",
                          "Don't check items in quick succession: leave a few seconds between two searches."),
                self.terms("Währung, Runen, Essenzen, Omen und Co. brauchen keine Trade-Suche. Der Preis-Check "
                           "zeigt für sie den Marktpreis.",
                           "Currency, Runes, Essences, Omens und Co. brauchen keine Trade-Suche. Der Preis-Check "
                           "zeigt für sie den Marktpreis.",
                           "Currency, runes, essences, omens and the like need no trade search: the price check "
                           "shows their market price."),
                self.text("Bei Ritual-Belohnungen erst die Marktpreise ansehen und nur die aussichtsreichen Items "
                          "per Trade prüfen.",
                          "For Ritual rewards, look at the market prices first and check only the promising items "
                          "on trade.")):
            label(f"•  {tip}", pady=(px(4), 0))
        Pill(bar, self.text("Verstanden", "Got it"), self.close, looks=looks, tone="primary", size=10,
             padx=14).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: self.close())
        self.bind("<Return>", lambda _event: self.close())
        # Gone with its HUD window as well: the next lockout opens a new one.
        self.bind("<Destroy>", self._destroyed, add="+")
        self._tick()
        self.update_idletasks()
        width, height = max(px(self.WIDTH), self.winfo_reqwidth()), self.winfo_reqheight()
        anchor = dialog.window if dialog.window.winfo_exists() and dialog.window.winfo_viewable() else None
        if anchor is not None:
            x = anchor.winfo_rootx() + (anchor.winfo_width() - width) // 2
            y = anchor.winfo_rooty() + max(0, (anchor.winfo_height() - height) // 3)
        else:
            x, y = (self.winfo_screenwidth() - width) // 2, (self.winfo_screenheight() - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        # In front of the check and the game, however their windows lie.
        self.attributes("-topmost", True)
        self.deiconify()
        self.lift()
        looks.dress(self)
        if dialog.TAKES_FOCUS:
            self.focus_set()

    def text(self, de, en):
        return en if self.language == "en" else de

    def terms(self, de, hybrid, en):
        """German, hybrid (German sentences, English game names) or English."""
        return en if self.language == "en" else hybrid if self.language == "hybrid" else de

    def _rules(self, rules):
        """"5 Suchen in 10 s, 15 in 1 Min. und 30 in 5 Min." from GGG's search limits."""
        what = self.text(" Suchen", " searches")
        parts = [f"{hits}{what if not index else ''} in {_limit_window(seconds, self.language)}"
                 for index, (hits, seconds) in enumerate(rules)]
        if len(parts) > 1:
            return ", ".join(parts[:-1]) + self.text(" und ", " and ") + parts[-1]
        return "".join(parts)

    def _lock_sentence(self, state):
        """What locks: searching or loading listings, and the rule GGG locked or counted full."""
        fetch = state.kind == "fetch"
        what = self.text("das Laden der Angebote", "loading listings") if fetch else self.text("die Suche",
                                                                                               "searching")
        kind, number, seconds = (*state.cause, "", 0, 0)[:3]
        noun = self.text("Abrufe", "fetches") if fetch else self.text("Suchen", "searches")
        rule = f"{number} {noun} in {_limit_window(seconds, self.language)}" if number and seconds else ""
        if kind == "restricted" and rule:
            return _sentence(self.text(f"GGG hat {what} gesperrt, Regel: {rule}",
                                       f"GGG has locked {what}, rule: {rule}"))
        if kind == "full" and rule:
            return _sentence(self.text(f"GGG hat die Regel {rule} voll gezählt. Das Runbook wartet, bis sie wieder "
                                       "frei ist", f"GGG counted the rule {rule} full. The Runbook waits until it "
                                       "clears"))
        if kind == "status":
            return self.text(f"GGG hat {what} abgewiesen (HTTP {number}).", f"GGG refused {what} (HTTP {number}).")
        return self.text(f"GGG hat {what} gesperrt.", f"GGG has locked {what}.")

    def extend(self, wait):
        """A further lockout while the popup is open: count down to whichever ends later."""
        self.deadline = max(self.deadline, monotonic() + (wait or 0))
        if self.job is not None:
            self.after_cancel(self.job)
        self._tick()

    def left(self):
        """Seconds until the next search may go: the lockout GGG named or what the limits count now."""
        state = trade_limit_state()
        return max(0.0, self.deadline - monotonic(), state.wait if state else 0.0)

    def _tick(self):
        self.job = None
        left = self.left()
        state = trade_limit_state()
        detail = []
        if state and state.blocked >= 1:
            detail.append(self._lock_sentence(state))
        if state and state.allowed:
            usage = _limit_usage(state, self.language)
            detail.append(_sentence(self.text(f"Gezählt: {usage}", f"Counted: {usage}")))
        if state and state.others:
            # GGG counts per connection: then the Runbook was not alone (Fabi, 18.12.2026).
            noun = self.text("Abrufe", "fetches") if state.kind == "fetch" else self.text("Suchen", "searches")
            detail.append(self.text(f"GGG hat auch {noun} anderer Programme oder des Browsers auf deiner Verbindung "
                                    "mitgezählt.", f"GGG also counted {noun} of other programs or the browser on your "
                                    "connection."))
        self.detail.configure(text=" ".join(detail))
        if left >= 1:
            duration = _limit_duration(left, self.language)
            self.countdown.configure(text=self.text(f"Nächste Suche in {duration}", f"Next search in {duration}"),
                                     fg=self.colors.text)
            self.job = self.after(500, self._tick)
        else:
            self.countdown.configure(text=self.text("Du kannst wieder suchen.", "You can search again."),
                                     fg=self.colors.accent)

    def close(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        self.destroy()

    def _destroyed(self, event):
        if event.widget is self and TradeLimitPopup.current is self:
            TradeLimitPopup.current = None


class TradeDialog(WhatIfMixin):
    """The detailed price check: every modifier with its section, the further filters and the listings below.
    poe2_price_views builds the other views on the same search state. WhatIfMixin changes the item: a modifier
    off, another on, searched as it would be."""
    VIEW = "classic"
    # The function after the brand (German, hybrid, English); the market view of currency names its own.
    FUNCTION = ("Preis-Check", "Price Check", "Price Check")
    WIDTH = 710
    # Rune sockets and quality beside the item's name.
    SOCKET_ICON, TRAIT_POINTS = 26, 9
    # The socket's ring and its art as parts of SOCKET_ICON.
    SOCKET_RIM, SOCKET_ART = .1, .72
    # The footer's buttons and the count of chosen modifiers.
    FOOTER_POINTS = 10
    MIN_VIEWPORT_HEIGHT = 520
    # A small notice over the game takes no keyboard focus away from it.
    TAKES_FOCUS = True
    # Escape and × close the window. A click beside it, back into the game, closes it only with the option "Beim
    # Klick daneben schließen" turned on (off by default since Fabi's wish of 18.12.2026; the option is saved only
    # when switched, so whoever never switched it gets the new default). Only another program taking the focus
    # counts: the Runbook's own dropdowns, menus and windows do not. LEAVE_DELAY lets the focus settle first; for
    # BROWSER_GRACE seconds after "Trade ↗" the window stays.
    CLOSE_ON_LEAVE = True
    LEAVE_DELAY = 200
    # How far the window's content lies inside the frame geometry() places: Windows' border and title bar (8 and 31
    # pixels at 100 %), KWin's title bar. Measured on each shown window, so a new one opens in the middle at once.
    frame_insets = (0, 0)
    BROWSER_GRACE = 4
    # A line above the check while GGG's trade limit is nearly or fully used; the one-line notice has no room.
    LIMIT_NOTE = True
    # "Show more listings" below the list; a small view shows only the cheapest few.
    SHOW_MORE = True
    # Section captions above the modifier rows; a compact view sets it False in _filters.
    section_headings = True
    MORE_CAPTION = ("Weitere Filter", "More filters")
    CURRENCIES = (("exalted", "Exalted Orb", "Erhabene Sphäre"),
                  ("divine", "Divine Orb", "Göttliche Sphäre"),
                  ("chaos", "Chaos Orb", "Chaossphäre"),
                  ("annul", "Orb of Annulment", "Sphäre der Annullierung"))
    # Seller status as on the Trade site; Instant Buyout is what most listings use.
    STATUSES = (("securable", "Sofortkauf", "Instant Buyout"),
                ("available", "Sofortkauf & persönlich", "Instant Buyout and In Person"),
                ("onlineleague", "Persönlich (online in Liga)", "In Person (Online in League)"),
                ("online", "Persönlich (online)", "In Person (Online)"),
                ("any", "Beliebig", "Any"))
    LISTED = (("", "Gelistet: jederzeit", "Listed: any time"),
              ("1hour", "Gelistet: letzte Stunde", "Listed: last hour"),
              ("3hours", "Gelistet: letzte 3 Stunden", "Listed: last 3 hours"),
              ("12hours", "Gelistet: letzte 12 Stunden", "Listed: last 12 hours"),
              ("1day", "Gelistet: letzter Tag", "Listed: last day"),
              ("3days", "Gelistet: letzte 3 Tage", "Listed: last 3 days"),
              ("1week", "Gelistet: letzte Woche", "Listed: last week"),
              ("2weeks", "Gelistet: letzte 2 Wochen", "Listed: last 2 weeks"),
              ("1month", "Gelistet: letzter Monat", "Listed: last month"),
              ("2months", "Gelistet: letzte 2 Monate", "Listed: last 2 months"))
    RARITIES = (("normal", "Normal", "Normal"), ("magic", "Magisch", "Magic"), ("rare", "Selten", "Rare"),
                ("unique", "Einzigartig", "Unique"), ("nonunique", "Beliebig", "Any"))
    # Waystone properties, weapon DPS and pseudo totals come first, as in Exiled Exchange 2: each can stand in for
    # several lines below.
    SECTIONS = (("map", "Wegstein", "Waystone"), ("weapon", "Waffen-DPS", "Weapon DPS"),
                ("defence", "Verteidigung gesamt", "Total defences"),
                ("pseudo", "Summen (Pseudo)", "Totals (pseudo)"),
                ("implicit", "Implizit", "Implicit"), ("Prefix", "Präfixe", "Prefixes"),
                ("Suffix", "Suffixe", "Suffixes"), ("rune", "Runen", "Runes"),
                ("other", "Weitere Mods", "Other modifiers"))
    # Groups the item check computes from several lines; the others list the item's own lines.
    COMPUTED = ("map", "weapon", "defence", "pseudo")
    # Rune sockets and quality of the item; each range filters once it is turned on or edited.
    TRAITS = (("sockets", "Sockel", "Sockets"), ("quality", "Qualität", "Quality"))
    # Item states as the game prints them; each narrows the search to listings in the same state.
    STATES = (("corrupted", "Verderbt", "Corrupted"), ("twice_corrupted", "Doppelt verderbt", "Twice Corrupted"),
              ("sanctified", "Geheiligt", "Sanctified"), ("fractured_item", "Brüchig", "Fractured"))
    CORRUPTED = "#e04848"
    # The game's colour of fractured modifiers; their tier shows in it.
    FRACTURED = "#e4c782"
    # Where a modifier comes from, as a small tag after its text in its colour (Fabi's choice B, 21.12.2026): the
    # abyss green of desecrated modifiers and the light blue of runes (poe2_price_views.CHIP_COLORS).
    DESECRATED = "#b8d77d"
    RUNE = "#b8daf2"
    # A Min above what the item can roll at its level (_tier_ladder): a warm warning, not the corrupted red.
    LADDER_WARNING = "#e0b48c"
    # Tier column for rows the affix database does not rank.
    TIERS = {"implicit": ("Impl.", "Impl."), "corrupted": ("Verd.", "Corr."), "sanctified": ("Heil.", "Sanct."),
             "pseudo": ("Σ", "Σ")}
    # How long a market price may take to load, and how often the check looks, in ms; then the Trade search runs.
    # The wait outlasts one request to the website (its TIMEOUT): 6 s gave up on a slower answer that was still
    # allowed to come (Sadred, 20.12.2026).
    MARKET_WAIT = (WEBSITE_TIMEOUT + 2) * 1000
    MARKET_POLL = 150
    # A view whose content stands only once its first answer is there (the market view: price and history) keeps
    # its window hidden until then, SHOW_WAIT ms at most: it opens once, complete, instead of changing size on screen
    # several times (Fabi, 18.12.2026: "flackert richtig beim Aufmachen").
    SHOW_WHEN_READY = False
    SHOW_WAIT = 400
    show_job = None
    shown = False
    open_width = None
    focus_on_show = None
    # _fit_to_content waits while a block changes several parts (_one_fit) and fits the window once at its end.
    fit_paused = 0
    fit_pending = False

    def __init__(self, parent, listing, theme, language, px, app, card, *, guide=None, gear=None, checked=False,
                 raw=None, selection=None):
        self.listing, self.card = listing, card
        # The copied item text, for a view that hands the item on, and modifiers checked in a previous view.
        self.raw = raw
        self.selection = selection or {}
        # A unique's rolled lines {filter id: Roll} and its search (poe2_price_verdict.unique_selection), None else.
        self.rolls, self.unique_choice = {}, None
        self.parent, self.guide = parent, guide
        # The item as imported; the website's crafting workbench takes its text.
        self.gear = gear
        self.theme, self.language, self.px, self.app = theme, language, px, app
        # The Blueprint planner's look: its palette, rounded controls and the theme's font.
        self.colors = colors = plan_palette(_plan_theme(theme))
        self.field, self.active, self.edge = colors.field, colors.tones["selected"][0], colors.line
        # Everything sits on cards; the window itself shows the planner's page colour.
        self.panel, self.shell = colors.card, colors.shell
        self.family, self.heading_family = _family(app), _family(app, heading=True)
        prefs = getattr(app, "prefs", {})
        self.previous_league = trade_league_name(prefs.get("item_trade_league"))
        # The first league of GGG's list when the league was saved; a new season puts its own league first.
        self.previous_season = trade_league_name(prefs.get("item_trade_season"))
        self.league_job = None
        # The search a copied item starts by itself waits for GGG's league list (`search_on_open`).
        self.open_search_waits = False
        self.request_job = None
        self.fit_job = None
        self.centered_at = None
        self.placed_with, self.frame_fixed = TradeDialog.frame_insets, False
        self.generation = 0
        self.league_touched = False
        self.next_cursor = None
        self.preview = None
        self.preview_card = None
        self.preview_pinned = False
        self.hover_job = None
        self.filter_rows = []
        # (variable, trace) pairs: Tcl holds each trace callback, and with it the whole dialog, until it is removed.
        self.traces = []
        # Every check starts folded: free affixes and further filters open on request, the listings get the room.
        self.show_empty = tk.BooleanVar(parent, value=False)
        self.affix_sections = None
        self.offers = []
        self.offer_rates = None
        # (MarketQuote, stack size) of an item the market prices know: shown instead of a search of its own.
        self.market_quote = None
        self.market_job = None
        # The parts of the view that set up a Trade search (_filter_part), and those a market price standing alone
        # put aside: (widget, how it was placed, its neighbours then).
        self.filter_parts = []
        self.hidden_parts = []
        self.trade_searched = False
        # (league, query) of the listings shown, once their search answered; a view opened for the same item takes
        # them over instead of searching again (Fabi, 18.12.2026: one search per check).
        self.found_with = None
        self.limit_box = None
        self.limit_job = None
        self.leave_job = None
        self.had_focus = False
        self.browser_opened = None

        owner = parent.winfo_toplevel()
        window = self.window = tk.Toplevel(parent)
        window.trade_dialog = self
        window.withdraw()
        # The brand first, in the window and in the system's title (Fabi, 20.12.2026: "Buildschmiede Runbook und dann
        # halt ein goldener Punkt dazwischen, Price Check oder Item Check").
        self.function = self._function_name(listing, checked)
        window.title(brand_title(self.function))
        if owner.winfo_viewable():
            window.transient(owner)
        if guide:
            window.attributes("-topmost", True)
        window.bind("<Escape>", lambda _: self.close())
        window.protocol("WM_DELETE_WINDOW", self.close)
        # The window's own Destroy, Configure and Map only: Tcl leaves out those of the widgets inside (bind_split).
        bind_split(window, "<Destroy>", self._on_destroy)
        window.bind("<FocusIn>", self._focus_entered, add="+")
        window.bind("<FocusOut>", self._focus_left, add="+")
        window.configure(bg=colors.shell)
        self.looks = PlanLooks.of(window, colors, self.family, max(1.0, px(100) / 100),
                                  heading_family=self.heading_family, native=getattr(app, "native", None))
        self._styles()

        self.available, pending = trade_leagues.snapshot(refresh=bool(getattr(app, "website_enabled", True)))
        season_league = None if pending else self._retire_previous_league()
        item_league = trade_league_name(listing.league) if listing else None
        default = item_league or self.previous_league or season_league or (self.available or ("Standard",))[0]
        self.league = tk.StringVar(window, value=default)
        self.league_draft = tk.StringVar(window)

        content = self.content = tk.Frame(window, bg=colors.shell)
        header = self.header = tk.Frame(content, bg=colors.bar, padx=px(16), pady=px(9))
        header.pack(fill="x")
        self.header_line = tk.Frame(content, bg=self.looks.edge_soft(colors.bar), height=max(1, px(1)))
        self.header_line.pack(fill="x")
        # Icon, "Buildschmiede Runbook", the sand dot and the function; the league quietly below the name.
        brand = self.brand = BrandTitle(header, self.function, px=px, family=self.family,
                                        heading_family=self.heading_family, text=colors.text, sand=brand_sand(theme))
        brand.pack(side="left")
        self.window_title = brand.name
        self._league_link(brand.detail)
        brand.show_detail()
        # Windows: the brand line is the title bar, its X at the right end, "Item wechseln" beside it (Fabi, 20.12.2026:
        # "das obere weg und der Platz eingespart werden, sofern das mit dem X-Button nicht sich beißt").
        self.close_mark = title_close(window, header, brand, looks=self.looks)
        if self.close_mark is not None:
            self.close_mark.pack(side="right", padx=(px(10), 0), before=brand)
        self.change_item = self._button(header, self.text("Item wechseln", "Change item"), self._toggle_import)
        # A narrow view writes the brand smaller or puts the function under it, beside "Item wechseln" as well.
        header.bind("<Configure>", self._fit_brand, add="+")
        self._fit_brand()

        self.actions = tk.Frame(content, bg=colors.bar)
        viewport = self.viewport = tk.Frame(content, bg=colors.shell)
        viewport.pack(fill="both", expand=True)
        viewport.columnconfigure(0, weight=1)
        viewport.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(viewport, bg=colors.shell, width=1, height=1, bd=0, highlightthickness=0,
                                yscrollincrement=px(18))
        self.canvas.grid(sticky="nsew")
        scroll = AutoHideScrollbar(viewport, orient="vertical", command=self.canvas.yview,
                                   style=self.looks.scrollbar(colors.shell))
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.body = tk.Frame(self.canvas, bg=colors.shell, padx=px(12), pady=px(12))
        self.contents = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._body_configured)
        self.canvas.bind("<Configure>", self._canvas_configured)
        window.bind("<MouseWheel>", lambda e: self._scroll(e, -1 if e.delta > 0 else 1))
        window.bind("<Button-4>", lambda e: self._scroll(e, -1))
        window.bind("<Button-5>", lambda e: self._scroll(e, 1))
        window.bind("<KeyPress-Alt_L>", self._inspect_hovered, add="+")
        window.bind("<KeyPress-Alt_R>", self._inspect_hovered, add="+")

        self._item_import()
        self.form = tk.Frame(self.body, bg=colors.shell)
        self.form.pack(fill="x")
        # Dragging or resizing with the mouse lays the content out once on release.
        self.steady = SteadyLayout(window, content, getattr(app, "native", None))
        bind_split(window, "<Configure>", self._moved_by_hand)
        if listing:
            self._render_item()
            focus = self.search_button
        else:
            self._toggle_import()
            focus = self.paste
        if pending:
            self.league_job = window.after(150, self._update_league_choices)
        self._show(owner)
        if guide:
            guide.track_lookup_dialog(window, keep_hud_for_item_check=True)
        if self.TAKES_FOCUS:
            # A window not on screen yet takes the focus once it shows (_reveal).
            self.focus_on_show = (focus, bool(guide))
            if self.shown:
                self._take_focus()
        track = getattr(app, "track_price_window", None)
        if callable(track):
            track(window)
        self._limit_tick()

    def text(self, de, en):
        return en if self.language == "en" else de

    def terms(self, de, hybrid, en):
        """German, hybrid (German sentences, the game's English names) or English."""
        return en if self.language == "en" else hybrid if self.language == "hybrid" else de

    # ---- the brand line

    def _function_name(self, listing, checked):
        """The function the brand line and the system's title name: "Preis-Check", or "Ähnliches Item finden" for a
        listing of a card that was not checked yet."""
        if listing and not checked:
            return self.text("Ähnliches Item finden", "Find a similar item")
        return self.terms(*self.FUNCTION)

    def _set_function(self, name):
        """Another function for the same window (the Well of Souls, the sidebar): in its brand line and its title."""
        self.function = name
        self.brand.set_name(name)
        self.window.title(brand_title(name))
        self._fit_brand()

    def _fit_brand(self, _event=None):
        """The brand line in the room the header leaves beside "Item wechseln" and the X (BrandTitle.fit)."""
        header, px = self.header, self.px
        width = header.winfo_width() if header.winfo_width() > 1 else px(self.WIDTH)
        room = width - 2 * px(16)
        if self.change_item.winfo_manager():
            room -= self.change_item.winfo_reqwidth() + px(12)
        if self.close_mark is not None:
            room -= self.close_mark.winfo_reqwidth() + px(10)
        self.brand.fit(room)

    # ---- GGG's trade limit

    def _limit_tick(self):
        """Shows, once a second, how near GGG's trade limit is: from a fifth of the allowed searches left, and
        when none is left until the next one may go. Hidden again once the limit has room."""
        self.limit_job = None
        if not self.LIMIT_NOTE or not self.window.winfo_exists():
            return
        state = trade_limit_state()
        if state and state.wait >= 1:
            duration = _limit_duration(state.wait, self.language)
            text = _sentence(self.text(f"Trade-Limit erreicht: Nächste Suche in {duration}",
                                       f"Trade limit reached: next search in {duration}"))
            tone = "danger"
        elif state and state.near:
            usage, free = _limit_usage(state, self.language), _limit_duration(state.free_in, self.language)
            text = _sentence(self.text(f"Trade-Limit fast erreicht: {usage} genutzt, ganz frei in {free}",
                                       f"Trade limit almost reached: {usage} used, fully clear in {free}"))
            tone = "warning"
        else:
            if self.limit_box is not None and self.limit_box.winfo_exists():
                self.limit_box.pack_forget()
            return
        self._show_limit(text, tone)
        self.limit_job = self.window.after(1000, self._limit_tick)

    def _show_limit(self, text, tone):
        px, colors = self.px, self.colors
        if self.limit_box is None or not self.limit_box.winfo_exists():
            box = self.limit_box = RoundCard(self.body, self.looks, fill=colors.card, ground=colors.shell, padx=14,
                                             pady=9)
            self.limit_mark = tk.Frame(box.body, width=px(3), bg=colors.accent)
            self.limit_mark.pack(side="left", fill="y", padx=(0, px(10)))
            self.limit_why = self._button(box.body, self.text("Warum?", "Why?"),
                                          lambda: TradeLimitPopup.show(self))
            self.limit_why.pack(side="right", padx=(px(8), 0))
            self.limit_label = self._label(box.body, "", points=9)
            self.limit_label.pack(side="left", fill="x", expand=True)
            self._wrap(self.limit_label)
        self.limit_mark.configure(bg=colors.tones[tone][1])
        self.limit_label.configure(text=text)
        if not self.limit_box.winfo_manager():
            self.limit_box.pack(fill="x", before=self.form, pady=(0, px(10)))

    def close(self):
        """Escape, the close button or B on a controller. A window that held the keyboard tells the Runbook, which
        hands it back to the game the item came from."""
        window = self.window
        if not window.winfo_exists():
            return
        try:
            focus = window.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        held = focus is not None and str(focus.winfo_toplevel()) == str(window)
        window.destroy()
        closed = getattr(self.app, "price_window_closed", None)
        if held and callable(closed):
            closed()

    # ---- closing on a click beside the window

    def closes_on_leave(self):
        prefs = getattr(self.app, "prefs", None) or {}
        return self.CLOSE_ON_LEAVE and self.TAKES_FOCUS and prefs.get("item_check_close_on_leave", False) is True

    def _exact_searches(self):
        """"Genauere Suchen" in the options: a check may spend a second search on Exalted and Divine listings."""
        prefs = getattr(self.app, "prefs", None) or {}
        return prefs.get(EXACT_SEARCHES_PREF, False) is True

    def _focus_entered(self, _event=None):
        self.had_focus = True
        if self.leave_job is not None:
            self.window.after_cancel(self.leave_job)
            self.leave_job = None

    def _focus_left(self, _event=None):
        # A window that never had the keyboard (opened behind the game) is not left by a click into the game.
        if not self.had_focus or not self.closes_on_leave() or not self.window.winfo_exists():
            return
        if self.leave_job is not None:
            self.window.after_cancel(self.leave_job)
        self.leave_job = self.window.after(self.LEAVE_DELAY, self._left)

    def _left(self):
        self.leave_job = None
        window = self.window
        if not window.winfo_exists() or self._runbook_focused():
            return
        if self.browser_opened is not None and monotonic() - self.browser_opened < self.BROWSER_GRACE:
            return
        if self.importbox.winfo_manager():
            # Waiting for an item: the player is copying one in game.
            return
        window.destroy()

    def _runbook_focused(self):
        """True while one of the Runbook's windows has the keyboard: a dropdown, a menu, the HUD, another dialog."""
        try:
            return bool(self.window.tk.call("focus"))
        except tk.TclError:
            return True

    def _styles(self):
        """Footer buttons under their own names; everything else takes the planner's styles."""
        bar, size = self.colors.bar, self.FOOTER_POINTS
        self._alias("Primary.Trade.TButton", self.looks.button("primary", bar, size=size))
        self._alias("Outline.Trade.TButton", self.looks.button("manage", bar, size=size))
        # "Neu suchen" in the Buildschmiede blue with light writing, a little lighter under the pointer (Fabi,
        # 18.12.2026: blue instead of white).
        theme = self.theme
        fill = getattr(theme, "button", "") or getattr(theme, "active", "") or theme.control
        self.looks.palette.tones["trade-search"] = (fill, fill, theme.text, mix_color(fill, theme.text, .1))
        self._alias("Search.Trade.TButton", self.looks.button("trade-search", bar, size=size))
        self.styles = self.looks.__dict__.setdefault("_trade_styles", {})

    def _alias(self, alias, source):
        style = self.looks.style
        style.layout(alias, style.layout(source))
        style.configure(alias, **style.configure(source))
        for option, states in style.map(source).items():
            style.map(alias, **{option: states})
        return alias

    def _named(self, key, kind):
        name = self.styles.get(key)
        return name, name is None and self.styles.setdefault(key, f"{self.looks.prefix}Trade{len(self.styles)}.{kind}")

    def _check(self, ground, color=None, *, points=10, bold=False, gap=True):
        """A check button with a rounded box that ticks in the accent colour."""
        colors, px = self.colors, self.px
        known, name = self._named(("check", ground, color, points, bold, gap), "TCheckbutton")
        if known:
            return known
        style, root = self.looks.style, self.looks.root
        size, radius, room = max(12, px(16)), max(3, px(4)), px(8) if gap else 0
        edge = mix_color(colors.line, colors.field, .35)
        hover = mix_color(edge, colors.accent, .55)
        ink = colors.tones["primary"][2]
        images = self.styles.setdefault("images", [])
        empty = _box_photo(root, size, radius, colors.field, edge, ground, gap=room)
        lit = _box_photo(root, size, radius, colors.field, hover, ground, gap=room)
        ticked = _box_photo(root, size, radius, colors.accent, colors.accent, ground, tick=ink, gap=room)
        ticked_lit = _box_photo(root, size, radius, mix_color(colors.accent, "#ffffff", .14),
                                mix_color(colors.accent, "#ffffff", .14), ground, tick=ink, gap=room)
        quiet = _box_photo(root, size, radius, mix_color(colors.field, ground, .5), mix_color(edge, ground, .5),
                           ground, gap=room)
        quiet_ticked = _box_photo(root, size, radius, mix_color(colors.accent, ground, .55),
                                  mix_color(colors.accent, ground, .55), ground, tick=mix_color(ink, ground, .3),
                                  gap=room)
        images.extend((empty, lit, ticked, ticked_lit, quiet, quiet_ticked))
        base = name.rsplit(".", 1)[0]
        style.element_create(f"{base}.box", "image", empty, ("disabled", "selected", quiet_ticked),
                             ("disabled", quiet), ("selected", "active", ticked_lit), ("selected", ticked),
                             ("active", lit), sticky="")
        flat, border = self.looks.image(ground, ground, ground, radius=0)
        style.element_create(f"{base}.ground", "image", flat, border=border, sticky="nsew", width=2, height=2)
        style.layout(name, [(f"{base}.ground", {"sticky": "nsew", "children": [
            ("Checkbutton.padding", {"sticky": "nsew", "children": [
                (f"{base}.box", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})]})])
        color = color or colors.text
        style.configure(name, background=ground, foreground=color, padding=(0, px(2)),
                        font=(self.family, points, "bold" if bold else "normal"))
        style.map(name, foreground=[("disabled", colors.disabled), ("!disabled", color)],
                  background=[("!disabled", ground)])
        return name

    def _link(self, ground, color=None, *, points=10, bold=True):
        """Text that acts as a button: folding bars and listing titles."""
        colors = self.colors
        known, name = self._named(("link", ground, color, points, bold), "TButton")
        if known:
            return known
        style = self.looks.style
        flat, border = self.looks.image(ground, ground, ground, radius=0)
        base = name.rsplit(".", 1)[0]
        style.element_create(f"{base}.ground", "image", flat, border=border, sticky="nsew", width=2, height=2)
        style.layout(name, [(f"{base}.ground", {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        color = color or colors.text
        style.configure(name, background=ground, foreground=color, padding=0, anchor="w", relief="flat",
                        borderwidth=0, font=(self.family, points, "bold" if bold else "normal"))
        style.map(name, foreground=[("disabled", colors.disabled), ("active", colors.accent), ("!disabled", color)],
                  background=[("!disabled", ground)])
        return name

    def _caret(self, color=None):
        return self.looks.glyph("caret", color or self.colors.text)

    def _label(self, parent, value="", *, color=None, points=10, bold=False):
        return tk.Label(parent, text=value, anchor="w", justify="left", bg=parent.cget("bg"),
                        fg=color or self.theme.text, bd=0, padx=0, pady=0,
                        font=(self.family, points, "bold" if bold else "normal"))

    def _wrap(self, widget, reserve=0):
        def resize(event):
            width = max(1, event.width - reserve)
            if widget.winfo_pixels(widget["wraplength"]) != width:
                widget.configure(wraplength=width)
        widget.bind("<Configure>", resize)

    def _button(self, parent, title, action, *, role="", tone=None, points=9):
        """A rounded button of the planner: plain on the bars, a field-coloured one on cards."""
        ground = ground_of(parent)
        if tone is None:
            tone = {"Primary": "primary", "Outline": "manage"}.get(role) or (
                "plain" if ground in (self.colors.bar, self.colors.shell) else "card")
        return ttk.Button(parent, text=title, command=action, cursor="hand2",
                          style=self.looks.button(tone, ground, size=points),
                          padding=(self.px(10), self.px(3)))

    def _card(self, parent, *, pady=(0, 10)):
        """A section of the dialog: a rounded card on the page colour."""
        card = RoundCard(parent, self.looks, fill=self.colors.card, ground=self.colors.shell, padx=16, pady=13)
        card.pack(fill="x", pady=tuple(self.px(value) for value in pady))
        return card

    def _rule(self, parent, *, pady=0):
        tk.Frame(parent, bg=self.looks.edge_soft(ground_of(parent)), height=max(1, self.px(1))).pack(fill="x", pady=pady)

    def _combo(self, parent, values, *, variable=None, width=10, readonly=True):
        field = ttk.Combobox(parent, textvariable=variable, values=values, width=width,
                             state="readonly" if readonly else "normal", style=self.looks.combobox(ground_of(parent)),
                             font=(self.family, 10))
        if readonly:
            # Choices open the planner's own menu.
            self.looks.dropdown(field)
        else:
            # Typed suggestions stay; the arrow lists every choice in the dialog's colours.
            colors = self.colors
            dropdown = field.tk.call("ttk::combobox::PopdownWindow", field)
            field.tk.call(dropdown + ".f.l", "configure", "-background", colors.card, "-foreground", colors.text,
                          "-selectbackground", self.active, "-selectforeground", colors.accent,
                          "-highlightthickness", 0, "-borderwidth", 0, "-font", (self.family, 10))
        # The wheel scrolls the dialog, never the choice: passing over the sort order would search on every notch.
        field.bind("<MouseWheel>", lambda event: self._wheel_past(-1 if event.delta > 0 else 1))
        field.bind("<Button-4>", lambda _: self._wheel_past(-1))
        field.bind("<Button-5>", lambda _: self._wheel_past(1))
        return field

    def _wheel_past(self, direction):
        self.canvas.yview_scroll(direction, "units")
        return "break"

    def _entry(self, parent, variable, *, width=8):
        return ttk.Entry(parent, textvariable=variable, width=width, style=self.looks.entry(ground_of(parent)),
                         font=(self.family, 10))

    def _field(self, label, widget):
        self._label(widget.master, label, color=self.colors.muted, points=9).pack(anchor="w")
        widget.pack(fill="x", pady=(self.px(3), 0))

    def _league_link(self, header):
        """The league reads like a link in the quiet line under the brand ("Liga Runes of Aldur"); leagues rarely
        change, so a click opens a short menu."""
        px, muted = self.px, self.colors.muted
        self.league_dot = self._label(header, self.text("Liga", "League"), color=muted, points=9)
        self.league_dot.pack(side="left", padx=(0, px(5)))
        link = self.league_link = self._label(header, color=self.theme.accent, points=9)
        link.configure(cursor="hand2", takefocus=True)
        link.pack(side="left")
        link.bind("<Enter>", lambda _: link.configure(font=(self.family, 9, "underline")))
        link.bind("<Leave>", lambda _: link.configure(font=(self.family, 9)))
        link.bind("<Button-1>", self._choose_league)
        link.bind("<Return>", self._choose_league)
        link.bind("<space>", self._choose_league)
        self.league_entry = self._entry(header, self.league_draft, width=22)
        self.league_entry.bind("<Return>", lambda _: self._finish_league(True))
        self.league_entry.bind("<Escape>", lambda _: self._finish_league(False))
        self.league_entry.bind("<FocusOut>", lambda _: self._finish_league(True))
        self._watch(self.league, self._show_league)
        self._show_league()

    def _show_league(self, *_):
        self.league_link.configure(text=self.league.get() or self.text("Liga wählen", "Choose league"))

    def _league_menu(self):
        menu = _LeagueMenu(self.window, self.looks, max_rows=12)
        choices = self._league_choices()
        for name in choices:
            menu.add_command(label=name, command=lambda name=name: self._pick_league(name))
        menu.current = choices.index(self.league.get()) if self.league.get() in choices else None
        menu.add_separator()
        menu.add_command(label=self.text("Andere Liga eingeben …", "Enter another league …"), command=self._edit_league)
        return menu

    def _pick_league(self, name):
        self.league.set(name)
        self._league_changed()

    def _choose_league(self, _=None):
        menu = self._league_menu()
        link = self.league_link
        try:
            menu.tk_popup(link.winfo_rootx(), link.winfo_rooty() + link.winfo_height() + self.px(4))
        finally:
            menu.grab_release()
        return "break"

    def _edit_league(self):
        self.league_draft.set(self.league.get())
        self.league_link.pack_forget()
        self.league_entry.pack(side="left", after=self.league_dot)
        self.league_entry.focus_set()
        self.league_entry.select_range(0, "end")

    def _finish_league(self, keep):
        if not self.league_entry.winfo_manager():
            return "break"
        name = trade_league_name(self.league_draft.get())
        self.league_entry.pack_forget()
        self.league_link.pack(side="left", after=self.league_dot)
        if keep and name and name != self.league.get():
            self.league.set(name)
            self._league_changed()
        return "break"

    def _league_changed(self):
        self.league_touched = True
        self._remember_league(self.league.get())
        if self.listing and getattr(self, "results", None) is not None:
            self._invalidate_results()
            if self.market_quote is not None or self._exchange_item():
                # The price of the other league, or none: then the search button finds listings (currency says why
                # it has no price, _no_exchange_price).
                self._cancel_market()
                self.market_quote = None
                if not self._check_market():
                    self._draw_market()
                    self._market_alone(False)
                    self._offers_changed()

    def _item_import(self):
        px, colors = self.px, self.colors
        self.importbox = RoundCard(self.body, self.looks, fill=colors.card, ground=colors.shell, padx=16, pady=13)
        box = self.importbox.body
        self._label(box, self.text("Gegenstand aus dem Spiel", "Item from game"), bold=True).pack(anchor="w")
        well = RoundCard(box, self.looks, fill=colors.field, ground=colors.card, padx=8, pady=6)
        well.pack(fill="x", pady=(px(6), 0))
        self.paste = tk.Text(well.body, bg=colors.field, fg=colors.text, insertbackground=colors.text,
                             height=3, width=1, wrap="word", highlightthickness=0, bd=0, relief="flat",
                             selectbackground=mix_color(colors.field, colors.accent, .35),
                             selectforeground=colors.text, font=(self.family, 9), padx=0, pady=0)
        self.paste.pack(fill="x")
        self._button(box, self.text("Aus Zwischenablage einfügen", "Paste from clipboard"),
                     self._paste_item).pack(anchor="w", pady=(px(8), 0))
        self.import_message = self._label(box, color=colors.muted, points=9)
        self.import_message.pack(fill="x", pady=(px(6), 0))
        self._wrap(self.import_message)
        self.paste.bind("<<Modified>>", self._accept_item)
        self.paste.bind("<<Paste>>", self._paste_item)

    def _paste_item(self, _=None):
        try:
            raw = self.paste.clipboard_get()
        except tk.TclError:
            self.import_message.configure(text=self.text("Die Zwischenablage enthält keinen Itemtext.",
                                                           "There is no item text on the clipboard."))
        else:
            self.paste.delete("1.0", "end")
            self.paste.insert("1.0", raw)
        return "break"

    def _toggle_import(self):
        if self.importbox.winfo_manager():
            self.importbox.pack_forget()
            return
        self.import_message.configure(text=self.text("Item im Spiel mit Strg+C kopieren und hier mit Strg+V einfügen.",
                                                       "Copy the item in game and paste it here."))
        self.paste.delete("1.0", "end")
        self.paste.edit_modified(False)
        self.importbox.pack(fill="x", before=self.form, pady=(0, self.px(10)))
        self.paste.focus_set()

    def copy_missed(self):
        """The key in game copied no new item (HotteMaxx, 20.12.2026: at a vendor the game missed nine of ten
        copies). The window waits for one and says why; the clipboard still holds the item before."""
        if not self.importbox.winfo_manager():
            self._toggle_import()
        key = display_hotkey(str(getattr(self.app, "keys", {}).get(ITEM_CHECK_ACTION) or ""), self.language == "en")
        self.import_message.configure(text=self.text(
            f"Kein neues Item kopiert. Maus über das Item halten und {key or 'die Taste'} nochmal drücken. "
            "Die Zwischenablage enthält noch das vorige Item.",
            f"No new item copied. Hover the item and press {key or 'the key'} again. "
            "The clipboard still holds the previous item."))

    def _accept_item(self, _):
        if not self.paste.edit_modified():
            return
        self.paste.edit_modified(False)
        raw = self.paste.get("1.0", "end-1c").strip()
        if not raw:
            return
        gear = self._copied_gear(raw)
        listing = trade_item(gear) if gear else None
        if not listing:
            self.import_message.configure(text=self.text("Itemtext nicht erkannt. Kopiere das vollständige Item im Spiel.",
                                                           "Item text not recognized. Copy the full item in game."))
            return
        if self._elsewhere(raw, listing):
            return
        self._item_changed()
        # A new item from the game ends a what-if.
        self.whatif = None
        self.listing, self.gear, self.raw = listing, gear, raw
        self.selection = {}
        self.card = item_card(gear, self.language)
        if league := trade_league_name(listing.league):
            self.league.set(league)
        self.importbox.pack_forget()
        self._render_item()
        self.canvas.yview_moveto(0)

    def _item_changed(self):
        """A view notes the item it showed before the next one replaces it."""

    def _elsewhere(self, raw, listing):
        """True once the item went on to the view made for it: one that still hides a desecrated modifier to the
        detailed view, where its Well of Souls pool shows, one the market prices know to the market view. The
        detailed view keeps every item."""
        return False

    def load_item_text(self, raw):
        """Take an item the game just copied, as if it had been pasted, and search its price right away."""
        if not self.importbox.winfo_manager():
            self._toggle_import()
        self.paste.delete("1.0", "end")
        self.paste.insert("1.0", raw)
        self._accept_item(None)
        if self.window.winfo_exists() and not self.importbox.winfo_manager():
            self.search_on_open()

    def search_on_open(self, handover=None):
        """The search a copied item starts by itself. An item the market prices know (currency, runes, essences …)
        shows that price and spends no trade request. An item that still hides a desecrated modifier waits: hardly
        anyone sells one like that, and the search would spend a trade request. The Well of Souls pool shows what the
        item can get, the button searches. `handover` (from `handover()` of the view this one replaces) brings the
        listings of the same search along: then nothing is asked at GGG."""
        if self._take_over(handover):
            return
        if self._league_unsettled():
            # GGG's league list is on its way and may still replace the league (a saved league that ended with the
            # season). Searched before, the request went to the old league, was rejected (HTTP 400) and then
            # dropped by the switch, after every start of the Runbook (Fabi, 18.12.2026).
            self.open_search_waits = True
            self._status(self.text("Liga wird geprüft …", "Checking the league …"))
            return
        if not self._check_market():
            self._search_on_open()

    def _league_unsettled(self):
        """Whether GGG's league list, still loading, may yet choose the league: no league named by the item or
        picked by the player."""
        return (self.league_job is not None and not self.league_touched
                and not (self.listing is not None and self.listing.league))

    def _adopt_bounds(self, query):
        """Write a search's bounds into the checked rows it names; returns what they held, to undo it."""
        values = {record.get("id"): record.get("value") or {} for group in query.get("query", {}).get("stats", ())
                  for record in group.get("filters", ()) if isinstance(record, dict)}
        saved = []
        for controls in self.filter_rows:
            value = values.get(controls.modifier.id)
            if not isinstance(value, dict) or not controls.checked.get():
                continue
            saved.append((controls, controls.minimum.get(), controls.maximum.get(), controls.manual_bounds))
            self._write_bounds(controls, self._number(value.get("min")), self._number(value.get("max")))
            controls.manual_bounds = True
        return saved

    def handover(self):
        """The listings shown with the search that found them, for a view of the same item; None without."""
        if self.found_with is None or self.request_job is not None:
            return None
        return SimpleNamespace(criteria=self.found_with, offers=tuple(offer for offer, _, _ in self.offers),
                               rates=self.offer_rates, cursor=self.next_cursor)

    def _take_over(self, handover):
        """Show the listings another view found, if this view sends the very same search once it takes over that
        search's bounds (a bound the other view's tolerance or padlock set)."""
        if handover is None or not trade_league_name(self.league.get()):
            return False
        saved = self._adopt_bounds(handover.criteria[1])
        try:
            criteria = self._criteria()
        except ValueError:
            criteria = None
        if criteria != handover.criteria:
            for controls, lower, upper, manual in saved:
                self._write_bounds(controls, lower, upper)
                controls.manual_bounds = manual
            return False
        league, query = criteria
        self.trade_searched = True
        self._market_alone(False)
        self._query_changed()
        self.offer_rates = handover.rates
        self._publish_offers(TradeOfferPage(handover.offers, None), self._offer_levels(query),
                             query["query"].get("status", {}).get("option", ""))
        self.found_with = criteria
        self.next_cursor = handover.cursor
        if self.next_cursor and self.SHOW_MORE:
            self.more.pack(fill="x", pady=(self.px(5), 0))
        self._status("" if self.offers else self.text("Keine Angebote für diese Filter.",
                                                      "No listings match these filters."))
        return True

    def _search_on_open(self):
        if self.listing is not None and veiled_sides(self.listing):
            self._status(self.terms(
                "Das Item hat noch einen verborgenen entweihten Mod. Die Suche startet deshalb nicht von selbst: "
                "Wähle im Brunnen der Seelen die Mods, die es bekommen kann, und starte dann die Suche.",
                "Das Item hat noch einen verborgenen Desecrated Modifier. Die Suche startet deshalb nicht von selbst: "
                "Wähle im Well of Souls die Mods, die es bekommen kann, und starte dann die Suche.",
                "The item still hides a desecrated modifier, so the search does not start by itself: pick the "
                "modifiers it can get in the Well of Souls, then start the search."))
            return
        if str(self.search_button.cget("state")) != "disabled":
            self._search_offers(reason="Prüfung geöffnet")

    # ---- market prices

    def _market_key(self):
        """(lookup, key) of the item for the market prices: market_price_lookup and market_item_key, or None. A
        unique goes by its name, base and state (market_unique_key): poe.ninja's price without its rolls."""
        lookup = market_price_lookup(self.listing, self.raw)
        if lookup is None and not self._exceptional_unique() \
                and (unique := market_unique_key(self.listing)) is not None:
            return (self.listing.unique, None, 1), unique
        return lookup, market_item_key(*lookup[:2]) if lookup else None

    def _exceptional_unique(self):
        """Whether the item is a unique with a socket more than its base can have (market_exceptional). poe.ninja
        prices the usual copy: cephblub's Constricting Command with two sockets was worth about 100 Divine Orbs and
        showed a few Chaos Orbs (21.12.2026). Such a unique goes to GGG's Trade, by its sockets."""
        return self.listing is not None and bool(self.listing.unique) \
            and bool({"name", "sockets"} & set(market_exceptional(self.listing, self.raw or "")))

    def _exceptional_note(self):
        """Why an Exceptional unique has no poe.ninja price and what the search compares, "" for any other item."""
        if not self._exceptional_unique():
            return ""
        sockets = self.listing.sockets or 0
        return self.text(f"Außergewöhnlich: Mit {sockets} Sockeln ist dieses Unique oft viel mehr wert als der Preis "
                         f"von poe.ninja, der nur gewöhnliche Stücke kennt. Gesucht wird deshalb bei GGG, ab {sockets} "
                         "Sockeln.",
                         f"Exceptional: with {sockets} sockets this unique is often worth far more than poe.ninja's "
                         f"price of the usual copy. It is searched at GGG instead, with at least {sockets} sockets.")

    def _exchange_item(self):
        """Whether the item trades only at the Currency Exchange (exchange_only): GGG's Trade lists none."""
        return self.listing is not None and exchange_only(self._market_key()[1])

    def _check_market(self, tries=0, refresh=False):
        """Shows the market price of an item the market prices list by its name; False if there is none, so the
        Trade search runs as before. While the prices of the league still load, it waits up to MARKET_WAIT. An item
        of the Currency Exchange never goes on to that search: without a price it says why (_no_exchange_price).
        `refresh` asks the website again even in the pause the prices keep after a failed request."""
        market = getattr(self.app, "market", None)
        lookup, key = self._market_key()
        league = trade_league_name(self.league.get())
        exchange = exchange_only(key)
        if market is None or key is None or not league or not getattr(self.app, "website_enabled", True):
            return self._no_exchange_price() if exchange else False
        try:
            # Chaos Orbs need the league's currency prices beside the category's own.
            state = market.get(key[0], online=True, league=league, unit="Chaos Orb", refresh=refresh)
            if not refresh and state.snapshot is None and state.status != "loading":
                # No prices at all, as after a request that failed: the store waits minutes before it asks again,
                # across a restart too, and each check meanwhile went to the Trade search; a Divine Orb found
                # nothing there (Sadred, 20.12.2026). A check asks once more right away; MarketStore.get lets one
                # such request through every MANUAL_RETRY_SECONDS, longer than MARKET_WAIT.
                state = market.get(key[0], online=True, league=league, unit="Chaos Orb", refresh=True)
        except ValueError:
            return self._no_exchange_price() if exchange else False
        if quote := market_quote(state.snapshot, *key):
            # The snapshot finds the price history of the quote's category (MarketView).
            self.market_snapshot = state.snapshot
            self._show_market_quote(quote, lookup[2])
            return True
        if state.status == "loading" and tries < self.MARKET_WAIT // self.MARKET_POLL:
            self._status(self.text("Marktpreis wird geladen …", "Loading the market price …"))
            self.market_job = self.window.after(self.MARKET_POLL, lambda: self._retry_market(tries + 1))
            return True
        return self._no_exchange_price(state) if exchange else False

    def _no_exchange_price(self, state=None):
        """An item of the Currency Exchange without a market price: instead of the Trade search, which lists no
        currency and answered "Keine Angebote", the check says why there is no price and what helps. `state` holds
        the league's prices (MarketState), which may have come without this item, or why they did not come.
        Returns True: the check is handled."""
        snapshot = state.snapshot if state is not None else None
        problem = getattr(state, "problem", ()) or ()
        self._market_alone(True)
        button = getattr(self, "search_button", None)
        again = button.cget("text") if button is not None else self.text("Suchen", "Search")
        exchange = ("Währung wird nur im Währungstausch gehandelt, die Trade-Suche findet sie nicht.",
                    "Währung wird nur über die Currency Exchange gehandelt, die Trade-Suche findet sie nicht.",
                    "Currency trades only at the Currency Exchange; the Trade search does not find it.")
        if not getattr(self.app, "website_enabled", True):
            reason = ("Kein Kurs: Website-Inhalte sind in den Optionen ausgeschaltet, und nur sie bringen die Kurse.",
                      "Kein Kurs: Website-Inhalte sind in den Optionen ausgeschaltet, und nur sie bringen die Kurse.",
                      "No rate: website content is turned off in settings, and only it brings the rates.")
            retry = ("", "", "")
        elif not trade_league_name(self.league.get()):
            reason = ("Kein Kurs: Wähle oben eine Liga.",) * 2 + ("No rate: pick a league above.",)
            retry = ("", "", "")
        elif snapshot is None:
            why = (f" ({problem[0]})", f" ({problem[1]})") if problem else ("", "")
            reason = (f"Gerade kein Kurs: Die Marktpreise der Website kamen nicht an{why[0]}.",) * 2 + (
                f"No rate right now: the website's market prices did not arrive{why[1]}.",)
            retry = (f"„{again}“ lädt sie noch einmal.",) * 2 + (f"“{again}” loads them once more.",)
        else:
            reason = ("Kein Kurs: Die Marktpreise dieser Liga nennen dafür keinen.",) * 2 + (
                "No rate: the market prices of this league name none for it.",)
            retry = ("", "", "")
        self._status(" ".join(filter(None, (self.terms(*reason), self.terms(*exchange), self.terms(*retry)))))
        return True

    def _retry_market(self, tries):
        self.market_job = None
        if not self._check_market(tries):
            self._search_on_open()

    def _cancel_market(self):
        if self.market_job is not None:
            self.window.after_cancel(self.market_job)
            self.market_job = None

    def _show_market_quote(self, quote, stack):
        self.market_quote = (quote, stack)
        # An item the catalogue has no picture for, such as a lineage gem, wears the market's (Fabi, 20.12.2026:
        # Vruun's Aftermath showed its picture only in the chip of "Preis in [Divine]").
        self._header_picture(market_art(quote.row))
        self._draw_market()
        self._market_alone(not self.trade_searched)
        self._offers_changed()
        if self.listing is not None and self.listing.unique:
            # poe.ninja prices a unique as most copies sell, its rolls aside (feedback, 21.12.2026).
            self._status(self.text("Marktpreis dieses Uniques von poe.ninja, ohne seine Würfe. Gute Würfe sind oft mehr "
                                   "wert: Der Knopf unten sucht nach ihnen bei GGG.",
                                   "poe.ninja's market price of this unique, its rolls aside. Good rolls are often "
                                   "worth more: the button below searches GGG by them."))
        else:
            self._status(self.text("Preis aus den Marktpreisen von poe.ninja. Angebote bei GGG sucht der Knopf unten.",
                                   "Price from poe.ninja's market prices. The button below searches GGG's listings."))
        self._market_shown()

    def _market_shown(self):
        """A view reacts to a market price that came instead of listings (the notice counts down)."""

    @contextmanager
    def _filter_part(self, parent):
        """Notes what the block adds to `parent` as part of the search set-up: modifiers, filters, tolerance."""
        before = set(parent.winfo_children())
        yield
        self.filter_parts.extend(child for child in parent.winfo_children() if child not in before)

    def _market_alone(self, alone):
        """While the market price stands alone, the modifiers and filters step aside and the window takes the
        height of what is left: no one needs them for a price the market lists. A Trade search brings them back."""
        if alone and not self.hidden_parts:
            shown = [part for part in self.filter_parts if part.winfo_exists() and part.winfo_manager()]
            # Each part's neighbours as they stood before any of them stepped aside.
            neighbours = {part: part.nametowidget(part.winfo_parent()).pack_slaves() for part in shown
                          if part.winfo_manager() == "pack"}
            for part in shown:
                if part in neighbours:
                    self.hidden_parts.append((part, part.pack_info(), neighbours[part]))
                    part.pack_forget()
                else:
                    self.hidden_parts.append((part, None, ()))
                    part.grid_remove()
            if self.hidden_parts:
                self._fit_to_content()
        elif not alone and self.hidden_parts:
            hidden, self.hidden_parts = self.hidden_parts, []
            for part, info, neighbours in hidden:
                if not part.winfo_exists():
                    continue
                if info is None:
                    part.grid()
                    continue
                info = {key: value for key, value in info.items() if key != "in"}
                # Back in its place: after the nearest neighbour above that shows, else before the one below.
                index = neighbours.index(part)
                above = [item for item in neighbours[:index] if item.winfo_exists() and item.winfo_manager() == "pack"]
                below = [item for item in neighbours[index + 1:]
                         if item.winfo_exists() and item.winfo_manager() == "pack"]
                if above:
                    part.pack(after=above[-1], **info)
                elif below:
                    part.pack(before=below[0], **info)
                else:
                    part.pack(**info)

    @contextmanager
    def _one_fit(self):
        """One fit of the window for everything the block changes: no size in between shows on screen."""
        self.fit_paused += 1
        try:
            yield
        finally:
            self.fit_paused -= 1
            if not self.fit_paused and self.fit_pending:
                self.fit_pending = False
                if self.window.winfo_exists():
                    self._fit_to_content()

    def _fit_to_content(self):
        """Shrinks the window to its content, where `_fit_height` only grows it; a window the player has not moved
        stays in the middle."""
        if self.fit_paused:
            self.fit_pending = True
            return
        # The window's own growth (_fit_height, queued by each Configure of the content) waits while the content is
        # measured here: the idle tasks below would run it, and the window would grow in steps past its size before
        # this sets it once (brunnen-herz found it in the Well's window, round 2 of the night run 19.12.2026).
        fitting, self.fitting = self.fitting, True
        try:
            self._fit_now()
        finally:
            self.fitting = fitting

    def _fit_now(self):
        window, px = self.window, self.px
        window.update_idletasks()
        self.canvas.configure(height=max(1, self.body.winfo_reqheight()))
        window.update_idletasks()
        _, top, _, bottom = self._work_area(window)
        # A window not on screen yet opens at the height _show would give it (a view may ask for more).
        content = self.content.winfo_reqheight()
        height = min(content if self.shown else self._opening_height(content), max(1, bottom - top - px(52)))
        # A window not on screen yet has no size to read: the width _show gave it (its content may have narrowed
        # since, beside a scrollbar it no longer needs).
        width = window.winfo_width() if window.winfo_ismapped() else self.open_width or int(float(
            self.canvas.itemcget(self.contents, "width"))) + 2
        window.minsize(min(px(420), width), min(px(305), height))
        if self.centered_at is not None:
            x, y = self.centered_at[0], self._centered_top(top, bottom, height)
            self.centered_at = (x, y)
            self._place_content(x, y, width, height)
        elif window.winfo_ismapped():
            place_window(window, *window_origin(window), width, height)
        else:
            window.geometry(f"{width}x{height}")

    # Whether the note names poe.ninja and the age of every price; False names only a price older than
    # MARKET_STALE (the market view, Fabi 18.12.2026: poe.ninja's prices are about an hour old anyway).
    MARKET_SOURCE = True
    MARKET_STALE = 3 * 3600

    def _market_parts(self):
        """["poe.ninja", "vor 12 Min."], without MARKET_SOURCE only the age of an old price, and "zuletzt gehandelt".
        The currency stands beside the price as its picture, never as a word next to it (Fabi, 20.12.2026)."""
        quote = self.market_quote[0]
        parts = ["poe.ninja"] if self.MARKET_SOURCE else []
        old = datetime.now(timezone.utc).timestamp() - quote.timestamp > self.MARKET_STALE
        if (self.MARKET_SOURCE or old) and (age := listing_age(
                datetime.fromtimestamp(quote.timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), self.language)):
            parts.append(age)
        if quote.row.historical:
            parts.append(self.text("zuletzt gehandelt", "last traded"))
        return parts

    def _market_note(self, *, short=False):
        """"poe.ninja · vor 12 Min." and, for a stack, its value: "3 Stück: 3,6"."""
        quote, stack = self.market_quote
        unit = unit_label(quote.unit, self.language)
        if short:
            return self.text("Marktpreis", "Market price")
        parts = self._market_parts()
        if stack > 1:
            total = price_text(quote.value * stack, self.language, quote.unit)
            parts.append(self.text(f"{stack} Stück: {total}", f"{stack} in stack: {total}"))
        if 0 < quote.value < 1 and stacks(quote.row.name, quote.category):
            # Worth less than one orb: how many of it one orb buys reads better than 0.013.
            count = round(1 / quote.value)
            parts.append(self.text(f"{count} Stück je {unit}", f"{count} per {unit}"))
        return " · ".join(parts)

    def _draw_market(self):
        """The market price above the listings, in a view without a price line of its own."""
        box = getattr(self, "market_box", None)
        if box is None or not box.winfo_exists():
            return
        for child in box.winfo_children():
            child.destroy()
        if self.market_quote is None or getattr(self, "price_big", None) is not None:
            box.pack_forget()
            return
        px, quote = self.px, self.market_quote[0]
        row = tk.Frame(box, bg=self.panel)
        row.pack(fill="x")
        row.columnconfigure(1, weight=1)
        if art := build_icon(row, market_art(quote.row), px(30)):
            picture = tk.Label(row, image=art, bg=self.panel, bd=0)
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(9)))
        self._label(row, self.text("Marktpreis", "Market price"), bold=True).grid(row=0, column=1, sticky="w")
        note = self.market_note = self._label(row, self._market_note(), color=self.colors.muted, points=9)
        note.grid(row=1, column=1, sticky="ew")
        self._wrap(note)
        price = self.market_price = self._label(row, price_text(quote.value, self.language, quote.unit), bold=True,
                                                points=13)
        if unit := build_icon(row, market_unit_art(quote.unit), px(22)):
            price.configure(image=unit, compound="right", padx=px(4))
            price.image = unit
        price.grid(row=0, column=2, rowspan=2, sticky="e", padx=(px(8), 0))
        box.pack(fill="x", before=self.results, pady=(0, px(8)))

    @staticmethod
    def _copied_gear(raw):
        raw = raw.strip().lstrip("\ufeff").strip()
        if not raw or len(raw) > 32000 or not RARITY_HEADER.search(raw):
            return None
        return _pob_item(SimpleNamespace(text=raw))

    def _render_item(self):
        # Packed before the brand: in a window too narrow for both the button keeps its room, the brand gives way.
        self.change_item.pack(side="right", before=self.brand)
        self._fit_brand()
        self.generation += 1
        self._cancel_market()
        self.market_quote = None
        self.filter_parts = []
        self.hidden_parts = []
        self.trade_searched = False
        self._close_preview()
        for child in self.form.winfo_children():
            child.destroy()
        for child in self.actions.winfo_children():
            child.destroy()
        self.filter_rows.clear()
        self.open_bounds = None
        self.affix_sections = None
        self.more_summary = None
        self.unit_buttons = {}
        self.price_box = self.limits = None
        self.count = self.title_label = None
        self.offers.clear()
        self.seen_offers = set()
        self.next_cursor = None
        self.base_values = market_trade_bases(self.listing, self.language)
        self.availability = tk.StringVar(self.window, value=self._choice_label(self.STATUSES[0]))
        # A unique whose name the catalogue does not know (unidentified, new in a patch) searches its base as unique.
        rarity = {"relic": "unique"}.get(self.listing.rarity, self.listing.rarity)
        rarity = rarity if rarity in ("normal", "magic", "rare", "unique") else "nonunique"
        self.rarity = tk.StringVar(self.window, value=self._choice_label(dict((row[0], row) for row in self.RARITIES)[rarity]))
        self.listed = tk.StringVar(self.window, value=self._choice_label(self.LISTED[0]))
        self.tolerance = tk.StringVar(self.window, value=DEFAULT_TOLERANCE)
        self.currency = ""
        self.price_minimum = tk.StringVar(self.window)
        self.price_maximum = tk.StringVar(self.window)
        self.price_order = tk.StringVar(self.window, value=self.text("Günstigste zuerst", "Cheapest first"))
        self._filter_state()
        self._build_controls()
        self._compose()
        self._refresh_filters()
        self._summarize_more_filters()
        # Starts loading the league's exchange rates while the player picks filters.
        self._exchange_rates(trade_league_name(self.league.get()))
        self._watch(self.tolerance, self._update_tolerance)
        for variable in (self.price_minimum, self.price_maximum, self.price_order, self.availability, self.listed,
                         self.base_choice):
            self._watch(variable, self._query_changed)
        self._watch(self.rarity, self._rarity_changed)

    def _compose(self):
        """The detailed view: item and modifiers, the folded further filters, then the listings."""
        item = self._card(self.form)
        self._item_header(item.body)
        with self._filter_part(item.body):
            self._filters(item.body)
        more = self._card(self.form)
        self.filter_parts.append(more)
        self._more_filters(more.body)
        self._offer_panel(self._card(self.form, pady=(0, 0)).body)
        self._footer()

    def _choice_label(self, choice):
        # Rarities are the game's names: Hybrid writes them in English, "Beliebig" stays a German word (19.12.2026).
        if choice in self.RARITIES and choice[0] != "nonunique":
            return self.terms(choice[1], choice[2], choice[2])
        return self.text(choice[1], choice[2])

    def _choice_key(self, choices, variable):
        label = variable.get()
        return next((choice[0] for choice in choices if label in choice[1:]), choices[0][0])

    def _rarity_key(self):
        return "" if self.listing.unique else self._choice_key(self.RARITIES, self.rarity)

    def _title_color(self):
        rarity = self._rarity_key()
        return rarity_color(rarity if rarity in ("normal", "magic", "rare", "unique") else self.listing.rarity or "normal")

    def _rarity_changed(self, *_):
        if self.title_label is not None:
            self.title_label.configure(fg=self._title_color())
        self._render_empty_slots()
        self._query_changed()

    def _item_title(self):
        card = self.card
        title = card.base if card and card.base else self.listing.base
        if self.listing.unique and card and card.title and card.title != title:
            title = f"{card.title} · {title}"
        return title

    def _item_header(self, parent, *, tolerance=True, icon=46, points=16):
        px = self.px
        hero = tk.Frame(parent, bg=self.panel)
        hero.pack(fill="x", pady=(0, px(8)))
        upper = tk.Frame(hero, bg=self.panel)
        upper.pack(fill="x")
        upper.columnconfigure(1, weight=1)
        card = self.card
        self.header_upper, self.header_icon, self.header_picture = upper, icon, None
        if card and card.icon:
            self._header_picture(card.icon)
        heading = self.title_label = self._label(upper, self._item_title(), points=points)
        heading.configure(fg=self._title_color(), font=(self.heading_family, points, "bold"))
        heading.grid(row=0, column=1, sticky="ew")
        self._wrap(heading)
        self._item_traits(upper)
        self._whatif_header(upper)
        if tolerance:
            # The tolerance applies to every selected modifier; it sits beside the name as in the website's price
            # check.
            cell = tk.Frame(upper, bg=self.panel)
            cell.grid(row=0, column=2, sticky="e", padx=(px(12), 0))
            self._field(self.text("Toleranz ± %", "Tolerance ± %"), self._entry(cell, self.tolerance, width=6))
            self.filter_parts.append(cell)
        return hero

    def _header_picture(self, ref):
        """The item's picture beside its name, free on the card without a frame (Fabi, 18.12.2026)."""
        upper = getattr(self, "header_upper", None)
        if upper is None or not upper.winfo_exists() or getattr(self, "header_picture", None) is not None:
            return
        if art := build_icon(upper, ref, self.px(self.header_icon), limit=160):
            picture = tk.Label(upper, bg=upper.cget("bg"), image=art, bd=0, padx=0, pady=0, highlightthickness=0)
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, self.px(12)))
            self.header_picture = picture

    def _item_traits(self, parent):
        """Rune sockets as the game draws them, with the socketed art, and the item's quality."""
        px = self.px
        sockets, quality = market_sockets(self.listing), self.listing.quality
        self.socket_images = []
        if not sockets and not quality:
            return
        strip = self.traits_strip = tk.Frame(parent, bg=self.panel, cursor="hand2")
        strip.grid(row=1, column=1, sticky="w", pady=(px(4), 0))
        ring = mix_color(self.theme.accent, self.colors.muted, .45)
        for art in sockets:
            image = socket_icon(strip, art, px(self.SOCKET_ICON), ring=ring,
                                hollow=mix_color(self.field, "#000000", .55), rim=self.SOCKET_RIM,
                                art=self.SOCKET_ART)
            if image is None:
                continue
            picture = tk.Label(strip, image=image, bg=self.panel, bd=0, padx=0, pady=0, cursor="hand2")
            picture.image = image
            picture.pack(side="left", padx=(0, px(3)))
            self.socket_images.append(picture)
        parts = []
        if sockets:
            filled = sum(art != "" for art in sockets)
            parts.append(self.text(f"{len(sockets)} Sockel" + (f", {filled} belegt" if filled else ""),
                                   f"{len(sockets)} socket{'s' if len(sockets) != 1 else ''}"
                                   + (f", {filled} filled" if filled else "")))
        if quality:
            parts.append(self.text(f"Qualität +{quality} %", f"Quality +{quality}%"))
        self.traits_label = self._label(strip, " · ".join(parts), color=self.colors.muted, points=self.TRAIT_POINTS)
        self.traits_label.configure(cursor="hand2")
        self.traits_label.pack(side="left", padx=(px(4) if self.socket_images else 0, 0))
        # A click opens the socket and quality filters below.
        for widget in (strip, *strip.winfo_children()):
            widget.bind("<Button-1>", lambda _: self._open_traits())

    def _open_traits(self):
        self._reveal_filters()

    def _reveal_filters(self):
        """Open the further filters and bring them into view: a click on sockets or quality goes there."""
        if self.more_summary is None:
            return
        if not self.more_shown:
            self._toggle_more_filters()
        self.window.update_idletasks()
        offset = self.more_bar.winfo_rooty() - self.body.winfo_rooty()
        self.canvas.yview_moveto(max(0.0, offset / max(1, self.body.winfo_height())))

    def _filter_state(self):
        """Base, rarity, levels, sockets, quality and item states as search state; the widgets for them appear
        when the further filters open."""
        if self.listing.unique:
            # A unique is searched by its name; its rarity stays as it is.
            self.rarity.set(self.text("Relikt", "Relic") if self.listing.rarity == "relic"
                            else self.text("Einzigartig", "Unique"))
        self.initial_rarity = self.rarity.get()
        self.base_choice = tk.StringVar(self.window, value=self.base_values[0][1] if self.base_values else "")
        self.base_field = None
        self.detected_ranges = {}
        detected = {"item_level": self.listing.item_level, "required_level": self.listing.required_level}
        # Comparable listings: at least this item level, equippable no later than this item.
        self.level_filters = self._range_vars(self.LEVELS, detected, lower=("item_level",))
        if self.listing.rarity in BASE_RARITIES and self.listing.item_level and \
                (self.listing.category or "").startswith(BASE_LEVEL_CLASSES):
            # A base sells by base and item level: lower ones fetch less and stay out of the comparison.
            self.level_filters["item_level"][0].set(True)
        detected = {"sockets": self.listing.sockets, "quality": self.listing.quality}
        self.trait_filters = self._range_vars(self.TRAITS, detected, lower=("sockets", "quality"))
        if self.listing.sockets and self._sockets_price():
            # At least as many sockets: fewer fetch less and stay out of the comparison.
            self.trait_filters["sockets"][0].set(True)
        # Sanctified or fractured, only when the item says so; checked, the search keeps to that state.
        self.state_filters = {key: tk.BooleanVar(self.window, value=True) for key, _, _ in self.STATES
                              if key in self.listing.states and key not in CORRUPTION_STATES}
        # A corrupted item compares with corrupted listings, any other with uncorrupted ones; checked, with both.
        self.corrupted_item = any(state in CORRUPTION_STATES for state in self.listing.states)
        self.both_corruptions = tk.BooleanVar(self.window, value=False)
        self.corruption_toggle = None
        self.more_shown = False
        self.more_box = None

    def _sockets_price(self):
        """Whether the sockets make the price: a base (normal or magic gear) sells by its sockets, and an Exceptional
        item by the sockets it has beyond its base's. Fabi (18.12.2026): an Exceptional Trarthan Cannon with three
        sockets came out at 1 Exalted without the filter, at 18-20 with "Sockel (3)" checked."""
        if self.listing.unique:
            return self._exceptional_unique()
        if self.listing.rarity in BASE_RARITIES and (self.listing.category or "").startswith(BASE_LEVEL_CLASSES):
            return True
        # "Exceptional <base>" (ClientStrings ExceptionalItem) in the name or base line, or a rare with a socket more
        # than its class can have: Fabi's Tasalian Focus with two (20.12.2026) carried no such word.
        return bool({"name", "sockets"} & set(market_exceptional(self.listing, self.raw)))

    def _base_value(self):
        labels = [label for _, label in self.base_values]
        index = labels.index(self.base_choice.get()) if self.base_choice.get() in labels else 0
        return self.base_values[index][0] if self.base_values else None

    def _corruption_check(self, parent):
        """"Auch verderbte" for an uncorrupted item, "Auch unverderbte" for a corrupted one; it stays in sight, as it
        decides which listings the price compares with."""
        label = (("Auch unverderbte", "Auch nicht Corrupted", "Also uncorrupted") if self.corrupted_item else
                 ("Auch verderbte", "Auch Corrupted", "Also corrupted"))
        color = self.CORRUPTED if self.corrupted_item else self.colors.muted
        self.corruption_toggle = ttk.Checkbutton(parent, text=self.terms(*label), variable=self.both_corruptions,
                                                 command=self._query_changed,
                                                 style=self._check(self.panel, color, points=9,
                                                                   bold=self.corrupted_item),
                                                 cursor="hand2", takefocus=False)
        return self.corruption_toggle

    def _corruption_shown(self):
        return self.corruption_toggle is not None and self.corruption_toggle.winfo_exists()

    def _corruption_scope(self):
        """"unverderbt", "verderbt" or both: which listings the price compares with."""
        if self.both_corruptions.get():
            return self.text("verderbt und unverderbt", "corrupted or not")
        return self.text("verderbt", "corrupted") if self.corrupted_item else self.text("unverderbt", "uncorrupted")

    def _corruption_note(self):
        """The scope where it is not the default: an uncorrupted item compares with uncorrupted listings without
        saying so; "verderbt" or both are said (Fabi, 18.12.2026). The further filters still set it."""
        if not self.corrupted_item and not self.both_corruptions.get():
            return ""
        return self._corruption_scope()

    def _item_states(self, parent):
        """Sanctified or fractured, only when the item says so; checked, the search keeps to the same state. The
        corruption check stands here, too, when the view has no bar for it."""
        px, theme = self.px, self.theme
        corruption = not self._corruption_shown()
        if not self.state_filters and not corruption:
            return
        badges = tk.Frame(parent, bg=self.panel)
        badges.pack(fill="x", pady=(px(2), 0))
        if corruption:
            self._corruption_check(badges).pack(side="left", padx=(0, px(14)))
        for key, german, english in self.STATES:
            if key not in self.state_filters:
                continue
            color = (theme.accent if key == "sanctified" else self.FRACTURED if key == "fractured_item" else
                     self.CORRUPTED)
            ttk.Checkbutton(badges, text=self.terms(german, english, english), variable=self.state_filters[key],
                            command=self._query_changed,
                            style=self._check(self.panel, color, points=9, bold=True), cursor="hand2",
                            takefocus=False).pack(side="left", padx=(0, px(14)))

    def _more_filters(self, parent, *, prices=False, tolerance=False):
        """Base, rarity, status, listing age, levels and item state stay folded, as in the website's price check.
        `prices` adds currency, order and price limits to the fold, `tolerance` the tolerance field; their
        widgets appear on the first opening."""
        px = self.px
        bar = tk.Frame(parent, bg=self.panel)
        bar.pack(fill="x")
        self.more_toggle = ttk.Button(bar, command=self._toggle_more_filters, style=self._link(self.panel),
                                      cursor="hand2", takefocus=False)
        self.more_toggle.pack(side="left")
        self._corruption_check(bar).pack(side="right", padx=(px(10), 0))
        self.more_summary = self._label(bar, color=self.colors.muted, points=9)
        self.more_summary.pack(side="left", fill="x", expand=True, padx=(px(10), 0))
        self._wrap(self.more_summary)
        self.more_bar = bar
        self.more_parent = parent
        self.more_extras = (prices, tolerance)
        self.more_box = None
        self._show_more_filters(False)

    def _fill_more_filters(self, box):
        px = self.px
        prices, tolerance = self.more_extras
        if tolerance or (prices and len(self.base_values) > 1):
            top = tk.Frame(box, bg=self.panel)
            top.pack(fill="x", pady=(px(10), 0))
            if tolerance:
                cell = tk.Frame(top, bg=self.panel)
                cell.pack(side="left", padx=(0, px(10)))
                self._field(self.text("Toleranz ± %", "Tolerance ± %"), self._entry(cell, self.tolerance, width=6))
            if len(self.base_values) > 1:
                cell = tk.Frame(top, bg=self.panel)
                cell.pack(side="left", fill="x", expand=True)
                self._base_combo(cell)
        elif len(self.base_values) > 1:
            cell = tk.Frame(box, bg=self.panel)
            cell.pack(fill="x", pady=(px(10), 0))
            self._base_combo(cell)
        self._scope(box)
        # Levels, sockets and quality side by side; a narrow window wraps them into two rows.
        ranges = self.range_row = FlowRow(box, bg=self.panel, gap=px(10), distribute=True, max_columns=4,
                                          balance=True)
        ranges.pack(fill="x", pady=(0, px(8)))
        self._draw_ranges(ranges, self.LEVELS, self.level_filters)
        self._draw_ranges(ranges, self.TRAITS, self.trait_filters)
        self._item_states(box)
        if prices:
            self._price_controls(box)

    def _base_combo(self, cell):
        self.base_field = self._combo(cell, tuple(label for _, label in self.base_values), variable=self.base_choice,
                                      width=19)
        self._field(self.text("Basis", "Base"), self.base_field)

    def _show_more_filters(self, shown):
        self.more_shown = shown
        caption = self.text(*self.MORE_CAPTION)
        self.more_toggle.configure(text=f"{caption}  {'▾' if shown else '▸'}")
        if shown:
            if self.more_box is None:
                self.more_box = tk.Frame(self.more_parent, bg=self.panel)
                self._fill_more_filters(self.more_box)
            self.more_box.pack(fill="x", after=self.more_bar)
        elif self.more_box is not None:
            self.more_box.pack_forget()
        self._summarize_more_filters()

    def _toggle_more_filters(self):
        self._show_more_filters(not self.more_shown)

    def _more_filter_parts(self):
        """The filters besides the modifiers that still narrow the search."""
        parts = []
        if self._base_value():
            parts.append(self.base_choice.get())
        if not self.listing.unique and self.rarity.get() != self.initial_rarity:
            parts.append(self.rarity.get())
        if self._choice_key(self.STATUSES, self.availability) != self.STATUSES[0][0]:
            parts.append(self.availability.get())
        if self._choice_key(self.LISTED, self.listed):
            parts.append(self.listed.get())
        for choices, ranges in ((self.LEVELS, self.level_filters), (self.TRAITS, self.trait_filters)):
            for key, german, english in choices:
                checked, lower, upper = ranges[key]
                if checked.get():
                    bounds = f"{lower.get().strip() or '…'}–{upper.get().strip() or '…'}"
                    parts.append(f"{self.text(german, english)} {bounds}")
        parts.extend(self.terms(german, english, english) for key, german, english in self.STATES
                     if key in self.state_filters and self.state_filters[key].get())
        return parts

    def _summarize_more_filters(self):
        """While folded, the bar names the filters that still narrow the search."""
        summary = getattr(self, "more_summary", None)
        if summary is None:
            return
        summary.configure(text="" if self.more_shown else " · ".join(self._more_filter_parts()))

    def _scope(self, parent):
        px = self.px
        scope = tk.Frame(parent, bg=self.panel)
        scope.pack(fill="x", pady=(px(10), px(10)))
        for column, label in enumerate((self.text("Seltenheit", "Rarity"), "Status",
                                        self.text("Gelistet", "Listed"))):
            scope.columnconfigure(column, weight=1, uniform="scope")
            cell = tk.Frame(scope, bg=self.panel)
            cell.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else px(10), 0))
            if column == 0:
                if self.listing.unique:
                    fixed = self.rarity.get()
                    widget = self.rarity_field = self._combo(cell, (fixed,), variable=self.rarity, width=12)
                    widget.configure(state="disabled")
                else:
                    widget = self.rarity_field = self._combo(cell, tuple(map(self._choice_label, self.RARITIES)),
                                                             variable=self.rarity, width=12)
            elif column == 1:
                widget = self._combo(cell, tuple(map(self._choice_label, self.STATUSES)),
                                     variable=self.availability, width=16)
            else:
                widget = self._combo(cell, tuple(map(self._choice_label, self.LISTED)), variable=self.listed,
                                     width=16)
            self._field(label, widget)

    LEVELS = (("item_level", "Gegenstandsstufe", "Item level"),
              ("required_level", "Benötigte Stufe", "Required level"))

    def _range_vars(self, choices, detected, *, lower):
        """A checked state with Min and Max per choice, prefilled from the item: `lower` keys as minimum, others as
        maximum; each range filters the search once it is turned on or edited. {key: (checked, minimum, maximum)}."""
        filters = {}
        self.detected_ranges.update(detected)
        for key, _, _ in choices:
            value = detected[key]
            checked = tk.BooleanVar(self.window, value=False)
            minimum = tk.StringVar(self.window, value=str(value) if value and key in lower else "")
            maximum = tk.StringVar(self.window, value=str(value) if value and key not in lower else "")
            for variable in (minimum, maximum):
                self._watch(variable, lambda *_, checked=checked: self._level_edited(checked))
            filters[key] = (checked, minimum, maximum)
        return filters

    def _draw_ranges(self, parent, choices, filters):
        """A checkbox with Min and Max per choice; the caption names the item's own value in brackets."""
        px = self.px
        for key, german, english in choices:
            tile = tk.Frame(parent, bg=self.panel)
            value = self.detected_ranges.get(key)
            shown = self.text(f"{value} %", f"{value}%") if key == "quality" and value else value
            caption = self.text(german, english) + (f" ({shown})" if value else "")
            checked, minimum, maximum = filters[key]
            ttk.Checkbutton(tile, text=caption, variable=checked, command=self._query_changed,
                            style=self._check(self.panel, points=9), cursor="hand2",
                            takefocus=False).pack(fill="x", pady=(0, px(3)))
            fields = tk.Frame(tile, bg=self.panel)
            fields.pack(fill="x")
            for label, variable in (("Min", minimum), ("Max", maximum)):
                cell = tk.Frame(fields, bg=self.panel)
                cell.pack(side="left", padx=(0, px(6)))
                self._field(label, self._entry(cell, variable, width=6))

    def _level_edited(self, checked):
        checked.set(True)
        self._query_changed()

    def _level_ranges(self):
        ranges = {key: (lower.get().strip(), upper.get().strip())
                  for key, (checked, lower, upper) in self.level_filters.items() if checked.get()}
        try:
            for levels in ranges.values():
                market_level_bounds(levels)
        except ValueError:
            raise ValueError(self.text("Stufen sind ganze Zahlen von 1 bis 100, Min nicht über Max.",
                                       "Levels are whole numbers from 1 to 100, with min not above max.")) from None
        traits = {key: (lower.get().strip(), upper.get().strip())
                  for key, (checked, lower, upper) in self.trait_filters.items() if checked.get()}
        try:
            market_level_bounds(traits.get("sockets"), 0, 6)
            market_level_bounds(traits.get("quality"), 0, 100)
        except ValueError:
            raise ValueError(self.text("Sockel sind ganze Zahlen von 0 bis 6, Qualität von 0 bis 100, Min nicht über Max.",
                                       "Sockets are whole numbers from 0 to 6, quality from 0 to 100, with min not "
                                       "above max.")) from None
        return {**ranges, **traits}

    def _league_choices(self):
        saved = (self.listing.league, self.previous_league, self.league.get())
        names = [name for value in saved if (name := trade_league_name(value))]
        return tuple(dict.fromkeys((*self.available, *names)))

    def _retire_previous_league(self):
        """The saved league gives way to the new season's league once GGG's live list is in: when the saved
        league has ended, or a new league leads the list since it was saved. Hardcore stays Hardcore."""
        previous, available = self.previous_league, self.available
        if not previous or not available or not trade_leagues.live:
            return None
        if previous in available and self.previous_season in ("", available[0]):
            return None
        self.previous_league = None
        hardcore = tuple(name for name in available if name.casefold().startswith(("hc ", "hardcore")))
        return hardcore[0] if hardcore and previous.casefold().startswith(("hc ", "hardcore")) else available[0]

    def _update_league_choices(self):
        self.available, pending = trade_leagues.snapshot()
        self.league_job = self.window.after(150, self._update_league_choices) if pending else None
        if pending:
            return
        season_league = self._retire_previous_league()
        item_league = self.listing.league if self.listing else None
        if not self.previous_league and not item_league and not self.league_touched and self.available:
            self.league.set(season_league or self.available[0])
            if self.listing:
                self._invalidate_results()
        if self.open_search_waits:
            self.open_search_waits = False
            self.search_on_open()


    def _build_controls(self):
        """The search state of every modifier of the item, in the order the rows list them."""
        rows = self.item_rows = market_default_filters(self.listing)
        self.affix_details = market_affix_details(self.listing)
        self.key_rows = market_key_rows(self.listing)
        # {rune line: (rune, whether it is the rune's first line)}; the first line names the rune.
        self.rune_lines = {line: (rune, index == 0) for rune in market_runes(self.listing)
                           for index, line in enumerate(rune.lines)}
        for row in rows:
            self._new_controls(row, side=self._section_of(row))
        # Computed from the item; created last, so the modifier rows keep their order. As in Exiled Exchange 2,
        # total elemental resistance, total life and total DPS start checked and stand in for their lines.
        preset = market_preselected_totals(self.listing)
        for row in market_map_filters(self.listing):
            self._new_controls(replace(row, selected=row.id in preset), side="map", tier="")
        # The DPS the weapon is compared by (physical, elemental or total) stands in for its damage lines.
        compared = market_dps_choice(self.listing)
        for row in market_weapon_filters(self.listing):
            covers = market_dps_covers(self.listing) if row.id == compared else ()
            controls = self._new_controls(replace(row, selected=row.id in preset), side="weapon", tier="",
                                          covers=covers)
            if controls.checked.get():
                self._stand_in(controls)
        # The armour piece's total Armour, Evasion or Energy Shield, whichever lines give it: checked, it takes the
        # place of those lines in the search.
        for row in market_defence_filters(self.listing):
            self._new_controls(replace(row, selected=row.id in preset), side="defence", tier="",
                               covers=market_defence_covers(self.listing, row.id))
        for total in market_pseudo_totals(self.listing):
            controls = self._new_controls(replace(total.row, selected=total.row.id in preset), side="pseudo",
                                          tier="pseudo", total=total)
            if controls.checked.get():
                self._stand_in(controls)
        self._check_rolls()
        # Opened from a smaller view: the modifiers stay as they were chosen there.
        for controls in self.filter_rows:
            if controls.modifier.id in self.selection:
                controls.checked.set(self.selection[controls.modifier.id])

    def _check_rolls(self):
        """A unique compares by its rolls in every view (Fabi, 18.12.2026): each line that rolls within a range is
        checked and searched from the own roll less the tolerance of its range, a top roll at exactly its value; a
        corrupted implicit is checked as well. Still one search: the lines are filters of it."""
        self.rolls, self.unique_choice = {}, None
        if not self.listing.unique:
            return
        from poe2_price_verdict import Selection, unique_search

        rolls, corrupted = unique_search(self.listing)
        if not rolls and not corrupted:
            return
        self.rolls, self.unique_choice = rolls, Selection(frozenset(rolls) | corrupted, frozenset(), {})
        for controls in self.filter_rows:
            if controls.modifier.id in self.unique_choice.checked:
                controls.checked.set(True)
            if (roll := rolls.get(controls.modifier.id)) is not None:
                controls.roll = roll.value
                self._set_bounds(controls)

    def selected_modifiers(self):
        return {controls.modifier.id: controls.checked.get() for controls in self.filter_rows}

    def _filters(self, parent, *, compact=False):
        """The modifier rows by section. `compact` leaves out the heading and the section captions: the tier
        column names each row's kind, and a view offers the free affixes in a fold of its own."""
        px = self.px
        self.section_headings = not compact
        if not compact:
            self._rule(parent, pady=(px(10), px(10)))
            heading = tk.Frame(parent, bg=self.panel)
            heading.pack(fill="x")
            self._label(heading, self.text("Modifikatoren", "Modifiers"), bold=True).pack(side="left")
            if not self.listing.unique:
                Switch(heading, self.looks, self.text("Leere Affixe einblenden", "Show empty affixes"),
                       self.show_empty, self._toggle_empty).pack(side="right")
        self.mod_box = tk.Frame(parent, bg=self.panel)
        self.mod_box.pack(fill="x", pady=(0 if compact else px(3), 0))
        self.affix_sections = {}
        self.item_caption = None
        if compact:
            # Below the totals, one caption over the item's own modifiers.
            self.item_caption = self._compact_caption(self.mod_box, self.text("Mods des Items", "Item modifiers"))
        for key, german, english in self.SECTIONS:
            section = tk.Frame(self.mod_box, bg=self.panel)
            if compact:
                # A small caption without divider names each computed group; the item's lines share one caption.
                section.heading = self._compact_caption(section, self.text(german, english))
                if key in self.COMPUTED:
                    section.heading.pack(fill="x")
            else:
                # Each group opens with a labelled divider; the implicit only below DPS or totals (_arrange_sections).
                section.heading = tk.Frame(section, bg=self.panel)
                self._rule(section.heading, pady=(px(7), px(5)))
                self._label(section.heading, self.text(german, english).upper(), bold=True, points=8,
                            color=self.colors.muted).pack(anchor="w", pady=(0, px(2)))
                if key != "implicit":
                    section.heading.pack(fill="x")
            section.rows = tk.Frame(section, bg=self.panel)
            section.rows.pack(fill="x")
            section.empty = tk.Frame(section, bg=self.panel)
            section.empty.pack(fill="x")
            self.affix_sections[key] = section
        computed = self.COMPUTED
        for controls in self.filter_rows:
            if controls.side not in computed:
                self._draw_row(controls, self.affix_sections[controls.side].rows)
        self.veiled_pools = {}
        for side in dict.fromkeys(veiled_sides(self.listing)):
            self._veiled_row(self.affix_sections[side.capitalize()].rows, side)
        for controls in self.filter_rows:
            if controls.side in computed:
                self._draw_row(controls, self.affix_sections[controls.side].rows)
        self._whatif_ghosts()
        self._render_empty_slots()
        self._refresh_filters()
        rows = self.item_rows
        # The placeholder of a hidden desecrated modifier has its own row above.
        count = market_trade_unmatched(self.listing) - len(veiled_sides(self.listing))
        if count:
            unknown = tk.Frame(parent, bg=self.panel)
            unknown.pack(fill="x", pady=(px(8), 0))
            content = tk.Frame(unknown, bg=self.panel)
            toggle = self._button(unknown, self.text(f"Ohne eindeutigen Handelsfilter ({count})",
                                                     f"No verified trade filter ({count})"),
                                  lambda: content.pack_forget() if content.winfo_manager() else content.pack(fill="x"))
            toggle.configure(image=self._caret(), compound="right")
            toggle.pack(anchor="w")
            matched = Counter(line for row in rows for line in market_row_lines(row))
            for _, line in self.listing.market_modifiers or ():
                if matched[line]:
                    matched[line] -= 1
                elif not veiled_side(line):
                    label = self._label(content, _display_line(line, self.language), points=9)
                    label.pack(fill="x")
                    self._wrap(label)

    def _section_of(self, row):
        return self.affix_details.get(row.id, ("other", ""))[0]

    def _compact_caption(self, parent, title):
        """A small caption of a compact view's group: "SUMMEN (PSEUDO)", "MODS DES ITEMS"."""
        caption = tk.Frame(parent, bg=self.panel)
        self._label(caption, title.upper(), bold=True, points=8, color=self.colors.muted).pack(
            side="left", pady=(self.px(6), self.px(2)))
        return caption

    def _covered_rows(self):
        """The item's unchecked lines that a checked total, DPS or defence stands in for, in the order of the rows."""
        covered = {ident for controls in self.filter_rows if controls.checked.get() for ident in controls.covers}
        return tuple(controls for controls in self.filter_rows
                     if controls.side not in self.COMPUTED and not controls.added and not controls.checked.get()
                     and controls.modifier.id in covered)

    def _mark_covered(self):
        """The lines a checked total, DPS or defence counts stay in the list, muted, with a small "in Σ enthalten"
        below their text: the search leaves them to the total. Checking one drops the total instead
        (_checked_changed), so nothing filters twice (Fabi, 18.12.2026; before, a compact view folded them away)."""
        if not self.affix_sections:
            return
        covered = {id(controls) for controls in self._covered_rows()}
        px = self.px
        for controls in self.filter_rows:
            caption = controls.caption
            if caption is None or not caption.winfo_exists() or controls.side in self.COMPUTED:
                continue
            inside = id(controls) in covered
            caption.configure(fg=self.colors.muted if inside else self.theme.text)
            tag = controls.covered_tag
            if inside and (tag is None or not tag.winfo_exists()):
                tag = controls.covered_tag = tk.Label(
                    controls.tile, text=self.text("in Σ enthalten", "counted in Σ"),
                    bg=mix_color(self.colors.muted, self.panel, .78), fg=self.colors.muted, bd=0, padx=px(5),
                    pady=0, font=(self.family, 7, "bold"), cursor="hand2")
                tag.bind("<Button-1>", lambda _, controls=controls: self._flip(controls))
            if tag is not None and tag.winfo_exists():
                if inside:
                    tag.grid(row=2, column=2, sticky="w", pady=(px(1), px(1)))
                else:
                    tag.grid_remove()

    def _tier_text(self, tier):
        muted = self.colors.muted
        if type(tier) is int:
            return f"T{tier}", self.theme.text
        if tier in self.TIERS:
            color = self.CORRUPTED if tier == "corrupted" else self.theme.accent if tier == "sanctified" else muted
            return self.terms(*self.TIERS[tier], self.TIERS[tier][1]), color
        return ("–" if tier is None else ""), muted

    def _row_start(self, tile, checked, tier, art=None, *, fractured=False):
        """Checkbox and tier column, shared by modifier rows and free slots so their texts line up.

        A rune row shows the rune's art in the tier column, a fractured modifier its tier in the fractured colour."""
        px = self.px
        tile.columnconfigure(1, minsize=px(42))
        tile.columnconfigure(2, weight=1)
        toggle = ttk.Checkbutton(tile, variable=checked, command=self._query_changed,
                                 style=self._check(self.panel, gap=False), cursor="hand2" if checked else "",
                                 state="normal" if checked else "disabled", takefocus=False)
        toggle.grid(row=0, column=0, sticky="w", pady=px(3))
        text, color = self._tier_text(tier)
        column = tk.Label(tile, text=text, anchor="w", bg=self.panel, fg=self.FRACTURED if fractured else color, bd=0, padx=0, pady=0,
                          font=(self.family, 9, "bold"))
        if art:
            column.configure(image=art, text="")
            column.image = art
        column.grid(row=0, column=1, sticky="w", padx=(px(5), px(4)))
        return toggle

    def _arrange_sections(self):
        above = computed = False
        caption = self.item_caption
        if caption is not None:
            caption.pack_forget()
        shown = [key for key, _, _ in self.SECTIONS
                 if self.affix_sections[key].rows.winfo_children() or self.affix_sections[key].empty.winfo_children()]
        # A compact view names its groups only where totals and the item's own lines meet.
        both = any(key in self.COMPUTED for key in shown) and any(key not in self.COMPUTED for key in shown)
        for key, _, _ in self.SECTIONS:
            section = self.affix_sections[key]
            section.pack_forget()
            if key in shown:
                if key == "implicit" and self.section_headings:
                    # Right below the heading the implicit needs no caption; below DPS or totals it does.
                    if above:
                        section.heading.pack(fill="x", before=section.rows)
                    else:
                        section.heading.pack_forget()
                if caption is not None:
                    if key in self.COMPUTED:
                        if both:
                            section.heading.pack(fill="x", before=section.rows)
                        else:
                            section.heading.pack_forget()
                    elif computed and both:
                        caption.pack(fill="x")
                        computed = False
                section.pack(fill="x")
                above = True
                computed = computed or key in self.COMPUTED

    def _toggle_empty(self):
        self._render_empty_slots()

    def _free_slots(self):
        """Free prefix and suffix slots up to the chosen rarity: {side: count}, only sides with affix choices."""
        rarity = self._rarity_key()
        limit = AFFIX_LIMITS.get(rarity, 3) if rarity else 0
        free = {}
        for side in ("Prefix", "Suffix"):
            # Advanced text names each affix: a hybrid of two lines takes one slot, rarity as prefix and suffix two.
            own = market_affix_slots(self.listing, side)
            if own is None:
                own = (sum(controls.side == side and not controls.added for controls in self.filter_rows)
                       + market_summed_slots(self.listing).count(side)
                       + veiled_sides(self.listing).count(side.casefold()))
            used = own + sum(controls.side == side and controls.added for controls in self.filter_rows)
            if market_affix_choices(self.listing, side, self.language):
                free[side] = max(0, limit - used)
        return free

    def _render_empty_slots(self):
        """Free prefix and suffix slots up to the chosen rarity, each ready for a modifier from the affix database."""
        if not self.affix_sections:
            return
        free = self._free_slots() if self.show_empty.get() else {}
        for side in ("Prefix", "Suffix"):
            box = self.affix_sections[side].empty
            for child in box.winfo_children():
                child.destroy()
            if free.get(side):
                choices = market_affix_choices(self.listing, side, self.language)
                for _ in range(free[side]):
                    self._empty_slot(box, side, choices)
            else:
                # Tk keeps the height of a frame's last packed slot: the gap of a filled slot stood below the new
                # modifier (VM, 20.12.2026).
                box.configure(height=1)
        self._arrange_sections()
        self._slots_changed()

    def _slots_changed(self):
        """A view names the free affixes in its fold."""

    def _empty_slot(self, parent, side, choices):
        px, theme = self.px, self.theme
        muted = self.colors.muted
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        self._row_start(tile, None, "")
        caption = self.text("Freies Präfix", "Open prefix") if side == "Prefix" else self.text("Freies Suffix", "Open suffix")
        self._label(tile, caption, color=muted).grid(row=0, column=2, sticky="w")
        labels = tuple(row.text for row in choices)
        hint = self.text("+ Mod hinzufügen …", "+ Add modifier …")
        field = holder.field = self._combo(tile, labels, width=38, readonly=False)
        field.set(hint)
        field.configure(foreground=muted)
        field.grid(row=0, column=3, columnspan=3, sticky="e")
        # Suggestions while typing; the arrow still lists every modifier of this side.
        hints = holder.hints = tk.Frame(tile, bg=self.field, highlightthickness=1,
                                        highlightbackground=self.looks.edge_soft(self.field))
        shown = SimpleNamespace(rows=(), index=0)

        def matching(text):
            words = text.casefold().split()
            rows = [row for row in choices if words and all(word in row.text.casefold() for word in words)]
            # Whole words first, then the shortest text: "leben" lists "+# zu maximalem Leben" before longer lines.
            return sorted(rows, key=lambda row: (sum(f" {word}" not in f" {row.text.casefold()}" for word in words),
                                                 len(row.text)))

        def mark(position):
            shown.index = position
            for index, label in enumerate(hints.winfo_children()):
                label.configure(bg=self.active if index == position else self.field)

        def show(rows):
            if not hints.winfo_exists():
                return
            for child in hints.winfo_children():
                child.destroy()
            shown.rows, shown.index = tuple(rows[:8]), 0
            if not shown.rows:
                hints.grid_remove()
                return
            for position, row in enumerate(shown.rows):
                label = tk.Label(hints, text=row.text, anchor="w", bg=self.field, fg=theme.text, bd=0,
                                 padx=px(7), pady=px(3), font=(self.family, 10), cursor="hand2")
                label.pack(fill="x")
                label.bind("<Button-1>", lambda _, row=row: choose(row))
                # Only a moving mouse marks a suggestion: the list opening under a resting pointer sends <Enter>
                # too, and Enter then took that row instead of the first (VM, 18.12.2026).
                label.bind("<Motion>", lambda _, position=position: mark(position))
            mark(0)
            hints.grid(row=1, column=3, columnspan=3, sticky="ew", pady=(px(2), 0))

        def choose(row):
            self.window.after_idle(lambda: self._add_affix(side, row))

        def focus_in(_):
            if field.get() == hint:
                field.set("")
                field.configure(foreground=theme.text)

        def focus_out(_):
            show(())
            if field.winfo_exists() and not field.get().strip():
                field.set(hint)
                field.configure(foreground=muted)

        def typed(event):
            if event.keysym not in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab"):
                show(matching(field.get()))

        def move(step):
            if not shown.rows:
                return None  # The combobox opens its full list instead.
            mark((shown.index + step) % len(shown.rows))
            return "break"

        def pick(_=None):
            text = field.get().strip()
            row = shown.rows[shown.index] if shown.rows else next(
                (row for row in choices if row.text == text), None) or next(iter(matching(text)), None)
            if row:
                choose(row)
            return "break"

        def close(_):
            if shown.rows:
                show(())
                return "break"
            return None

        field.bind("<FocusIn>", focus_in, add="+")
        field.bind("<FocusOut>", focus_out, add="+")
        field.bind("<KeyRelease>", typed, add="+")
        field.bind("<Down>", lambda _: move(1))
        field.bind("<Up>", lambda _: move(-1))
        field.bind("<Escape>", close)
        field.bind("<<ComboboxSelected>>", pick, add="+")
        field.bind("<Return>", pick, add="+")
        field.bind("<KP_Enter>", pick, add="+")

    def _veiled_row(self, parent, side):
        """A hidden desecrated modifier: the pool the Well of Souls draws its three offers from, likeliest first.

        The game shows the offers only in its own window, so they cannot be copied; the list can be narrowed by
        typing a word of an offer, and + takes a modifier over as a trade filter.
        """
        px, muted = self.px, self.colors.muted
        outlook = well_pool(self.listing, side, self.language)
        holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        self._row_start(tile, None, "")
        caption = (self.terms("Entweihtes Präfix", "Desecrated Prefix", "Desecrated prefix") if side == "prefix"
                   else self.terms("Entweihtes Suffix", "Desecrated Suffix", "Desecrated suffix"))
        self._label(tile, caption).grid(row=0, column=2, sticky="w")
        pool = tk.Frame(holder, bg=self.panel)
        self.veiled_pools[side] = state = SimpleNamespace(outlook=outlook, pool=pool, rows=[],
                                                          query=tk.StringVar(self.window))
        if not outlook:
            self._label(tile, self.text("Pool unbekannt", "Pool unknown"), color=muted,
                        points=9).grid(row=0, column=3, sticky="e")
            return

        def toggle():
            if pool.winfo_manager():
                pool.pack_forget()
            else:
                pool.pack(fill="x", pady=(px(2), px(6)))

        state.toggle = self._button(tile, self.terms(f"Brunnen der Seelen ({len(outlook)})",
                                                     f"Well of Souls ({len(outlook)})",
                                                     f"Well of Souls ({len(outlook)})"), toggle)
        state.toggle.configure(image=self._caret(), compound="right", padding=(px(8), px(2)))
        state.toggle.grid(row=0, column=3, sticky="e", padx=(px(6), 0))
        pool.pack(fill="x", pady=(px(2), px(6)))
        hint = self._label(pool, self.terms(
            "Der Brunnen bietet 3 dieser Mods an. % ist die Chance, unter den 3 Angeboten zu sein "
            "(normaler Knochen, ohne Omen). „Wichtig“: steht in der Runbook-Liste wichtiger Mods dieser "
            "Itemklasse, eine Faustregel ohne Marktprüfung. + übernimmt den Mod als Handelsfilter.",
            "Der Well of Souls bietet 3 dieser Mods an. % ist die Chance, unter den 3 Angeboten zu sein "
            "(normaler Knochen, ohne Omen). „Wichtig“: steht in der Runbook-Liste wichtiger Mods dieser "
            "Itemklasse, eine Faustregel ohne Marktprüfung. + übernimmt den Mod als Handelsfilter.",
            "The well offers 3 of these modifiers. % is the chance to be among the 3 offers "
            "(ordinary bone, no omen). “Key”: on the Runbook's list of key modifiers of this item class, a rule of "
            "thumb not checked on the market. + adds the modifier as a trade filter."), color=muted, points=9)
        hint.pack(fill="x")
        self._wrap(hint)
        search = tk.Frame(pool, bg=self.panel)
        search.pack(fill="x", pady=(px(4), px(2)))
        self._label(search, self.text("Angebot suchen", "Find an offer"), color=muted,
                    points=9).pack(side="left", padx=(0, px(6)))
        state.field = self._entry(search, state.query, width=28)
        state.field.pack(side="left", fill="x", expand=True)
        rows = tk.Frame(pool, bg=self.panel)
        rows.pack(fill="x")
        for entry in outlook:
            line = tk.Frame(rows, bg=self.panel)
            line.columnconfigure(1, weight=1)
            chance = entry["chance"]
            share = "?" if chance is None else "<1" if chance < .005 else f"{chance * 100:.0f}"
            unit = "" if chance is None else " %" if self.language != "en" else "%"
            tk.Label(line, text=share + unit, anchor="w", bg=self.panel, fg=self.theme.text, bd=0, padx=0, pady=0,
                     width=5, font=(self.family, 9, "bold")).grid(row=0, column=0, rowspan=2, sticky="nw")
            title = self._label(line, entry["label"], color=self.theme.accent if entry.get("desirable") else None)
            title.grid(row=0, column=1, sticky="ew", padx=(px(4), 0))
            self._wrap(title)
            self._tier_rows(line, entry)
            if entry["trade"]:
                add = self._button(line, "+", lambda row=entry["trade"]: self._add_affix(side.capitalize(), row))
                add.configure(width=0, padding=(px(8), px(2)))
                add.grid(row=0, column=2, rowspan=2, sticky="ne", padx=(px(6), 0))
                line.add = add
            line.pack(fill="x", pady=(px(3), 0))
            state.rows.append((line, entry))

        def narrow(*_):
            words = state.query.get().casefold().split()
            for line, _ in state.rows:
                line.pack_forget()
            for line, entry in state.rows:
                found = entry["search"] + (" wichtig key begehrt desirable" if entry.get("desirable") else "")
                if all(word in found for word in words):
                    line.pack(fill="x", pady=(px(3), 0))

        self._watch(state.query, narrow)

    def _tier_rows(self, line, entry):
        """The tiers of one offer: folded, the best reachable tier in its colour; a click opens the table of tier,
        value, item level and share, with the tiers the item level does not reach struck through (choice A)."""
        px, muted = self.px, self.colors.muted
        best, value, count, weakest = tier_summary(entry)
        folded = tk.Frame(line, bg=self.panel, cursor="hand2")
        folded.grid(row=1, column=1, sticky="ew", padx=(px(4), 0))
        parts = [("▸", muted, False)]
        if entry["desecrated"]:
            parts.append((self.terms("Entweiht ·", "Desecrated ·", "Desecrated ·"), muted, False))
        if entry.get("desirable"):
            # A rule of thumb, no claim about buyers: nobody checked that on the market (Fabi, 19.12.2026).
            parts.append((self.text("Wichtig ·", "Key ·"), self.theme.accent, False))
        parts += [(self.text("beste Stufe", "best tier"), muted, False),
                  (f"{best} {value}".rstrip(), tier_color(entry["tiers"][0]["t"]), True)]
        if count > 1:
            parts.append((self.text(f"· {count} Stufen bis {weakest}", f"· {count} tiers down to {weakest}"),
                          muted, False))
        if entry["chance"] is None:
            parts.append((self.text("· Gewicht unbekannt", "· weight unknown"), muted, False))
        labels = []
        for text, color, bold in parts:
            label = self._label(folded, text, color=color, points=9, bold=bold)
            label.configure(cursor="hand2")
            label.pack(side="left", padx=(0, px(4)))
            labels.append(label)
        table = tk.Frame(line, bg=self.panel)
        table.columnconfigure(4, weight=1)
        state = SimpleNamespace(every=False, folded=folded, table=table, caret=labels[0], cells=[])
        line.tiers = state

        def draw():
            # As in the draft Fabi picked (17.12.2026): a ruled table with the tier's colour as a strip before each
            # row, the share as a short bar, and the tiers above the item level dimmed and struck through.
            for child in table.winfo_children():
                child.destroy()
            text = self.theme.text
            rule, head_rule = mix_color(self.panel, text, .08), mix_color(self.panel, text, .16)
            dim, dim_strip = mix_color(self.panel, text, .34), mix_color(self.panel, text, .2)
            pad = (px(6), px(10))
            heads = (self.text("Stufe", "Tier"), self.text("Wert", "Value"),
                     self.text("ab Item-Stufe", "From item level"), self.text("Anteil", "Share"))
            state.cells = [[]]
            for column, head in enumerate(heads, start=1):
                label = self._label(table, head, color=muted, points=8, bold=True)
                label.grid(row=0, column=column, sticky="w", padx=pad, pady=(0, px(3)))
                state.cells[0].append(label)
            tk.Frame(table, bg=head_rule, height=1).grid(row=1, column=0, columnspan=5, sticky="ew")
            for number, row in enumerate(tier_table(entry, every=state.every)):
                at, locked = 2 + number * 2, row["locked"]
                color = tier_color(row["t"])
                strip = tk.Frame(table, bg=dim_strip if locked else color, width=px(3))
                strip.grid(row=at, column=0, sticky="ns")
                share = ("–" if row["share"] is None and locked else "?" if row["share"] is None
                         else self._share(row["share"]))
                level = f"{row['ilvl']} · {self.text('zu hoch', 'too high')}" if locked else row["ilvl"]
                cells = [self._label(table, row["label"], color=dim if locked else color, points=9, bold=not locked),
                         self._label(table, row["value"], color=dim if locked else None, points=9),
                         self._label(table, level, color=dim if locked else None, points=9)]
                holder = tk.Frame(table, bg=self.panel)
                if row["share"] is not None and not locked:
                    # The bar grows with the share: 12 % a short stub, all of it about four times as long.
                    height = px(6)
                    width = max(height, round(px(8) + px(72) * row["share"]))
                    bar = tk.Canvas(holder, width=width, height=height, bg=self.panel, bd=0, highlightthickness=0)
                    bar.create_line(height / 2, height / 2, width - height / 2, height / 2, width=height,
                                    capstyle="round", fill=mix_color(self.panel, color, .82))
                    bar.pack(side="left", padx=(0, px(5)))
                percent = self._label(holder, share, color=dim if locked else muted, points=9)
                percent.pack(side="left")
                cells.append(percent)
                for column, cell in enumerate(cells[:3], start=1):
                    cell.grid(row=at, column=column, sticky="w", padx=pad, pady=px(3))
                holder.grid(row=at, column=4, sticky="w", padx=pad, pady=px(3))
                if locked:
                    for cell in cells:
                        cell.configure(font=(self.family, 9, "overstrike"))
                tk.Frame(table, bg=rule, height=1).grid(row=at + 1, column=0, columnspan=5, sticky="ew")
                state.cells.append(cells)
                if len(row["tiers"]) > 1 and not locked:
                    # The weak tiers share a row; a click lists each.
                    for widget in (strip, holder, *holder.winfo_children(), *cells):
                        widget.configure(cursor="hand2")
                        widget.bind("<Button-1>", lambda _: expand())

        def expand():
            state.every = True
            draw()

        def toggle(_=None):
            if table.winfo_manager():
                table.grid_forget()
                state.caret.configure(text="▸")
            else:
                draw()
                table.grid(row=2, column=1, sticky="ew", padx=(px(4), 0), pady=(px(4), px(4)))
                state.caret.configure(text="▾")

        state.toggle = toggle
        # The whole row opens the tiers, not only the small folded line (Fabi, 18.12.2026); + keeps its own click.
        rows = [widget for widget in line.grid_slaves(row=0) if isinstance(widget, tk.Label)]
        for widget in (line, folded, *labels, *rows):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", toggle)

    def _share(self, share):
        number = "<1" if share < .005 else f"{share * 100:.0f}"
        return number + (" %" if self.language != "en" else "%")

    def _add_affix(self, side, row):
        known = next((controls for controls in self.filter_rows if controls.modifier.id == row.id), None)
        if known:
            known.checked.set(True)
        else:
            # The item as it is stays at hand: "Original" brings it back with its listings.
            self._whatif_begin()
            controls = self._new_controls(row, side=side, added=True)
            if self.affix_sections:
                self._draw_row(controls, self.affix_sections[side].rows)
        self._render_empty_slots()
        self._query_changed()
        self._whatif_settle()

    def _remove_affix(self, controls):
        if self.open_bounds and self.open_bounds is controls.bounds:
            self.open_bounds = None
        self.filter_rows.remove(controls)
        if controls.holder is not None:
            controls.holder.destroy()
        for chip in controls.chips:
            if chip.winfo_exists():
                chip.destroy()
        self._render_empty_slots()
        self._query_changed()
        self._whatif_settle()

    def _new_controls(self, row, *, side="", added=False, tier=None, total=None, covers=()):
        """The search state of a modifier: checked, its bounds from the tolerance, a lockable roll. `total` is a
        pseudo total, which names its lines and stands in for them; `covers` names the lines another computed
        filter (total DPS) stands in for."""
        checked = tk.BooleanVar(self.window, value=row.selected)
        lo, hi, override = (tk.StringVar(self.window) for _ in range(3))
        if tier is None:
            tier = "" if added else "pseudo" if row.sources else self.affix_details.get(row.id, ("other", ""))[1]
        controls = _ModifierControls(row, checked, lo, hi, override, side=side, added=added, tier=tier, total=total,
                                     covers=total.covers if total else tuple(covers))
        exact_low, exact_high = market_trade_bounds(row, 0)
        if exact_low is not None and exact_low == exact_high:
            controls.roll = exact_low
        self.filter_rows.append(controls)
        self._set_bounds(controls)
        self._watch(override, lambda *_: self._update_row_tolerance(controls))
        for value in (lo, hi):
            self._watch(value, lambda *_: self._bounds_edited(controls))
        return controls

    def _checked_changed(self, controls):
        """A row's box was clicked: a total stands in for its lines. A line a checked total counts takes its place:
        the total goes, so the stat is not filtered twice, and gives back its other lines. Any other row just
        changes the search."""
        if controls.covers:
            self._total_toggled(controls)
            return
        if controls.checked.get():
            for total in [other for other in self.filter_rows if other is not controls and other.checked.get()
                          and controls.modifier.id in other.covers]:
                total.checked.set(False)
                self._release(total, chosen=controls)
        self._query_changed()

    def _flip(self, controls):
        """Toggle a modifier from a chip or a table heading."""
        controls.checked.set(not controls.checked.get())
        self._checked_changed(controls)

    def _row_text(self, row):
        return (market_total_label(row, self.language) if row.group in ("pseudo", "weapon", "defence", "map")
                else _display_line(row.text, self.language))

    def _row_caption(self, parent, row, shown):
        """A modifier's text with the word of its stat in that stat's colour ("Feuerwiderstand", "Leben"; Fabi's
        choice B, 21.12.2026); totals and lines without such a word stay a plain label."""
        if row.group in ("pseudo", "weapon", "defence", "map") or not has_stat_word(shown):
            return self._label(parent, shown)
        return StatCaption(parent, shown, font=(self.family, 10, "normal"), fg=self.theme.text,
                           bg=parent.cget("bg"))

    def _row_source(self, row, side):
        """(word, colour) of a modifier that is more than an ordinary affix: fractured, desecrated or a rune."""
        group = getattr(row, "group", "")
        if group == "fractured" or row.id.startswith("fractured."):
            return self.terms("brüchig", "fractured", "fractured"), self.FRACTURED
        if group == "desecrated" or row.id.startswith("desecrated."):
            return self.terms("entweiht", "desecrated", "desecrated"), self.DESECRATED
        if side == "rune" or group == "rune":
            return self.terms("Rune", "Rune", "rune"), self.RUNE
        return None

    def _row_tag(self, parent, text, ground, ink, toggle):
        tag = tk.Label(parent, text=text, bg=ground, fg=ink, bd=0, padx=self.px(4), pady=0,
                       font=(self.family, 7, "bold"), cursor="hand2")
        tag.bind("<Button-1>", lambda _: toggle.invoke())
        return tag

    def _draw_row(self, controls, parent):
        """A filter row: box, tier, text, the bounds button and, for an exact roll, the lock."""
        theme, px = self.theme, self.px
        row, side, checked = controls.modifier, controls.side, controls.checked
        holder = controls.holder = tk.Frame(parent, bg=self.panel)
        holder.pack(fill="x")
        tile = tk.Frame(holder, bg=self.panel)
        tile.pack(fill="x", pady=px(1))
        rune, first = self.rune_lines.get(" ".join(row.text.split()), (None, False)) if side == "rune" else (None, False)
        art = build_icon(tile, rune.icon, self.px(22)) if rune and rune.icon else None
        toggle = self._row_start(tile, checked, controls.tier, art, fractured=row.id.startswith("fractured."))
        toggle.configure(command=lambda: self._checked_changed(controls))
        shown = self._row_text(row)
        key = row.id in self.key_rows
        source = self._row_source(row, side)
        cell = tk.Frame(tile, bg=self.panel) if key or source else tile
        caption = controls.caption = self._row_caption(cell, row, shown)
        caption.configure(cursor="hand2")
        caption.bind("<Button-1>", lambda _: toggle.invoke())
        if key or source:
            tags = []
            if source:
                # Fractured, desecrated or a rune: its word in its colour on a dark tint of it.
                text, color = source
                tags.append(self._row_tag(cell, text, mix_color(color, self.panel, .84), color, toggle))
                cell.source_tag = tags[-1]
            if key:
                # A modifier buyers pay extra for (poe2_trade_interest.KEY_MODIFIERS): a filled gold "TOP" tag right
                # after its text. A tag, not a star, so it does not read as a favourite to click.
                tags.append(self._row_tag(cell, "TOP", mix_color(theme.accent, self.panel, .62),
                                          mix_color(theme.accent, "#ffffff", .3), toggle))
                cell.key_tag = tags[-1]
            caption.pack(side="left", anchor="n")
            for tag in tags:
                tag.pack(side="left", anchor="n", padx=(px(6), 0), pady=(px(2), 0))
            cell.grid(row=0, column=2, sticky="ew")

            def fit(event, room=sum(tag.winfo_reqwidth() + px(6) for tag in tags)):
                width = max(1, event.width - room)
                if caption.winfo_pixels(caption["wraplength"]) != width:
                    caption.configure(wraplength=width)
            cell.bind("<Configure>", fit)
        else:
            caption.grid(row=0, column=2, sticky="ew")
            self._wrap(caption)
        if rune and rune.ident and first:
            name = self.text(rune.german or rune.name, rune.name)
            note = self._label(tile, f"{rune.count}× {name}" if rune.count > 1 else name, color=self.colors.muted,
                               points=8)
            note.grid(row=1, column=2, sticky="ew")
        total = controls.total
        if total and self.section_headings:
            # What the total sums, e.g. "3 × +16% to all Elemental Resistances · +12% to Lightning Resistance".
            # A compact view names a total by its Σ alone.
            parts = " · ".join((f"{factor} × " if factor > 1 else "") + _display_line(line, self.language)
                               for _, line, factor in total.sources)
            note = self._label(tile, self.text("Summe aus: ", "Sum of: ") + parts, color=self.colors.muted, points=8)
            note.grid(row=1, column=2, sticky="ew")
            self._wrap(note)
        elif not total and row.sources and (summed := market_summed_parts(self.listing).get(row.id)):
            # Several affixes of one stat, which the game and GGG add up: "Präfix T2 12% … · Suffix T3 15% …".
            parts = " · ".join(" ".join(part for part in (self._part_side(section), self._part_tier(tier),
                                                          _display_line(line, self.language)) if part)
                               for section, tier, line in summed)
            note = self._label(tile, self.text("Summe aus: ", "Sum of: ") + parts, color=self.colors.muted, points=8)
            note.grid(row=1, column=2, sticky="ew")
            self._wrap(note)
        controls.tile = tile
        controls.bounds = None
        controls.inputs = []
        controls.details = adjust = self._button(tile, "", lambda: self._toggle_bounds(controls))
        adjust.configure(width=0, image=self._caret(), compound="right", padding=(px(8), px(2)))
        adjust.grid(row=0, column=3, sticky="e", padx=(px(6), 0))
        if controls.added:
            # Added from the affix database: no roll of this item to lock, but it can go again.
            remove = self._button(tile, "", lambda: self._remove_affix(controls))
            remove.image = hud_icon(remove, "close", px(12), self.colors.text)
            remove.configure(image=remove.image, padding=(px(6), px(4)))
            remove.grid(row=0, column=5, sticky="e", padx=(px(4), 0))
        controls.lock = None
        if controls.roll is not None and "|" not in row.id:
            controls.lock = self._button(tile, "", lambda: self._toggle_lock(controls))
            controls.lock.configure(padding=(px(9), px(4)))
            controls.lock.grid(row=0, column=4, sticky="e", padx=(px(4), 0))
        self._whatif_mark_row(controls, tile)
        return holder

    def _bounds_panel(self, controls):
        """Min, Max and the row's own tolerance, built on the first opening: most checks never open them. Above them
        the modifier's tiers on this base, where the affix database knows them (_tier_ladder)."""
        px, row = self.px, controls.modifier
        lo, hi, override = controls.minimum, controls.maximum, controls.tolerance
        bounds = RoundCard(controls.tile, self.looks, fill=self.colors.rail, ground=self.panel, padx=10, pady=9)
        ladder = market_tier_ladder(self.listing, row) if not controls.added else ()
        fields = bounds.body
        if ladder:
            self._tier_ladder(controls, bounds.body, ladder)
            fields = tk.Frame(bounds.body, bg=self.colors.rail)
            fields.pack(fill="x", pady=(px(8), 0))
        if "|" not in row.id:
            for label, variable in (("Min", lo), ("Max", hi), ("± %", override)):
                if variable is override and not (lo.get() or hi.get()):
                    continue
                cell = tk.Frame(fields, bg=self.colors.rail)
                cell.pack(side="left", anchor="s", padx=(0, px(8)))
                entry = self._entry(cell, variable, width=7)
                self._field(label, entry)
                controls.inputs.append(entry)
            reset = self._button(fields, self.text("Standard", "Default"), lambda: controls.tolerance.set(""))
            reset.pack(side="left", anchor="s")
            controls.inputs.append(reset)
        only = self._button(fields, self.text("Nur diesen Mod", "Only this modifier"),
                            lambda: self._only_filter(controls.checked))
        only.pack(side="left", anchor="s", padx=(px(6), 0))
        self._whatif_remove_buttons(controls, bounds.body)
        return bounds

    def _tier_ladder(self, controls, parent, ladder):
        """The modifier's tiers on the item's base as a bar with a quiet line below (poe2_tier_ladder; Dom's wish,
        Fabi's choice A of 21.12.2026): a beginner sees which values exist and which the item level allows. A click
        on a tier searches from its start. A Min above what the item can roll is only named: other listings may have
        a higher item level."""
        px, colors, theme = self.px, self.colors, self.theme
        rail = colors.rail
        level = self.listing.item_level or 0
        roll = market_trade_bounds(controls.modifier, 0)[0]
        tier = controls.tier if type(controls.tier) is int else None
        own = market_tier_of(ladder, roll, tier) if roll is not None else None
        chosen, _ = self._chosen_colors()
        locked = mix_color(rail, "#000000", .22)
        palette = {"tier": mix_color(rail, theme.text, .1), "chosen": chosen, "chosen_text": theme.text,
                   "text": theme.text, "muted": colors.muted, "faint": mix_color(colors.muted, rail, .35),
                   "locked": locked, "hatch": mix_color(locked, theme.text, .12), "roll": theme.accent}

        def pick(step):
            if not controls.checked.get():
                controls.checked.set(True)
                self._checked_changed(controls)
            controls.saved_bounds = None
            controls.minimum.set(self._number(step.low))
            controls.maximum.set("")

        bar = controls.ladder = TierLadder(parent, ladder, ground=rail, px=px, family=self.family, colors=palette,
                                           language=self.language, level=level, roll=roll,
                                           own=own.tier if own else None, on_pick=pick)
        bar.pack(fill="x")
        note = controls.ladder_note = self._label(parent, "", color=colors.muted, points=9)
        note.configure(bg=rail)
        note.pack(fill="x", pady=(px(4), 0))
        self._wrap(note)
        best = (reachable(ladder, level) or ladder)[0]
        top = ladder[0]
        item_level = self.terms("Gegenstandsstufe", "Item Level", "item level")

        def update(*_):
            if not bar.winfo_exists():
                return
            bar.show(controls.minimum.get(), controls.maximum.get(), controls.checked.get())
            lower = bound_value(controls.minimum.get())
            most = ladder_number(best.high, self.language)
            if level and lower is not None and lower > best.high:
                note.configure(text=self.text(f"Dein Item kann höchstens {most} haben ({item_level} {level}).",
                                              f"Your item can roll at most {most} ({item_level} {level})."),
                               fg=self.LADDER_WARNING)
                return
            text = self.text("Ein Klick auf eine Stufe sucht ab ihr.", "A click on a tier searches from it.")
            if best is not top:
                text = self.text(f"Mehr als {most} geht bei {item_level} {level} nicht (T{top.tier} erst ab "
                                 f"{top.level}). ", f"At {item_level} {level} at most {most} (T{top.tier} from "
                                 f"{top.level}). ") + text
            note.configure(text=text, fg=colors.muted)

        for variable in (controls.minimum, controls.maximum, controls.checked):
            self._watch(variable, update)
        update()

    def _part_side(self, section):
        return {"Prefix": self.text("Präfix", "Prefix"), "Suffix": self.text("Suffix", "Suffix"),
                "implicit": self.text("Impl.", "Impl.")}.get(section, "")

    def _part_tier(self, tier):
        return (f"T{tier}" if type(tier) is int else self.terms(*self.TIERS[tier], self.TIERS[tier][1])
                if tier in self.TIERS else "")

    def _total_toggled(self, controls):
        """Checked, a pseudo total stands in for the lines it sums; unchecked, the lines it unchecked come back
        unless another checked total still stands in for them."""
        if controls.checked.get():
            self._stand_in(controls)
        else:
            self._release(controls)
        self._query_changed()

    def _release(self, controls, chosen=None):
        """An unchecked total gives back the lines it unchecked, unless another checked total still counts them."""
        kept = {ident for other in self.filter_rows if other is not controls and other.checked.get()
                for ident in other.covers}
        for other in controls.replaced:
            if other in self.filter_rows and other is not chosen and other.modifier.id not in kept:
                other.checked.set(True)
        controls.replaced = ()

    def _stand_in(self, controls):
        """A checked total unchecks the checked lines it stands in for and remembers them."""
        controls.replaced = tuple(other for other in self.filter_rows if other is not controls
                                  and other.modifier.id in controls.covers and other.checked.get())
        for other in controls.replaced:
            other.checked.set(False)

    def _toggle_bounds(self, controls):
        if controls.bounds is None:
            controls.bounds = self._bounds_panel(controls)
            self._refresh_filters()
        bounds = controls.bounds
        if self.open_bounds and self.open_bounds.winfo_exists():
            self.open_bounds.grid_remove()
        self.open_bounds = None if bounds is self.open_bounds else bounds
        if self.open_bounds:
            # Below the caption and a rune row's name.
            self.open_bounds.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(self.px(5), self.px(4)))

    def _only_filter(self, chosen):
        for controls in self.filter_rows:
            controls.checked.set(controls.checked is chosen)
        self._query_changed()

    def _number(self, number):
        if number is None:
            return ""
        value = f"{number:g}"
        return value.replace(".", ",") if self.language != "en" else value

    def _write_bounds(self, controls, lower, upper):
        controls.updating = True
        try:
            controls.minimum.set(lower)
            controls.maximum.set(upper)
        finally:
            controls.updating = False

    def _set_bounds(self, controls):
        percent = controls.tolerance.get().strip() or self.tolerance.get()
        if (roll := self.rolls.get(controls.modifier.id)) is not None:
            from poe2_price_verdict import roll_bounds

            lower, upper = roll_bounds(roll, percent)
            self._write_bounds(controls, self._number(lower), "" if upper is None else self._number(upper))
            return True
        try:
            lower, upper = market_trade_bounds(controls.modifier, percent)
        except ValueError:
            return False
        self._write_bounds(controls, self._number(lower), self._number(upper))
        return True

    def _update_tolerance(self, *_):
        for controls in self.filter_rows:
            if controls.saved_bounds is None and not controls.manual_bounds and not controls.tolerance.get().strip():
                self._set_bounds(controls)
        self._query_changed()

    def _update_row_tolerance(self, controls):
        if controls.updating:
            return
        if self._set_bounds(controls):
            controls.manual_bounds = False
        self._query_changed()

    def _bounds_edited(self, controls):
        if not controls.updating:
            controls.manual_bounds = True
            if controls.tolerance.get():
                controls.updating = True
                try:
                    controls.tolerance.set("")
                finally:
                    controls.updating = False
            self._query_changed()

    def _toggle_lock(self, controls):
        saved = controls.saved_bounds
        if saved is not None:
            controls.saved_bounds = None
            if controls.manual_bounds or not self._set_bounds(controls):
                self._write_bounds(controls, *saved)
        else:
            controls.saved_bounds = controls.minimum.get(), controls.maximum.get()
            roll = self._number(controls.roll)
            self._write_bounds(controls, roll, roll)
        self._query_changed()

    def _bounds_text(self, controls):
        lower, upper = controls.minimum.get(), controls.maximum.get()
        return lower if lower == upper else f"{lower or '…'}–{upper or '…'}"

    def _refresh_filters(self):
        for controls in self.filter_rows:
            locked = controls.saved_bounds is not None
            checked = controls.checked.get()
            controls.chips[:] = [chip for chip in controls.chips if chip.winfo_exists()]
            for chip in controls.chips:
                self._paint_chip(chip, checked)
            if controls.details is None or not controls.details.winfo_exists():
                continue
            controls.details.configure(text=self._bounds_text(controls) or self.text("Optionen", "Options"))
            if lock := controls.lock:
                # The padlock alone says it: open to fix the roll, closed while fixed.
                symbol = "locked" if locked else "unlocked"
                if getattr(lock, "symbol", "") != symbol:
                    lock.symbol = symbol
                    lock.image = hud_icon(lock, symbol, self.px(14), self.theme.accent if locked else self.theme.text)
                lock.configure(text="", image=lock.image, compound="image",
                               style=self.looks.button("selected" if locked else "card", self.panel, size=9),
                               state="normal" if checked else "disabled")
            for entry in controls.inputs:
                entry.configure(state="normal" if checked and not locked else "disabled")
        if self.count is not None:
            selected = sum(controls.checked.get() for controls in self.filter_rows)
            count = f"{selected} / {len(self.filter_rows)}"
            self.count.configure(text=f"{count} " + self.text("Mods gewählt", "mods selected"))
        self._mark_covered()
        self._filters_refreshed()

    def _filters_refreshed(self):
        """A view updates what names the chosen modifiers: chips, fold summaries, table headings."""

    def _chosen_colors(self):
        """Fill and line of what is chosen: the theme's dark blue, in the Buildschmiede colours #213245 with the line
        #354a60 (Fabi, 18.12.2026: gold never as a fill, edge or ring)."""
        theme = self.theme
        active = getattr(theme, "active", "") or theme.control
        return active, getattr(theme, "selection", "") or mix_color(active, theme.text, .14)

    def _chip(self, parent, controls, text=None):
        """A modifier as a small toggle: blue when it is part of the search."""
        px = self.px
        chip = tk.Label(parent, text=text or self._row_text(controls.modifier), bd=0, padx=px(8), pady=px(2),
                        font=(self.family, 9), cursor="hand2", highlightthickness=1)
        chip.bind("<Button-1>", lambda _: self._flip(controls))
        controls.chips.append(chip)
        self._paint_chip(chip, controls.checked.get())
        return chip

    def _paint_chip(self, chip, checked):
        if not chip.winfo_exists():
            return
        colors = self.colors
        if checked:
            fill, line = self._chosen_colors()
            chip.configure(bg=fill, fg=colors.text, highlightbackground=line, highlightcolor=line)
        else:
            chip.configure(bg=colors.field, fg=colors.muted, highlightbackground=self.looks.edge_soft(colors.field),
                           highlightcolor=self.looks.edge_soft(colors.field))

    def _offer_panel(self, parent, *, title=None, prices=True):
        """The listings with their status line and "show more". `prices` puts currency, order and price limits
        above them; a view without them offers these in its filter fold."""
        px = self.px
        if title is None:
            title = self.text("Passende Angebote", "Matching listings")
        if title:
            self.offer_title = self._label(parent, title, bold=True)
            self.offer_title.pack(anchor="w")
        if prices:
            self._price_controls(parent)
        status_area = self.status_area = tk.Frame(parent, bg=self.panel)
        status_area.pack(fill="x", pady=(px(10) if title or prices else 0, 0))
        # The market price of a currency item, above any listings a search adds (_draw_market).
        self.market_box = tk.Frame(status_area, bg=self.panel)
        self.results = tk.Frame(status_area, bg=self.panel)
        self.results.pack(fill="x")
        self.message = self._label(status_area, self._initial_message(), color=self.colors.muted)
        self.message.pack(fill="x")
        self._wrap(self.message)
        self.more = self._button(status_area, self.text("Weitere Angebote anzeigen", "Show more listings"),
                                 lambda: self._search_offers(self.next_cursor))

    def _price_controls(self, parent):
        """Currency segments and order in one line; a chosen currency adds Min and Max price below."""
        px = self.px
        box = self.price_box = tk.Frame(parent, bg=self.panel)
        box.pack(fill="x")
        controls = tk.Frame(box, bg=self.panel)
        controls.pack(fill="x", pady=(px(9), 0))
        units = tk.Frame(controls, bg=self.panel)
        units.pack(side="left", fill="y")
        self.unit_buttons = {}
        kinds = (("", "", ""), *self.CURRENCIES)
        for position, (ident, unit, german) in enumerate(kinds):
            art = build_icon(units, market_unit_art(unit), px(22)) if ident else None
            # The game's names of the orbs: in English in Hybrid as well (19.12.2026).
            title = self.terms(german, unit, unit) if ident else self.text("Alle", "All")
            segment = "start" if position == 0 else "end" if position == len(kinds) - 1 else "middle"
            button = ttk.Button(units, text=title, image=art or "", compound="image" if art else "text",
                                command=lambda ident=ident: self._pick_currency(ident), cursor="hand2",
                                takefocus=False, style=self._unit_style(ident == self.currency, segment),
                                padding=(px(9), px(3)) if art else (px(12), px(3)))
            button.image, button.segment = art, segment
            button.pack(side="left", fill="y")
            self.unit_buttons[ident] = button
        self._combo(controls, (self.text("Günstigste zuerst", "Cheapest first"),
                               self.text("Teuerste zuerst", "Most expensive first")),
                    variable=self.price_order, width=17).pack(side="right")

        self.limits = tk.Frame(box, bg=self.panel)
        for label, variable in ((self.text("Min. Preis", "Min. price"), self.price_minimum),
                                (self.text("Max. Preis", "Max. price"), self.price_maximum)):
            cell = tk.Frame(self.limits, bg=self.panel)
            cell.pack(side="left", padx=(0, px(10)))
            self._field(label, self._entry(cell, variable))
        if self.currency:
            self.limits.pack(fill="x", pady=(px(8), 0))

    def _unit_style(self, chosen, segment):
        return self.looks.button("selected" if chosen else "card", self.panel, size=9, segment=segment)

    def _initial_message(self):
        return self.text("Starte die Suche, um Angebote zu laden.", "Start a search to load listings.")

    def _pick_currency(self, ident):
        if ident == self.currency:
            return
        self.currency = ident
        for key, button in self.unit_buttons.items():
            button.configure(style=self._unit_style(key == ident, button.segment))
        if self.limits is not None:
            if ident:
                self.limits.pack(fill="x", pady=(self.px(8), 0))
            else:
                self.limits.pack_forget()
        self.price_minimum.set("")
        self.price_maximum.set("")
        self._query_changed()

    def _footer_bar(self):
        px = self.px
        self.actions.pack(side="bottom", fill="x", before=self.viewport)
        tk.Frame(self.actions, bg=self.looks.edge_soft(self.colors.bar), height=max(1, px(1))).pack(fill="x")
        footer = tk.Frame(self.actions, bg=self.colors.bar, padx=px(16), pady=px(9))
        footer.pack(fill="x")
        # Too narrow for everything in one row (a window of 420 px cut "Im Crafter öffnen" and hid "Ausführlich",
        # L240): the buttons wrap from the right, the primary one stays at the bottom right.
        footer.flow = None
        footer.bind("<Configure>", lambda _event: self._flow_footer(footer), add="+")
        return footer

    def _flow_footer(self, footer):
        """One row while everything fits. Else rows from the bottom up: the buttons right-aligned in the order they
        stand, what stands on the left (the number of chosen modifiers) on the top row beside them or above them."""
        if not footer.winfo_exists():
            return
        flow = footer.flow
        if flow is None:
            slaves = footer.pack_slaves()
            if not slaves:
                return
            items = [(widget, {key: value for key, value in widget.pack_info().items() if key != "in"})
                     for widget in slaves]
            flow = footer.flow = {"items": items, "rows": [], "shape": None}
        items = [(widget, info) for widget, info in flow["items"] if widget.winfo_exists()]
        room = footer.winfo_width() - 2 * footer.winfo_pixels(footer.cget("padx"))
        if room <= 1:
            return
        gap = self.px(8)
        lefts = [widget for widget, info in items if info.get("side") == "left"]
        # Packed from the right: the first is the rightmost.
        rights = [widget for widget, info in items if info.get("side") != "left"]
        width = [widget.winfo_reqwidth() for widget in lefts + rights]
        shape = None
        if sum(width) + gap * max(0, len(width) - 1) > room:
            rows, row, used = [], [], 0
            for widget in rights:
                need = widget.winfo_reqwidth() + (gap if row else 0)
                if row and used + need > room:
                    rows.append(row)
                    row, used = [], 0
                    need = widget.winfo_reqwidth()
                row.append(widget)
                used += need
            rows.append(row)
            top = sum(widget.winfo_reqwidth() + gap for widget in rows[-1])
            beside = top + sum(widget.winfo_reqwidth() + gap for widget in lefts) <= room
            shape = (tuple(tuple(map(str, row)) for row in rows), beside)
        if shape == flow["shape"]:
            return
        flow["shape"] = shape
        # A button shown or hidden meanwhile (_footer_show) has left the footer's own packing.
        for widget, _ in items:
            widget.pack_forget()
        for frame in flow["rows"]:
            frame.destroy()
        flow["rows"] = []
        if shape is None:
            for widget, info in items:
                widget.pack(in_=footer, **info)
            return
        ordered = list(reversed(rows))
        if lefts and not beside:
            ordered.insert(0, [])
        for index, row in enumerate(ordered):
            frame = tk.Frame(footer, bg=footer.cget("bg"))
            frame.pack(side="top", fill="x", pady=(self.px(6) if index else 0, 0))
            flow["rows"].append(frame)
            for position, widget in enumerate(row):
                widget.pack(in_=frame, side="right", padx=(0, gap if position else 0))
                widget.lift()
        for widget in lefts:
            widget.pack(in_=flow["rows"][0], side="left", anchor="w")
            widget.lift()

    def _footer_show(self, widget, shown):
        """Shows a button of the footer as its rightmost one or hides it, also while the footer wraps."""
        footer = widget.master
        flow = getattr(footer, "flow", None)
        if flow is None:
            if shown and not widget.winfo_manager():
                slaves = footer.pack_slaves()
                widget.pack(side="right", **({"before": slaves[0]} if slaves else {}))
            elif not shown and widget.winfo_manager():
                widget.pack_forget()
            return
        items = [item for item in flow["items"] if item[0] is not widget]
        if shown:
            items.insert(0, (widget, {"side": "right"}))
        if [item[0] for item in items] != [item[0] for item in flow["items"]]:
            if not shown:
                widget.pack_forget()
            flow["items"], flow["shape"] = items, "stale"
            self._flow_footer(footer)

    def _footer(self, *, search=None, trade=None, crafter=None, count=True):
        """Search, Trade and crafter on the right, the number of chosen modifiers on the left. A view passes
        shorter captions; crafter=False leaves the crafter out."""
        px = self.px
        footer = self._footer_bar()
        padding = (px(14), px(5))
        self.search_button = ttk.Button(footer, text=search or self.text("Angebote suchen", "Search listings"),
                                        command=self._search_offers, style="Search.Trade.TButton", cursor="hand2",
                                        padding=padding)
        self.search_button.pack(side="right")
        if self.request_job is not None:
            self.search_button.configure(state="disabled")
        ttk.Button(footer, text=trade or self.text("PoE2 Trade öffnen ↗", "Open PoE2 Trade ↗"), command=self._open_trade,
                   style="Outline.Trade.TButton", cursor="hand2", padding=padding).pack(side="right", padx=(0, px(8)))
        self.crafter_button = None
        if crafter is not False and self.gear and crafter_url(self.gear, self.language):
            self.crafter_button = ttk.Button(footer, text=crafter or self.text("Im Crafter öffnen ↗", "Open in crafter ↗"),
                                             command=self._open_crafter, style="Outline.Trade.TButton", cursor="hand2",
                                             padding=padding)
            self.crafter_button.pack(side="right", padx=(0, px(8)))
        if count:
            self.count = self._label(footer, color=self.colors.muted, points=self.FOOTER_POINTS)
            self.count.pack(side="left")
        return footer

    def _query_changed(self, *_):
        self._refresh_filters()
        self._summarize_more_filters()
        self._invalidate_results()

    def _invalidate_results(self):
        self.generation += 1
        self.found_with = None
        self.next_cursor = None
        self.seen_offers.clear()
        self.offers.clear()
        self._close_preview()
        for child in self.results.winfo_children():
            child.destroy()
        self.more.pack_forget()
        self._status(self._initial_message())
        self._offers_changed()

    def _offers_changed(self):
        """A view updates what it derives from the listings: price, verdict, counts."""

    def _criteria(self):
        league = trade_league_name(self.league.get())
        if not league:
            self._edit_league()
            raise ValueError(self.text("Gib den Namen deiner Liga ein.", "Enter the name of your league."))
        enabled = [controls for controls in self.filter_rows if controls.checked.get()]
        if any(controls.saved_bounds is None and not controls.manual_bounds and controls.tolerance.get().strip()
               and not self._valid_tolerance(controls.tolerance.get()) for controls in enabled):
            raise ValueError(self.text("Die Toleranz muss zwischen 0 und 100 liegen.", "Tolerance must be between 0 and 100."))
        selected = {controls.modifier.id for controls in enabled}
        bounds = {controls.modifier.id: (controls.minimum.get(), controls.maximum.get()) for controls in enabled}
        base = self._base_value()
        levels = self._level_ranges()
        corruption, uncorrupted = market_corruption_scope(self.listing, self.both_corruptions.get())
        try:
            query = market_search_payload(self.listing, selected, self.tolerance.get(), base=base,
                                          status=self._choice_key(self.STATUSES, self.availability), bounds=bounds,
                                          rarity=self._rarity_key(), listed=self._choice_key(self.LISTED, self.listed),
                                          extra=tuple(controls.modifier for controls in enabled if controls.added),
                                          states=(*corruption, *(key for key, checked in self.state_filters.items()
                                                                 if checked.get())),
                                          uncorrupted=uncorrupted,
                                          currency=self.currency, minimum=self.price_minimum.get(),
                                          maximum=self.price_maximum.get(),
                                          sort="asc" if self.price_order.get() == self.text("Günstigste zuerst",
                                              "Cheapest first") else "desc",
                                          item_level=levels.get("item_level"),
                                          required_level=levels.get("required_level"),
                                          sockets=levels.get("sockets"), quality=levels.get("quality"))
        except ValueError:
            raise ValueError(self.text("Prüfe Toleranz, Suchfilter und Preisgrenzen.",
                                       "Check tolerance, filters and price limits.")) from None
        return league, query

    @staticmethod
    def _valid_tolerance(value):
        try:
            return 0 <= float(value.replace(",", ".")) <= 100
        except ValueError:
            return False

    def _status(self, message):
        self.message.configure(text=message)
        if message:
            if not self.message.winfo_manager():
                self.message.pack(fill="x", after=self.results)
        else:
            self.message.pack_forget()

    def _open_trade(self):
        try:
            league, query = self._criteria()
            uri = market_trade_url(league, query)
        except ValueError as error:
            self._status(str(error))
            return
        if not self._open_browser(uri):
            return
        self._remember_league(league)

    def _remember_league(self, league):
        """Keep the league for the next checks until the player picks another one. Only the trade button saved it,
        so a league picked in the title fell back on every check (Terence, 19.12.2026: Hardcore each time)."""
        league = trade_league_name(league)
        season = self.available[0] if trade_leagues.live and self.available else self.previous_season
        if not league or not hasattr(self.app, "save_preferences") \
                or (self.previous_league, self.previous_season) == (league, season):
            return
        try:
            self.app.save_preferences(item_trade_league=league, **({"item_trade_season": season} if season else {}))
        except OSError:
            self._status(self.text("Die Liga konnte nicht gespeichert werden.", "Could not save the league."))
        else:
            self.previous_league, self.previous_season = league, season

    def _open_crafter(self):
        """The item in the crafting workbench on buildschmiede.de, as pasted there."""
        if uri := crafter_url(self.gear or {}, self.language):
            self._open_browser(uri)

    def _open_browser(self, uri):
        # The browser takes the focus: the window stays for the player to come back to.
        self.browser_opened = monotonic()
        try:
            # A Trade link opens on the site in the game client's language (Abena_White, 20.12.2026).
            opened = webbrowser.open(trade_site_url(uri, self.app))
        except webbrowser.Error:
            opened = False
        if not opened:
            self._status(self.text("Der Browser konnte nicht geöffnet werden.", "Could not open the browser."))
        return opened


    def _search_offers(self, cursor=None, reason=None):
        """One search at GGG, or with `cursor` the next listings of it. `reason` names it in the log."""
        if self.request_job is not None:
            return
        # Started by hand while the search of the copied item waits for the league list: that one is this one.
        self.open_search_waits = False
        if cursor is None and self._exchange_item():
            # Currency trades only at the Currency Exchange: the button asks the market prices again instead of
            # GGG's Trade, which lists none (Sadred, 20.12.2026: a Divine Orb found "Keine Angebote").
            self._cancel_market()
            self._check_market(refresh=True)
            return
        reason = reason or ("Mehr laden" if cursor else "Suchen-Knopf")
        self.trade_searched = True
        self._market_alone(False)
        if not getattr(self.app, "website_enabled", True):
            self._status(self.text("Website-Inhalte sind in den Optionen ausgeschaltet.",
                                   "Website content is turned off in settings."))
            return
        try:
            league, query = self._criteria()
        except ValueError as error:
            self._status(str(error))
            return
        if cursor is None:
            self._invalidate_results()
        generation = self.generation
        outcome = SimpleQueue()
        rates = None if cursor else self._exchange_rates(league)
        if cursor is None:
            self.offer_rates = rates
        # Without rates GGG orders mixed currencies by its own, which ranked Chaos below Exalted at 1.0 launch.
        unranked = (cursor is None and rates is None and not self.currency
                    and getattr(self.app, "market", None) is not None)
        self.more.configure(state="disabled")
        self.search_button.configure(state="disabled")
        self._status(" ".join(filter(None, (self._exceptional_note(),
                                            self.text("Angebote werden gesucht …", "Searching listings …")))))

        exact = self._exact_searches()

        def load():
            # GGG's Trade API, asked from this computer; the website gives only the exchange rates.
            try:
                outcome.put((fetch_trade_offers(league, query, cursor=cursor, rates=rates, reason=reason,
                                                exact=exact), None))
            except TradeOfferError as error:
                outcome.put((None, error))
            except (OSError, ValueError):
                outcome.put((None, TradeOfferError("source_unavailable")))

        def poll():
            try:
                result, error = outcome.get_nowait()
            except Empty:
                self.request_job = self.window.after(80, poll)
                return
            self.request_job = None
            self.search_button.configure(state="normal")
            self.more.configure(state="normal")
            if generation != self.generation:
                # Dropped by a change of league or filters on its way: the views show what that change left, not
                # the search still running.
                self._offers_changed()
                return
            if self.limit_job is None:
                self._limit_tick()
            if error:
                self._offer_error(error.code, error.retry_after)
                return
            page = result
            outside = self._publish_offers(page, self._offer_levels(query),
                                           query["query"].get("status", {}).get("option", ""))
            self.found_with = (league, query)
            self.next_cursor = page.next_cursor if page.next_cursor != cursor else None
            if self.next_cursor and self.SHOW_MORE:
                self.more.pack(fill="x", pady=(self.px(5), 0))
            else:
                self.more.pack_forget()
            notes = [note] if (note := self._exceptional_note()) else []
            if outside:
                notes.append(self.text(f"{outside} Angebote liegen außerhalb der gewählten Stufen und sind ausgeblendet.",
                                       f"{outside} listings fall outside the chosen levels and are hidden."))
            if not notes and not self.offers:
                notes.append(self.text("Die Angebote enthalten keinen lesbaren Itemtext.",
                                       "The listings contain no readable item text.") if page.offers else
                             self.text("Keine Angebote für diese Filter.", "No listings match these filters."))
            if unranked and self.offers:
                notes.append(self.text("Ohne Marktkurse für diese Liga sortiert GGG die Währungen nach eigenen Kursen.",
                                       "Without market rates for this league, GGG orders currencies by its own rates."))
            self._status(" ".join(notes))

        Thread(target=load, daemon=True, name="item-market-offers").start()
        self.request_job = self.window.after(80, poll)

    def _exchange_rates(self, league):
        """Buildschmiede's exchange rates of the league, so all currencies list by value; None while unknown."""
        market = getattr(self.app, "market", None)
        if market is None or self.currency or not league:
            return None
        try:
            state = market.get("Currency", online=getattr(self.app, "website_enabled", True), league=league)
        except ValueError:
            return None
        return market_exchange_rates(state.snapshot, league) or None

    def _offer_error(self, code, wait=None):
        if code == "expired":
            self.next_cursor = None
            self.more.pack_forget()
        if code == "busy":
            TradeLimitPopup.show(self, wait)
        if code == "busy" and wait:
            busy = self.text(f"GGG lässt gerade keine weitere Suche zu. Versuche es in {wait} s erneut.",
                             f"GGG allows no further search right now. Try again in {wait} s.")
        else:
            busy = self.text("GGG lässt gerade keine weitere Suche zu. Versuche es gleich erneut.",
                             "GGG allows no further search right now. Please try again shortly.")
        messages = {
            "busy": busy,
            "expired": self.text("Die Suche ist abgelaufen. Starte sie erneut.",
                                 "This search expired. Start a new search."),
            "query": self.text("Die Trade-Seite konnte diese Filter nicht verarbeiten.",
                               "The trade site could not process these filters."),
        }
        self._status(messages.get(code, self.text("Angebote konnten nicht geladen werden.",
                                                  "Could not load listings.")))

    @staticmethod
    def _offer_levels(query):
        """Level ranges sent with the search; listings outside them are not shown."""
        filters = query["query"].get("filters", {})
        return (filters.get("type_filters", {}).get("filters", {}).get("ilvl", {}),
                filters.get("req_filters", {}).get("filters", {}).get("lvl", {}))

    def _publish_offers(self, page, levels=({}, {}), status="securable"):
        """Show new listings; returns how many fall outside the levels."""
        hidden = 0
        for offer in page.offers:
            if offer.id in self.seen_offers:
                continue
            gear = self._copied_gear(offer.text)
            if not gear:
                continue
            self.seen_offers.add(offer.id)
            if any(levels):
                # Kept even where the listing source ignores level filters.
                values = item_levels(gear)
                if any(value is not None and not limits.get("min", value) <= value <= limits.get("max", value)
                       for value, limits in zip(values, levels)):
                    hidden += 1
                    continue
            if offer.sockets:
                gear["socketed"] = [{"name": name} if name else None for name in offer.sockets]
            card = item_card(gear, self.language)
            self.offers.append((offer, gear, card))
            self._draw_offer(offer, gear, card, status)
        self._offers_changed()
        return hidden

    def _offer_details(self, offer, card, status):
        details = [card.base] if card.base and card.base != card.title else []
        if age := listing_age(offer.listed, self.language):
            details.append(age)
        if not offer.instant and status != "securable":
            # Only a trade in person needs the seller online; Instant Buyout works either way.
            details.append("Online" if offer.online else "Offline")
        return " · ".join(details)

    def _price_label(self, parent, offer, *, points=10, icon=23):
        # As the HUD writes prices (Fabi, 20.12.2026): whole Exalted and Chaos Orbs, one decimal in any other.
        number = price_text(offer.amount, self.language, offer.currency)
        amount = self._label(parent, number, bold=True, points=points)
        if art := build_icon(parent, market_unit_art(offer.currency), self.px(icon)):
            amount.configure(image=art, compound="right", padx=self.px(4))
            amount.image = art
        else:
            amount.configure(text=f"{number} {offer.currency}")
        return amount

    def _hover_target(self, row, card, offer):
        """Resting the mouse on a listing row shows its item card; a click on the title keeps it open."""
        for widget in (row, *row.winfo_children()):
            widget.bind("<Enter>", lambda _, row=row, card=card, offer=offer: self._hover_offer(row, card, offer),
                        add="+")
            widget.bind("<Leave>", lambda _, row=row: self._leave_offer(row), add="+")

    def _draw_offer(self, offer, gear, card, status, *, parent=None, compact=False):
        """A listing: icon, title, base and age, price and the Trade button. `compact` leaves out the button."""
        px = self.px
        parent = parent or self.results
        self._rule(parent, pady=(px(6), px(6)))
        row = tk.Frame(parent, bg=self.panel)
        row.pack(fill="x")
        row.columnconfigure(1, weight=1)
        size = 28 if compact else 36
        if card.icon and (art := build_icon(row, card.icon, px(size))):
            picture = tk.Label(row, bg=self.field, image=art, bd=0, padx=px(2), pady=px(2))
            picture.image = art
            picture.grid(row=0, column=0, rowspan=2, padx=(0, px(8 if compact else 10)))
        label = ttk.Button(row, text=card.title or card.base, style=self._link(self.panel, rarity_color(card.rarity)),
                           command=lambda row=row, card=card, offer=offer: self._inspect_offer(row, card, offer),
                           cursor="hand2", takefocus=False)
        label.grid(row=0, column=1, sticky="ew")
        label.trade_card, label.trade_offer, label.trade_row = card, offer, row
        self._label(row, self._offer_details(offer, card, status), color=self.colors.muted,
                    points=8).grid(row=1, column=1, sticky="ew")
        self._price_label(row, offer).grid(row=0, column=2, rowspan=2, padx=(px(8), 0 if compact else px(8)),
                                           sticky="e")
        if offer.trade_url and not compact:
            self._button(row, self.text("Zum Trade", "Trade"),
                         lambda url=offer.trade_url: self._open_browser(url)).grid(row=0, column=3, rowspan=2,
                                                                                   sticky="e")
        self._hover_target(row, card, offer)
        return row

    def _inspect_hovered(self, _):
        widget = self.window.winfo_containing(*self.window.winfo_pointerxy())
        if widget and hasattr(widget, "trade_card"):
            self._inspect_offer(getattr(widget, "trade_row", widget), widget.trade_card,
                                getattr(widget, "trade_offer", None))
            return "break"

    # Resting the mouse on a listing shows its item; a click keeps the card open.
    HOVER_DELAY = 250

    def _hover_offer(self, row, card, offer):
        self._cancel_hover()
        if self.preview_pinned or self.preview_card is card and self.preview and self.preview.winfo_exists():
            return
        self.hover_job = self.window.after(self.HOVER_DELAY,
                                           lambda: self._show_offer(row, card, offer, pinned=False))

    def _leave_offer(self, row):
        self._cancel_hover()
        self.hover_job = self.window.after(120, lambda: self._hover_ended(row))

    def _hover_ended(self, row):
        self.hover_job = None
        if self.preview_pinned or not row.winfo_exists():
            return
        widget = self.window.winfo_containing(*self.window.winfo_pointerxy())
        if widget is None or not str(widget).startswith(str(row)):
            self._close_preview()

    def _cancel_hover(self):
        if self.hover_job is not None:
            self.window.after_cancel(self.hover_job)
            self.hover_job = None

    def _inspect_offer(self, row, card, offer=None):
        self._cancel_hover()
        if self.preview_pinned and self.preview and self.preview.winfo_exists() and self.preview_card is card:
            self._close_preview()
            return
        self._show_offer(row, card, offer, pinned=True)

    def _offer_notes(self, offer):
        """Captions over the listed modifiers: side, tier, affix name and roll range, as GGG names them."""
        notes = {}
        sides = {"P": self.text("Präfix", "Prefix"), "S": self.text("Suffix", "Suffix")}
        for line, tier, name, ranges in getattr(offer, "affixes", ()):
            letter, number = (tier[:1].upper(), tier[1:]) if tier[:1].isalpha() else ("", tier)
            parts = [" ".join(part for part in (sides.get(letter, ""), f"T{number}" if number else "") if part)]
            parts += [name, ranges]
            note = " · ".join(part for part in parts if part)
            if note:
                notes[_display_line(line, self.language)] = note
        return notes

    def _show_offer(self, row, card, offer, *, pinned):
        self._cancel_hover()
        if not row.winfo_exists():
            return
        self._close_preview()
        popup = self.preview = tk.Toplevel(self.window)
        # Shown once at its size and place: mapped by the idle tasks below, it showed at its first measure (416x296)
        # and jumped twice (round 2 of the night run 19.12.2026).
        popup.withdraw()
        self.preview_card, self.preview_pinned = card, pinned
        popup.transient(self.window)
        if not pinned:
            # A hover card takes no focus and has no title bar; it closes when the mouse leaves the listing.
            popup.overrideredirect(True)
        popup.attributes("-topmost", True)  # the trade window it belongs to stays on top, too
        popup.title(card.title)
        popup.bind("<Escape>", lambda _: self._close_preview())
        popup.configure(bg=self.shell)
        rendered = render_item_card(popup, card, self.theme, px=self.px,
                                    font=lambda size, weight: (self.family, size, weight),
                                    notes=self._offer_notes(offer))
        inset = self.px(8)
        footer = None
        if offer and (when := listing_time(offer.listed, self.language)):
            listed = self.text(f"Eingestellt {listing_age(offer.listed, 'de')} · {when}",
                               f"Listed {listing_age(offer.listed, 'en')} · {when}")
            # Packed first at the bottom, so a card taller than measured cannot push it out.
            footer = self._label(popup, listed, color=self.colors.muted, points=8)
            footer.pack(side="bottom", fill="x", padx=inset, pady=(self.px(5), inset))
        rendered.pack(fill="both", expand=True, padx=inset, pady=(inset, 0 if footer else inset))
        width = self.px(310)
        # The card wraps its lines to its width; tell it that width before measuring its height.
        # Tk delivers the event only to a window that exists, so create it first.
        rendered.winfo_id()
        rendered.event_generate("<Configure>", width=width - 2 * inset)
        popup.update_idletasks()
        height = popup.winfo_reqheight()
        left = row.winfo_rootx() - width - self.px(7)
        if left < 0:
            # Beside the window on the right; the card must not cover the listing the mouse rests on.
            right = self.window.winfo_rootx() + self.window.winfo_width() + self.px(7)
            left = right if right + width <= popup.winfo_screenwidth() else row.winfo_rootx()
        top = min(row.winfo_rooty(), popup.winfo_screenheight() - height - self.px(42))
        popup.geometry(f"{width}x{height}{left:+d}{max(0, top):+d}")
        # At its real width the card can wrap a line more than measured; then it grows to fit.
        popup.update_idletasks()
        if (needed := popup.winfo_reqheight()) > height:
            top = min(row.winfo_rooty(), popup.winfo_screenheight() - needed - self.px(42))
            popup.geometry(f"{width}x{needed}{left:+d}{max(0, top):+d}")
        settled = []

        def on_screen(event):
            # The card's header draws at its real width only (poe2_item_frame.ItemHeader), which Tk lays out once the
            # window is mapped: a name on two lines took 4 pixels more on screen and cut the card's last line. Laid
            # out then, the card grows to fit, in place.
            if event.widget is not popup or settled:
                return
            settled.append(True)
            popup.update_idletasks()
            shown = popup.winfo_height()
            if popup.winfo_exists() and (more := popup.winfo_reqheight()) > shown > 1:
                top = min(row.winfo_rooty(), popup.winfo_screenheight() - more - self.px(42)) if row.winfo_exists() \
                    else popup.winfo_rooty()
                popup.geometry(f"{width}x{more}{left:+d}{max(0, top):+d}")

        popup.bind("<Map>", on_screen, add="+")
        popup.deiconify()
        if pinned:
            self.looks.dress(popup, caption=self.colors.bar)

    def _close_preview(self):
        self._cancel_hover()
        if self.preview and self.preview.winfo_exists():
            self.preview.destroy()
        self.preview, self.preview_card, self.preview_pinned = None, None, False

    def _scroll(self, event, direction):
        if isinstance(event.widget, (ttk.Combobox, tk.Text)):
            return
        self.canvas.yview_scroll(direction, "units")
        return "break"

    def _canvas_configured(self, event):
        self.canvas.itemconfigure(self.contents, width=event.width)
        self._update_region()

    def _update_region(self):
        """The scroll region is never shorter than the view. A shorter one lets Tk scroll the content down and
        leaves an empty band above it."""
        canvas = self.canvas
        bottom = (canvas.bbox(self.contents) or (0, 0, 0, 0))[3]
        canvas.configure(scrollregion=(0, 0, max(1, canvas.winfo_width()), max(bottom, canvas.winfo_height(), 1)))

    def _body_configured(self, _):
        self._update_region()
        if self.fit_job is None and self.window.winfo_ismapped():
            self.fit_job = self.window.after_idle(self._fit_height)

    # True while _fit_to_content measures the content and sizes the window itself.
    fitting = False

    def _fit_height(self):
        self.fit_job = None
        if self.fitting:
            return
        window, px = self.window, self.px
        extra = self.body.winfo_reqheight() - self.canvas.winfo_height()
        if extra <= 0:
            # A window the player made smaller keeps its size: its content did not grow.
            return
        # The packer arranges in idle tasks of its own: read at once, the content's height fell short of its final
        # one and the window grew twice (detailed view 784, 934, 1148 px; round 2 of the night run 19.12.2026).
        # Settled first, one growth; a growth the settling queues waits meanwhile.
        self._settle()
        if not window.winfo_exists():
            return
        extra = self.body.winfo_reqheight() - self.canvas.winfo_height()
        if extra <= 0:
            return
        x, y = window_origin(window)
        width, height = window.winfo_width(), window.winfo_height()
        _, top, _, bottom = self._work_area(window)
        fitted = min(height + extra, bottom - top - px(52))
        if fitted > height:
            if self.centered_at is not None:
                # A window the player has not moved stays in the middle of the screen as it grows.
                x, y = self.centered_at[0], self._centered_top(top, bottom, fitted)
                self.centered_at = (x, y)
                self._place_content(x, y, width, fitted)
            else:
                y = max(top, min(y, bottom - fitted - px(40)))
                place_window(window, x, y, width, fitted)

    def _opening_height(self, height):
        """The height the window opens at, given its content's; a view may ask for more."""
        return height

    def _opening_left(self, left, right, width):
        """Where the content opens: in the middle of the screen the HUD is on, wherever the HUD itself sits."""
        return left + max(0, right - left - width) // 2

    def _centered_top(self, top, bottom, height):
        """The top of the content: the window with its title bar centred, the title bar never above the screen and the
        actions never closer to the bottom than they need to stay clear of the taskbar."""
        title = self._frame_insets()[1]
        frame = max(top, min(top + (bottom - top - height - title) // 2, bottom - height - title - self.px(40)))
        return frame + title

    def _frame_insets(self):
        window = self.window
        if window.winfo_ismapped():
            origin = window_origin(window)
            insets = (window.winfo_rootx() - origin[0], window.winfo_rooty() - origin[1])
            # A window still on its way to the screen reports nonsense, a frame is never that wide; and before KWin
            # has framed it, it reads as having none: a frame once seen stays.
            if all(0 <= inset <= self.px(80) for inset in insets) and any(insets):
                TradeDialog.frame_insets = insets
        return TradeDialog.frame_insets

    def _place_content(self, x, y, width, height):
        """Puts the window's content at (x, y): geometry() places the frame around it."""
        left, top = self._frame_insets()
        place_window(self.window, x - left, y - top, width, height)

    def _frame_settled(self, event=None):
        """The first window of a session learns its frame only once it shows (KWin frames it a moment after it is
        mapped, its Configure says so): it moves by that much, once."""
        if (event is not None and event.widget is not self.window) or self.frame_fixed:
            return
        if self.centered_at is not None and (insets := self._frame_insets()) != self.placed_with:
            # Once only: each move answers with a Configure of its own.
            self.placed_with, self.frame_fixed = insets, True
            _, top, _, bottom = self._work_area(self.window)
            height = self.window.winfo_height()
            self.centered_at = (self.centered_at[0], self._centered_top(top, bottom, height))
            self._place_content(*self.centered_at, self.window.winfo_width(), height)

    def _moved_by_hand(self, event):
        # Moving or resizing happens with a mouse button held; from then on the window stays where it was put.
        if event.widget is self.window and self.centered_at is not None and self.steady.held():
            self.centered_at = None

    def _on_destroy(self, event):
        if event.widget is not self.window:
            return
        for job in (self.league_job, self.request_job, self.fit_job, self.market_job, self.limit_job, self.leave_job,
                    self.show_job):
            if job is not None:
                self.window.after_cancel(job)
        # Without this every closed price window stayed in memory with all its widgets and pictures: Tcl still held
        # the trace callbacks, and they the dialog (Dauertest 19.12.2026).
        for variable, trace in self.traces:
            try:
                variable.trace_remove("write", trace)
            except tk.TclError:
                pass
        self.traces.clear()

    def _watch(self, variable, callback):
        """trace_add that ends with the window, see _on_destroy."""
        self.traces.append((variable, variable.trace_add("write", callback)))

    def _work_area(self, anchor):
        native = getattr(self.app, "native", None)
        if native and not anchor.winfo_viewable():
            # A hidden HUD ("Nur Preis-Check") has no place of its own: the check opens where the mouse is, in game.
            return native.work_area(point=anchor.winfo_pointerxy()) or (
                0, 0, anchor.winfo_screenwidth(), anchor.winfo_screenheight())
        x, y = anchor.winfo_rootx(), anchor.winfo_rooty()
        w, h = anchor.winfo_width(), anchor.winfo_height()
        workarea = native.work_area(rect=(x, y, x + w, y + h)) if native else None
        return workarea or (0, 0, anchor.winfo_screenwidth(), anchor.winfo_screenheight())

    def _show(self, owner):
        window, px = self.window, self.px
        left, top, right, bottom = self._work_area(owner)
        width = min(px(self.WIDTH), max(1, right - left - px(20)))
        self.canvas.itemconfigure(self.contents, width=max(1, width - 2))
        self.open_width = width
        window.update_idletasks()
        self.canvas.configure(height=max(px(self.MIN_VIEWPORT_HEIGHT), self.body.winfo_reqheight()))
        window.update_idletasks()
        # The content is placed, so the window takes its height from it rather than from Tk's request.
        height = min(self._opening_height(self.content.winfo_reqheight()), max(1, bottom - top - px(52)))
        x = self._opening_left(left, right, width)
        y = self._centered_top(top, bottom, height)
        self.centered_at = (x, y)
        self.placed_with = left_in, top_in = self._frame_insets()
        window.geometry(f"{width}x{height}+{x - left_in}+{y - top_in}")
        window.minsize(min(px(420), width), min(px(305), height))
        bind_split(window, "<Map>", self._frame_settled)
        bind_split(window, "<Configure>", self._frame_settled)
        if self.SHOW_WHEN_READY:
            self.show_job = window.after(self.SHOW_WAIT, self._reveal)
            return
        # Shown once what the opening starts right after this stands: the search a copied item starts by itself
        # (search_on_open) puts its state into the window, in the Verdict a line and a price more, and the window
        # grew by them on screen right after it showed (round 2 of the night run 19.12.2026).
        self.show_job = window.after_idle(self._reveal_fitted)

    def _reveal_fitted(self):
        self.show_job = None
        if not self.shown and self.window.winfo_exists():
            # Only ever larger: an empty check keeps the room _show gives it (MIN_VIEWPORT_HEIGHT).
            self._settle()
            if self.window.winfo_exists() and self.body.winfo_reqheight() > float(self.canvas.cget("height")):
                self._fit_to_content()
        self._reveal()

    def _settle(self):
        """Lays the content out now; the window's own growth it queues waits meanwhile (_fit_height)."""
        fitting, self.fitting = self.fitting, True
        try:
            self.window.update_idletasks()
        finally:
            self.fitting = fitting

    def _reveal(self):
        """Puts the window on screen, once: at once, or for SHOW_WHEN_READY once its content stands."""
        if self.show_job is not None:
            self.window.after_cancel(self.show_job)
            self.show_job = None
        window = self.window
        if self.shown or not window.winfo_exists():
            return
        self.shown = True
        window.deiconify()
        self.looks.dress(window, caption=self.colors.bar)
        if self.focus_on_show is not None:
            self._take_focus()

    def _take_focus(self):
        focus, forced = self.focus_on_show
        self.focus_on_show = None
        if focus is not None and focus.winfo_exists():
            if forced:
                focus.focus_force()
            else:
                focus.focus_set()
