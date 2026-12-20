"""The rewards of the Runeshape Combinations book ("Runenform-Kombinationen") and their prices.

The book lists what each Remnant recipe gives: currency such as "1x Thaumaturgic Flux (Level 19)", Kalguuran gems
("Skill Level 20: Verisium Manifestations", "Support: Scouring Flame") and Verisium ("Verisium Pile"). With the book
open the player presses the hotkey; the Runbook reads the game picture (no input to the game, GGG's rule of one
action per key press counts only those) and prices each row it recognises: currency from the market prices, a gem from one Trade search per gem and level (poe.ninja
lists no Kalguuran gems), kept an hour. Without a reading (Linux, or no book found) the overview lists what the book
can give, by value.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import get_close_matches
from functools import lru_cache
import logging
from queue import SimpleQueue
from statistics import median
import re
import threading
from time import monotonic, sleep
from types import SimpleNamespace

from poe2_lexicon import catalogue, lexicon_item_available
from poe2_market import QUOTE_UNITS, MarketQuote, market_item_key, market_quote, readable_unit
from poe2_overlay_lookup import search_text


# The Kalguuran gems: base items with the tag "runeforged" in the 1.0 client (Spieldaten 1.0.0.5.2, BaseItemTypes),
# without their ascendancy copies, by their Lexicon catalogue keys. Names in both languages come from the catalogue.
KALGUURAN_SKILLS = (
    "VerisiumManifestationPlayer", "PoweredByVerisiumPlayer", "MetaRemnantsOfKalguurPlayer", "GrimPillarsPlayer",
    "BitterDeadPlayer", "LeylinesPlayer", "FrostflameNovaPlayer", "HollowShellPlayer", "RefutationPlayer",
    "CurseOfRepulsionPlayer", "TriskelionCascadePlayer", "SkyfallPlayer", "DetonateLivingPlayer",
    "AnimusExchangePlayer", "EternalMarchPlayer", "WardboundMinionsPlayer", "FragmentsOfThePastPlayer",
    "ConductiveRunesPlayer", "MetaAnimusSplintersPlayer", "RunicReprievePlayer", "VoltaicBarrierPlayer",
    "ExplosiveTransmutationPlayer", "RainOfBladesPlayer",
)
KALGUURAN_SUPPORTS = (
    "SupportScouringFlamePlayer", "SupportRuneforgedBladesPlayer", "SupportConcussiveRunesPlayer",
    "SupportRunicInfusionPlayer", "SupportOlrothsHubrisPlayer", "SupportRunicExtractionPlayer",
    "SupportFistOfKalguurPlayer", "SupportHealingRunesPlayer", "SupportOlrothsConvictionPlayer",
)
# The highest level of a Kalguuran gem the book offers; "Skill: …" without a level gives the gem at level 1.
GEM_LEVEL_MAX = 20
# The book's flux and its Verisium, by English name.
FLUX = "Thaumaturgic Flux"
VERISIUM = "Verisium"

# How close a read line must come to a name (difflib ratio). OCR mistakes cost a letter or two; any other text on
# screen (chat, labels) differs by whole words.
MATCH_CUTOFF = .84
# Words of a gem row's caption before the colon, in both client languages.
SKILL_WORDS = {"skill", "fertigkeit", "fertigkeiten", "fertigkeitsgemme", "gem", "gemme"}
SUPPORT_WORDS = {"support", "unterstutzung", "unterstutzungsgemme", "unterstutzungen"}
PILE_WORDS = {"pile", "haufen", "stapel", "berg"}
# "1x ", which the OCR may read as "Ix ", "lx " or "|x ".
_COUNT = re.compile(r"^\W*([0-9il|]{1,3})\s*[x×]\s+", re.I)
_LEVEL = re.compile(r"\(?\b(?:level|stufe|lvl|lv)\.?\s*([0-9ilo|]{1,2})\b\)?", re.I)
_DIGITS = str.maketrans("ilo|IO", "110110")
# Names hold no digits: a 1 or 0 the OCR read in a name is an l or o ("Grim Pi11ars").
_LETTERS = str.maketrans("10", "lo")


@dataclass(frozen=True)
class BookLine:
    """One line of text the OCR read, with its box (x, y, width, height) on screen."""
    text: str
    box: tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass(frozen=True)
class BookReward:
    """A reward row of the book. kind: "item" (market price), "skill" or "support" (Trade search), "verisium", or
    "other": a row of the book the Runbook cannot price, such as "Unique Jewellery" (which item it gives is not
    known), named by its text. counted: the row writes its count, "1x Regal Orb" as well as "3x Exalted Orb"."""
    kind: str
    name: str
    level: int | None = None
    count: int = 1
    line: BookLine | None = None
    counted: bool = False

    @property
    def gem(self):
        return self.kind in ("skill", "support")

    def market_key(self):
        """(category, key) of the market price, None for gems and items the market does not list."""
        if self.kind == "verisium":
            return market_item_key(VERISIUM)
        return market_item_key(self.name, self.level) if self.kind == "item" else None

    def label(self, language):
        if self.kind == "other":
            return self.name
        name = _german_names().get(self.name, self.name) if language == "de" else self.name
        if self.kind == "item" and self.level is not None:
            name = f"{name} ({'Stufe' if language == 'de' else 'Level'} {self.level})"
        if self.kind == "verisium":
            return "Verisium-Haufen" if language == "de" else "Verisium Pile"
        prefix = f"{self.count}× " if self.kind == "item" and self.count > 1 else ""
        return prefix + name


def _number(text):
    digits = text.translate(_DIGITS)
    return int(digits) if digits.isdigit() else None


@lru_cache(maxsize=1)
def _gem_index():
    """search key of each gem name, English and German -> (English name, "skill" or "support")."""
    data = catalogue()
    index = {}
    for kind, rows in (("skill", data["skills"]), ("support", data["supports"])):
        for row in rows.values():
            name = row.get("name")
            if not name:
                continue
            for label in (name, row.get("de")):
                if label:
                    index.setdefault(search_text(label), (name, kind))
    return index


@lru_cache(maxsize=1)
def _item_index():
    """search key of each currency name without its level, English and German -> English name without level."""
    index = {}
    for item in catalogue()["items"]:
        if item.get("kind") != "currency" or not lexicon_item_available(item) or not item.get("name"):
            continue
        english = _without_level(item["name"])
        for label in (item["name"], item.get("de")):
            if label:
                index.setdefault(search_text(_without_level(label)), english)
    return index


@lru_cache(maxsize=1)
def _german_names():
    names = {}
    data = catalogue()
    for rows in (data["skills"].values(), data["supports"].values()):
        for row in rows:
            if row.get("name") and row.get("de"):
                names.setdefault(row["name"], row["de"])
    for item in data["items"]:
        if item.get("kind") == "currency" and item.get("name") and item.get("de"):
            names.setdefault(_without_level(item["name"]), _without_level(item["de"]))
    return names


def _without_level(name):
    return re.sub(r"\s*\((?:Level|Stufe) \d+\)\s*$", "", name).strip()


def _closest(key, index):
    key = key.translate(_LETTERS)
    if not key or len(key) < 4:
        return None
    if key in index:
        return index[key]
    match = get_close_matches(key, index, n=1, cutoff=MATCH_CUTOFF)
    return index[match[0]] if match else None


def read_reward(line):
    """The reward a line of the book names, or None for any other text."""
    text = line.text.replace(";", ":").strip()
    caption, colon, rest = text.partition(":")
    if colon:
        words = set(search_text(caption).split())
        gem = _closest(search_text(rest), _gem_index())
        if gem and (words & (SKILL_WORDS | SUPPORT_WORDS) or len(words) <= 3):
            name, kind = gem
            if words & SUPPORT_WORDS:
                kind = "support"
            level = _LEVEL.search(caption)
            number = _number(level[1]) if level else None
            if number is not None and not 1 <= number <= GEM_LEVEL_MAX:
                number = None
            # Support gems have no level; a skill row without one gives the gem at level 1.
            return BookReward(kind, name, number or (None if kind == "support" else 1), line=line)
    words = search_text(text).split()
    if VERISIUM.casefold() in words and PILE_WORDS & set(words) and len(words) <= 4:
        return BookReward("verisium", VERISIUM, line=line)
    count = 1
    if counted := _COUNT.match(text):
        count = _number(counted[1]) or 1
        text = text[counted.end():]
    level = None
    if match := _LEVEL.search(text):
        level = _number(match[1])
        text = text[:match.start()] + text[match.end():]
    name = _closest(search_text(text), _item_index())
    if not name:
        return None
    return BookReward("item", name, level, max(1, count), line=line, counted=counted is not None)


# The book counts as closed when this share of its picture changed by more than BOOK_PIXEL_CHANGE grey steps: a tooltip
# over a row covers less of it, the game behind a closed book nearly all (Fabi, 18.12.2026).
BOOK_CLOSED_SHARE = .6
BOOK_PIXEL_CHANGE = 28


def changed_share(before, after, step=BOOK_PIXEL_CHANGE):
    """The share of pixels of two equal grey pictures (capture_game_area) that differ by more than `step`; None
    for pictures that cannot be compared."""
    if not before or len(before) != len(after):
        return None
    return sum(abs(first - second) > step for first, second in zip(before, after)) / len(before)


def book_area(rewards):
    """(x, y, width, height) on screen around the book's rows that were read."""
    boxes = [reward.line.box for reward in rewards]
    left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
    right, bottom = max(box[0] + box[2] for box in boxes), max(box[1] + box[3] for box in boxes)
    return left, top, right - left, bottom - top


