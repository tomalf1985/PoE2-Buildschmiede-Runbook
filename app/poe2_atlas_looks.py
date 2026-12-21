"""Design C of the Atlas tree for the HUD page and the Atlas planner: round league tabs, goal icons, progress rings,
the mastery window and link chips, drawn on canvases with smooth edges.

The round shapes are RGBA pictures made here; Tk 8.6 blends their alpha into whatever lies below. Rounded boxes are
four such corners and plain rectangles, so they stay cheap at any size. The art comes from the Runbook's packs
(poe2_build_art). Every widget draws itself again at its width and sets its own height.

Edges (Fabi, 18.12.2026: "die Linien müssen schärfer werden, mehr 4K"): on the Windows HUD poe2_round_art draws every
edge without half tones, because a half tone over the colour key stays on screen as a dark fringe. The Painter keeps
the half tones wherever a shape lies on a colour of its own (a card, a bar, a disc), and a shape that lies on the
colour key itself gets a dark halo one pixel wider below it: its smooth edge blends into the halo, and only the halo's
hard edge meets the key.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from contextlib import contextmanager

from poe2_atlas_tree import GOAL_BY_KEY
from poe2_build_art import build_icon
from poe2_overlay_theme_art import mix_color
from poe2_round_art import corner, disc, hard_edges, ring, set_hard_edges

# Colours of Fabi's choice (18.12.2026, Doku/Entwurf-Farben: direction B with the website's blue): grey is the
# ground, dark blue only for what is chosen, muted sand only for the main button, icons and headings light. Gold is
# never a surface, an edge or a ring.
SAND, SAND_TEXT = "#b9a482", "#1d1607"  # the main button only
SELECT, SELECT_LINE = "#213245", "#354a60"  # a chosen tab, tile or pick
ICON_LIGHT, TEXT_LIGHT = "#d6d9de", "#f0ede7"
GOLD_TEXT = SAND_TEXT  # dark glyphs on a light badge
# The art and colour of each sub-tree: the league colours of the Lexicon, light grey for the Atlas tree.
# The Atlas tree as the game's own Atlas button (AtlasButtonMain from the client, as the reader's "Atlas Tree" tab).
TREE_ART = {"atlas": "topics/atlas-tree-button.png", "breach": "topics/breach.webp", "delirium": "atlas/delirium.webp",
            "ritual": "topics/ritual.webp", "expedition": "atlas/expedition.webp", "abyss": "atlas/abyss.webp",
            "temple": "atlas/atziris-temple.webp"}
TREE_COLORS = {"atlas": ICON_LIGHT, "breach": "#e1a0e4", "delirium": "#b9aff6", "ritual": "#f09baa",
               "expedition": "#edc482", "abyss": "#b8d77d", "temple": "#f6a08a"}
ATLAS_GOAL_COLORS = {"currency": "#edc482", "runes": "#8bd4dd", "bases": "#efb287", "levelling": "#abd889",
                     "waystones": "#ebecef", "tablets": "#c5b49b", "essences": "#83caee"}
EXPLORE_COLOR = "#c9c3b6"
# Mechanics of a farm setup beside the trees, for the planner (layout B) and the HUD's Farm tab (card C), Fabi's choice
# of 20.12.2026: a chip in the mechanic's colour. Irradiated amber is a proposal still to check in game; the masters
# keep the colours of their quests (poe2_endgame_atlas_ui.MASTER_QUEST_ICONS).
MECHANIC_COLORS = {**TREE_COLORS, "irradiated": "#eab04f", "doryani": "#e5877f", "hilda": "#8bb8ef",
                   "jado": "#e5c779",
                   # Rogue Exiles warm, the city maps a cool stone grey (planner layout B, 20.12.2026).
                   "exile": "#e39b7b", "city": "#aebfd2"}
STATUS_COLORS = {"ok": "#8fc27a", "change": "#e3a84c", "open": "#e27a69", "free": "#6d6a63"}
DISC = "#1b1d21"
COLOR_KEY = "#010101"  # TRANSPARENT of the HUD, the Windows colour key
HALO = "#0e0f11"  # below a shape that lies on the colour key
# Verdict levels of a rating: weak, fair, good, specialised.
LEVEL_COLORS = ("#e27a69", "#d9a441", "#8fb8de", "#8fc27a")


def mechanic_chip(key, surface):
    """(fill, text colour) of a mechanic's chip: 17 % of its colour on the card's surface, the text in the colour."""
    color = MECHANIC_COLORS.get(key, EXPLORE_COLOR)
    return mix_color(surface, color, .17), color


def goal_color(key):
    goal = GOAL_BY_KEY.get(key)
    if goal is None:
        return EXPLORE_COLOR
    return ATLAS_GOAL_COLORS.get(key) or TREE_COLORS.get(goal.tree, EXPLORE_COLOR)


# Text -----------------------------------------------------------------------------------------------------------
def _font_object(widget, font):
    """A font tuple as a Font to measure with, kept per Tk root (each test and window has its own)."""
    if hasattr(font, "measure"):
        return font
    root = widget._root()
    fonts = root.__dict__.setdefault("_atlas_fonts", {})
    key = str(font)
    if key not in fonts:
        fonts[key] = tkfont.Font(root=root, font=font)
    return fonts[key]


_MEASURE_LIMIT = 8000  # widths kept per Tk root, at most about 2 MB; then the cache starts over


def _measures(widget, font):
    """Widths and line heights measured with a font tuple, kept per Tk root like the fonts: under X11 each Tk measure
    takes about 1 ms, and a strategy in the Atlas planner measured over 200 texts (night run 21.12.2026). A Font
    object can change its size, so only described fonts are kept."""
    if hasattr(font, "measure"):
        return None
    cache = widget._root().__dict__.setdefault("_atlas_measures", {})
    if len(cache) > _MEASURE_LIMIT:
        cache.clear()
    return cache


def measure(widget, font, text):
    cache = _measures(widget, font)
    if cache is None or not isinstance(text, str):
        return _font_object(widget, font).measure(text)
    key = (str(font), text)
    width = cache.get(key)
    if width is None:
        width = cache[key] = _font_object(widget, font).measure(text)
    return width


def linespace(widget, font):
    cache = _measures(widget, font)
    if cache is None:
        return _font_object(widget, font).metrics("linespace")
    key = (str(font), None)
    height = cache.get(key)
    if height is None:
        height = cache[key] = _font_object(widget, font).metrics("linespace")
    return height


def wrap_lines(widget, font, text, width):
    """The text in lines no wider than width, broken at spaces and after hyphens (Tk breaks only at spaces); a
    single word wider than width stays whole."""
    words = []
    for word in text.split():
        parts = word.split("-")
        words.extend(part + "-" for part in parts[:-1])
        words.append(parts[-1])
    lines, line = [], ""
    for word in words:
        joined = f"{line}{'' if not line or line.endswith('-') else ' '}{word}"
        if line and measure(widget, font, joined) > width:
            lines.append(line)
            line = word
        else:
            line = joined
    if line:
        lines.append(line)
    return lines


def fit(widget, font, text, width):
    """The text cut with … to fit a width."""
    if measure(widget, font, text) <= width:
        return text
    while text and measure(widget, font, text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


# Drawing --------------------------------------------------------------------------------------------------------
def _is_key(color):
    return isinstance(color, str) and color.lower() == COLOR_KEY


def _hard(paint, *args, **values):
    """A picture with hard edges inside smooth_edges: the halo, whose edge meets the colour key."""
    hard = hard_edges()
    set_hard_edges(True)
    try:
        return paint(*args, **values)
    finally:
        set_hard_edges(hard)


@contextmanager
def smooth_edges():
    """Pictures made inside keep their half tones, also on the Windows HUD (see the module text)."""
    hard = hard_edges()
    if hard:
        set_hard_edges(False)
    try:
        yield
    finally:
        if hard:
            set_hard_edges(True)


class Painter:
    """Draws the shapes on one canvas and keeps their pictures alive.

    over names the colour a shape lies on; without it the shape lies on the canvas's ground. On the colour key a
    shape gets the halo of the module text, on any other colour it keeps its smooth edge.
    """

    def __init__(self, canvas):
        self.canvas = canvas
        self.keep = []

    def reset(self):
        self.canvas.delete("all")
        self.keep.clear()

    def keyed(self, over=None):
        """True when a shape's edge would meet the colour key of the Windows HUD."""
        over = self.canvas.ground if over is None else over
        return hard_edges() and _is_key(over)

    @contextmanager
    def _edges(self, over, *colors):
        """Smooth edges for a shape, with the halo below it where it lies on the colour key. A shape that is itself
        painted in the key colour (a body seen through, a cut-out ring) keeps the hard edges: a half tone of the key
        would stay on screen as a dark fringe, the halo would fill what should be seen through."""
        if hard_edges() and any(_is_key(color) for color in colors):
            yield False
            return
        halo = self.keyed(over)
        with smooth_edges():
            yield halo

    def image(self, photo, x, y, anchor="center", tags=()):
        if photo is None:
            return None
        self.keep.append(photo)
        return self.canvas.create_image(round(x), round(y), image=photo, anchor=anchor, tags=tags)

    def disc(self, x, y, size, fill, edge=None, width=1, *, over=None, tags=()):
        """A disc centred at x, y, smooth at its edge."""
        size = round(size)
        with self._edges(over, fill, edge) as halo:
            if halo:
                self.image(_hard(disc, self.canvas, size + 2, HALO), x, y, tags=tags)
            return self.image(disc(self.canvas, size, fill, edge, width), x, y, tags=tags)

    def ring(self, x, y, size, stroke, parts, *, track=None, gap=0.0, over=None, tags=()):
        """A ring of parts (start, end, colour) centred at x, y, smooth at its edges."""
        size = round(size)
        with self._edges(over, track, *(color for *_, color in parts)) as halo:
            if halo:
                self.image(_hard(ring, self.canvas, size + 2, stroke + 2, (), track=HALO), x, y, tags=tags)
            return self.image(ring(self.canvas, size, stroke, parts, track=track, gap=gap), x, y, tags=tags)

    def box(self, x0, y0, x1, y1, radius, fill, edge=None, width=1, *, over=None, tags=()):
        """A rounded box from pixel x0, y0 up to x1, y1."""
        x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
        with self._edges(over, fill, edge) as halo:
            if halo:
                # The halo one pixel wider at every side; its own corners stay hard on the key.
                _hard(self._box, x0 - 1, y0 - 1, x1 + 1, y1 + 1, radius + 1, HALO, None, 1, tags)
            self._box(x0, y0, x1, y1, radius, fill, edge, width, tags)

    def _box(self, x0, y0, x1, y1, radius, fill, edge, width, tags):
        canvas = self.canvas
        radius = max(1, min(round(radius), (x1 - x0) // 2, (y1 - y0) // 2))
        for which, x, y in (("nw", x0, y0), ("ne", x1, y0), ("sw", x0, y1), ("se", x1, y1)):
            self.image(corner(canvas, radius, fill, edge, width, which), x, y, which, tags)
        canvas.create_rectangle(x0 + radius, y0, x1 - radius, y1, fill=fill, width=0, tags=tags)
        canvas.create_rectangle(x0, y0 + radius, x0 + radius, y1 - radius, fill=fill, width=0, tags=tags)
        canvas.create_rectangle(x1 - radius, y0 + radius, x1, y1 - radius, fill=fill, width=0, tags=tags)
        if edge:
            for strip in ((x0 + radius, y0, x1 - radius, y0 + width), (x0 + radius, y1 - width, x1 - radius, y1),
                          (x0, y0 + radius, x0 + width, y1 - radius), (x1 - width, y0 + radius, x1, y1 - radius)):
                canvas.create_rectangle(*strip, fill=edge, width=0, tags=tags)

    def icon(self, ref, x, y, size, *, ground=DISC, edge=None, width=1, shade=1.0, over=None, tags=()):
        """Art in a dark disc, centred at x, y."""
        size = round(size)
        self.disc(x, y, size, ground, edge, width, over=over, tags=tags)
        inner = size - 2 * max(width, 1) - max(2, size // 9)
        self.image(build_icon(self.canvas, ref, inner, shade=shade, circle=True) if ref else None, x, y, tags=tags)

    def badge(self, x, y, size, fill, glyph, font, color=GOLD_TEXT, ground=None, *, over=None, tags=()):
        """A small disc with a glyph, such as the ✓ of the chosen goal; ground draws a ring of the surface around."""
        if ground:
            self.disc(x, y, size, fill, ground, max(1, round(size / 9)), over=over, tags=tags)
        else:
            self.disc(x, y, size, fill, over=over, tags=tags)
        self.canvas.create_text(round(x), round(y), text=glyph, fill=color, font=font, tags=tags)


class LookCanvas(tk.Canvas):
    """A canvas that draws itself at its width and keeps its height to what it drew."""

    def __init__(self, parent, *, ground, px, font, height=1):
        # width=1: Tk asks 10 cm for a canvas, at 150 % more than a narrow HUD has; the row then ran past the
        # reader's right edge and was cut (Fabi, 18.12.). The rows stretch to their place, pills set their own width.
        super().__init__(parent, bg=ground, width=1, height=height, highlightthickness=0, bd=0)
        self.ground, self.px, self.font = ground, px, font
        self.paint = Painter(self)
        self.drawn_width = None
        self.commands = {}  # tag -> what a click on it does
        self.pressed = None
        self.bind("<Configure>", self._configured)
        self.bind("<ButtonPress-1>", self._press_at)
        self.bind("<ButtonRelease-1>", self._release_at)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _event: self.configure(cursor=""))
        # The HUD in click-through mode takes input only on these boxes and hands the click on (as for inline links).
        self.inline_links = True

    def _configured(self, event):
        if event.width != self.drawn_width:
            self.draw()

    def draw(self):
        width = self.winfo_width()
        if width <= 1:
            return
        self.drawn_width = width
        self.paint.reset()
        self.commands.clear()
        height = self.render(width)
        if height and int(self["height"]) != round(height):
            self.configure(height=round(height))

    def render(self, width):  # pragma: no cover - every widget has its own
        return 0

    def click(self, tag, command):
        self.commands[tag] = command

    def press(self, tag):
        """What a click on the tag does, also without a pointer."""
        self.commands[tag]()

    @property
    def link_boxes(self):
        boxes = []
        for tag in self.commands:
            box = self.bbox(tag)
            if box:
                boxes.append((*box, tag))
        return boxes

    def tag_at(self, x, y):
        for item in reversed(self.find_overlapping(x, y, x + 1, y + 1)):
            for tag in self.gettags(item):
                if tag in self.commands:
                    return tag
        return None

    def _motion(self, event):
        cursor = "hand2" if self.tag_at(event.x, event.y) else ""
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

    def _press_at(self, event):
        self.pressed = self.tag_at(event.x, event.y)
        if self.pressed:
            self.hold(self.pressed)

    def _release_at(self, event):
        pressed, self.pressed = self.pressed, None
        if self.let_go():
            return
        tag = self.tag_at(event.x, event.y)
        # A click handed on by the HUD comes without its press.
        if tag and pressed in (None, tag):
            self.commands[tag]()

    def hold(self, tag):
        """A press on a tag; widgets that repeat while held start here."""

    def let_go(self):
        """True when the release ended a hold that has already acted."""
        return False


class LeagueBar(LookCanvas):
    """The sub-trees as round tabs in one bar: the shown one with its name and points, the others with their ring of
    spent points (and their names where the bar has room)."""

    def __init__(self, parent, *, ground, surface, line, text, muted, px, font, on_pick, names=False, icon=28):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(icon + 20))
        self.surface, self.line, self.text_color, self.muted = surface, line, text, muted
        self.on_pick, self.names = on_pick, names
        self.icon = icon  # the tabs' icons; the HUD's quick view takes bigger ones (Fabi, 18.12.2026)
        self.trees = ()
        self.active = None
        self.spent, self.sizes, self.labels = {}, {}, {}
        self.boxes = {}

    def show(self, trees, active, spent, sizes, labels):
        self.trees, self.active = tuple(trees), active
        self.spent, self.sizes, self.labels = dict(spent), dict(sizes), dict(labels)
        self.draw()

    def _tabs(self, names, icon=None):
        px, icon = self.px, icon or self.px(self.icon)
        bold, small = self.font(10, "bold"), self.font(9)
        tabs = []
        for key in self.trees:
            on = key == self.active
            name = self.labels.get(key, key) if on or names else ""
            spent = self.spent.get(key, 0)
            count = f"{spent}/{self.sizes.get(key, 0)}" if on else (str(spent) if spent and names else "")
            # Tight around the ring (Fabi, 18.12.2026: the icons a bit bigger in the same width).
            width = icon + px(5)
            if name:
                width += px(6) + measure(self, bold if on else small, name)
            if count:
                width += px(5) + measure(self, small, count)
            if name or count:
                width += px(6)
            tabs.append((key, on, name, count, width))
        return tabs

    def render(self, width):
        px, paint = self.px, self.paint
        icon, pad, gap = px(self.icon), px(4), px(2)
        tabs = self._tabs(self.names)
        if self.names and sum(tab[4] for tab in tabs) + gap * len(tabs) + 2 * pad > width:
            tabs = self._tabs(False)
        total = sum(tab[4] for tab in tabs) + gap * (len(tabs) - 1) + 2 * pad
        if total > width:
            # Smaller icons before anything is cut.
            icon = max(px(18), icon - -(-(total - width) // max(1, len(tabs))))
            tabs = self._tabs(False, icon)
            total = sum(tab[4] for tab in tabs) + gap * (len(tabs) - 1) + 2 * pad
        # As tall as the icons drawn: a narrow reader's smaller icons leave no empty band.
        height = icon + px(20)
        left = max(0, (width - total) // 2)
        paint.box(left, px(2), left + min(total, width), height - px(2), (height - px(4)) // 2, self.surface,
                  self.line)
        x = left + pad
        self.boxes.clear()
        for key, on, name, count, tab_width in tabs:
            color = TREE_COLORS.get(key, ICON_LIGHT)
            tag = f"tab:{key}"
            top, bottom = px(6), height - px(6)
            if on:
                # The shown sub-tree is chosen: the website's blue; its own colour stays in the ring.
                paint.box(x, top, x + tab_width, bottom, (bottom - top) // 2, SELECT, SELECT_LINE,
                          over=self.surface, tags=(tag,))
            else:
                # The click area in the bar's colour, as round as the bar: a square one stuck out past its round
                # ends behind the first and the last tab (Fabi, 18.12.2026).
                paint.box(x, top, x + tab_width, bottom, (bottom - top) // 2, self.surface, over=self.surface,
                          tags=(tag,))
            centre_x, centre_y = x + px(2.5) + icon / 2, height / 2
            size = self.sizes.get(key) or 1
            share = min(1.0, self.spent.get(key, 0) / size)
            paint.icon(TREE_ART.get(key), centre_x, centre_y, icon - px(2), shade=1.0 if on else .8,
                       over=self.surface, tags=(tag,))
            paint.ring(centre_x, centre_y, icon + px(2), px(2), ((0, share, color),) if share else (),
                       track=mix_color(self.surface, color, .28), over=self.surface, tags=(tag,))
            text_x = x + px(3) + icon + px(6)
            if name:
                font = self.font(10, "bold") if on else self.font(9)
                self.create_text(text_x, centre_y, text=name, anchor="w", fill=self.text_color if on else self.muted,
                                 font=font, tags=(tag,))
                text_x += measure(self, font, name) + px(5)
            if count:
                self.create_text(text_x, centre_y, text=count, anchor="w", fill=self.muted, font=self.font(9),
                                 tags=(tag,))
            self.boxes[key] = (x, top, x + tab_width, bottom)
            self.click(tag, lambda key=key: self.on_pick(key))
            x += tab_width + gap
        return height

    def tab_at(self, x, y):
        return next((key for key, (x0, y0, x1, y1) in self.boxes.items() if x0 <= x <= x1 and y0 <= y <= y1), None)


class GoalGrid(LookCanvas):
    """The goals of a sub-tree in one row of round icons with their names below; the chosen one is ringed and ticked.
    The icons get smaller before the row breaks; each cell is at most `widest` wide, the row centred. Without labels
    (the HUD's quick view, Fabi 18.12.2026) the row shows only the icons, as big as they fit, and the hover names
    them."""

    def __init__(self, parent, *, ground, text, muted, px, font, on_pick, size=44, smallest=28, widest=120,
                 labels=True):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(size + 30))
        self.text_color, self.muted, self.on_pick = text, muted, on_pick
        self.size, self.smallest, self.widest = size, smallest, widest
        self.labels = labels
        self.items, self.selected = (), ""
        self.boxes = {}

    def show(self, items, selected):
        self.items, self.selected = tuple(items), selected
        self.draw()

    def cells(self, width):
        """(points, widths): every cell at least as wide as its longest word, all as even as the width allows and at
        most `widest`; the smaller font when the row does not fit with the normal one."""
        px, row = self.px, self.items
        for points in (9, 8):
            need = []
            for key, label, _, _ in row:
                font = self.font(points, "bold" if key == self.selected else "normal")
                need.append(max(measure(self, font, part) for part in wrap_lines(self, font, label, 1)) + px(8))
            if sum(need) <= width:
                break
        else:
            return 8, [width / max(1, len(row))] * len(row)
        # The even width: the widest t with every cell max(need, t) still in the row.
        low, high = 0.0, float(px(self.widest))
        for _ in range(24):
            middle = (low + high) / 2
            if sum(max(part, middle) for part in need) <= width:
                low = middle
            else:
                high = middle
        return points, [max(part, low) for part in need]

    def render(self, width):
        if not self.labels:
            return self._icons(width)
        px, paint = self.px, self.paint
        row = self.items
        points, cells = self.cells(width)
        size = max(px(self.smallest), min(px(self.size), int(min(cells, default=width) - px(8))))
        left = (width - sum(cells)) / 2
        line = linespace(self, self.font(points))
        y = px(4)
        self.boxes.clear()
        fonts, texts = {}, {}
        for (key, label, _, _), cell in zip(row, cells):
            font = self.font(points, "bold" if key == self.selected else "normal")
            fonts[key], texts[key] = font, "\n".join(wrap_lines(self, font, label, cell - px(4)))
        lines = max((text.count("\n") + 1 for text in texts.values()), default=1)
        starts = [left + sum(cells[:index]) for index in range(len(cells))]
        for column, (key, label, art, color) in enumerate(row):
            on = key == self.selected
            tag = f"goal:{key or 'explore'}"
            cell, start = cells[column], starts[column]
            centre_x = start + cell / 2
            centre_y = y + size / 2
            self.create_rectangle(start + px(1), y, start + cell - px(1), y + size + px(6) + line * lines,
                                  fill=self.ground, width=0, tags=(tag,))
            self._mark(on, start, y - px(3), start + cell, y + size + px(3), tag)
            paint.icon(art, centre_x, centre_y, size, edge=ICON_LIGHT if on else mix_color(DISC, color, .35),
                       width=px(2) if on else 1, shade=1.0 if on else .82, over=SELECT if on else None, tags=(tag,))
            if on:
                self._tick(centre_x + size / 2 - px(4), y + px(4), size, tag)
            self.create_text(centre_x, y + size + px(5), text=texts[key], anchor="n", justify="center",
                             fill=self.text_color, font=fonts[key], tags=(tag,))
            self.boxes[key] = (start, y, start + cell, y + size + px(6) + line * lines)
            self.click(tag, lambda key=key: self.on_pick(key))
        y += size + px(6) + line * lines + px(8)
        return y - px(4)

    def _icons(self, width):
        """The row of icons alone: even cells, the icons as big as a cell allows up to `size`."""
        px, paint, row = self.px, self.paint, self.items
        cell = min(px(self.widest), width / max(1, len(row)))
        size = max(px(self.smallest), min(px(self.size), int(cell - px(6))))
        left = (width - cell * len(row)) / 2
        y = px(6)
        self.boxes.clear()
        for column, (key, _label, art, color) in enumerate(row):
            on = key == self.selected
            tag = f"goal:{key or 'explore'}"
            start = left + cell * column
            centre_x, centre_y = start + cell / 2, y + size / 2
            self.create_rectangle(start + px(1), y - px(2), start + cell - px(1), y + size + px(2), fill=self.ground,
                                  width=0, tags=(tag,))
            self._mark(on, centre_x - size / 2 - px(5), y - px(5), centre_x + size / 2 + px(5), y + size + px(5), tag)
            paint.icon(art, centre_x, centre_y, size, edge=ICON_LIGHT if on else mix_color(DISC, color, .35),
                       width=max(2, px(2)) if on else max(1, px(1)), shade=1.0 if on else .8,
                       over=SELECT if on else None, tags=(tag,))
            if on:
                self._tick(centre_x + size / 2 - px(2), y + px(2), size, tag)
            self.boxes[key] = (start, y - px(2), start + cell, y + size + px(2))
            self.click(tag, lambda key=key: self.on_pick(key))
        return y + size + px(8)

    def _mark(self, on, x0, y0, x1, y1, tag):
        """The chosen goal on a tile of the website's blue."""
        if on:
            self.paint.box(x0, y0, x1, y1, min(x1 - x0, y1 - y0) // 2, SELECT, SELECT_LINE, tags=(tag,))

    def _tick(self, x, y, size, tag):
        px = self.px
        badge = px(17) if size >= px(40) else px(13)
        self.paint.badge(x, y, badge, ICON_LIGHT, "✓", self.font(8 if badge > px(13) else 7, "bold"),
                         ground=SELECT, over=SELECT, tags=(tag,))

    def goal_at(self, x, y):
        return next((key for key, (x0, y0, x1, y1) in self.boxes.items() if x0 <= x <= x1 and y0 <= y <= y1), None)


class PointsRow(LookCanvas):
    """The points one has in the shown sub-tree: − value / most +, and All."""

    def __init__(self, parent, *, ground, control, line, text, muted, px, font, on_step, on_all, label, all_label,
                 big=False):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(64 if big else 34))
        self.control, self.line, self.text_color, self.muted = control, line, text, muted
        self.on_step, self.on_all = on_step, on_all
        self.label, self.all_label, self.big = label, all_label, big
        self.value, self.most = 0, 0
        self.pending, self.repeat_job = 0, None
        self.steps = {}

    def show(self, value, most, label=None):
        self.value, self.most = value, most
        self.pending = 0
        if label:
            self.label = label
        self.draw()

    def shown(self):
        return max(0, min(self.most, self.value + self.pending))

    def _round(self, x, y, glyph, tag, step):
        size = self.px(24 if self.big else 22)
        self.paint.disc(x, y, size, self.control, self.line, tags=(tag,))
        self.create_text(x, y - self.px(1), text=glyph, fill=self.text_color, font=self.font(11, "bold"),
                         tags=(tag,))
        # One click is one point; held, the value runs on and the page hears the sum on release.
        self.commands[tag] = lambda: self.on_step(step)
        self.steps[tag] = step

    def hold(self, tag):
        step = self.steps.get(tag)
        if step is None:
            return
        self._step(step)
        self.repeat_job = self.after(400, self._repeat, step)

    def _repeat(self, step):
        self._step(step)
        self.repeat_job = self.after(60, self._repeat, step)

    def _step(self, step):
        self.pending += step
        self.pending = self.shown() - self.value
        self.draw()

    def let_go(self):
        held = self.repeat_job is not None
        if held:
            self.after_cancel(self.repeat_job)
            self.repeat_job = None
        step, self.pending = self.pending, 0
        if step:
            self.on_step(step)
        return held

    def render(self, width):
        px = self.px
        pill_font = self.font(9, "bold")
        pill_width = measure(self, pill_font, self.all_label) + px(20)
        if self.big:
            height = px(64)
            self.create_text(0, px(4), text=self.label, anchor="nw", fill=self.muted, font=self.font(9))
            middle = px(40)
            self._round(px(12), middle, "−", "minus", -1)
            value_font = self.font(20, "bold")
            x = px(30)
            self.create_text(x, middle, text=str(self.shown()), anchor="w", fill=self.text_color, font=value_font)
            x += measure(self, value_font, str(self.shown())) + px(4)
            self.create_text(x, middle + px(3), text=f"/ {self.most}", anchor="w", fill=self.muted,
                             font=self.font(9))
            x += measure(self, self.font(9), f"/ {self.most}") + px(16)
            self._round(x, middle, "+", "plus", 1)
        else:
            height = px(34)
            middle = height / 2
            self.create_text(0, middle, text=self.label, anchor="w", fill=self.muted, font=self.font(9))
            value_font = self.font(14, "bold")
            right = width - pill_width - px(10)
            self._round(right - px(11), middle, "+", "plus", 1)
            most = f"/ {self.most}"
            x = right - px(26) - measure(self, self.font(9), most)
            self.create_text(x, middle + px(2), text=most, anchor="w", fill=self.muted, font=self.font(9))
            x -= px(3) + measure(self, value_font, str(self.shown()))
            self.create_text(x, middle, text=str(self.shown()), anchor="w", fill=self.text_color, font=value_font)
            self._round(x - px(16), middle, "−", "minus", -1)
        top = middle - px(12)
        self.paint.box(width - pill_width, top, width, top + px(24), px(12), self.control, self.line, tags=("all",))
        self.create_text(width - pill_width / 2, middle, text=self.all_label, fill=self.text_color, font=pill_font,
                         tags=("all",))
        self.click("all", self.on_all)
        return height


SHORT_NAME = 100  # px: the room a goal card keeps for the goal's name beside the planner's button


class GoalCard(LookCanvas):
    """The chosen goal on its tile (Fabi, 18.12.2026: what did I click, what does it do, the planner's button and
    nothing more; the score stays in the planner): the goal's icon, as in the row of goals, and its name in one row
    with the Atlas planner's button at the right; one or two sentences on what the tree then aims at under them. Where
    the row cannot hold the button, it takes the card's last row across the whole card."""

    def __init__(self, parent, *, ground, card, line, text, px, font):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(64))
        self.card, self.line, self.text_color = card, line, text
        self.title = self.summary = ""
        self.art = self.color = None
        self.button = None
        self.layout = {}  # part -> (left, top, right, bottom) as last drawn

    def show(self, title, summary, art=None, color=None):
        self.title, self.summary, self.art, self.color = title, summary, art, color
        self.draw()

    def hold(self, button):
        """The planner's button: the card places it at every width it draws."""
        self.button = button
        self.draw()

    @property
    def text(self):
        return "\n".join(part for part in (self.title, self.summary) if part)

    def render(self, width):
        self.layout = {}
        if not self.title:
            return 1
        px = self.px
        pad, gap = px(12), px(10)
        inner = width - 2 * pad
        title_font = self.font(12, "bold")
        button = self.button if self.button is not None and self.button.winfo_exists() else None
        icon = px(40) if self.art else 0
        left = pad + (icon + gap if icon else 0)
        name = measure(self, title_font, self.title)
        tall, wide = (int(button["height"]), button.winfo_reqwidth()) if button else (0, 0)
        # The button shares the head row where the name fits beside it; else it takes the last row. Every short
        # name counts as one of SHORT_NAME, so the button stands in the same place for all of them at one width.
        beside = button is not None and left + max(name, px(SHORT_NAME)) + gap + wide <= width - pad
        room = width - pad - left - (gap + wide if beside else 0)
        title = self.create_text(left, 0, text=self.title, anchor="w", width=max(px(40), room), fill=TEXT_LIGHT,
                                 font=title_font)
        x0, y0, x1, y1 = self.bbox(title)
        row = max(icon, y1 - y0, tall if beside else 0)
        middle = pad + row / 2
        self.coords(title, left, middle)
        self.layout["title"] = self.bbox(title)
        if icon:
            edge = mix_color(DISC, self.color, .35) if self.color else None
            self.paint.icon(self.art, pad + icon / 2, middle, icon, edge=edge, width=max(1, px(1)), over=self.card)
            self.layout["icon"] = (pad, middle - icon / 2, pad + icon, middle + icon / 2)
        y = pad + row
        if self.summary:
            body = self.create_text(pad, y + px(8), text=self.summary, anchor="nw", width=inner,
                                    fill=self.text_color, font=self.font(10))
            self.layout["summary"] = self.bbox(body)
            y = self.layout["summary"][3]
        if button is not None:
            # A new place each time: the options of the last one (its width) would stay.
            button.place_forget()
            if beside:
                top = middle - tall / 2
                button.place(in_=self, x=width - pad, y=top, anchor="ne")
                self.layout["button"] = (width - pad - wide, top, width - pad, top + tall)
            else:
                y += px(10)
                button.place(in_=self, x=pad, y=y, width=inner)
                self.layout["button"] = (pad, y, pad + inner, y + tall)
                y += tall
        bottom = y + pad
        # The tile as the HUD's other cards, such as the mastery window: grey with its edge (Fabi, 18.12.2026).
        self.paint.box(0, 0, width, bottom, px(10), self.card, self.line, tags=("backdrop",))
        self.tag_lower("backdrop")
        return bottom


class MasteryCard(LookCanvas):
    """The next pick of a choice node like the game's mastery window: every option in full, the recommended one
    framed in gold with ★, and Apply / Remove / ‹ n/N ›."""

    def __init__(self, parent, *, ground, card, line, text, muted, px, font, texts, on_choose, on_take, on_drop,
                 on_page, on_node, tone=ICON_LIGHT):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(120))
        self.card, self.line, self.text_color, self.muted = card, line, text, muted
        self.texts = texts  # take, drop, empty
        self.on_choose, self.on_take, self.on_drop, self.on_page, self.on_node = (on_choose, on_take, on_drop,
                                                                                  on_page, on_node)
        self.tone = tone
        self.content = None

    def show(self, content):
        """content: None for the empty card (texts["empty"]), else a dict with node, name, subtitle, icon, status,
        options [(id, text, picked, recommended)], page, pages, can_take."""
        self.content = content
        self.draw()

    def render(self, width):
        px, paint, content = self.px, self.paint, self.content
        pad = px(14)
        if content is None:
            message = self.texts.get("empty", "")
            text_id = self.create_text(pad, pad, text=message, anchor="nw", width=width - 2 * pad, fill=self.muted,
                                       font=self.font(9))
            bottom = self.bbox(text_id)[3] + pad
            backdrop = self._backdrop(width, bottom)
            self.tag_lower(backdrop)
            return bottom
        header_icon = px(40)
        paint.icon(content["icon"], pad + header_icon / 2, pad + header_icon / 2, header_icon,
                   edge=mix_color(DISC, self.tone, .6), width=px(2), over=self.card, tags=("node",))
        status = content["status"]
        badge_color = STATUS_COLORS.get(status, self.muted)
        glyph = {"ok": "✓", "change": "!", "open": "!", "free": "·"}.get(status, "·")
        paint.badge(width - pad - px(10), pad + px(10), px(20), badge_color, glyph, self.font(10, "bold"),
                    over=self.card)
        text_left = pad + header_icon + px(10)
        title = self.create_text(text_left, pad + px(1), text=content["name"], anchor="nw",
                                 width=width - text_left - pad - px(26), fill=self.text_color,
                                 font=self.font(11, "bold"), tags=("node",))
        y = self.bbox(title)[3]
        if content.get("subtitle"):
            sub = self.create_text(text_left, y + px(1), text=content["subtitle"], anchor="nw",
                                   width=width - text_left - pad - px(26), fill=self.muted, font=self.font(9))
            y = self.bbox(sub)[3]
        self.click("node", lambda: self.on_node(content["node"]))
        y = max(y, pad + header_icon) + px(10)
        radio = px(16)
        for option, label, picked, recommended in content["options"]:
            tag = f"option:{option}"
            text_left = pad + px(12) + radio + px(10)
            text_right = width - pad - px(12) - (px(16) if recommended else 0)
            label_id = self.create_text(text_left, y + px(9), text=label, anchor="nw", width=text_right - text_left,
                                        fill=self.text_color, font=self.font(9), tags=(tag,))
            bottom = self.bbox(label_id)[3] + px(9)
            # The recommended option is the chosen one of the advice: the website's blue (Fabi, 18.12.2026).
            fill = SELECT if recommended else mix_color(self.card, "#ffffff", .03)
            edge = SELECT_LINE if recommended else mix_color(self.card, "#ffffff", .08)
            paint.box(pad, y, width - pad, bottom, px(7), fill, edge, over=self.card, tags=(tag, f"{tag}:box"))
            self.tag_lower(f"{tag}:box")
            middle = (y + bottom) / 2
            ring_color = ICON_LIGHT if picked else self.muted
            paint.disc(pad + px(12) + radio / 2, middle, radio, fill, ring_color, max(1, px(1.5)), over=fill,
                       tags=(tag,))
            if picked:
                paint.disc(pad + px(12) + radio / 2, middle, radio - px(8), ICON_LIGHT, over=fill, tags=(tag,))
            if recommended:
                self.create_text(width - pad - px(12), middle, text="★", anchor="e", fill=TEXT_LIGHT,
                                 font=self.font(10, "bold"), tags=(tag,))
            self.tag_raise(label_id)
            self.click(tag, lambda option=option: self.on_choose(content["node"], option))
            y = bottom + px(6)
        y += px(4)
        footer = y + px(15)
        x = pad
        if content.get("can_take"):
            label = f"★ {self.texts.get('take', '')}"
            take_width = measure(self, self.font(9, "bold"), label) + px(26)
            paint.box(x, footer - px(14), x + take_width, footer + px(14), px(14), SELECT, SELECT_LINE,
                      over=self.card, tags=("take",))
            self.create_text(x + take_width / 2, footer, text=label, fill=TEXT_LIGHT, font=self.font(9, "bold"),
                             tags=("take",))
            self.click("take", self.on_take)
            x += take_width + px(14)
        self.create_text(x, footer, text=self.texts.get("drop", ""), anchor="w", fill=self.text_color,
                         font=self.font(9, "bold"), tags=("drop",))
        self.click("drop", lambda: self.on_drop(content["node"]))
        if content.get("pages", 1) > 1:
            right = width - pad
            size = px(22)
            self.paint.disc(right - size / 2, footer, size, mix_color(self.card, "#ffffff", .05), self.line,
                            over=self.card, tags=("next",))
            self.create_text(right - size / 2, footer - px(1), text="›", fill=self.text_color,
                             font=self.font(11, "bold"), tags=("next",))
            pages = f"{content['page'] + 1} / {content['pages']}"
            pages_width = measure(self, self.font(9), pages)
            self.create_text(right - size - px(8), footer, text=pages, anchor="e", fill=self.muted,
                             font=self.font(9))
            left = right - size - px(16) - pages_width
            self.paint.disc(left - size / 2, footer, size, mix_color(self.card, "#ffffff", .05), self.line,
                            over=self.card, tags=("previous",))
            self.create_text(left - size / 2, footer - px(1), text="‹", fill=self.text_color,
                             font=self.font(11, "bold"), tags=("previous",))
            self.click("next", lambda: self.on_page(1))
            self.click("previous", lambda: self.on_page(-1))
        bottom = footer + px(14) + pad
        backdrop = self._backdrop(width, bottom)
        self.tag_lower(backdrop)
        return bottom

    def _backdrop(self, width, height):
        self.paint.box(0, 0, width, height, self.px(10), self.card, self.line, tags=("backdrop",))
        return "backdrop"


class TabletCard(LookCanvas):
    """A tablet of the Map Device in our words, under the strip after a click (Fabi, 18.12.2026: the hover shows the
    game's card, a click our description, as the node card of the Atlas tree): its picture, name, slot and uses, every
    modifier with the side it rolls on, the ones the goal wants framed in the website's blue with ★ when not all of
    them count, why, what it costs and what is missing. × or a click on the tablet again closes it."""

    def __init__(self, parent, *, ground, card, line, text, muted, px, font, on_close, tone=ICON_LIGHT,
                 danger=STATUS_COLORS["open"]):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(120))
        self.card, self.line, self.text_color, self.muted = card, line, text, muted
        self.on_close, self.tone, self.danger = on_close, tone, danger
        self.content = None

    def show(self, content):
        """content: slot, name, subtitle, icon, rows [(starred, side, line)], notes [(text, plain|status|danger)]."""
        self.content = content
        self.draw()

    def render(self, width):
        px, paint, content = self.px, self.paint, self.content
        if content is None:
            return 1
        pad, icon, close = px(14), px(40), px(20)
        paint.icon(content["icon"], pad + icon / 2, pad + icon / 2, icon, edge=mix_color(DISC, self.tone, .6),
                   width=px(2), over=self.card)
        paint.disc(width - pad - close / 2, pad + close / 2, close, mix_color(self.card, "#ffffff", .05), self.line,
                   over=self.card, tags=("close",))
        self.create_text(width - pad - close / 2, pad + close / 2 - px(1), text="×", fill=self.text_color,
                         font=self.font(10, "bold"), tags=("close",))
        self.click("close", self.on_close)
        left = pad + icon + px(10)
        room = width - left - pad - close - px(6)
        title = self.create_text(left, pad + px(1), text=content["name"], anchor="nw", width=room,
                                 fill=self.text_color, font=self.font(11, "bold"))
        y = self.bbox(title)[3]
        if content.get("subtitle"):
            sub = self.create_text(left, y + px(1), text=content["subtitle"], anchor="nw", width=room,
                                   fill=self.muted, font=self.font(9))
            y = self.bbox(sub)[3]
        y = max(y, pad + icon) + px(10)
        small, tiny = self.font(9), self.font(8, "bold")
        for index, (starred, side, line) in enumerate(content["rows"]):
            tag = f"mod:{index}"
            chip = measure(self, tiny, side) + px(12)
            text_left = pad + px(10) + chip + px(8)
            text_right = width - pad - px(10) - (px(16) if starred else 0)
            label = self.create_text(text_left, y + px(8), text=line, anchor="nw", width=text_right - text_left,
                                     fill=self.text_color, font=small, tags=(tag,))
            bottom = self.bbox(label)[3] + px(8)
            fill = SELECT if starred else mix_color(self.card, "#ffffff", .03)
            edge = SELECT_LINE if starred else mix_color(self.card, "#ffffff", .08)
            paint.box(pad, y, width - pad, bottom, px(7), fill, edge, over=self.card, tags=(tag, f"{tag}:box"))
            self.tag_lower(f"{tag}:box")
            # The side's chip centred on the modifier's first line.
            middle = y + px(8) + linespace(self, small) / 2
            paint.box(pad + px(10), middle - px(8.5), pad + px(10) + chip, middle + px(8.5), px(8),
                      mix_color(fill, "#ffffff", .08), over=fill, tags=(tag,))
            self.create_text(pad + px(10) + chip / 2, middle, text=side, fill=self.muted, font=tiny, tags=(tag,))
            if starred:
                self.create_text(width - pad - px(10), (y + bottom) / 2, text="★", anchor="e", fill=TEXT_LIGHT,
                                 font=self.font(10, "bold"), tags=(tag,))
            self.tag_raise(label)
            y = bottom + px(6)
        colors = {"plain": self.text_color, "status": self.muted, "danger": self.danger}
        for value, role in content["notes"]:
            note = self.create_text(pad, y + px(2), text=value, anchor="nw", width=width - 2 * pad,
                                    fill=colors.get(role, self.text_color), font=small)
            y = self.bbox(note)[3] + px(4)
        bottom = y - px(6) + pad
        self.paint.box(0, 0, width, bottom, px(10), self.card, self.line, tags=("backdrop",))
        self.tag_lower("backdrop")
        return bottom


