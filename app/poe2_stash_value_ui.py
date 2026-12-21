"""Alt+R over a special stash tab: what the open tab is worth, beside it (prototype, Fabi 19.12.2026).

The Runeshape book's key (poe2_runeshape_ui) asks the StashScanner first. It takes one picture of the game and reads it
in a thread (poe2_stash_value): when a Currency, Ritual or Abyss tab is open, a window right of the tab shows the
total at the cached market prices and the stacks it is mostly made of; otherwise the key does what it did before.
Each scan leaves its picture and reading in the profile folder (stash-scans), so a tab the scan missed can be looked
at afterwards.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import queue
from threading import Thread
import time
import tkinter as tk
import tkinter.font as tkfont
from types import SimpleNamespace

from poe2_build_art import build_icon
from poe2_build_import_interface_controls import Pill
from poe2_market import market_unit_art
from poe2_overlay_controls import BrandTitle, brand_sand
from poe2_overlay_theme_art import mix_color
from poe2_price_summary import price_text
from poe2_runeshape import changed_share
from poe2_runeshape_ui import BEST, ITEM_ICON, PRICE_ICON, _PriceWindow
from poe2_stash_value import (LOW_SEEN, Picture, UNITS_HIGH, find_tab, price_categories, read_stacks,
                              stash_worth)

# How often the window looks for the scan's result (ms).
SCAN_POLL = 40
# The rows the window names; the rest is summed in one line.
TOP_ROWS = 7
WIDTH = 340
# Where the window stands: this many units right of the tab.
GAP = 24
# The tab's picture is compared with the one read every WATCH_POLL ms; changed this much this many times in a row,
# the stash closed or another tab opened, and the window goes. Item tooltips cover less of the tab.
WATCH_POLL = 700
WATCH_CHANGED = .6
WATCH_CLOSED = 3
SCAN_FOLDER = "stash-scans"
# The scan's picture: the tab and this many units around it (not the chat below, not the rest of the screen).
SCAN_MARGIN = 24
# The stash stands at the same place for a picture size: once a tab was found surely (CORNER_SEEN), the next scans
# look only there, and after RECHECK presses without a tab there the whole picture again.
CORNER_SEEN = .6
RECHECK = 4


def _text(app, german, english):
    return english if app.language == "en" else german


class StashScanner:
    """One scan per press; the window it opens; the look at the tab while the window shows."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.busy = False
        self.poll_job = None
        self.watch = None
        self.watch_job = None
        self.last = None  # (view, placement) of the last tab found
        self.corners = {}  # {(width, height): (left, top) units of the tab found there}
        self.misses = 0  # presses in a row without a tab at the known corner

    def press(self, fallback):
        """Scans the game's picture for a special stash tab. True when the press is the scan's: the window, or the
        `fallback` once the scan found no tab. False when the game's picture cannot be taken here."""
        app = self.app
        if self.busy:
            return True
        native = getattr(app, "native", None)
        capture = getattr(native, "capture_game_screen", None)
        if not (capture and getattr(native, "runeshape_reading", False)) or getattr(app, "current", None) is None:
            return False
        started = time.perf_counter()
        try:
            view = native.game_panel_view()
            frame = capture(view, view[4]) if view else None
        except OSError:
            logging.exception("Stash-Wert: Spielbild nicht aufgenommen.")
            frame = None
        if not (isinstance(frame, tuple) and len(frame) == 3):
            return False
        self.close()
        width, height, pixels = frame
        picture = Picture(width, height, pixels)
        captured = time.perf_counter()
        self.busy = True
        result = queue.Queue(maxsize=1)
        directory = getattr(app, "directory", None)
        folder = Path(directory) / SCAN_FOLDER if directory else None
        size = (width, height)
        corner = self.corners.get(size)
        whole = corner is None or self.misses + 1 >= RECHECK

        def work():
            timings = {"capture": round(captured - started, 3)}
            placement = reading = None
            near = []
            try:
                placement = find_tab(picture, corner=corner, near=near) if corner else None
                if placement is None and whole:
                    placement = find_tab(picture, near=near)
                timings["find"] = round(time.perf_counter() - captured, 3)
                timings["search"] = "whole" if whole and (corner is None or placement is None) else "corner"
                if placement is not None:
                    reading = read_stacks(picture, placement)
                    timings["read"] = round(time.perf_counter() - captured - timings["find"], 3)
                    # The item names' market categories: the first time this loads the lexicon (most of a second),
                    # here rather than while the window is built.
                    price_categories(reading)
            except Exception:
                logging.exception("Stash-Wert: Lesen fehlgeschlagen.")
            result.put((placement, reading, timings))
            try:
                if folder is not None:
                    save_scan(folder, picture, placement, reading, timings, near)
            except OSError:
                logging.debug("Stash-Wert: Scan nicht gespeichert.", exc_info=True)

        Thread(target=work, name="stash-scan", daemon=True).start()
        self.poll_job = app.root.after(SCAN_POLL, lambda: self._poll(result, view, fallback, started, size))
        return True

    def _poll(self, result, view, fallback, started, size):
        self.poll_job = None
        try:
            placement, reading, timings = result.get_nowait()
        except queue.Empty:
            self.poll_job = self.app.root.after(SCAN_POLL, lambda: self._poll(result, view, fallback, started, size))
            return
        self.busy = False
        if placement is not None and placement.seen >= CORNER_SEEN:
            self.corners[size] = (placement.left, placement.top)
        self.misses = 0 if placement is not None or timings.get("search") == "whole" else self.misses + 1
        if getattr(self.app, "closed", False):
            return
        if reading is None:
            fallback()
            return
        self.last = (view, placement)
        self.window = StashValueWindow(self.app, reading, view, self).window
        timings["window"] = round(time.perf_counter() - started, 3)
        logging.info("Stash-Wert: %s, %d Stapel, %d unsicher, Zeiten %s", placement.tab.key, len(reading.stacks),
                     len(reading.unsure), timings)
        self._watch_tab(view, placement)

    def rescan(self):
        """The Neu-lesen pill: the same scan as the key, from the window."""
        self.press(lambda: None)

    def close(self):
        self._stop_watch()
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None

    def _watch_tab(self, view, placement):
        """Closes the window once the tab leaves the game's picture (stash closed, another tab)."""
        self._stop_watch()
        capture = getattr(getattr(self.app, "native", None), "capture_game_area", None)
        if capture is None or self.window is None:
            return
        area = tab_area(view, placement)
        try:
            reference = capture(view, area)
        except OSError:
            reference = None
        if reference:
            self.watch = SimpleNamespace(view=view, area=area, reference=reference, changed=0, window=self.window)
            self.watch_job = self.app.root.after(WATCH_POLL, self._check_tab)

    def _check_tab(self):
        self.watch_job = None
        watch = self.watch
        if watch is None or watch.window is not self.window or not watch.window.winfo_exists():
            self.watch = None
            return
        try:
            sample = self.app.native.capture_game_area(watch.view, watch.area)
        except OSError:
            sample = None
        share = changed_share(watch.reference, sample) if sample else None
        if share is not None:
            watch.changed = watch.changed + 1 if share >= WATCH_CHANGED else 0
            if watch.changed >= WATCH_CLOSED:
                self.close()
                return
        self.watch_job = self.app.root.after(WATCH_POLL, self._check_tab)

    def _stop_watch(self):
        if self.watch_job is not None:
            self.app.root.after_cancel(self.watch_job)
            self.watch_job = None
        self.watch = None

    def stop(self):
        """Ends the scan: a picture still read in its thread is not looked at, the next press scans afresh."""
        if self.poll_job is not None:
            self.app.root.after_cancel(self.poll_job)
            self.poll_job = None
        self.busy = False
        self.close()


