"""The crafting workbench as its own window, in the look of the Blueprint planner.

Base on the left, the item in the middle, crafting on the right: the crafting helper suggests the next steps towards
the desired affixes, manual crafting applies any material the item allows. The rules are those of the website's
workbench (poe2_crafting_engine); every step rolls with the catalogue weights and can be undone.
"""

import random
import re
import tkinter as tk
from tkinter import ttk
import tkinter.font  # noqa: F401  (chip widths)

from poe2_build_import_interface_controls import Notice, PlanLooks, PlanMenu, Pill, RoundCard
from poe2_build_import_interface_inventory import _ScrollColumn
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_build_items import SECTIONS, ItemCard, _display_line, _items, item_art_ref, render_item_card
from poe2_build_values_ui import STAT_COLORS
import poe2_crafting_engine as engine
from poe2_crafting_import import ImportProblem, read_item
from poe2_overlay_controls import BrandTitle, brand_sand, brand_title, title_close, watch
from poe2_overlay_theme_art import mix_color
from poe2_round_art import pill_image

ACCENT = "#e7bc83"  # the crafting accent of the website's rulebook
GOOD, NEW, LOST = "#afd391", "#c3e89b", "#ffa994"
# The groups follow the trade site: shields, bucklers, foci and quivers (slot "off") are armour.
SLOT_GROUPS = (
    ("weapons", "Waffen", "Weapons", ("main",)),
    ("armour", "Rüstung", "Armour", ("helm", "body", "gloves", "boots", "off")),
    ("jewellery", "Schmuck", "Jewellery", ("ring", "amulet", "belt")),
    ("jewels", "Juwelen", "Jewels", ("jewel",)),
    ("other", "Sonstiges", "Other", ()),
)
TYPE_LABELS = engine.TYPE_LABELS
SEARCH_DELAY = 160  # ms after the last keystroke before the base list follows the search
AUTO_OPEN = 60  # a search with at most this many hits opens their classes by itself
ATTRIBUTES = (("str", "STR"), ("dex", "DEX"), ("int", "INT"))
CATEGORY_LABELS = {
    "Currency": ("Sphären", "Currency", "Orbs"), "Essences": ("Essenzen", "Essences", "Essences"),
    "Abyss": ("Entweihung", "Desecration", "Desecration"), "Ritual": ("Omen", "Omens", "Omens"),
    "Expedition": ("Legierungen", "Alloys", "Alloys"), "premium": ("Seltene und teure Materialien",
                                                                   "Rare and expensive materials",
                                                                   "Seltene und teure Materialien"),
}
STRATEGIES = (("auto", "Automatisch", "Automatic", "Automatisch"), ("prefix", "Präfixe zuerst", "Prefixes first",
                                                                     "Prefixes zuerst"),
              ("suffix", "Suffixe zuerst", "Suffixes first", "Suffixes zuerst"),
              ("target", "Wunschaffix treffen", "Hit target affix", "Wunschaffix treffen"))
STATUS_LABELS = {
    "guaranteed": ("Garantiert", "Guaranteed"), "reveal": ("Jetzt aufdecken", "Reveal now"),
    "revealRoll": ("Aufdecken · Zielwert zufällig", "Reveal · target value is random"),
    "random": ("Kann rollen", "Can roll"), "divine": ("Wert neu würfeln", "Reroll value"),
    "desecrate": ("Entweihen → aufdecken", "Desecrate → reveal"), "echo": ("Enthüllung neu würfeln", "Reroll reveal"),
    "setup": ("Kann den Weg freimachen", "Can make room"), "retryReveal": ("Enthüllen und neu ansetzen", "Reveal and retry"),
}
KIND_SUFFIX = {"crafted": " (crafted)", "fractured": " (fractured)", "desecrated": " (desecrated)"}
PLACEHOLDER = 97531


def _base_group(base):
    slot = base.get("slot")
    for key, _, _, slots in SLOT_GROUPS:
        if slot in slots:
            return key
    return "other"


class BaseEntry:
    """A base in the list: its name, the name shown, its class, group, drop level, attributes and search words."""

    __slots__ = ("name", "shown", "kind", "group", "level", "attrs", "words")

    def __init__(self, name, shown, kind, group, level, attrs, words):
        self.name, self.shown, self.kind, self.group = name, shown, kind, group
        self.level, self.attrs, self.words = level, attrs, words


def _pair_hover(button, chip):
    """The chip at a row's end lights up with its row and passes clicks on; chip.rest and chip.lit name its styles."""
    button.bind("<Enter>", lambda _e: chip.configure(style=chip.lit), add="+")
    button.bind("<Leave>", lambda _e: chip.configure(style=chip.rest), add="+")
    chip.bind("<Enter>", lambda _e: (button.state(["active"]), chip.configure(style=chip.lit)))
    chip.bind("<Leave>", lambda _e: (button.state(["!active"]), chip.configure(style=chip.rest)))
    chip.bind("<ButtonRelease-1>", lambda _e: button.invoke())


class BaseRow:
    """A base drawn on its class's canvas: the ids of its surface, name, level chip and the chip's number."""

    __slots__ = ("name", "top", "surface", "label", "chip", "level")

    def __init__(self, name, top, surface, label, chip, level):
        self.name, self.top, self.surface, self.label, self.chip, self.level = name, top, surface, label, chip, level


class BaseSection:
    """A class of bases (Daggers, Boots, …) that opens on a click. Its rows are drawn on one canvas the first time
    they show: on Windows a widget per row costs about 4 ms, a drawn row a few canvas items. Filtering redraws the
    canvas, choosing a base only repaints the two rows that change, the pointer lights the row under it."""

    def __init__(self, owner, kind, names):
        self.owner, self.kind, self.names = owner, kind, names
        colors, px = owner.palette, owner.px
        self.frame = tk.Frame(owner.base_list.body, bg=colors.rail)
        self.head = ttk.Button(self.frame, style=owner.section_style(), cursor="hand2", takefocus=False,
                               command=lambda: owner.toggle_section(kind))
        self.head.pack(fill="x", pady=(px(4), px(1)))
        # ttk labels: a tk.Label with its own font costs about a millisecond each under Linux (Xft).
        rest, lit = colors.tones["section"][0], colors.tones["section"][3]
        self.count = ttk.Label(self.head, compound="center", cursor="hand2", style=owner.chip_style(rest))
        self.count.place(relx=1, x=-px(8), rely=.5, anchor="e")
        self.count.rest, self.count.lit, self.fill = owner.chip_style(rest), owner.chip_style(lit), rest
        _pair_hover(self.head, self.count)
        self.box = tk.Canvas(self.frame, bg=colors.rail, highlightthickness=0, bd=0, width=1, height=1,
                             cursor="hand2", takefocus=False)
        self.box.bind("<Configure>", self.resized)
        self.box.bind("<Motion>", lambda event: self.hover(self.row_at(event.y)))
        self.box.bind("<Leave>", lambda _event: self.hover(None))
        self.box.bind("<ButtonRelease-1>", self.click)
        self.rows, self.shown, self.matches, self.open, self.total = {}, [], list(names), False, None
        self.width, self.lit = 0, None
        owner.base_list.bind_wheel(self.frame)

    def update(self, names, open_):
        owner = self.owner
        self.matches = names
        total = len(names)
        if total != self.total or open_ != self.open:
            self.total = total
            self.head.configure(text=("▾ " if open_ else "▸ ") + owner.kind_label(self.kind))
            fill = mix_color(self.fill, owner.palette.text, .1)
            self.count.configure(text=str(total), image=owner.chip_image(str(total), fill))
        self.open = open_
        if not open_:
            if self.box.winfo_manager():
                self.box.pack_forget()
            return
        if names != self.shown or not self.rows:
            self.draw(names)
        if not self.box.winfo_manager():
            self.box.pack(fill="x", pady=(0, owner.row_gap))

    def draw(self, names, width=None):
        owner, box = self.owner, self.box
        box.delete("all")
        self.rows, self.lit, self.shown = {}, None, list(names)
        # The canvas fills the list's width; before it shows, the list itself tells that width.
        self.width = width or (box.winfo_width() if box.winfo_ismapped() else 0) \
            or owner.base_list.canvas.winfo_width()
        if self.width <= 1:
            self.width = owner.px(260)
        for index, name in enumerate(names):
            self.rows[name] = owner.draw_row(box, name, index * owner.row_pitch, self.width)
        box.configure(height=max(1, len(names) * owner.row_pitch - owner.row_gap))

    def resized(self, event):
        if event.width > 1 and event.width != self.width and self.shown:
            self.draw(self.shown, event.width)

    def row_at(self, y):
        pitch = self.owner.row_pitch
        index = y // pitch if y >= 0 else -1
        if 0 <= index < len(self.shown) and y - index * pitch < self.owner.row_height:
            return self.shown[index]
        return None

    def hover(self, name):
        if name == self.lit:
            return
        previous, self.lit = self.lit, name
        for each in (previous, name):
            if each in self.rows:
                self.paint(each)

    def paint(self, name):
        self.owner.paint_row(self.box, self.rows[name], self.width, lit=name == self.lit)

    def click(self, event):
        # The release counts where it happens: a press dragged off the list chooses nothing.
        name = self.row_at(event.y) if 0 <= event.x < self.width else None
        if name:
            self.owner.choose_base(name)

    # What a row shows, for tests and checks.
    def text_of(self, name):
        return self.box.itemcget(self.rows[name].label, "text")

    def level_of(self, name):
        return self.box.itemcget(self.rows[name].level, "text")

    def surface_of(self, name):
        return self.box.itemcget(self.rows[name].surface, "image")


