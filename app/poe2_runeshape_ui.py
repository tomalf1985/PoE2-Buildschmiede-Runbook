"""The Runeshape book's hotkey: prices beside the open book.

With the book open, the hotkey reads the game picture (poe2_runeshape). Beside the book stands one column of prices
(variant C of the draft, Fabi 20.12.2026): from the book's first row on, each of its rows gets a row of the column at
its height, on the book's fixed grid of rows. The count as the book writes it stands before the price of one piece
("3× 1,2"), all prices in one currency: currency its market price, a Kalguuran gem its price from GGG's Trade
(poe2_runeshape.GemPrices, one search per gem and level, kept an hour; a click on a gem opens the price check with
its listings), a row the Runbook cannot price a dash. Writing and pictures keep the size of a full book's column, only
the rows follow the book's. The grid is kept per game window: a reading elsewhere (a picture taken while the book
still slid open) is checked against a second picture before its prices show. The column moves by its title; where
the player put it is kept as a shift from its place at the book's edge, a double click on the title takes it back.

A picture without the book is followed by a few more for about a second (the book still opening, an older picture of
the game); a reading that takes longer shows a note that it runs. Where no book is read (the game not in front, its
picture empty, no book on screen) a short note at the mouse says why and goes by itself, and overlay_fehler.txt gets
one line with what the Runbook saw. On Linux, without text recognition, the same key opens the overview instead: the
book's currency by value and its gems, each a Trade search away.

The key may be the Runbook key, shared with "Item prüfen" (runbook_key): in game the item under the mouse is copied
while the book is read. A copied item wins and this press's reading stops; without one the reading goes on, and its
notes wait for that answer.
"""

from __future__ import annotations

import logging
import queue
import re
from statistics import median
from threading import Thread
import time
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from poe2_build_art import build_icon
from poe2_build_import_interface_controls import PlanLooks, Pill, RoundCard
from poe2_build_import_interface_workspace import plan_palette
from poe2_hotkeys import ITEM_CHECK_ACTION, ITEM_COPY_WAIT, RUNESHAPE_ACTION, display_hotkey, shared_runbook_key
from poe2_market import market_exchange_rates, market_unit_art
from poe2_overlay_base import SUCCESS, TRANSPARENT
from poe2_overlay_theme_art import mix_color
from poe2_price_summary import price_text
from poe2_runeshape import (BOOK_CLOSED_SHARE, BookLine, BookReward, GemPrices, best_row, book_area, book_grid,
                            book_overview, book_pitch, changed_share, column_lines, column_price, column_sizes,
                            column_unit, gem_item_text, read_book, reward_quote, size_pitch)


# How often the window looks for the OCR's result, and for prices that still load (ms, times). The reading takes a few
# hundred milliseconds; a look every 15 ms shows the window at most that much after it.
READ_POLL = 15
PRICE_POLL = 300
PRICE_TRIES = 20
# The gems' Trade prices come one after another and wait for room in the Trade's limits: the chips look for them up
# to two minutes (times PRICE_POLL).
GEM_TRIES = 400
# How long the note "Runenbuch nicht erkannt" stays (ms).
HINT_MS = 6000
# A press that finds no book reads new pictures of the game before it says so, RETRY_MS apart, at most RETRY_PICTURES
# in all and none started later than RETRY_SECONDS after the press: right after the book opens its rows are not on
# the picture yet, and Windows may hand an older one (users in the chat, 19.12.2026: Alt+R did nothing, or only at the
# second or third try). A reading that has no answer after PROGRESS_MS shows a note that it runs.
RETRY_MS = 120
RETRY_PICTURES = 4
RETRY_SECONDS = .8
PROGRESS_MS = 600
# The note stays at most this long (ms): the first reading after the start may take several seconds.
PROGRESS_LASTS = 25000
# The Runbook key's copy answers within a second, or ITEM_COPY_WAIT longer while the keys are held or the copy is tried
# again. A copy that never answers (another key's copy took its place) counts as nothing copied after this long (ms).
COPY_ANSWER_MS = round((1 + ITEM_COPY_WAIT) * 1000) + 500
# Why a press showed no prices, in the log (overlay_fehler.txt), so users can send it.
MISSED = {"no_game": "Spiel nicht im Vordergrund", "blank": "Spielbild leer", "not_found": "kein Buch im Bild",
          "error": "Texterkennung fehlgeschlagen"}
# How often the book's picture in the game is compared with the one read (ms), and how many looks in a row must find
# it changed before the prices close (Fabi, 18.12.2026: they should go with the book).
WATCH_POLL = 600
WATCH_CLOSED = 2
# The most valuable row reads green, as on the draft page.
BEST = SUCCESS
# Colour direction B (Fabi, 18.12.2026): grey ground, round cards without a frame, buttons in the theme's blue,
# white headings, larger pictures and writing. The book's column takes its sizes from the book (column_sizes).
# Wide enough for the longest gem name at 11 pt in each of the two columns.
OVERVIEW_WIDTH = 580
PRICE_ICON = 26
ITEM_ICON = 30
# Where the player moved the book's column (Fabi, 20.12.2026): [right, down] in pixels from its place at the book's
# edge, so it stands right again at the next book wherever that is.
SHIFT_PREF = "runeshape_column_shift"


def _text(app, german, english):
    return english if app.language == "en" else german


def _pictures(reasons):
    """'3× kein Buch im Bild, 1× Spielbild leer': what the pictures of a press showed, for the log."""
    counts = {}
    for reason in reasons:
        counts[reason] = counts.get(reason, 0) + 1
    return ", ".join(f"{count}× {MISSED[reason]}" for reason, count in counts.items())