class LinkChips(LookCanvas):
    """Where a goal goes on in the Runbook: small chips with art, flowing over rows."""

    def __init__(self, parent, *, ground, text, px, font):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(28))
        self.text_color = text
        self.chips = ()

    def show(self, chips):
        """chips: (label, art, colour, command)."""
        self.chips = tuple(chips)
        self.draw()

    def render(self, width):
        px, paint = self.px, self.paint
        height, gap, icon = px(26), px(6), px(18)
        font = self.font(9, "bold")
        x = y = 0
        for index, (label, art, color, command) in enumerate(self.chips):
            shown = fit(self, font, label, width - icon - px(24))
            chip = measure(self, font, shown) + px(16) + (icon + px(4) if art else 0)
            if x and x + chip > width:
                x, y = 0, y + height + gap
            tag = f"chip:{index}"
            paint.box(x, y, x + chip, y + height, height // 2, mix_color(self.ground, color, .13),
                      mix_color(self.ground, color, .42), tags=(tag,))
            text_x = x + px(8)
            if art:
                paint.icon(art, x + px(4) + icon / 2, y + height / 2, icon, ground=mix_color(self.ground, color, .2),
                           over=mix_color(self.ground, color, .13), tags=(tag,))
                text_x += icon
            self.create_text(text_x, y + height / 2, text=shown, anchor="w", fill=self.text_color, font=font,
                             tags=(tag,))
            if command:
                self.click(tag, command)
            x += chip + gap
        return y + height if self.chips else 1


