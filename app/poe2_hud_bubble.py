"""The HUD folded into a round Runbook button: a click on the brand in the header folds it, a click on the button
opens it again in its old size and place (StandaloneOverlay.set_hud_minimized). A drag moves the button anywhere;
the HUD folds into it at that place from then on (StandaloneOverlay.hud_bubble_moved).

The button always takes clicks, also while the HUD is locked for play. Its corners are see-through where the
platform allows it: Windows through the HUD's colour key, Linux through the backend's ARGB mirror (XWayland draws
no window shapes). Without either it shows as a small square in the header colour.

The button is one picture with smoothed edges, drawn here: Tk's canvas draws circles without anti-aliasing, and
the brand comes from its full-size artwork, shrunk by area instead of blurred from the nearest stored size. A colour
key knows no half-transparent pixels, so a dark rim closes the circle (it reads as the edge on the game's dark
ground); the Linux mirror gets the rim's soft edge in a few alpha steps.
"""

from functools import lru_cache
import logging
import math
import struct
import tkinter as tk
import zlib

from poe2_build_art import _png
from poe2_overlay_base import BRAND_IMAGES, TRANSPARENT
from poe2_overlay_version import APP_NAME

DIAMETER = 46  # logical pixels, scaled like the HUD
ICON = 30
RING = 2
RIM = 1  # dark edge around the ring
GROOVE = .75  # dark line between the ring and the inside
DRAG_START = 4  # logical pixels a press moves before it becomes a drag
BRAND_SOURCE = BRAND_IMAGES / "buildschmiede-runbook.png"
# Linux mirror: key colours (never 0xFF, not TRANSPARENT) for edge pixels a quarter, half and three quarters inside.
EDGE_KEYS = ((2, 1, 1), (3, 1, 1), (4, 1, 1))
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


