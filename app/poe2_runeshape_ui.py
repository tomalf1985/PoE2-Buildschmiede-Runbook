"""The Runeshape book's hotkey: prices beside the open book.

With the book open, the hotkey reads the game picture (poe2_runeshape). Each reward row it recognises gets a chip
beside the book at the row's height, on the book's fixed grid of rows: currency its market price, a Kalguuran gem its price from GGG's Trade
(poe2_runeshape.GemPrices, one search per gem and level, kept an hour); a click on a gem opens the price check with its
listings. The grid is kept per game window: a reading elsewhere (a picture taken while the book still slid open) is
checked against a second picture before its prices show. Where no book is read (the game not in front, no book on
screen) a short note at the mouse says so and goes by itself. On Linux, without text
recognition, the same key opens the overview instead: the book's currency by value and its gems, each a Trade search
away.
"""

from __future__ import annotations

from dataclasses import replace
import logging
import queue
from statistics import median
from threading import Thread
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from poe2_build_art import build_icon
from poe2_build_import_interface_controls import PlanLooks, Pill, RoundCard
from poe2_build_import_interface_workspace import plan_palette
from poe2_hotkeys import RUNESHAPE_ACTION, display_hotkey
from poe2_market import market_exchange_rates, market_unit_art
from poe2_overlay_base import SUCCESS, TRANSPARENT
from poe2_overlay_theme_art import mix_color
from poe2_price_summary import price_text
from poe2_runeshape import (BOOK_CLOSED_SHARE, BookLine, GemPrices, book_area, book_grid, book_overview,
                            changed_share, gem_item_text, read_book, reward_quote)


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
# How often the book's picture in the game is compared with the one read (ms), and how many looks in a row must find
# it changed before the prices close (Fabi, 18.12.2026: they should go with the book).
WATCH_POLL = 600
WATCH_CLOSED = 2
# The most valuable row reads green, as on the draft page.
BEST = SUCCESS
# Colour direction B (Fabi, 18.12.2026): grey ground, round cards without a frame, buttons in the theme's blue,
# white headings, larger pictures and writing.
WIDTH = 250
# Wide enough for the longest gem name at 11 pt in each of the two columns.
OVERVIEW_WIDTH = 580
PRICE_ICON = 26
ITEM_ICON = 30


def stack_quote(quote, count):
    """The price of `count` pieces, in every unit the quote has; None stays None."""
    if quote is None:
        return None
    return replace(quote, value=quote.value * count, values=tuple((unit, value * count) for unit, value in quote.values))


def _text(app, german, english):
    return english if app.language == "en" else german