class CraftingWindow:
    def __init__(self, app):
        self.app = app
        self.language = app.language
        self.db = engine.bench()
        self.rng = random.Random()
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = plan_palette(app.theme)
        colors = self.palette
        # Design C: STR, DEX and INT wear their attribute colours; the mode switch sits in a round track.
        for key, stat in (("str", "strength"), ("dex", "dexterity"), ("int", "intelligence")):
            tint = STAT_COLORS.get(stat, colors.accent)
            colors.tones[f"attr-{key}"] = (colors.card, mix_color(colors.card, tint, .5), tint,
                                           mix_color(colors.card, tint, .16))
            colors.tones[f"attr-{key}-on"] = (mix_color(colors.card, tint, .28), tint, mix_color(tint, "#ffffff", .3),
                                              mix_color(colors.card, tint, .36))
        colors.tones["track"] = (colors.rail, colors.rail, colors.muted, mix_color(colors.rail, colors.text, .07))
        # A class heading in the base list: flat on the rail, lit under the pointer.
        colors.tones["section"] = (colors.rail, colors.rail, colors.muted, mix_color(colors.rail, colors.text, .07))
        self.row_styles = {}
        self.chip_fonts, self.chip_images = {}, {}
        self.sections = {}
        self.search_job = None
        self.marked = None
        self.window = tk.Toplevel(app.root)
        self.window.title(brand_title(self.text("Crafting-Werkbank", "Crafting workbench")))
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None))
        self.px = self.looks.px
        self.family = chrome_family(app)
        width = min(self.window.winfo_screenwidth() - 40, self.px(1320))
        height = min(self.window.winfo_screenheight() - 80, self.px(820))
        x = (self.window.winfo_screenwidth() - width) // 2
        y = max(0, (self.window.winfo_screenheight() - height - 34) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.minsize(min(width, self.px(980)), min(height, self.px(560)))
        self.window.configure(bg=self.palette.shell)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        state = getattr(app, "crafting_bench_state", None) or {}
        self.item = state.get("item")
        self.wishes = state.get("wishes", {})
        self.plans = state.get("plans", {})
        self.mode = state.get("mode", "helper")
        self.group = state.get("group", "armour")
        self.attributes = set(state.get("attributes", ()))
        self.undo, self.redo = list(state.get("undo", ())), list(state.get("redo", ()))
        self.entries, self.kinds = self.build_index()
        # The classes the user opened; with a base already chosen its class starts open.
        self.expanded = set(state.get("expanded", ()))
        if "expanded" not in state and self.item and self.item["base"] in self.entries:
            self.expanded.add(self.entries[self.item["base"]].kind)
        self.collapsed = set()
        self.options_open = False
        self.last_change = None
        self.unread = []  # lines of a copied item the workbench could not place
        self.row_font = (self.looks.family, 9, "normal")
        self.row_metrics()
        self.build()
        self.fill_bases()
        self.refresh()
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # ------------------------------------------------------------------ helpers

    def text(self, de, en, hybrid=None):
        if self.language == "en":
            return en
        if self.language == "hybrid" and hybrid is not None:
            return hybrid
        return de

    def label(self, labels):
        return self.text(*labels)

    def font(self, size=10, weight="normal"):
        return (self.family, size, weight)

    def material_name(self, name):
        record = self.db.currencies.get(name) or {}
        return record.get("de") or name if self.language == "de" else name

    def base_name(self, name):
        """The name a base has in 1.0: the data keys bases by their 0.5 name and keeps the new one in name10."""
        if self.language != "de":
            return (self.db.bases.get(name) or {}).get("name10") or name
        return (_items().get(name) or {}).get("de") or name

    def kind_label(self, kind):
        de, en = TYPE_LABELS.get(kind, (kind, kind))
        return self.text(de, en, en)

    def line(self, text):
        return _display_line(text, self.language)

    def template(self, text):
        """A tier line with its ranges, translated: the ranges stand in as numbers through the translation."""
        ranges = []

        def hold(match):
            ranges.append(match.group(0))
            return str(PLACEHOLDER + len(ranges) - 1)

        held = engine.RANGE.sub(hold, text)
        translated = self.line(held)
        for index, value in enumerate(ranges):
            translated = translated.replace(str(PLACEHOLDER + index), value, 1)
        return translated

    def wish_text(self, wish):
        family = self.db.family(wish["id"])
        text = self.template(engine.wish_label(family, wish.get("rank")))
        if wish.get("rank"):
            text += f" · T{wish['rank']}" + (self.text(" oder besser", " or better") if wish.get("minimum") else "")
        if wish.get("value") is not None:
            text += " · ≥ " + engine._plain(wish["value"])
        return text

    def key(self):
        return self.item["base"] if self.item else ""

    def plan(self):
        plan = self.plans.get(self.key())
        if plan is None:
            plan = self.plans[self.key()] = engine.Plan()
        return plan

    def remember(self):
        self.app.crafting_bench_state = {"item": self.item, "wishes": self.wishes, "plans": self.plans,
                                         "mode": self.mode, "group": self.group, "attributes": sorted(self.attributes),
                                         "expanded": sorted(self.expanded),
                                         "undo": self.undo[-50:], "redo": self.redo[-50:]}

    def close(self):
        if self.search_job:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        self.remember()
        self.window.destroy()

    def notify(self, text):
        self.notice.show(text, seconds=4)

    def error_text(self, code):
        return {
            "level": self.text("Gib eine ganze Gegenstandsstufe von 1 bis 100 ein.", "Enter a whole item level from 1 to 100."),
            "tier-level": self.text("Die gewählten Affixe erfordern eine höhere Gegenstandsstufe.",
                                    "The selected affixes require a higher item level."),
            "capacity": self.text("Auf dieser Affixseite ist kein Platz mehr frei.",
                                  "No slot is free on this affix side."),
            "magic-cap": self.text("Ein magisches Item trägt höchstens einen Präfix und einen Suffix. Entferne zuerst "
                                   "Mods.", "A magic item holds at most one prefix and one suffix. Remove modifiers "
                                   "first."),
            "group": self.text("Diese Modgruppe liegt schon auf dem Item.", "This modifier group is already on the item."),
            "rarity": self.text("Die Seltenheit passt nicht zu diesem Craft.", "The rarity does not allow this craft."),
            "pool": self.text("Kein passender Mod im Pool.", "No eligible modifier in the pool."),
        }.get(code, self.text("Dieser Craft ist im aktuellen Itemzustand nicht möglich.",
                              "This craft is not possible in the current item state."))

    # ------------------------------------------------------------------ layout

    def build(self):
        colors, px = self.palette, self.px
        content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        bar = tk.Frame(content, bg=colors.bar, padx=px(12), pady=px(8))
        bar.pack(fill="x")
        # The brand in place of the window's name (Fabi, 20.12.2026): icon, "Buildschmiede Runbook", sand dot, name.
        self.brand = BrandTitle(bar, self.text("Crafting-Werkbank", "Crafting workbench"), px=px, family=self.family,
                                heading_family=self.looks.heading_family, text=colors.text,
                                sand=brand_sand(self.app.theme))
        self.brand.pack(side="left")
        self.mode_pills = {}
        track = RoundCard(bar, self.looks, fill=colors.rail, edge=mix_color(colors.line, colors.rail, .35),
                          ground=colors.bar, padx=4, pady=4, radius=px(12))
        track.pack(side="left", padx=(px(12), 0))
        for key, de, en in (("helper", "Crafting-Helfer", "Crafting helper"), ("manual", "Manuell craften", "Manual crafting")):
            pill = Pill(track.body, self.text(de, en), lambda key=key: self.set_mode(key), looks=self.looks,
                        ground=colors.rail, tone="track", pady=2)
            pill.pack(side="left", padx=(0 if key == "helper" else px(2), 0))
            self.mode_pills[key] = pill
        # Windows: the brand line is the title bar, its X at the right end (poe2_overlay_controls.title_close).
        self.close_mark = title_close(self.window, bar, self.brand, looks=self.looks, points=10, pady=5)
        if self.close_mark is not None:
            self.close_mark.pack(side="right", padx=(px(12), 0))
        self.redo_pill = Pill(bar, self.text("Wiederholen", "Redo"), self.redo_step, looks=self.looks, ground=colors.bar)
        self.redo_pill.pack(side="right")
        self.undo_pill = Pill(bar, self.text("Rückgängig", "Undo"), self.undo_step, looks=self.looks, ground=colors.bar)
        self.undo_pill.pack(side="right", padx=(0, px(4)))
        Pill(bar, self.text("Neu beginnen", "Start over"), self.restart, looks=self.looks,
             ground=colors.bar).pack(side="right", padx=(0, px(12)))
        # An item copied in the game (Ctrl+C, best Ctrl+Alt+C) as the starting point; Ctrl+V does the same.
        Pill(bar, self.text("Item aus dem Spiel einfügen", "Paste item from the game"), self.paste_item,
             looks=self.looks, ground=colors.bar).pack(side="right", padx=(0, px(4)))
        for sequence in ("<Control-v>", "<Control-V>"):
            self.window.bind(sequence, self.paste_shortcut)
        tk.Frame(content, bg=colors.line, height=1).pack(fill="x")
        body = tk.Frame(content, bg=colors.shell)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, minsize=px(290))
        body.columnconfigure(1, weight=5, uniform="bench")
        body.columnconfigure(2, weight=6, uniform="bench")
        body.rowconfigure(0, weight=1)
        self.build_bases(body)
        self.centre = _ScrollColumn(body, colors.shell)
        self.centre.frame.grid(row=0, column=1, sticky="nsew", padx=(px(12), px(6)), pady=px(10))
        self.right = _ScrollColumn(body, colors.shell)
        self.right.frame.grid(row=0, column=2, sticky="nsew", padx=(px(6), px(12)), pady=px(10))
        for column in (self.centre, self.right):
            self.slim_scrollbar(column, colors.shell)

    def build_bases(self, parent):
        colors, px = self.palette, self.px
        rail = tk.Frame(parent, bg=colors.rail, padx=px(10), pady=px(10))
        rail.grid(row=0, column=0, sticky="nsew")
        tk.Label(rail, text=self.text("Basis wählen", "Choose a base"), bg=colors.rail, fg=colors.text,
                 font=self.font(11, "bold"), anchor="w").pack(fill="x")
        self.search = tk.StringVar()
        entry = ttk.Entry(rail, textvariable=self.search, style=self.looks.entry(colors.rail), font=self.font(10))
        entry.pack(fill="x", pady=(px(6), px(6)))
        # Typing only restarts a short timer; the list follows once the keys rest, Enter at once.
        watch(entry, self.search, lambda *_: self.schedule_search())
        entry.bind("<Return>", lambda _e: self.flush_search())
        groups = tk.Frame(rail, bg=colors.rail)
        groups.pack(fill="x")
        self.group_pills = {}
        for index, (key, de, en, _) in enumerate(SLOT_GROUPS):
            pill = Pill(groups, self.text(de, en), lambda key=key: self.set_group(key), looks=self.looks, size=9,
                        ground=colors.rail, padx=6, pady=2)
            pill.grid(row=index // 3, column=index % 3, sticky="w", padx=(0, px(4)), pady=(0, px(4)))
            self.group_pills[key] = pill
        attributes = tk.Frame(rail, bg=colors.rail)
        attributes.pack(fill="x", pady=(0, px(6)))
        self.attribute_pills = {}
        for key, label in ATTRIBUTES:
            pill = Pill(attributes, label, lambda key=key: self.toggle_attribute(key), looks=self.looks, size=9,
                        ground=colors.rail, padx=6, pady=2, tone=f"attr-{key}")
            pill.pack(side="left", padx=(0, px(4)))
            self.attribute_pills[key] = pill
        self.base_list = _ScrollColumn(rail, colors.rail)
        self.base_list.frame.pack(fill="both", expand=True)
        self.slim_scrollbar(self.base_list, colors.rail)
        self.no_bases = tk.Label(self.base_list.body, text=self.text("Keine passende Basis gefunden.",
                                                                     "No matching base found."),
                                 bg=colors.rail, fg=colors.muted, font=self.font(9), anchor="w")
        # The wheel scrolls the list over its empty end too; sections and rows bind themselves when built.
        self.base_list.bind_wheel(self.base_list.canvas)

    def slim_scrollbar(self, column, ground):
        """Design C: the slim, round scrollbar of the planner instead of the platform's."""
        for bar in column.frame.grid_slaves(column=1):
            bar.configure(style=self.looks.scrollbar(ground))
            column.frame.columnconfigure(1, minsize=bar.winfo_reqwidth())

    def row_metrics(self):
        """Height, gap and pitch of a drawn base row, as tall as the round row buttons were."""
        font = tk.font.Font(root=self.window, font=self.row_font)
        _, border = self.looks.image(self.palette.rail, self.palette.rail, self.palette.rail)
        self.row_height = max(font.metrics("linespace") + 2 * self.px(4), 2 * border)
        self.row_gap = self.px(3)
        self.row_pitch = self.row_height + self.row_gap

    def row_image(self, tone, lit, width):
        """The round surface of a base row at the list's width: the nine-slice picture of the row buttons, with its
        straight middle repeated by Tk (photo copy -to tiles the source)."""
        key = ("row", tone, lit, width)
        image = self.chip_images.get(key)
        if image is None:
            colors = self.palette
            fill, edge, _, light = colors.tones[tone]
            if lit:
                fill, edge = light, light if edge == fill else edge
            source, border = self.looks.image(fill, edge, colors.rail)
            image = self.chip_images[key] = tk.PhotoImage(master=self.window, width=width, height=self.row_height)
            size_x, size_y = source.width(), source.height()
            columns = ((0, border, 0, border), (border, size_x - border, border, width - border),
                       (size_x - border, size_x, width - border, width))
            rows = ((0, border, 0, border), (border, size_y - border, border, self.row_height - border),
                    (size_y - border, size_y, self.row_height - border, self.row_height))
            for sx0, sx1, dx0, dx1 in columns:
                for sy0, sy1, dy0, dy1 in rows:
                    if dx1 > dx0 and dy1 > dy0:
                        image.tk.call(image, "copy", source, "-from", sx0, sy0, sx1, sy1, "-to", dx0, dy0, dx1, dy1)
        return image

    def draw_row(self, canvas, name, top, width):
        """A base as a round row on its class's canvas: the name on the left, the drop level as a chip at the end."""
        colors, px = self.palette, self.px
        entry = self.entries[name]
        tone = "selected" if self.item and self.item["base"] == name else "plain"
        fill, _, ink, _ = colors.tones[tone]
        middle = top + self.row_height // 2
        surface = canvas.create_image(0, top, anchor="nw", image=self.row_image(tone, False, width))
        label = canvas.create_text(px(10), middle, anchor="w", text=entry.shown, fill=ink, font=self.row_font)
        text = str(entry.level)
        image = self.chip_image(text, mix_color(fill, colors.text, .1))
        right = width - px(8)
        chip = canvas.create_image(right, middle, anchor="e", image=image)
        level = canvas.create_text(right - image.width() // 2, middle, text=text, fill=colors.muted,
                                   font=self.font(8, "bold"))
        # A long name stops short of the chip.
        limit = right - image.width() - px(6)
        box = canvas.bbox(label)
        if box and box[2] > limit:
            shown = entry.shown
            while shown and (box := canvas.bbox(label)) and box[2] > limit:
                shown = shown[:-1]
                canvas.itemconfigure(label, text=shown.rstrip() + "…")
        return BaseRow(name, top, surface, label, chip, level)

    def paint_row(self, canvas, row, width, lit=False):
        colors = self.palette
        tone = "selected" if self.item and self.item["base"] == row.name else "plain"
        fill, _, ink, _ = colors.tones[tone]
        canvas.itemconfigure(row.surface, image=self.row_image(tone, lit, width))
        canvas.itemconfigure(row.label, fill=ink)
        canvas.itemconfigure(row.chip, image=self.chip_image(canvas.itemcget(row.level, "text"),
                                                            mix_color(fill, colors.text, .1)))

    def section_style(self):
        if "section" not in self.row_styles:
            name = "Head." + self.looks.button("section", self.palette.rail, size=9)
            self.looks.style.configure(name, anchor="w", padding=(self.px(6), self.px(3), self.px(40), self.px(3)))
            self.row_styles["section"] = name
        return self.row_styles["section"]

    def chip_image(self, text, fill, size=8):
        """The capsule behind a chip's text, kept per text and colour: measuring text is slow under Linux (Xft)."""
        key = (text, fill, size)
        image = self.chip_images.get(key)
        if image is None:
            measure = self.chip_fonts.get(size)
            if measure is None:
                measure = self.chip_fonts[size] = tk.font.Font(root=self.window, font=self.font(size, "bold"))
            image = self.chip_images[key] = pill_image(self.window, measure.measure(text) + 2 * self.px(6),
                                                       measure.metrics("linespace") + self.px(3), fill)
        return image

    def chip_style(self, ground, ink=None, size=8):
        """The style of a chip's label on a ground; the capsule itself is the label's picture."""
        ink = ink or self.palette.muted
        key = ("chip", ground, ink, size)
        if key not in self.row_styles:
            name = f"Chip{len(self.row_styles)}.{self.looks.prefix}.TLabel"
            self.looks.style.configure(name, font=self.font(size, "bold"), background=ground, foreground=ink,
                                       padding=0, borderwidth=0)
            self.row_styles[key] = name
        return self.row_styles[key]

    def chip(self, parent, text, *, fill, ink, ground, size=8):
        """A round chip: a capsule picture behind the text of a plain label."""
        image = self.chip_image(text, fill, size)
        label = ttk.Label(parent, text=text, image=image, compound="center", style=self.chip_style(ground, ink, size))
        label.image = image
        return label

    # ------------------------------------------------------------------ state changes

    def set_mode(self, mode):
        self.mode = mode
        self.refresh()

    def set_group(self, key):
        self.group = key
        if self.search.get().strip():
            # A group pill leaves the search: the list then shows the group the user picked.
            self.search.set("")
        self.fill_bases()

    def toggle_attribute(self, key):
        self.attributes ^= {key}
        self.fill_bases()

    def toggle_section(self, kind):
        section = self.sections[kind]
        if section.open:
            self.expanded.discard(kind)
            self.collapsed.add(kind)
        else:
            self.expanded.add(kind)
            self.collapsed.discard(kind)
        section.update(section.matches, not section.open)
        self.remember()

    def schedule_search(self):
        if self.search_job:
            self.window.after_cancel(self.search_job)
        self.search_job = self.window.after(SEARCH_DELAY, self.fill_bases)

    def flush_search(self):
        """Shows the search's result now instead of after the typing pause."""
        if self.search_job:
            self.fill_bases()

    def change(self, item, note="", unread=()):
        if item is None:
            return
        self.undo.append(self.item)
        self.redo.clear()
        self.last_change = (self.item, item)
        self.item = item
        self.unread = list(unread)
        self.refresh()
        if note:
            self.notify(note)

    def undo_step(self):
        self.unread = []
        if self.undo:
            self.redo.append(self.item)
            self.item = self.undo.pop()
            self.last_change = None
            self.refresh()

    def redo_step(self):
        self.unread = []
        if self.redo:
            self.undo.append(self.item)
            self.item = self.redo.pop()
            self.last_change = None
            self.refresh()

    def restart(self):
        if self.item:
            self.change(engine.new_item(self.item["base"], self.item["level"], self.db))

    def choose_base(self, name):
        level = self.item["level"] if self.item else 82
        level = max(level, self.db.bases[name].get("dropLevel") or 1)
        self.change(engine.new_item(name, level, self.db))

    def take_goal(self, base, level, wishes=()):
        """A build guide's slot on the workbench (Fabi, 18.12.2026): its base as a normal item at the phase's level, the
        families of its stat priorities as desired affixes and the helper open. False for a base the data lacks."""
        if base not in self.db.bases:
            self.notify(self.text("Diese Basis kennt die Werkbank noch nicht.", "The workbench does not know this base yet."))
            return False
        level = max(int(level or 1), self.db.bases[base].get("dropLevel") or 1)
        entry = self.entries.get(base)
        if entry and entry.group != self.group and not self.search.get().strip():
            self.set_group(entry.group)
        if entry and entry.kind in self.sections and not self.sections[entry.kind].open:
            self.toggle_section(entry.kind)
        self.mode = "helper"
        self.change(engine.new_item(base, level, self.db), self.text(f"Aus dem Build-Guide: {self.base_name(base)}",
                                                                     f"From the build guide: {self.base_name(base)}"))
        listed = self.wishes.setdefault(self.key(), [])
        for ident in wishes:
            if ident and self.db.family(ident) and not any(wish["id"] == ident for wish in listed):
                listed.append({"id": ident})
        self.refresh()
        return True

    def paste_item(self):
        """The item in the clipboard, as the game copies it, becomes the item on the workbench: base, rarity, item level
        and its modifiers with tier and roll. Lines it cannot place stay listed under the item."""
        try:
            text = self.window.clipboard_get()
        except tk.TclError:
            text = ""
        try:
            result = read_item(text, self.db, self.language)
        except ImportProblem as problem:
            self.notify(self.import_text(str(problem)))
            return
        item = result.item
        # The list shows the pasted base: its group, its class open.
        entry = self.entries.get(item["base"])
        if entry and entry.group != self.group and not self.search.get().strip():
            self.set_group(entry.group)
        if entry and entry.kind in self.sections and not self.sections[entry.kind].open:
            self.toggle_section(entry.kind)
        rarity = {"normal": ("normal", "normal"), "magic": ("magisch", "magic"), "rare": ("selten", "rare")}
        count = len(item["mods"])
        self.change(item, self.text(f"Übernommen: {self.base_name(item['base'])}, {rarity[item['rarity']][0]}, "
                                    f"{count} {'Mod' if count == 1 else 'Mods'}",
                                    f"Taken over: {self.base_name(item['base'])}, {rarity[item['rarity']][1]}, "
                                    f"{count} modifier{'' if count == 1 else 's'}"), unread=result.unread)

    def paste_shortcut(self, event):
        # Ctrl+V in a text field pastes there as always.
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Text)):
            return None
        self.paste_item()
        return "break"

    def import_text(self, code):
        return {
            "empty": self.text("In der Zwischenablage ist kein Item. Fahre im Spiel über das Item und drücke Strg+C "
                               "(besser Strg+Alt+C), dann hier einfügen.",
                               "There is no item in the clipboard. Hover the item in the game and press Ctrl+C (better "
                               "Ctrl+Alt+C), then paste it here."),
            "unique": self.text("Uniques lassen sich nicht craften.", "Uniques cannot be crafted."),
            "base": self.text("Diese Basis kennt die Werkbank nicht.", "The workbench does not know this base."),
        }.get(code, self.text("Dieses Item lässt sich in der Werkbank nicht craften.",
                              "This item cannot be crafted in the workbench."))

    def set_rarity(self, value):
        """Manual crafting from an item one already has: the rarity is set by hand."""
        if not self.item or value == self.item["rarity"]:
            return
        try:
            self.change(engine.manual_set_rarity(self.item, self.db, value))
        except engine.CraftError as error:
            code = str(error)
            self.notify(self.error_text("magic-cap" if code == "capacity" and value == "magic" else code))

    def set_level(self, value):
        try:
            level = int(value)
            self.change(engine.set_level(self.item, self.db, level))
        except ValueError:
            self.notify(self.error_text("level"))
            self.refresh()
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))
            self.refresh()

    def run(self, action):
        try:
            result = action.apply(self.rng)
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))
            return
        self.change(result, self.material_name(action.name) if action.step != "reveal" else "")

    # ------------------------------------------------------------------ rendering

    def refresh(self):
        for key, pill in self.mode_pills.items():
            pill.set_tone("selected" if key == self.mode else "track")
        self.undo_pill.button.state(["!disabled"] if self.undo else ["disabled"])
        self.redo_pill.button.state(["!disabled"] if self.redo else ["disabled"])
        self.mark_selection()
        for column in (self.centre, self.right):
            for child in column.body.winfo_children():
                child.destroy()
        self.draw_item(self.centre.body)
        if self.item:
            (self.draw_helper if self.mode == "helper" else self.draw_manual)(self.right.body)
        for column in (self.centre, self.right):
            column.canvas.yview_moveto(0)
            column.bind_wheel(column.body)
        self.remember()

    def build_index(self):
        """Every released base by its class: the list groups bases by the class in the data, never by their name,
        and a search finds a base by its name (0.5, 1.0 and German) and by its class."""
        entries, kinds = {}, {}
        items = _items()
        for name, base in self.db.bases.items():
            if base.get("release", "released") != "released" or base.get("hidden"):
                continue
            kind = base.get("type") or ""
            de, en = TYPE_LABELS.get(kind, (kind, kind))
            words = (name, base.get("name10"), (items.get(name) or {}).get("de"), kind, de, en)
            entries[name] = BaseEntry(name, self.base_name(name), kind, _base_group(base), base.get("dropLevel") or 0,
                                      frozenset(base.get("attrs") or ()),
                                      " ".join(word.casefold() for word in words if word))
            kinds.setdefault(kind, []).append(name)
        for names in kinds.values():
            names.sort(key=lambda name: (entries[name].level, entries[name].shown.casefold()))
        return entries, kinds

    def kinds_of(self, group=None):
        """The classes of a group (or of every group) in group order, then alphabetically as shown."""
        order = [key for key, *_ in SLOT_GROUPS]
        kinds = [kind for kind in self.kinds
                 if group is None or self.entries[self.kinds[kind][0]].group == group]
        return sorted(kinds, key=lambda kind: (order.index(self.entries[self.kinds[kind][0]].group),
                                                self.kind_label(kind).casefold()))

    def fill_bases(self):
        """Shows the classes of the chosen group, or of every group while searching, with the bases that pass the
        search and the attribute filter. Closed classes build no rows; open ones reuse the rows they built."""
        if self.search_job:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        words = self.search.get().casefold().split()
        if words != getattr(self, "last_words", None):
            self.collapsed.clear()
            self.last_words = words
        for key, pill in self.group_pills.items():
            pill.set_tone("selected" if key == self.group and not words else "plain")
        for key, pill in self.attribute_pills.items():
            pill.set_tone(f"attr-{key}-on" if key in self.attributes else f"attr-{key}")
        plan = []
        for kind in self.kinds_of(None if words else self.group):
            names = [name for name in self.kinds[kind]
                     if (not self.attributes or self.attributes <= self.entries[name].attrs)
                     and all(word in self.entries[name].words for word in words)]
            if names:
                plan.append((kind, names))
        auto = bool(words) and sum(len(names) for _, names in plan) <= AUTO_OPEN
        for section in self.sections.values():
            if section.frame.winfo_manager():
                section.frame.pack_forget()
        if self.no_bases.winfo_manager():
            self.no_bases.pack_forget()
        for kind, names in plan:
            section = self.sections.get(kind)
            if section is None:
                section = self.sections[kind] = BaseSection(self, kind, self.kinds[kind])
            section.update(names, kind in self.expanded or (auto and kind not in self.collapsed))
            section.frame.pack(fill="x")
        if not plan:
            self.no_bases.pack(fill="x", pady=(self.px(6), 0))
        self.base_list.canvas.yview_moveto(0)

    def mark_selection(self):
        """Repaints the row of the base that was chosen before and the row of the base chosen now."""
        current = self.item["base"] if self.item else None
        if current == self.marked:
            return
        for name in (self.marked, current):
            entry = self.entries.get(name) if name else None
            section = self.sections.get(entry.kind) if entry else None
            if section and name in section.rows:
                section.paint(name)
        self.marked = current

    def card(self):
        item, db = self.item, self.db
        base = db.bases[item["base"]]
        sections = []
        if base.get("implicit"):
            sections.append((SECTIONS["implicit"][0], [self.template(line) for line in base["implicit"]]))
        lines = []
        for row in item["mods"]:
            suffix = KIND_SUFFIX.get(row["kind"], "")
            if row.get("pendingReveal"):
                lines.append(self.text("Unenthüllter Modifikator", "Unrevealed modifier") + suffix)
                continue
            for text in engine.row_lines(row, db):
                lines.append(self.line(text) + suffix)
        if lines:
            sections.append((SECTIONS["explicit"][0], lines))
        status = [f"{self.text('Gegenstandsstufe', 'Item Level')}: {item['level']}"]
        if item.get("quality"):
            status.insert(0, f"{self.text('Qualität', 'Quality')}: +{item['quality']}%")
        sections.insert(0, (SECTIONS["properties"][0], status))
        if item.get("omens"):
            sections.append((SECTIONS["status"][0], [self.text("Aktive Omen: ", "Active omens: ")
                                                     + ", ".join(self.material_name(n) for n in item["omens"])]))
        rarity = item["rarity"]
        title = self.base_name(item["base"])
        label = {"normal": ("Normal", "Normal"), "magic": ("Magisch", "Magic"), "rare": ("Selten", "Rare")}[rarity]
        return ItemCard(title, self.text(*label), rarity, item_art_ref(item["base"], item["base"]), tuple(sections),
                        self.text(*label))

    def draw_item(self, parent):
        colors, px = self.palette, self.px
        if not self.item:
            tk.Label(parent, text=self.text("Wähle links eine Basis oder füge ein Item aus dem Spiel ein (im Spiel "
                                            "Strg+Alt+C, hier Strg+V). Danach craftest du Schritt für Schritt mit den "
                                            "Mod-Pools von 1.0.",
                                            "Choose a base on the left or paste an item from the game (Ctrl+Alt+C in "
                                            "the game, Ctrl+V here). Then craft it step by step with the modifier "
                                            "pools of 1.0."),
                     bg=colors.shell, fg=colors.muted, font=self.font(10), justify="left", wraplength=px(380),
                     anchor="w").pack(fill="x", pady=px(20))
            return
        item, db = self.item, self.db
        base = db.bases[item["base"]]
        holder = tk.Frame(parent, bg=colors.shell)
        holder.pack(fill="x")
        # The workbench shows its item large: the art pack holds item pictures up to 96 pixels.
        render_item_card(holder, self.card(), self.theme, px=px, font=lambda size, weight="normal": self.font(size, weight),
                         language=self.language, icon_size=96).pack(fill="x")
        row = tk.Frame(parent, bg=colors.shell)
        row.pack(fill="x", pady=(px(8), 0))
        tk.Label(row, text="iLvl", bg=colors.shell, fg=colors.muted, font=self.font(9)).pack(side="left")
        level = tk.StringVar(value=str(item["level"]))
        # Design C: − and + pills around the level; the number itself stays editable.
        Pill(row, "−", lambda: self.set_level(self.item["level"] - 1), looks=self.looks, ground=colors.shell, size=9,
             padx=2, pady=0).pack(side="left", padx=(px(6), px(2)))
        spin = ttk.Entry(row, width=3, textvariable=level, justify="center", style=self.looks.entry(colors.shell),
                         font=self.font(11, "bold"))
        spin.pack(side="left")
        Pill(row, "+", lambda: self.set_level(self.item["level"] + 1), looks=self.looks, ground=colors.shell, size=9,
             padx=2, pady=0).pack(side="left", padx=(px(2), px(12)))
        spin.bind("<Return>", lambda _e: self.set_level(level.get()))
        spin.bind("<FocusOut>", lambda _e: level.get() != str(self.item["level"]) and self.set_level(level.get()))
        info = engine.inspect(item, db)
        free = []
        for side, count in (("Prefix", info["freePrefixes"]), ("Suffix", info["freeSuffixes"])):
            # A normal item has no affix slot yet; by hand, adding a modifier raises the rarity when it can.
            if self.mode == "manual":
                full = not engine.manual_families(item, db, side.lower())
            else:
                full = count == 0 and item["rarity"] != "normal"
            if full:
                free.append(side + self.text("seite voll", " side full"))
        for text in free:
            self.chip(row, text, fill=colors.card, ink=colors.muted, ground=colors.shell).pack(side="left",
                                                                                              padx=(0, px(4)))
        self.draw_weights(parent, base)
        if self.unread:
            self.note(parent, self.text("Nicht übernommen", "Not taken over"),
                      "\n".join(self.unread) + "\n\n" + self.text(
                          "Diese Zeilen passen zu keinem Mod dieser Basis. Beim einfachen Strg+C zählt das Spiel gleiche "
                          "Werte zusammen; mit Strg+Alt+C kopiert erkennt die Werkbank jeden Mod einzeln.",
                          "These lines fit no modifier of this base. A plain Ctrl+C sums equal values; copied with "
                          "Ctrl+Alt+C, the workbench reads every modifier on its own."))
        if self.mode == "manual":
            self.draw_affix_rows(parent)
        if self.last_change:
            self.draw_delta(parent)

    def draw_weights(self, parent, base):
        """Where the chances come from. GGG publishes no modifier weights and the game files hold none; the workbench
        uses the community's estimates as PoE2DB shows them for 1.0 (tools/import_poe2db_weights.py). Modifiers
        without an estimate, mostly new in 1.0, roll with a placeholder and count in no chance.

        The estimates are under CC BY-NC-SA 3.0 (Fabi's decision, 18.12.2026: they stay, with this attribution
        wherever they show; DRITTANBIETER.md). The line names source and licence under every item whose pool holds
        them."""
        colors, px = self.palette, self.px
        profile = base.get("profile")
        state = self.db.weights.get(profile)
        if state != "unknown":
            tk.Label(parent, text=self.text(
                "Gewichte: PoE2DB (poe2db.tw), Schätzungen von Krakenbul (Prohibited Library), CC BY-NC-SA 3.0, "
                "von uns aufbereitet.",
                "Weights: PoE2DB (poe2db.tw), estimates by Krakenbul (Prohibited Library), CC BY-NC-SA 3.0, adapted "
                "by us."), bg=colors.shell, fg=colors.muted, font=self.font(8), anchor="w", justify="left",
                wraplength=px(420)).pack(fill="x", pady=(px(6), 0))
        if state not in ("partial", "unknown"):
            return
        missing = sum(1 for ident in self.db.profiles.get(profile, ())
                      if (family := self.db.family(ident)) and family["source"] == "Base"
                      and any(not tier.get("rollWeight") for tier in family["tiers"]))
        if state == "unknown":
            title = self.text("Für diese Basis gibt es noch keine Gewichte", "No weights for this base yet")
            text = self.text(
                "GGG veröffentlicht keine Mod-Gewichte, und in den Spieldateien stehen sie nicht. Die Werkbank nutzt "
                "Schätzungen der Community (PoE2DB), und für diese Basis gibt es noch keine. Craften geht trotzdem: "
                "Jeder Mod rollt hier gleich wahrscheinlich, deshalb zeigt die Werkbank keine Prozent-Chancen.",
                "GGG publishes no modifier weights, and the game files hold none. The workbench uses the community's "
                "estimates (PoE2DB), and there are none for this base yet. Crafting works all the same: every "
                "modifier rolls alike here, so the workbench shows no percent chances.")
        else:
            title = self.text(f"{missing} {'Mod' if missing == 1 else 'Mods'} ohne Gewicht",
                              f"{missing} modifier{'' if missing == 1 else 's'} without a weight")
            text = self.text(
                "Die Chancen beruhen auf Schätzungen der Community (PoE2DB, Prohibited Library), denn GGG "
                "veröffentlicht keine Gewichte. Für diese Mods, meist neu in 1.0, gibt es noch keine Schätzung: Sie "
                "rollen hier nur selten, und eine Chance, die von ihnen abhängt, zeigt die Werkbank nicht.",
                "The chances rest on community estimates (PoE2DB, Prohibited Library), as GGG publishes no weights. "
                "These modifiers, mostly new in 1.0, have no estimate yet: they rarely roll here, and the workbench "
                "shows no chance that depends on them.")
        self.note(parent, title, text)

    def note(self, parent, title, text):
        colors, px = self.palette, self.px
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(px(10), 0))
        tk.Label(card.body, text=title, bg=colors.card, fg=ACCENT, font=self.font(10, "bold"), anchor="w",
                 justify="left").pack(fill="x")
        if text:
            tk.Label(card.body, text=text, bg=colors.card, fg=colors.text, font=self.font(9), anchor="w", justify="left",
                     wraplength=px(420)).pack(fill="x", pady=(px(3), 0))
        return card

    def draw_delta(self, parent):
        before, after = self.last_change
        if not before or not after or before["base"] != after["base"]:
            return
        old = {(r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) for r in before["mods"]}
        new = {(r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) for r in after["mods"]}
        added = [r for r in after["mods"] if (r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) not in old]
        removed = [r for r in before["mods"] if (r["group"], r["tier"], tuple(r["rolls"]), r["kind"]) not in new]
        if not added and not removed:
            return
        colors, px = self.palette, self.px
        box = tk.Frame(parent, bg=colors.shell)
        box.pack(fill="x", pady=(px(8), 0))
        for rows, color, label in ((added, NEW, self.text("Neu", "New")), (removed, LOST, self.text("Entfernt", "Removed"))):
            for row in rows:
                text = (self.text("Unenthüllter Modifikator", "Unrevealed modifier") if row.get("pendingReveal")
                        else " / ".join(self.line(line) for line in engine.row_lines(row, self.db)))
                tk.Label(box, text=f"{label} · {text}", bg=colors.shell, fg=color, font=self.font(9), anchor="w",
                         justify="left", wraplength=px(420)).pack(fill="x")

    def draw_affix_rows(self, parent):
        colors, px = self.palette, self.px
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(px(10), 0))
        # The rarity by hand, to start from an item one already has (Fabi, 18.12.2026).
        rarity = tk.Frame(card.body, bg=colors.card)
        rarity.pack(fill="x", pady=(0, px(8)))
        tk.Label(rarity, text=self.text("Seltenheit", "Rarity"), bg=colors.card, fg=colors.text,
                 font=self.font(10, "bold")).pack(side="left")
        magic_only = self.db.bases[self.item["base"]].get("rarity") == "magic"
        self.rarity_pills = {}
        for key, de, en in (("rare", "Selten", "Rare"), ("magic", "Magisch", "Magic"), ("normal", "Normal", "Normal")):
            pill = Pill(rarity, self.text(de, en), lambda key=key: self.set_rarity(key), looks=self.looks, size=9,
                        ground=colors.card, padx=6, pady=2, tone="selected" if self.item["rarity"] == key else "plain")
            pill.pack(side="right", padx=(px(4), 0))
            if key == "rare" and magic_only:
                pill.button.state(["disabled"])
            self.rarity_pills[key] = pill
        head = tk.Frame(card.body, bg=colors.card)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Affixe", "Affixes"), bg=colors.card, fg=colors.text,
                 font=self.font(10, "bold")).pack(side="left")
        for side, de, en in (("suffix", "+ Suffix", "+ Suffix"), ("prefix", "+ Präfix", "+ Prefix")):
            Pill(head, self.text(de, en), lambda side=side: self.pick_affix(side), looks=self.looks, size=9,
                 ground=colors.card, padx=6, pady=2).pack(side="right", padx=(px(4), 0))
        for row in engine.rows(self.item, self.db):
            line = tk.Frame(card.body, bg=colors.card)
            line.pack(fill="x", pady=(px(3), 0))
            side = "P" if row["side"] == "prefix" else "S"
            text = (self.text("Unenthüllter Modifikator", "Unrevealed modifier") if row.get("pendingReveal")
                    else " / ".join(self.line(t) for t in engine.row_lines(row, self.db)))
            tier = f"T{row['t']} · " if row.get("t") else ""
            tk.Label(line, text=f"{side} · {tier}{text}", bg=colors.card, fg=colors.text, font=self.font(9), anchor="w",
                     justify="left", wraplength=px(360)).pack(side="left", fill="x", expand=True)
            if row["editable"]:
                tk.Button(line, text="×", relief="flat", bd=0, bg=colors.card, fg=colors.muted, cursor="hand2",
                          activebackground=colors.card, activeforeground=LOST, font=self.font(10, "bold"),
                          command=lambda index=row["index"]: self.remove_affix(index)).pack(side="right")

    def remove_affix(self, index):
        try:
            self.change(engine.manual_remove(self.item, self.db, index))
        except engine.CraftError as error:
            self.notify(self.error_text(str(error)))

    def pick_affix(self, side):
        # A normal item offers both sides too: adding the modifier raises the rarity it needs.
        families = engine.manual_families(self.item, self.db, side)
        if not families:
            self.notify(self.error_text("capacity"))
            return
        choices = []
        for entry in families:
            for tier in entry["tiers"]:
                label = f"T{tier['t']} · iLvl {tier['ilvl']} · " + " / ".join(self.template(l) for l in tier["lines"])
                choices.append((label, entry["id"], tier))

        def add(choice):
            _, group, tier = choice
            try:
                self.change(engine.manual_add(self.item, self.db, group, tier["id"], tier["t"]))
            except engine.CraftError as error:
                self.notify(self.error_text(str(error)))

        title = self.text("Präfix hinzufügen", "Add prefix") if side == "prefix" else self.text("Suffix hinzufügen",
                                                                                                 "Add suffix")
        Picker(self, title, choices, add)

    # ------------------------------------------------------------------ crafting helper

    def section(self, parent, title):
        colors, px = self.palette, self.px
        tk.Label(parent, text=title, bg=colors.shell, fg=colors.text, font=self.font(11, "bold"),
                 anchor="w").pack(fill="x", pady=(px(10), px(4)))

    def draw_helper(self, parent):
        colors, px = self.palette, self.px
        item, db = self.item, self.db
        wishes = self.wishes.setdefault(self.key(), [])
        plan = self.plan()
        head = tk.Frame(parent, bg=colors.shell)
        head.pack(fill="x")
        tk.Label(head, text=self.text("Item craften", "Craft item"), bg=colors.shell, fg=ACCENT,
                 font=(self.looks.heading_family, 14, "bold")).pack(side="left")
        open_wishes = [wish for wish in wishes if not engine.wish_reached(item, db, wish)]
        if wishes and not open_wishes:
            tk.Label(head, text=self.text("Crafting-Ziel erreicht", "Crafting target reached"), bg=colors.shell, fg=GOOD,
                     font=self.font(10, "bold")).pack(side="left", padx=(px(10), 0))
        self.section(parent, self.text("Wunschaffixe", "Desired affixes"))
        for index, wish in enumerate(wishes):
            reached = engine.wish_reached(item, db, wish)
            row = tk.Frame(parent, bg=colors.shell)
            row.pack(fill="x", pady=(0, px(2)))
            tk.Label(row, text="✓" if reached else "○", bg=colors.shell, fg=GOOD if reached else colors.muted,
                     font=self.font(10, "bold"), width=2).pack(side="left")
            side = "P" if db.family(wish["id"])["side"] == "prefix" else "S"
            tk.Label(row, text=f"{side} · {self.wish_text(wish)}", bg=colors.shell, fg=colors.text, font=self.font(9),
                     anchor="w", justify="left", wraplength=px(400)).pack(side="left", fill="x", expand=True)
            tk.Button(row, text="×", relief="flat", bd=0, bg=colors.shell, fg=colors.muted, cursor="hand2",
                      activebackground=colors.shell, activeforeground=LOST, font=self.font(10, "bold"),
                      command=lambda index=index: self.drop_wish(index)).pack(side="right")
        # Design C: without a wish yet, choosing one is the gold next step.
        Pill(parent, self.text("Wunschaffix wählen", "Choose a desired affix"), self.pick_wish, looks=self.looks,
             tone="manage" if wishes else "primary", ground=colors.shell).pack(anchor="w", pady=(px(4), 0))
        self.draw_plan(parent, plan, wishes)
        if not wishes:
            self.note(parent, self.text("Wähle zuerst ein Wunschaffix.", "Choose a desired affix first."), "")
            return
        wish = engine.pick_wish(item, db, wishes, plan)
        if wish is None:
            return
        keep = [index for index, row in enumerate(item["mods"])
                if any(engine.matches_target(row, w["id"], db) and engine.wish_reached({**item, "mods": [row]}, db, w)
                       for w in wishes)]
        routes = engine.recommend(item, db, wish, plan, self.language, keep=keep)
        self.section(parent, self.text("Empfohlener Schritt", "Recommended step") + " · " + self.wish_text(wish))
        if not routes:
            self.note(parent, self.text("Kein passender Craft mit den freigegebenen Materialien.",
                                        "No matching craft with the allowed materials."),
                      self.text("Prüfe die Crafting-Optionen oder die Basis.", "Check the crafting options or the base."))
            return
        for index, route in enumerate(routes):
            self.draw_route(parent, route, primary=index == 0, keep=keep)

    def draw_route(self, parent, route, *, primary, keep):
        colors, px = self.palette, self.px
        action, info = route["action"], route["info"]
        edge = GOOD if route["status"] in ("guaranteed", "reveal") else None
        card = RoundCard(parent, self.looks, fill=colors.card, edge=edge, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(0, px(6)))
        names = " + ".join(self.material_name(name) for name in route["names"]) or action.name
        title = tk.Frame(card.body, bg=colors.card)
        title.pack(fill="x")
        tk.Label(title, text=names, bg=colors.card, fg=colors.text, font=self.font(10, "bold"), anchor="w",
                 justify="left", wraplength=px(330)).pack(side="left", fill="x", expand=True)
        Pill(title, self.text("Anwenden", "Apply"), lambda: self.run(action), looks=self.looks,
             tone="primary" if primary else "plain", ground=colors.card, size=9, padx=8, pady=2).pack(side="right")
        facts = [self.text(*STATUS_LABELS.get(route["status"], ("", "")))]
        if info["chance"] is not None:
            facts.append(self.text("Modellchance ", "Model chance ") + f"{info['chance']:.1f} %".replace(".", ","
                                                                                                    if self.language == "de"
                                                                                                    else "."))
        elif route["status"] == "random":
            facts.append(self.text("Zielchance offen", "Target chance open"))
        if info["sides"]:
            facts.append(" / ".join("Prefix" if side == "prefix" else "Suffix" for side in info["sides"]))
        tk.Label(card.body, text=" · ".join(filter(None, facts)), bg=colors.card, fg=ACCENT, font=self.font(9),
                 anchor="w").pack(fill="x", pady=(px(2), 0))
        threatened = [index for index in info["threatened"] if index in keep]
        risk = ""
        if threatened:
            risk = self.text("Gefährdet ein erreichtes Wunschaffix.", "Threatens a reached desired affix.")
        elif route["risk"]:
            risk = self.text("Möglicher Verlust eines vorhandenen Mods.", "May lose an existing modifier.")
        if risk:
            tk.Label(card.body, text=risk, bg=colors.card, fg=LOST, font=self.font(9), anchor="w").pack(fill="x")
        if action.detail:
            tk.Label(card.body, text=action.detail, bg=colors.card, fg=colors.muted, font=self.font(9), anchor="w",
                     justify="left", wraplength=px(420)).pack(fill="x", pady=(px(2), 0))

    def draw_plan(self, parent, plan, wishes):
        colors, px = self.palette, self.px
        toggle = Pill(parent, self.text("Crafting-Vorschläge anpassen", "Adjust crafting suggestions")
                      + (" ▴" if self.options_open else " ▾"), self.toggle_options, looks=self.looks, ground=colors.shell)
        toggle.pack(anchor="w", pady=(px(10), 0))
        if not self.options_open:
            return
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=12, pady=9)
        card.pack(fill="x", pady=(px(6), 0))
        tk.Label(card.body, text=self.text("Was soll der Helfer priorisieren?", "What should the helper prioritise?"),
                 bg=colors.card, fg=colors.text, font=self.font(9, "bold"), anchor="w").pack(fill="x")
        row = tk.Frame(card.body, bg=colors.card)
        row.pack(fill="x", pady=(px(3), px(6)))
        for key, de, en, hybrid in STRATEGIES:
            Pill(row, self.text(de, en, hybrid), lambda key=key: self.set_plan(plan, strategy=key), looks=self.looks,
                 tone="selected" if plan.strategy == key else "plain", ground=colors.card, size=9, padx=6,
                 pady=2).pack(side="left", padx=(0, px(3)))
        if len(wishes) > 1 and plan.strategy == "target":
            tk.Label(card.body, text=self.text("Vorrangiges Wunschaffix", "Priority affix"), bg=colors.card,
                     fg=colors.text, font=self.font(9, "bold"), anchor="w").pack(fill="x")
            for wish in wishes:
                Pill(card.body, self.wish_text(wish), lambda ident=wish["id"]: self.set_plan(plan, target=ident),
                     looks=self.looks, tone="selected" if plan.target == wish["id"] else "plain", ground=colors.card,
                     size=9, padx=6, pady=2).pack(anchor="w", pady=(0, px(2)))
        tk.Label(card.body, text=self.text("Welche Materialien darf der Helfer vorschlagen?",
                                           "Which materials may the helper suggest?"), bg=colors.card, fg=colors.text,
                 font=self.font(9, "bold"), anchor="w").pack(fill="x", pady=(px(4), 0))
        grid = tk.Frame(card.body, bg=colors.card)
        grid.pack(fill="x", pady=(px(3), 0))
        for index, key in enumerate(engine.CATEGORIES):
            Pill(grid, self.label(CATEGORY_LABELS[key]), lambda key=key: self.flip(plan, key), looks=self.looks,
                 tone="selected" if key in plan.enabled else "plain", ground=colors.card, size=9, padx=6,
                 pady=2).grid(row=index // 3, column=index % 3, sticky="ew", padx=(0, px(3)), pady=(0, px(3)))
        for column in range(3):
            grid.columnconfigure(column, weight=1)

    def toggle_options(self):
        self.options_open = not self.options_open
        self.refresh()

    def set_plan(self, plan, **changes):
        for key, value in changes.items():
            setattr(plan, key, value)
        self.refresh()

    def flip(self, plan, key):
        plan.enabled = [k for k in plan.enabled if k != key] if key in plan.enabled else [*plan.enabled, key]
        self.refresh()

    def drop_wish(self, index):
        wishes = self.wishes.get(self.key(), [])
        if 0 <= index < len(wishes):
            del wishes[index]
            self.refresh()

    def pick_wish(self):
        choices = []
        for ident, family in engine.wish_families(self.item, self.db):
            side = "P" if family["side"] == "prefix" else "S"
            source = "" if family["source"] == "Base" else f" · {family['source']}"
            choices.append((f"{side} · {self.template(engine.wish_label(family))}{source}", ident, None))
            for tier in family["tiers"]:
                if tier["ilvl"] <= self.item["level"] and (tier.get("weight") or 0) > 0 or family["source"] != "Base":
                    text = " / ".join(self.template(line) for line in tier["lines"])
                    choices.append((f"{side} · T{tier['t']} {self.text('oder besser', 'or better')} · {text}", ident, tier))

        def add(choice):
            _, ident, tier = choice
            wish = {"id": ident}
            if tier:
                wish.update(rank=tier["t"], minimum=True)
            wishes = self.wishes.setdefault(self.key(), [])
            if any(other["id"] == ident for other in wishes):
                self.notify(self.text("Dieses Wunschaffix steht schon auf der Liste.", "This affix is already listed."))
                return
            wishes.append(wish)
            self.refresh()

        Picker(self, self.text("Wunschaffix wählen", "Choose a desired affix"), choices, add)

    # ------------------------------------------------------------------ manual crafting

    def draw_manual(self, parent):
        colors, px = self.palette, self.px
        tk.Label(parent, text=self.text("Manuell craften", "Manual crafting"), bg=colors.shell, fg=ACCENT,
                 font=(self.looks.heading_family, 14, "bold"), anchor="w").pack(fill="x")
        actions = engine.choices(self.item, self.db, self.language)
        if not actions:
            self.note(parent, self.text("Dieser Craft ist im aktuellen Itemzustand nicht möglich.",
                                        "This craft is not possible in the current item state."), "")
            return
        order = ("Abyss", "Currency", "Essences", "Ritual", "Expedition")
        groups = {}
        for action in actions:
            groups.setdefault(action.category, []).append(action)
        for category in sorted(groups, key=lambda key: order.index(key) if key in order else len(order)):
            self.section(parent, self.label(CATEGORY_LABELS.get(category, (category, category))))
            for action in groups[category]:
                self.draw_material(parent, action)

    def draw_material(self, parent, action):
        colors, px = self.palette, self.px
        card = RoundCard(parent, self.looks, fill=colors.card, ground=colors.shell, padx=10, pady=6)
        card.pack(fill="x", pady=(0, px(4)))
        top = tk.Frame(card.body, bg=colors.card)
        top.pack(fill="x")
        name = action.name if action.step == "reveal" else self.material_name(action.name)
        if action.step == "reveal":
            name = " / ".join(self.line(line) for line in name.split(" / "))
        tk.Label(top, text=name, bg=colors.card, fg=colors.disabled if action.disabled else colors.text,
                 font=self.font(9, "bold"), anchor="w", justify="left", wraplength=px(330)).pack(side="left", fill="x",
                                                                                                 expand=True)
        pill = Pill(top, self.text("Anwenden", "Apply"), lambda: self.run(action), looks=self.looks, ground=colors.card,
                    size=9, padx=6, pady=1)
        pill.pack(side="right")
        if action.disabled:
            pill.button.state(["disabled"])
        if action.detail:
            tk.Label(card.body, text=self.detail(action.detail), bg=colors.card, fg=colors.muted, font=self.font(8),
                     anchor="w", justify="left", wraplength=px(420)).pack(fill="x")

    def detail(self, text):
        return re.sub(r"[+]?\(?[\d.]+(?:—|–|-)[\d.]+\)?[^·/]*", lambda m: self.template(m.group(0)), text) \
            if self.language == "de" else text


class Picker:
    """A searchable list in the window's look; choosing an entry calls back and closes."""

    def __init__(self, owner, title, choices, callback):
        self.owner, self.choices, self.callback = owner, choices, callback
        colors, px = owner.palette, owner.px
        top = self.top = tk.Toplevel(owner.window)
        top.title(title)
        top.transient(owner.window)
        top.configure(bg=colors.shell)
        top.geometry(f"{px(620)}x{px(520)}+{owner.window.winfo_rootx() + px(80)}+{owner.window.winfo_rooty() + px(60)}")
        frame = tk.Frame(top, bg=colors.shell, padx=px(12), pady=px(12))
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=title, bg=colors.shell, fg=ACCENT, font=owner.font(12, "bold"), anchor="w").pack(fill="x")
        self.query = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.query, style=owner.looks.entry(colors.shell), font=owner.font(10))
        entry.pack(fill="x", pady=(px(6), px(6)))
        watch(entry, self.query, lambda *_: self.fill())
        holder = tk.Frame(frame, bg=colors.shell)
        holder.pack(fill="both", expand=True)
        self.box = tk.Listbox(holder, bg=colors.field, fg=colors.text, selectbackground=mix_color(colors.field, ACCENT, .35),
                              selectforeground=colors.text, highlightthickness=0, bd=0, relief="flat", activestyle="none",
                              font=owner.font(9))
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.box.yview)
        self.box.configure(yscrollcommand=scroll.set)
        self.box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.box.bind("<Double-Button-1>", self.choose)
        self.box.bind("<Return>", self.choose)
        entry.bind("<Return>", self.choose)
        entry.bind("<Down>", lambda _e: (self.box.focus_set(), self.box.selection_set(0)))
        top.bind("<Escape>", lambda _e: top.destroy())
        buttons = tk.Frame(frame, bg=colors.shell)
        buttons.pack(fill="x", pady=(px(8), 0))
        Pill(buttons, owner.text("Übernehmen", "Add"), self.choose, looks=owner.looks, tone="primary",
             ground=colors.shell).pack(side="right")
        Pill(buttons, owner.text("Abbrechen", "Cancel"), top.destroy, looks=owner.looks,
             ground=colors.shell).pack(side="right", padx=(0, px(6)))
        self.visible = []
        self.fill()
        owner.looks.dress(top, caption=colors.bar)
        entry.focus_set()

    def fill(self):
        query = self.query.get().strip().casefold()
        words = query.split()
        self.visible = [choice for choice in self.choices if all(word in choice[0].casefold() for word in words)]
        self.box.delete(0, "end")
        for choice in self.visible[:1500]:
            self.box.insert("end", choice[0])
        if self.visible:
            self.box.selection_set(0)

    def choose(self, _event=None):
        selection = self.box.curselection()
        if not selection:
            return
        choice = self.visible[selection[0]]
        self.top.destroy()
        self.callback(choice)