# The game draws the book the same way each time (Fabi, 19.12.2026): its rows sit on a fixed grid. Two readings put
# the rows at the same place when they differ by at most half a row and their row distances by at most this share.
GRID_PITCH_TOLERANCE = .1


@dataclass(frozen=True)
class BookGrid:
    """Where the book's rows sit on screen: the right edge they are set flush to, the centre of the first row and the
    distance from one row to the next."""
    right: float
    origin: float
    pitch: float

    def slot(self, y):
        """The centre of the row nearest to the height `y`: a row the OCR read a little off stands on the grid."""
        return self.origin + max(0, round((y - self.origin) / self.pitch)) * self.pitch

    def matches(self, other):
        """Whether `other` puts the rows at the same place, within half a row."""
        half = self.pitch / 2
        return (abs(self.right - other.right) <= half and abs(self.origin - other.origin) <= half
                and abs(self.pitch - other.pitch) <= self.pitch * GRID_PITCH_TOLERANCE)

    def offset(self, other):
        """(right, down) in pixels from this grid to `other`."""
        return other.right - self.right, other.origin - self.origin


def book_grid(rewards):
    """The grid of the rows that were read; None for fewer than two rows on separate lines."""
    boxes = [reward.line.box for reward in rewards if reward.line is not None and reward.line.box[3] > 0]
    if len(boxes) < 2:
        return None
    height = median(box[3] for box in boxes)
    centres = sorted(box[1] + box[3] / 2 for box in boxes)
    # Rows the OCR missed leave a gap of two or more rows; two lines of one row none.
    gaps = [after - before for before, after in zip(centres, centres[1:]) if after - before > height / 2]
    if not gaps:
        return None
    step = median(gaps)
    pitch = sum(gaps) / sum(max(1, round(gap / step)) for gap in gaps)
    origin = median(centre - round((centre - centres[0]) / pitch) * pitch for centre in centres)
    return BookGrid(median(box[0] + box[2] for box in boxes), origin, pitch)