class RuneshapeReader:
    """What the hotkey does: one reading of the book per press, then its prices beside it or a note why not."""

    def __init__(self, app):
        self.app = app
        self.window = None
        self.reading = False
        self.poll_job = None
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

    def press(self, stash=True):
        app = self.app
        guide = getattr(app, "current", None)
        if guide is None or self.reading:
            return
        from poe2_item_actions_ui import at_the_well

        if at_the_well():
            if self.well is None:
                from poe2_well_reader import WellReader

                self.well = WellReader(app)
            self.well.press()
            return
        # A second look of an earlier press no longer counts.
        self.generation += 1
        self._stop_confirm()
        self.book_held, self.book_pending = False, None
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
            self.show_overview("linux")
            return
        try:
            view = self.view = native.game_panel_view()
        except OSError:
            logging.exception("Runenbuch: Spielfenster nicht gefunden.")
            view = None
        capture = self._capture()
        if capture is None:
            logging.info("Runenbuch nicht gelesen: %s.", "kein Bild vom Spiel" if view else "Spiel nicht im Vordergrund")
            self._outcome(lambda: self.show_hint("no_game"))
            return
        self._read(capture, self._first_reading)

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
        self._poll_later(result, done, second)

    def _poll_later(self, result, done, second):
        job = self.app.root.after(READ_POLL, lambda: self._poll(result, done, second))
        if second:
            self.confirm_job = job
        else:
            self.poll_job = job

    def _poll(self, result, done, second=False):
        if second:
            self.confirm_job = None
        else:
            self.poll_job = None
        try:
            lines, rewards = result.get_nowait()
        except queue.Empty:
            self._poll_later(result, done, second)
            return
        if not second:
            self.reading = False
        if not getattr(self.app, "closed", False):
            done(lines, rewards)

    def _first_reading(self, lines, rewards):
        if not rewards:
            if lines is not None:
                # What the text recognition saw, so a book it missed can be looked into (overlay_fehler.txt).
                seen = " | ".join(str(line[0])[:40] for line in lines[:4])
                logging.info("Runenbuch nicht erkannt: %d Textzeilen, keine Belohnung darunter (%s).", len(lines),
                             seen)
            self._outcome(lambda: self.show_hint("error" if lines is None else "not_found"))
            return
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

    def show_hint(self, reason):
        """No book read: a short note at the mouse; the prices of an earlier reading are gone already."""
        self.close()
        self.window = BookHint(self.app, reason, self).window

    def gem_prices(self):
        if self.gems is None:
            self.gems = GemPrices()
        return self.gems

    def close(self):
        self._stop_watch()
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None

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
        if self.poll_job is not None:
            self.app.root.after_cancel(self.poll_job)
            self.poll_job = None
        self._stop_confirm()
        if self.well is not None:
            self.well.stop()
        if self.stash is not None:
            self.stash.stop()
        self.close()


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
        family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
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

    def label(self, parent, text, *, color=None, points=11, weight="normal", bg=None, **options):
        return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=color or self.colors.text, bd=0,
                        font=self.font(points, weight), **options)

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

    def price(self, parent, quote, *, prefix="", color=None, points=13, weight="bold"):
        """'1,5 ⬤' with the unit's icon; '…' without a quote."""
        quote = quote.priced_in() if quote else None
        text = prefix + (price_text(quote.value, self.app.language) if quote else "…")
        label = self.label(parent, text, color=color, points=points, weight=weight)
        if quote and (art := build_icon(label, market_unit_art(quote.unit), self.px(PRICE_ICON))):
            label.configure(image=art, compound="right", padx=self.px(3))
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
    """A narrow column right of the book, a chip at the height of each row it recognised. With the book's grid
    (poe2_runeshape.BookGrid) each chip stands on its row's place in it, a row the OCR read a little off included."""

    def __init__(self, app, rewards, reader, grid=None):
        super().__init__(app, reader)
        self.rewards = rewards
        self.centres = [grid.slot(y + height / 2) if grid else y + height / 2
                        for _, y, _, height in (reward.line.box for reward in rewards)]
        # Windows: the colour key leaves only the chips over the game; elsewhere they sit on a grey column.
        self.ground = TRANSPARENT if getattr(app, "color_key", False) else self.colors.shell
        self.window.configure(bg=self.ground)
        self.body.configure(bg=self.ground)
        boxes = [reward.line.box for reward in rewards]
        px = self.px
        height = median(box[3] for box in boxes)
        row_height = max(px(16), round(height))
        right = round(grid.right) if grid else max(box[0] + box[2] for box in boxes)
        top = round(min(self.centres) - height / 2)
        bottom = round(max(self.centres) + height / 2)
        # The title as a chip of its own: the window shows only its chips. No button beside it: a stray click there
        # opened the overview in place of the prices (Fabi, 19.12.2026).
        bar = self.card(self.body, padx=12, pady=5, radius=12)
        bar.pack(anchor="w", pady=(0, px(4)))
        self.label(bar.body, self.text("Runenbuch", "Runeshape book"), points=12, weight="bold").pack(side="left")
        self.close_mark(bar.body).pack(side="right", padx=(px(14), 0))
        self.window.update_idletasks()
        heading = self.body.winfo_reqheight() + px(4)
        self.rows = tk.Frame(self.body, bg=self.ground, height=bottom - top + px(24))
        self.rows.pack(fill="both", expand=True)
        self.layer = None
        self.shown = None
        self.asked = False
        width = px(WIDTH)
        # Beside the book's edge: the rows end a little inside it, its frame and scroll bar follow.
        x, y = right + round(2.6 * row_height), top - heading
        native = getattr(app, "native", None)
        area = native.work_area(point=(right, top)) if native is not None else None
        if area:
            x = min(x, area[2] - width)
            y = max(area[1], y)
        self.origin = top
        self.draw()
        self.show(x, y, width, heading + bottom - top + px(24))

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
        worth = {}
        for index, reward in enumerate(self.rewards):
            if reward.kind == "item" and quotes[index] is not None:
                worth[index] = quotes[index].priced_in("Divine Orb").value * reward.count
            elif (state := gems.get(index)) and state[0] == "ok":
                worth[index] = state[2].priced_in("Divine Orb").value
        best = max(worth, key=worth.get) if worth else None
        waiting = any(state is not None and state[0] == "wait" for state in gems.values())
        # A new look only where something changed, laid over the old one before it goes: no flicker.
        shown = (tuple(quotes.values()), tuple(gems.values()), best, loading)
        if shown != self.shown:
            self.shown = shown
            layer = tk.Frame(self.rows, bg=self.ground)
            layer.place(x=0, y=0, relwidth=1, relheight=1)
            for index, reward in enumerate(self.rewards):
                if reward.gem:
                    chip = self.gem_chip(layer, reward, gems.get(index), index == best)
                else:
                    chip = self.currency_chip(layer, reward, quotes[index], index == best, loading)
                # The window starts `heading` above the first row; the rows below the title, px(4) lower.
                chip.place(x=0, y=round(self.centres[index]) - self.origin + self.px(4), anchor="w")
            if self.layer is not None:
                self.layer.destroy()
            self.layer = layer
        online = getattr(self.app, "website_enabled", True) is True
        if loading and self.price_tries < PRICE_TRIES or waiting or gems and online and not self.asked:
            self.wait_for_prices(True, GEM_TRIES)

    def currency_chip(self, parent, reward, quote, best, loading):
        px, muted = self.px, self.colors.muted
        # The most valuable row on a faint green card, its price green.
        chip = self.card(parent, fill=mix_color(self.colors.card, BEST, .14) if best else None, padx=10, pady=4,
                         radius=12)
        if reward.kind == "verisium":
            price = self.price(chip.body, quote, prefix=self.text("je Verisium ", "per Verisium "), color=muted,
                               points=11, weight="normal")
        else:
            # A stack shows what all of it is worth, not one piece "× 3" (Fabi, 18.12.2026).
            stack = reward.kind == "item" and reward.count > 1
            price = self.price(chip.body, stack_quote(quote, reward.count) if stack else quote,
                               color=BEST if best else None, points=14)
        price.pack(side="left")
        if reward.kind == "item" and reward.count > 1:
            self.label(chip.body, self.text(f"für {reward.count}", f"for {reward.count}"), color=muted,
                       points=11).pack(side="left", padx=(px(6), 0))
        if quote is None and not loading:
            price.configure(text=self.text("kein Marktpreis", "no market price"), fg=muted, font=self.font(11))
        return chip

    def gem_chip(self, parent, reward, state, best):
        """A gem's Trade price as a capsule like the currency's (Fabi, 19.12.2026: in place of the blue Trade button);
        a click opens the price check with its listings."""
        px, muted = self.px, self.colors.muted
        chip = self.card(parent, fill=mix_color(self.colors.card, BEST, .14) if best else None, padx=10, pady=4,
                         radius=12)
        kind = state[0] if state else "off"
        if kind == "ok":
            self.price(chip.body, state[2], color=BEST if best else None, points=14).pack(side="left")
            self.label(chip.body, "Trade", color=muted, points=10).pack(side="left", padx=(px(6), 0))
        elif kind == "wait":
            self.label(chip.body, "Trade …", color=muted, points=11).pack(side="left")
        elif kind == "none":
            self.label(chip.body, self.text("kein Angebot", "no listings"), color=muted, points=11).pack(side="left")
        else:
            self.label(chip.body, "Trade ›", color=muted, points=11).pack(side="left")
        self.clickable(chip, lambda: self.check_gem(reward))
        return chip

    def redraw(self):
        super().redraw()
        if self.window.winfo_exists():
            self.draw()