class RingStats(LookCanvas):
    """Up to three rings side by side: value in the middle, a caption below (planner)."""

    def __init__(self, parent, *, ground, text, muted, px, font):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(112))
        self.text_color, self.muted = text, muted
        self.rings = ()

    def show(self, rings):
        """rings: (parts, value, small, caption, caption colour)."""
        self.rings = tuple(rings)
        self.draw()

    def render(self, width):
        px, paint = self.px, self.paint
        size, stroke = px(74), px(6)
        cell = width / max(1, len(self.rings))
        track = mix_color(self.ground, "#ffffff", .08)
        lines = 1
        for index, (parts, value, small, caption, color) in enumerate(self.rings):
            centre_x, centre_y = cell * index + cell / 2, px(4) + size / 2
            paint.ring(centre_x, centre_y, size, stroke, parts, track=track, gap=px(3) if len(parts) > 1 else 0)
            self.create_text(centre_x, centre_y - px(5), text=value, fill=self.text_color, font=self.font(15, "bold"))
            self.create_text(centre_x, centre_y + px(13), text=small, fill=self.muted, font=self.font(7))
            # The caption breaks between words, never inside one; three lines take the smaller font.
            font = self.font(9)
            broken = wrap_lines(self, font, caption, cell - px(6)) if caption else []
            if len(broken) > 2 or any(measure(self, font, part) > cell - px(6) for part in broken):
                font = self.font(8)
                broken = wrap_lines(self, font, caption, cell - px(6))
            lines = max(lines, len(broken))
            self.create_text(centre_x, px(4) + size + px(6), text="\n".join(broken), fill=color or self.text_color,
                             anchor="n", justify="center", font=font)
        return px(4) + size + px(10) + linespace(self, self.font(9)) * lines


