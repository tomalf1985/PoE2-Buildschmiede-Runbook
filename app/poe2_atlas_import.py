"""The own Atlas tree read from pictures of the game's open tree (Fabi, 18.12.2026: "den ganzen Atlas-Tree mit 2
Screenshots abfotografieren").

The game frames an allocated node in a gold ring; an open node's frame is grey stone. A picture is read in four
steps, without numpy or Pillow:

1. Every pixel gets its classes: GOLD for the frames and the lit lines between allocated nodes, LIGHT for the pale
   gold of the digits on choice nodes.
2. Closed gold rings give the centres of some allocated nodes. Pairs of them voted against pairs of the tree's node
   positions give the scale and the place of the tree in the picture (no rotation), refined by least squares. The
   sub-tree is the one whose nodes take the most rings: the Atlas tree or a league tree such as Abyss.
3. Every node the picture shows whole is allocated when gold covers its frame band, just outside the node's icon.
   Golden icons (compasses, the yellow crowd) cannot fool it: they lie inside the band.
4. An allocated choice node shows the number of its option; small digit pictures from the game (TEMPLATES) read it.
   Unknown or unclear digits leave the option open, as the Atlas planner shows open choices.

The tree is taller than the screen: pictures of its upper and lower part are merged, each node judged by the picture
that shows it farthest from its edge. The game's counter (24/35) is the check: the reading counts the same points.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import math
import re

GOLD, LIGHT = 1, 2
# A capture is scaled to this height before reading: the game's interface scales with the screen height, so nodes,
# rings and digits come out the same size at every resolution (the size of Fabi's 4K pictures halved).
READ_HEIGHT = 1080
# Inner radius of a node's frame in tree units (Abyss and Atlas, 1.0.0c), and the band beyond it that the gold frame
# of an allocated node fills.
RING = {"small": 23.5, "notable": 39.0, "choice": 62.5, "keystone": 62.5, "start": 27.0}
BAND = (7.0, 17.0)
ALLOCATED_SHARE = .5
MIN_MATCHES = 4
ANGLES = 36
COUNTER = re.compile(r"(\d{1,3})\s*/\s*(\d{1,3})")


@dataclass
class Picture:
    """Pixels as the game showed them: channels 3 is RGB, 4 is BGRA (Windows' screen captures)."""
    width: int
    height: int
    pixels: bytes
    channels: int = 3


@dataclass
class Reading:
    """What one picture shows of one sub-tree. seen: node -> (allocated, margin in pixels to the picture's edge)."""
    subtree: str
    seen: dict
    options: dict = field(default_factory=dict)  # choice node -> option index from 1, None when unreadable
    scale: float = 0.0
    matches: int = 0


@dataclass
class Import:
    """The merged readings of one sub-tree: the allocated nodes (without its start), picked options and the nodes
    no picture showed."""
    subtree: str
    nodes: set
    choices: dict
    unread: set
    unseen: set

    @property
    def points(self):
        return len(self.nodes)


# Pixel classes ------------------------------------------------------------------------------------------------------
def pixel_classes(picture):
    """One byte per pixel: GOLD for the deep gold of frames and lines, LIGHT for the pale gold of digits."""
    width, height, data, step = picture.width, picture.height, picture.pixels, picture.channels
    red, blue = (2, 0) if step == 4 else (0, 2)
    out = bytearray(width * height)
    for index in range(width * height):
        offset = index * step
        r, g, b = data[offset + red], data[offset + 1], data[offset + blue]
        flags = 0
        if r >= 70 and r > g >= b:
            span = r - b
            # Saturated, hue 15° to 50°: the frames' gold, not the grey stone or the pale lines.
            if span * 2 > r and 15 * span <= 60 * (g - b) <= 50 * span:
                flags = GOLD
        if r > 150 and g > 110 and r > b + 40:
            flags |= LIGHT
        if flags:
            out[index] = flags
    return out


def scaled(picture, height=READ_HEIGHT):
    """The picture at the reading height (nearest pixel); smaller pictures stay as they are."""
    if picture.height <= height:
        return picture
    factor = picture.height / height
    width = max(1, round(picture.width / factor))
    step = picture.channels
    data = picture.pixels
    columns = [min(picture.width - 1, int((x + .5) * factor)) * step for x in range(width)]
    out = bytearray(width * height * step)
    target = 0
    for y in range(height):
        row = min(picture.height - 1, int((y + .5) * factor)) * picture.width * step
        for column in columns:
            source = row + column
            out[target:target + step] = data[source:source + step]
            target += step
    return Picture(width, height, bytes(out), step)


# Rings --------------------------------------------------------------------------------------------------------------
def _dilated(width, height, mask):
    out = bytearray(mask)
    for y in range(height):
        row = y * width
        for x in range(width):
            if mask[row + x]:
                for yy in (y - 1, y, y + 1):
                    if 0 <= yy < height:
                        base = yy * width
                        for xx in (x - 1, x, x + 1):
                            if 0 <= xx < width:
                                out[base + xx] = 1
    return out


def _holes(width, height, mask):
    """(left, top, right, bottom, area) of every region without gold that does not reach the picture's edge."""
    seen = bytearray(mask)
    size = width * height
    found = []
    for begin in range(size):
        if seen[begin]:
            continue
        stack = [begin]
        seen[begin] = 1
        left = right = begin % width
        top = bottom = begin // width
        area = 0
        edge = False
        while stack:
            index = stack.pop()
            area += 1
            x, y = index % width, index // width
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            if x == 0 or y == 0 or x == width - 1 or y == height - 1:
                edge = True
            for other in (index - 1 if x else -1, index + 1 if x < width - 1 else -1, index - width, index + width):
                if 0 <= other < size and not seen[other]:
                    seen[other] = 1
                    stack.append(other)
        if not edge:
            found.append((left, top, right, bottom, area))
    return found


def rings(width, height, classes):
    """(x, y, inner radius) of the closed gold rings: centres of allocated nodes and some of the picture's chrome."""
    gold = bytearray(1 if flags & GOLD else 0 for flags in classes)
    mask = _dilated(width, height, gold)
    found = []
    for left, top, right, bottom, _area in _holes(width, height, mask):
        w, h = right - left + 1, bottom - top + 1
        if w < 5 or h < 5 or not .75 <= w / h <= 1.33:
            continue
        radius = (w + h) / 4
        x, y = (left + right) / 2, (top + bottom) / 2
        hits = 0
        for step in range(32):
            angle = step * math.pi / 16
            for extra in (1, 2, 3):
                px, py = round(x + (radius + extra) * math.cos(angle)), round(y + (radius + extra) * math.sin(angle))
                if 0 <= px < width and 0 <= py < height and mask[py * width + px]:
                    hits += 1
                    break
        if hits >= 23:
            found.append((x, y, radius))
    return found


# Fitting the tree ---------------------------------------------------------------------------------------------------
def _votes(points, found):
    """The (scale, x, y) most pairs of rings agree on for these node positions."""
    angles = defaultdict(list)
    for a, (ax, ay) in points.items():
        for b, (bx, by) in points.items():
            if a != b:
                length = math.hypot(bx - ax, by - ay)
                if length >= 1:
                    angles[round(math.degrees(math.atan2(by - ay, bx - ax)) / 2) % 180].append((a, length))
    votes = Counter()
    for x1, y1, _ in found:
        for x2, y2, _ in found:
            length = math.hypot(x2 - x1, y2 - y1)
            if length < 20:
                continue
            key = round(math.degrees(math.atan2(y2 - y1, x2 - x1)) / 2)
            for near in (key - 1, key, key + 1):
                for a, tree_length in angles[near % 180]:
                    scale = length / tree_length
                    ax, ay = points[a]
                    votes[(round(math.log(scale) * 40), round((x1 - scale * ax) / 6),
                           round((y1 - scale * ay) / 6))] += 1
    if not votes:
        return None
    (scale, x, y), _ = votes.most_common(1)[0]
    return math.exp(scale / 40), x * 6, y * 6


def _matches(points, found, scale, dx, dy, reach):
    pairs = []
    for x, y, radius in found:
        node = min(points, key=lambda ident: (scale * points[ident][0] + dx - x) ** 2
                   + (scale * points[ident][1] + dy - y) ** 2)
        px, py = points[node]
        if math.hypot(scale * px + dx - x, scale * py + dy - y) < max(4.0, radius * reach):
            pairs.append((px, py, x, y))
    return pairs


def fit(points, found):
    """(scale, dx, dy, matched rings) placing the tree's points onto the rings; None without enough of them.

    The points are voted on around their middle: the tree lies far from its origin, where a scale off by a vote's step
    would move every node. The first rounds of the refinement accept rings farther from their node."""
    count = len(points)
    if not count:
        return None
    mx = sum(x for x, _ in points.values()) / count
    my = sum(y for _, y in points.values()) / count
    centred = {ident: (x - mx, y - my) for ident, (x, y) in points.items()}
    first = _votes(centred, found)
    if first is None:
        return None
    scale, dx, dy = first
    pairs = []
    for reach in (1.5, 1.0, .6, .6, .6):
        pairs = _matches(centred, found, scale, dx, dy, reach)
        if len(pairs) < 3:
            return None
        count = len(pairs)
        ax, ay = sum(p[0] for p in pairs) / count, sum(p[1] for p in pairs) / count
        bx, by = sum(p[2] for p in pairs) / count, sum(p[3] for p in pairs) / count
        spread = sum((p[0] - ax) ** 2 + (p[1] - ay) ** 2 for p in pairs)
        if spread <= 0:
            return None
        scale = sum((p[0] - ax) * (p[2] - bx) + (p[1] - ay) * (p[3] - by) for p in pairs) / spread
        dx, dy = bx - scale * ax, by - scale * ay
    return scale, dx - scale * mx, dy - scale * my, len(pairs)


# Reading a picture --------------------------------------------------------------------------------------------------
def _band_share(width, height, classes, x, y, inner, outer):
    hits = 0
    radii = [inner + step for step in range(int(outer - inner) + 1)]
    for step in range(ANGLES):
        angle = step * 2 * math.pi / ANGLES
        cos, sin = math.cos(angle), math.sin(angle)
        for radius in radii:
            px, py = round(x + radius * cos), round(y + radius * sin)
            if 0 <= px < width and 0 <= py < height and classes[py * width + px] & GOLD:
                hits += 1
                break
    return hits / ANGLES


def read_classes(tree, width, height, classes, subtrees=None):
    """The best Reading of a picture's pixel classes over the sub-trees, or None when no tree fits it."""
    found = rings(width, height, classes)
    best = None
    for subtree in subtrees or tree.trees:
        points = {ident: (tree.nodes[ident]["x"], tree.nodes[ident]["y"]) for ident in tree.members(subtree)}
        placed = fit(points, found) if len(points) >= 3 else None
        if placed is None or placed[3] < MIN_MATCHES:
            continue
        if best is None or placed[3] > best[1][3]:
            best = subtree, placed, points
    if best is None:
        return None
    subtree, (scale, dx, dy, count), points = best
    reading = Reading(subtree, {}, scale=scale, matches=count)
    for ident, (tx, ty) in points.items():
        node = tree.nodes[ident]
        inner = RING.get(node["kind"], RING["notable"])
        x, y = scale * tx + dx, scale * ty + dy
        reach = (inner + BAND[1]) * scale + 2
        margin = min(x - reach, y - reach, width - 1 - reach - x, height - 1 - reach - y)
        if margin < 0:
            continue
        share = _band_share(width, height, classes, x, y, (inner + BAND[0]) * scale, (inner + BAND[1]) * scale)
        allocated = share >= ALLOCATED_SHARE
        reading.seen[ident] = (allocated, margin)
        if allocated and node.get("choices"):
            reading.options[ident] = read_digit(width, height, classes, x, y, inner * scale, len(node["choices"]))
    return reading


def read_picture(tree, picture, subtrees=None):
    picture = scaled(picture)
    return read_classes(tree, picture.width, picture.height, pixel_classes(picture), subtrees)


def merge(tree, readings):
    """One Import from the readings of the same sub-tree; None without readings. Each node counts as the picture
    shows it farthest from its edge, so a node cut by one picture's edge or the game's title comes from the other."""
    readings = [reading for reading in readings if reading is not None]
    if not readings:
        return None
    subtree = Counter(reading.subtree for reading in readings).most_common(1)[0][0]
    best = {}
    for reading in readings:
        if reading.subtree != subtree:
            continue
        for ident, (allocated, margin) in reading.seen.items():
            if ident not in best or margin > best[ident][1]:
                best[ident] = (allocated, margin, reading.options.get(ident))
    start = tree.starts[subtree]
    nodes = {ident for ident, (allocated, _, _) in best.items() if allocated and ident != start}
    choices, unread = {}, set()
    for ident in nodes:
        options = tree.nodes[ident].get("choices") or ()
        if not options:
            continue
        number = best[ident][2]
        if number is None:
            unread.add(ident)
        else:
            choices[ident] = options[number - 1]["id"]
    unseen = {ident for ident in tree.members(subtree) if ident not in best and ident != start}
    return Import(subtree, nodes, choices, unread, unseen)


def apply_import(allocation, result, keep_choices=None):
    """The allocation with result's sub-tree replaced by what the game showed. An option the pictures could not read
    keeps the one picked before, if any."""
    from poe2_atlas_tree import AtlasAllocation

    tree = allocation.tree
    keep_choices = allocation.choices if keep_choices is None else keep_choices
    others = {ident for ident in allocation.nodes if tree.tree_of(ident) != result.subtree}
    choices = {ident: option for ident, option in allocation.choices.items() if ident in others}
    choices.update({ident: keep_choices[ident] for ident in result.unread if ident in keep_choices})
    choices.update(result.choices)
    return AtlasAllocation(tree, others | result.nodes, choices)


def counters(lines):
    """The fractions such as 47/75 in the game's text (Windows' text recognition of the same picture)."""
    found = []
    for line in lines:
        text = line[0] if isinstance(line, (tuple, list)) else str(line)
        for spent, points in COUNTER.findall(text):
            spent, points = int(spent), int(points)
            if 0 < points <= 200 and spent <= points and (spent, points) not in found:
                found.append((spent, points))
    return found


def counter_check(result, fractions):
    """("ok", fraction) when the game's counter shows the points read, ("differs", fraction) when its one counter
    shows others, None when nothing can be said: no counter read, or part of the tree not in any picture yet."""
    if result is None or result.unseen:
        return None
    for fraction in fractions:
        if fraction[0] == result.points:
            return "ok", fraction
    if len(fractions) == 1:
        return "differs", fractions[0]
    return None


# Digits on choice nodes ---------------------------------------------------------------------------------------------
# A box around a choice node's centre, in its inner radius, cut into a grid; each cell how much of it is pale gold.
DIGIT_BOX = (.55, .8)
GRID_W, GRID_H = 6, 9
DIGIT_SHIFT = 3  # pixels the digit may sit off the predicted centre
# The digits of the game's choice nodes, each cell 0 to 9, averaged from Fabi's pictures of 18.12.2026 (24 nodes).
# A node whose option count reaches a missing digit (4, 5, 7, 8) is read only when the match is very clear.
TEMPLATES = {
    1: "115700142811002822113932323932212941012941101930001930",
    2: "462720500073101157000057000075000280000650003300034002",
    3: "352330300154011164122361226862100287101139101208601114",
    6: "000310006200065000181000661353840006920008840004660003",
}
TEMPLATE_DIGITS = frozenset(TEMPLATES)


def digit_cells(width, height, classes, x, y, radius):
    """The pale gold in the box around (x, y) as GRID_W × GRID_H values 0..9."""
    box_w, box_h = DIGIT_BOX[0] * radius, DIGIT_BOX[1] * radius
    left, top = x - box_w / 2, y - box_h / 2
    cells = []
    for row in range(GRID_H):
        for column in range(GRID_W):
            hits = 0
            for sub_y in range(3):
                py = int(top + (row + (sub_y + .5) / 3) * box_h / GRID_H)
                if not 0 <= py < height:
                    continue
                base = py * width
                for sub_x in range(3):
                    px = int(left + (column + (sub_x + .5) / 3) * box_w / GRID_W)
                    if 0 <= px < width and classes[base + px] & LIGHT:
                        hits += 1
            cells.append(hits)
    return tuple(cells)


def _distance(cells, template):
    return sum((value - int(code)) ** 2 for value, code in zip(cells, template))


def digit_scores(width, height, classes, x, y, radius, count):
    """(distance, number) for every digit with a template that can be one of count options, best first."""
    shifted = [digit_cells(width, height, classes, x + dx, y + dy, radius)
               for dx in range(-DIGIT_SHIFT, DIGIT_SHIFT + 1) for dy in range(-DIGIT_SHIFT, DIGIT_SHIFT + 1)]
    return sorted((min(_distance(cells, template) for cells in shifted), number)
                  for number, template in TEMPLATES.items() if number <= count)


def read_digit(width, height, classes, x, y, radius, count):
    """The number on a choice node (its option, from 1), or None when the match is not clear."""
    scores = digit_scores(width, height, classes, x, y, radius, count)
    if not scores:
        return None
    best, number = scores[0]
    second = scores[1][0] if len(scores) > 1 else None
    missing = any(digit not in TEMPLATE_DIGITS for digit in range(1, count + 1))
    limit, margin = (240, 1.0) if missing else (420, .25)
    if best > limit or (second is not None and second - best < margin * max(best, 1)):
        return None
    return number
