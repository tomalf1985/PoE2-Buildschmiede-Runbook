"""The Runbook options: pages by situation in the game and for the Runbook itself, a search that shows the matching
options to change right where they are found, and every setting the HUD offers (Fabi's draft "Optionen A + Suche
aus C", approved 20.12.2026: "sieht gut aus, kannst du so machen"). poe2_settings_catalog says which option stands on
which page and how the search finds it; this module builds the window."""

from __future__ import annotations

from collections.abc import Mapping
import time
import tkinter as tk
import webbrowser
from tkinter import font as tkfont, ttk
from types import SimpleNamespace

import server
from plattform import IS_LINUX, IS_WINDOWS
from poe2_boss_clips import BossClipStore
from poe2_build_import_interface_controls import PlanLooks, photo, surface_grid
from poe2_experience import DEFAULT_GUIDE_MODE, EXPERIENCE_LEVELS, PRICE_VIEW
from poe2_game_panels import BOSS_FIGHT, CONTROLLER_PANEL, CONTROLLER_PANEL_NAME, PANEL_NAMES, PANEL_STATUS
from poe2_hotkeys import (HIDEOUT_ACTION, HUD_HOTKEYS, ITEM_CHECK_ACTION, MODIFIER_KEYSYMS, RUNBOOK_KEY_ACTIONS,
                          RUNESHAPE_ACTION, PadCapture, display_hotkey, hotkey_binding, pad_text, pressed_hotkey,
                          shared_runbook_key)
from poe2_hud_icons import hud_icon
from poe2_language import ui_text
from poe2_overlay_base import (
    BUTTON_BG, CARD_ACCENTS, CARD_BACKGROUNDS, DEFAULT_FONT_STYLE, DEFAULT_THEME, ERROR_LOG, FONT_STYLES,
    HUD_HEIGHT_LIMIT, HUD_QUICK, HUD_TABS, MENU_BACKGROUNDS, MENU_LAYOUT_SETTLE_MS, MODE_LABELS, PANEL_EDGE,
    PANEL_VISIBILITY_MODES, ROUTE_STAGE_LIMIT_MS, ROUTE_STAGE_POLL_MS, SEARCH_BAR_SECTIONS,
    THEME_APPEARANCE, THEMES, TOP_BAR_EDGES, VERTICAL_PAGE_HEIGHTS, theme_label,
)
from poe2_overlay_controls import (AutoHideScrollbar, BrassSlider, FlowRow, SettingsSwitch, bind_own, bind_wheel,
                                   brand_title, watch)
from poe2_overlay_layout import HUD_MIN_SIZE, TEXT_BOOST
from poe2_overlay_lookup import game_settings_guide
from poe2_overlay_theme_art import (
    CHRISTMAS_MOTIF, CLASSIC, mix_color, paint_christmas_ornaments, paint_christmas_scene,
)
from poe2_overlay_version import APP_NAME, DISPLAY_LABEL, PACKAGE_CHANNEL
from poe2_problem_report_ui import open_problem_report
from poe2_round_art import CARD_RADIUS, disc, pill_image
from poe2_second_character import second_character_summary
from poe2_settings_catalog import (BY_ID, DEFAULT_PAGE, G, OLD_PAGES, OPTIONS, PAGE_GROUPS, PAGES, PRICE_KEY_HELP,
                                   QUESTIONS, RUNBOOK_KEY_HELP, RUNBOOK_KEY_NOTE, SECTIONS, search)

# The three places of the Runbook as small pictures (Fabi's draft of 20.12.2026), in a box of 120 × 68:
# (shape, part, x0, y0, x1, y1). "Zweitmonitor" stands beside the two layouts although the game keeps it as its own
# switch (second_monitor_mode): the layout chosen before stays saved for the way back.
LAYOUT_CHOICES = (("standard", ("Klassisch", "Classic")),
                  ("top_bar", ("Vertikale Symbolleisten", "Vertical icon bars")),
                  ("second_monitor", ("Zweitmonitor", "Second monitor")))
LAYOUT_PICTURES = {
    "standard": (
        ("rect", "g", 0, 0, 120, 68), ("oval", "g2", 42, 24, 102, 56), ("rect", "p", 7, 6, 39, 62),
        ("oval", "l", 9.4, 8.4, 12.6, 11.6), ("rect", "l", 17, 9, 29, 11), ("rect", "a", 9.5, 14, 15.5, 17.5),
        ("rect", "s", 16.5, 14, 22.5, 17.5), ("rect", "s", 23.5, 14, 29.5, 17.5), ("rect", "s", 30.5, 14, 36.5, 17.5),
        ("rect", "f", 9.5, 20, 36.5, 23), ("rect", "f", 9.5, 26, 36.5, 39), ("rect", "l", 11.5, 29, 31.5, 30.6),
        ("rect", "l", 11.5, 32.5, 26.5, 34.1), ("rect", "f", 9.5, 42, 22.5, 47), ("rect", "f", 23.5, 42, 36.5, 47),
        ("rect", "f", 9.5, 49, 22.5, 54), ("rect", "a", 23.5, 49, 36.5, 54)),
    "top_bar": (
        ("rect", "g", 0, 0, 120, 68), ("oval", "g2", 26, 30, 94, 58), ("rect", "p", 31, 4, 89, 23),
        ("rect", "l", 34, 7, 37.4, 10.4), ("rect", "l", 39, 7, 42.4, 10.4), ("rect", "l", 34, 12.5, 37.4, 15.9),
        ("rect", "l", 39, 12.5, 42.4, 15.9), ("rect", "l", 46, 7.5, 60, 9.9), ("rect", "l", 46, 12, 74, 13.6),
        ("rect", "l", 46, 15.5, 68, 17.1), ("rect", "a", 80, 5.5, 86, 8.5), ("rect", "s", 80, 9.7, 86, 12.7),
        ("rect", "s", 80, 13.9, 86, 16.9), ("rect", "s", 80, 18.1, 86, 21.1), ("rect", "d", 31, 25.5, 89, 40.5)),
    "second_monitor": (
        ("rect", "g", 3, 9, 58, 44), ("oval", "g2", 13, 19, 49, 37), ("rect", "s", 27, 44, 34, 49),
        ("rect", "s", 21, 49, 40, 51), ("rect", "p", 62, 9, 117, 44), ("rect", "t", 62.4, 9.4, 116.6, 12.8),
        ("rect", "a", 65, 15, 76, 18.4), ("rect", "s", 77.5, 15, 88.5, 18.4), ("rect", "s", 90, 15, 101, 18.4),
        ("rect", "s", 102.5, 15, 113.5, 18.4), ("rect", "f", 65, 20.5, 113.5, 23.1), ("rect", "f", 65, 25, 113.5, 33),
        ("rect", "l", 67, 27.3, 97, 28.8), ("rect", "l", 67, 30, 89, 31.5), ("rect", "f", 65, 35, 88.8, 38.6),
        ("rect", "a", 89.7, 35, 113.5, 38.6), ("rect", "s", 86, 44, 93, 49), ("rect", "s", 80, 49, 99, 51)),
}
# (fill, outline) of each part, not chosen and chosen: pictures of the HUD, the same in every theme.
LAYOUT_PARTS = {
    "g": (("#262a30", ""), ("#262a30", "")), "g2": (("#2f343b", ""), ("#2f343b", "")),
    "p": (("#1a1d22", "#60666e"), ("#1a1d22", "#9dbbe0")), "l": (("#6a7078", ""), ("#d9dce0", "")),
    "f": (("#2c3036", ""), ("#2c3036", "")), "a": (("#4a5e76", ""), ("#5b86b8", "")),
    "s": (("#4a4e54", ""), ("#4a4e54", "")), "d": (("", "#60666e"), ("", "#9dbbe0")),
    "t": (("#0e0f11", ""), ("#0e0f11", "")),
}
# A key on two actions: the field's text turns to this orange (draft: "Diese Taste ist doppelt belegt").
DOUBLED_KEY = "#d39a63"
# Search: the results follow the typing after this pause (ms), so a word typed fast builds its cards once.
SEARCH_DELAY_MS = 90
# What a page's build adds to the scope of the pages; the part a page built later paints and dresses alone.
SCOPE_LISTS = ("texts", "rows", "buttons", "entries", "boxes", "segments", "icon_switches", "keys", "sliders",
               "infos", "thumbs", "links", "flows", "refresh")


class PagedRows(Mapping):
    """The rows or key fields of the options by id, though a page builds only when it first shows (2.2): asking
    for one builds its page, going through all of them builds every page. Tests and the HUD reach single options
    through it, as before the pages were built on demand."""

    def __init__(self, items, page_of, build, build_all, missing=None):
        self._items, self._page_of, self._build, self._build_all = items, page_of, build, build_all
        self._missing = missing

    def __getitem__(self, key):
        if key not in self._items:
            page = self._page_of(key)
            if page is not None:
                self._build(page)
            if key not in self._items and self._missing is not None:
                self._missing(key)
        return self._items[key]

    def __iter__(self):
        self._build_all()
        return iter(dict(self._items))

    def __len__(self):
        self._build_all()
        return len(self._items)


def draw_layout(canvas, choice, selected, width):
    """One of the three places of the Runbook as a small picture `width` pixels wide."""
    scale = width / 120
    canvas.delete("all")
    canvas.configure(width=width, height=round(68 * scale))
    line = max(1, round(.8 * scale))
    for shape, part, *box in LAYOUT_PICTURES[choice]:
        x0, y0, x1, y1 = (round(value * scale) for value in box)
        fill, outline = LAYOUT_PARTS[part][bool(selected)]
        options = {"fill": fill, "outline": outline, "width": line if outline else 0}
        if part == "d":
            options["dash"] = (2, 2)
        draw = canvas.create_oval if shape == "oval" else canvas.create_rectangle
        draw(x0, y0, max(x1, x0 + 1), max(y1, y0 + 1), **options)


def card_corners(widget, fill, edge, ground, radius, cache):
    """Smooth rounded corners over a flat widget with a one-pixel ring: four small images in its corners."""
    key = (fill, edge, ground, radius)
    if key not in cache:
        size = 2 * (radius + 1) + 1
        grid = surface_grid(size, size, radius, fill, edge, ground)
        half = radius + 1
        cache[key] = [photo(widget, tuple(row[x:x + half] for row in grid[y:y + half]))
                      for x, y in ((0, 0), (size - half, 0), (size - half, size - half), (0, size - half))]
    corners = getattr(widget, "plan_corners", None)
    if corners is None:
        corners = widget.plan_corners = [tk.Label(widget, bd=0, highlightthickness=0, padx=0, pady=0)
                                         for _ in range(4)]
    for label, image, (relx, rely, anchor) in zip(corners, cache[key], ((0, 0, "nw"), (1, 0, "ne"), (1, 1, "se"),
                                                                        (0, 1, "sw"))):
        label.configure(image=image, bg=fill)
        label.place(relx=relx, rely=rely, anchor=anchor, bordermode="outside")
        label.lift()


class OptionSearchField(tk.Frame):
    """The field atop the options: a magnifier, the field with its example, the Ctrl+F hint and a cross that ends
    the search."""

    def __init__(self, parent, px, on_clear):
        super().__init__(parent)
        self.px = px
        self.english = False
        self.on_ring = None
        self.query = tk.StringVar(self)
        self.box = tk.Frame(self, bd=0, highlightthickness=1)
        self.box.pack(fill="x")
        self.box.columnconfigure(1, weight=1)
        self.icon = tk.Label(self.box, bd=0)
        self.icon.grid(row=0, column=0, sticky="ns", padx=(px(10), px(7)))
        self.entry = tk.Entry(self.box, width=1, textvariable=self.query)
        self.entry.grid(row=0, column=1, sticky="nsew", ipady=px(6))
        self.prompt = tk.Label(self.box, anchor="w", padx=0, bd=0)
        self.shortcut = tk.Label(self.box, padx=px(5), pady=px(1), bd=0)
        self.shortcut.grid(row=0, column=2, padx=px(7))
        self.clear = tk.Label(self.box, bd=0, cursor="hand2", padx=px(4))
        self.clear.bind("<Button-1>", lambda _event: on_clear())
        self.active = False
        self.focus_color = self.border_color = self.box.cget("highlightbackground")
        for widget in (self.icon, self.prompt, self.shortcut):
            widget.bind("<Button-1>", self.focus_search)
        self.entry.bind("<FocusIn>", self.sync, add="+")
        self.entry.bind("<FocusOut>", self.sync, add="+")
        self.trace = self.query.trace_add("write", self.sync)

    def focus_search(self, _event=None):
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        return "break"

    def set_language(self, language):
        self.english = language == "en"
        self.prompt.configure(text="What do you want to change? For example: Runbook is too big" if self.english
                              else "Was willst du ändern? Zum Beispiel: Runbook ist zu groß")
        self.shortcut.configure(text="Ctrl+F" if self.english else "Strg+F")

    def set_active(self, active):
        self.active = active
        self.sync()

    def sync(self, *_):
        if not self.winfo_exists():
            return
        focused = self.focus_get() is self.entry
        if self.query.get() or focused:
            self.prompt.place_forget()
        else:
            self.prompt.place(in_=self.entry, relwidth=1, relheight=1)
            self.prompt.lift()
        if self.active:
            self.clear.grid(row=0, column=3, sticky="ns", padx=(0, self.px(8)))
        else:
            self.clear.grid_remove()
        color = self.focus_color if focused else self.border_color
        self.box.configure(highlightbackground=color, highlightcolor=color)
        if self.on_ring is not None:
            self.on_ring(color)

    def apply_theme(self, theme, family, icon):
        font = (family, -self.px(40 / 3 * TEXT_BOOST))
        muted = mix_color(theme.text, theme.field_color, 0.30)
        self.focus_color, self.border_color = theme.accent, theme.edge
        self.configure(bg=theme.panel)
        self.box.configure(bg=theme.field_color)
        self.icon.configure(image=icon("lookup", self.px(16), muted), bg=theme.field_color)
        self.clear.configure(image=icon("close", self.px(14), muted), bg=theme.field_color)
        self.prompt.configure(bg=theme.field_color, fg=muted, font=font)
        self.shortcut.configure(bg=theme.control, fg=muted, font=(family, -self.px(11), "bold"))
        self.entry.configure(bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                             relief="flat", bd=0, highlightthickness=0, font=font)
        self.sync()

    def destroy(self):
        self.query.trace_remove("write", self.trace)
        super().destroy()


