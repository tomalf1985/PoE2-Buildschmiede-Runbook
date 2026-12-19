"""Shared controls and the clickable areas of a guide that lets other mouse input through."""

import logging
import math
import re
import tkinter as tk
from tkinter import ttk

from poe2_build_import_interface_controls import photo, surface_grid, switch_grid
from poe2_hud_icons import hud_icon
from poe2_overlay_theme_art import mix_color
from poe2_round_art import arrow_disc, as_font, corner, disc, draw_box, safe_inset, solid, split_pill


WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")
PATCH_RELEASE = "1.0"
PATCH_GOLD = "#e1c887"
# verified: done for 1.0. announced: follows the official notes, confirmation in the client pending.
# review: last checked for an older version, the 1.0 review is still open. legacy: retired with 1.0.
# The words as text lines show them ("1.0.0c ✓ Geprüft"); the badge puts the sign into its round seal.
PATCH_STATUS = {
    "verified": {"de": "✓ Geprüft", "hybrid": "✓ Verified", "en": "✓ Verified"},
    "announced": {"de": "Angekündigt", "hybrid": "Announced", "en": "Announced"},
    "review": {"de": "In Prüfung", "hybrid": "In Prüfung", "en": "In review"},
    "legacy": {"de": "Legacy", "hybrid": "Legacy", "en": "Legacy"},
}
PATCH_SEAL = {"verified": "✓", "announced": "!", "review": "…", "legacy": "–"}
# Fabi's B4 (18.12.2026): green once checked, amber while in review, no more gold capitals.
PATCH_ACCENT = {"verified": "#8fc27a", "announced": "#86d4b0", "review": "#e3a84c", "legacy": "#aaa49b"}


def split_patch(patch):
    """Separate the game version from a context such as a build or Companion version."""
    version, _, context = str(patch or "").partition("·")
    return version.strip(), context.strip()


def patch_verified(version, release=PATCH_RELEASE):
    """Whether content was checked against the full release or a later game version."""
    def parts(value):
        return tuple(int(part) for part in re.findall(r"\d+", value)[:3])

    return bool(parts(version)) and parts(version) >= parts(release)


def patch_status(patch, status=None):
    """An authored review status wins; otherwise content from before 1.0 is still in review."""
    if status in PATCH_STATUS:
        return status
    return "verified" if patch_verified(split_patch(patch)[0]) else "review"


def patch_word(state, language):
    """The status word without its sign, as the badge writes it beside its seal."""
    return PATCH_STATUS[state].get(language, PATCH_STATUS[state]["en"]).removeprefix("✓ ")