def read_png(path):
    """(width, height, RGBA bytes) of an 8-bit RGBA PNG without interlacing, the format of the brand artwork."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Kein PNG")
    position, compressed, header = 8, bytearray(), None
    while position + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, position)
        chunk = data[position + 8:position + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            compressed += chunk
        elif kind == b"IEND":
            break
        position += 12 + length
    if header is None or header[2:] != (8, 6, 0, 0, 0):
        raise ValueError("Nur 8-Bit-RGBA ohne Zeilensprung")
    width, height = header[:2]
    stride = width * 4
    raw = zlib.decompress(bytes(compressed))
    if len(raw) != height * (stride + 1):
        raise ValueError("PNG-Daten unvollständig")
    pixels = bytearray(height * stride)
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind = raw[start]
        line = bytearray(raw[start + 1:start + 1 + stride])
        if kind == 1:
            for i in range(4, stride):
                line[i] = (line[i] + line[i - 4]) & 255
        elif kind == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, previous))
        elif kind == 3:
            for i in range(stride):
                line[i] = (line[i] + ((line[i - 4] if i >= 4 else 0) + previous[i]) // 2) & 255
        elif kind == 4:
            for i in range(stride):
                a, b = (line[i - 4] if i >= 4 else 0), previous[i]
                c = previous[i - 4] if i >= 4 else 0
                guess = a + b - c
                pa, pb, pc = abs(guess - a), abs(guess - b), abs(guess - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif kind:
            raise ValueError(f"Unbekannter PNG-Filter {kind}")
        pixels[y * stride:(y + 1) * stride] = line
        previous = line
    return width, height, bytes(pixels)


def _area_weights(source, target):
    """For each target pixel the source pixels it covers, with their share of it."""
    scale = source / target
    rows = []
    for index in range(target):
        start, end = index * scale, (index + 1) * scale
        row, pixel = [], int(start)
        while pixel < min(end, source):
            share = min(end, pixel + 1) - max(start, pixel)
            if share > 1e-9:
                row.append((pixel, share / scale))
            pixel += 1
        rows.append(row)
    return rows


def scale_area(width, height, pixels, size):
    """RGBA pixels (as read_png gives them) shrunk to a size x size square by averaging the area each new pixel covers, with premultiplied
    alpha: sharp, where bilinear filtering blurs. Premultiplied (r, g, b, a) floats, a from 0 to 1."""
    columns, rows = _area_weights(width, size), _area_weights(height, size)
    premultiplied = []
    for index in range(0, len(pixels), 4):
        alpha = pixels[index + 3] / 255
        premultiplied.append((pixels[index] * alpha, pixels[index + 1] * alpha, pixels[index + 2] * alpha, alpha))
    across = []
    for y in range(height):
        line = premultiplied[y * width:(y + 1) * width]
        for row in columns:
            r = g = b = a = 0.0
            for x, share in row:
                pr, pg, pb, pa = line[x]
                r += pr * share
                g += pg * share
                b += pb * share
                a += pa * share
            across.append((r, g, b, a))
    result = []
    for row in rows:
        for x in range(size):
            r = g = b = a = 0.0
            for y, share in row:
                pr, pg, pb, pa = across[y * size + x]
                r += pr * share
                g += pg * share
                b += pb * share
                a += pa * share
            result.append((r, g, b, min(1.0, a)))
    return result


@lru_cache(maxsize=4)
def brand_icon(size):
    """The Runbook brand at size x size, premultiplied; None without its artwork."""
    try:
        return tuple(scale_area(*read_png(BRAND_SOURCE), size))
    except (OSError, ValueError, zlib.error, struct.error):
        logging.exception("Runbook-Knopf: Markenbild nicht lesbar, das kleine Symbol springt ein.")
        return None


def _rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{round(channel):02x}" for channel in rgb)


def _mix(first, second, share):
    return tuple(a + (b - a) * share for a, b in zip(first, second))


def _cover(radius, distance):
    """Share of a pixel inside a circle, from its centre's distance to the circle's centre."""
    return min(1.0, max(0.0, radius - distance + .5))


@lru_cache(maxsize=8)
def button_pixels(size, scale, fill, accent, rim, icon_size, with_icon=True):
    """(r, g, b, cover) per pixel of the round button, cover the share inside the circle: a dark rim, a metal ring
    lit from above, a dark groove and the inside with the brand."""
    fill, accent, rim = _rgb(fill), _rgb(accent), _rgb(rim)
    outer = size / 2
    ring_out = outer - max(1.0, RIM * scale)
    ring_in = ring_out - max(1.5, RING * scale)
    inside = ring_in - max(.75, GROOVE * scale)
    icon = brand_icon(icon_size) if with_icon else None
    offset = (size - icon_size) // 2
    ring_top, ring_bottom = _mix(accent, WHITE, .3), _mix(accent, BLACK, .35)
    fill_top, fill_bottom = _mix(fill, WHITE, .08), _mix(fill, BLACK, .25)
    pixels = []
    for y in range(size):
        light = (y + .5) / size
        ring = _mix(ring_top, accent, light * 2) if light < .5 else _mix(accent, ring_bottom, light * 2 - 1)
        ground = _mix(fill_top, fill_bottom, light)
        for x in range(size):
            distance = math.hypot(x + .5 - outer, y + .5 - outer)
            color = _mix(rim, ring, _cover(ring_out, distance))
            color = _mix(color, rim, _cover(ring_in, distance))
            color = _mix(color, ground, _cover(inside, distance))
            if icon is not None and 0 <= x - offset < icon_size and 0 <= y - offset < icon_size:
                r, g, b, a = icon[(y - offset) * icon_size + x - offset]
                if a:
                    color = (color[0] * (1 - a) + r, color[1] * (1 - a) + g, color[2] * (1 - a) + b)
            pixels.append((*color, _cover(outer, distance)))
    return tuple(pixels)


def edge_alphas(rim):
    """Linux mirror: the key colours of the soft edge and the rim colour with their alpha (translucent)."""
    rgb = tuple(round(channel) for channel in _rgb(rim))
    return {key: (rgb, round(255 * (step + 1) / (len(EDGE_KEYS) + 1))) for step, key in enumerate(EDGE_KEYS)}


def button_rgba(pixels, mode, ground="#000000"):
    """RGBA bytes of the button. mode "key" (Windows colour key): pixels at least half inside are solid, the others
    stay empty for TRANSPARENT; "mirror" (Linux): the edge in EDGE_KEYS steps; "solid": over the ground colour."""
    reserved = {(1, 1, 1), *EDGE_KEYS}
    steps = len(EDGE_KEYS) + 1
    ground = _rgb(ground)
    result = bytearray(len(pixels) * 4)
    for index, (r, g, b, cover) in enumerate(pixels):
        if mode == "solid":
            color = tuple(round(channel) for channel in _mix(ground, (r, g, b), cover))
        else:
            step = round(cover * steps) if mode == "mirror" else steps if cover >= .5 else 0
            if not step:
                continue
            if step < steps:
                result[index * 4:index * 4 + 4] = bytes((*EDGE_KEYS[step - 1], 255))
                continue
            color = (round(r), round(g), round(b))
            if color in reserved:
                color = (color[0], color[1] + 1, color[2])
        result[index * 4:index * 4 + 4] = bytes((*color, 255))
    return bytes(result)


class HudBubble:
    def __init__(self, app):
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.window.withdraw()
        self.window.title(f"Runbook – {APP_NAME}")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.window, bd=0, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", lambda _: app.show_runbook_window())
        self.canvas.bind("<Enter>", lambda _: self._hover(True))
        self.canvas.bind("<Leave>", lambda _: self._hover(False))
        self.window.bind("<Map>", self._mapped, add="+")
        self.visible = False
        self.position = None
        self.size = 0
        self.image = None
        self.native_handle = None
        self.mirror_job = None
        self.mirror_off = False  # the mirror failed once: an opaque button from then on
        self.hovered = False
        self.press = None  # (x_root, y_root, x, y) of the pointer and the button when the left button went down
        self.dragging = False
        self.translucent = {}  # Linux mirror: the soft edge's key colours, see edge_alphas
        self.images = {}
        self.brand = None  # the small brand symbol when the artwork is missing

    @property
    def native(self):
        return self.app.native

    @property
    def see_through(self):
        """True when the corners around the circle let the game show through."""
        return bool(self.native and (self.app.color_key or self.mirrored))

    @property
    def mirrored(self):
        native = self.native
        return bool(native and not self.app.color_key and not self.mirror_off
                    and getattr(native, "transparent_background", False))

    def draw(self):
        theme, layout = self.app.theme, self.app.current.layout
        size = self.size = layout.px(DIAMETER)
        mode = "mirror" if self.mirrored else "key" if self.see_through else "solid"
        background = TRANSPARENT if self.see_through else theme.control
        self.window.configure(bg=background)
        self.canvas.configure(bg=background, width=size, height=size)
        self.canvas.delete("all")
        fill = theme.active if self.hovered else theme.control
        rim = _hex(_mix(_rgb(theme.panel), BLACK, .45))
        icon = layout.px(ICON)
        with_icon = brand_icon(icon) is not None
        key = size, layout.px(100) / 100, fill, theme.accent, rim, icon, with_icon, mode, theme.control
        if key not in self.images:
            pixels = button_pixels(*key[:7])
            self.images[key] = tk.PhotoImage(master=self.window, data=_png(button_rgba(pixels, mode, theme.control),
                                                                            size), format="png")
        self.image = self.images[key]
        self.canvas.create_image(0, 0, image=self.image, anchor="nw")
        if not with_icon:
            self.brand = self.app.brand_mark(icon)
            self.canvas.create_image(size // 2, size // 2, image=self.brand)
        self.translucent = edge_alphas(rim) if mode == "mirror" else {}
        self._schedule_mirror()

    def _hover(self, hovered):
        if hovered != self.hovered:
            self.hovered = hovered
            if self.visible:
                self.draw()

    def place(self, x, y):
        """Top left corner at x, y, kept on the screen it belongs to."""
        size = self.size or self.app.current.layout.px(DIAMETER)
        native = self.native
        work = None
        if native:
            try:
                work = native.work_area(rect=(x, y, x + size, y + size))
            except (OSError, ValueError, AttributeError):
                work = None
        left, top, right, bottom = work or (0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight())
        x = max(left, min(int(x), right - size))
        y = max(top, min(int(y), bottom - size))
        self.position = x, y
        self.window.geometry(f"{size}x{size}+{x}+{y}")
        return self.position

    def show(self, position):
        self.draw()
        self.place(*position)
        if not self.visible:
            self.visible = True
            self.window.deiconify()
        self.window.lift()
        self._sync_native()

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        self.hovered = False
        self.press = None
        self.dragging = False
        self._cancel_mirror()
        if self.mirrored:
            try:
                self.native.mirror_hide(self.window)
            except Exception:
                logging.exception("Spiegelbild des Runbook-Knopfs konnte nicht ausgeblendet werden.")
        self.window.withdraw()

    def close(self):
        self.hide()
        if self.mirrored:
            try:
                self.native.mirror_close(self.window)
            except Exception:
                logging.exception("Spiegelbild des Runbook-Knopfs konnte nicht entfernt werden.")
        self.window.destroy()

    def _press(self, event):
        self.press = (event.x_root, event.y_root, *(self.position or (self.window.winfo_rootx(),
                                                                       self.window.winfo_rooty())))
        self.dragging = False
        return "break"

    def _drag(self, event):
        """Past a few pixels the press becomes a drag: the button follows the pointer, kept on the screen."""
        if self.press is None:
            return "break"
        start_x, start_y, x, y = self.press
        moved_x, moved_y = event.x_root - start_x, event.y_root - start_y
        if not self.dragging:
            if max(abs(moved_x), abs(moved_y)) < self.app.current.layout.px(DRAG_START):
                return "break"
            self.dragging = True
            self.canvas.configure(cursor="fleur")
        self.place(x + moved_x, y + moved_y)
        self._schedule_mirror()
        return "break"

    def _release(self, event):
        dragged = self.dragging
        self.press = None
        self.dragging = False
        if dragged:
            self.canvas.configure(cursor="hand2")
            self.app.hud_bubble_moved(self.position)
        elif 0 <= event.x < self.canvas.winfo_width() and 0 <= event.y < self.canvas.winfo_height():
            self.app.set_hud_minimized(None)
        return "break"

    def _mapped(self, event):
        if event.widget is self.window and self.visible:
            self._sync_native()

    def _sync_native(self):
        """Windows: colour key and topmost without taking the focus from the game. Tk can make a new wrapper when
        the window maps again, so the style follows the handle."""
        native = self.native
        if not native or not self.window.winfo_ismapped():
            return
        if self.app.color_key:
            try:
                handle = native.hwnd(self.window)
                if handle != self.native_handle:
                    native.set_click_mode(self.window, False, no_activate=True)
                    self.native_handle = handle
            except (OSError, tk.TclError):
                logging.exception("Runbook-Knopf: Farbschlüssel konnte nicht gesetzt werden.")
        self._schedule_mirror()

    def _schedule_mirror(self):
        if self.mirrored and self.visible and self.mirror_job is None:
            # After the redraws Tk has queued, like BackgroundMirror.
            self.mirror_job = self.window.after(40, lambda: self.window.after_idle(self._mirror))

    def _cancel_mirror(self):
        if self.mirror_job is not None:
            self.window.after_cancel(self.mirror_job)
            self.mirror_job = None

    def _mirror(self):
        self.mirror_job = None
        if not (self.visible and self.window.winfo_viewable()):
            return
        try:
            self.native.mirror_update(self.window, 255, translucent=self.translucent)
        except Exception:
            # Opaque again: the button stays usable as a small square.
            logging.exception("Runbook-Knopf: durchsichtiger Hintergrund abgeschaltet.")
            self.mirror_off = True
            try:
                self.native.mirror_close(self.window, 255)
            except Exception:
                pass
            self.draw()