class RuneshapeReader:
    """What the hotkey does: the book's prices beside it, or a note why not."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.reading = False
        self.poll_job = None
        # The press being answered: its pictures so far and what they showed; the next picture's job; the note that
        # the reading runs, and its job; a press while the book is read; whether a reading ever answered.
        self.attempt = None
        self.retry_job = None
        self.progress = None
        self.progress_job = None
        self.again = False
        self.answered = False
        # The book's grid of rows per game window (poe2_runeshape.BookGrid), once two pictures agreed on it; the
        # second look in the background after the first book; the press a look belongs to.
        self.places = {}
        self.confirm_job = None
        self.generation = 0
        # The gems' Trade prices, shared by every press (made at the first book with gems).
        self.gems = None
        # The game window the book was read from, and the look at its picture while the prices show.
        self.view = None
        self.watch = None
        self.watch_job = None
        # In the Well of Souls the same key reads its three offers (poe2_well_reader, a prototype).
        self.well = None
        # Over a special stash tab it sums up what the tab is worth (poe2_stash_value_ui, a prototype).
        self.stash = None
        # While that scan runs the book is read too; what it found shows once the scan found no tab.
        self.book_held = False
        self.book_pending = None
        # The Runbook key's press (runbook_key) while it is this reading's: its item copy's answer (item None while
        # there is none yet). Until then a note waits (held_note, progress_held): over an item none shows.
        self.shared = None
        self.held_note = None
        self.progress_held = False

    def runbook_key(self, check):
        """The Runbook key: "Item prüfen" on this key too (poe2_hotkeys.RUNBOOK_KEY_ACTIONS), pressed in game. The
        book, the Well of Souls or the stash tab is read while the game copies the item under the mouse: check(on_item)
        (the overlay's check_hovered_item) hands on_item the copied text, or nothing. Neither waits for the other (Fabi,
        20.12.2026: the book must not come a second later).

        A copied item wins: this press's reading stops (cancel) and the price check opens with the item. At the Well
        of Souls nothing stops: the item opens the well's helper, the reading fills its offers. Without an item (or
        with a copied text that is none, no "Rarity:" in it) no empty "Item prüfen" opens; the reading goes on and its
        notes, held until then, show."""
        from poe2_build_items import RARITY_HEADER

        shared = SimpleNamespace(item=None)

        def on_item(item_text=None):
            if shared.item is not None:
                return
            if not item_text or not RARITY_HEADER.search(item_text):
                self._nothing_copied(shared)
                return
            shared.item = True
            # At the Well of Souls the press does not take `shared` (press): nothing stops there.
            if shared is self.shared:
                self.cancel()
            guide = getattr(self.app, "current", None)
            if guide is not None and not getattr(self.app, "closed", False):
                guide._open_market_item_check(item_text)

        # The copy first: the game copies as soon as the keys are let go, the pictures below take a moment.
        check(on_item)
        if shared.item is not True:
            self.press(shared=shared)
        if shared.item is None:
            self.app.root.after(COPY_ANSWER_MS, on_item)

    def _nothing_copied(self, shared):
        """The Runbook key copied no item: the reading is the press's alone, the notes it held show."""
        shared.item = False
        if shared is not self.shared:
            return
        progress, self.progress_held = self.progress_held, False
        if progress and (self.reading or self.retry_job is not None):
            self._show_progress()
        held, self.held_note = self.held_note, None
        if held is not None and not getattr(self.app, "closed", False):
            held()

    def _item_open(self):
        """The Runbook key's item copy has no answer yet."""
        return self.shared is not None and self.shared.item is None

    def _note(self, show):
        """Shows a note (on Linux the overview) now, or, while the Runbook key's copy has no answer, once it copied
        nothing: over an item the price check opens instead, no note flashes before it."""
        if self._item_open():
            self.held_note = show
        else:
            show()

    def cancel(self):
        """Stops this press as if it had not run: the item of the Runbook key won. Its jobs, note and window go, the
        stash scan stops; a picture still read in its thread shows nothing (its generation is gone). The next press
        starts afresh."""
        self.generation += 1
        root = self.app.root
        for name in ("poll_job", "retry_job", "confirm_job"):
            job = getattr(self, name)
            if job is not None:
                root.after_cancel(job)
                setattr(self, name, None)
        self._stop_progress()
        self.reading, self.attempt, self.again = False, None, False
        self.book_held, self.book_pending = False, None
        self.shared, self.held_note = None, None
        if self.stash is not None:
            self.stash.stop()
        self.close()

    def press(self, stash=True, shared=None):
        """One press of the key. shared: the Runbook key's press (runbook_key), whose item copy runs beside it."""
        app = self.app
        guide = getattr(app, "current", None)
        if guide is None:
            return
        from poe2_item_actions_ui import at_the_well

        if at_the_well():
            if self.well is None:
                from poe2_well_reader import WellReader

                self.well = WellReader(app)
            self.well.press()
            return
        if self.reading or self.retry_job is not None:
            # Pressed again while the book is read: that reading goes on, and where it finds no book the next picture
            # is read at once. The note shows the key was heard.
            self.shared = shared
            self.again = True
            self._show_progress()
            return
        # A second look of an earlier press no longer counts.
        self.generation += 1
        self._stop_confirm()
        self.book_held, self.book_pending = False, None
        self.shared, self.held_note, self.progress_held = shared, None, False
        if stash:
            if self.stash is None:
                from poe2_stash_value_ui import StashScanner

                self.stash = StashScanner(app)
            # The scan looks for a stash tab; the book is read meanwhile (rather than after the scan's half second)
            # and shows once the scan found no tab.
            self.book_held = True
            if not self.stash.press(self._release_book):
                self.book_held = False
        self.close()
        native = getattr(app, "native", None)
        if not (native and getattr(native, "runeshape_reading", False)):
            self._note(lambda: self.show_overview("linux"))
            return
        self.attempt = SimpleNamespace(started=time.monotonic(), pictures=0, reasons=[], lines=None, view=None)
        self.again = False
        self.progress_job = app.root.after(PROGRESS_MS, self._progress_due)
        self._try()

    def _try(self):
        """Takes a picture of the game and reads it; without a picture tries again a moment later."""
        self.retry_job = None
        if self._stash_shown():
            self._stop_progress()
            return
        attempt, native = self.attempt, self.app.native
        attempt.pictures += 1
        find = getattr(native, "game_book_view", native.game_panel_view)
        try:
            view = self.view = find()
        except OSError:
            logging.exception("Runenbuch: Spielfenster nicht gefunden.")
            view = self.view = None
        attempt.view = view or attempt.view
        capture = self._capture()
        if capture is None:
            self._missed("no_game" if view is None else "blank")
            return
        self._read(capture, self._first_reading)

    def _missed(self, reason, lines=None):
        """A picture without the book: the next one, or, once the press has used its pictures, a note why not."""
        attempt = self.attempt
        attempt.reasons.append(reason)
        if lines:
            attempt.lines = lines
        again, self.again = self.again, False
        late = time.monotonic() - attempt.started >= RETRY_SECONDS
        if reason != "error" and (again or attempt.pictures < RETRY_PICTURES and not late):
            # Without a picture nothing is read: the next look waits longer, over the whole time, for a game that is
            # back in front.
            delay = 1 if again else RETRY_MS if reason == "not_found" else 2 * RETRY_MS
            self.retry_job = self.app.root.after(delay, self._try)
            return
        self._diagnose(reason)
        program = self._front_program() if reason == "no_game" else None
        busy = self._key_busy()
        self._outcome(lambda: self._note(lambda: self.show_hint(reason, program=program, busy=busy)))

    def _front_program(self):
        try:
            return self.app.native.foreground_program()
        except (AttributeError, OSError):
            return None

    def _key_busy(self):
        """Whether another program uses the key too: the native layer then polls it (busy_hotkeys). The Runbook key
        is there as "Item prüfen"."""
        busy = getattr(self.app.native, "busy_hotkeys", ())
        return RUNESHAPE_ACTION in busy or (ITEM_CHECK_ACTION in busy
                                            and shared_runbook_key(getattr(self.app, "keys", None) or {}))

    def _diagnose(self, reason):
        """One line per press without prices in overlay_fehler.txt: why, and what the Runbook saw."""
        attempt = self.attempt
        view = attempt.view
        window = f"{view[3]}×{view[4]} bei {view[1]},{view[2]}" if view else "nicht gefunden"
        busy = self._key_busy()
        lines = attempt.lines or ()
        seen = " | ".join(str(line[0])[:40] for line in lines[:4])
        key = display_hotkey(getattr(self.app, "keys", {}).get(RUNESHAPE_ACTION, "") or "Alt+R", False)
        if self.shared is not None:
            key += " (Runbook-Taste)"
        logging.info("Runenbuch: %s ohne Preise – %s; %d Bilder in %d ms (%s); Spielfenster %s; vorn %s; Taste %s; "
                     "Texterkennung %s; %d Textzeilen: %s.", key, MISSED[reason], attempt.pictures,
                     (time.monotonic() - attempt.started) * 1000, _pictures(attempt.reasons), window,
                     self._front_program() or "unbekannt", "auch von einem anderen Programm belegt" if busy else "frei",
                     "bereit" if self.answered else "noch nie gelesen", len(lines), seen or "–")

    def _stash_shown(self):
        """The stash scan of this press found a tab: the press is its, the book's reading ends."""
        window = self.stash.window if self.book_held and self.stash is not None else None
        return window is not None and window.winfo_exists()

    def _progress_due(self):
        self.progress_job = None
        self._show_progress()

    def _show_progress(self):
        """The note that the book is read, at the mouse; it goes with the prices or the note why not."""
        if self.progress_job is not None:
            # Shown early, for a press while the book is read: the job would show it again later, over the prices.
            self.app.root.after_cancel(self.progress_job)
            self.progress_job = None
        if self.progress is not None and self.progress.winfo_exists() or self._stash_shown():
            return
        if self._item_open():
            self.progress_held = True
            return
        self.close()
        self.window = self.progress = BookHint(self.app, "reading", self, first=not self.answered).window

    def _stop_progress(self):
        self.progress_held = False
        if self.progress_job is not None:
            self.app.root.after_cancel(self.progress_job)
            self.progress_job = None
        if self.progress is not None:
            if self.progress.winfo_exists():
                self.progress.destroy()
            if self.window is self.progress:
                self.window = None
            self.progress = None

    def _capture(self):
        """A picture of the game for the book's reading; None without one."""
        native, view = self.app.native, self.view
        try:
            return native.capture_game_book(view) if view else None
        except OSError:
            logging.exception("Runenbuch: Spielbild nicht aufgenommen.")
            return None

    def _read(self, capture, done, *, second=False):
        """Reads the picture in a thread and calls done(lines, rewards) in Tk's: lines None where the text
        recognition failed. The first reading of a press holds the key; a second look in the background does not."""
        native = self.app.native
        if not second:
            self.reading = True
        result = queue.Queue(maxsize=1)

        def work():
            # The rows are matched here, not in Tk's thread: the first reading loads the Lexicon's names (about a
            # second on Windows), and the market keys of the rows with it.
            try:
                lines = native.read_game_lines(capture)
                lines = None if lines is None else tuple(lines)
            except Exception:
                logging.exception("Runenbuch: Texterkennung fehlgeschlagen.")
                result.put((None, ()))
                return
            try:
                rewards = read_book(BookLine(text, (x, y, width, height)) for text, x, y, width, height in lines or ())
                for reward in rewards:
                    reward.market_key()
            except Exception:
                logging.exception("Runenbuch: Zeilen nicht erkannt.")
                rewards = ()
            result.put((lines, rewards))

        Thread(target=work, name="runeshape-ocr", daemon=True).start()
        self._poll_later(result, done, second, self.generation)

    def _poll_later(self, result, done, second, generation=None):
        job = self.app.root.after(READ_POLL, lambda: self._poll(result, done, second, generation))
        if second:
            self.confirm_job = job
        else:
            self.poll_job = job

    def _poll(self, result, done, second=False, generation=None):
        if generation is not None and generation != self.generation:
            return  # the press was stopped meanwhile (cancel): its picture shows nothing
        if second:
            self.confirm_job = None
        else:
            self.poll_job = None
        try:
            lines, rewards = result.get_nowait()
        except queue.Empty:
            self._poll_later(result, done, second, generation)
            return
        if not second:
            self.reading = False
        if lines is not None:
            self.answered = True
        if not getattr(self.app, "closed", False):
            done(lines, rewards)

    def _first_reading(self, lines, rewards):
        if self._stash_shown():
            self._stop_progress()
            return
        if not rewards:
            self._missed("error" if lines is None else "not_found", lines)
            return
        attempt = self.attempt
        if attempt is not None and attempt.pictures > 1:
            logging.info("Runenbuch: Buch im %d. Bild erkannt nach %d ms (davor %s).", attempt.pictures,
                         (time.monotonic() - attempt.started) * 1000, _pictures(attempt.reasons))
        grid = book_grid(rewards)
        known = self.places.get(self._place())
        if grid is None or known is not None and known.matches(grid):
            # Where the book stood before: its rows stand on that grid, no second look.
            self._outcome(lambda: self._show_reading(rewards, known or grid))
            return
        if known is not None:
            # Elsewhere than before, as in a picture taken while the book still slid open (Fabi, 19.12.2026: the
            # prices a row too high): a second picture decides before anything shows.
            right, down = known.offset(grid)
            logging.info("Runenbuch: Zeilen %+.0f px rechts, %+.0f px tiefer als zuletzt, zweites Bild.", right, down)
            self._second_look(rewards, grid, shown=False)
            return
        # The first book on this screen: the prices show at once, a second picture checks where the book stands.
        self._outcome(lambda: self._show_reading(rewards, grid))
        self._second_look(rewards, grid, shown=True)

    def _second_look(self, rewards, grid, *, shown):
        """Reads the game picture a second time, a moment after the first, to see where the book stands."""
        generation = self.generation
        capture = self._capture()
        if capture is None:
            if not shown:
                self._outcome(lambda: self._show_reading(rewards, grid))
            return

        def done(_lines, second):
            if generation == self.generation:
                self._second_reading(rewards, grid, second, shown)

        self._read(capture, done, second=shown)

    def _second_reading(self, first, first_grid, second, shown):
        """The second picture wins: it was taken after the book settled. Where both agree the grid is kept for the
        next press, which then needs no second look."""
        grid = book_grid(second) if second else None
        if shown and self.book_pending is None and (self.window is None or not self.window.winfo_exists()):
            return  # closed meanwhile
        if grid is None:
            if not shown:
                self._outcome(lambda: self._show_reading(first, first_grid))
            return
        place = self._place()
        known = self.places.get(place)
        if not grid.matches(first_grid):
            right, down = first_grid.offset(grid)
            logging.info("Runenbuch: zweites Bild %+.0f px rechts, %+.0f px tiefer als das erste, Preise dort.",
                         right, down)
        elif not shown:
            logging.info("Runenbuch: zweites Bild wie das erste, das Buch steht jetzt dort.")
        if known is not None and known.matches(grid):
            grid = known
        self.places[place] = grid
        if not shown or not grid.matches(first_grid):
            self._outcome(lambda: self._show_reading(second, grid))

    def _place(self):
        """The game window's place and size: the book's grid holds for it."""
        return tuple(self.view[1:5]) if self.view else None

    def _show_reading(self, rewards, grid):
        self.show_book(rewards, grid)
        self._watch_book(book_area(rewards))

    def _outcome(self, show):
        """Shows what the book reading found: now, or while the stash scan runs once it found no tab."""
        self._stop_progress()
        if self.book_held:
            self.book_pending = show
        else:
            show()

    def _release_book(self):
        """The stash scan found no tab: the book's reading shows, now or once it is done."""
        self.book_held = False
        pending, self.book_pending = self.book_pending, None
        if pending is not None and not getattr(self.app, "closed", False):
            pending()

    def show_book(self, rewards, grid=None):
        self.close()
        self.window = BookPrices(self.app, rewards, self, grid).window

    def show_overview(self, reason="linux"):
        """Linux only: the book is not read there, the key lists what it can give."""
        self.close()
        self.window = BookOverview(self.app, reason, self).window

    def show_hint(self, reason, *, program=None, busy=False):
        """No book read: a short note at the mouse; the prices of an earlier reading are gone already. After the
        Runbook key it names the item check too."""
        self.close()
        self.window = BookHint(self.app, reason, self, program=program, busy=busy,
                               shared=self.shared is not None).window

    def gem_prices(self):
        if self.gems is None:
            self.gems = GemPrices()
        return self.gems

    def column_shift(self):
        """(right, down) in pixels: where the player moved the book's column from its place at the book's edge."""
        prefs = getattr(self.app, "prefs", None)
        shift = prefs.get(SHIFT_PREF) if isinstance(prefs, dict) else None
        if (isinstance(shift, (list, tuple)) and len(shift) == 2
                and all(isinstance(value, int) and not isinstance(value, bool) for value in shift)):
            return tuple(shift)
        return 0, 0

    def keep_shift(self, shift):
        """Keeps where the player moved the column, for this and every later book; (0, 0) back to the book's edge."""
        shift = [int(shift[0]), int(shift[1])]
        if shift == list(self.column_shift()):
            return
        save = getattr(self.app, "save_preferences", None)
        if callable(save):
            save(**{SHIFT_PREF: shift})
        elif isinstance(getattr(self.app, "prefs", None), dict):
            self.app.prefs[SHIFT_PREF] = shift

    def close(self):
        self._stop_watch()
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None
        self.progress = None

    def _watch_book(self, area):
        """Closes the prices once the book closes in the game: its picture there then changes almost entirely. A
        tooltip over a row changes less of it; without a picture of the game (another window in front) nothing is
        decided."""
        self._stop_watch()
        native, view = getattr(self.app, "native", None), self.view
        capture = getattr(native, "capture_game_area", None)
        if capture is None or view is None or self.window is None:
            return
        try:
            reference = capture(view, area)
        except OSError:
            reference = None
        if reference:
            self.watch = SimpleNamespace(area=area, reference=reference, changed=0, window=self.window)
            self.watch_job = self.app.root.after(WATCH_POLL, self._check_book)

    def _check_book(self):
        if self.watch_job is not None:
            self.app.root.after_cancel(self.watch_job)
            self.watch_job = None
        watch = self.watch
        if watch is None or watch.window is not self.window or not watch.window.winfo_exists():
            self.watch = None
            return
        try:
            sample = self.app.native.capture_game_area(self.view, watch.area)
        except OSError:
            sample = None
        share = changed_share(watch.reference, sample) if sample else None
        if share is not None:
            watch.changed = watch.changed + 1 if share >= BOOK_CLOSED_SHARE else 0
            if watch.changed >= WATCH_CLOSED:
                self.close()
                return
        self.watch_job = self.app.root.after(WATCH_POLL, self._check_book)

    def _stop_watch(self):
        if self.watch_job is not None:
            self.app.root.after_cancel(self.watch_job)
            self.watch_job = None
        self.watch = None

    def _stop_confirm(self):
        if self.confirm_job is not None:
            self.app.root.after_cancel(self.confirm_job)
            self.confirm_job = None

    def stop(self):
        # As cancel, which leaves no reading behind that would hold the next press (`reading` stayed True here).
        self.cancel()
        if self.well is not None:
            self.well.stop()