def tab_area(view, placement):
    """The tab's area on screen (x, y, width, height) for capture_game_area."""
    _, x, y, _, height = view
    scale = height / UNITS_HIGH
    return (round(x + placement.left * scale), round(y + placement.top * scale), round(936 * scale),
            round(936 * scale))


def save_scan(folder, picture, placement, reading, timings, near=()):
    """The tab's part of the picture as letzter-scan.bmp and what was read in it as letzter-scan.json, with the best
    places tried (`near`). Only for a press at a stash: a tab found, or a place nearly enough for one (LOW_SEEN); a
    press for the book or the well leaves the last scan as it was."""
    from plattform import panel_bitmap

    shown = placement or next((found for found in near if found.seen >= LOW_SEEN), None)
    if shown is None:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    scale = picture.scale
    left = max(0, round((shown.left - SCAN_MARGIN) * scale))
    top = max(0, round((shown.top - SCAN_MARGIN) * scale))
    right = min(picture.width, round((shown.left + 936 + SCAN_MARGIN) * scale))
    bottom = min(picture.height, round((shown.top + 936 + SCAN_MARGIN) * scale))
    stride = picture.width * 4
    rows = b"".join(picture.pixels[y * stride + left * 4:y * stride + right * 4] for y in range(top, bottom))
    (folder / "letzter-scan.bmp").write_bytes(panel_bitmap(right - left, bottom - top, rows))
    found = None
    if placement is not None:
        found = {"tab": placement.tab.key, "left": round(placement.left, 2), "top": round(placement.top, 2),
                 "seen": round(placement.seen, 3), "score": round(placement.score, 2), "inset": placement.inset,
                 "cells": list(placement.cells)}
    stacks = [{"slot": stack.slot.id, "count": stack.count, "digits": stack.digits}
              for stack in (reading.stacks if reading else ())]
    unsure = [{"slot": stack.slot.id, "digits": stack.digits} for stack in (reading.unsure if reading else ())]
    covered = [slot.id for slot in (reading.covered if reading else ())]
    tried = [{"tab": found.tab.key, "left": round(found.left, 2), "top": round(found.top, 2),
              "seen": round(found.seen, 3), "score": round(found.score, 2), "cells": list(found.cells)}
             for found in near]
    data = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "size": [picture.width, picture.height],
            "picture": [left, top, right, bottom], "tab": found, "stacks": stacks, "unsure": unsure,
            "covered": covered, "tried": tried, "timings": timings}
    (folder / "letzter-scan.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True


class StashValueWindow(_PriceWindow):
    """Right of the tab: its total, the stacks it is mostly made of, what has no price or was not read surely."""

    def __init__(self, app, reading, view, scanner):
        super().__init__(app, scanner)
        self.reading, self.scanner = reading, scanner
        placement = reading.placement
        _, view_x, view_y, _, view_height = view
        scale = view_height / UNITS_HIGH
        px = self.px
        width = px(WIDTH)
        x = view_x + round((placement.left + 936 + GAP) * scale)
        y = view_y + round(placement.top * scale)
        native = getattr(app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        if area:
            x = max(area[0], min(x, area[2] - width))
            y = max(area[1], y)
        self.place_at = (x, y, width)
        self.shown = False
        self.state = None  # what the last draw showed
        self.draw()

    def amount(self, parent, divines, *, color=None, points=12, weight="bold", exalted_per_divine=None):
        """A value with its unit's icon: Divine Orbs from one, Exalted Orbs below when their rate is known; as the HUD
        writes prices, Divine Orbs with one decimal, Exalted Orbs whole (Fabi, 20.12.2026)."""
        unit, value = "Divine Orb", divines
        if divines < 1 and exalted_per_divine:
            unit, value = "Exalted Orb", divines * exalted_per_divine
        label = self.label(parent, price_text(value, self.app.language, unit), color=color, points=points,
                           weight=weight)
        if art := build_icon(label, market_unit_art(unit), self.px(PRICE_ICON if points >= 14 else 22)):
            label.configure(image=art, compound="right", padx=self.px(3))
            label.image = art
        return label

    def item_label(self, slot):
        return slot.label(self.names) or self.text("freies Feld", "free slot")

    def fitted(self, text, width, points, weight="normal"):
        """The text, cut with … where it would be wider than `width` pixels."""
        font = tkfont.Font(root=self.window, font=self.font(points, weight))
        if font.measure(text) <= width:
            return text
        while len(text) > 1 and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def counted(self, count, german, english, *, german_one=None, english_one=None):
        """'1 Feld' / '3 Felder': the count with the noun in its number."""
        if count == 1:
            return self.text(german_one or german, english_one or english)
        return self.text(german, english)

    def share(self, value, total):
        share = 100 * value / total
        return "< 1 %" if share < .5 else f"{round(share)} %"

    def draw(self):
        reading, px, colors = self.reading, self.px, self.colors
        muted = colors.muted
        snapshots, loading = self.snapshots(price_categories(reading))
        worth = stash_worth(reading, snapshots)
        # While prices load, the window is built anew only when a price came: no flicker every poll.
        state = (worth.total, len(worth.rows), len(worth.unpriced), loading)
        if state == self.state:
            self.wait_for_prices(loading)
            return
        self.state = state
        # The new content is built beside the old and swapped in at once.
        old, self.body = self.body, tk.Frame(self.window, bg=colors.shell)
        rate = worth.exalted_per_divine
        language = self.guide.display_language

        # Heading: the tab, its total, how many stacks it was read from.
        head = self.card(self.body, padx=14, pady=10)
        head.pack(fill="x", padx=px(8), pady=(px(8), px(4)))
        # The brand on top, the cross beside it: the stream names the tool (Fabi, 20.12.2026). The window is narrow,
        # so the function stands under "Buildschmiede Runbook".
        brand = tk.Frame(head.body, bg=head.body.cget("bg"))
        brand.pack(fill="x", pady=(0, px(8)))
        self.close_mark(brand).pack(side="right")
        name = {"de": "Truhenwert", "hybrid": "Stash-Wert"}.get(self.app.language, "Stash value")
        BrandTitle(brand, name, px=px, family=self.family, text=colors.text, sand=brand_sand(self.theme), points=12,
                   icon=36, stacked=True).pack(side="left")
        top = tk.Frame(head.body, bg=head.body.cget("bg"))
        top.pack(fill="x")
        self.label(top, reading.placement.tab.label(language), points=12, weight="bold").pack(side="left")
        Pill(top, self.text("Neu lesen", "Read again"), self.scanner.rescan, looks=self.looks, tone="plain", size=10,
             padx=8, pady=1, ground=top.cget("bg")).pack(side="right", padx=(0, px(10)))
        total = tk.Frame(head.body, bg=head.body.cget("bg"))
        total.pack(fill="x", pady=(px(6), 0))
        if worth.rows:
            self.amount(total, worth.total, color=BEST, points=18).pack(side="left")
            if rate and worth.total >= 1:
                exalted = self.label(total, f"≈ {price_text(worth.total * rate, self.app.language, 'Exalted Orb')}",
                                     color=muted, points=11)
                if art := build_icon(exalted, market_unit_art("Exalted Orb"), px(20)):
                    exalted.configure(image=art, compound="right", padx=px(3))
                    exalted.image = art
                exalted.pack(side="left", padx=(px(10), 0))
        else:
            self.label(total, self.text("Preise laden …", "Prices loading …") if loading else
                       self.text("Kein Wert", "No value"), color=muted, points=14).pack(side="left")
        count = len(reading.stacks)
        self.label(head.body, self.counted(count, f"{count} Stapel gelesen", f"{count} stacks read",
                                           english_one="1 stack read"), color=muted,
                   points=10).pack(anchor="w", pady=(px(4), 0))

        # The stacks the worth is mostly made of, the rest in one line.
        if worth.rows:
            rows = self.card(self.body, padx=12, pady=8)
            rows.pack(fill="x", padx=px(8), pady=px(4))
            shown = worth.rows[:TOP_ROWS]
            # Two lines a row: the name, and under it the count and the share; the value on the right.
            inner = px(WIDTH - 2 * 8 - 2 * 12 - 4)
            for index, (stack, value) in enumerate(shown):
                line = tk.Frame(rows.body, bg=rows.body.cget("bg"))
                line.pack(fill="x", pady=px(3))
                line.columnconfigure(1, weight=1)
                used = 0
                art = build_icon(line, market_unit_art(stack.slot.name), px(ITEM_ICON)) if stack.slot.name else None
                if art is not None:
                    picture = tk.Label(line, image=art, bg=line.cget("bg"), bd=0)
                    picture.image = art
                    picture.grid(row=0, column=0, rowspan=2, padx=(0, px(8)))
                    used += px(ITEM_ICON) + px(8)
                amount = self.amount(line, value, color=BEST if index == 0 else None, points=12,
                                     exalted_per_divine=rate)
                amount.grid(row=0, column=2, rowspan=2, sticky="e", padx=(px(8), 0))
                used += amount.winfo_reqwidth() + px(8)
                name = self.fitted(self.item_label(stack.slot), inner - used, 11)
                self.label(line, name, points=11, anchor="w").grid(row=0, column=1, sticky="w")
                detail = f"× {stack.count}"
                if worth.total > 0:
                    detail += f"  ·  {self.share(value, worth.total)}"
                self.label(line, detail, color=muted, points=9, anchor="w").grid(row=1, column=1, sticky="w")
            rest = worth.rows[TOP_ROWS:]
            if rest:
                line = tk.Frame(rows.body, bg=rows.body.cget("bg"))
                line.pack(fill="x", pady=(px(4), 0))
                self.label(line, self.counted(len(rest), f"Rest ({len(rest)} Stapel)", f"Rest ({len(rest)} stacks)",
                                              english_one="Rest (1 stack)"), color=muted, points=10).pack(side="left")
                self.amount(line, sum(value for _, value in rest), color=muted, points=11, weight="normal",
                            exalted_per_divine=rate).pack(side="right")

        # What the total leaves out.
        notes = []
        named = [stack for stack in worth.unpriced if stack.slot.name]
        if named:
            names = ", ".join(self.item_label(stack.slot) for stack in named[:6]) + (" …" if len(named) > 6 else "")
            notes.append(self.text(f"Ohne Marktpreis: {names}", f"No market price: {names}"))
        free = [stack for stack in worth.unpriced if not stack.slot.name]
        if free:
            notes.append(self.counted(
                len(free), f"{len(free)} Stapel in freien Feldern, ohne Preis",
                f"{len(free)} stacks in free slots, not priced", german_one="1 Stapel in einem freien Feld, ohne Preis",
                english_one="1 stack in a free slot, not priced"))
        if reading.unsure:
            notes.append(self.counted(
                len(reading.unsure), f"{len(reading.unsure)} Felder nicht sicher gelesen, nicht mitgezählt",
                f"{len(reading.unsure)} slots not read clearly, not counted",
                german_one="1 Feld nicht sicher gelesen, nicht mitgezählt",
                english_one="1 slot not read clearly, not counted"))
        if reading.covered:
            count = len(reading.covered)
            notes.append(self.counted(
                count, f"{count} Felder verdeckt, etwa von einem Tooltip: Maus vom Stash nehmen und „Neu lesen“",
                f"{count} slots covered, perhaps by a tooltip: move the mouse off the stash and read again",
                german_one="1 Feld verdeckt, etwa von einem Tooltip: Maus vom Stash nehmen und „Neu lesen“",
                english_one="1 slot covered, perhaps by a tooltip: move the mouse off the stash and read again"))
        if loading and worth.rows:
            notes.append(self.text("Einige Preise laden noch …", "Some prices are still loading …"))
        if notes:
            box = self.card(self.body, fill=mix_color(colors.card, colors.shell, .5), padx=12, pady=8)
            box.pack(fill="x", padx=px(8), pady=(px(4), px(8)))
            for note in notes:
                self.label(box.body, note, color=muted, points=10, wraplength=px(WIDTH - 50), justify="left",
                           anchor="w").pack(fill="x", anchor="w", pady=px(1))
        else:
            tk.Frame(self.body, bg=colors.shell, height=px(4)).pack()
        self.window.update_idletasks()
        old.destroy()
        self.body.pack(fill="both", expand=True)
        x, y, width = self.place_at
        if self.shown:
            self.window.geometry(f"{width}x{self.body.winfo_reqheight()}+{x}+{y}")
        else:
            self.shown = True
            self.show(x, y, width, self.body.winfo_reqheight())
        self.wait_for_prices(loading)

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()