class StackBars(LookCanvas):
    """What the tree stacks: lines several nodes add up to, each with a bar of its count (planner)."""

    def __init__(self, parent, *, ground, text, muted, px, font, tone=ICON_LIGHT):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(30))
        self.text_color, self.muted, self.tone = text, muted, tone
        self.lines = ()

    def show(self, lines):
        """lines: (text, count)."""
        self.lines = tuple(lines)
        self.draw()

    def render(self, width):
        px, paint = self.px, self.paint
        font = self.font(9)
        most = max((count for _, count in self.lines), default=1)
        y = 0
        for value, count in self.lines:
            mark = f"{count}×"
            mark_width = measure(self, font, mark) + px(8)
            self.create_text(0, y, text=fit(self, font, value, width - mark_width), anchor="nw",
                             fill=self.text_color, font=font)
            self.create_text(width, y, text=mark, anchor="ne", fill=self.muted, font=font)
            bar_top = y + linespace(self, font) + px(3)
            paint.box(0, bar_top, width, bar_top + px(4), px(2), mix_color(self.ground, "#ffffff", .07))
            paint.box(0, bar_top, max(px(4), round(width * count / most)), bar_top + px(4), px(2), self.tone)
            y = bar_top + px(4) + px(9)
        return max(1, y - px(5))


