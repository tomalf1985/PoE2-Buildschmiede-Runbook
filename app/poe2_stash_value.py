"""What an open special stash tab is worth, read from the game's picture (prototype, Fabi 19.12.2026).

Fabi: "mit Alt+R auch ein komplettes Stash-Tab scannen … rechnet aus, wie viel der Stash insgesamt wert ist", with a
compact list of what the worth is made of.

The Currency, Ritual and Abyss tabs keep each item in a slot of its own (poe2_stash_layouts.json, from the client's
CurrencyStashTabLayout, RitualStashTabLayout and AbyssStashTabLayout; tools/import_stash_layouts.py). The Runeshape
book's key reads the game's picture once, in three steps, without numpy or Pillow:

1. Where the tab is (find_tab): every slot sits in a square frame. The game's interface scales with the screen height
   (1600 units high), so the frames' size is known; the tab whose frame edges line up with the picture's edges clearly
   better than at any other place is the one open, and the best place gives its corner.
2. What each slot holds (read_stacks): the stack size stands in white digits in the slot's top left corner, also for a
   single item. The digits are cut apart and compared with the digits of the game's font Fontin (`digits` in the
   layouts). A slot without digits is empty; digits that resemble none well leave the slot "unsure".
3. What it is worth (stash_worth): each stack at the market price the price check has cached (poe2_market), summed in
   Divine Orbs, the largest stacks named.

Nothing is sent to the game; where the picture cannot be read, the key does what it did before.
"""

from __future__ import annotations

from array import array
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from heapq import nlargest
from itertools import accumulate, repeat
import json
from operator import add, sub
from pathlib import Path
import sys

from poe2_market import market_item_key, market_quote

LAYOUT_FILE = Path(__file__).with_name("poe2_stash_layouts.json")
UNITS_HIGH = 1600
# The frames are found in a picture about this high (4K halved): a slot is 53 pixels wide there, its frame line one.
REG_HEIGHT = 1080
# Below this height the frame lines are thinner than a pixel: such a picture (a small window) is not searched.
MIN_HEIGHT = 700
# Where the tab's corner may stand, in interface units from the game's top left corner. The stash is the game's left
# panel; its tab begins near the left edge, below the title and the tab buttons.
LEFT_RANGE = (0, 240)
TOP_RANGE = (40, 640)
# A slot's frame (StashItemBg) is a bright line about 6.5 units inside the slot's edge, dark on both sides. The fine
# search also tries the line a little further out or in, as the game may draw the frame a pixel apart.
FRAME_LINE = 6.5
LINE_INSETS = (4.5, 5.5, 6.5, 7.5, 8.5)
# The part of each frame side that counts: its middle (ornaments sit in the corners, an icon may cover the rest).
SIDE_SPAN = (.22, .78)
# The coarse search scores this many slots spread over the tab, on line maps of half the size.
COARSE_SLOTS = 12
# It adds whole rows of the line maps at once, packed into one integer with a FIELD-bit field per column; LINE_OFFSET
# keeps every line strength of a field positive, HALF_FIELD every sum.
FIELD = 32
LINE_OFFSET = 1 << 13
HALF_FIELD = 1 << 31
# A frame side is seen where its line is at least this much brighter than its sides (grey levels, mean along it);
# a tab is open when most of its frames are seen at the best place.
FRAME_SEEN = 10
# A slot is read only where its whole frame shows (a tooltip lies over none of it): its four sides in pieces of about
# FRAME_PIECE units, without FRAME_CORNER units at each end (the corners are drawn differently), each piece's line at
# least PIECE_SHARE as bright as on such slots of the tab ...
FRAME_PIECE = 12
FRAME_CORNER = 14
FRAME_REACH = (2, 8)
PIECE_SHARE = 1 / 6
# ... where no number lies over it (NUMBER_MARGIN units around the digits, their dark glow) ...
NUMBER_MARGIN = 3
# ... or, where the item's art hides the line, at least this busy (_texture); a tooltip's ground stays below it.
BUSY = 12
BUSY_GROUND = 30
# A slot counts as covered from MISSING pieces of its frame on: one alone may be hidden by its item's art.
MISSING = 2
MIN_SEEN = .5
# With a tooltip over part of the tab, fewer frames show: LOW_SEEN of them at least, the ninths of the tab where fewer
# than COVERED_CELL show lie in a block of 2 x 2 (a tooltip's size), and in the others MIN_SEEN show.
LOW_SEEN = .35
COVERED_CELL = .3
# ... in a tab with TOOLTIP_SLOTS slots at least that show while empty.
TOOLTIP_SLOTS = 30
# The stack size: digits about 14 units high, their top about 7 units below the slot's top edge (measured on Fabi's
# 4K inventory, 18.11.2026: 19 pixels at 1.35 pixels per unit).
DIGIT_HEIGHT = 14.1
# Where to look: from left and top of the slot's corner to right of its right edge and bottom below its top (units).
DIGIT_ZONE = (-4, -3, 4, 32)
# Where the number's first digit begins, from the slot's corner (units).
DIGIT_START = (9, 7.5)
# A digit is a group of pale grey pixels (darkest channel at least WHITE_EDGE, channels close together) with a near
# white core (WHITE). Around the digit the game draws a dark glow: most pixels next to it (paler than HALO_PALE) are no
# brighter than DARK.
WHITE = 190
WHITE_EDGE = 120
GREY_SPREAD = 45
DARK = 70
HALO_PALE = 120
HALO_DARK = .55
# Digit pictures are compared at this size (columns, rows); a glyph keeps its proportions inside.
GLYPH = (10, 12)
# A digit is read when its picture is this close to a digit of the font (mean squared difference per cell, 0..1)
# and clearly closer than to any other digit.
GLYPH_MATCH = .075
GLYPH_MARGIN = .012
# How much a digit's width over its height counts against a template's (per squared difference).
ASPECT_WEIGHT = .3