# The price column beside the book, variant C of the draft (Fabi, 20.12.2026): one column at the book's edge, each row
# at the height of its row in the game, the best row green. Its sizes are shares of the distance between two rows of a
# full book, measured on Fabi's picture (rows COLUMN_PITCH px apart): a row of the column 64 px high (the chips before
# 40), the price 35 px, its currency's picture 52 px (twice the 26 before).
COLUMN_PITCH = 83
COLUMN_SIZES = {
    "row": 64, "price": 35, "unit": 52, "small": 21, "head": 48, "title": 23, "close": 20,
    # The panel: its rows `inset` from its edge, their content `pad` from theirs, `space` between count, price and
    # note; `gap` under the title, `foot` under the last row; the lines between rows end `line` from the edge.
    "inset": 6, "pad": 12, "space": 8, "gap": 5, "foot": 8, "radius": 16, "cell_radius": 12, "line": 16,
    # The least width: the draft's 214 px.
    "width": 214,
}
# Without a grid (a single row read) the rows' distance from the height of the OCR's line (Fabi's book: 95 of 38).
PITCH_PER_LINE = 2.5
PITCH_RANGE = (30, 240)
# The least sizes on a small screen, in pixels.
COLUMN_LEAST = {"price": 12, "small": 10, "title": 11, "close": 10, "unit": 16, "row": 22}
# Letters that reach below the line: a line with one of them is about DESCENDER_SHARE as high as one without (Fabi's
# 4K book: "Verisium Pile" 30 px, "Skill Level 20: Powered by Verisium" 36 px). The share errs low: the column
# rather comes out a little smaller than larger than at a full book.
DESCENDERS = frozenset("gjpqy(),;")
DESCENDER_SHARE = 1.2