class TreeList(LookCanvas):
    """Points per sub-tree: ring icon, name and spent / most; a click shows that sub-tree (planner)."""

    def __init__(self, parent, *, ground, text, muted, px, font, on_pick):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(300))
        self.text_color, self.muted, self.on_pick = text, muted, on_pick
        self.rows, self.active = (), None

    def show(self, rows, active):
        """rows: (key, name, spent, most)."""
        self.rows, self.active = tuple(rows), active
        self.draw()

    def render(self, width):
        px, paint = self.px, self.paint
        row_height, icon = px(36), px(28)
        y = 0
        for key, name, spent, most in self.rows:
            tag = f"tree:{key}"
            color = TREE_COLORS.get(key, ICON_LIGHT)
            on = key == self.active
            if on:
                paint.box(0, y, width, y + row_height, px(8), mix_color(self.ground, "#ffffff", .05), tags=(tag,))
            else:
                self.create_rectangle(0, y, width, y + row_height, fill=self.ground, width=0, tags=(tag,))
            centre_x, centre_y = px(8) + icon / 2, y + row_height / 2
            share = min(1.0, spent / most) if most else 0
            paint.icon(TREE_ART.get(key), centre_x, centre_y, icon - px(6), shade=1.0 if on else .85, tags=(tag,))
            paint.ring(centre_x, centre_y, icon, px(2), ((0, share, color),) if share else (),
                       track=mix_color(self.ground, color, .25), tags=(tag,))
            self.create_text(px(8) + icon + px(10), centre_y, text=name, anchor="w", fill=self.text_color,
                             font=self.font(10, "bold" if on else "normal"), tags=(tag,))
            self.create_text(width - px(8), centre_y, text=f"{spent} / {most}", anchor="e", fill=self.muted,
                             font=self.font(9), tags=(tag,))
            self.click(tag, lambda key=key: self.on_pick(key))
            y += row_height + px(2)
        return max(1, y - px(2))