@dataclass(frozen=True)
class Slot:
    id: str
    x: int
    y: int
    size: int = 78
    w: int = 1
    h: int = 1
    style: str = "default"
    shown: bool = True
    name: str = ""
    de: str = ""
    open: bool = False

    @property
    def width(self):
        return self.size * self.w

    @property
    def height(self):
        return self.size * self.h

    def label(self, language):
        return (self.de or self.name) if language == "de" else self.name


@dataclass(frozen=True)
class Tab:
    key: str
    names: tuple
    slots: tuple
    ground: tuple = ()

    def label(self, language):
        """The tab's name: German, hybrid (English) or English (language "de", "hybrid", "en")."""
        return self.names[{"de": 0, "hybrid": 1}.get(language, 2)]


@dataclass(frozen=True)
class Picture:
    """Pixels as the game showed them: BGRA rows top-down (capture_game_screen)."""
    width: int
    height: int
    pixels: bytes

    @property
    def scale(self):
        """Pixels per interface unit."""
        return self.height / UNITS_HIGH


@dataclass(frozen=True)
class Placement:
    """Where a tab stands in a picture: its top left corner in interface units, the share of its frames seen there
    and how bright their lines are (grey levels above their sides)."""
    tab: Tab
    left: float
    top: float
    seen: float
    score: float = 0.0
    inset: float = FRAME_LINE  # where the frame lines were found, units inside the slots' edges
    cells: tuple = ()  # the share of frames seen in each ninth of the tab (3 x 3, by rows), None without frames


@dataclass(frozen=True)
class Stack:
    slot: Slot
    count: int | None  # None: digits seen but not read
    digits: str = ""


@dataclass(frozen=True)
class StashReading:
    placement: Placement
    stacks: tuple
    unsure: tuple = ()  # slots with digits that could not be read
    covered: tuple = ()  # slots whose frame does not show (a tooltip over them): not read


@dataclass
class Worth:
    """What a reading is worth in Divine Orbs: rows (stack, value) by value, the stacks without a price."""
    total: float = 0.0
    rows: list = field(default_factory=list)
    unpriced: list = field(default_factory=list)
    exalted_per_divine: float | None = None


def _load():
    return json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def layouts():
    """{tab key: Tab} of the special tabs whose slots are fixed."""
    data = _load()
    tabs = {}
    for key, tab in data["tabs"].items():
        slots = tuple(Slot(**{name: value for name, value in slot.items() if name in Slot.__dataclass_fields__})
                      for slot in tab["slots"])
        tabs[key] = Tab(key, tuple(tab["names"]), slots, tuple(tab.get("ground", ())))
    return tabs


@lru_cache(maxsize=1)
def digit_templates():
    """((digit, cells, aspect), ...) of the fonts' digits: cells are GLYPH[0] * GLYPH[1] coverages 0..1, rows
    top-down; aspect the digit's width over its height (None where the layouts do not say)."""
    data = _load()
    aspects = data.get("aspects", {})
    found = []
    for font, digits in data.get("digits", {}).items():
        for digit, cells in digits.items():
            found.append((digit, tuple(int(char, 16) / 15 for char in cells), aspects.get(font, {}).get(digit)))
    return tuple(found)


# --- 1. Where the tab is ---------------------------------------------------------------------------------------------


def brightness_plane(picture, step, box=None):
    """Rows of the green channel (a cheap brightness) of the picture's part `box` (left, top, right, bottom pixels;
    all of it without), each value the sum over a `step` x `step` block, so a thin line survives the shrinking.
    Sliced, without a Python loop per pixel."""
    left, top, right, bottom = box or (0, 0, picture.width, picture.height)
    left, top = max(0, left), max(0, top)
    right, bottom = min(picture.width, right), min(picture.height, bottom)
    columns = (right - left) // step
    if columns < 1:
        return []
    stride = picture.width * 4
    pixels = picture.pixels
    rows = []
    for y in range(top, bottom - step + 1, step):
        parts = [pixels[start:start + 4 * step * (columns - 1) + 1:4 * step]
                 for dy in range(step)
                 for start in range((y + dy) * stride + 4 * left + 1, (y + dy) * stride + 4 * (left + step), 4)]
        rows.append(list(map(sum, zip(*parts))) if step > 1 else list(parts[0]))
    return rows


def line_maps(rows, spread):
    """(vertical, horizontal) line strengths of a plane: how much brighter each pixel is than the pixels `spread`
    left and right of it (a vertical line), and than those `spread` above and below it (a horizontal line). Element-
    wise in C (map with operators), not a Python call per pixel."""
    width = min(len(row) for row in rows)
    rows = [row[:width] for row in rows]
    pad, zeros = [0] * spread, [0] * width
    vertical = [[*pad, *map(sub, map(add, row[spread:], row[spread:]), map(add, row, row[2 * spread:])), *pad]
                for row in rows]
    horizontal = [*([zeros] * spread),
                  *(list(map(sub, map(add, row, row), map(add, above, below)))
                    for above, row, below in zip(rows, rows[spread:], rows[2 * spread:])),
                  *([zeros] * spread)]
    return vertical, horizontal