class SettingsDialogMixin:
    """Methods of StandaloneOverlay, kept apart to keep the HUD module readable."""

    def _runbook_key_possible(self):
        """Whether "Item prüfen" may share the book's key (the Runbook key): only where the game can be made to copy
        the item under the mouse, else the key would never read the book in game (Linux without XTEST)."""
        return self.native is None or bool(getattr(self.native, "game_chat_hotkey", False))

    def _capture_hotkey(self, entry, changed=None):
        """The field takes the key pressed in it instead of typed text. Backspace or Delete alone empties it, Tab
        and Escape keep their usual meaning. A key the Runbook already uses globally never reaches the field: while
        the field has focus, poll_hotkeys hands such a key to it instead of running its action. `changed()` runs
        after the field took a key or was emptied."""
        held = set()
        pad = {"job": None, "capture": None}
        read_pad = getattr(self.native, "controller_buttons", None) if getattr(
            self.native, "controller_hotkeys", False) else None

        def take(text):
            entry.delete(0, "end")
            entry.insert(0, display_hotkey(text, self.language == "en"))
            if changed is not None:
                changed()

        def poll_pad():
            # A controller combination pressed while the field has focus goes into it like a key.
            pad["job"] = None
            buttons = read_pad()
            if buttons is None:
                return
            if pad["capture"] is None:
                pad["capture"] = PadCapture(buttons)
            elif mask := pad["capture"].update(buttons):
                take(pad_text(mask, self.language == "en"))
            pad["job"] = entry.after(40, poll_pad)

        def stop_pad():
            if pad["job"] is not None:
                entry.after_cancel(pad["job"])
            pad["job"] = pad["capture"] = None

        def focus_in(_event=None):
            held.clear()
            self.hotkey_capture = take
            if read_pad is not None and pad["job"] is None:
                poll_pad()

        def focus_out(_event=None):
            held.clear()
            stop_pad()
            if getattr(self, "hotkey_capture", None) is take:
                self.hotkey_capture = None

        def press(event):
            if event.keysym in MODIFIER_KEYSYMS:
                held.add(MODIFIER_KEYSYMS[event.keysym])
                return "break"
            modifiers = set(held)
            if event.state & 0x1:
                modifiers.add("shift")
            if event.state & 0x4:
                modifiers.add("ctrl")
            if event.keysym in ("Tab", "ISO_Left_Tab", "Escape") and not modifiers - {"shift"}:
                return None
            if event.keysym in ("BackSpace", "Delete") and not modifiers:
                entry.delete(0, "end")
                if changed is not None:
                    changed()
                return "break"
            if event.keysym == "Return" and not modifiers:
                return None
            text = pressed_hotkey(event.keysym, event.char, modifiers, self.language == "en",
                                  virtual_key=event.keycode if IS_WINDOWS else None)
            if text:
                entry.delete(0, "end")
                entry.insert(0, text)
                if changed is not None:
                    changed()
            return "break"

        def release(event):
            held.discard(MODIFIER_KEYSYMS.get(event.keysym))

        entry.bind("<KeyPress>", press)
        entry.bind("<KeyRelease>", release, add="+")
        entry.bind("<FocusIn>", focus_in, add="+")
        entry.bind("<FocusOut>", focus_out, add="+")
        entry.bind("<Destroy>", focus_out, add="+")
        # Pasting would bypass the key check; the field shows only what was pressed.
        for sequence in ("<<Paste>>", "<<PasteSelection>>", "<Button-2>"):
            entry.bind(sequence, lambda _event: "break")

    def settings_context_page(self):
        """The page the gear and the tray open the options on: where the player is ("gleich an der passenden
        Stelle", draft of 20.12.2026). Elsewhere the price check, the feature people come for."""
        guide = self.current
        section = getattr(guide, "guide_section", None)
        if section == "endgame" or getattr(guide, "endgame_mode", False):
            return "endgame"
        if section in ("quest", "build") and not self.price_check_only:
            return "kampagne"
        return DEFAULT_PAGE

    def open_settings(self, *, page=None):
        if self.welcome is not None:
            self.welcome.lift()
            return
        if self.current.lookup_dialog:
            self.current.lookup_dialog.destroy()
        # Callers from before the rebuild (HUD search, older menus) name the old pages.
        page = OLD_PAGES.get(page, page)
        if self.settings_open():
            if page is not None:
                self.settings.select_page(page)
            if self.settings.state() in {"iconic", "withdrawn"}:
                self.settings.deiconify()
            self.settings.lift()
            self.settings.focus_force()
            return
        # Back from the tutorial or the welcome the options open where they were.
        page = page or getattr(self, "settings_resume_page", None) or self.settings_context_page()
        self.settings_resume_page = None
        # Keep Options independent of HUD remaps and minimization.
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        self.settings = dialog
        style = ttk.Style(dialog)
        from poe2_build_import_interface_workspace import plan_palette

        # The look of the Build Import Interface: its palette, rounded buttons, fields, lists and cards.
        plan = {"looks": None, "palette": None, "family": None}
        corner_images, icon_images = {}, {}
        guide = self.current
        layout = guide.layout
        px = layout.px
        english = lambda: self.language == "en"

        def fpx(size):
            # Text in the options a size larger, like the HUD (Fabi, 18.12.2026).
            return px(size * TEXT_BOOST)

        def icon(name, size, color):
            # hud_icon paints a new picture on every call; the dialog keeps one per name, size and colour.
            key = (name, size, color)
            if key not in icon_images:
                icon_images[key] = hud_icon(dialog, name, size, color)
            return icon_images[key]

        # Everything a page or the search view built: its texts, what follows a change, the widgets the theme
        # dresses. The search view gets a fresh scope for each query, so nothing of the old results stays behind.
        def new_scope():
            return SimpleNamespace(texts=[], syncs={}, rows=[], dots={}, buttons=[], entries=[], boxes=[],
                                   segments=[], icon_switches=[], keys=[], sliders=[], infos=[], thumbs=[], links=[],
                                   flows=[], refresh=[])

        pages_scope = new_scope()
        results = {"scope": new_scope()}
        scope = [pages_scope]

        def scopes():
            return pages_scope, results["scope"]

        def word(value):
            if isinstance(value, tuple):
                return value[english()] if len(value) > 1 else value[0]
            if callable(value):
                return value()
            return ui_text(value, self.language)

        def caption(value):
            variable = tk.StringVar(dialog, word(value))
            scope[-1].texts.append((variable, value))
            return variable

        def on_sync(ident, callback):
            scope[-1].syncs.setdefault(ident, []).append(callback)

        def sync(ident):
            for each in scopes():
                for callback in each.syncs.get(ident, ()):
                    callback()

        left, top, right, bottom = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        # As wide as Fabi's draft of 20.12.2026: the search shows its cards in two columns.
        width = min(px(980), right - left - px(24))
        # One height for every page, the draft's 850 (Fabi, 20.12.2026: no jumping between pages); longer pages scroll.
        default_height = min(px(850), bottom - top - px(40))
        fit_job = None
        guide._clear_wheel_target()

        def restore_inputs():
            if fit_job is not None:
                dialog.after_cancel(fit_job)
            pending_keys = key_job["id"] is not None
            for job in (search_job["id"], key_job["id"], highlight["job"], page_stage["job"], *pending):
                if job is not None:
                    dialog.after_cancel(job)
            self.settings = None
            if pending_keys and not self.closed:
                # A key pressed just before closing still counts (not while the whole Runbook closes: its
                # windows are gone already).
                flush_keys()
            if not self.closed and self.hud_visible and self.current is guide:
                guide._sync_click_mode()
                guide._schedule_targets()

        # The dialog's own <Destroy> and <Configure> only: bound plainly, each of its widgets would call Python too.
        bind_own(dialog, "<Destroy>", restore_inputs)
        pending = set()

        def later(delay, callback):
            """An after-job that ends with the dialog: closed early, it would call a deleted Tcl command."""
            def run():
                pending.discard(job)
                callback()
            job = dialog.after(delay, run) if delay else dialog.after_idle(run)
            pending.add(job)
            return job

        bind_own(dialog, "<Configure>", guide._schedule_targets)

        dialog.attributes("-topmost", not self.second_monitor_mode)
        dialog.resizable(True, True)
        dialog.configure(bg=PANEL_EDGE, padx=0, pady=0)

        # Experience levels and what this computer offers decide which options show at all (as before the rebuild).
        first_steps = self.experience_level == "first_steps"
        appimage_running = False
        if PACKAGE_CHANNEL == "appimage":
            from plattform.companion_update_appimage import has_desktop_entry, running_appimage

            appimage_running = running_appimage()

        def needs_met(option):
            for need in option.needs:
                if need == "not_beginner":
                    met = not first_steps
                elif need == "mirror":
                    met = self.can_mirror_background
                elif need == "appimage":
                    met = appimage_running
                elif need == "hideout_key":
                    met = self._allows_hotkey(HIDEOUT_ACTION)
                else:
                    met = self.allows(need)
                if not met:
                    return False
            return True

        available = {option.id for option in OPTIONS if needs_met(option)}
        settings_pages = {}
        page_options = {key: [option for option in OPTIONS if option.page == key and option.id in available]
                        for key in PAGES}
        shown_pages = [key for key in PAGES if page_options[key]]

        # The values behind the options ------------------------------------------------------------------------------
        model = {}

        def dimension_ranges():
            if not self.second_monitor_mode and self.hud_layout == "top_bar":
                return layout.top_bar_dimensions()
            height_max = guide.height_limit()
            height_min = min(height_max, layout.px(HUD_MIN_SIZE[1] * layout.scale / 100))
            return {
                "width": layout.standard_width_limits(),
                "height": (height_min, height_max, min(height_max, self.prefs.get(HUD_HEIGHT_LIMIT, height_max))),
            }

        def slider_range(ident):
            if ident == "zoom":
                return 80, 160, layout.scale
            if ident == "transparency":
                return 0, 90, self.prefs.get("transparency", 0)
            return dimension_ranges()[ident]

        def adjust(key, value):
            value = int(float(value))
            if key in ("width", "height") and self.hud_layout == "top_bar" and not self.second_monitor_mode:
                layout.set_top_bar_size(key, value)
                guide._fit_objective_bar()
            elif key == "width":
                layout.set_standard_width(value)
            else:
                self.prefs[HUD_HEIGHT_LIMIT if key == "height" else key] = value
                if self.appearance_save:
                    self.root.after_cancel(self.appearance_save)
                self.appearance_save = self.root.after(220, self.flush_appearance)
                if key == "height":
                    if guide.showing_atlas:
                        guide.endgame._fit()
                    else:
                        guide._refit_route()
                    return
                if self.native:
                    if key == "transparency":
                        self.native.set_opacity(guide.window, self.overlay_alpha())
                else:
                    guide.window.attributes("-alpha", self.overlay_alpha() / 255)
                if self.speedrun_hud is not None:
                    self.speedrun_hud.apply_opacity()
                guide._schedule_targets()


        def bind(ident, get, put, default=None, kind=bool, *, coalesce=False):
            make = tk.BooleanVar if kind is bool else tk.IntVar if kind is int else tk.StringVar
            variable = make(dialog, get())
            model[ident] = SimpleNamespace(get=get, put=put, default=default, var=variable, coalesce=coalesce)
            return variable

        def save(**values):
            self.save_preferences(**values)

        def saved_and(key, refresh=None):
            def put(value):
                save(**{key: value})
                if refresh is not None:
                    refresh()
            return put

        def appearance(name):
            return lambda: THEME_APPEARANCE[self.theme_name][("card_background", "card_accents", "intensity")
                                                            .index(name)]

        bind("mode", lambda: self.mode, self.set_mode, DEFAULT_GUIDE_MODE, str)
        bind("context_tips", lambda: self.campaign_context_tips_enabled, self.set_campaign_context_tips_enabled,
             lambda: self.experience_level in {"first_steps", "campaign"})
        bind("campaign_book", lambda: self.prefs.get("campaign_book") is True,
             saved_and("campaign_book", guide.refresh_guide), False)
        dialog.late_act_guides = bind("late_acts", lambda: self.late_act_guides, self.set_late_act_guides, True)
        dialog.second_character = bind("second_character", lambda: self.second_character, self.set_second_character,
                                       False)
        for name in (option.id.split(":", 1)[1] for option in OPTIONS if option.id.startswith("section:")):
            bind(f"section:{name}", lambda name=name: name not in self.prefs.get("hidden_sections", []),
                 lambda value, name=name: self.set_section_visible(name, value), True)
        bind("checklist", lambda: self.checklist_enabled, self.set_checklist_enabled, True)
        for ident, key, default in (("checklist_detail", "focus_detail_checklist", False),
                                    ("checklist_fold", "checklist_fold_completed", True),
                                    ("checklist_hide", "checklist_hide_completed", False)):
            bind(ident, lambda key=key, default=default: self.prefs.get(key, default) is True,
                 saved_and(key, guide.refresh_guide), default)
        bind("auto_boss", lambda: self.auto_boss, self.set_auto_boss, True)
        bind("boss_visibility", lambda: self.boss_fight_visibility, self.set_boss_fight_visibility, "visible", str)
        bind("level", lambda: self.level_visible, self.set_level_visible, False)
        dialog.timer_visible = bind("timer", lambda: self.timer_visible, self.set_timer, False)
        bind("map_tips", lambda: self.prefs.get("map_tip_frequency") != "off",
             lambda value: save(map_tip_frequency="often" if value else "off"), True)
        bind("map_visibility", lambda: self.endgame_map_visibility, self.set_endgame_map_visibility, "collapse", str)

        from poe2_price_views import DEFAULT_PRICE_STYLE, PRICE_STYLES, price_style, view_choices, view_key

        bind("price_view", lambda: view_key(self), saved_and("item_check_view"), PRICE_VIEW, str)
        # Two prices to list for or the old range (Fabi, 20.12.2026); the next search shows it.
        bind("price_style", lambda: price_style(self), saved_and("item_check_price_style"), DEFAULT_PRICE_STYLE, str)
        # Off unless switched on: Escape and × close the window (Fabi, 18.12.2026).
        bind("close_on_leave", lambda: self.prefs.get("item_check_close_on_leave", False) is True,
             saved_and("item_check_close_on_leave"), False)
        # Off: a check spends one search; on, a second for Exalted and Divine listings (Fabi, 21.12.2026).
        bind("exact_searches", lambda: self.prefs.get("item_check_exact_searches", False) is True,
             saved_and("item_check_exact_searches"), False)
        bind("price_only", lambda: self.price_check_only, self.set_price_check_only, False)
        from poe2_trade_site import DEFAULT_TRADE_SITE, TRADE_SITE_CHOICES, TRADE_SITE_PREF, trade_site_choice

        # The trade site's language for "Trade ↗": automatic follows the game client (Abena_White, 20.12.2026).
        bind("trade_site", lambda: trade_site_choice(self), saved_and(TRADE_SITE_PREF), DEFAULT_TRADE_SITE, str)
        # Off: the book's narrow column of count and price; on, each row's name too (poe2_runeshape_ui.NAMES_PREF),
        # from the next book on (Fabi, 20.12.2026).
        bind("runeshape_names", lambda: self.prefs.get("runeshape_names", False) is True,
             saved_and("runeshape_names"), False)
        bind("website", lambda: self.website_enabled, self.set_website_enabled, True)
        bind("tooltips", lambda: self.tooltips_enabled, self.set_tooltips_enabled, True)
        bind("clips_staging", lambda: self.prefs.get("boss_clips_staging", False) is True,
             lambda value: select_clip_source(value), False)

        def set_theme(name):
            self.set_theme(name)
            for ident in ("card_background", "card_accents", "vivid"):
                model[ident].var.set(model[ident].get())
                sync(ident)
            color_settings(restyle=True)

        def set_font(style_name):
            self.set_font_style(style_name)
            color_settings(restyle=True)

        bind("theme", lambda: self.theme_name, set_theme, DEFAULT_THEME, str)
        bind("font", lambda: self.font_style, set_font, DEFAULT_FONT_STYLE, str)
        bind("zoom", lambda: layout.scale, lambda value: guide.zoom(value - layout.scale), 100, int, coalesce=True)
        bind("transparency", lambda: self.prefs.get("transparency", 0), lambda value: adjust("transparency", value),
             0, int, coalesce=True)
        bind("width", lambda: dimension_ranges()["width"][2], lambda value: adjust("width", value), None, int,
             coalesce=True)
        bind("height", lambda: dimension_ranges()["height"][2], lambda value: adjust("height", value), None, int,
             coalesce=True)

        def set_card_background(value):
            if value == "off" and self.card_background != "off" and not self._confirm_cards_off(dialog):
                return
            key = "beginner_card_background" if first_steps else "card_background"
            save(**{key: value})
            guide.apply_theme()

        def set_menu_background(value):
            save(menu_background=value)
            guide._style_chrome()
            guide._draw_header()
            guide._sync_click_mode()
            guide._schedule_targets()

        def set_intensity(value):
            save(color_intensity="strong" if value else "soft")
            guide.apply_theme()

        bind("card_background", lambda: self.card_background, set_card_background, appearance("card_background"), str)
        bind("card_accents", lambda: self.card_accents, saved_and("card_accents", guide.refresh_guide),
             appearance("card_accents"), str)
        bind("vivid", lambda: self.color_intensity == "strong", set_intensity,
             lambda: appearance("intensity")() == "strong")
        bind("red_green", lambda: self.red_green_aid, self.set_red_green_aid, False)
        bind("menu_background", lambda: self.menu_background, set_menu_background, "opaque", str)
        bind("solid_background", lambda: self.solid_hud_background, self.set_solid_hud_background, False)
        bind("see_through", lambda: self.prefs.get("linux_transparent", True) is True, self.set_mirrored_background,
             True)

        def set_place(value):
            if value == "second_monitor":
                self.set_second_monitor_mode(True)
                return
            if self.second_monitor_mode:
                self.set_second_monitor_mode(False)
            self.set_hud_layout(value)

        bind("layout", lambda: "second_monitor" if self.second_monitor_mode else self.hud_layout, set_place,
             "standard", str)
        bind("bar_edge", lambda: self.top_bar_edge, self.set_top_bar_edge, "top", str)
        bind("page_height", lambda: self.vertical_page_height, self.set_vertical_page_height, "compact", str)
        # Only over and in PoE2 and the Runbook (plattform.FocusGate): keys on by default, overlays off (see
        # apply_focus_rules); a change applies within a round.
        for ident, default in (("overlays_follow_game", False), ("hotkeys_follow_game", True)):
            bind(ident, lambda ident=ident, default=default: self.prefs.get(ident, default) is True,
                 saved_and(ident, self.apply_focus_rules), default)
        bind("quick", lambda: self.prefs.get("hud_quick_visible", True) is True,
             lambda value: self.set_hud_visibility("hud_quick_visible", visible=value), True)
        for key in HUD_QUICK:
            bind(f"quick:{key}", lambda key=key: key not in self.prefs.get("hidden_hud_quick", ()),
                 lambda value, key=key: self.set_hud_visibility("hidden_hud_quick", names=(key,), visible=value), True)
        bind("icon_labels", lambda: self.hud_icon_labels, self.set_hud_icon_labels, False)
        bind("favorites", lambda: self.favorites_enabled, self.set_favorites_enabled, False)
        mouse_passthrough = bind("mouse_passthrough", lambda: self.prefs.get("mouse_passthrough_when_locked") is True,
                                 self.set_locked_mouse_passthrough, False)
        dialog.sync_mouse_passthrough = lambda: (mouse_passthrough.set(model["mouse_passthrough"].get()),
                                                 refresh_marks())
        for key in HUD_TABS:
            bind(f"tab:{key}", lambda key=key: key not in self.prefs.get("hidden_hud_tabs", ()),
                 lambda value, key=key: self.set_hud_visibility("hidden_hud_tabs", names=(key,), visible=value), True)
        dialog.search_bar_visibility = {}
        for key in SEARCH_BAR_SECTIONS:
            if f"search_bar:{key}" in available:
                dialog.search_bar_visibility[key] = bind(
                    f"search_bar:{key}", lambda key=key: self.search_bar_visible(key),
                    lambda value, key=key: self.set_search_bar_visible(key, value),
                    lambda key=key: key == "lookup" or not self.vertical_hud_active)
        bind("collapse_hubs", lambda: self.prefs.get("collapse_in_hubs") is True,
             lambda value: self.set_collapse_in_hubs(value, hide=model["hide_hubs"].var.get()), False)
        bind("hide_hubs", lambda: self.prefs.get("hide_in_hubs") is True,
             lambda value: self.set_collapse_in_hubs(model["collapse_hubs"].var.get(), hide=value), False)
        bind("panels", lambda: self.collapse_when_panels_open, lambda value: save_panel_choices(value), True)
        bind("build_panels", lambda: self.build_guide_panels_visible, self.set_build_guide_panels_visible, True)
        bind("experience", lambda: self.experience_level, lambda value: self.set_experience(value), None, str)
        bind("language", lambda: self.language, lambda value: set_language(value), "hybrid", str)
        bind("welcome", lambda: self.show_welcome_on_start,
             lambda value: save(show_welcome_on_start=value, welcome_setup_completed=True))
        bind("tutorial", lambda: self.show_tutorial_on_start, saved_and("show_tutorial_on_start"))
        if appimage_running:
            # The entry as the switch left it: the desktop may take a moment to show the written file.
            menu_entry = {"on": has_desktop_entry()}

            def set_menu_entry(value):
                menu_entry["on"] = bool(value)
                self.set_appimage_menu_entry(value)

            bind("app_menu", lambda: menu_entry["on"], set_menu_entry)
        key_vars = {}
        for action in HUD_HOTKEYS:
            key_vars[action] = bind(
                f"key:{action}", lambda action=action: display_hotkey(self.keys.get(action, ""), english()),
                lambda value, action=action: put_key(action, value),
                lambda action=action: display_hotkey(HUD_HOTKEYS[action][1], english()), str)

        def same_key(first, second):
            first, second = (first or "").strip(), (second or "").strip()
            if first == second:
                return True
            binding = hotkey_binding(first) if first else None
            return binding is not None and binding == (hotkey_binding(second) if second else None)

        def default_of(ident):
            default = model[ident].default
            return default() if callable(default) else default

        def changed(ident):
            binding = model.get(ident)
            if binding is None or binding.default is None:
                return False
            value, default = binding.get(), default_of(ident)
            if ident.startswith("key:"):
                return not same_key(value, default)
            return value != default

        history = []

        def change(ident, value, *, record=True):
            """An option changed in the dialog: the app takes it, the history keeps the old value for undo."""
            binding = model[ident]
            old = binding.get()
            if value != old:
                binding.put(value)
            if not dialog.winfo_exists():
                return  # the experience level opens the options anew
            new = binding.get()
            if binding.var.get() != new:
                binding.var.set(new)
            if record and new != old:
                if history and history[0][0] == ident and binding.coalesce:
                    history[0] = (ident, history[0][1], new)
                    if history[0][1] == new:
                        history.pop(0)
                else:
                    history.insert(0, (ident, old, new))
                    del history[6:]
            after_change(ident)

        def after_change(ident):
            sync(ident)
            refresh_states()
            refresh_marks()
            if searching["on"]:
                refresh_history()

        def undo(index):
            if index < len(history):
                ident, old, _ = history.pop(index)
                change(ident, old, record=False)

        # Hotkeys: a key pressed in a field counts right away (draft "Gilt sofort"); the same key twice stops
        # that until one of them changes, the Runbook key (Item prüfen with the book's prices) excepted.
        key_job = {"id": None}
        runbook_note_at = [ITEM_CHECK_ACTION]

        def saved_key(action):
            return display_hotkey(self.keys.get(action, ""), english())

        def doubled_keys(keys):
            owners = {}
            for action, text in keys.items():
                binding = hotkey_binding(text) if text else None
                if binding is not None:
                    owners.setdefault(binding, []).append(action)
            doubled = {}
            for actions in owners.values():
                if len(actions) > 1 and set(actions) != set(RUNBOOK_KEY_ACTIONS):
                    for action in actions:
                        doubled[action] = [other for other in actions if other != action]
            return doubled

        def key_edited(action):
            if action in RUNBOOK_KEY_ACTIONS:
                runbook_note_at[0] = action
            show_key_state()
            # The Runbook key's lines follow the fields at once, before the key counts.
            if (sync_note := getattr(dialog, "sync_runbook_note", None)) is not None:
                sync_note()
            if key_job["id"] is not None:
                dialog.after_cancel(key_job["id"])
            key_job["id"] = dialog.after(250, save_keys)

        for action, variable in key_vars.items():
            # Every field of a key shares its variable: a key pressed in any of them counts after a short pause.
            watch(dialog, variable, lambda *_, action=action: key_edited(action))

        def flush_keys():
            wanted = {action: variable.get().strip() for action, variable in key_vars.items()}
            if not doubled_keys(wanted) and not all(same_key(wanted[action], saved_key(action)) for action in wanted):
                self.save_hotkeys(key_vars)

        def put_key(action, value):
            key_vars[action].set(value)
            save_keys(record=False)

        def save_keys(record=True):
            key_job["id"] = None
            if not dialog.winfo_exists():
                return
            wanted = {action: variable.get().strip() for action, variable in key_vars.items()}
            saved = {action: saved_key(action) for action in key_vars}
            if show_key_state() or all(same_key(wanted[action], saved[action]) for action in wanted):
                return
            before = dict(self.keys)
            # save_hotkeys checks and saves what the fields show (it reads them through .get()).
            self.save_hotkeys(key_vars)
            if self.keys == before:
                # Refused with its message (save_hotkeys): the fields show the saved keys again.
                for action, variable in key_vars.items():
                    variable.set(saved[action])
                show_key_state()
            elif record:
                for action in key_vars:
                    if not same_key(wanted[action], saved[action]):
                        history.insert(0, (f"key:{action}", saved[action], wanted[action]))
                del history[6:]
            sync("keys")
            refresh_marks()
            dialog.sync_runbook_note()
            if searching["on"]:
                refresh_history()

        def show_key_state():
            """Marks a key that two actions use; returns whether one does."""
            doubled = doubled_keys({action: variable.get().strip() for action, variable in key_vars.items()})
            if "entry" not in plan:
                return bool(doubled)
            for each in scopes():
                for entry, warning, action in each.keys:
                    if not entry.winfo_exists():
                        continue
                    others = doubled.get(action)
                    entry.configure(style=plan["bad_entry"] if others else plan["entry"])
                    if warning is not None:
                        if others:
                            names = ", ".join(f"„{HUD_HOTKEYS[other][0]}“" if not english()
                                              else f"“{ui_text(HUD_HOTKEYS[other][0], 'en')}”" for other in others)
                            warning.configure(text=("Also on " + names + ": choose another key." if english() else
                                                    "Liegt auch auf " + names + ". Wähle eine andere Taste."))
                            warning.grid()
                        else:
                            warning.grid_remove()
            return bool(doubled)

        # The window ---------------------------------------------------------------------------------------------------
        bar = tk.Frame(dialog, padx=px(16), pady=px(9))
        bar.pack(fill="x")
        bar_line = tk.Frame(dialog, height=1, bd=0)
        bar_line.pack(fill="x")
        bar.columnconfigure(1, weight=1)
        mark = tk.Label(bar, image=self.brand_mark(px(48)), bd=0)
        mark.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, px(9)))
        title = tk.Label(bar, textvariable=caption(lambda: APP_NAME), anchor="w", justify="left", bd=0, padx=0, pady=0)
        title.grid(row=0, column=1, sticky="ew")
        title.bind("<Configure>", lambda event: title.configure(wraplength=max(1, event.width)))
        port = tk.Label(bar, text=f"Port {self.http.server_port}", anchor="w", bd=0)
        port.grid(row=1, column=1, sticky="w", pady=(px(1), 0))
        plan_buttons_registry = pages_scope.buttons

        def plan_style(tone, ground, bold, prefix="Settings.", segment=None):
            # The interface's rounded button in the settings' own pixel font size, whatever Tk's point scaling.
            name = prefix + plan["looks"].button(tone, ground, size=10, bold=bold, segment=segment)
            style.configure(name, font=(plan["family"], -fpx(13), "bold" if bold else "normal"))
            return name

        def dress_button(button, tone, ground, bold):
            button.configure(style=plan_style(tone, getattr(plan["palette"], ground), bold))

        def plan_button(parent, tone="card", ground="card", *, bold=False, **options):
            button = ttk.Button(parent, cursor="hand2", takefocus=True, **options)
            scope[-1].buttons.append((button, tone, ground, bold))
            if plan["looks"] is not None:
                dress_button(button, tone, ground, bold)
            return button

        # A soft red: quitting ends the Runbook, not only this window (draft of 20.12.2026).
        finish_button = plan_button(bar, "quit", "bar", textvariable=caption(("Runbook beenden", "Quit Runbook")),
                                    command=self.close, padding=(px(12), px(5)))
        finish_button.grid(row=0, column=2, rowspan=2, sticky="e", padx=(px(10), 0))
        ornaments = tk.Canvas(bar, bd=0, highlightthickness=0, takefocus=False, width=1, height=1)
        sidebar_scene = {"visible": False}

        def draw_options_ornaments(event=None):
            ornaments.delete("christmas_ornament")
            ornaments.delete("christmas_scene")
            theme = self.theme
            start = max(title.winfo_x() + title.winfo_reqwidth(), port.winfo_x() + port.winfo_width()) + px(15)
            end = finish_button.winfo_x() - px(12)
            height = bar.winfo_height() - px(14)
            if theme.treatment.motif != CHRISTMAS_MOTIF or end - start < px(17) or height < px(13):
                ornaments.place_forget()
                return
            ornaments.configure(bg=bar.cget("bg"))
            ornaments.place(x=start, y=px(7), width=end - start, height=height)
            if not sidebar_scene["visible"] and paint_christmas_scene(ornaments, theme, (0, 0, end - start, height),
                                                                      px):
                return
            paint_christmas_ornaments(ornaments, theme, (0, 0, end - start, height), px, limit=5)

        for widget in (bar, title, port, finish_button):
            widget.bind("<Configure>", draw_options_ornaments, add="+")

        footer = tk.Frame(dialog, padx=px(12), pady=px(8))
        footer.pack(side="bottom", fill="x")
        footer_line = tk.Frame(dialog, height=1, bd=0)
        footer_line.pack(side="bottom", fill="x")
        settings_body = tk.Frame(dialog, bd=0)
        settings_body.pack(fill="both", expand=True)
        settings_body.columnconfigure(1, weight=1)
        settings_body.rowconfigure(0, weight=1)
        pane = tk.Frame(settings_body, bd=0)
        pane.grid(row=0, column=1, sticky="nsew", padx=(px(18), px(14)), pady=(px(12), px(4)))
        viewport = tk.Canvas(pane, bg=BUTTON_BG, bd=0, highlightthickness=0)
        scroll = ttk.Scrollbar(pane, orient="vertical", command=viewport.yview, style="Settings.Vertical.TScrollbar")

        def sync_scroll(first, last):
            scroll.set(first, last)
            if float(first) > 0 or float(last) < 1:
                if not scroll.winfo_manager():
                    scroll.place(in_=viewport, relx=1, x=-fpx(2), rely=0.02, relheight=0.96, anchor="ne")
                    scroll.lift()
            elif scroll.winfo_manager():
                scroll.place_forget()

        viewport.configure(yscrollcommand=sync_scroll)
        sheet = tk.Frame(viewport, padx=px(12), pady=px(8))
        gap = px(8)  # space between option cards
        row_gap = px(1)  # vertical space between rows inside a card
        footer_buttons = []
        action_columns = None

        # Navigation: IM SPIEL and RUNBOOK, the chosen page in the theme's blue with a signal bar at its left, a
        # dot where something differs from the default.
        nav = tk.Frame(settings_body, bd=0, highlightthickness=0)
        nav.grid(row=0, column=0, sticky="ns")
        nav.columnconfigure(1, minsize=px(10))
        nav.rowconfigure(0, weight=1)
        nav_view = tk.Canvas(nav, height=1, bd=0, highlightthickness=0)
        nav_view.grid(row=0, column=0, sticky="ns")
        nav_scroll = AutoHideScrollbar(nav, orient="vertical", command=nav_view.yview,
                                       style="Settings.Vertical.TScrollbar")
        nav_scroll.grid(row=0, column=1, sticky="ns")
        nav_view.configure(yscrollcommand=nav_scroll.set)
        nav_divider = tk.Frame(nav, width=px(1), bd=0)
        nav_divider.grid(row=0, column=2, rowspan=3, sticky="ns")
        status_rule = tk.Frame(nav, height=px(1), bd=0)
        status_rule.grid(row=1, column=0, columnspan=2, sticky="ew", padx=px(10))
        nav_status = tk.Frame(nav, padx=px(10), pady=px(9), bd=0)
        nav_status.grid(row=2, column=0, columnspan=2, sticky="ew")
        status_version = tk.Label(nav_status, text=DISPLAY_LABEL, bd=0, padx=0, pady=0)
        status_version.pack(fill="x", pady=(0, px(3)))
        update_button = plan_button(nav_status, "plain", "rail", compound="left", padding=(px(8), px(4)),
                                    textvariable=caption(("Nach Updates suchen", "Check for updates")),
                                    command=lambda: self.check_companion_update(manual=True))
        update_button.pack(fill="x")
        page_nav = tk.Frame(nav_view, pady=px(10))
        page_nav.columnconfigure(1, weight=1)
        nav_window = nav_view.create_window(0, 0, anchor="nw", window=page_nav)
        page_heading = tk.Frame(pane, bd=0)
        page_heading.columnconfigure(0, weight=1)
        page_title = tk.Label(page_heading, anchor="w", padx=px(12), pady=px(3), bd=0)
        page_title.grid(row=0, column=0, sticky="ew")
        page_subtitle = tk.Label(pane, anchor="w", justify="left", padx=px(12), pady=px(2), bd=0)
        page_subtitle.bind("<Configure>", lambda event: page_subtitle.configure(
            wraplength=max(1, event.width - 2 * px(12))))
        nav.lower(pane)
        nav_hint = tk.Label(dialog, bd=0, highlightthickness=1, padx=px(9), pady=px(6), wraplength=px(300),
                            justify="left")
        active_page = None
        compact_nav = None
        section_labels = []
        page_markers, page_buttons, page_dots = {}, {}, {}
        searching = {"on": False, "question": None}

        def draw_sidebar_christmas():
            nav_view.delete("christmas_scene")
            theme = self.theme
            sidebar_scene["visible"] = (theme.treatment.motif == CHRISTMAS_MOTIF and paint_christmas_scene(
                nav_view, theme, (px(6), page_nav.winfo_reqheight() + px(10),
                                  nav_view.winfo_width() - px(6), nav_view.winfo_height() - px(9)), px))
            draw_options_ornaments()

        def update_nav_region(event=None):
            content_height = page_nav.winfo_reqheight()
            visible_height = nav_view.winfo_height()
            nav_view.configure(scrollregion=(0, 0, nav_view.winfo_width(), max(content_height, visible_height)))
            if content_height <= visible_height:
                nav_view.yview_moveto(0)
            draw_sidebar_christmas()

        def fit_nav_view(event):
            nav_view.itemconfigure(nav_window, width=event.width)
            update_nav_region()
            button = dialog.focus_get()
            reveal_nav_button(button if button in page_buttons.values() else page_buttons.get(active_page))

        def reveal_nav_button(button):
            if button is None:
                return
            height = nav_view.winfo_height()
            top_edge = nav_view.canvasy(0)
            y = button.winfo_y()
            bottom_edge = y + button.winfo_height()
            if y < top_edge or bottom_edge > top_edge + height:
                nav_view.yview_moveto((y if y < top_edge else bottom_edge - height) / page_nav.winfo_reqheight())

        def show_explanation(widget, message, *, navigation=False):
            nav_hint.configure(text=message)
            x = widget.winfo_rootx() - dialog.winfo_rootx()
            y = widget.winfo_rooty() - dialog.winfo_rooty()
            if navigation:
                x = nav.winfo_rootx() + nav.winfo_width() - dialog.winfo_rootx() + px(3)
            else:
                y += widget.winfo_height() + px(4)
            nav_hint.update_idletasks()
            x = max(0, min(x, dialog.winfo_width() - nav_hint.winfo_reqwidth()))
            if y + nav_hint.winfo_reqheight() > dialog.winfo_height():
                y = widget.winfo_rooty() - dialog.winfo_rooty() - nav_hint.winfo_reqheight() - px(4)
            nav_hint.place(x=x, y=max(0, y))
            nav_hint.lift()

        def show_nav_hint(button, key=None):
            label = button.getvar(button.cget("textvariable"))
            if key is not None:
                detail = word(PAGES[key].lead)
                show_explanation(button, f"{label}\n{detail}" if compact_nav else detail, navigation=True)
            elif compact_nav:
                show_explanation(button, label, navigation=True)

        def arrange_navigation(body_width):
            nonlocal compact_nav
            if body_width <= 1:
                return
            # The rail grows with the larger text, so "Nach Updates suchen" keeps to it (Fabi, 18.12.2026).
            full_width = px(round(184 * TEXT_BOOST))
            compact = body_width < full_width + px(10) + gap + px(540)
            if compact == compact_nav:
                return
            compact_nav = compact
            nav_hint.place_forget()
            nav_width = px(54) if compact else full_width
            nav_view.configure(width=nav_width)
            for label in section_labels:
                label.grid_remove() if compact else label.grid()
            for button in page_buttons.values():
                button.configure(compound="none" if compact else "left")
            style_page_buttons()
            status_version.configure(anchor="center" if compact else "w")
            update_button.configure(compound="none" if compact else "left")
            # Keep the dialog's requested width constant when the rail narrows.
            content_request = body_request - nav_width - px(10) - px(1) - px(32)
            viewport.configure(width=max(1, content_request))
            queue_fit()

        def style_page_buttons():
            looks, colors = plan["looks"], plan["palette"]
            if looks is None:
                return
            rail = colors.rail
            for key, button in page_buttons.items():
                selected = key == active_page and not searching["on"]
                nav_icon = icon(PAGES[key].icon, px(16), colors.accent if selected else colors.muted)
                # A row of the rail: text from the left, a narrow rail shows the icon alone.
                name = plan_style("selected" if selected else "page", rail, selected,
                                  "Icon.Settings." if compact_nav else "Nav.Settings.")
                style.configure(name, anchor="center" if compact_nav else "w",
                                padding=(px(6), px(6)) if compact_nav else (px(10), px(7)))
                button.configure(image=nav_icon, style=name)
                page_markers[key].configure(bg=self.theme.signal_color if selected else rail)
                ground = colors.tones["selected" if selected else "page"][0]
                page_dots[key].configure(bg=ground, image=disc(dialog, px(8), signal_light(), signal_light()))
            refresh_marks()

        def sync_page_label():
            if searching["on"]:
                page_title.configure(text=word(("Suche", "Search")))
                page_subtitle.configure(text=word(("Direkt hier änderbar. Esc bringt dich zurück zur Seite.",
                                                   "Change them right here. Esc takes you back to the page.")))
                return
            page_title.configure(text=word(PAGES[active_page].name))
            page_subtitle.configure(text=word(PAGES[active_page].lead))

        page_stage = {"job": None, "key": None, "deadline": 0}
        shown_once = set()  # pages shown before: their native controls exist, no staging

        def cancel_page_stage():
            if page_stage["job"] is not None:
                dialog.after_cancel(page_stage["job"])
                page_stage["job"] = None
            if page_stage["key"] is not None:
                settings_pages[page_stage["key"]].place_forget()
                page_stage["key"] = None

        def finish_page_stage():
            page_stage["job"] = None
            key = page_stage["key"]
            if key is None or not dialog.winfo_exists():
                return
            frame = settings_pages[key]
            if time.monotonic() < page_stage["deadline"] and self.guide_type._layout_pending(frame):
                page_stage["job"] = dialog.after(ROUTE_STAGE_POLL_MS, finish_page_stage)
                return
            frame.place_forget()
            page_stage["key"] = None
            show_page(key)

        def select_page(key, *, staged=False):
            key = OLD_PAGES.get(key, key)
            if key not in settings_pages:
                return
            cancel_page_stage()
            if searching["on"]:
                end_search()
            width = sheet.winfo_width() - 2 * int(sheet.cget("padx"))
            if (staged and self.native and key != active_page and key not in shown_once and width > 1
                    and sheet.winfo_ismapped()):
                # A page shown for the first time creates its native controls. It is arranged
                # outside the viewport while the current page stays visible; shown once, it comes at once.
                build_page(key)
                settings_pages[key].place(x=-width - px(40), y=0, width=width)
                page_stage.update(key=key, deadline=time.monotonic() + ROUTE_STAGE_LIMIT_MS / 1000)
                page_stage["job"] = dialog.after(MENU_LAYOUT_SETTLE_MS, finish_page_stage)
                return
            show_page(key)

        def show_page(key):
            nonlocal active_page
            build_page(key)
            shown_once.add(key)
            clear_highlight()
            if active_page is not None:
                settings_pages[active_page].pack_forget()
            search_view.pack_forget()
            active_page = key
            sync_page_label()
            style_page_buttons()
            nav_hint.place_forget()
            later(0, lambda: reveal_nav_button(page_buttons.get(active_page)))
            settings_pages[key].pack(fill="x")
            viewport.yview_moveto(0)
            queue_fit()

        dialog.select_page = select_page
        dialog.current_page = lambda: active_page
        row = 0
        for section in SECTIONS:
            keys_in_section = [key for key in shown_pages if PAGES[key].section == section]
            if not keys_in_section:
                continue
            label = tk.Label(page_nav, anchor="w", bd=0, textvariable=caption(
                lambda section=section: "\u2009".join(word(SECTIONS[section]).upper())))
            section_labels.append(label)
            label.grid(row=row, column=1, sticky="ew", padx=(px(15), px(10)), pady=(px(13) if row else px(2), px(4)))
            row += 1
            for key in keys_in_section:
                settings_pages[key] = tk.Frame(sheet)
                page_markers[key] = tk.Frame(page_nav, width=px(3))
                page_markers[key].grid(row=row, column=0, sticky="ns", padx=(px(4), 0), pady=px(5))
                button = ttk.Button(page_nav, cursor="hand2", compound="left", takefocus=True,
                                    textvariable=caption(PAGES[key].name),
                                    command=lambda key=key: select_page(key, staged=True))
                page_buttons[key] = button
                button.grid(row=row, column=1, sticky="ew", padx=(px(5), px(10)), pady=px(1))
                button.bind("<Enter>", lambda event, key=key: show_nav_hint(event.widget, key))
                button.bind("<Leave>", lambda _: nav_hint.place_forget())
                button.bind("<FocusIn>", lambda event: reveal_nav_button(event.widget))
                page_dots[key] = tk.Label(button, bd=0, padx=0, pady=0)
                row += 1
        nav_view.bind("<Configure>", fit_nav_view)
        page_nav.bind("<Configure>", update_nav_region)
        update_button.bind("<Enter>", lambda event: show_nav_hint(event.widget))
        update_button.bind("<Leave>", lambda _: nav_hint.place_forget())

        # The search: as soon as something is typed, the page gives way to the options that help, each one
        # changeable right there (Idee C).
        search_job = {"id": None}

        def clear_search():
            end_search()
            dialog.focus_set()

        search_field = OptionSearchField(pane, px, clear_search)
        search_field.viewport = viewport
        search_field.pack(fill="x", pady=(0, px(12)))
        page_heading.pack(fill="x")
        page_subtitle.pack(fill="x")
        viewport.pack(fill="both", expand=True)
        search_view = tk.Frame(sheet)

        def start_search(_event=None):
            if not searching["on"]:
                searching["on"] = True
                clear_highlight()
                if active_page is not None:
                    settings_pages[active_page].pack_forget()
                search_view.pack(fill="x")
                search_field.set_active(True)
                sync_page_label()
                style_page_buttons()
                build_results()

        def end_search():
            if not searching["on"]:
                return
            searching["on"] = False
            searching["question"] = None
            if search_job["id"] is not None:
                dialog.after_cancel(search_job["id"])
                search_job["id"] = None
            if search_field.query.get():
                search_field.query.set("")
            clear_results()
            search_view.pack_forget()
            search_field.set_active(False)
            if active_page is not None:
                show_page(active_page)

        def query_changed(*_):
            if search_job["id"] is not None:
                dialog.after_cancel(search_job["id"])
                search_job["id"] = None
            if not search_field.query.get() and not searching["on"]:
                return
            if not searching["on"]:
                start_search()
                return
            search_job["id"] = dialog.after(SEARCH_DELAY_MS, build_results)

        watch(search_field, search_field.query, query_changed)
        search_field.entry.bind("<FocusIn>", start_search, add="+")
        search_field.entry.bind("<Button-1>", start_search, add="+")

        def escape(_event):
            if searching["on"]:
                clear_search()
            else:
                dialog.destroy()
            return "break"

        dialog.bind("<Escape>", escape)
        dialog.bind("<Control-f>", search_field.focus_search)
        dialog.bind("<Control-F>", search_field.focus_search)
        footer.lift(settings_body)
        sheet_window = viewport.create_window(0, 0, anchor="nw", window=sheet)

        def fit_page():
            nonlocal fit_job
            fit_job = None
            heading_height = page_heading.winfo_reqheight() + page_subtitle.winfo_reqheight()
            chrome = sum(widget.winfo_reqheight() for widget in (bar, bar_line, search_field, footer, footer_line))
            chrome += heading_height + px(12) + px(12) + px(4) + px(2)
            if dialog.winfo_ismapped():
                # The client origin already includes the title bar and top border.
                available_height = bottom - max(top, dialog.winfo_rooty()) - px(8)
            else:
                available_height = bottom - top - px(38)
            room = max(px(90), available_height - chrome)
            rail_minimum = (page_nav.winfo_reqheight() + nav_status.winfo_reqheight() + status_rule.winfo_reqheight()
                            - heading_height - search_field.winfo_reqheight() - px(28))
            # Every page and the search keep one window size: the default height or what the rail needs, a longer
            # page scrolls inside. A page's own height no longer counts, so the window does not jump between pages
            # (Fabi, 20.12.2026: it opened tall on "Leveln" and shrank on the others).
            requested = max(rail_minimum, default_height - chrome)
            height = min(requested, room)
            if viewport.winfo_pixels(viewport.cget("height")) != height:
                viewport.configure(height=height)

        def queue_fit():
            nonlocal fit_job
            if fit_job is None:
                fit_job = viewport.after_idle(fit_page)

        def update_region(event=None):
            box = viewport.bbox(sheet_window)
            if box:
                visible_height = viewport.winfo_height()
                viewport.configure(scrollregion=(0, 0, box[2], max(box[3], visible_height)))
                if box[3] <= visible_height:
                    viewport.yview_moveto(0)
            if event is not None and event.widget is sheet:
                queue_fit()

        def footer_columns(footer_width, buttons):
            side_padding = 2 * sum(footer.winfo_pixels(footer.cget(option)) for option in ("padx", "highlightthickness"))
            # One row while the buttons fit at their own widths ("Problem melden" made one more, 20.12.2026).
            if sum(button.winfo_reqwidth() + 8 for button in buttons) <= footer_width - side_padding:
                return len(buttons)
            button_width = max(button.winfo_reqwidth() for button in buttons) + 8
            return max(1, min(len(buttons), (footer_width - side_padding) // button_width))

        def arrange_actions(footer_width):
            nonlocal action_columns
            columns = footer_columns(footer_width, footer_buttons)
            if columns == action_columns:
                return
            action_columns = columns
            single_row = columns == len(footer_buttons)
            # On one row the feedback button keeps to the right, the others to the left.
            right_side = [button for button in footer_buttons if button is feedback_button]
            first_right = footer_buttons.index(right_side[0]) if right_side else columns - 1
            for column in range(max(len(footer_buttons), 5)):
                expanding = column == first_right if single_row else column < columns
                footer.columnconfigure(column, weight=int(expanding),
                                       uniform="actions" if column < columns and not single_row else "")
            for index, button in enumerate(footer_buttons):
                grid_row, column = divmod(index, columns)
                span = columns - column if button is feedback_button else 1
                anchor = ("e" if button in right_side else "w") if single_row else "nsew"
                button.grid(row=grid_row, column=column, columnspan=span, sticky=anchor, padx=px(4), pady=px(1))

        def arrange_footer(event):
            arrange_actions(event.width)
            queue_fit()

        result_columns = {"count": None}

        def arrange(content_width):
            if content_width <= 1:
                return
            viewport.itemconfigure(sheet_window, width=max(1, content_width - px(4)))
            columns = 2 if content_width >= px(680) else 1
            if columns != result_columns["count"]:
                result_columns["count"] = columns
                place_result_cards()
            update_region()

        sheet.bind("<Configure>", update_region)
        viewport.configure(yscrollincrement=px(24))

        def scroll_options(steps):
            first, last = viewport.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                viewport.yview_scroll(steps, "units")
            return "break"

        def scroll_nav(steps):
            nav_hint.place_forget()
            first, last = nav_view.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                nav_view.yview_scroll(steps, "units")
            return "break"

        bind_wheel(dialog, scroll_options)
        for widget in (nav, nav_view, nav_scroll, page_nav, *section_labels, *page_buttons.values(),
                       *page_markers.values()):
            bind_wheel(widget, scroll_nav)

        # Building blocks of the rows -----------------------------------------------------------------------------------
        def signal_light():
            return mix_color(self.theme.signal_color, "#8fb8ec", .35)

        def press_toggle(event):
            # Keep the normal ttk release and keyboard bindings without drawing focus on mouse clicks.
            button = event.widget
            if button.instate(("!disabled",)):
                if dialog.focus_get() == button:
                    dialog.focus_set()
                button.state(("pressed",))
            return "break"

        def muted_label(parent, value, *, role="muted", wrap=None, **options):
            label = tk.Label(parent, textvariable=caption(value), anchor="w", justify="left", bd=0, padx=0, **options)
            label.role = role
            label.caption_value = value
            if wrap:
                label.configure(wraplength=wrap)
            else:
                label.bind("<Configure>", lambda event: event.widget.configure(
                    wraplength=event.width) if event.width > 1 else None)
            return label

        def retext(label):
            if label.winfo_exists():
                label.setvar(str(label.cget("textvariable")), word(label.caption_value))

        def info_icon(parent, text):
            """The small i: a short explanation of the option under the mouse (draft: long words in the i)."""
            label = tk.Label(parent, text="i", compound="center", bd=0, padx=0, pady=0)
            label.role = "info"
            label.hover = False

            def enter(_event):
                label.hover = True
                paint_info(label)
                show_explanation(label, word(text))

            def leave(_event):
                label.hover = False
                paint_info(label)
                nav_hint.place_forget()

            label.bind("<Enter>", enter)
            label.bind("<Leave>", leave)
            scope[-1].infos.append(label)
            return label

        def paint_info(label):
            colors = plan["palette"]
            if colors is None or not label.winfo_exists():
                return
            size = px(17)
            ring = signal_light() if label.hover else mix_color(colors.muted, colors.card, .35)
            fill = self.theme.active if label.hover else colors.card
            label.configure(image=disc(dialog, size, fill, ring, max(1, px(1.5))), bg=colors.card,
                            fg=colors.text if label.hover else colors.muted,
                            font=(plan["family"], -fpx(10.5), "bold"))

        def change_dot(parent, ident):
            dot = tk.Label(parent, bd=0, padx=0, pady=0)
            dot.role = "dot"
            scope[-1].dots.setdefault(ident, []).append(dot)
            return dot

        def tip_of(option):
            if option.tip == ("second_character",):
                return lambda: second_character_summary(self.language)
            return option.tip if len(option.tip) == 2 else None

        def title_box(parent, option, *, label=True, role="rowlabel"):
            """The option's name, its i and the dot that marks a value off the default."""
            box = tk.Frame(parent, bd=0)
            if label:
                name = tk.Label(box, textvariable=caption(option.label), anchor="w", justify="left", bd=0, padx=0)
                name.role = role
                name.pack(side="left")
            if tip := tip_of(option):
                info_icon(box, tip).pack(side="left", padx=(px(7), 0))
            change_dot(box, option.id)
            return box

        def switch(parent, **options):
            control = SettingsSwitch(parent, language=switch_language, px=px, **options)
            control.button.bind("<ButtonPress-1>", press_toggle)
            return control

        switch_language = caption(lambda: self.language)

        def settings_dropdown(parent, width_chars):
            box = ttk.Combobox(parent, style="Settings.Guide.TCombobox", state="readonly", width=width_chars)
            bind_wheel(box, scroll_options)
            scope[-1].boxes.append(box)
            return box

        def inline_button(parent, value, command, tone="card", ground="card", *, reference=False):
            button = plan_button(parent, tone, ground, padding=(px(11), px(4)), command=command,
                                 textvariable=caption(value), compound="left" if reference else None)
            if reference:
                button.reference = True
            return button

        def open_reference(category, **target):
            dialog.withdraw()
            self.open_lookup(category, **target)

        def link(parent, value, command, *, role="link"):
            label = tk.Label(parent, textvariable=caption(value), anchor="w", bd=0, padx=0, cursor="hand2")
            label.role = role
            label.bind("<Button-1>", lambda _event: command())
            label.bind("<Enter>", lambda _event: label.configure(fg=plan["palette"].text))
            label.bind("<Leave>", lambda _event: paint_link(label))
            scope[-1].links.append(label)
            return label

        def paint_link(label):
            colors = plan["palette"]
            if colors is not None and label.winfo_exists():
                faint = label.role == "from"
                label.configure(fg=mix_color(colors.muted, colors.card, .3) if faint else colors.muted)

        segment_choices = {
            # Intelligent first: the default view (draft order).
            "mode": lambda: [(key, MODE_LABELS[key]) for key in ("focus", "basis", "veteran")],
            "boss_visibility": lambda: list(PANEL_VISIBILITY_MODES.items()),
            "map_visibility": lambda: list(PANEL_VISIBILITY_MODES.items()),
            "font": lambda: list(FONT_STYLES.items()),
            "bar_edge": lambda: list(TOP_BAR_EDGES.items()),
            "page_height": lambda: [("compact", ("Kompakt", "Compact")),
                                    ("expanded", VERTICAL_PAGE_HEIGHTS["expanded"])],
            "language": lambda: [("de", ("Deutsch", "Deutsch")), ("hybrid", ("Hybrid", "Hybrid")),
                                 ("en", ("English", "English"))],
            "price_style": lambda: list(PRICE_STYLES.items()),
            "trade_site": lambda: list(TRADE_SITE_CHOICES.items()),
        }

        def recommended(key, name):
            if key != PRICE_VIEW:
                return name
            return f"{name} (recommended)" if english() else f"{name} (empfohlen)"

        list_choices = {
            "price_view": lambda: [(key, (recommended(key, name),)) for key, name, _ in view_choices(self.language)],
            "theme": lambda: [(name, (theme_label(name, "de"), theme_label(name, "en"))) for name in THEMES],
            "card_background": lambda: list(CARD_BACKGROUNDS.items()),
            "card_accents": lambda: list(CARD_ACCENTS.items()),
            "menu_background": lambda: list(MENU_BACKGROUNDS.items()),
            "experience": lambda: [(key, entry[:2]) for key, entry in EXPERIENCE_LEVELS.items()],
        }
        choice_hints = {
            "price_view": lambda: next(text for key, _, text in view_choices(self.language) if key == view_key(self)),
            "experience": lambda: EXPERIENCE_LEVELS[self.experience_level][2 + english()],
        }
        slider_units = {"zoom": "%", "transparency": "%", "width": " px", "height": " px"}

        def value_text(ident, value):
            option = BY_ID[ident]
            if isinstance(value, bool):
                return word(("Ein", "On") if value else ("Aus", "Off"))
            if ident.startswith("key:"):
                return value or word(("aus", "off"))
            for choices in (segment_choices, list_choices):
                if ident in choices:
                    return next((word(label) for key, label in choices[ident]() if key == value), str(value))
            if ident == "layout":
                return next(word(label) for key, label in LAYOUT_CHOICES if key == value)
            if option.kind == "slider":
                return f"{value}{slider_units[ident]}"
            return str(value)

        def segments(parent, ident):
            box = tk.Frame(parent, bd=0)
            choices = segment_choices[ident]()
            target = scope[-1]
            buttons = []
            for index, (value, label) in enumerate(choices):
                button = ttk.Button(box, textvariable=caption(label), cursor="hand2", takefocus=True,
                                    command=lambda value=value: change(ident, value))
                position = "start" if index == 0 else "end" if index == len(choices) - 1 else "middle"
                button.pack(side="left")
                buttons.append(button)
                target.segments.append((button, ident, value, position))
            on_sync(ident, lambda: dress_segments(target))
            box.set_state = lambda states: [button.state(states) for button in buttons]
            return box

        def dress_segments(target):
            if plan["looks"] is None:
                return
            colors = plan["palette"]
            for button, ident, value, position in target.segments:
                if not button.winfo_exists():
                    continue
                selected = model[ident].var.get() == value
                name = plan_style("selected" if selected else "page", colors.card, selected, "Seg.Settings.",
                                  segment=position)
                style.configure(name, padding=(px(11), px(4)))
                button.configure(style=name)

        def dropdown(parent, ident, width_chars=24):
            box = settings_dropdown(parent, width_chars)

            def fill():
                choices = list_choices[ident]()
                box.configure(values=[word(label) for _, label in choices])
                keys = [key for key, _ in choices]
                current = model[ident].var.get()
                if current in keys:
                    box.current(keys.index(current))

            def selected(_event):
                index = box.current()
                choices = list_choices[ident]()
                if 0 <= index < len(choices):
                    change(ident, choices[index][0])
                if box.winfo_exists():  # the experience level opens the options anew
                    fill()

            fill()
            box.bind("<<ComboboxSelected>>", selected)
            on_sync(ident, fill)
            scope[-1].refresh.append(fill)
            return box

        def slider(parent, ident, slider_width):
            unit = slider_units[ident]
            low, high, value = slider_range(ident)
            control = BrassSlider(parent, low, high, value, lambda value: change(ident, value), px)
            control.configure(height=px(22), width=slider_width)
            number = tk.Label(parent, text=f"{value}{unit}", width=7, anchor="e", bd=0)

            def follow(*_):
                current = model[ident].var.get()
                control.set(current, notify=False)
                number.configure(text=f"{control.value}{unit}")

            watch(control, model[ident].var, follow)
            scope[-1].sliders.append((ident, control, number))
            return control, number

        canonical = {}

        def key_field(parent, action, *, big=False, home=False):
            """A key's field; `home`: the one at the key's own place, the field saving reads (hotkey_fields)."""
            entry = ttk.Entry(parent, textvariable=key_vars[action], width=11 if big else 17, justify="center")
            entry.big = big
            if home and scope[-1] is pages_scope:
                canonical.setdefault(action, entry)
            scope[-1].entries.append(entry)
            self._capture_hotkey(entry)
            return entry

        def layout_tiles(parent, compact=False):
            tiles = tk.Frame(parent, bd=0)
            for index, (value, label) in enumerate(LAYOUT_CHOICES):
                tile = tk.Frame(tiles, bd=0, highlightthickness=1, padx=px(7), pady=px(6), cursor="hand2")
                picture = tk.Canvas(tile, bd=0, highlightthickness=0, cursor="hand2")
                picture.pack()
                name = tk.Label(tile, textvariable=caption(label), bd=0, cursor="hand2")
                name.role = "tile"
                name.pack(pady=(px(4), 0))
                for widget in (tile, picture, name):
                    widget.bind("<Button-1>", lambda _event, value=value: change("layout", value))
                tile.grid(row=0, column=index, sticky="n", padx=(0, px(10)))
                scope[-1].thumbs.append((tile, picture, name, value, px(104) if compact else px(136)))
            target = scope[-1]
            on_sync("layout", lambda: paint_tiles(target))
            return tiles

        def paint_tiles(target):
            colors = plan["palette"]
            if colors is None:
                return
            for tile, picture, name, value, tile_width in target.thumbs:
                if not tile.winfo_exists():
                    continue
                selected = model["layout"].var.get() == value
                ground = self.theme.active if selected else colors.shell
                edge = signal_light() if selected else colors.line
                tile.configure(bg=ground, highlightbackground=edge, highlightcolor=edge)
                picture.configure(bg=ground)
                draw_layout(picture, value, selected, tile_width)
                name.configure(bg=ground, fg=colors.text if selected else colors.muted,
                               font=(plan["family"], -fpx(12.5), "bold" if selected else "normal"))

        # Row builders: one per kind of option. `result` builds the short form of a search result card.
        page_rows = {}

        def register_row(option, widget, set_state=None):
            scope[-1].rows.append((option, widget, set_state))
            if scope[-1] is pages_scope:
                page_rows[option.id] = widget

        def switch_row(parent, option, result=False):
            variable = model[option.id].var
            line = tk.Frame(parent, bd=0)
            icon_name = {"lookup": "learn", "lock": "locked"}.get(option.id.split(":", 1)[-1],
                                                                 option.id.split(":", 1)[-1])
            extra = {"compound": "left"} if option.id.startswith(("tab:", "quick:")) and not result else {}
            control = switch(line, variable=variable, command=lambda: change(option.id, variable.get()),
                             **({"text": ""} if result else {"textvariable": caption(option.label)}), **extra)
            control.pack(side="left")
            if extra:
                scope[-1].icon_switches.append((control.button, icon_name))
            if not result:
                title_box(line, option, label=False).pack(side="left")
            register_row(option, line, control.state)
            return line

        def labelled(parent, option, control_factory, result=False):
            """A row with the name at the left and the control at the right (on a result card below the name)."""
            line = tk.Frame(parent, bd=0)
            line.columnconfigure(0, weight=1)
            if not result:
                names = tk.Frame(line, bd=0)
                names.grid(row=0, column=0, sticky="w")
                title_box(names, option).pack(anchor="w")
                if option.id in choice_hints:
                    # A fixed width keeps each page's height steady; it leaves room for the wider level choice.
                    hint = muted_label(names, choice_hints[option.id], wrap=px(290 if option.id == "experience"
                                                                                else 360))
                    hint.pack(anchor="w", pady=(px(1), 0))
                    on_sync(option.id, lambda hint=hint: retext(hint))
            control = control_factory(line)
            control.grid(row=0 if not result else 1, column=1 if not result else 0, sticky="e" if not result else "w",
                         padx=(px(12), 0) if not result else 0)
            set_state = getattr(control, "set_state", None)
            if set_state is None and control.winfo_children():
                set_state = getattr(control.winfo_children()[0], "set_state", None)
            register_row(option, line, set_state)
            return line

        def build_row(parent, option, result=False):
            ident, kind = option.id, option.kind
            if kind == "switch":
                return switch_row(parent, option, result)
            if kind == "segments":
                return labelled(parent, option, lambda line: segments(line, ident), result)
            if kind == "choice":
                def choice_control(line):
                    box = tk.Frame(line, bd=0)
                    dropdown(box, ident, {"theme": 22, "experience": 36}.get(ident, 26)).pack(side="left")
                    if ident == "theme" and not result:
                        swatches = tk.Canvas(box, height=px(22), width=px(75), highlightthickness=0, bd=0)
                        swatches.pack(side="left", padx=(px(9), 0))
                        swatches.role = "swatches"
                    if result and ident in choice_hints:
                        muted_label(box, choice_hints[ident], wrap=px(300)).pack(side="left", padx=(px(8), 0))
                    return box
                return labelled(parent, option, choice_control, result)
            if kind == "slider":
                def slider_control(line):
                    box = tk.Frame(line, bd=0)
                    control, number = slider(box, ident, px(170) if result else px(240))
                    control.pack(side="left")
                    number.pack(side="left", padx=(px(6), 0))
                    return box
                line = labelled(parent, option, slider_control, result)
                return line
            if kind in ("key", "runbook_key"):
                def key_control(line):
                    box = tk.Frame(line, bd=0)
                    entry = key_field(box, option.action, big=kind == "runbook_key" and not result, home=not result)
                    entry.grid(row=0, column=0, sticky="e")
                    warning = tk.Label(box, anchor="e", justify="right", bd=0, padx=0, wraplength=px(260))
                    warning.role = "warning"
                    warning.grid(row=1, column=0, sticky="e")
                    warning.grid_remove()
                    scope[-1].keys.append((entry, warning, option.action))
                    return box
                return labelled(parent, option, key_control, result)
            if kind == "layout":
                line = tk.Frame(parent, bd=0)
                if not result:
                    title_box(line, option).pack(anchor="w", pady=(0, px(7)))
                layout_tiles(line, compact=result).pack(anchor="w")
                register_row(option, line)
                return line
            if kind == "button":
                line = tk.Frame(parent, bd=0)
                command, reference = button_commands[ident]
                inline_button(line, option.label, command, reference=reference).pack(side="left")
                if not result:
                    title_box(line, option, label=False).pack(side="left", padx=(px(4), 0))
                register_row(option, line)
                return line
            if kind == "buttons":
                line = tk.Frame(parent, bd=0)
                if not result:
                    title_box(line, option).pack(anchor="w", pady=(0, px(4)))
                flow = FlowRow(line, bg=self.theme.control, gap=px(7))
                flow.pack(fill="x")
                for value, command in button_groups[ident]:
                    inline_button(flow, value, command)
                scope[-1].flows.append(flow)
                register_row(option, line)
                return line
            if kind == "goto":
                def goto_control(line):
                    return link(line, ("Zur Runbook-Taste", "To the Runbook key"),
                                lambda: jump(f"key:{RUNESHAPE_ACTION}"))
                return labelled(parent, option, goto_control, result)
            if kind == "note":
                line = tk.Frame(parent, bd=0)
                muted_label(line, ("Die Fenstergröße lässt sich an Kanten und Ecken ändern. Fenster und Kacheln sind "
                                   "deckend.", "Resize the window at its edges or corners. The window and cards are "
                                   "opaque."), wrap=px(520)).pack(anchor="w")
                register_row(option, line)
                return line
            return special_rows[kind](parent, option, result)

        # Commands of the plain buttons and button groups.
        def show_sections(names):
            section_names = [option.id.split(":", 1)[1] for option in OPTIONS
                             if option.id.startswith("section:") and option.id in available]
            self.set_sections_visible(names, section_names)
            for name in section_names:
                model[f"section:{name}"].var.set(name in names)
                sync(f"section:{name}")
            refresh_marks()

        button_commands = {
            "checklist_run": (lambda: self.start_checklist_run(dialog), False),
            "hidden_tips": (self.show_hidden_tips, False),
            "game_settings": (lambda: open_reference("tips", entry=game_settings_guide(self.language)), True),
            "game_keys": (lambda: open_reference("shortcuts", subcategory="game"), True),
        }
        button_groups = {
            "section_presets": ((("Nur Tipps (ohne Spoiler)", "Tips only (no spoilers)"),
                                 lambda: show_sections({"Tipps"})),
                                (("Alle einblenden", "Show all"),
                                 lambda: show_sections({option.id.split(":", 1)[1] for option in OPTIONS
                                                        if option.id.startswith("section:")}))),
            "open_now": ((("Willkommen öffnen", "Open welcome"), self.open_welcome),
                         (("Tutorial öffnen", "Open tutorial"), self.open_tutorial),
                         (("Neuerungen öffnen", "What's new"), self.open_news)),
        }

        # The rows that are more than one control ------------------------------------------------------------------
        def status_row(parent, option, result=False):
            line = tk.Frame(parent, bd=0)
            line.columnconfigure(0, weight=1)
            if option.id == "website_status":
                muted_label(line, lambda: self.website_status(), wrap=px(520)).grid(row=0, column=0, sticky="w")
            else:
                if not result:
                    title_box(line, option).grid(row=0, column=0, sticky="w")
                message = server.get_location_status().get("message", "")
                muted_label(line, message, wrap=px(420)).grid(row=1, column=0, sticky="w", pady=(px(2), 0))
                inline_button(line, "Client.txt wählen", self.pick_client_log).grid(row=0, column=1, rowspan=2,
                                                                                    sticky="e", padx=(gap, 0))
            register_row(option, line)
            return line

        def obs_row(parent, option, result=False):
            line = tk.Frame(parent, bd=0)
            line.columnconfigure(0, weight=1)
            if not result:
                title_box(line, option).grid(row=0, column=0, columnspan=2, sticky="w")
            address = f"http://127.0.0.1:{self.http.server_port}/hud-overlay.html"
            shown = tk.Label(line, text=address, anchor="w", bd=0, padx=0)
            shown.role = "code"
            shown.grid(row=1, column=0, sticky="w", pady=(px(3), 0))
            copy_text = caption(("Adresse kopieren", "Copy address"))
            copy = plan_button(line, "card", "card", padding=(px(11), px(4)), textvariable=copy_text)

            def copy_address():
                dialog.clipboard_clear()
                dialog.clipboard_append(address)
                copy_text.set(word(("Kopiert ✓", "Copied ✓")))
                later(1500, lambda: copy.winfo_exists() and copy_text.set(
                    word(("Adresse kopieren", "Copy address"))))

            copy.configure(command=copy_address)
            copy.grid(row=1, column=1, sticky="e", padx=(gap, 0))
            register_row(option, line)
            return line

        resolution = {"canvas": None}

        def screen_row(parent, option, result=False):
            line = tk.Frame(parent, bd=0)
            rect = self.native.display_bounds(guide.window) if self.native else layout._screen()
            texts = (f"{rect[2]-rect[0]} × {rect[3]-rect[1]}", f"{layout.dpi} DPI")
            if result:
                muted_label(line, " · ".join(texts)).pack(anchor="w")
            else:
                chips = tk.Canvas(line, width=1, height=1, highlightthickness=0, bd=0)
                chips.chip_texts = texts
                chips.pack(anchor="w")
                resolution["canvas"] = chips
            register_row(option, line)
            return line

        def level_row(parent, option, result=False):
            line = tk.Frame(parent, bd=0)
            line.columnconfigure(0, weight=1)
            variable = model["level"].var
            control = switch(line, variable=variable, command=lambda: change("level", variable.get()),
                             **({"text": ""} if result else {"textvariable": caption(option.label)}))
            control.grid(row=0, column=0, sticky="w")
            register_row(option, line, control.state)
            if result:
                return line
            inline_button(line, ("Level manuell einstellen", "Set level manually"), toggle_manual_panel).grid(
                row=0, column=1, sticky="e", padx=(gap, 0))
            manual_panel = tk.Frame(line, bd=0)
            manual["panel"] = manual_panel
            entry = ttk.Entry(manual_panel, textvariable=manual["level"], width=6, justify="center")
            manual["entry"] = entry
            scope[-1].entries.append(entry)
            entry.grid(row=0, column=0, padx=(0, 6))
            inline_button(manual_panel, ("Level übernehmen", "Apply level"), apply_manual_level).grid(
                row=0, column=1, padx=(0, 6))
            inline_button(manual_panel, ("Automatisch", "Automatic"), clear_manual_level).grid(row=0, column=2)
            muted_label(manual_panel, ("Das nächste erkannte Level-up übernimmt automatisch.",
                                       "The next detected level-up takes over."), wrap=px(360)).grid(
                row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
            tk.Label(manual_panel, textvariable=manual["current"], anchor="w").grid(row=2, column=0, columnspan=3,
                                                                                   sticky="w")
            tk.Label(manual_panel, textvariable=manual["feedback"], anchor="w").grid(row=3, column=0, columnspan=3,
                                                                                    sticky="w")
            entry.bind("<Return>", apply_manual_level)
            return line

        manual = {"panel": None, "entry": None, "level": tk.StringVar(dialog), "feedback": tk.StringVar(dialog),
                  "current": tk.StringVar(dialog)}

        def refresh_manual_level():
            check = self.state.get("levelCheck", {})
            value = check.get("characterLevel")
            if value is None:
                text = word(("Level noch unbekannt", "No level detected yet"))
            else:
                source = (word(("manuell", "manual")) if check.get("manualLevel")
                          else word(("automatisch", "automatic")))
                text = f"{word(('Aktuelles Level', 'Current level'))} {value} ({source})"
            if manual["current"].get() != text:
                manual["current"].set(text)

        dialog.refresh_manual_level = refresh_manual_level

        def apply_manual_level(event=None):
            raw = manual["level"].get().strip()
            if not (1 <= len(raw) <= 3 and raw.isdecimal() and 1 <= int(raw) <= 100):
                manual["feedback"].set(word(("Gib ein Level von 1 bis 100 ein.", "Enter a level from 1 to 100.")))
                return
            manual["feedback"].set("")
            self.set_manual_level(int(raw))

        def clear_manual_level():
            manual["level"].set("")
            manual["feedback"].set("")
            self.set_manual_level(None)

        def toggle_manual_panel():
            panel = manual["panel"]
            if panel is None:
                return
            if panel.winfo_manager():
                panel.grid_remove()
            else:
                current_level = self.state.get("levelCheck", {}).get("characterLevel")
                manual["level"].set("" if current_level is None else str(current_level))
                manual["feedback"].set("")
                panel.grid(row=1, column=0, columnspan=2, sticky="e", pady=(4, 0))
                manual["entry"].focus_set()
                manual["entry"].selection_range(0, "end")

        panel_names = dict(PANEL_NAMES)
        if self.game_panels.controller_supported:
            panel_names[CONTROLLER_PANEL] = CONTROLLER_PANEL_NAME
        panel_boxes = {}
        panel_parts = {"status": None, "status_text": tk.StringVar(dialog)}

        def save_panel_choices(enabled):
            keys = tuple(PANEL_VISIBILITY_MODES)
            modes = {key: keys[box.current()] for key, box in panel_boxes.items()
                     if box.winfo_exists() and box.current() >= 0}
            self.set_game_panel_modes(enabled, modes)

        def sync_panel_choices():
            enabled = model["panels"].var.get() and self.game_panels.supported
            choices = [word(labels) for labels in PANEL_VISIBILITY_MODES.values()]
            modes = self.game_panel_modes
            for key, box in panel_boxes.items():
                box.configure(values=choices)
                box.current(tuple(PANEL_VISIBILITY_MODES).index(modes[key]))
                box.state(["!disabled" if enabled else "disabled"])

        def panels_row(parent, option, result=False):
            line = tk.Frame(parent, bd=0)
            line.columnconfigure(0, weight=1)
            variable = model["panels"].var
            control = switch(line, variable=variable, command=lambda: change("panels", variable.get()),
                             **({"text": ""} if result else {"textvariable": caption(option.label)}))
            control.grid(row=0, column=0, columnspan=2, sticky="w")
            if not self.game_panels.supported:
                control.state(["disabled"])
            if result:
                register_row(option, line)
                return line
            title_box(line, option, label=False).grid(row=0, column=2, sticky="w")
            nested = (px(14), 0)
            next_row = 1
            if not self.game_panels.supported:
                muted_label(line, ("Für die Fenstererkennung ist Windows-OCR oder X11 mit Tesseract nötig.",
                                   "Game panel detection requires Windows OCR or X11 with Tesseract."),
                            wrap=px(420)).grid(row=next_row, column=0, columnspan=3, sticky="w", padx=nested)
                next_row += 1
            for key, labels in panel_names.items():
                tk.Label(line, textvariable=caption(labels), anchor="w", padx=0, bd=0).grid(
                    row=next_row, column=0, sticky="ew", padx=nested, pady=row_gap)
                box = settings_dropdown(line, 17)
                box.configure(takefocus=True)
                box.grid(row=next_row, column=1, columnspan=2, sticky="e", pady=row_gap)
                box.bind("<<ComboboxSelected>>", lambda _event: (save_panel_choices(model["panels"].var.get()),
                                                                 refresh_marks()))
                panel_boxes[key] = box
                next_row += 1
            status = tk.Label(line, textvariable=panel_parts["status_text"], anchor="w", justify="left", bd=0, padx=0,
                              wraplength=px(430))
            status.role = "muted"
            status.grid(row=next_row, column=0, columnspan=3, sticky="w", padx=nested, pady=row_gap)
            panel_parts["status"] = status
            sync_panel_choices()
            on_sync("panels", sync_panel_choices)
            scope[-1].refresh.append(sync_panel_choices)
            register_row(option, line)
            return line

        def refresh_panel_status():
            label = panel_parts["status"]
            if label is None or not label.winfo_exists():
                return
            status, detected = self.game_panels.last_scan
            watch_panels = self.game_panels.supported and model["panels"].var.get() and self.selected_game_panels
            watch_boss = self.boss_fight_detection_enabled
            boss_detected = watch_boss and BOSS_FIGHT in self.open_game_panels
            if (self.second_monitor_mode or not (watch_panels or watch_boss)
                    or (status in ("waiting", "scanning") and not boss_detected)):
                if label.winfo_manager():
                    label.grid_remove()
                return
            if not label.winfo_manager():
                label.grid()
            message = PANEL_STATUS[status][english()]
            names = [word(labels) for key, labels in panel_names.items() if key in detected and watch_panels]
            if boss_detected:
                names.append(word(("Bosskampf", "Boss fight")))
            if names:
                message = word(("Erkannt: ", "Detected: ")) + ", ".join(names)
            message = word(("Letzte Prüfung: ", "Last check: ")) + message
            if panel_parts["status_text"].get() != message:
                panel_parts["status_text"].set(message)

        dialog.refresh_panel_status = refresh_panel_status
        clip_status = tk.StringVar(dialog)
        clip_parts = {"rows": None}

        def update_clip_rows():
            rows = clip_parts["rows"]
            if rows is None or not rows.winfo_exists():
                return
            for child in rows.winfo_children():
                child.destroy()
            store = self.boss_clips
            scope.append(pages_scope)
            try:
                for act in sorted({item["act"] for item in store.catalogue.values()}):
                    pending = store.missing(act)
                    total = sum(item["act"] == act for item in store.catalogue.values())
                    size = sum(item["bytes"] for item in pending)
                    megabytes = f"{size / 1_000_000:.1f}".replace(".", word((",", ".")))
                    label = word((act.replace("Act ", "Akt "), act))
                    if pending:
                        label = word((f"{label} herunterladen", f"Download {label}"))
                        label += f" · {len(pending)}/{total} · {megabytes} MB"
                        button = plan_button(rows, "card", "card", padding=(px(11), px(4)), text=label,
                                             command=lambda store=store, pending=pending: download_clips(store,
                                                                                                         pending))
                    else:
                        label += " · " + word(("offline bereit", "available offline"))
                        button = plan_button(rows, "card", "card", padding=(px(11), px(4)), text=label)
                        button.configure(state="disabled")
                    button.pack(fill="x", pady=row_gap)
            finally:
                scope.pop()
            if plan["looks"] is not None:
                dress_scope_buttons(pages_scope)

        def finish_clips(ok, count):
            if not dialog.winfo_exists():
                return
            if ok:
                status = (word(("Clip-Liste geladen.", "Clip list loaded.")) if count is None else
                          word((f"{count} Clips jetzt offline verfügbar.", f"{count} clips now available offline.")))
                if count is None and not self.boss_clips.catalogue:
                    status = word(("Für diese Website sind keine Clips zugeordnet.",
                                   "No clips are assigned on this site yet."))
            elif count == "HTTP 401":
                status = word(("Diese Website verlangt eine Anmeldung. Lokale Clips sind verfügbar.",
                               "This website requires sign-in. Local clips are available."))
            else:
                status = word(("Abruf fehlgeschlagen. Gespeicherte Clips bleiben verfügbar.",
                               "Could not load clips. Saved clips are still available."))
            clip_status.set(status)
            update_clip_rows()

        def refresh_clip_list():
            if self.run_clip_job(self.boss_clips.refresh, finish_clips):
                clip_status.set(word(("Clip-Liste wird geladen …", "Loading clip list …")))

        def select_clip_source(staging):
            if self.clip_job:
                return
            save(boss_clips_staging=staging)
            self.boss_clips = BossClipStore(self.directory, staging)
            self.current.refresh_guide()
            update_clip_rows()
            refresh_clip_list()

        def download_clips(store, items):
            if self.run_clip_job(lambda: store.download(items), finish_clips):
                clip_status.set(word(("Clips werden heruntergeladen …", "Downloading clips …")))

        def clips_row(parent, option, result=False):
            line = tk.Frame(parent, bd=0)
            inline_button(line, option.label, refresh_clip_list).pack(anchor="w", pady=row_gap)
            status = tk.Label(line, textvariable=clip_status, justify="left", anchor="w", wraplength=px(420), bd=0)
            status.role = "muted"
            status.pack(anchor="w", pady=row_gap)
            if not result:
                rows = tk.Frame(line, bd=0)
                rows.pack(fill="x")
                clip_parts["rows"] = rows
            register_row(option, line)
            return line

        special_rows = {"status": status_row, "obs": obs_row, "screen": screen_row, "level": level_row,
                        "panels": panels_row, "clips": clips_row}

        # Group cards ------------------------------------------------------------------------------------------------
        def card(parent, heading_value, tip=None, extra=None):
            panel = tk.LabelFrame(parent, labelanchor="nw")
            heading = tk.Frame(panel, bd=0)
            name = tk.Label(heading, textvariable=caption(heading_value), anchor="w", justify="left", bd=0, padx=0)
            name.role = "cardtitle"
            name.pack(side="left")
            # A long name wraps inside a narrow card (the search's two columns) instead of being cut off.

            def wrap_title(event):
                if event.width > 1 and name.winfo_exists():  # a closing card may resize after its name is gone
                    name.configure(wraplength=max(px(80), event.width - px(64)))

            panel.bind("<Configure>", wrap_title)
            if tip:
                info_icon(heading, tip).pack(side="left", padx=(px(7), 0))
            if extra is not None:
                extra(heading)
            panel.configure(labelwidget=heading)
            panel.columnconfigure(0, weight=1)
            panel.heading = heading
            return panel

        def group_card(parent, group):
            names = G[group]
            return card(parent, names[:2], names[2:4] if len(names) > 2 else None)

        def place_of(option):
            """"Page › group" for the paths of the search and of "Alle Tasten"; a campaign page holds one group of its
            own name and names it once ("Bosse", not "Bosse › Bosse")."""
            return tuple(page if page == group else f"{page} › {group}"
                         for page, group in zip(PAGES[option.page].name, G[option.group][:2]))

        def runbook_key_card(parent, options=()):
            """One key that knows what to do (draft): the book's key, with Item prüfen on it the Runbook key; under
            them the group's other `options` (the book's names, Fabi 20.12.2026) as rows of their own."""
            panel = group_card(parent, "runbook_key")
            book = BY_ID[f"key:{RUNESHAPE_ACTION}"]
            item = BY_ID[f"key:{ITEM_CHECK_ACTION}"]
            top_row = tk.Frame(panel, bd=0)
            top_row.grid(row=0, column=0, sticky="ew", pady=row_gap)
            top_row.columnconfigure(1, weight=1)
            big = tk.Frame(top_row, bd=0)
            big.grid(row=0, column=0, sticky="nw", padx=(0, px(16)))
            entry = key_field(big, RUNESHAPE_ACTION, big=True, home=True)
            entry.grid(row=0, column=0, sticky="w")
            warning = tk.Label(big, anchor="w", justify="left", bd=0, padx=0, wraplength=px(160))
            warning.role = "warning"
            warning.grid(row=1, column=0, sticky="w")
            warning.grid_remove()
            scope[-1].keys.append((entry, warning, RUNESHAPE_ACTION))
            words = tk.Frame(top_row, bd=0)
            words.grid(row=0, column=1, sticky="new")
            head = tk.Frame(words, bd=0)
            head.pack(anchor="w")
            name = tk.Label(head, textvariable=caption(("Eine Taste, die weiß, was gerade zu tun ist",
                                                        "One key that knows what to do right now")),
                            anchor="w", bd=0, padx=0)
            name.role = "strong"
            name.pack(side="left")
            change_dot(head, book.id)
            muted_label(words, lambda: word(("Taste von „", "The key of “")) + word(book.label) + word(("“", "”")),
                        wrap=px(430)).pack(anchor="w")
            bullets = tk.Frame(words, bd=0)
            bullets.pack(anchor="w", pady=(px(3), 0))
            item_bullet = muted_label(bullets, ("•  Maus über einem Item: Preis-Check",
                                                "•  Mouse over an item: price check"), wrap=px(430))
            for value in (("•  Runenbuch offen: Preise neben jeder Belohnung",
                           "•  Runeshape book open: prices beside every reward"),
                          ("•  Am Brunnen der Seelen: liest die Angebote, Preise im Helfer",
                           "•  At the Well of Souls: reads the offers, prices in the helper"),
                          ("•  Lagertruhe mit Währung, Ritual oder Abgrund: Wert des Reiters",
                           "•  Stash with Currency, Ritual or Abyss tab: what the tab is worth")):
                muted_label(bullets, value, wrap=px(430)).pack(anchor="w")
            notes = {RUNESHAPE_ACTION: muted_label(words, RUNBOOK_KEY_NOTE, role="note", wrap=px(430))}
            share_hint = muted_label(words, ("Legst du „Item prüfen öffnen“ auf dieselbe Taste, prüft sie auch das "
                                             "Item unter der Maus.", "Put “Item prüfen öffnen” on the same key and it "
                                             "checks the item under the mouse as well."), role="note", wrap=px(430))
            register_row(book, top_row)
            item_row = tk.Frame(panel, bd=0)
            item_row.grid(row=1, column=0, sticky="ew", pady=(px(8), row_gap))
            item_row.columnconfigure(0, weight=1)
            names = tk.Frame(item_row, bd=0)
            names.grid(row=0, column=0, sticky="nw")
            title_box(names, item).pack(anchor="w")
            # The help from commit 9b1b1f5, word for word, under the field it explains.
            help_text = muted_label(names, lambda: word(PRICE_KEY_HELP) + (
                word(RUNBOOK_KEY_HELP) if self._runbook_key_possible() and shared_runbook_key(
                    {action: key_vars[action].get() for action in RUNBOOK_KEY_ACTIONS}) else ""), wrap=px(400))
            help_text.pack(anchor="w", pady=(px(1), 0))
            notes[ITEM_CHECK_ACTION] = muted_label(names, RUNBOOK_KEY_NOTE, role="note", wrap=px(400))
            field_box = tk.Frame(item_row, bd=0)
            field_box.grid(row=0, column=1, sticky="ne", padx=(px(12), 0))
            item_entry = key_field(field_box, ITEM_CHECK_ACTION, home=True)
            item_entry.grid(row=0, column=0, sticky="e")
            item_warning = tk.Label(field_box, anchor="e", justify="right", bd=0, padx=0, wraplength=px(220))
            item_warning.role = "warning"
            item_warning.grid(row=1, column=0, sticky="e")
            item_warning.grid_remove()
            scope[-1].keys.append((item_entry, item_warning, ITEM_CHECK_ACTION))
            register_row(item, item_row)
            for number, option in enumerate((option for option in options if option.id not in (book.id, item.id)),
                                            start=2):
                build_row(panel, option).grid(row=number, column=0, sticky="ew", pady=row_gap)
            runbook_parts.update(item_bullet=item_bullet, notes=notes, share_hint=share_hint, help=help_text)
            return panel

        runbook_parts = {}

        def sync_runbook_note(action=None):
            """The Runbook key: the item line and the note under the field set last show while Item prüfen shares
            the book's key (Fabi, 20.12.2026)."""
            if action is not None:
                runbook_note_at[0] = action
            if not runbook_parts:
                return
            keys = {key: key_vars[key].get() for key in RUNBOOK_KEY_ACTIONS}
            possible = self._runbook_key_possible()
            shared = possible and shared_runbook_key(keys)
            bullet = runbook_parts["item_bullet"]
            if shared and not bullet.winfo_manager():
                bullet.pack(anchor="w", before=bullet.master.winfo_children()[1])
            elif not shared and bullet.winfo_manager():
                bullet.pack_forget()
            for key, note in runbook_parts["notes"].items():
                if shared and key == runbook_note_at[0]:
                    note.pack(anchor="w", pady=(px(4), 0))
                else:
                    note.pack_forget()
            hint = runbook_parts["share_hint"]
            if possible and not shared:
                hint.pack(anchor="w", pady=(px(4), 0))
            else:
                hint.pack_forget()
            retext(runbook_parts["help"])

        dialog.sync_runbook_note = sync_runbook_note

        def keys_elsewhere_card(parent):
            panel = group_card(parent, "elsewhere")
            next_row = 0
            for option in OPTIONS:
                if not option.id.startswith("key:") or option.page == "tasten" or option.id not in available:
                    continue
                line = tk.Frame(panel, bd=0)
                line.columnconfigure(0, weight=1)
                names = tk.Frame(line, bd=0)
                names.grid(row=0, column=0, sticky="w")
                tk.Label(names, textvariable=caption(option.label), anchor="w", bd=0, padx=0).pack(anchor="w")
                link(names, lambda option=option: word(place_of(option)),
                     lambda option=option: jump(option.id), role="from").pack(anchor="w")
                box = tk.Frame(line, bd=0)
                box.grid(row=0, column=1, sticky="e")
                entry = key_field(box, option.action)
                entry.grid(row=0, column=0, sticky="e")
                warning = tk.Label(box, anchor="e", justify="right", bd=0, padx=0, wraplength=px(260))
                warning.role = "warning"
                warning.grid(row=1, column=0, sticky="e")
                warning.grid_remove()
                scope[-1].keys.append((entry, warning, option.action))
                line.grid(row=next_row, column=0, sticky="ew", pady=(px(2), px(2)))
                next_row += 1
            return panel

        def hotkey_help():
            example = word(("Feld anklicken und Taste oder Kombination drücken  |  Rücktaste = aus",
                            "Click a field and press the key or combination  |  Backspace = off"))
            if getattr(self.native, "controller_hotkeys", False):
                example += word(("\nController: Knöpfe gemeinsam im Feld drücken, z. B. LB+A. Das Spiel sieht sie "
                                 "trotzdem.", "\nController: press buttons together in the field, e.g. LB+A. The "
                                 "game still sees them."))
            if self._allows_hotkey(HIDEOUT_ACTION):
                advice = word(("/hideout bei geschlossenem Spielchat verwenden. Eingabe öffnet den Chat.",
                               "Use /hideout with the chat closed and Enter assigned to open it."))
                if self._allows_hotkey(ITEM_CHECK_ACTION):
                    advice += word(("\nIm Spiel übernimmt „Item prüfen öffnen“ das Item unter der Maus.",
                                    "\nIn game, the item check takes the item under the mouse along."))
            elif IS_LINUX:
                advice = word(("Das Kürzel für /hideout benötigt die X11-Erweiterung XTEST.",
                               "The /hideout shortcut requires XTEST."))
            else:
                return example
            return f"{example}\n{advice}"

        # The pages --------------------------------------------------------------------------------------------------
        search_layout = tk.StringVar(dialog)

        def search_layout_text():
            search_layout.set(word(("Vertikales HUD", "Vertical HUD")) if self.vertical_hud_active else
                              word(("Klassisches HUD und Zweitmonitor", "Classic HUD and second monitor")))

        built_pages = set()

        def build_page(key):
            """A page's cards, built when it first shows or one of its rows is asked for: the options open with one
            page instead of all of them (2.2; opening built eleven pages, some 1,100 widgets)."""
            if key in built_pages or key not in settings_pages:
                return
            built_pages.add(key)
            frame = settings_pages[key]
            start = {part: len(getattr(pages_scope, part)) for part in SCOPE_LISTS}
            clips = clip_parts["rows"]
            scope.append(pages_scope)
            try:
                if key == "tasten":
                    keys_elsewhere_card(frame).pack(fill="x", pady=(0, gap))
                for group in PAGE_GROUPS[key]:
                    options = [option for option in page_options[key] if option.group == group]
                    if group == "runbook_key":
                        if options:
                            runbook_key_card(frame, options).pack(fill="x", pady=(0, gap))
                        continue
                    if group == "elsewhere" or not options:
                        continue
                    panel = group_card(frame, group)
                    next_row = 0
                    if group == "search_bars":
                        note = tk.Label(panel, textvariable=search_layout, anchor="w", justify="left", bd=0, padx=0)
                        note.role = "muted"
                        note.grid(row=0, column=0, sticky="w", pady=row_gap)
                        next_row = 1
                    for option in options:
                        widget = build_row(panel, option)
                        pady = ((px(7), row_gap) if option.kind in ("layout", "buttons", "panels") and next_row
                                else row_gap)
                        widget.grid(row=next_row, column=0, sticky="ew", pady=pady)
                        next_row += 1
                    if group == "keys":
                        muted_label(panel, hotkey_help, wrap=px(560)).grid(row=next_row, column=0, sticky="w",
                                                                           pady=(px(8), row_gap))
                    panel.pack(fill="x", pady=(0, gap))
            finally:
                scope.pop()
            part = SimpleNamespace(**{name: getattr(pages_scope, name)[start[name]:] for name in SCOPE_LISTS})
            for option, widget, set_state in part.rows:
                if option.id == "search_bar:lookup" and set_state is not None:
                    set_state(("disabled",))
            if plan["looks"] is None:
                return  # built for the opening, which dresses and syncs all at once
            # A page built later gets what the opening gives the first one: the theme, then the states of its rows.
            frame.configure(bg=plan["palette"].shell)
            paint_scope(part, frame)
            paint_extras(frame)
            for flow in part.flows:
                if flow.winfo_exists():
                    flow.reflow()
            if clip_parts["rows"] is not clips:
                update_clip_rows()
            refresh_manual_level()
            refresh_panel_status()
            sync_hud_layout()
            sync_runbook_note()
            show_key_state()
            refresh_states()

        def build_all_pages():
            for key in shown_pages:
                build_page(key)

        def key_page(action):
            option = BY_ID.get(f"key:{action}")
            return option.page if option is not None and option.id in available else None

        def hidden_key_field(action):
            # A key this computer cannot use (/hideout without XTEST) keeps its saved value through a field that
            # never shows.
            if action in key_vars:
                canonical[action] = ttk.Entry(sheet, textvariable=key_vars[action])

        def build_all_key_fields():
            build_all_pages()
            for action in HUD_HOTKEYS:
                if action not in canonical:
                    hidden_key_field(action)

        # The field at each key's own place counts; the overview on "Alle Tasten" and search cards mirror it.
        dialog.hotkey_fields = PagedRows(canonical, key_page, build_page, build_all_key_fields, hidden_key_field)
        # The rows by option id and the search field: tests and the HUD reach a single option through them.
        dialog.option_rows = PagedRows(page_rows, lambda ident: BY_ID[ident].page if ident in available else None,
                                       build_page, build_all_pages)
        dialog.search_field = search_field

        # States, marks and what follows a change -------------------------------------------------------------------
        def shown(option):
            when = option.when
            if when == "vertical":
                return self.hud_layout == "top_bar" and not self.second_monitor_mode
            if when == "overlay":
                return not self.second_monitor_mode
            if when == "second_monitor":
                return self.second_monitor_mode
            if when == "quick":
                return bool(model["quick"].var.get())
            return True

        def usable(option):
            active = option.active
            if active == "checklist":
                return bool(model["checklist"].var.get())
            if active == "collapse_hubs":
                return bool(model["collapse_hubs"].var.get())
            if active == "native":
                return bool(self.native)
            if active == "boss_supported":
                return bool(self.game_panels.boss_supported)
            if active == "panels":
                return bool(model["panels"].var.get()) and self.game_panels.supported
            return True

        def refresh_states():
            for each in scopes():
                for option, widget, set_state in each.rows:
                    if not widget.winfo_exists():
                        continue
                    if option.when and each is pages_scope:
                        if shown(option):
                            widget.grid()
                        else:
                            widget.grid_remove()
                    if set_state is not None and option.active:
                        set_state(["!disabled"] if usable(option) else ["disabled"])

        def refresh_marks():
            colors = plan["palette"]
            if colors is None:
                return
            light = signal_light()
            changes = {ident: changed(ident) for ident in model}
            for each in scopes():
                for ident, dots in each.dots.items():
                    for dot in dots:
                        if not dot.winfo_exists():
                            continue
                        if changes.get(ident):
                            dot.configure(image=disc(dialog, px(8), light, light), bg=colors.card)
                            if not dot.winfo_manager():
                                dot.pack(side="left", padx=(px(7), 0))
                        elif dot.winfo_manager():
                            dot.pack_forget()
            for key, dot in page_dots.items():
                if any(changes.get(option.id) for option in page_options[key]):
                    dot.place(relx=1, x=-px(12), rely=.5, anchor="e")
                else:
                    dot.place_forget()

        def sync_checklist():
            model["checklist"].var.set(self.checklist_enabled)
            refresh_states()
            refresh_marks()

        dialog.sync_checklist = sync_checklist

        def sync_campaign_view():
            model["mode"].var.set(self.mode)
            sync("mode")
            refresh_marks()

        dialog.sync_campaign_view = sync_campaign_view

        def sync_hud_dimensions():
            if not self.second_monitor_mode:
                ranges = dimension_ranges()
                for each in scopes():
                    for ident, control, number in each.sliders:
                        if ident not in ranges or not control.winfo_exists():
                            continue
                        low, high, value = ranges[ident]
                        new_limits = (low, high) != (control.low, control.high)
                        control.low, control.high = low, high
                        control.set(value, notify=False)
                        if new_limits:
                            control.draw()
                        number.configure(text=f"{control.value} px")
                for ident in ranges:
                    model[ident].var.set(ranges[ident][2])
            vertical = self.hud_layout == "top_bar" and not self.second_monitor_mode
            label = word(("Höhe", "Height")) if vertical else word(("Maximale Höhe", "Maximum height"))
            for each in scopes():
                for variable, value in each.texts:
                    if value is BY_ID["height"].label and variable.get() != label:
                        variable.set(label)
            refresh_states()

        dialog.sync_hud_dimensions = sync_hud_dimensions

        def sync_zoom(window):
            if window is guide:
                model["zoom"].var.set(layout.scale)
                sync_hud_dimensions()
                refresh_marks()

        dialog.sync_zoom = sync_zoom

        def sync_hud_layout():
            for ident in ("layout", "bar_edge", "page_height"):
                model[ident].var.set(model[ident].get())
                sync(ident)
            for key, variable in dialog.search_bar_visibility.items():
                variable.set(self.search_bar_visible(key))
            search_layout_text()
            sync_hud_dimensions()
            refresh_marks()

        dialog.sync_hud_layout = sync_hud_layout

        def set_language(language):
            self.set_language(language)
            update_labels()
            if searching["on"]:
                build_results(rebuild=True)
            later(0, lambda: arrange_actions(footer.winfo_width()))

        # Search results --------------------------------------------------------------------------------------------
        result_cards = []

        def clear_results():
            for child in search_view.winfo_children():
                child.destroy()
            result_cards.clear()
            results["scope"] = new_scope()
            results["answer"] = None

        def jump(ident):
            """To the option's place on its page, which lights up for a moment."""
            option = BY_ID[ident]
            dialog.focus_set()
            end_search()
            select_page(option.page)
            target = page_rows.get(ident)
            if target is not None:
                highlight["job"] = later(0, lambda: reveal(target))

        highlight = {"job": None, "lines": []}

        def reveal(target):
            highlight["job"] = None
            dialog.update_idletasks()
            if not target.winfo_exists() or not target.winfo_viewable():
                return
            # place() counts from inside the sheet's border and padding.
            inner = int(sheet.cget("bd")) + int(sheet.cget("highlightthickness"))
            sheet_x = sheet.winfo_rootx() + inner + sheet.winfo_pixels(sheet.cget("padx"))
            sheet_y = sheet.winfo_rooty() + inner + sheet.winfo_pixels(sheet.cget("pady"))
            pad = px(3)
            left_edge = target.winfo_rootx() - sheet_x - pad
            top_edge = target.winfo_rooty() - sheet_y - pad
            width_ = target.winfo_width() + 2 * pad
            height_ = target.winfo_height() + 2 * pad
            region = viewport.bbox("all")
            if region:
                y = top_edge - (viewport.winfo_height() - height_) / 2
                viewport.yview_moveto(max(0, y) / max(1, region[3]))
            if not highlight["lines"]:
                highlight["lines"] = [tk.Frame(sheet, bd=0, highlightthickness=0) for _ in range(4)]
            for line, (x, y, w, h) in zip(highlight["lines"], (
                    (left_edge, top_edge, width_, pad), (left_edge, top_edge + height_ - pad, width_, pad),
                    (left_edge, top_edge, pad, height_), (left_edge + width_ - pad, top_edge, pad, height_))):
                line.configure(bg=signal_light())
                line.place(x=x, y=y, width=w, height=h)
                line.lift()
            highlight["job"] = dialog.after(1800, clear_highlight)

        def clear_highlight():
            if highlight["job"] is not None:
                dialog.after_cancel(highlight["job"])
                highlight["job"] = None
            for line in highlight["lines"]:
                if line.winfo_exists():
                    line.place_forget()

        def result_card(parent, option):
            def heading_extra(heading):
                if tip := tip_of(option):
                    info_icon(heading, tip).pack(side="left", padx=(px(7), 0))
                change_dot(heading, option.id)

            panel = card(parent, option.label, extra=heading_extra)
            if option.kind == "runbook_key":
                box = tk.Frame(panel, bd=0)
                box.grid(row=0, column=0, sticky="w")
                entry = key_field(box, RUNESHAPE_ACTION, big=True)
                entry.pack(side="left")
                scope[-1].keys.append((entry, None, RUNESHAPE_ACTION))
                muted_label(box, ("Preis-Check über Items, sonst Runenbuch, Brunnen oder Truhe lesen",
                                  "Price check over items, else read the book, the Well or the stash")
                            if self._runbook_key_possible() and shared_runbook_key(
                                {key: key_vars[key].get() for key in RUNBOOK_KEY_ACTIONS}) else
                            ("Liest Runenbuch, Brunnen oder Truhe", "Reads the book, the Well or the stash"),
                            wrap=px(220)).pack(side="left", padx=(px(10), 0))
            else:
                build_row(panel, option, result=True).grid(row=0, column=0, sticky="ew")
            source = link(panel, tuple(f"{place} ›" for place in place_of(option)), lambda: jump(option.id),
                          role="from")
            source.grid(row=1, column=0, sticky="w", pady=(px(6), 0))
            return panel

        def place_result_cards():
            columns = result_columns["count"] or 2
            for index, panel in enumerate(result_cards):
                if not panel.winfo_exists():
                    continue
                grid_row, column = divmod(index, columns)
                panel.grid(row=grid_row, column=column, sticky="nsew", padx=(0, gap if column < columns - 1 else 0),
                           pady=(0, gap))
            grid = result_cards[0].master if result_cards else None
            if grid is not None:
                for column in range(2):
                    grid.columnconfigure(column, weight=int(column < columns), uniform="results" if column < columns
                                         else "")

        def history_card(parent):
            panel = card(parent, ("Zuletzt geändert", "Recently changed"))
            body = tk.Frame(panel, bd=0)
            body.grid(row=0, column=0, sticky="ew")
            body.columnconfigure(0, weight=1)
            results["history"] = body
            fill_history(body)
            return panel

        def fill_history(body):
            for child in body.winfo_children():
                child.destroy()
            scope.append(results["scope"])
            try:
                if not history:
                    muted_label(body, ("Noch nichts geändert. Was du hier umstellst, lässt sich mit einem Klick "
                                       "zurücknehmen.", "Nothing changed yet. Whatever you change here can be undone "
                                       "with one click.")).grid(row=0, column=0, sticky="ew")
                for index, (ident, _old, new) in enumerate(history[:4]):
                    text = f"{word(BY_ID[ident].label)}: {value_text(ident, new)}"
                    entry_label = tk.Label(body, text=text, anchor="w", justify="left", bd=0, padx=0)
                    entry_label.bind("<Configure>", lambda event: event.widget.configure(
                        wraplength=event.width) if event.width > 1 else None)
                    entry_label.grid(row=index, column=0, sticky="ew", pady=row_gap)
                    link(body, ("rückgängig", "undo"), lambda index=index: undo(index)).grid(
                        row=index, column=1, sticky="e", padx=(gap, 0))
            finally:
                scope.pop()
            if plan["looks"] is not None:
                paint_tree(body, plan["palette"].card)

        def refresh_history():
            body = results.get("history")
            if body is not None and body.winfo_exists():
                fill_history(body)

        def gear_card(parent):
            panel = card(parent, ("Auch am Fenster selbst", "On the window itself, too"))
            bar_row = tk.Frame(panel, bd=0, highlightthickness=1, padx=px(9), pady=px(5))
            bar_row.role = "gearbar"
            bar_row.grid(row=0, column=0, sticky="ew")
            bar_row.columnconfigure(0, weight=1)
            tk.Label(bar_row, textvariable=caption(("Spielansicht · Schnelleinstellungen", "In-game view · quick bar")),
                     anchor="w", bd=0, padx=0).grid(row=0, column=0, sticky="w")
            gear = tk.Label(bar_row, bd=0)
            gear.role = "gear"
            gear.grid(row=0, column=1, sticky="e")
            muted_label(panel, ("Das Zahnrad der Spielansicht öffnet die Optionen gleich an der passenden Stelle: "
                                "während der Kampagne bei „Kampagne“, im Endgame bei „Endgame“.", "The gear of the "
                                "in-game view opens the options right where they fit: “Campaign” during the campaign, "
                                "“Endgame” in the endgame.")).grid(row=1, column=0, sticky="ew", pady=(px(6), 0))
            return panel

        def build_results(rebuild=False):
            search_job["id"] = None
            if not searching["on"] or not dialog.winfo_exists():
                return
            shown_ids = {option.id for option in OPTIONS if option.id in available and shown(option)}
            values = {f"key:{action}": variable.get() for action, variable in key_vars.items()}
            question, ids = search(search_field.query.get(), shown_ids, values)
            searching["question"] = question
            questions = tuple(item for item in QUESTIONS if any(ident in shown_ids for ident in item[1]))
            query_text = search_field.query.get().strip()
            if len(query_text) < 2:
                head = (("Tippe, was du ändern willst, oder nimm eine der Fragen.",
                         "Type what you want to change or pick one of the questions.") if not query_text else
                        ("Tippe weiter oder nimm eine der Fragen oben.",
                         "Keep typing or pick one of the questions above."))
            elif not ids:
                head = ("Dazu habe ich nichts gefunden. Versuch es mit anderen Worten oder mit einer der Fragen "
                        "oben.", "Nothing found for that. Try other words or one of the questions above.")
            else:
                count = len(ids)
                head = ((f"{count} Einstellung hilft dabei, direkt hier änderbar" if count == 1 else
                         f"{count} Einstellungen helfen dabei, direkt hier änderbar"),
                        (f"{count} setting helps, change it right here" if count == 1 else
                         f"{count} settings help, change them right here"))
            # A letter more that finds the same cards keeps them: typing builds only when the answer changes.
            answer = (question, tuple(ids), head, questions, tuple(values.items()))
            if not rebuild and answer == results.get("answer") and search_view.winfo_children():
                viewport.yview_moveto(0)
                return
            clear_results()
            results["answer"] = answer
            nav_hint.place_forget()
            target = results["scope"]
            scope.append(target)
            try:
                chips = FlowRow(search_view, bg=self.theme.panel, gap=px(6))
                chips.pack(fill="x", pady=(0, px(8)))
                for item in questions:
                    plan_button(chips, "selected" if item is question else "plain", "shell", padding=(px(11), px(3)),
                                textvariable=caption(item[0]),
                                command=lambda item=item: search_field.query.set(word(item[0])))
                target.flows.append(chips)
                head_label = muted_label(search_view, head, wrap=px(600))
                head_label.pack(fill="x", pady=(0, px(8)))
                grid = tk.Frame(search_view, bd=0)
                grid.pack(fill="x")
                for ident in ids:
                    result_cards.append(result_card(grid, BY_ID[ident]))
                place_result_cards()
                if question is not None and question[2]:
                    more = question[2]
                    link(search_view, (f"{PAGES[more].name[0]} ansehen", f"See {PAGES[more].name[1]}"),
                         lambda: select_page(more)).pack(anchor="w", pady=(0, gap))
                below = tk.Frame(search_view, bd=0)
                below.pack(fill="x", pady=(px(4), 0))
                below.columnconfigure(0, weight=1, uniform="below")
                below.columnconfigure(1, weight=1, uniform="below")
                history_card(below).grid(row=0, column=0, sticky="nsew", padx=(0, gap))
                gear_card(below).grid(row=0, column=1, sticky="nsew")
            finally:
                scope.pop()
            paint_scope(target)
            show_key_state()
            refresh_marks()
            refresh_states()
            viewport.yview_moveto(0)
            queue_fit()

        # Footer -----------------------------------------------------------------------------------------------------
        if self.allows("experimental"):
            footer_buttons.append(plan_button(footer, "plain", "bar", textvariable=caption(("Fehlerprotokoll",
                                                                                           "Error log")),
                                              command=lambda: webbrowser.open(ERROR_LOG.as_uri()),
                                              padding=(px(12), px(5))))
        # Description and cleaned logs to Fabi's inbox, answered with a code for the chat (Fabi, 20.12.2026); in the
        # soft red of "Runbook beenden" (Fabi, 20.12.2026).
        footer_buttons.append(plan_button(footer, "quit", "bar", textvariable=caption(("Problem melden",
                                                                                      "Report a problem")),
                                          command=lambda: open_problem_report(self, dialog), padding=(px(12), px(5))))
        footer_buttons.append(plan_button(footer, "plain", "bar", textvariable=caption(
            ("Einstellungen zurücksetzen", "Reset settings")), command=self.reset_options, padding=(px(12), px(5))))
        # The Buildschmiede's blue instead of white (Fabi, 18.12.2026).
        feedback_button = plan_button(footer, "selected", "bar", bold=True, command=self.open_feedback,
                                      padding=(px(14), px(5)), textvariable=caption(("Feedback geben ↗",
                                                                                     "Send feedback ↗")))
        footer_buttons.append(feedback_button)

        # Theme ------------------------------------------------------------------------------------------------------
        def paint_tree(widget, surface):
            """Colours and fonts of every widget below `widget` (a page, a card, the search view)."""
            theme, colors, family = self.theme, plan["palette"], plan["family"]
            heading_family = self.theme_font(heading=True)
            for child in widget.winfo_children():
                card_child = isinstance(child, tk.LabelFrame)
                child_surface = theme.control if card_child else surface
                if isinstance(child, BrassSlider):
                    child.apply_theme(theme._replace(panel=surface))
                    continue
                role = getattr(child, "role", None)
                if isinstance(child, tk.Label):
                    child.configure(bg=surface)
                    if role in ("info",):
                        paint_info(child)
                        continue
                    if role == "dot":
                        continue
                    if role == "gear":
                        child.configure(image=icon("settings", px(16), colors.accent), bg=colors.shell)
                        continue
                    font = (family, -fpx(40 / 3))
                    color = theme.text
                    if role in ("muted", "note"):
                        font, color = (family, -fpx(12)), colors.muted
                    elif role == "warning":
                        font, color = (family, -fpx(12)), DOUBLED_KEY
                    elif role in ("link", "from"):
                        font = (family, -fpx(12), "underline") if role == "link" else (family, -fpx(12))
                        color = colors.muted if role == "link" else mix_color(colors.muted, colors.card, .3)
                    elif role == "cardtitle":
                        font = (heading_family, -fpx(15), "bold")
                    elif role == "strong":
                        font = (family, -fpx(40 / 3), "bold")
                    elif role == "code":
                        font = ("Consolas" if IS_WINDOWS else "DejaVu Sans Mono", -fpx(12))
                    elif role == "tile":
                        continue
                    child.configure(fg=color, font=font)
                elif isinstance(child, SettingsSwitch):
                    child.apply_theme(theme, family)
                elif isinstance(child, tk.Canvas):
                    child.configure(bg=surface)
                elif isinstance(child, (tk.Frame, tk.LabelFrame)) and role != "gearbar":
                    child.configure(bg=child_surface)
                if card_child:
                    # A card of the Build Import Interface: one soft outline with rounded corners, the title inside
                    # the card.
                    edge = plan["looks"].edge_soft(colors.card)
                    child.configure(bd=0, relief="flat", highlightthickness=1, highlightbackground=edge,
                                    highlightcolor=edge, padx=px(14), pady=px(9))
                    heading = getattr(child, "heading", None)
                    if heading is not None:
                        heading.configure(bg=colors.card, padx=px(11), pady=px(5))
                    card_corners(child, colors.card, edge, surface, plan["looks"].px(CARD_RADIUS), corner_images)
                if role == "gearbar":
                    child.configure(bg=colors.shell, highlightbackground=colors.line, highlightcolor=colors.line)
                    paint_tree(child, colors.shell)
                    continue
                paint_tree(child, child_surface)

        def dress_scope_buttons(target):
            target.buttons[:] = [item for item in target.buttons if item[0].winfo_exists()]
            for button, tone, ground, bold in target.buttons:
                dress_button(button, tone, ground, bold)
                if getattr(button, "reference", False):
                    button.configure(image=icon("external", px(14), plan["palette"].accent))

        def paint_scope(target, tree=None):
            """The theme for what one scope built: the search results after each query, everything on a theme
            change, a page built later (`tree` its frame)."""
            colors, family = plan["palette"], plan["family"]
            looks = plan["looks"]
            dress_scope_buttons(target)
            target.boxes[:] = [box for box in target.boxes if box.winfo_exists()]
            for box in target.boxes:
                box.configure(style=looks.combobox(colors.card), font=(family, -fpx(40 / 3)))
                looks.dropdown(box, size=10)
            target.entries[:] = [entry for entry in target.entries if entry.winfo_exists()]
            for entry in target.entries:
                big = getattr(entry, "big", False)
                entry.configure(style=plan["entry"], font=(self.theme_font(heading=True), -fpx(20), "bold") if big
                                else (family, -fpx(40 / 3)))
            dress_segments(target)
            for button, icon_name in target.icon_switches:
                if button.winfo_exists():
                    button.configure(image=icon(icon_name, px(15), self.theme.text))
            if tree is None:
                tree = sheet if target is pages_scope else search_view
            paint_tree(tree, colors.shell)
            for label in target.links:
                paint_link(label)
            paint_tiles(target)
            for flow in target.flows:
                if flow.winfo_exists():
                    flow.configure(bg=colors.shell if flow.master is search_view else colors.card)

        def color_settings(restyle=False):
            theme = self.theme
            family = self.theme_font()
            heading_family = self.theme_font(heading=True)
            treatment = theme.treatment
            colors = plan_palette(theme)
            card, text = colors.card, colors.text
            # The soft red of "Runbook beenden" (draft: #3a2326, edge #5c3439, text #f1d5d5 on the default theme).
            quit_fill = mix_color(card, "#b0444e", .2)
            colors = colors._replace(tones={**colors.tones, "quit": (
                quit_fill, mix_color(card, "#b0444e", .42), mix_color(text, "#f0b8b8", .5),
                mix_color(quit_fill, "#b0444e", .12))})
            looks = PlanLooks.of(dialog, colors, family, px(100) / 100, heading_family=heading_family,
                                 native=self.native)
            plan.update(looks=looks, palette=colors, family=family)
            entry_style = "Settings." + looks.entry(card)
            style.configure(entry_style, padding=(px(6), px(3)))
            bad_style = "Doubled." + entry_style
            style.configure(bad_style, foreground=DOUBLED_KEY)
            style.map(bad_style, foreground=[("disabled", colors.disabled), ("!disabled", DOUBLED_KEY)])
            plan.update(entry=entry_style, bad_entry=bad_style)
            surface, shell, rail, bar_ground, muted = colors.card, colors.shell, colors.rail, colors.bar, colors.muted
            card_edge = looks.edge_soft(surface)
            SettingsSwitch.configure_style(style, theme, family, fpx)
            scroll.configure(style=looks.scrollbar(shell))
            nav_scroll.configure(style=looks.scrollbar(rail))
            style.configure("Settings.Vertical.TScrollbar", troughcolor=surface, background=colors.field,
                            bordercolor=surface, lightcolor=colors.field, darkcolor=colors.field,
                            arrowcolor=colors.accent, arrowsize=px(10), width=px(10), gripcount=0)
            dialog.configure(bg=shell)
            bar.configure(bg=bar_ground, highlightthickness=0)
            for line in (bar_line, footer_line):
                line.configure(bg=card_edge)
            mark.configure(bg=bar_ground)
            title.configure(bg=bar_ground, fg=colors.accent, font=(heading_family, -fpx(52 / 3), "bold"))
            port.configure(bg=bar_ground, fg=muted, font=(family, -fpx(12)))
            footer.configure(bg=bar_ground, highlightthickness=0)
            sheet.configure(bg=shell)
            search_view.configure(bg=shell)
            viewport.configure(bg=shell)
            for each in scopes():
                paint_scope(each)
            for key, frame in settings_pages.items():
                frame.configure(bg=shell)
            paint_extras(sheet)
            settings_body.configure(bg=shell)
            pane.configure(bg=shell)
            nav.configure(bg=rail)
            nav_view.configure(bg=rail)
            draw_sidebar_christmas()
            page_nav.configure(bg=rail)
            rail_line = mix_color(card_edge, rail, 0.3)
            nav_divider.configure(bg=rail_line)
            status_rule.configure(bg=rail_line)
            nav_status.configure(bg=rail)
            status_version.configure(bg=rail, fg=muted, font=(family, -fpx(11)))
            update_button.configure(image=icon("refresh", px(14), colors.accent))
            nav_hint.configure(bg=theme.field_color, fg=colors.text, highlightbackground=card_edge,
                               highlightcolor=card_edge, font=(family, -fpx(12.5)))
            page_heading.configure(bg=shell)
            page_title.configure(bg=shell, font=(heading_family, -fpx(25), "bold"),
                                 fg=colors.text if treatment.motif == CHRISTMAS_MOTIF else colors.accent)
            page_subtitle.configure(bg=shell, fg=muted, font=(family, -fpx(12.5)))
            for label in section_labels:
                label.configure(bg=rail, fg=mix_color(muted, rail, 0.25), font=(family, -fpx(10.5), "bold"))
            field_edge = looks.edge_soft(theme.field_color)
            search_field.on_ring = lambda color: card_corners(search_field.box, theme.field_color, color, shell,
                                                              px(8), corner_images)
            search_field.apply_theme(theme._replace(panel=shell, edge=field_edge), family, icon)
            show_key_state()
            style_page_buttons()
            queue_fit()
            if restyle:
                arrange_actions(footer.winfo_width())
                arrange_navigation(settings_body.winfo_width())
                looks.dress(dialog, caption=bar_ground)

        def paint_extras(tree):
            """The theme's swatches and the screen's chips, drawn rather than coloured, where `tree` holds them."""
            theme, colors, family = self.theme, plan["palette"], plan["family"]
            surface, muted = colors.card, colors.muted
            card_edge = plan["looks"].edge_soft(surface)
            swatches = [widget for widget in all_children(tree) if getattr(widget, "role", None) == "swatches"]
            for canvas in swatches:
                # Design C: the theme's three colours as round discs.
                canvas.configure(bg=surface, height=px(22))
                canvas.delete("all")
                swatch = theme.edge if theme.treatment == CLASSIC else theme.accent
                canvas.discs = [disc(canvas, px(21), shade, card_edge) for shade in (theme.panel, swatch, theme.text)]
                for index, image in enumerate(canvas.discs):
                    canvas.create_image(index * px(25) + 1, 0, image=image, anchor="nw")
            chips = resolution["canvas"]
            if chips is not None and chips.winfo_exists() and str(chips).startswith(f"{tree}."):
                chips.configure(bg=surface)
                chips.delete("all")
                chip_font = (family, -fpx(12))
                measure = tkfont.Font(root=chips, font=chip_font)
                x, height = 0, measure.metrics("linespace") + px(6)
                chips.chips = []
                for text in chips.chip_texts:
                    chip_width = measure.measure(text) + px(16)
                    image = pill_image(chips, chip_width, height, mix_color(surface, theme.text, .1))
                    chips.chips.append(image)
                    chips.create_image(x, 0, image=image, anchor="nw")
                    chips.create_text(x + chip_width / 2, height / 2, text=text, font=chip_font, fill=muted)
                    x += chip_width + px(6)
                chips.configure(width=x, height=height)

        def all_children(widget):
            for child in widget.winfo_children():
                yield child
                yield from all_children(child)

        def update_labels():
            dialog.title(brand_title(word(("Optionen", "Settings"))))
            for each in scopes():
                for variable, value in each.texts:
                    variable.set(word(value))
                for refresh in each.refresh:
                    refresh()
                for flow in each.flows:
                    if flow.winfo_exists():
                        flow.reflow()
            for action, variable in key_vars.items():
                # "Strg" or "Ctrl": the saved keys in the new language, a key being typed stays.
                if same_key(variable.get(), saved_key(action)) and variable.get() != saved_key(action):
                    variable.set(saved_key(action))
            search_field.set_language(self.language)
            search_layout_text()
            sync_page_label()
            refresh_manual_level()
            refresh_panel_status()
            sync_hud_layout()
            sync_runbook_note()
            show_key_state()
            clip_status.set("")
            update_clip_rows()

        # Opening ----------------------------------------------------------------------------------------------------
        search_layout_text()
        select_page(page if page in settings_pages else (DEFAULT_PAGE if DEFAULT_PAGE in settings_pages
                                                         else shown_pages[0]))
        color_settings()
        update_labels()
        refresh_states()
        dialog.update_idletasks()
        # A footer that wraps at the narrowest width adds its rows to the minimum height instead of taking the page's.
        narrow_width = min(width, px(560))
        footer_rows = -(-len(footer_buttons) // footer_columns(narrow_width, footer_buttons))
        footer_row = max(button.winfo_reqheight() for button in footer_buttons) + 2 * px(1)
        dialog.minsize(narrow_width, min(bottom - top, px(320) + (footer_rows - 1) * footer_row))
        dialog.maxsize(right - left - px(16), bottom - top - px(40))
        body_request = width
        arrange_navigation(body_request)
        arrange(viewport.winfo_pixels(viewport.cget("width")))
        arrange_actions(width - 2)
        viewport.bind("<Configure>", lambda event: arrange(event.width))
        settings_body.bind("<Configure>", lambda event: arrange_navigation(event.width))
        footer.bind("<Configure>", arrange_footer)
        dialog.update_idletasks()
        x = (left + right - dialog.winfo_reqwidth()) // 2
        y = (top + bottom - min(bottom - top, dialog.winfo_reqheight() + px(38))) // 2
        dialog.geometry(f"+{x}+{y}")
        dialog.deiconify()
        dialog.update_idletasks()
        plan["looks"].dress(dialog, caption=plan["palette"].bar)
        if self.native and hasattr(self.native, "repaint_changed_only"):
            # Each Tk widget redraws itself on a size change; Windows need not repaint the whole dialog as well.
            try:
                self.native.repaint_changed_only(dialog)
            except Exception:
                pass
        dialog.lift()
        dialog.focus_force()
        guide._schedule_targets()