class _PriceWindow:
    """A borderless window over the game that leaves the keyboard with it. Escape closes it like a price window."""

    def __init__(self, app, reader):
        self.app, self.reader = app, reader
        guide = app.current
        self.guide, self.theme, self.px = guide, guide.theme, guide.layout.px
        self.english = app.language == "en"
        self.names = "de" if guide.display_language == "de" else "en"
        self.window = window = tk.Toplevel(guide.window)
        window.withdraw()
        window.overrideredirect(True)
        # The look of the price check: the planner's palette, its round cards and pills.
        theme = self.theme
        field = getattr(theme, "field_color", theme.control)
        self.colors = colors = plan_palette(SimpleNamespace(
            panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
            field_color=field, edge=getattr(theme, "edge", field), active=getattr(theme, "active", theme.control),
            text=theme.text, accent=theme.accent))
        active = getattr(theme, "active", "") or theme.control
        # Gems as buttons in the theme's blue with white writing.
        colors.tones["rune-gem"] = (active, active, theme.text, mix_color(active, theme.text, .1))
        self.family = family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
        self.looks = PlanLooks.of(window, colors, family, max(1.0, self.px(100) / 100))
        window.configure(bg=colors.shell)
        self.body = tk.Frame(window, bg=colors.shell)
        self.body.pack(fill="both", expand=True)
        self.price_job = None
        self.price_tries = 0
        window.bind("<Destroy>", self._destroyed, add="+")

    def text(self, german, english):
        return english if self.english else german

    def font(self, points, weight="normal"):
        return self.guide.ui_font(points, weight)

    def pixels(self, size, weight="normal"):
        """The window's font `size` pixels high, for writing measured on the game's picture (the book's column)."""
        return self.family, -max(1, int(size)), weight

    def label(self, parent, text, *, color=None, points=11, weight="normal", bg=None, font=None, **options):
        return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=color or self.colors.text, bd=0,
                        font=font or self.font(points, weight), **options)

    def card(self, parent, *, fill=None, padx=14, pady=10, radius=None):
        """A round card without a frame on the window's ground."""
        fill = fill or self.colors.card
        card = RoundCard(parent, self.looks, fill=fill, edge=fill, ground=parent.cget("bg"), padx=padx, pady=pady,
                         radius=self.px(radius) if radius else None)
        return card

    def close_mark(self, parent):
        close = self.label(parent, "✕", color=self.colors.muted, points=12, cursor="hand2")
        close.bind("<Button-1>", lambda _: self.window.destroy())
        return close

    def snapshots(self, categories):
        """{category: snapshot} of the market prices in `categories`, and whether some still load."""
        market = getattr(self.app, "market", None)
        snapshots, loading = {}, False
        if market is None:
            return snapshots, loading
        online = getattr(self.app, "website_enabled", True) is True
        for category in set(categories):
            try:
                state = market.get(category, online=online, current=True)
            except (OSError, ValueError):
                continue
            snapshots[category] = state.snapshot
            loading |= state.status == "loading"
        return snapshots, loading

    def price(self, parent, quote, *, prefix="", color=None, points=13, weight="bold", font=None, icon=None):
        """'1,5 ⬤' with the unit's icon; '…' without a quote. font and icon (pixels) for the book's column."""
        quote = quote.priced_in() if quote else None
        return self.amount(parent, (quote.value, quote.unit) if quote else None, prefix=prefix, color=color,
                           points=points, weight=weight, font=font, icon=icon)

    def amount(self, parent, priced, *, prefix="", color=None, points=13, weight="bold", font=None, icon=None):
        """'1,5 ⬤': priced (value, currency) with the currency's icon; '…' without one."""
        text = prefix + (price_text(priced[0], self.app.language) if priced else "…")
        label = self.label(parent, text, color=color, points=points, weight=weight, font=font)
        size = icon or self.px(PRICE_ICON)
        if priced and (art := build_icon(label, market_unit_art(priced[1]), size)):
            label.configure(image=art, compound="right", padx=self.px(3) if icon is None else max(2, round(size / 13)))
            label.image = art
        return label

    def item_icon(self, parent, reward):
        """The picture of the reward's item (flux, Verisium); None without one."""
        # The market lists the flux by its full name, "Thaumaturgic Flux (Level 20)".
        name = (f"{reward.name} (Level {reward.level})" if reward.level is not None else reward.name
                ) if reward.kind == "item" else "Verisium"
        art = build_icon(parent, market_unit_art(name) or market_unit_art(reward.name), self.px(ITEM_ICON))
        if art is None:
            return None
        picture = tk.Label(parent, image=art, bg=parent.cget("bg"), bd=0)
        picture.image = art
        return picture

    def gem_button(self, parent, reward, *, size=12, pady=3):
        # The heading names the level, long names stay whole.
        return Pill(parent, reward.label(self.names), lambda: self.check_gem(reward), looks=self.looks,
                    tone="rune-gem", size=size, padx=10, pady=pady, ground=parent.cget("bg"))

    @staticmethod
    def clickable(widget, command):
        """A click anywhere on `widget` and what it holds runs `command`."""
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _: command(), add="+")
        for child in widget.winfo_children():
            _PriceWindow.clickable(child, command)

    def check_gem(self, reward):
        """The price check with a Trade search for the gem at the row's level."""
        app = self.app
        # The game stays in front: the price window gives it the keyboard back when it closes.
        app.price_from_game = True
        app.current._open_market_item_check(gem_item_text(reward))

    def show(self, x, y, width, height, *, through=False):
        """through: clicks go through the window to the game (a note without buttons)."""
        window = self.window
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.deiconify()
        window.lift()
        window.attributes("-topmost", True)
        native = getattr(self.app, "native", None)
        if native is not None:
            try:
                window.update_idletasks()
                native.set_click_mode(window, through, no_activate=True)
            except (OSError, tk.TclError):
                logging.debug("Runenbuch-Fenster nimmt dem Spiel den Fokus.", exc_info=True)
        track = getattr(self.app, "track_price_window", None)
        if callable(track):
            track(window)

    def wait_for_prices(self, loading, tries=PRICE_TRIES):
        if loading and self.price_tries < tries and self.window.winfo_exists():
            self.price_tries += 1
            self.price_job = self.window.after(PRICE_POLL, self.redraw)

    def redraw(self):
        self.price_job = None

    def _destroyed(self, event):
        if event.widget is self.window and self.price_job is not None:
            self.window.after_cancel(self.price_job)
            self.price_job = None