def line_sums(vertical, horizontal):
    """Cumulative line strengths: (down, across). down[r][c] sums the vertical line strength of column c over the rows
    above r; across[r][c] sums the horizontal line strength of row r over the columns left of c."""
    down = [[0] * len(vertical[0])]
    for line in vertical:
        down.append(list(map(add, down[-1], line)))
    return down, [[0, *accumulate(line)] for line in horizontal]


def pooled(lines):
    """A line map at half the size, each value the strongest of its 2 x 2 pixels: a line one pixel off still counts
    in the coarse search."""
    return [list(map(max, upper[0::2], upper[1::2], lower[0::2], lower[1::2]))
            for upper, lower in zip(lines[0::2], lines[1::2])]


def frame_sides(slots, scale, inset):
    """The frame lines of `slots` in pixels from the tab's corner at `scale` pixels per unit, their line `inset` units
    inside: (vertical [(column, top, bottom)], horizontal [(row, left, right)])."""
    vertical, horizontal = [], []
    for slot in slots:
        left, top = slot.x * scale, slot.y * scale
        width, height = slot.width * scale, slot.height * scale
        span_x = (round(left + width * SIDE_SPAN[0]), round(left + width * SIDE_SPAN[1]))
        span_y = (round(top + height * SIDE_SPAN[0]), round(top + height * SIDE_SPAN[1]))
        line = inset * scale
        vertical += [(round(left + line), *span_y), (round(left + width - line) - 1, *span_y)]
        horizontal += [(round(top + line), *span_x), (round(top + height - line) - 1, *span_x)]
    return vertical, horizontal


def _sides(sums, sides, left, top):
    """The mean line strength of every frame side with the tab's corner at (left, top) pixels."""
    down, across = sums
    vertical, horizontal = sides
    found = []
    for column, start, end in vertical:
        column += left
        found.append((down[top + end][column] - down[top + start][column]) / (end - start))
    for row, start, end in horizontal:
        line = across[top + row]
        found.append((line[left + end] - line[left + start]) / (end - start))
    return found


def _packed(values, offset):
    """The values plus `offset` (each then 0 .. 2**FIELD) as one integer, FIELD bits per value, the first lowest."""
    fields = array("I", map(add, values, repeat(offset)))
    if sys.byteorder == "big":
        fields.byteswap()
    return int.from_bytes(fields.tobytes(), "little")