class PillButton(LookCanvas):
    """A round-ended button as wide as its text; primary is filled in muted sand, the one main button."""

    def __init__(self, parent, label, command, *, ground, fill, line, text, px, font, primary=False, size=9,
                 tall=26):
        super().__init__(parent, ground=ground, px=px, font=font, height=px(tall))
        self.label, self.command = label, command
        self.fill, self.line, self.text_color, self.primary, self.size = fill, line, text, primary, size
        self.tall = tall
        self.configure(width=measure(self, font(size, "bold"), label) + px(tall - 2))

    def render(self, width):
        px = self.px
        height = px(self.tall)
        fill = SAND if self.primary else self.fill
        self.paint.box(0, 0, width, height, height // 2, fill, None if self.primary else self.line, tags=("pill",))
        self.create_text(width / 2, height / 2, text=self.label, fill=SAND_TEXT if self.primary else self.text_color,
                         font=self.font(self.size, "bold"), tags=("pill",))
        self.click("pill", self.command)
        return height

    def invoke(self):
        self.command()


class SlimScroll:
    """A column that scrolls with the wheel and shows a thin rounded bar on its right edge only while there is more
    to see; the bar floats over a small gutter, so the content does not move when it comes or goes."""

    def __init__(self, parent, color, px, thumb="#5d5546"):
        self.px, self.thumb = px, thumb
        self.frame = tk.Frame(parent, bg=color)
        self.canvas = tk.Canvas(self.frame, bg=color, highlightthickness=0, bd=0, width=1, height=1,
                                yscrollincrement=px(24))
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=color)
        self.slot = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.bar = tk.Canvas(self.frame, bg=color, highlightthickness=0, bd=0, width=px(6), height=1)
        self.canvas.configure(yscrollcommand=self._show)
        self.canvas.bind("<Configure>", self._fit)
        self.body.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.bar.bind("<ButtonPress-1>", self._grab)
        self.bar.bind("<B1-Motion>", self._drag)
        self.grab = None
        self.shown = (0.0, 1.0)

    def _fit(self, event):
        self.canvas.itemconfigure(self.slot, width=max(1, event.width - self.px(10)))

    def _show(self, first, last):
        first, last = float(first), float(last)
        self.shown = first, last
        if first <= 0 and last >= 1:
            self.bar.place_forget()
            return
        self.bar.place(relx=1, rely=0, relheight=1, anchor="ne")
        self.bar.delete("all")
        height = max(1, self.bar.winfo_height())
        width = self.px(4)
        top, bottom = first * height, last * height
        middle = self.px(6) / 2
        self.bar.create_line(middle, top + width / 2 + 1, middle, max(top + width, bottom - width / 2 - 1),
                             width=width, fill=self.thumb, capstyle="round")

    def _grab(self, event):
        height = max(1, self.bar.winfo_height())
        first, last = self.shown
        if not first * height <= event.y <= last * height:
            # A click on the track jumps there.
            self.canvas.yview_moveto(max(0.0, event.y / height - (last - first) / 2))
            first, last = self.shown
        self.grab = event.y, first

    def _drag(self, event):
        if self.grab is None:
            return
        start, first = self.grab
        self.canvas.yview_moveto(max(0.0, first + (event.y - start) / max(1, self.bar.winfo_height())))

    def bind_wheel(self, widget):
        if not getattr(widget, "_slim_wheel_bound", False):
            for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(name, self._scroll, add="+")
            widget._slim_wheel_bound = True
        for child in widget.winfo_children():
            self.bind_wheel(child)

    def _scroll(self, event):
        if self.shown == (0.0, 1.0) or (self.shown[0] <= 0 and self.shown[1] >= 1):
            return None
        direction = -1 if event.num == 4 or (event.num != 5 and event.delta > 0) else 1
        self.canvas.yview_scroll(direction * 2, "units")
        return "break"