def patch_badge(parent, patch, language, *, base, text, font, px=lambda value: value, status=None):
    """The game version of a text and its 1.0 review status (Fabi's B4, 18.12.2026): one round capsule in two
    parts, the version on the left, the status on the right with a round seal (✓ checked, … in review), tinted
    green once checked and amber while in review. A canvas: its texts carry the tag "ink"."""
    version = split_patch(patch)[0]
    state = patch_status(patch, status)
    accent = PATCH_ACCENT[state]
    word = patch_word(state, language)
    font = as_font(parent, font)
    try:
        ground = "#%02x%02x%02x" % tuple(value // 257 for value in parent.winfo_rgb(parent.cget("bg")))
    except tk.TclError:
        ground = solid(str(parent.cget("bg"))) or base
    badge = tk.Canvas(parent, bg=ground, bd=0, highlightthickness=0)

    def size():
        return font.measure(version + word), font.metrics("linespace")

    def draw():
        badge.delete("all")
        line = font.metrics("linespace")
        height = line + 2 * px(1)
        seal = max(8, line - px(2))
        pad = px(6)
        split = font.measure(version) + 2 * pad
        width = split + px(3) + seal + px(4) + font.measure(word) + pad
        # No line around the capsule (Fabi, 18.12.2026: the thin frames do not render cleanly).
        picture = split_pill(parent, width, height, split, mix_color(base, text, .09), mix_color(base, accent, .16))
        mark = disc(parent, seal, accent)
        badge.configure(width=width, height=height)
        badge.create_image(0, 0, image=picture, anchor="nw", tags=("capsule",))
        badge.create_text(split / 2, height / 2, text=version, fill=mix_color(text, base, .12), font=font,
                          tags=("ink", "version"))
        left = split + px(3)
        badge.create_image(left, (height - seal) // 2, image=mark, anchor="nw", tags=("seal",))
        badge.create_text(left + seal / 2, height / 2, text=PATCH_SEAL[state], fill="#14161a",
                          font=(font.actual("family"), max(6, round(abs(font.actual("size")) * .8)), "bold"),
                          tags=("seal",))
        badge.create_text(left + seal + px(4), height / 2, text=word, anchor="w", fill=mix_color(accent, text, .45),
                          font=font, tags=("ink", "status"))
        badge.pictures = (picture, mark)
        badge.drawn_size = size()

    def fit_font():
        """The HUD's fonts follow its scale and the screen's DPI after a badge was drawn: then its text outgrew the
        capsule and the next chip covered "Verified" (Fabi, 18.12.2026). Draws it again at the font's size; True if
        it changed."""
        if not badge.winfo_exists() or size() == badge.drawn_size:
            return False
        draw()
        return True

    draw()
    badge.fit_font = fit_font
    badge.patch_verified = state == "verified"
    badge.patch_status = state
    badge.patch_texts = (version, word)
    return badge


def bind_wheel(widget, scroll):
    widget.bind("<MouseWheel>", lambda event: scroll(-int(event.delta / 120)))
    # Tk 9 can report different button numbers for the same bound wheel events.
    widget.bind("<Button-4>", lambda _: scroll(-1))
    widget.bind("<Button-5>", lambda _: scroll(1))


def detail_variant(compact, detailed, *, default_compact, overrides, key):
    """Select an authored view and offer a switch only for two distinct views."""
    if not (compact and detailed):
        return bool(compact), False
    return overrides.get(key, default_compact), compact != detailed


def detail_action(compact, language, toggle):
    if compact:
        label = "Explain in detail" if language == "en" else "Ausführlich erklären"
    else:
        label = "Show compact view" if language == "en" else "Kompakt anzeigen"
    return label, toggle


class _GuidePointerTarget:
    """Forward Windows overlay hit targets to the underlying widget."""

    focus_on_press = False

    def overlay_pointer(self, phase, event):
        if phase == "press" and self.focus_on_press:
            self.focus_force()
        event_name = {"press": "ButtonPress-1", "motion": "B1-Motion", "release": "ButtonRelease-1"}[phase]
        self.event_generate(f"<{event_name}>", x=event.x_root - self.winfo_rootx(),
                            y=event.y_root - self.winfo_rooty(), rootx=event.x_root, rooty=event.y_root)


class GuideSearchEntry(_GuidePointerTarget, tk.Entry):
    focus_on_press = True


class GuideNotesText(_GuidePointerTarget, tk.Text):
    focus_on_press = True


class GuideAreaTitle(_GuidePointerTarget, tk.Button):
    pass


def rounded_rect_points(left, top, right, bottom, radius):
    r = min(radius, (right - left) / 2, (bottom - top) / 2)
    return (left + r, top, right - r, top, right - r, top, right, top, right, top + r,
            right, bottom - r, right, bottom - r, right, bottom, right - r, bottom,
            left + r, bottom, left + r, bottom, left, bottom, left, bottom - r, left, top + r,
            left, top + r, left, top, left + r, top)


def arc_rect_points(left, top, right, bottom, radius, shrink=.5):
    """The outline of the rounded box draw_box paints from pixel left, top up to right, bottom, as a plain polygon
    with true circular corners, half a pixel inside its edge. A smooth (spline) polygon bulges past such corners."""
    radius = max(0, min(round(radius), (right - left) // 2, (bottom - top) // 2))
    if radius <= shrink:
        return (left, top, right, top, right, bottom, left, bottom)
    reach = radius - shrink
    steps = max(3, min(24, round(radius / 1.5)))
    points = []
    for cx, cy, start in ((left + radius, top + radius, 180), (right - radius, top + radius, 270),
                          (right - radius, bottom - radius, 0), (left + radius, bottom - radius, 90)):
        for step in range(steps + 1):
            angle = math.radians(start + 90 * step / steps)
            points += (cx + reach * math.cos(angle), cy + reach * math.sin(angle))
    return tuple(points)


class RoundedSurface(tk.Canvas):
    """Draw a smooth rounded edge around ordinary Tk content and controls (Design C).

    The corners are antialiased pictures, the straight parts plain rectangles. The inset keeps the square content
    frame inside the rounded edge, so a larger radius moves the content in a little."""

    def __init__(self, parent, *, bg, fill, border, radius=5, inset=3, border_inset=1):
        inset = safe_inset(radius, inset)
        minimum = 2 * inset + 2
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0, width=minimum, height=minimum, takefocus=False)
        self.fill = fill
        self.border = border
        self.radius = radius
        self.inset = inset
        self.border_inset = border_inset
        self.overlay_control = None
        self.focus_color = None
        self.focused = False
        self.hovered = None
        self.pictures = []
        self.body = tk.Frame(self, bg=fill, bd=0, highlightthickness=0)
        # The outline of the card, kept for its size; the visible card is drawn smooth under the tag "surface".
        self.shape = self.create_polygon(0, 0, 0, 0, fill="", outline="", smooth=True, splinesteps=16,
                                         state="hidden")
        # Packing propagates the natural size even before this card becomes visible.
        self.body.pack(fill="x", expand=True, padx=inset, pady=inset)
        self.bind("<Configure>", self._layout)
        if isinstance(parent, FlowRow):
            self.body.bind("<Configure>", parent.reflow)

    def set_colors(self, *, bg=None, fill=None, border=None):
        # Every canvas configure resets the requested size to the minimum until pack passes the
        # content size up again. Callers that restyle on <Configure> would otherwise resize the
        # surface's parent back and forth and never settle.
        lit = bool(self.hovered)
        if self.hovered:
            rest, hover = self.hovered
            self.hovered = None
            self._recolor(hover, rest)
        if bg is not None and bg != self.cget("bg"):
            self.configure(bg=bg)
        if fill is not None:
            self.fill = fill
            if fill != self.body.cget("bg"):
                self.body.configure(bg=fill)
        if border is not None:
            self.border = border
        self._paint()
        if lit:
            # A restyle under the pointer (a click on a main tab restyles all of them) lit the card again once the
            # caller has set the button's new colours; else the blue flickered away and the pressed button stood
            # as a square in the card (Fabi, 18.12.2026).
            self.after_idle(self._relight)

    def _relight(self):
        try:
            if self.winfo_exists():
                self._hover(self._pointer_inside())
        except tk.TclError:
            pass

    def set_inset(self, inset, *, exact=False):
        """exact keeps the inset as given: for content in the card's own fill, whose square corners do not show
        against the rounded edge."""
        inset = inset if exact else safe_inset(self.radius, inset)
        if inset != self.inset:
            self.inset = inset
            self.body.pack_configure(padx=inset, pady=inset)
            self._layout()

    def activate(self, button, *, focus_color=None):
        self.overlay_control = button
        self.focus_color = focus_color
        self.configure(cursor="hand2")
        button.bind("<FocusIn>", lambda _: self._focus(True), add="+")
        button.bind("<FocusOut>", lambda _: self._focus(False), add="+")
        # The whole round card lights up under the pointer, not only the button's rectangle.
        for widget in (self, button):
            widget.bind("<Enter>", lambda _: self._hover(True), add="+")
            widget.bind("<Leave>", lambda event: self._hover(self._pointer_inside()), add="+")
        self.bind("<ButtonRelease-1>", lambda event: button.invoke()
                  if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height() else None)

    def _focus(self, focused):
        self.focused = focused
        self._paint()

    def _pointer_inside(self):
        try:
            x, y = self.winfo_pointerxy()
            left, top = self.winfo_rootx(), self.winfo_rooty()
            return left <= x < left + self.winfo_width() and top <= y < top + self.winfo_height()
        except tk.TclError:
            return False

    def _hover(self, inside):
        button = self.overlay_control
        if button is None or not button.winfo_exists():
            return
        if inside:
            if self.hovered or str(button.cget("state")) == "disabled":
                return
            try:
                hover = self._hex(button.cget("activebackground"))
            except tk.TclError:
                return
            rest = self._hex(self.fill)
            if not hover or not rest or hover == rest:
                return
            self.hovered = rest, hover
            self._recolor(rest, hover)
        elif self.hovered:
            rest, hover = self.hovered
            self.hovered = None
            self._recolor(hover, rest)

    def _recolor(self, old, new):
        """Swap the card's drawn fill, and the background of the content drawn in it, the button included: on
        Windows a Tk button shows its active colour only while pressed, so under the pointer its square stood out
        from the lit card (Fabi, 18.12.2026). self.fill keeps the resting colour."""
        stack = [self.body]
        while stack:
            widget = stack.pop()
            stack.extend(widget.winfo_children())
            # Tinted badges keep their own colour.
            if hasattr(widget, "card_backdrop_color"):
                continue
            try:
                if self._hex(widget.cget("bg")) == old:
                    widget.configure(bg=new)
            except tk.TclError:
                pass
        self._paint()

    def _paint(self):
        border = self.border
        if self.focused and self.overlay_control:
            border = self.focus_color or self.overlay_control.cget("highlightcolor")
        self.delete("surface")
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 2 * self.inset or height <= 2 * self.inset:
            self.pictures = []
            return
        edge = self.border_inset
        fill = self.hovered[1] if self.hovered else self._hex(self.fill)
        self.pictures = draw_box(self, edge, edge, width - edge, height - edge, self.radius, fill,
                                 self._hex(border), 1, tags=("surface",))
        self.tag_lower("surface")

    def _hex(self, color):
        if not color:
            return None
        if isinstance(color, str) and len(color) == 7 and color.startswith("#"):
            return color
        try:
            return "#%02x%02x%02x" % tuple(value // 257 for value in self.winfo_rgb(color))
        except tk.TclError:
            return None

    def _layout(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 2 * self.inset or height <= 2 * self.inset:
            return
        edge = self.border_inset
        self.coords(self.shape, *rounded_rect_points(edge, edge, width - edge - 1, height - edge - 1, self.radius))
        self._paint()


def _hex_color(widget, color):
    if not color:
        return None
    if isinstance(color, str) and len(color) == 7 and color.startswith("#"):
        return color
    try:
        return "#%02x%02x%02x" % tuple(value // 257 for value in widget.winfo_rgb(color))
    except tk.TclError:
        return None


class RoundBar(tk.Canvas):
    """A frame that draws a smooth rounded box behind the widgets gridded or packed into it: the tab and segment
    bars of Design C. It is their geometry master, so they stay its direct children."""

    # The box fills the whole bar, its edge on the outermost pixel (a native backdrop shades the same box).
    border_inset = 0

    def __init__(self, parent, *, bg, fill, border, radius=12, pad=3):
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0, width=1, height=1, takefocus=False)
        self.fill, self.border, self.radius, self.pad = fill, border, radius, pad
        self.pictures = []
        # A class tag, so callers that bind <Configure> to the bar itself do not replace the drawing.
        self.bindtags((str(self), "RoundBar", *self.bindtags()[1:]))
        self.bind_class("RoundBar", "<Configure>", lambda event: event.widget._paint())

    def set_colors(self, *, bg=None, fill=None, border=None):
        if bg is not None and bg != self.cget("bg"):
            self.configure(bg=bg)
        if fill is not None:
            self.fill = fill
        if border is not None:
            self.border = border
        self._paint()

    @property
    def backdrop_radius(self):
        return min(self.radius, self.winfo_height() // 2)

    def _paint(self):
        self.delete("bar")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 4 or height < 4:
            self.pictures = []
            return
        self.pictures = draw_box(self, 0, 0, width, height, min(self.radius, height // 2),
                                 _hex_color(self, self.fill), _hex_color(self, self.border), 1, tags=("bar",))
        self.tag_lower("bar")


class AutoHideScrollbar(ttk.Scrollbar):
    """A grid-managed scrollbar that only appears for overflowing content."""

    def set(self, first, last):
        super().set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.grid_remove()
        else:
            self.grid()


def smooth_image(widget, kind, *key):
    """A small antialiased picture shared by every settings control of one Tk interpreter."""
    root = widget._root()
    images = root.__dict__.setdefault("_settings_images", {})
    name = (kind, *key)
    if name not in images:
        if kind == "switch":
            width, height, track, knob, ground, on = key
            grid = switch_grid(width, height, track, knob, ground, on)
        else:
            diameter, fill, edge, ground = key
            grid = surface_grid(diameter, diameter, diameter / 2 - .5, fill, edge, ground)
        images[name] = photo(root, grid)
    return images[name]


class SettingsSwitch(tk.Frame):
    """A native checkbutton with either a state label or a descriptive row."""

    @staticmethod
    def configure_style(style, theme, family, px):
        name = "Settings.Switch.TCheckbutton"
        style.layout(name, [("Button.padding", {"sticky": "nswe", "children": [
            ("Button.focus", {"sticky": "nswe", "children": [("Button.label", {"sticky": "w"})]})
        ]})])
        style.configure(name, background=theme.control, foreground=theme.text, focuscolor=theme.accent,
                        font=(family, -px(40 / 3)), padding=(px(2), px(3)))
        style.map(name, foreground=[("disabled", mix_color(theme.text, theme.control, 0.55))],
                  background=[("disabled", theme.control), ("!disabled", theme.control)])

    def __init__(self, parent, *, variable, language, px, descriptionvariable=None, **options):
        super().__init__(parent)
        self.variable = variable
        self.language = language
        self.px = px
        self.theme = None
        self.description = None
        self.button = ttk.Checkbutton(self, variable=variable, style="Settings.Switch.TCheckbutton", **options)
        indicator_width = px(69 if descriptionvariable is None else 36)
        self.indicator = tk.Canvas(self, width=indicator_width, height=px(24), bd=0, highlightthickness=0)
        if descriptionvariable is None:
            self.indicator.pack(side="left", padx=(0, px(6)))
            self.button.pack(side="left", anchor="w")
        else:
            self.columnconfigure(0, weight=1)
            self.button.grid(row=0, column=0, sticky="w")
            self.description = tk.Label(self, textvariable=descriptionvariable, bd=0, anchor="w", justify="left")
            self.description.grid(row=1, column=0, sticky="ew", padx=px(2))
            self.description.bind("<Configure>", lambda event: self.description.configure(wraplength=event.width))
            self.indicator.grid(row=0, column=1, rowspan=2, sticky="e", padx=(px(6), 0))
        self.indicator.bind("<ButtonRelease-1>", self._click_indicator)
        self.indicator.bind("<Motion>", self._indicator_cursor)
        self.traces = [(value, value.trace_add("write", self.draw)) for value in (variable, language)]

    def _indicator_hit(self, event):
        return (not self.button.instate(("disabled",)) and
                bool(self.indicator.find_overlapping(event.x, event.y, event.x + 1, event.y + 1)))

    def _click_indicator(self, event):
        if self._indicator_hit(event):
            self.button.invoke()

    def _indicator_cursor(self, event):
        cursor = "hand2" if self._indicator_hit(event) else "arrow"
        if self.indicator.cget("cursor") != cursor:
            self.indicator.configure(cursor=cursor)

    def state(self, states):
        self.button.state(states)
        self.draw()

    def apply_theme(self, theme, family):
        self.theme, self.family = theme, family
        self.configure(bg=theme.control)
        self.indicator.configure(bg=theme.control)
        self.draw()

    def draw(self, *_):
        theme = self.theme
        if theme is None:
            return
        canvas, px = self.indicator, self.px
        enabled = bool(self.variable.get())
        disabled = self.button.instate(("disabled",))
        ground, field = theme.control, theme.field_color
        # The switch of the Build Import Interface: a smooth pill with its knob left (off) or right (on).
        # Colour direction B (Fabi, 18.12.2026): a switch that is on wears the website's blue, between the theme's
        # active and selection blue, with a light knob; off it stays grey.
        # Clearly blue since Fabi's word of 18.12.2026 ("Deutlich erkennbar von der Farbe").
        on_track = getattr(theme, "signal_color", None) or mix_color(theme.active, theme.selection_color, .5)
        track = on_track if enabled else mix_color(field, theme.text, .08)
        knob = theme.text if enabled else mix_color(theme.text, field, .45)
        status_color = theme.accent if enabled else mix_color(theme.text, ground, 0.35)
        if disabled:
            knob, track, status_color = (mix_color(color, ground, 0.55) for color in (knob, track, status_color))
        cursor = "arrow" if disabled else "hand2"
        self.button.configure(cursor=cursor)
        canvas.configure(cursor="arrow")
        canvas.delete("all")
        y = px(12)
        image = smooth_image(canvas, "switch", px(34), px(18), track, knob, ground, enabled)
        canvas.create_image(px(1), y - px(18) // 2, image=image, anchor="nw")
        if self.description is None:
            off, on = ("Off", "On") if self.language.get() == "en" else ("Aus", "Ein")
            canvas.create_text(px(42), y, text=on if enabled else off, anchor="w", fill=status_color,
                               font=(self.family, -px(12)), tags="status")

    def destroy(self):
        for value, trace in self.traces:
            value.trace_remove("write", trace)
        super().destroy()


def round_corners(widget, radius, fill, ground, edge=None, lit=None, focus=None, corners=("nw", "ne", "se", "sw")):
    """Design C for a flat widget that stays as it is: four small pictures round off its corners, over its ring.
    With lit, the corners follow the pointer's hover colour; with focus, the ring colour of a focused field. corners
    names the ones to round, the others stay square (the top and the bottom of the menu block)."""
    marks = getattr(widget, "round_marks", None)
    if marks is None:
        marks = widget.round_marks = [tk.Label(widget, bd=0, padx=0, pady=0, highlightthickness=0, takefocus=False,
                                               cursor=widget.cget("cursor")) for _ in range(4)]

        def paint(colour=None):
            colour = colour or (widget.round_lit if widget.round_hover and widget.round_lit else widget.round_fill)
            focused = widget.round_focus and widget.focus_get() is widget
            for mark, which in zip(widget.round_marks, ("nw", "ne", "se", "sw")):
                mark.image = corner(widget, widget.round_radius, colour,
                                    widget.round_focus if focused else widget.round_edge, 1, which)
                mark.configure(image=mark.image, bg=widget.round_ground)

        def hover(inside):
            widget.round_hover = inside
            paint()
            # On Windows a Tk button shows its active colour only while pressed: under the pointer the lit corners
            # stood around a grey square (Fabi, 18.12.2026). The button takes the lit colour itself.
            if widget.round_lit and isinstance(widget, tk.Button):
                try:
                    widget.configure(bg=widget.round_lit if inside else widget.round_fill)
                except tk.TclError:
                    pass

        widget.round_paint, widget.round_hover = paint, False
        widget.bind("<Enter>", lambda _e: hover(True), add="+")
        widget.bind("<Leave>", lambda _e: hover(False), add="+")
        widget.bind("<FocusIn>", lambda _e: paint(), add="+")
        widget.bind("<FocusOut>", lambda _e: paint(), add="+")
        for mark in marks:
            # A click on a corner belongs to the widget below it.
            mark.bind("<ButtonRelease-1>", lambda _e: hasattr(widget, "invoke")
                      and str(widget.cget("state")) != "disabled" and widget.invoke())
    widget.round_radius, widget.round_fill, widget.round_ground = max(2, radius), fill, ground
    widget.round_edge, widget.round_lit, widget.round_focus = edge, lit, focus
    widget.round_paint()
    for mark, (relx, rely, anchor) in zip(marks, ((0, 0, "nw"), (1, 0, "ne"), (1, 1, "se"), (0, 1, "sw"))):
        if anchor in corners:
            mark.place(relx=relx, rely=rely, anchor=anchor, bordermode="outside")
        else:
            mark.place_forget()


def square_corners(widget):
    """Take round_corners off a widget again."""
    for mark in getattr(widget, "round_marks", ()):
        mark.place_forget()


class ScrollArrows(tk.Frame):
    """Page controls for content that exceeds the available height."""

    def __init__(self, parent, view, background, accent, *, inset=4, inline=False, size=None):
        super().__init__(parent, bg=background)
        self.view = view
        self.inset = inset
        self.inline = inline
        # Design C: two round discs with a drawn chevron instead of the old ▲ ▼ font signs.
        self.size = size or max(20, round(28 * self.winfo_fpixels("1i") / 96))
        self.buttons = []
        for direction in (-1, 1):
            button = tk.Button(self, relief="flat", bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2",
                               command=lambda d=direction: self.page(d))
            button.direction, button.enabled, button.discs = direction, True, ()
            button.pack(side="left", padx=(0, max(2, self.size // 7)) if direction < 0 else 0)
            self.buttons.append(button)
        self.colors(background, accent)

    def page(self, direction):
        if self.buttons[direction > 0].enabled:
            self.view.yview_scroll(direction, "pages")

    def colors(self, background, accent):
        # The discs float over the content, so the frame takes the ground they stand on.
        ground = self.master.cget("bg") if str(self.master.cget("bg")).startswith("#") else background
        self.configure(bg=ground)
        fill = mix_color(background, accent, .1)
        for button in self.buttons:
            lit = arrow_disc(self, self.size, button.direction, fill, mix_color(background, accent, .5), accent)
            dim = arrow_disc(self, self.size, button.direction, fill, mix_color(background, accent, .18),
                             mix_color(accent, background, .62))
            button.discs = (lit, dim)
            button.configure(bg=ground, activebackground=ground, image=lit if button.enabled else dim)

    def enable(self, button, enabled):
        """A disabled Tk button stipples its picture, so a page button only dims its disc."""
        if button.enabled != enabled:
            button.enabled = enabled
            button.configure(image=button.discs[not enabled], cursor="hand2" if enabled else "arrow")

    def extent(self, first, last, *, manage=True):
        above, below = float(first) > 0.00001, float(last) < 0.99999
        if above or below:
            if manage and not self.winfo_manager():
                if self.inline:
                    self.grid(row=0, column=1, sticky="se", padx=(self.inset, 0))
                else:
                    self.place(relx=1, rely=1, x=-self.inset, y=-3, anchor="se")
            if manage:
                self.lift()
            for button, enabled in zip(self.buttons, (above, below)):
                self.enable(button, enabled)
        elif manage and self.winfo_manager():
            if self.inline:
                self.grid_remove()
            else:
                self.place_forget()


class BrassSlider(tk.Canvas):
    """Integer slider with a bevelled thumb and keyboard control."""

    def __init__(self, parent, low, high, initial, command, px):
        super().__init__(parent, width=px(140), height=px(26), bg="#151515",
                         highlightthickness=1, highlightbackground="#151515",
                         highlightcolor="#a39069", bd=0, takefocus=True, cursor="hand2")
        self.low, self.high = low, high
        self.value = initial
        self.command = command
        self.colors = ("#64573f", "#24211e", "#a68f61", "#8a7752", "#dfcca0", "#e3d5b1")
        self.px = px
        self.thumb = "diamond"
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.pick)
        self.bind("<B1-Motion>", self.pick)
        for key, delta in (("Left", -1), ("Right", 1), ("Down", -1), ("Up", 1)):
            self.bind("<" + key + ">", lambda event, d=delta: self.set(self.value + d))
        self.bind("<Home>", lambda event: self.set(self.low))
        self.bind("<End>", lambda event: self.set(self.high))

    def set(self, value, *, notify=True):
        value = max(self.low, min(self.high, round(value)))
        if self.value != value:
            self.value = value
            self.draw()
            if notify:
                self.command(value)
        return "break"

    def pick(self, event):
        self.focus_set()
        margin = self.px(9)
        width = max(1, self.winfo_width() - 2 * margin)
        self.set(self.low + (event.x - margin) * (self.high - self.low) / width)

    def apply_theme(self, theme):
        self.configure(bg=theme.panel, highlightbackground=theme.panel,
                       highlightcolor=mix_color(theme.accent, theme.panel, .35))
        # The filled part and the knob in the clear blue of the options (Fabi, 18.12.2026).
        signal = getattr(theme, "signal_color", None) or theme.accent
        self.colors = (theme.edge, theme.control, signal, theme.active, theme.accent, theme.text)
        self.ground, self.field = theme.panel, theme.field_color
        self.thumb = theme.treatment.slider_thumb
        self.draw()

    def draw(self, event=None):
        self.delete("all")
        pad = self.px(9)
        right = max(pad + 1, self.winfo_width() - pad)
        y = self.winfo_height() // 2
        x = pad + (right-pad) * (self.value-self.low) / max(1, self.high-self.low)
        edge, track, fill, handle, outline, light = self.colors
        ground = getattr(self, "ground", None)
        if ground is not None:
            # The slider of the Build Import Interface: a smooth rounded track, filled up to a round knob.
            px = self.px
            rest = mix_color(self.field, self.colors[5], .14)
            height = max(5, px(6)) | 1
            top = y - height // 2
            for start, end, color in ((pad, right, rest), (pad, x, fill)):
                if end - start >= 1:
                    self.create_rectangle(start, top, end, top + height, fill=color, outline="")
                cap = smooth_image(self, "disc", height, color, color, ground)
                self.create_image(start, y, image=cap)
            self.create_image(right, y, image=smooth_image(self, "disc", height, rest, rest, ground))
            self.create_image(x, y, image=smooth_image(self, "disc", height, fill, fill, ground))
            size = px(16) | 1
            ring = mix_color(fill, "#ffffff", .25)
            self.create_image(x, y, image=smooth_image(self, "disc", size, fill, ring, ground))
            return
        if self.thumb == "diamond":
            self.create_line(pad, y, right, y, width=self.px(7), fill=edge, capstyle="round")
            self.create_line(pad, y, right, y, width=self.px(5), fill=track, capstyle="round")
            self.create_line(pad, y, x, y, width=self.px(3), fill=fill, capstyle="round")
            w, h = self.px(5), self.px(8)
            self.create_polygon(x-w, y, x, y-h, x+w, y, x, y+h, fill=handle, outline=outline)
            self.create_polygon(x-w+1, y, x, y-h+1, x, y, fill=light, outline="")
            return

        self.create_line(pad, y, right, y, width=self.px(2), fill=edge)
        self.create_line(pad, y, x, y, width=self.px(2), fill=fill)
        w, h = self.px(5), self.px(7)
        if self.thumb == "dot":
            self.create_oval(x-w, y-w, x+w, y+w, fill=fill, outline="")
        elif self.thumb == "chamfer":
            notch = self.px(3)
            self.create_polygon(x-w, y-h+notch, x-w+notch, y-h, x+w, y-h, x+w, y+h-notch,
                                x+w-notch, y+h, x-w, y+h, fill=handle, outline=outline)
        elif self.thumb == "block":
            self.create_rectangle(x-w, y-h, x+w, y+h, fill=fill, outline="")
        elif self.thumb == "bar":
            self.create_line(x, y-h, x, y+h, fill=fill, width=self.px(3))
        elif self.thumb == "tally":
            self.create_rectangle(x-w, y-h, x+w, y+h, fill=handle, outline=outline)
            self.create_line(x, y-h+2, x, y+h-2, fill=outline)



class SettingsSearch(tk.Frame):
    """Search the current settings controls and reveal the selected result."""

    def __init__(self, parent, pages, page_names, select_page, viewport, sheet, px, normalize, aliases):
        super().__init__(parent)
        self.pages, self.page_names = pages, page_names
        self.page_actions = {}
        self.select_page = select_page
        self.viewport, self.sheet = viewport, sheet
        self.px, self.normalize = px, normalize
        self.aliases = {normalize(label): normalize(terms) for labels, terms in aliases for label in labels}
        self.matches = []
        self.on_ring = None
        self.result_limit = 5
        self.reveal_job = self.highlight_job = None
        self.query = tk.StringVar(self)
        self.field = tk.Frame(self)
        self.field.pack(fill="x")
        self.search_box = tk.Frame(self.field, bd=0, highlightthickness=1)
        self.search_box.pack(fill="x")
        self.search_box.columnconfigure(1, weight=1)
        self.focus_color = self.search_box.cget("highlightcolor")
        self.border_color = self.search_box.cget("highlightbackground")
        self.icon = tk.Label(self.search_box, bd=0)
        self.icon.grid(row=0, column=0, sticky="ns", padx=(px(8), px(6)))
        self.entry = tk.Entry(self.search_box, width=1, textvariable=self.query)
        self.entry.grid(row=0, column=1, sticky="nsew", ipady=px(4))
        self.caption = tk.Label(self.search_box, anchor="w", padx=0, bd=0)
        self.shortcut = tk.Label(self.search_box, padx=px(5), pady=px(1), bd=0)
        self.shortcut.grid(row=0, column=2, padx=px(7))
        for widget in (self.icon, self.caption, self.shortcut):
            widget.bind("<Button-1>", self.focus_search)
        self.entry.bind("<FocusIn>", self._sync_prompt)
        self.entry.bind("<FocusOut>", self._sync_prompt)
        self.result_panel = tk.Frame(self.field)
        self.result_panel.columnconfigure(0, weight=1)
        self.results = tk.Listbox(self.result_panel, height=1, activestyle="none", exportselection=False,
                                  bd=0, highlightthickness=1)
        self.results.grid(row=0, column=0, sticky="ew")
        scroll = AutoHideScrollbar(self.result_panel, orient="vertical", command=self.results.yview,
                                   style="Settings.Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.results.configure(yscrollcommand=scroll.set)
        self.results.bind("<ButtonRelease-1>", self._click_result)
        bind_wheel(self.results, self._scroll_results)
        self.outline = [tk.Frame(sheet, bd=0, highlightthickness=0) for _ in range(4)]
        self.trace = self.query.trace_add("write", self.refresh)
        for sequence, step in (("<Up>", -1), ("<Down>", 1)):
            self.entry.bind(sequence, lambda event, step=step: self._move_selection(step))
            self.results.bind(sequence, lambda event, step=step: self._move_selection(step))
        for widget in (self.entry, self.results):
            widget.bind("<Return>", self._choose)
            widget.bind("<Escape>", self._dismiss_results)
        parent.bind("<Control-f>", self.focus_search)

    def focus_search(self, _event=None):
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        return "break"

    def limit_results(self, rows):
        if rows != self.result_limit:
            self.result_limit = rows
            self.results.configure(height=min(rows, max(1, len(self.matches))))

    def set_language(self, language):
        self.english = language == "en"
        self.caption.configure(text="Search settings" if self.english else "Optionen durchsuchen")
        self.shortcut.configure(text="Ctrl+F" if self.english else "Strg+F")
        self.refresh()

    def _sync_prompt(self, _event=None):
        focused = self.focus_get() is self.entry
        if self.query.get() or focused:
            self.caption.place_forget()
        else:
            self.caption.place(in_=self.entry, relwidth=1, relheight=1)
            self.caption.lift()
        color = self.focus_color if focused else self.border_color
        # The frame counts as focused while its entry is: both ring colours follow the entry's focus.
        self.search_box.configure(highlightbackground=color, highlightcolor=color)
        if self.on_ring is not None:
            self.on_ring(color)

    def apply_theme(self, theme, family):
        font = (family, -self.px(40 / 3))
        muted = mix_color(theme.text, theme.field_color, 0.30)
        self.focus_color, self.border_color = theme.accent, theme.edge
        self.configure(bg=theme.panel)
        self.field.configure(bg=theme.panel)
        self.search_box.configure(bg=theme.field_color)
        self.search_icon = hud_icon(self.icon, "lookup", self.px(15), muted)
        self.icon.configure(image=self.search_icon, bg=theme.field_color)
        self.caption.configure(bg=theme.field_color, fg=muted, font=font)
        self.shortcut.configure(bg=theme.control, fg=muted, font=(family, -self.px(11), "bold"))
        self.result_panel.configure(bg=theme.panel)
        self.entry.configure(bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                             relief="flat", bd=0, highlightthickness=0, font=font)
        self.results.configure(bg=theme.control, fg=theme.text, selectbackground=theme.active,
                               selectforeground=theme.accent, highlightbackground=theme.edge,
                               highlightcolor=theme.accent, font=font)
        for line in self.outline:
            line.configure(bg=theme.accent)
        self._sync_prompt()

    @staticmethod
    def _label(widget):
        variable = widget.cget("textvariable")
        # Entry key bindings invoke the search trace inside a Tcl procedure.
        # Widget textvariables belong to the global scope, outside that procedure.
        return str(widget.tk.globalgetvar(variable) if variable else widget.cget("text")).strip()

    def _entries(self, parent, group=""):
        widgets = [widget for widget in parent.winfo_children()
                   if widget.winfo_manager() or isinstance(parent, FlowRow)]
        for widget in widgets:
            if isinstance(widget, SettingsSwitch):
                yield self._label(widget.button), group, widget, widget, ()
            elif isinstance(widget, (tk.Button, ttk.Button)):
                yield self._label(widget), group, widget, widget, ()
            elif isinstance(widget, tk.LabelFrame):
                heading = self.nametowidget(str(widget.cget("labelwidget")))
                title = self._label(heading)
                yield from self._entries(widget, title)
                yield title, "", heading, heading, ()
            elif isinstance(widget, (ttk.Combobox, tk.Entry, BrassSlider)):
                label = self._row_label(widget, widgets)
                choices = widget.cget("values") if isinstance(widget, ttk.Combobox) else ()
                if label is not None:
                    yield self._label(label), group, label, widget, choices
                elif group and isinstance(widget, ttk.Combobox):
                    yield group, "", widget, widget, choices
            elif isinstance(widget, tk.Frame):
                yield from self._entries(widget, group)

    @staticmethod
    def _row_label(widget, siblings):
        position = widget.grid_info()
        if not position:
            return None
        row, column = int(position["row"]), int(position["column"])
        labels = []
        for sibling in siblings:
            if isinstance(sibling, tk.Label):
                other = sibling.grid_info()
                if other and int(other["row"]) == row and int(other["column"]) < column:
                    labels.append((int(other["column"]), sibling))
        return max(labels, default=(0, None), key=lambda item: item[0])[1]

    def refresh(self, *_):
        self._sync_prompt()
        query = self.normalize(self.query.get())
        self.results.delete(0, "end")
        self.matches = []
        if not query:
            self.result_panel.pack_forget()
            return
        matches = []
        words = query.split()
        seen = set()
        for key, page in self.pages.items():
            name = self.page_names[key][self.english]
            entries = list(self._entries(page))
            if action := self.page_actions.get(key):
                entries.insert(0, (self._label(action), "", action, action, ()))
            for title, group, label, target, choices in entries:
                if not title:
                    continue
                entry = key, title, group
                if entry in seen:
                    continue
                seen.add(entry)
                normalized_title = self.normalize(title)
                title_terms = f"{normalized_title} {self.aliases.get(normalized_title, '')}"
                scope = self.normalize(" ".join((group, name, *choices)))
                if not all(word in title_terms or word in scope for word in words):
                    continue
                rank = (0 if normalized_title == query else 1 if normalized_title.startswith(query)
                        else 2 if all(word in title_terms for word in words) else 3)
                matches.append((rank, f"{name} › {title}", key, label, target))
        matches.sort(key=lambda item: item[0])
        self.matches = [match[2:] for match in matches]
        for _, summary, *_ in matches:
            self.results.insert("end", summary)
        if matches:
            self.results.selection_set(0)
        else:
            self.results.insert("end", "No settings found" if self.english else "Keine passende Option")
        self.results.configure(height=min(self.result_limit, max(1, len(matches))))
        self.result_panel.pack(fill="x", pady=(self.px(4), 0))

    def _move_selection(self, step):
        if self.matches:
            current = self.results.curselection()
            index = min(len(self.matches) - 1, max(0, (current[0] if current else 0) + step))
            self.results.selection_clear(0, "end")
            self.results.selection_set(index)
            self.results.see(index)
        return "break"

    def _click_result(self, event):
        index = self.results.nearest(event.y)
        box = self.results.bbox(index)
        if box and box[1] <= event.y < box[1] + box[3]:
            return self._choose(index=index)
        return "break"

    def _scroll_results(self, steps):
        self.results.yview_scroll(steps, "units")
        return "break"

    def _dismiss_results(self, _event):
        if self.query.get():
            self.query.set("")
            return "break"

    def _choose(self, _event=None, *, index=None):
        selected = self.results.curselection()
        index = index if index is not None else (selected[0] if selected else 0)
        if index < len(self.matches):
            key, label, target = self.matches[index]
            self.query.set("")
            self.clear_highlight()
            self.select_page(key)
            self.reveal_job = self.after_idle(lambda: self._reveal(label, target))
        return "break"

    def _reveal(self, label, target):
        self.reveal_job = None
        self.update_idletasks()
        if not target.winfo_viewable():
            return
        if target in self.page_actions.values():
            target.focus_set()
            return
        sheet_x, sheet_y = self.sheet.winfo_rootx(), self.sheet.winfo_rooty()
        pad = self.px(2)
        left = min(label.winfo_rootx(), target.winfo_rootx()) - sheet_x - pad
        top = min(label.winfo_rooty(), target.winfo_rooty()) - sheet_y - pad
        right = max(widget.winfo_rootx() + widget.winfo_width() for widget in (label, target)) - sheet_x + pad
        bottom = max(widget.winfo_rooty() + widget.winfo_height() for widget in (label, target)) - sheet_y + pad
        region = self.viewport.bbox("all")
        if region:
            y = top - (self.viewport.winfo_height() - (bottom - top)) / 2
            self.viewport.yview_moveto(y / max(1, region[3]))
        width, height = right - left, bottom - top
        for line, (x, y, w, h) in zip(self.outline, (
                (left, top, width, pad), (left, bottom-pad, width, pad),
                (left, top, pad, height), (right-pad, top, pad, height))):
            line.place(x=x, y=y, width=w, height=h)
            line.lift()
        self.highlight_job = self.after(1750, self.clear_highlight)
        self.entry.focus_set()

    def clear_highlight(self):
        if self.reveal_job is not None:
            self.after_cancel(self.reveal_job)
            self.reveal_job = None
        if self.highlight_job is not None:
            self.after_cancel(self.highlight_job)
            self.highlight_job = None
        for line in self.outline:
            if line.winfo_exists():
                line.place_forget()

    def destroy(self):
        self.clear_highlight()
        self.query.trace_remove("write", self.trace)
        super().destroy()


class SearchCategories(tk.Frame):
    """Keep category positions aligned and reserve room for the actual search results."""

    def __init__(self, parent, guide, labels, current, select, caption):
        super().__init__(parent, bg=guide.hud_bg)
        self.gap = guide._icon_pixels(3)
        self.columns = None
        theme = guide.theme
        self.buttons = []
        for index, label in enumerate(labels):
            button = guide.small_button(self, label, lambda i=index: select(i))
            button.configure(padx=guide._icon_pixels(5), pady=guide._icon_pixels(3))
            if index == current:
                button.configure(bg=theme.selection_color, fg=theme.selection_text,
                                 activebackground=theme.selection_color, activeforeground=theme.selection_text,
                                 highlightbackground=theme.accent)
            self.buttons.append(button)

        self.compact = tk.Frame(self, bg=theme.panel)
        self.compact.columnconfigure(1, weight=1)
        self.caption = tk.Label(self.compact, text=caption, bg=theme.panel, fg=theme.accent,
                                font=guide.ui_font(9, "bold"), padx=2 * self.gap)
        self.caption.grid(row=0, column=0)
        self.picker = ttk.Combobox(self.compact, values=labels, state="readonly", width=1,
                                   font=guide.ui_font(9, "bold"), style="Atlas.TCombobox")
        if current is not None:
            self.picker.current(current)
        self.picker.bind("<<ComboboxSelected>>", lambda event: select(self.picker.current()))
        self.picker.grid(row=0, column=1, sticky="ew")
        self.picker_fonts = []
        for points in range(9, 4, -1):
            font = guide.ui_font(points, "bold")
            self.picker_fonts.append((font, max(font.measure(label) for label in labels)))
        self.picker_inset = self.picker.winfo_reqwidth() - guide.ui_font(9, "bold").measure("0") + self.gap

    def fit(self, width, body_height):
        widths = [b.winfo_reqwidth() for b in self.buttons]
        row_height = max(b.winfo_reqheight() for b in self.buttons)
        count = len(widths)
        columns = 0
        for candidate in (8, 4, 2):
            if candidate > count:
                continue
            # The longest label sets its column's minimum across all rows.
            needed = sum(max(widths[i::candidate]) for i in range(candidate)) + (candidate - 1) * self.gap
            rows = (count + candidate - 1) // candidate
            # Allow for the search action and at least three lines below the filters.
            if needed <= width and (rows + 4) * row_height + rows * self.gap <= body_height:
                columns = candidate
                break
        if not columns:
            room = width - self.picker_inset
            if self.caption.winfo_reqwidth() + self.picker_fonts[0][1] <= room:
                if not self.caption.winfo_manager():
                    self.caption.grid()
                room -= self.caption.winfo_reqwidth()
            elif self.caption.winfo_manager():
                self.caption.grid_remove()
            font = next((font for font, needed in self.picker_fonts if needed <= room), self.picker_fonts[-1][0])
            if str(self.picker.cget("font")) != str(font):
                self.picker.configure(font=font)
        if columns == self.columns:
            return
        for col in range(self.columns or 0):
            self.columnconfigure(col, weight=0)
        self.columns = columns
        if not columns:
            for button in self.buttons:
                button.grid_remove()
            self.compact.grid(row=0, column=0, sticky="ew")
            self.columnconfigure(0, weight=1)
            return
        self.compact.grid_remove()
        for col in range(columns):
            self.columnconfigure(col, weight=1)
        for index, button in enumerate(self.buttons):
            row, col = divmod(index, columns)
            button.grid(row=row, column=col, sticky="nsew",
                        padx=(0, self.gap if col + 1 < columns else 0), pady=(self.gap if row else 0, 0))


class FlowRow(tk.Frame):
    """Wrap controls within the width already assigned by the surrounding pane."""

    def __init__(self, parent, *, bg, gap=4, distribute=False, max_columns=None, balance=False):
        super().__init__(parent, bg=bg, height=1)
        self.distribute = distribute
        self.max_columns = max_columns
        self.balance = balance
        self.gap = gap
        self.pending = None
        self.bind("<Configure>", self.reflow)

    def reflow(self, event=None):
        if self.pending is None:
            self.pending = self.after_idle(self._layout)

    def _layout(self):
        self.pending = None
        available = self.winfo_width()
        if available <= 1:
            return
        # A card's faint backdrop (poe2_area_backdrop) lies under the row's own children, not in its flow.
        children = [child for child in self.winfo_children() if not getattr(child, "backdrop_part", False)]
        # A child drawn to the size of its font (a patch badge) draws itself again once the font changed size; its
        # new width counts once Tk passed it on, so the row lays itself out again then.
        refitted = [fit() for child in children if callable(fit := getattr(child, "fit_font", None))]
        if any(refitted):
            self.reflow()
        if self.distribute and children:
            minimum = max(child.winfo_reqwidth() for child in children)
            columns = max(1, min(len(children), self.max_columns or len(children),
                                 (available + self.gap) // (minimum + self.gap)))
            if self.balance:
                rows = (len(children) + columns - 1) // columns
                columns = (len(children) + rows - 1) // rows
            height = max(child.winfo_reqheight() for child in children)
            for start in range(0, len(children), columns):
                row = children[start:start+columns]
                cells = columns if self.max_columns else len(row)
                usable = available - self.gap * (cells-1)
                for i, child in enumerate(row):
                    left = i * usable // cells
                    right = (i+1) * usable // cells
                    child.place(x=left+i*self.gap, y=(start//columns)*(height+self.gap),
                                width=right-left, height=height)
            total = ((len(children)-1)//columns+1)*(height+self.gap)-self.gap
            if int(self.cget("height")) != total:
                self.configure(height=total)
            return
        x = y = row_height = 0
        for child in children:
            width = min(available, child.winfo_reqwidth())
            height = child.winfo_reqheight()
            if x and x + width > available:
                x = 0
                y += row_height + self.gap
                row_height = 0
            child.place(x=x, y=y, width=width, height=height)
            x += width + self.gap
            row_height = max(row_height, height)
        height = max(1, y + row_height)
        if int(self.cget("height")) != height:
            self.configure(height=height)

    def destroy(self):
        self.unbind("<Configure>")
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        super().destroy()


class AttributeGradientButton(ttk.Button):
    """A native button whose background blends the class's two attribute colors."""

    def __init__(self, parent, label, action, *, key, colors, surface, ink, font, padding, wraplength):
        self.style_name = f"ClassTile{key}.TButton"
        self.style = ttk.Style(parent)
        root = parent._root()
        if not hasattr(root, "class_tile_backgrounds"):
            root.class_tile_backgrounds = {}
        if key not in root.class_tile_backgrounds:
            image = tk.PhotoImage(master=root, width=2, height=2)
            root.class_tile_backgrounds[key] = image
            element = f"ClassTile{key}.background"
            self.style.element_create(element, "image", image, width=2, height=2, sticky="nsew")
            label_element = ("Button.label", {"sticky": "nsew"})
            padded = ("Button.padding", {"sticky": "nsew", "children": [label_element]})
            focus = ("Button.focus", {"sticky": "nsew", "children": [padded]})
            self.style.layout(self.style_name, [(element, {"sticky": "nsew", "children": [focus]})])
        self.background_image = root.class_tile_backgrounds[key]
        self.style.configure(self.style_name, width=0, anchor="w", padding=padding, font=font,
                             foreground=ink, focuscolor=ink, wraplength=wraplength)
        super().__init__(parent, text=label, command=action, style=self.style_name, cursor="hand2", compound="left")
        self.fill_stops = tuple(mix_color(surface, color, .28) for color in colors)
        self.bind("<Configure>", self._paint)

    def set_wraplength(self, width):
        if int(self.style.lookup(self.style_name, "wraplength")) != width:
            self.style.configure(self.style_name, wraplength=width)

    def _paint(self, event):
        width, height = event.width, event.height
        image = self.background_image
        signature = width, height, self.fill_stops
        if getattr(image, "gradient_signature", None) == signature:
            return
        image.configure(width=width, height=height)
        steps = 64
        fill = [mix_color(*self.fill_stops, i / steps) for i in range(steps + 1)]
        horizontal = [x * steps / (2 * max(1, width - 1)) for x in range(width)]
        rows = []
        for y in range(height):
            vertical = y * steps / (2 * max(1, height - 1))
            colors = [fill[round(x + vertical)] for x in horizontal]
            rows.append("{" + " ".join(colors) + "}")
        image.put(" ".join(rows))
        image.gradient_signature = signature


def children_in_view(widget, top, bottom):
    """The children of widget that can reach into the screen rows top to bottom.

    A frame marked stacked_rows packs all its children one below the other, such as the map index with its 124 maps.
    Its rows in view are found by halving instead of asking every row where it is: the click areas and the card
    shades walk the page after each wheel notch, and the many rows out of view cost more than the notch itself
    (Fabi, 19.12.2026: the map index lagged while scrolling). Before the packer has placed every row, all children
    count as before."""
    if not getattr(widget, "stacked_rows", False):
        return widget.winfo_children()
    rows = widget.pack_slaves()
    if not rows or rows[0].winfo_height() <= 1 or rows[-1].winfo_height() <= 1:
        return widget.winfo_children()
    origin = widget.winfo_rooty()
    low, high = 0, len(rows)
    while low < high:
        # The first row that ends below top.
        middle = (low + high) // 2
        row = rows[middle]
        if origin + row.winfo_y() + row.winfo_height() <= top:
            low = middle + 1
        else:
            high = middle
    shown = []
    for row in rows[low:]:
        if origin + row.winfo_y() >= bottom:
            break
        shown.append(row)
    return shown


class ClickTargets:
    ALPHA = 1
    FILL = "#020202"  # Different from the Windows color key (#010101).

    def __init__(self, guide, *, locked_controls=()):
        self.guide = guide
        self.locked_controls = locked_controls
        self.native = guide.app.native
        self.window = tk.Toplevel(guide.window, bg=guide.hud_bg)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        # Set Tk's opacity before the window can map or recreate its native wrapper.
        self.window.attributes("-alpha", self.ALPHA / 255)
        self.canvas = tk.Canvas(self.window, bg=guide.hud_bg, bd=0, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<MouseWheel>", guide.scroll_guide)
        self.pressed = None
        self.dragging_header = False
        self.targets = {}
        self.signature = None
        self.native_handle = None
        self.pending = None
        self.enabled = False
        self.window.bind("<Map>", self._mapped, add="+")

    def show(self):
        self.enabled = True
        # Applying the guide's click mode raises its window. Put the targets
        # back above it even if the button geometry stayed the same.
        self.native_handle = None
        self.sync()

    def _mapped(self, event):
        if event.widget is self.window:
            self.native_handle = None
            self.schedule()

    def hide(self):
        self.enabled = False
        if self.pending:
            self.window.after_cancel(self.pending)
            self.pending = None
        self.pressed = None
        self.dragging_header = False
        self.signature = None
        self.native_handle = None
        self.window.withdraw()

    def schedule(self):
        if self.enabled and not self.pending:
            self.pending = self.window.after_idle(self.sync)

    @staticmethod
    def _size(widget):
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        return x, y, x + widget.winfo_width(), y + widget.winfo_height()

    @staticmethod
    def _enabled(widget):
        """A frame or toplevel made clickable with an invoke() of its own, such as a ticked row of the campaign
        book, has no state: without this the search for hit areas failed, the lock could not lock the HUD and fell
        back to unlocked (Fabi, 18.12.2026: "Ich sehe gar keinen Unterschied, wenn ich draufklicke")."""
        try:
            return str(widget.cget("state")) != "disabled"
        except tk.TclError:
            return True

    def _widgets(self, widget, clip):
        if not widget.winfo_ismapped():
            return
        a, b, c, d = self._size(widget)
        rect = max(a, clip[0]), max(b, clip[1]), min(c, clip[2]), min(d, clip[3])
        if rect[0] >= rect[2] or rect[1] >= rect[3]:
            return
        control = getattr(widget, "overlay_control", None)
        if control is not None and control.winfo_ismapped() and self._enabled(control):
            # A clickable card answers as a whole, but what it holds and answers itself lies above it, as in Tk:
            # links and buttons in an opened fold card only folded the card in the game (19.12.2026).
            yield control, rect
            for child in children_in_view(widget, rect[1], rect[3]):
                yield from (hit for hit in self._widgets(child, rect) if hit[0] is not control)
            return
        interactive = (isinstance(widget, (tk.Button, ttk.Button, ttk.Combobox))
                       or callable(getattr(widget, "invoke", None))
                       or callable(getattr(widget, "overlay_pointer", None)))
        if interactive and self._enabled(widget):
            yield widget, rect
        elif getattr(widget, "inline_links", False):
            for left, top, right, bottom, _ in getattr(widget, "link_boxes", ()):
                area = (max(rect[0], a + int(left)), max(rect[1], b + int(top)),
                        min(rect[2], a + int(right)), min(rect[3], b + int(bottom)))
                if area[0] < area[2] and area[1] < area[3]:
                    yield widget, area
        else:
            if self._bound(widget):
                yield widget, rect
            for child in children_in_view(widget, rect[1], rect[3]):
                yield from self._widgets(child, rect)

    @staticmethod
    def _bound(widget):
        """A widget that shows the hand and answers a click through its own binding, such as a skill slot or a gem row
        of the build page. The game's click window passes it the click as Tk would."""
        if hasattr(widget, "link_boxes") or isinstance(widget, (tk.Button, ttk.Button)) or callable(
                getattr(widget, "invoke", None)):
            return False  # texts show the hand over their links only; buttons answer through invoke()
        try:
            if str(widget.cget("cursor")) != "hand2":
                return False
        except tk.TclError:
            return False
        return "<ButtonRelease-1>" in widget.bind()

    def _clickable_widgets(self, clip):
        if self.guide.app.locked_mouse_passthrough:
            for button in self.locked_controls:
                if button.winfo_viewable():
                    yield from self._widgets(button, clip)
        else:
            yield from self._widgets(self.guide.shell, clip)

    def sync(self):
        self.pending = None
        if not self.enabled or not self.guide.window.winfo_ismapped():
            return
        if not self.window.winfo_viewable():
            self.window.deiconify()
            if not self.window.winfo_viewable():
                return  # <Map> schedules another pass once the native window exists.
        handle = self.native.hwnd(self.window)
        if handle != self.native_handle:
            # Apply the colour key and input style to the mapped wrapper. Tk
            # can recreate it after deiconify or when reconfiguring the HUD.
            self.native.set_click_mode(self.window, False, no_activate=True, alpha=self.ALPHA, owner=self.guide.window)
            self.native_handle = handle
            self.signature = None
        x, y, right, bottom = self._size(self.guide.window)
        rectangles = tuple(self._clickable_widgets((x, y, right, bottom)))
        if not self.guide.app.click_through:
            rectangles = ((self.guide.header, self._size(self.guide.header)), *rectangles)
        dialog = self.guide.lookup_dialog or self.guide.app.welcome or self.guide.app.settings
        mask = self._size(dialog) if dialog and dialog.winfo_ismapped() else None
        signature = x, y, right, bottom, rectangles, mask
        previous = self.signature
        if signature == previous:
            return
        if previous is not None and signature[:4] == previous[:4] and mask == previous[5] and (
                tuple(rect for _, rect in rectangles) == tuple(rect for _, rect in previous[4])):
            # A refreshed page can replace the widgets while keeping the same hit areas.
            self.targets = dict(zip(self.targets, (widget for widget, _ in rectangles)))
            self.signature = signature
            return
        if previous is None or signature[:4] != previous[:4]:
            self.native.place(handle, x, y, right - x, bottom - y)
        self.canvas.delete("all")
        self.targets.clear()
        for widget, (a, b, c, d) in rectangles:
            item = self.canvas.create_rectangle(a-x, b-y, c-x, d-y, fill=self.FILL, outline="")
            self.targets[item] = widget
        if mask:
            a, b, c, d = mask
            self.canvas.create_rectangle(a-x, b-y, c-x, d-y, fill=self.guide.hud_bg, outline="")
        self.signature = signature

    def _at(self, event):
        for item in reversed(self.canvas.find_overlapping(event.x, event.y, event.x + 1, event.y + 1)):
            if item in self.targets:
                return self.targets[item]
        return None

    def _press(self, event):
        self.pressed = self._at(event)
        if self.pressed is not None and not self.guide.app.click_through:
            # The Windows click window does not activate the Tk guide by itself.
            window = self.guide.window
            focused = window.focus_get()
            if focused is None or focused.winfo_toplevel() is not window:
                window.focus_force()
        self.dragging_header = self.pressed is self.guide.header
        if self.dragging_header:
            self.guide._begin_gesture("move", event)
        elif self.pressed is not None and hasattr(self.pressed, "overlay_pointer"):
            self.pressed.overlay_pointer("press", event)

    def _drag(self, event):
        if self.dragging_header:
            self.guide._move_gesture(event)
        elif self.pressed is not None and self.pressed.winfo_exists() and hasattr(self.pressed, "overlay_pointer"):
            self.pressed.overlay_pointer("motion", event)

    def _release(self, event):
        widget, self.pressed = self.pressed, None
        if self.dragging_header:
            self.dragging_header = False
            self.guide._finish_gesture()
            return
        if widget is not None and widget.winfo_exists() and hasattr(widget, "overlay_pointer"):
            widget.overlay_pointer("release", event)
        elif widget is not None and widget == self._at(event) and widget.winfo_exists():
            if getattr(widget, "inline_links", False) or self._bound(widget):
                widget.event_generate("<ButtonRelease-1>", x=event.x_root - widget.winfo_rootx(),
                                      y=event.y_root - widget.winfo_rooty())
            elif isinstance(widget, ttk.Combobox):
                widget.tk.call("ttk::combobox::Post", str(widget))
            else:
                widget.invoke()


class BackgroundMirror:
    """Linux: shows the guide with a see-through background through the backend's ARGB mirror.

    The backend copies the guide's picture into an ARGB window after layout changes and every
    300 ms (timers, tooltips, redraws); it only uploads pixels that changed. On any error the
    mirror is removed and the guide shows itself again with its normal, opaque background.
    """

    INTERVAL = 300

    def __init__(self, guide):
        self.guide = guide
        self.native = guide.app.native
        self.window = guide.window
        self.pending = None
        self.heartbeat = None
        self.stopped = False

    def schedule(self):
        if self.pending is None and not self.stopped:
            self.pending = self.window.after(40, self._sync_when_idle)

    def _sync_when_idle(self):
        # Copy after the redraws Tk has already queued. Flushing them with update_idletasks would
        # also run layout callbacks, and a layout that does not settle would block the event loop.
        self.pending = self.window.after_idle(self.sync)

    def sync(self):
        self.pending = None
        if self.heartbeat is not None:
            self.window.after_cancel(self.heartbeat)
            self.heartbeat = None
        if self.stopped:
            return
        try:
            if self.window.winfo_viewable():
                app = self.guide.app
                self.native.mirror_update(self.window, app.overlay_alpha(), app.translucent_colors())
            else:
                self.native.mirror_hide(self.window)
        except Exception:
            logging.exception("Durchsichtiger Hintergrund abgeschaltet, HUD wird deckend angezeigt.")
            self.close()
            return
        self.heartbeat = self.window.after(self.INTERVAL, self.schedule)

    def hide(self):
        try:
            self.native.mirror_hide(self.window)
        except Exception:
            logging.exception("Spiegelfenster konnte nicht ausgeblendet werden.")

    def close(self):
        self.stopped = True
        for job in (self.pending, self.heartbeat):
            if job is not None:
                self.window.after_cancel(job)
        self.pending = self.heartbeat = None
        try:
            self.native.mirror_close(self.window, self.guide.app.overlay_alpha())
        except Exception:
            logging.exception("Spiegelfenster konnte nicht entfernt werden.")


class InputRegion(ClickTargets):
    """Click-through without a colour key (X11): the guide itself only takes input on its buttons.

    Shares the button search with ClickTargets but needs no extra window. The backend's
    ``set_input_region`` receives rectangles relative to the guide window, or ``None`` when
    the whole guide should take mouse input (edit mode).
    """

    def __init__(self, guide, *, locked_controls=()):
        self.guide = guide
        self.locked_controls = locked_controls
        self.native = guide.app.native
        self.window = guide.window
        self.signature = None
        self.pending = None
        self.enabled = False

    def show(self):
        # set_click_mode may just have reset the region, so apply it again.
        self.signature = "stale"
        self.enabled = True
        self.sync()

    def schedule(self):
        app = self.guide.app
        if not self.enabled and app.visible and app.current is self.guide and self.window.winfo_viewable():
            # The guide maps after enter() set the click mode: activate the region now.
            self.guide._sync_click_mode()
            return
        super().schedule()

    def hide(self):
        self.enabled = False
        if self.pending:
            self.window.after_cancel(self.pending)
            self.pending = None
        if self.signature is not None and self.window.winfo_exists():
            self.native.set_input_region(self.window, None)
        self.signature = None

    @staticmethod
    def relative(rectangles, origin):
        x, y = origin
        return tuple((a - x, b - y, c - x, d - y) for a, b, c, d in rectangles)

    def sync(self):
        self.pending = None
        if not self.enabled or not self.window.winfo_ismapped():
            return
        if self.guide.app.click_through:
            x, y, right, bottom = self._size(self.window)
            buttons = (rect for _, rect in self._clickable_widgets((x, y, right, bottom)))
            region = self.relative(buttons, (x, y))
        else:
            region = None
        # Tk may create the outer window only when it first maps: apply again if it changes.
        signature = self.window.wm_frame(), region
        if signature != self.signature:
            self.native.set_input_region(self.window, region)
            self.signature = signature