class BookPrices(_PriceWindow):
    """Variant C of the draft (Fabi, 20.12.2026): one column at the book's edge, the title on top, a row at the height
    of each of the book's rows from the first on, fine lines between them, the most valuable row green. A row shows
    the count as the book writes it and the price of one piece ("3× 1,2" beside "3x Orb of Alchemy"), all in the
    column's currency (poe2_runeshape.column_unit), one picture of it down the column; a row the Runbook cannot price
    a quiet dash. No item's picture and no "für 3": a row with pictures of two currencies confused.

    With the book's grid (poe2_runeshape.BookGrid) each row stands on its row's place in it, a row the OCR read a
    little off included, one it missed between two read gets a dash. Writing and pictures take their sizes from the
    book's writing (poe2_runeshape.size_pitch): on a smaller screen the column is smaller too, at two tall rows of the
    book no larger than at a full book. The title moves the column (it stays on its monitor); a double click on it
    takes the column back to the book's edge."""

    def __init__(self, app, rewards, reader, grid=None):
        super().__init__(app, reader)
        boxes = [reward.line.box for reward in rewards]
        centres = [grid.slot(y + height / 2) if grid else y + height / 2 for _, y, _, height in boxes]
        # Every row of the book gets its row, one the OCR missed between two read a dash too.
        rows = sorted(zip(centres, rewards), key=lambda row: row[0])
        if grid is not None and rows:
            places = {round((centre - grid.origin) / grid.pitch) for centre in centres}
            rows += [(grid.origin + place * grid.pitch, BookReward("other", ""))
                     for place in range(min(places), max(places)) if place not in places]
            rows.sort(key=lambda row: row[0])
        self.centres = [centre for centre, _ in rows]
        self.rewards = [reward for _, reward in rows]
        # The rows stand at the book's distance; writing and pictures as large as at a full book's (size_pitch).
        self.pitch = book_pitch(rewards, grid)
        self.sizes = sizes = column_sizes(size_pitch(rewards, grid))
        # Windows: the colour key leaves only the column over the game; elsewhere it stands on the panel's grey.
        self.ground = TRANSPARENT if getattr(app, "color_key", False) else self.colors.shell
        self.window.configure(bg=self.ground)
        self.body.configure(bg=self.ground)
        self.fill = self.colors.card
        self.line_color = mix_color(self.fill, self.colors.line, .5)
        # The window: the title above the first row, a narrow foot under the last.
        self.top = round(min(self.centres) - sizes.row / 2 - sizes.gap - sizes.head)
        self.height = round(max(self.centres) + sizes.row / 2 + sizes.foot) - self.top
        self.rows_height = self.height - sizes.head - sizes.foot
        self.panel = RoundCard(self.body, self.looks, fill=self.fill, edge=self.fill, ground=self.ground,
                               radius=sizes.radius, padx=0, pady=0)
        self.panel.body.pack_forget()
        self.panel.pack(fill="both", expand=True)
        # The title in the column's head, no button beside it: a stray click there opened the overview in place of
        # the prices (Fabi, 19.12.2026).
        self.title = self.label(self.panel, self.text("Runenbuch", "Runeshape book"), bg=self.fill,
                                font=self.pixels(sizes.title, "bold"))
        self.title.place(x=sizes.inset + sizes.pad, y=round(sizes.head / 2), anchor="w")
        close = self.label(self.panel, "✕", color=self.colors.muted, bg=self.fill, font=self.pixels(sizes.close),
                           cursor="hand2")
        close.bind("<Button-1>", lambda _: self.window.destroy())
        close.place(relx=1, x=-(sizes.inset + sizes.pad), y=round(sizes.head / 2), anchor="e")
        self.close = close
        self.layer = None
        self.shown = None
        self.asked = False
        self.visible = False
        self.width = sizes.width
        # Beside the book's edge: the rows end a little inside it, its frame and scroll bar follow. Moved by the
        # player, the column keeps that distance from there (RuneshapeReader.column_shift).
        row_height = max(self.px(16), round(median(box[3] for box in boxes)))
        right = round(grid.right) if grid else max(box[0] + box[2] for box in boxes)
        self.wanted = right + round(2.6 * row_height), self.top
        self.shift = reader.column_shift()
        self.drag = None  # (pointer x, pointer y, window x, window y) while the title is dragged
        for widget in (self.panel, self.title):
            widget.bind("<ButtonPress-1>", self._drag_start, add="+")
            widget.bind("<B1-Motion>", self._drag_move, add="+")
            widget.bind("<ButtonRelease-1>", self._drag_end, add="+")
            widget.bind("<Double-Button-1>", self._back_to_book, add="+")
        self.title.configure(cursor="fleur")
        self.draw()
        self.show(*self.place(), self.width, self.height)
        self.visible = True

    def place(self):
        """(x, y) of the window: beside the book, moved as far as the player moved it, whole on the work area of its
        monitor."""
        x, y = self.wanted[0] + self.shift[0], self.wanted[1] + self.shift[1]
        area = self._area((x, y))
        if area is None:
            return x, y
        left, top, right, bottom = area
        return max(left, min(x, right - self.width)), max(top, min(y, bottom - self.height))

    def _area(self, point):
        """(left, top, right, bottom) of the work area of the monitor at `point`; None without the native layer."""
        native = getattr(self.app, "native", None)
        if native is None or not hasattr(native, "work_area"):
            return None
        try:
            return native.work_area(point=point) or None
        except (OSError, tk.TclError):
            return None

    def origin(self):
        """(x, y) of the window's top left corner, as last placed."""
        found = re.search(r"\+(-?\d+)\+(-?\d+)$", self.window.geometry())
        if found:
            return int(found.group(1)), int(found.group(2))
        return self.window.winfo_rootx(), self.window.winfo_rooty()

    def _drag_start(self, event):
        self.drag = (event.x_root, event.y_root, *self.origin())

    def _drag_move(self, event):
        """Moves the column with the mouse; it stays whole on the monitor under the mouse."""
        if self.drag is None:
            return
        start_x, start_y, x, y = self.drag
        x, y = x + event.x_root - start_x, y + event.y_root - start_y
        if area := self._area((event.x_root, event.y_root)):
            left, top, right, bottom = area
            x, y = max(left, min(x, right - self.width)), max(top, min(y, bottom - self.height))
        self.window.geometry(f"+{x}+{y}")

    def _drag_end(self, _event):
        """Keeps where the column stands now as its shift from the book's edge, for every later book."""
        if self.drag is None:
            return
        start = self.drag[2:]
        self.drag = None
        x, y = self.origin()
        if (x, y) != start:
            self.shift = x - self.wanted[0], y - self.wanted[1]
            self.reader.keep_shift(self.shift)

    def _back_to_book(self, _event=None):
        """A double click on the title: back to the book's edge, for later books too."""
        self.drag = None
        self.shift = (0, 0)
        self.reader.keep_shift(self.shift)
        x, y = self.place()
        self.window.geometry(f"+{x}+{y}")

    def gem_states(self, snapshots):
        """{row: Trade price state} of the book's gems (poe2_runeshape.GemPrices); asks for them once per window, as
        soon as the market's exchange rates are there."""
        gems = [reward for reward in self.rewards if reward.gem]
        if not gems:
            return {}
        prices = self.reader.gem_prices()
        if not self.asked and getattr(self.app, "website_enabled", True) is True:
            league, rates = self.gem_rates(snapshots)
            if rates:
                prices.ask(gems, league, rates)
                self.asked = True
        return {index: prices.price(reward) for index, reward in enumerate(self.rewards) if reward.gem}

    def gem_rates(self, snapshots):
        """(league, rates) of the price check's Trade league: the currency prices in the snapshots' unit."""
        from poe2_device_strip import trade_league

        league = trade_league(self.app)
        market = getattr(self.app, "market", None)
        rates = {}
        if market is not None:
            try:
                state = market.get("Currency", online=True, league=league, current=True)
                rates = market_exchange_rates(state.snapshot, league)
            except (OSError, ValueError):
                rates = {}
        if not rates:
            # The book's own market prices carry the rates of their league too.
            snapshot = next((snapshot for snapshot in snapshots.values()
                             if snapshot is not None and snapshot.league_id == league and snapshot.rates), None)
            rates = {snapshot.unit: 1, **dict(snapshot.rates)} if snapshot is not None else {}
        return league, rates

    def draw(self):
        snapshots, loading = self.snapshots(key[0] for reward in self.rewards if (key := reward.market_key()))
        quotes = {index: reward_quote(reward, snapshots) for index, reward in enumerate(self.rewards)}
        gems = self.gem_states(snapshots)
        best = best_row(self.rewards, quotes, gems)
        waiting = any(state is not None and state[0] == "wait" for state in gems.values())
        # A new look only where something changed, laid over the old one before it goes: no flicker.
        shown = (tuple(quotes.values()), tuple(gems.values()), best, loading)
        if shown != self.shown:
            self.shown = shown
            sizes = self.sizes
            layer = tk.Frame(self.panel, bg=self.fill)
            layer.place(x=sizes.inset, y=sizes.head, relwidth=1, width=-2 * sizes.inset, height=self.rows_height)
            # Rows and lines in the layer's own heights: the window starts `top`, the layer `head` lower.
            down = self.top + sizes.head
            margin = sizes.line - sizes.inset
            for line in column_lines(self.centres, self.pitch):
                tk.Frame(layer, bg=self.line_color, height=1).place(x=margin, y=round(line - down), relwidth=1,
                                                                    width=-2 * margin)
            bodies = []
            # One currency for the column; the count as the book writes it before each price, in a column of its own.
            unit = column_unit(self.rewards, quotes, gems)
            counts = {index: text for index, reward in enumerate(self.rewards) if (text := self.count_text(reward))}
            measure = tkfont.Font(root=self.window, font=self.pixels(sizes.price))
            count_width = max((measure.measure(text) for text in counts.values()), default=0)
            for index, reward in enumerate(self.rewards):
                cell, body = self.cell(layer, index == best)
                if counts:
                    self.count_place(body, counts.get(index, ""), count_width)
                if reward.kind == "other":
                    # A row the Runbook cannot price: a quiet dash.
                    self.label(body, "–", color=self.colors.muted, font=self.pixels(sizes.price)).pack(side="left")
                elif reward.gem:
                    self.gem_row(body, reward, gems.get(index), index == best, unit)
                    self.clickable(cell, lambda reward=reward: self.check_gem(reward))
                else:
                    self.currency_row(body, reward, quotes[index], index == best, loading, unit)
                cell.place(x=0, y=round(self.centres[index] - down), relwidth=1, height=sizes.row, anchor="w")
                bodies.append(body)
            if self.layer is not None:
                self.layer.destroy()
            self.layer = layer
            self.fit(bodies)
        online = getattr(self.app, "website_enabled", True) is True
        if loading and self.price_tries < PRICE_TRIES or waiting or gems and online and not self.asked:
            self.wait_for_prices(True, GEM_TRIES)

    def fit(self, bodies):
        """Widens the column to its widest row (a gem's "kein Angebot", a price of four digits); it never narrows,
        so the column does not jump while prices come."""
        sizes = self.sizes
        self.window.update_idletasks()
        rows = max((body.winfo_reqwidth() for body in bodies), default=0) + 2 * sizes.pad
        head = self.title.winfo_reqwidth() + self.close.winfo_reqwidth() + 2 * sizes.pad + sizes.space
        width = max(self.width, max(rows, head) + 2 * sizes.inset)
        if width != self.width:
            self.width = width
            if self.visible:
                x, y = self.place()
                self.window.geometry(f"{width}x{self.height}+{x}+{y}")

    def cell(self, layer, best):
        """A row of the column and the frame that holds its content, centred in it. The best row on a faint green
        card with round corners, the others on the column's ground."""
        sizes = self.sizes
        if best:
            fill = mix_color(self.fill, BEST, .14)
            cell = RoundCard(layer, self.looks, fill=fill, edge=fill, ground=self.fill, radius=sizes.cell_radius,
                             padx=0, pady=0)
            body = cell.body
            body.pack_forget()
        else:
            cell = tk.Frame(layer, bg=self.fill)
            body = tk.Frame(cell, bg=self.fill)
        body.place(x=sizes.pad, rely=.5, anchor="w", relwidth=1, width=-2 * sizes.pad)
        return cell, body

    def count_text(self, reward):
        """What stands before a row's price: its count as the book writes it ("3×", "1×"), "je" before Verisium's
        price of one piece; "" for a row the book writes without a count."""
        if reward.kind == "verisium":
            return self.text("je", "each")
        return f"{reward.count}×" if reward.counted else ""

    def count_place(self, body, text, width):
        """The count before the price, right-aligned in a column of its own: the prices start in one line."""
        sizes = self.sizes
        holder = tk.Frame(body, bg=body.cget("bg"), width=width, height=sizes.price + 4)
        holder.pack(side="left", padx=(0, sizes.space))
        holder.pack_propagate(False)
        if text:
            self.label(holder, text, color=self.colors.muted, font=self.pixels(sizes.price)).pack(side="right")

    def currency_row(self, body, reward, quote, best, loading, unit=None):
        """One piece's price in the column's currency (Fabi, 20.12.2026: "3× 0,08" as the book writes "3x"); green
        where the row is worth the most, Verisium muted (a pile's size varies, never the best row)."""
        sizes, muted = self.sizes, self.colors.muted
        small = self.pixels(sizes.small)
        color = muted if reward.kind == "verisium" else BEST if best else None
        weight = "normal" if reward.kind == "verisium" else "bold"
        price = self.amount(body, column_price(reward, quote, unit), color=color, font=self.pixels(sizes.price, weight),
                            icon=sizes.unit)
        if quote is None and not loading:
            price.configure(text=self.text("kein Marktpreis", "no market price"), fg=muted, font=small)
        price.pack(side="left")

    def gem_row(self, body, reward, state, best, unit=None):
        """A gem's Trade price like the currency's (Fabi, 19.12.2026: in place of the blue Trade button); a click
        opens the price check with its listings."""
        sizes, muted = self.sizes, self.colors.muted
        small = self.pixels(sizes.small)
        kind = state[0] if state else "off"
        if kind == "ok":
            self.amount(body, column_price(reward, state[2], unit), color=BEST if best else None,
                        font=self.pixels(sizes.price, "bold"), icon=sizes.unit).pack(side="left")
            self.label(body, "Trade", color=muted, font=small).pack(side="right", padx=(sizes.space, 0))
            return
        text = {"wait": "Trade …", "none": self.text("kein Angebot", "no listings")}.get(kind, "Trade ›")
        self.label(body, text, color=muted, font=small).pack(side="left")

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()