def book_pitch(rewards, grid=None):
    """The distance between two of the book's rows on screen: the grid's (the rows' own without one), else from the
    height of the lines read."""
    grid = grid or book_grid(rewards)
    if grid is not None:
        pitch = grid.pitch
    else:
        heights = [reward.line.box[3] for reward in rewards if reward.line is not None and reward.line.box[3] > 0]
        pitch = PITCH_PER_LINE * median(heights) if heights else COLUMN_PITCH
    return min(PITCH_RANGE[1], max(PITCH_RANGE[0], pitch))


def writing_pitch(rewards):
    """The distance of a full book's rows at the size of the book's writing, None without a line read: PITCH_PER_LINE
    times the highest line, a line without descenders counted DESCENDER_SHARE higher."""
    heights = [box[3] * (1 if DESCENDERS & set(reward.line.text) else DESCENDER_SHARE) for reward in rewards
               if reward.line is not None and (box := reward.line.box)[3] > 0]
    return PITCH_PER_LINE * max(heights) if heights else None


def size_pitch(rewards, grid=None):
    """The row distance the column takes its sizes from: the book's (book_pitch), at most that of a full book at the
    size of its writing (writing_pitch). Fabi, 20.12.2026: two rows with their combination's pictures above them
    stand 162 px apart, where a full book's stand 95, and the column's title, prices and pictures grew with them. Its
    rows keep the book's own distance."""
    pitch = book_pitch(rewards, grid)
    writing = writing_pitch(rewards)
    if writing is not None:
        pitch = min(pitch, max(PITCH_RANGE[0], writing))
    return pitch


def column_sizes(pitch):
    """The column's sizes in pixels at the row distance `pitch` (size_pitch), as COLUMN_SIZES at COLUMN_PITCH."""
    return SimpleNamespace(**{name: max(COLUMN_LEAST.get(name, 1), round(pitch * value / COLUMN_PITCH))
                              for name, value in COLUMN_SIZES.items()})


def column_lines(centres, pitch):
    """Heights of the lines between the column's rows: halfway between two neighbours, and where the OCR missed rows
    between them half a row from each, so no line runs through a row."""
    rows = sorted(set(round(centre, 1) for centre in centres))
    lines = []
    for above, below in zip(rows, rows[1:]):
        if below - above <= 1.5 * pitch:
            lines.append((above + below) / 2)
        else:
            lines += [above + pitch / 2, below - pitch / 2]
    return lines


def row_worth(reward, quote, gem_state=None):
    """What a row gives, in Divine Orbs: a stack all its pieces, a gem its Trade price. None for Verisium (a pile of
    unknown size) and rows without a price."""
    if reward.kind == "item" and quote is not None:
        return quote.priced_in("Divine Orb").value * reward.count
    if reward.gem and gem_state and gem_state[0] == "ok":
        return gem_state[2].priced_in("Divine Orb").value
    return None


def best_row(rewards, quotes, gem_states):
    """The index of the most valuable row (green in the column), None without a price."""
    worth = {index: value for index, reward in enumerate(rewards)
             if (value := row_worth(reward, quotes.get(index), gem_states.get(index))) is not None}
    return max(worth, key=worth.get) if worth else None


# The column names every price in one currency (Fabi, 20.12.2026: a row with several pictures of currency confused):
# one picture repeats down the column and the rows compare at a glance. A row that would read PANEL_UNIT_MAX or more
# in it ("300" Exalted Orbs for a gem worth a Divine Orb) reads in its own currency instead.
PANEL_UNIT_MAX = 100