class BookHint(_PriceWindow):
    """No book read: a short note at the mouse in place of the prices. Clicks go through it to the game, it goes by
    itself after HINT_MS or with Escape. It never reads the game again on its own: one look per press of the key."""

    NOTES = {
        "not_found": (("Runenbuch nicht erkannt", "Buch offen lassen und {key} nochmal drücken."),
                      ("Runeshape book not found", "Keep the book open and press {key} again.")),
        "no_game": (("Runenbuch nicht erkannt", "Das Spiel war nicht im Vordergrund. Buch öffnen und {key} im Spiel "
                     "drücken."),
                    ("Runeshape book not found", "The game was not in front. Open the book and press {key} in game.")),
        "error": (("Runenbuch nicht gelesen", "Die Texterkennung ist fehlgeschlagen. {key} nochmal drücken."),
                  ("Runeshape book not read", "Text recognition failed. Press {key} again.")),
    }

    def __init__(self, app, reason, reader):
        super().__init__(app, reader)
        self.reason = reason
        px = self.px
        ground = TRANSPARENT if getattr(app, "color_key", False) else self.colors.shell
        self.window.configure(bg=ground)
        self.body.configure(bg=ground)
        title, note = self.NOTES.get(reason, self.NOTES["not_found"])[self.english]
        key = display_hotkey(getattr(app, "keys", {}).get(RUNESHAPE_ACTION, "") or "Alt+R", self.english)
        card = self.card(self.body, padx=14, pady=8, radius=12)
        card.pack()
        self.label(card.body, title, points=12, weight="bold", anchor="w").pack(fill="x")
        self.label(card.body, note.format(key=key), color=self.colors.muted, points=11, anchor="w", justify="left",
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
        self.price_job = window.after(HINT_MS, window.destroy)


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