class BookHint(_PriceWindow):
    """A short note at the mouse in place of the prices: why no book was read, or, while a reading takes longer, that
    it runs. Clicks go through it to the game, it goes by itself after HINT_MS or with Escape."""

    NOTES = {
        "not_found": (("Runenbuch nicht erkannt", "Buch offen lassen und {key} nochmal drücken."),
                      ("Runeshape book not found", "Keep the book open and press {key} again.")),
        "no_game": (("Runenbuch nicht erkannt", "Das Spiel war nicht im Vordergrund{program}. Buch öffnen und {key} "
                     "im Spiel drücken."),
                    ("Runeshape book not found", "The game was not in front{program}. Open the book and press {key} "
                     "in game.")),
        "blank": (("Runenbuch nicht gelesen", "Das Spielbild war leer, wie im exklusiven Vollbild. Im Spiel Fenster "
                   "oder randloses Fenster wählen und {key} nochmal drücken."),
                  ("Runeshape book not read", "The game's picture was empty, as in exclusive fullscreen. Choose "
                   "windowed or borderless in the game and press {key} again.")),
        "error": (("Runenbuch nicht gelesen", "Die Texterkennung ist fehlgeschlagen. {key} nochmal drücken."),
                  ("Runeshape book not read", "Text recognition failed. Press {key} again.")),
        "reading": (("Runenbuch wird gelesen …", ""), ("Reading the Runeshape book …", "")),
    }
    # The Runbook key ("Item prüfen" on this key too) found neither an item under the mouse nor a book.
    SHARED = (("Kein Item und kein Runenbuch erkannt", "Maus über ein Item für den Preis-Check, oder Runenbuch, "
               "Brunnen bzw. Truhe öffnen und {key} nochmal drücken."),
              ("No item or Runeshape book found", "Point at an item for the price check, or open the Runeshape book, "
               "the Well of Souls or the stash and press {key} again."))
    FIRST = ("Das erste Lesen nach dem Start dauert ein paar Sekunden.",
             "The first reading after the start takes a few seconds.")
    PROGRAM = (", sondern {program}", ", {program} was")
    BUSY = ("{key} nutzt auch ein anderes Programm, etwa ein Grafik-Overlay. In den Optionen unter Handeln & Preise "
            "eine andere Taste wählen.",
            "Another program uses {key} too, such as a graphics overlay. Choose another key in the options under "
            "Trade & prices.")

    def __init__(self, app, reason, reader, *, program=None, busy=False, first=False, shared=False):
        super().__init__(app, reader)
        self.reason = reason
        px = self.px
        ground = TRANSPARENT if getattr(app, "color_key", False) else self.colors.shell
        self.window.configure(bg=ground)
        self.body.configure(bg=ground)
        texts = self.SHARED if shared and reason == "not_found" else self.NOTES.get(reason, self.NOTES["not_found"])
        title, note = texts[self.english]
        key = display_hotkey(getattr(app, "keys", {}).get(RUNESHAPE_ACTION, "") or "Alt+R", self.english)
        program = self.PROGRAM[self.english].format(program=program) if program and program != "Runbook" else ""
        notes = [note.format(key=key, program=program)] if note else []
        if reason == "reading" and first:
            notes.append(self.FIRST[self.english])
        if busy and reason != "reading":
            notes.append(self.BUSY[self.english].format(key=key))
        card = self.card(self.body, padx=14, pady=8, radius=12)
        card.pack()
        self.label(card.body, title, points=12, weight="bold", anchor="w").pack(fill="x")
        for line in notes:
            self.label(card.body, line, color=self.colors.muted, points=11, anchor="w", justify="left",
                       wraplength=px(440)).pack(fill="x", pady=(px(2), 0))
        window = self.window
        window.update_idletasks()
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        x, y = window.winfo_pointerxy()
        native = getattr(app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        place_x = x + px(20) if x + px(20) + width <= right else x - px(20) - width
        place_y = min(max(top, y + px(20)), bottom - height)
        self.show(max(left, place_x), max(top, place_y), width, height, through=True)
        # As a price job: it ends with the window, also when Escape closed it first.
        self.price_job = window.after(PROGRESS_LASTS if reason == "reading" else HINT_MS, window.destroy)


class BookOverview(_PriceWindow):
    """Linux, where the book is not read: what it can give, the currency by value, the gems a Trade search away. On
    Windows a book not read gets a note (BookHint) instead (Fabi, 19.12.2026: the overview was not understood)."""

    REASONS = {
        "linux": ("Unter Linux liest das Runbook das Buch noch nicht. Hier steht, was es geben kann.",
                  "On Linux the Runbook does not read the book yet. This is what it can give."),
    }

    def __init__(self, app, reason, reader):
        super().__init__(app, reader)
        self.reason = reason
        px = self.px
        bar = tk.Frame(self.body, bg=self.colors.shell)
        bar.pack(fill="x", padx=px(16), pady=(px(12), px(8)))
        self.close_mark(bar).pack(side="right")
        self.label(bar, self.text("Runenbuch", "Runeshape book"), points=15, weight="bold").pack(side="left")
        self.label(bar, self.text("Belohnungen nach Wert", "Rewards by value"), color=self.colors.muted,
                   points=11).pack(side="left", padx=(px(10), 0), pady=(px(3), 0))
        self.content = tk.Frame(self.body, bg=self.colors.shell)
        self.content.pack(fill="both", expand=True, padx=px(16), pady=(0, px(16)))
        self.draw()
        self.place()

    def place(self):
        window, px = self.window, self.px
        width = px(OVERVIEW_WIDTH)
        window.update_idletasks()
        x, y = window.winfo_pointerxy()
        native = getattr(self.app, "native", None)
        area = native.work_area(point=(x, y)) if native is not None else None
        left, top, right, bottom = area or (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        height = min(self.body.winfo_reqheight(), bottom - top - px(40))
        place_x = x + px(24) if x + px(24) + width <= right else x - px(24) - width
        place_y = min(max(top, y - px(40)), bottom - height - px(8))
        self.show(max(left, place_x), max(top, place_y), width, height)

    def draw(self):
        px, muted = self.px, self.colors.muted
        for child in self.content.winfo_children():
            child.destroy()
        if note := self.REASONS.get(self.reason):
            self.label(self.content, note[self.english], color=muted, points=11, justify="left",
                       wraplength=px(OVERVIEW_WIDTH - 40), anchor="w").pack(fill="x", pady=(0, px(10)))
        snapshots, loading = self.snapshots(("Verisium",))
        rewards = book_overview(snapshots.get("Verisium"))
        priced = [reward for reward in rewards if not reward.gem]
        if priced:
            card = self.card(self.content, padx=14, pady=8)
            card.pack(fill="x")
            for index, reward in enumerate(priced):
                row = tk.Frame(card.body, bg=card.body.cget("bg"))
                row.pack(fill="x", pady=px(3))
                if picture := self.item_icon(row, reward):
                    picture.pack(side="left", padx=(0, px(10)))
                name = reward.label(self.names)
                if reward.kind == "verisium":
                    name = self.text("Verisium (je Stück, Haufen variieren)", "Verisium (each, piles vary)")
                self.label(row, name, points=12, anchor="w").pack(side="left")
                quote = reward_quote(reward, snapshots)
                color = BEST if index == 0 and quote and reward.kind == "item" else None
                self.price(row, quote, color=color).pack(side="right")
        if not priced or (loading and len(priced) == 1):
            self.label(self.content, self.text("Marktpreise werden geladen …", "Loading the market prices …"),
                       color=muted, points=11, anchor="w").pack(fill="x", pady=(px(6), 0))
        gems = [reward for reward in rewards if reward.gem]
        if gems:
            card = self.card(self.content, padx=14, pady=12)
            card.pack(fill="x", pady=(px(12), 0))
            self.label(card.body, self.text("Kalguur-Gems", "Kalguuran gems"), points=13, weight="bold",
                       anchor="w").pack(fill="x")
            self.label(card.body, self.text("Fertigkeiten auf Stufe 20 · Klick sucht im Trade",
                                            "Skills at level 20 · click to search the Trade"),
                       color=muted, points=10, anchor="w").pack(fill="x", pady=(px(1), px(8)))
            # Two columns: the window takes its height from them before it shows.
            grid = tk.Frame(card.body, bg=card.body.cget("bg"))
            grid.pack(fill="x")
            grid.columnconfigure((0, 1), weight=1, uniform="gems")
            for index, reward in enumerate(gems):
                self.gem_button(grid, reward, size=11, pady=2).grid(row=index // 2, column=index % 2, sticky="ew",
                                                            padx=(0, 0 if index % 2 else px(6)), pady=(0, px(5)))
        self.wait_for_prices(loading)

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()