def row_quote(reward, quote, gem_state=None):
    """The price of one piece of a row: its market price, a gem's Trade price; None without one."""
    if reward.gem:
        return gem_state[2] if gem_state and gem_state[0] == "ok" else None
    return quote


def piece_values(reward, quote):
    """{currency: value} of one piece of the row in each currency of QUOTE_UNITS its price has a rate for. The item
    itself is worth one of its own, which the market leaves out (an Exalted Orb, one Exalted Orb)."""
    if quote is None:
        return {}
    values = {unit: value for unit, value in quote.values if unit in QUOTE_UNITS} or {quote.unit: quote.value}
    if reward.kind == "item" and reward.name in QUOTE_UNITS:
        values[reward.name] = 1.0
    return values


def column_unit(rewards, quotes, gem_states):
    """The column's currency: the one most of its rows read best in, a piece each (readable_unit); a tie goes to the
    best row's, else to the more valuable currency. None without a price."""
    units = {}
    for index, reward in enumerate(rewards):
        values = piece_values(reward, row_quote(reward, quotes.get(index), gem_states.get(index)))
        if values:
            units[index] = readable_unit(values)
    if not units:
        return None
    counts = {unit: list(units.values()).count(unit) for unit in set(units.values())}
    most = max(counts.values())
    tied = sorted((unit for unit in counts if counts[unit] == most),
                  key=lambda unit: QUOTE_UNITS.index(unit) if unit in QUOTE_UNITS else len(QUOTE_UNITS))
    best = units.get(best_row(rewards, quotes, gem_states))
    return best if best in tied else tied[0]


def column_price(reward, quote, unit):
    """(value, currency) of one piece of the row in the column's currency `unit`, or in its own where it has no rate
    for it or would read PANEL_UNIT_MAX or more in it; None without a price."""
    values = piece_values(reward, quote)
    if not values:
        return None
    if unit in values and values[unit] < PANEL_UNIT_MAX:
        return values[unit], unit
    own = readable_unit(values)
    return values[own], own


def read_book(lines):
    """The rows of the book among the lines the OCR read on screen, top to bottom: each reward it recognises, and the
    rows beside them it cannot price (other_rows). A line counts as a row of the book only beside the others: the book
    sets its rows flush right, so a stray match elsewhere on screen stays out."""
    rewards, rest = [], []
    for line in lines:
        if reward := read_reward(line):
            rewards.append(reward)
        else:
            rest.append(line)
    boxed = [reward for reward in rewards if reward.line.box[2] > 0]
    if len(boxed) >= 2:
        right = median(box[0] + box[2] for box in (reward.line.box for reward in boxed))
        height = median(reward.line.box[3] for reward in boxed) or 1
        rewards = [reward for reward in rewards if not reward.line.box[2]
                   or abs(reward.line.box[0] + reward.line.box[2] - right) <= 2 * height]
    return sorted((*rewards, *other_rows(rewards, rest)), key=lambda reward: reward.line.box[1])


# A line the Runbook cannot price is a row of the book where it stands like one (Fabi, 20.12.2026: every row of the
# book gets its row in the column, "Unique Jewellery" a dash): at most OTHER_EDGE of a row's writing off the rows'
# right edge, OTHER_HEIGHT times as high, at most OTHER_SLOT of a row off its place on their grid, and in an unbroken
# run of rows with the rewards read.
OTHER_EDGE = 1.0
OTHER_HEIGHT = (.6, 1.6)
OTHER_SLOT = .25