def _unpacked(number, count):
    """The `count` lowest FIELD-bit fields of a packed integer, less HALF_FIELD."""
    fields = array("I", (number & ((1 << FIELD * count) - 1)).to_bytes(FIELD // 8 * count, "little"))
    if sys.byteorder == "big":
        fields.byteswap()
    return map(sub, fields, repeat(HALF_FIELD))


def packed_sums(vertical, horizontal):
    """line_sums with every row packed into one integer (_packed): a field of down[r] is the column's sum over the
    rows above r plus LINE_OFFSET per row; a field of across[r] is the row's sum up to the column plus HALF_FIELD. A
    shift then moves a whole row by some columns, and the coarse search adds rows in one operation each."""
    down, total = [0], 0
    for line in vertical:
        total += _packed(line, LINE_OFFSET)
        down.append(total)
    return down, [_packed(accumulate(line, initial=0), HALF_FIELD) for line in horizontal]


def _coarse(packed, sides, lefts, tops, count):
    """The `count` best (strength, left, top) corners in the ranges given, by the summed line strength of the sides:
    the coarse search, on packed sums (packed_sums): for each top all lefts at once."""
    down, across = packed
    vertical, horizontal = sides
    first, size = lefts[0], len(lefts)
    every = ((1 << FIELD * size) - 1) // ((1 << FIELD) - 1)  # 1 in each field
    # The row offsets of the vertical sides out, HALF_FIELD in: every field ends up between 0 and 2**FIELD.
    bias = (HALF_FIELD - LINE_OFFSET * sum(end - start for _, start, end in vertical)) * every
    found = []
    for top in tops:
        total = bias
        for column, start, end in vertical:
            shift = FIELD * (first + column)
            total += (down[top + end] >> shift) - (down[top + start] >> shift)
        for row, start, end in horizontal:
            line = across[top + row]
            total += (line >> FIELD * (first + end)) - (line >> FIELD * (first + start))
        found += zip(_unpacked(total, size), lefts, repeat(top))
    return nlargest(count, found)


def _spread_slots(slots, count):
    """About `count` slots spread over the tab: every n-th in reading order."""
    slots = [slot for slot in slots if slot.shown]
    step = max(1, len(slots) // count)
    return slots[::step]


def _cells(sides, scale):
    """For each frame side the ninth of the tab it lies in (3 x 3 cells by rows, from the top left)."""
    third = 312 * scale
    vertical, horizontal = sides
    found = [min(2, int(column // third)) + 3 * min(2, int((start + end) / 2 // third))
             for column, start, end in vertical]
    found += [min(2, int((start + end) / 2 // third)) + 3 * min(2, int(row // third)) for row, start, end in horizontal]
    return found


def _fine(sums, tab, scale, weight, candidates, limits):
    """The best place of `tab` around the candidate corners (pixels of the plane), to the pixel and over the frame
    line's insets: ((left, top), score, seen, inset, cells), or None. `limits` (first left, last left, first top,
    last top) keep the frames inside the plane."""
    shown = [slot for slot in tab.slots if slot.shown]
    first_left, last_left, first_top, last_top = limits
    best = None
    for inset in LINE_INSETS:
        sides = frame_sides(shown, scale, inset)
        for x0, y0 in candidates:
            for left in range(max(first_left, x0 - 2), min(last_left, x0 + 2) + 1):
                for top in range(max(first_top, y0 - 2), min(last_top, y0 + 2) + 1):
                    strengths = _sides(sums, sides, left, top)
                    score = sum(strengths) / len(strengths) / weight
                    if best is None or score > best[1]:
                        best = ((left, top), score, strengths, inset, sides)
    if best is None:
        return None
    place, score, strengths, inset, sides = best
    seen = [value >= FRAME_SEEN * weight for value in strengths]
    cells = [[] for _ in range(9)]
    for cell, side_seen in zip(_cells(sides, scale), seen):
        cells[cell].append(side_seen)
    shares = tuple(round(sum(part) / len(part), 3) if part else None for part in cells)
    return place, score, sum(seen) / len(seen), inset, shares


def find_tab(picture, tabs=None, corner=None, near=None):
    """The special tab open in the picture (Placement), or None. Every tab's frames are laid over the picture at
    every place the ranges allow; the best place is where the lines are brightest, and the tab counts as open when
    most of its frame lines are seen there. With the `corner` (left, top units) of a tab found before, only the place
    around it is tried: the stash stands where it stood, whichever of the tabs is open. A list as `near` gets the
    best place also when it is not enough for an open tab (for the scan's record)."""
    if picture.height < MIN_HEIGHT:
        return None
    tabs = tuple((tabs or layouts()).values())
    step = max(1, round(picture.height / REG_HEIGHT))
    scale = picture.scale / step
    if corner is not None:
        # The plane around the corner, a little larger than the tab, on the same grid of step x step pixels as the
        # whole picture's: the same places are tried, and the same one is found again.
        origin = tuple(max(0, int((value - 8) * picture.scale) // step * step) for value in corner)
        box = (*origin, round((corner[0] + 950) * picture.scale), round((corner[1] + 950) * picture.scale))
    else:
        # Wide enough for the tab at its rightmost corner.
        origin = (0, 0)
        box = (0, 0, round((LEFT_RANGE[1] + 940) * picture.scale) + 4 * step, picture.height)
    rows = brightness_plane(picture, step, box)
    if len(rows) < 16 or len(rows[0]) < 16:
        return None
    spread = max(1, round(1.5 * scale))
    vertical, horizontal = line_maps(rows, spread)
    sums = line_sums(vertical, horizontal)
    coarse_sums = None if corner is not None else packed_sums(pooled(vertical), pooled(horizontal))
    columns, height = len(vertical[0]), len(rows)
    offset_x, offset_y = origin[0] / step, origin[1] / step
    weight = step * step  # the plane sums step x step pixels
    best = None
    for tab in tabs:
        shown = [slot for slot in tab.slots if slot.shown]
        if not shown:
            continue
        extent_x = max(round((slot.x + slot.width) * scale) for slot in shown) + 2
        extent_y = max(round((slot.y + slot.height) * scale) for slot in shown) + 2
        limits = (3, columns - extent_x - 3, 3, height - extent_y - 3)
        if corner is None:
            limits = (max(limits[0], round(LEFT_RANGE[0] * scale)), min(limits[1], round(LEFT_RANGE[1] * scale)),
                      max(limits[2], round(TOP_RANGE[0] * scale)), min(limits[3], round(TOP_RANGE[1] * scale)))
        if limits[1] < limits[0] or limits[3] < limits[2]:
            continue
        if corner is not None:
            candidates = [(round(corner[0] * scale - offset_x), round(corner[1] * scale - offset_y))]
        else:
            # Coarse: some frames on the halved line maps, every second pixel of the plane.
            half = scale / 2
            sample = frame_sides(_spread_slots(shown, COARSE_SLOTS), half, FRAME_LINE)
            coarse = _coarse(coarse_sums, sample, range(limits[0] // 2, limits[1] // 2 + 1),
                             range(limits[2] // 2, limits[3] // 2 + 1), 200)
            # The best few coarse places, each its own: the fine search looks around them to the pixel.
            candidates = []
            for _, x, y in coarse:
                if all(abs(2 * x - other_x) > 4 or abs(2 * y - other_y) > 4 for other_x, other_y in candidates):
                    candidates.append((2 * x, 2 * y))
                if len(candidates) == 4:
                    break
        fine = _fine(sums, tab, scale, weight, candidates, limits)
        if fine is not None and (best is None or fine[1] > best.score):
            (left, top), score, seen, inset, cells = fine
            best = Placement(tab, (left + offset_x) / scale, (top + offset_y) / scale, seen, score, inset, cells)
    if best is not None and near is not None:
        near.append(best)
    return best if best is not None and is_open(best) else None


def is_open(placement):
    """Whether the frames seen at the best place make the tab open: most of them, or, with a tooltip over part of
    it, most of them outside a block of at most 2 x 2 ninths of the tab where hardly any show (the tooltip). Another
    tab with frames of its own (a tab of sockets) shows some of them all over, or misses them in a larger part."""
    if placement.seen >= MIN_SEEN:
        return True
    cells = placement.cells
    if placement.seen < LOW_SEEN or len(cells) != 9:
        return False
    if sum(1 for slot in placement.tab.slots if slot.shown) < TOOLTIP_SLOTS:
        return False  # too few frames in each ninth (the Abyss tab): any picture may miss them in such a block
    low = [index for index, share in enumerate(cells) if share is not None and share < COVERED_CELL]
    if not low:
        return False
    rows, columns = {index // 3 for index in low}, {index % 3 for index in low}
    if max(rows) - min(rows) > 1 or max(columns) - min(columns) > 1:
        return False
    rest = [share for index, share in enumerate(cells) if share is not None and index not in low]
    return bool(rest) and sum(rest) / len(rest) >= MIN_SEEN

# --- 2. What each slot holds -----------------------------------------------------------------------------------------


def _whiteness(picture, left, top, right, bottom):
    """Rows of how white each pixel in the box is (0 for coloured pixels) and rows of whether it is dark."""
    stride = picture.width * 4
    pixels = picture.pixels
    white, dark = [], []
    for y in range(max(0, top), min(picture.height, bottom)):
        start = y * stride
        row = pixels[start + max(0, left) * 4:start + min(picture.width, right) * 4]
        values, shades = [], []
        for blue, green, red in zip(row[0::4], row[1::4], row[2::4]):
            low, high = min(blue, green, red), max(blue, green, red)
            values.append(low if high - low <= GREY_SPREAD else 0)
            shades.append(high <= DARK)
        white.append(values)
        dark.append(shades)
    return white, dark


def _components(white, threshold):
    """Connected groups of pixels at least `threshold` white: [(left, top, right, bottom, members)], right and bottom
    exclusive, members the set of (x, y)."""
    height = len(white)
    width = len(white[0]) if height else 0
    seen = [[False] * width for _ in range(height)]
    found = []
    for y in range(height):
        for x in range(width):
            if seen[y][x] or white[y][x] < threshold:
                continue
            queue, members = deque([(x, y)]), set()
            seen[y][x] = True
            while queue:
                px, py = queue.popleft()
                members.add((px, py))
                for nx in (px - 1, px, px + 1):
                    for ny in (py - 1, py, py + 1):
                        if 0 <= nx < width and 0 <= ny < height and not seen[ny][nx] and white[ny][nx] >= threshold:
                            seen[ny][nx] = True
                            queue.append((nx, ny))
            xs = [p[0] for p in members]
            ys = [p[1] for p in members]
            found.append((min(xs), min(ys), max(xs) + 1, max(ys) + 1, members))
    return found


def _halo(members, white, dark, reach):
    """The share of dark pixels around a group, up to `reach` pixels from it (pale edge pixels of the glyph left out):
    the game draws its digits with a dark glow, a bright spot of an icon has none."""
    height, width = len(dark), len(dark[0])
    around = set()
    for x, y in members:
        for nx in range(x - reach, x + reach + 1):
            for ny in range(y - reach, y + reach + 1):
                if 0 <= nx < width and 0 <= ny < height:
                    around.add((nx, ny))
    ring = [(x, y) for x, y in around - members if white[y][x] < HALO_PALE]
    return sum(dark[y][x] for x, y in ring) / len(ring) if ring else 0.0


def normalize_glyph(values, width, height):
    """GLYPH cells (0..1) of a glyph's box (`values`: rows of brightness 0..255): the glyph scaled into the cells with
    its proportions, centred, each cell the mean of the pixels it covers."""
    columns, rows = GLYPH
    zoom = min(columns / width, rows / height)
    used_w, used_h = max(1, round(width * zoom)), max(1, round(height * zoom))
    offset_x, offset_y = (columns - used_w) // 2, (rows - used_h) // 2
    peak = max((max(row) for row in values), default=0) or 1
    cells = [0.0] * (columns * rows)
    for cy in range(used_h):
        y0, y1 = cy * height / used_h, (cy + 1) * height / used_h
        for cx in range(used_w):
            x0, x1 = cx * width / used_w, (cx + 1) * width / used_w
            total = count = 0
            for y in range(int(y0), max(int(y0) + 1, min(height, int(-(-y1 // 1))))):
                row = values[y]
                for x in range(int(x0), max(int(x0) + 1, min(width, int(-(-x1 // 1))))):
                    total += row[x]
                    count += 1
            cells[(offset_y + cy) * columns + offset_x + cx] = total / count / peak if count else 0
    return cells


def _shifted(cells, by):
    """The cells moved `by` columns to the right (left when negative), empty cells coming in."""
    columns = GLYPH[0]
    moved = []
    for start in range(0, len(cells), columns):
        line = list(cells[start:start + columns])
        moved += [0.0] * by + line[:columns - by] if by >= 0 else line[-by:] + [0.0] * -by
    return moved


def read_glyph(cells, aspect=None):
    """(digit, sure) of a glyph's cells: the nearest digit of the fonts. A small digit's pale edge may fall below the
    white threshold, so its cells may sit a column off: each digit is compared also one column to either side, and
    its width over its height (`aspect`) counts too."""
    variants = (cells, _shifted(cells, -1), _shifted(cells, 1))
    scores = {}
    for digit, template, shape in digit_templates():
        distance = min(sum((a - b) ** 2 for a, b in zip(variant, template)) for variant in variants) / len(cells)
        if aspect and shape:
            distance += ASPECT_WEIGHT * (aspect - shape) ** 2
        scores[digit] = min(distance, scores.get(digit, 9))
    if not scores:
        return "", False
    ranked = sorted(scores.items(), key=lambda item: item[1])
    digit, distance = ranked[0]
    margin = ranked[1][1] - distance if len(ranked) > 1 else 1
    return digit, distance <= GLYPH_MATCH and margin >= GLYPH_MARGIN


def _split(box, digit_width):
    """A box of touching digits cut into as many as its width holds."""
    left, top, right, bottom = box[:4]
    count = max(1, round((right - left) / digit_width))
    width = (right - left) / count
    return [(round(left + index * width), top, round(left + (index + 1) * width), bottom) for index in range(count)]


def _glyphs(white, box, digit):
    """(text, sure) of a box of one or more touching digits."""
    text, sure = "", True
    for left, top, right, bottom in _split(box, .78 * digit):
        values = [row[left:right] for row in white[top:bottom]]
        char, certain = read_glyph(normalize_glyph(values, right - left, bottom - top), (right - left) / (bottom - top))
        text += char
        sure &= certain
    return text, sure


def _in_band(found, top, bottom):
    """A group cut to the rows top..bottom: its box (left, top, right, bottom), None when nothing is left."""
    members = [(x, y) for x, y in found[4] if top <= y < bottom]
    if not members:
        return None
    xs = [x for x, _ in members]
    ys = [y for _, y in members]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def read_stack(picture, box, extent=None):
    """(count or None, digits read, digits seen) of the slot whose box in the picture is (left, top, width, height)
    pixels: the white digits in its top left corner. A list as `extent` gets the box (left, top, right, bottom
    pixels) of the bright groups taken for the number: there the digits lie over the slot's frame."""
    scale = picture.scale
    left, top, width, _ = box
    zone = (round(left + DIGIT_ZONE[0] * scale), round(top + DIGIT_ZONE[1] * scale),
            round(left + width + DIGIT_ZONE[2] * scale), round(top + DIGIT_ZONE[3] * scale))
    white, dark = _whiteness(picture, *zone)
    if not white or not white[0]:
        return None, "", False
    digit = DIGIT_HEIGHT * scale
    reach = max(1, round(1.5 * scale))
    # Bright groups with a white core; the digits among them are about as high as a digit, no wider than two, and
    # stand in a dark glow.
    groups = sorted((found for found in _components(white, WHITE_EDGE)
                     if any(white[y][x] >= WHITE for x, y in found[4])), key=lambda found: found[0])

    def is_digit(found):
        return (.75 * digit <= found[3] - found[1] <= 1.35 * digit and found[2] - found[0] <= 2.2 * digit
                and _halo(found[4], white, dark, reach) >= HALO_DARK)

    digits = [found for found in groups if is_digit(found)]

    def is_piece(found, line=None):
        # Part of a digit drawn in pieces: not too small, in a dark glow, and at the digits' top when they have one.
        return ((found[2] - found[0]) >= .3 * digit and (found[3] - found[1]) >= .25 * digit
                and (line is None or abs(found[1] - line) <= .25 * digit)
                and _halo(found[4], white, dark, reach) >= HALO_DARK)

    # Where the number begins (DIGIT_START): a bright group there that is no clean digit may be a first digit
    # touching the icon.
    start_x, start_y = ((DIGIT_START[0] - DIGIT_ZONE[0]) * scale, (DIGIT_START[1] - DIGIT_ZONE[1]) * scale)
    near = 4 * scale
    at_start = [found for found in groups if found not in digits and found[0] - near <= start_x <= found[2] + near
                and found[1] - near <= start_y <= found[3] + near]
    blurred = [found for found in at_start if found[3] - found[1] >= .6 * digit]
    if not digits:
        # Bright marks in a dark glow where the number begins: a number not read (a digit in pieces), not no number.
        marks = blurred or [found for found in at_start if is_piece(found)]
        if marks and extent is not None:
            extent.append(_extent(marks, zone))
        return (None, "", True) if marks else (None, "", False)
    # The number begins with the leftmost digit and goes on to the right while the next group follows close by on
    # its line. A group there that is no clean digit (one touching a bright spot of the icon) is cut to the line;
    # when that does not read as digits, the number is unsure rather than cut short.
    first = digits[0]
    taken = [first, *blurred]
    band = (first[1] - round(.15 * digit), first[1] + round(1.2 * digit))
    text, sure = _glyphs(white, first[:4], digit)
    if any(found[2] <= first[0] + 1 for found in at_start):
        sure = False  # the number may begin left of its first clean digit
    if abs(first[0] - start_x) > near or abs(first[1] - start_y) > near:
        # The game writes the number from DIGIT_START: one beginning elsewhere has a digit before it that was not
        # read (cut short), or is no stack size (a tooltip's).
        sure = False
    end = first[2]
    used = [first]
    while True:
        # The next group on the line: beginning where the number ends, or (glyphs set close, at a low resolution)
        # still over the last digit but reaching well beyond it.
        following = [found for found in groups if found not in used and found[0] - end <= .5 * digit
                     and (found[0] >= end - 1 or found[0] > first[0] and found[2] >= end + .5 * digit)
                     and min(found[3], band[1]) - max(found[1], band[0]) >= .5 * digit]
        if not following:
            break
        found = following[0]
        if is_digit(found) and abs(found[1] - first[1]) <= .25 * digit:
            part = found[:4]
        else:
            # Cut to the line: a digit touching the icon keeps its glow on the left, a bright spot of the icon has
            # none and ends the number.
            part = _in_band(found, *band)
            if part is None or part[3] - part[1] < .6 * digit:
                break
            head = {(x, y) for x, y in found[4] if band[0] <= y < band[1] and x < part[0] + .8 * digit}
            if _halo(head, white, dark, reach) < HALO_DARK:
                if abs(part[1] - first[1]) <= .2 * digit:
                    sure = False  # on the digits' line and as high: a digit grown into the icon may go on here
                break
        taken.append(part)
        used.append(found)
        chars, certain = _glyphs(white, part, digit)
        text += chars
        sure &= certain
        end = max(end + 1, found[2] if part is found[:4] else part[2])
    # A number running into the zone's right edge may go on beyond it; one followed closely by a bright mark in a dark
    # glow (a digit in pieces, too small for one) goes on unread.
    if end >= len(white[0]) - 1:
        sure = False
    if any(found[0] >= end - 1 and found[0] - end <= .5 * digit and is_piece(found, first[1]) for found in groups):
        sure = False
    if extent is not None:
        extent.append(_extent(taken, zone))
    if not text or not sure or text.startswith("0"):
        return None, text, True
    return int(text), text, True


def _extent(groups, zone):
    """The box (left, top, right, bottom) in pixels of the picture around groups found in the zone's planes."""
    return (zone[0] + min(found[0] for found in groups), zone[1] + min(found[1] for found in groups),
            zone[0] + max(found[2] for found in groups), zone[1] + max(found[3] for found in groups))


def slot_box(placement, slot, scale):
    """The slot's box (left, top, width, height) in pixels of a picture of `scale` pixels per unit."""
    return ((placement.left + slot.x) * scale, (placement.top + slot.y) * scale, slot.width * scale,
            slot.height * scale)


def _line_strength(picture, fixed, span, vertical, spread, outward=0, reach=2):
    """How much brighter a frame line is than the pixels `spread` beside it (green channel, mean along it), the best
    of the positions up to `reach` pixels off `fixed` (the column of a vertical line, the row of a horizontal one). With
    `outward` -1 or 1, only against the pixels on that side (left or above, right or below): outside the slot, where
    its own content does not count."""
    width, pixels = picture.width, picture.pixels
    limit = picture.width if vertical else picture.height
    other = picture.height if vertical else picture.width
    start, end = max(0, round(span[0])), min(other, round(span[1]))
    steps = range(start, end, 2)
    if not steps:
        return 0.0
    best = None
    for offset in range(-reach, reach + 1):
        mid = round(fixed) + offset
        if mid - spread < 0 or mid + spread >= limit:
            continue
        if outward and vertical:
            beside = mid + outward * spread
            total = 2 * sum(pixels[(y * width + mid) * 4 + 1] - pixels[(y * width + beside) * 4 + 1] for y in steps)
        elif outward:
            beside = mid + outward * spread
            total = 2 * sum(pixels[(mid * width + x) * 4 + 1] - pixels[(beside * width + x) * 4 + 1] for x in steps)
        elif vertical:
            total = sum(2 * pixels[(y * width + mid) * 4 + 1] - pixels[(y * width + mid - spread) * 4 + 1]
                        - pixels[(y * width + mid + spread) * 4 + 1] for y in steps)
        else:
            total = sum(2 * pixels[(mid * width + x) * 4 + 1] - pixels[((mid - spread) * width + x) * 4 + 1]
                        - pixels[((mid + spread) * width + x) * 4 + 1] for x in steps)
        best = total if best is None else max(best, total)
    return 0.0 if best is None else best / len(steps)

def _texture(picture, fixed, span, vertical):
    """How much the pixels change from one to the next (green channel, two pixels apart, mean) around the line at
    `fixed` (a column when `vertical`, else a row) along `span`: the art of an item is busy, a tooltip's ground flat.
    Where most of them are dark (below BUSY_GROUND: a tooltip's ground with its writing), 0."""
    width, pixels = picture.width, picture.pixels
    other = picture.height if vertical else picture.width
    limit = picture.width if vertical else picture.height
    steps = range(max(0, round(span[0])), min(other - 2, round(span[1])), 2)
    across = range(max(0, round(fixed) - 4), min(limit, round(fixed) + 5), 2)
    if not steps or not across:
        return 0.0
    if vertical:
        values = [pixels[(y * width + x) * 4 + 1] for x in across for y in steps]
        total = sum(abs(pixels[((y + 2) * width + x) * 4 + 1] - pixels[(y * width + x) * 4 + 1])
                    for x in across for y in steps)
    else:
        values = [pixels[(y * width + x) * 4 + 1] for y in across for x in steps]
        total = sum(abs(pixels[(y * width + x + 2) * 4 + 1] - pixels[(y * width + x) * 4 + 1])
                    for y in across for x in steps)
    if sorted(values)[len(values) // 2] < BUSY_GROUND:
        return 0.0
    return total / (len(across) * len(steps))

def frame_pieces(picture, placement, slot, number=None):
    """The slot's frame in pieces of about FRAME_PIECE units along its four sides: [(side, fixed, span, strength)],
    side 0 to 3 for left, right, top and bottom, each piece's line against the dark edge outside it (the slot's own
    content inside does not count). Each side's line is first looked for along the whole side, FRAME_REACH units
    from where the tab's frames have it: on a wide slot the game draws it further in. Where the slot's number lies
    over the frame (`number`, read_stack's extent, with NUMBER_MARGIN units around it), there are no pieces."""
    left, top, width, height = slot_box(placement, slot, picture.scale)
    scale = picture.scale
    spread = max(1, round(1.5 * scale))
    pieces = []
    for side, (vertical, edge, inward, origin, length) in enumerate((
            (True, left, 1, top, slot.height), (True, left + width - 1, -1, top, slot.height),
            (False, top, 1, left, slot.width), (False, top + height - 1, -1, left, slot.width))):
        count = max(1, round((length - 2 * FRAME_CORNER) / FRAME_PIECE))
        piece = (length - 2 * FRAME_CORNER) / count
        starts = [origin + (FRAME_CORNER + index * piece) * scale for index in range(count)]
        spans = [(start, start + piece * scale) for start in starts]
        if number is not None:
            margin = NUMBER_MARGIN * scale
            low, high = (number[0], number[2]) if vertical else (number[1], number[3])
            along = (number[1], number[3]) if vertical else (number[0], number[2])
            # The line of this side lies somewhere in its reach: the number hides it when it covers that band.
            band = sorted((edge + inward * (placement.inset - FRAME_REACH[0]) * scale,
                           edge + inward * (placement.inset + FRAME_REACH[1]) * scale))
            if low - margin <= band[1] and high + margin >= band[0]:
                spans = [span for span in spans if not (span[0] < along[1] + margin and span[1] > along[0] - margin)]
            if not spans:
                continue
        reach = range(round((placement.inset - FRAME_REACH[0]) * scale),
                      round((placement.inset + FRAME_REACH[1]) * scale) + 1)

        def steady(at):
            # The line runs all along the side; an item's art is strong in a few pieces only: the median piece.
            values = sorted(_line_strength(picture, at, span, vertical, spread, -inward, reach=0) for span in spans)
            return values[len(values) // 2]

        fixed = max((edge + inward * inset for inset in reach), key=steady)
        pieces.extend((side, fixed, span, _line_strength(picture, fixed, span, vertical, spread, -inward, reach=1))
                      for span in spans)
    return pieces


def covered_slots(picture, placement, slots, numbers=None):
    """The slots of `slots` a tooltip lies over: some piece of their frame shows neither the line nor busy art over it.
    How bright a line is depends on the side; the measure is the tab's own (the median of the lines seen on that side
    of its slots), of which a tooltip, even a slightly see-through one, leaves a small part (PIECE_SHARE). Where a
    slot's number lies over its frame ({slot: box} as `numbers`, read_stack's extent), the frame does not count. A
    slot the game hides while empty shows no frame then: such a slot without its whole frame is empty, or covered and
    hidden away (the second list): it is not read either way."""
    numbers = numbers or {}
    measured = {slot: frame_pieces(picture, placement, slot, numbers.get(slot)) for slot in slots}
    seen = {}
    for pieces in measured.values():
        for side, _, _, strength in pieces:
            if strength >= FRAME_SEEN:
                seen.setdefault(side, []).append(strength)
    needed = {side: max(FRAME_SEEN, sorted(values)[len(values) // 2] * PIECE_SHARE) for side, values in seen.items()}
    covered, hidden = [], []
    for slot, pieces in measured.items():
        missing = sum(1 for side, fixed, span, strength in pieces
                      if strength < needed.get(side, FRAME_SEEN) and _texture(picture, fixed, span, side < 2) < BUSY)
        if missing >= MISSING and slot.shown:
            covered.append(slot)
        elif missing and not slot.shown:
            hidden.append(slot)
    return covered, hidden

def read_stacks(picture, placement):
    """The reading of every slot of the placed tab in `picture` (its full resolution reads digits best). A slot
    under a tooltip (covered_slots) is not counted: the tooltip hides part of its number and shows numbers of its
    own."""
    slots = [slot for slot in placement.tab.slots if not (slot.open and slot.h > 1)]
    read, numbers = {}, {}
    for slot in slots:
        extent = []
        read[slot] = read_stack(picture, slot_box(placement, slot, picture.scale), extent)
        if extent:
            numbers[slot] = extent[0]
    covered, hidden = covered_slots(picture, placement, slots, numbers)
    stacks, unsure = [], []
    for slot in slots:
        count, digits, seen = read[slot]
        if slot in covered or slot in hidden:
            continue
        if count is not None:
            stacks.append(Stack(slot, count, digits))
        elif seen:
            unsure.append(Stack(slot, None, digits))
    return StashReading(placement, tuple(stacks), tuple(unsure), tuple(covered))


# --- 3. What it is worth ---------------------------------------------------------------------------------------------


def price_categories(reading):
    """The market categories whose prices the reading needs."""
    categories = {"Currency"}
    for stack in (*reading.stacks, *reading.unsure):
        if stack.slot.name and (key := market_item_key(stack.slot.name)):
            categories.add(key[0])
    return categories


def divine_value(name, snapshots):
    """One piece of `name` in Divine Orbs from {category: snapshot}, None without a price."""
    if name == "Divine Orb":
        return 1.0
    key = market_item_key(name)
    quote = market_quote(snapshots.get(key[0]), *key) if key else None
    return dict(quote.values).get("Divine Orb") if quote else None


def exalted_per_divine(snapshots):
    quote = market_quote(snapshots.get("Currency"), "Currency", "divine orb")
    return dict(quote.values).get("Exalted Orb") if quote else None


def stash_worth(reading, snapshots):
    """The Worth of a reading's stacks at the market prices in {category: snapshot}."""
    worth = Worth(exalted_per_divine=exalted_per_divine(snapshots))
    for stack in reading.stacks:
        each = divine_value(stack.slot.name, snapshots) if stack.slot.name else None
        if each is None:
            worth.unpriced.append(stack)
            continue
        worth.rows.append((stack, each * stack.count))
        worth.total += each * stack.count
    worth.rows.sort(key=lambda row: -row[1])
    return worth