def other_rows(rewards, lines):
    """The rows of the book among `lines` (no reward) beside the rewards read, as rows of kind "other"."""
    boxes = [reward.line.box for reward in rewards if reward.line is not None and min(reward.line.box[2:]) > 0]
    if not boxes:
        return []
    right = median(box[0] + box[2] for box in boxes)
    height = median(box[3] for box in boxes)
    grid = book_grid(rewards) or BookGrid(right, boxes[0][1] + boxes[0][3] / 2, PITCH_PER_LINE * height)

    def row(centre):
        return round((centre - grid.origin) / grid.pitch)

    taken = {row(box[1] + box[3] / 2) for box in boxes}
    found = {}
    for line in lines:
        x, y, width, tall = line.box
        centre = y + tall / 2
        if (width <= 0 or not OTHER_HEIGHT[0] * height <= tall <= OTHER_HEIGHT[1] * height
                or abs(x + width - right) > OTHER_EDGE * height
                or abs(centre - grid.origin - row(centre) * grid.pitch) > OTHER_SLOT * grid.pitch
                or row(centre) in taken or len(search_text(line.text).replace(" ", "")) < 3):
            continue
        found.setdefault(row(centre), line)
    # Between the rewards each row belongs to the book; above and below only an unbroken run of them.
    first, last = min(taken), max(taken)
    keep = [index for index in found if first < index < last]
    for start, step in ((first - 1, -1), (last + 1, 1)):
        index = start
        while index in found:
            keep.append(index)
            index += step
    return [BookReward("other", found[index].text.strip(), line=found[index]) for index in sorted(keep)]


def gem_item_text(reward):
    """The gem as the game copies it, for the price check: a Trade search by name and gem level."""
    kind = "Support Gems" if reward.kind == "support" else "Skill Gems"
    level = f"\n--------\nLevel: {reward.level}" if reward.level else ""
    return f"Item Class: {kind}\nRarity: Gem\n{reward.name}{level}"


def reward_quote(reward, snapshots):
    """The market price of a reward from {category: snapshot}, None for gems and while the prices are missing.
    A row gives `count` items; the quote is for one."""
    key = reward.market_key()
    return market_quote(snapshots.get(key[0]), *key) if key else None


def book_overview(snapshot):
    """What the book can give, without reading it: every Thaumaturgic Flux the Verisium prices list, most valuable
    first, then Verisium itself, then the Kalguuran gems (skills, then supports)."""
    flux = []
    for row in snapshot.rows if snapshot else ():
        if row.variant or not row.name.startswith(FLUX) or (level := re.search(r"\(Level (\d+)\)$", row.name)) is None:
            continue
        flux.append(BookReward("item", FLUX, int(level[1])))
    snapshots = {"Verisium": snapshot}

    def worth(reward):
        quote = reward_quote(reward, snapshots)
        return -(quote.priced_in("Divine Orb").value if quote else 0), -(reward.level or 0)

    data = catalogue()
    gems = [BookReward("skill", data["skills"][key]["name"], GEM_LEVEL_MAX) for key in KALGUURAN_SKILLS
            if key in data["skills"]]
    gems += [BookReward("support", data["supports"][key]["name"]) for key in KALGUURAN_SUPPORTS
             if key in data["supports"]]
    return (*sorted(flux, key=worth), BookReward("verisium", VERISIUM), *gems)


# A gem's price: the median of the cheapest GEM_LISTINGS instant-buyout listings of one Trade search by its name and
# level (19.12.2026: Scouring Flame from 20 Chaos, about a Divine Orb; most level 20 skills 1 Chaos; Runeforged Blades
# 1 Exalted Orb). A price holds GEM_PRICE_SECONDS; a failed search is asked again after GEM_RETRY_SECONDS.
GEM_LISTINGS = 5
GEM_PRICE_SECONDS = 3600
GEM_RETRY_SECONDS = 120
# The book's searches leave the price check room: they wait while the fullest search window of the Runbook has fewer
# than GEM_SPARE searches left, at most GEM_PATIENCE seconds per gem, then the rest of the book stays without a price.
GEM_SPARE = 2
GEM_PATIENCE = 45
GEM_REASON = "Runenbuch-Gem"


def gem_key(reward):
    """(name, level) of a book gem's price: a support has no level."""
    return reward.name, reward.level if reward.kind == "skill" else None


def gem_payload(reward):
    """The Trade search for a gem of the book: its name, exactly its level, instant buyout only, cheapest first."""
    from poe2_build_interchange import _pob_item
    from poe2_item_actions import market_search_payload, trade_item

    item = trade_item(_pob_item(SimpleNamespace(text=gem_item_text(reward))))
    payload = market_search_payload(item, set(), status="securable")
    if reward.kind == "skill" and reward.level:
        filters = payload["query"].setdefault("filters", {}).setdefault("misc_filters", {}).setdefault("filters", {})
        filters["gem_level"] = {"min": reward.level, "max": reward.level}
    return payload


def gem_value(offers, rates):
    """A gem's price in the rates' unit (Divine Orbs) from its listings: the median of the cheapest GEM_LISTINGS in a
    currency with a rate; None without one."""
    values = sorted(offer.amount * rates[offer.currency] for offer in offers
                    if rates.get(offer.currency) and offer.amount > 0)[:GEM_LISTINGS]
    return median(values) if values else None


def gem_quote(value, rates, timestamp=0):
    """The price `value` (in the rates' unit) as a MarketQuote in the unit it reads best in, as the market's rows."""
    values = {unit: value / rates[unit] for unit in QUOTE_UNITS if rates.get(unit)}
    if not values:
        return None
    unit = readable_unit(values)
    return MarketQuote("Trade", None, values[unit], unit, timestamp, tuple(values.items()))


def _search_gem(league, payload):
    """The first page of listings of one Trade search, through the price check's limits."""
    from poe2_item_actions import fetch_trade_offers

    return fetch_trade_offers(league, payload, reason=GEM_REASON).offers


def _searches_left():
    """Searches the Runbook may still send in its fullest window, None while none counts."""
    from poe2_item_actions import TRADE_SEARCH_LIMIT

    state = TRADE_SEARCH_LIMIT.state("search")
    if state is None:
        return None
    return 0 if state.blocked or state.wait else state.allowed - state.used


class GemPrices:
    """The Trade prices of the book's gems, shared by every press of the hotkey. A thread asks GGG for one gem after
    another, each with one search and one fetch through the price check's limits, and keeps the price an hour.

    price(reward) gives ("ok", value, quote), ("wait",) while asked, ("none",) without listings, ("off",) where the
    Trade could not be asked (limit, no connection), None for a gem not asked yet."""

    def __init__(self, search=_search_gem, left=_searches_left, clock=monotonic, pause=sleep):
        self.search, self.left, self.clock, self.pause = search, left, clock, pause
        self.known = {}
        self.lock = threading.Lock()
        self.jobs = None

    def price(self, reward):
        with self.lock:
            entry = self.known.get(gem_key(reward))
        if entry is None:
            return None
        when, state = entry
        if state[0] == "wait":
            return state
        age = self.clock() - when
        return state if age < (GEM_PRICE_SECONDS if state[0] in ("ok", "none") else GEM_RETRY_SECONDS) else None

    def ask(self, rewards, league, rates):
        """Asks the Trade for the gems among `rewards` without a price that still holds; True while any is asked."""
        if not rates:
            return False
        asked = False
        for reward in rewards:
            if not reward.gem:
                continue
            state = self.price(reward)
            if state is None:
                with self.lock:
                    self.known[gem_key(reward)] = (self.clock(), ("wait",))
                self._queue().put((reward, league, dict(rates)))
                asked = True
            asked |= state is not None and state[0] == "wait"
        return asked

    def waiting(self, rewards):
        return any(reward.gem and (state := self.price(reward)) is not None and state[0] == "wait"
                   for reward in rewards)

    def _queue(self):
        if self.jobs is None:
            self.jobs = SimpleQueue()
            threading.Thread(target=self._work, name="runeshape-gems", daemon=True).start()
        return self.jobs

    def _work(self):
        while True:
            reward, league, rates = self.jobs.get()
            self._settle(reward, self._price(reward, league, rates))

    def _settle(self, reward, state):
        with self.lock:
            self.known[gem_key(reward)] = (self.clock(), state)

    def _price(self, reward, league, rates):
        from poe2_item_actions import TradeOfferError

        waited = 0.0
        while (left := self.left()) is not None and left < GEM_SPARE:
            if waited >= GEM_PATIENCE:
                return ("off",)
            self.pause(1.0)
            waited += 1.0
        try:
            offers = self.search(league, gem_payload(reward))
        except (TradeOfferError, OSError, ValueError, KeyError):
            logging.info("Runenbuch: kein Trade-Preis für %s (Stufe %s).", reward.name, reward.level, exc_info=True)
            return ("off",)
        value = gem_value(offers, rates)
        if value is None:
            return ("none",)
        return ("ok", value, gem_quote(value, rates))
