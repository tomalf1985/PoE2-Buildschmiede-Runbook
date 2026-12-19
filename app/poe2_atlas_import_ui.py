"""Taking the own Atlas tree over from the game: the flow behind the Atlas tree page's button (poe2_atlas_import).

A click on the button waits for the game: the player clicks next to the open tree in the game, not on a node, whose
card would cover the tree. As soon as the game is in front the Runbook takes its picture, without its own windows,
and reads it in a thread. The result shows in the page's tree as a preview, with what the reading could not say: picks
it could not read, the part of the tree no picture showed yet. Another picture (the Atlas tree's lower part) adds to
the first. "Übernehmen" makes the preview the own tree. The game's counter (24/35), where Windows' text recognition
finds it in the same picture, is the check: a different count warns before one takes the tree over.
"""

from __future__ import annotations

import logging
import queue
import time
from threading import Thread

from poe2_atlas_import import READ_HEIGHT, Picture, apply_import, counter_check, counters, merge, read_picture
from poe2_language import display_label

WAIT_SECONDS = 20  # how long the button waits for the game to come in front
POLL_MS = 200
SETTLE_MS = 450  # after the game came in front: the click's own effects fade before the picture

TEXT = {
    "button": ("Aus dem Spiel übernehmen", "Aus dem Spiel übernehmen", "Take over from the game"),
    "title": ("Baum aus dem Spiel", "Tree aus dem Spiel", "Tree from the game"),
    "wait": ("Öffne im Spiel den Baum und klick daneben ins Bild, nicht auf einen Knoten. Das Runbook nimmt ihn dann "
             "auf.",
             "Öffne im Spiel den Tree und klick daneben ins Bild, nicht auf einen Node. Das Runbook nimmt ihn dann "
             "auf.",
             "Open the tree in the game and click next to it, not on a node. The Runbook then takes its picture."),
    "read": ("Lese den Baum …", "Lese den Tree …", "Reading the tree …"),
    "nogame": ("Das Spiel kam nicht nach vorn. Noch einmal versuchen?", "Das Spiel kam nicht nach vorn. Noch einmal "
               "versuchen?", "The game did not come to the front. Try again?"),
    "none": ("Im Bild war kein Baum zu erkennen. Ist der Baum offen und die Maus nicht auf einem Knoten?",
             "Im Bild war kein Tree zu erkennen. Ist der Tree offen und die Maus nicht auf einem Node?",
             "No tree found in the picture. Is the tree open and the mouse off its nodes?"),
    "other": ("Diese Aufnahme zeigt einen anderen Baum: die vorige ist verworfen.",
              "Diese Aufnahme zeigt einen anderen Tree: die vorige ist verworfen.",
              "This picture shows another tree: the one before is dropped."),
    "found": ("{tree}: {points} erkannt, im Baum oben als Vorschau.", "{tree}: {points} erkannt, im Tree oben als "
              "Vorschau.", "{tree}: {points} found, previewed in the tree above."),
    "pictures": ("Aus {count} Aufnahmen.", "Aus {count} Aufnahmen.", "From {count} pictures."),
    "unseen": ("{count} Knoten waren noch nicht im Bild: scroll im Spiel dorthin und nimm noch einmal auf.",
               "{count} Nodes waren noch nicht im Bild: scroll im Spiel dorthin und nimm noch einmal auf.",
               "{count} nodes were not in the picture yet: scroll there in the game and take another picture."),
    "unread": ("{count} Wahl nicht lesbar: {names}. Bitte im Baum prüfen.",
               "{count} Choice nicht lesbar: {names}. Bitte im Tree prüfen.",
               "{count} pick unreadable: {names}. Please check it in the tree."),
    "unread_many": ("{count} Wahlen nicht lesbar: {names}. Bitte im Baum prüfen.",
                    "{count} Choices nicht lesbar: {names}. Bitte im Tree prüfen.",
                    "{count} picks unreadable: {names}. Please check them in the tree."),
    "ok": ("✓ Passt zum Zähler im Spiel ({spent}/{total}).", "✓ Passt zum Zähler im Spiel ({spent}/{total}).",
           "✓ Matches the game's counter ({spent}/{total})."),
    "differs": ("Achtung: Im Spiel steht {spent}/{total}, erkannt sind {points}. Bitte vergleichen, bevor du "
                "übernimmst.",
                "Achtung: Im Spiel steht {spent}/{total}, erkannt sind {points}. Bitte vergleichen, bevor du "
                "übernimmst.",
                "Careful: the game shows {spent}/{total}, {points} were found. Please compare before you take it "
                "over."),
    "compare": ("Vergleiche mit dem Zähler im Spiel: {points}.", "Vergleiche mit dem Zähler im Spiel: {points}.",
                "Compare with the game's counter: {points}."),
    "take": ("Übernehmen", "Übernehmen", "Take over"),
    "again": ("Noch eine Aufnahme", "Noch eine Aufnahme", "Another picture"),
    "retry": ("Noch einmal", "Noch einmal", "Try again"),
    "cancel": ("Abbrechen", "Abbrechen", "Cancel"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def points_text(count, language):
    if language == "en":
        return f"{count} point" + ("" if count == 1 else "s")
    return f"{count} " + ("Punkt" if count == 1 else "Punkte")


class AtlasImport:
    """One take-over from the game, kept by the Endgame panel while its page is drawn again.

    phase: "wait" for the game, "read" in the thread, "done" with a preview, "none" (no tree in the picture),
    "nogame" (the game did not come forward)."""

    def __init__(self, panel, state):
        self.panel, self.state = panel, state
        self.phase = "wait"
        self.readings = []
        self.result = None
        self.fractions = []
        self.dropped = False  # the last picture showed another sub-tree than the ones before
        self.job = None
        self.deadline = 0.0
        self.front_since = None

    @property
    def native(self):
        app = getattr(self.panel, "app", None)
        return getattr(app, "native", None)

    @staticmethod
    def available(panel):
        """Where the game's picture can be read and the own tree is kept (not in the welcome's sample HUD)."""
        native = getattr(getattr(panel, "app", None), "native", None)
        return bool(native and getattr(native, "atlas_reading", False) and getattr(panel, "atlas_tree_store", None))

    # The flow ---------------------------------------------------------------------------------------------------
    def start(self):
        self._cancel_job()
        self.phase = "wait"
        self.deadline = time.monotonic() + WAIT_SECONDS
        self.front_since = None
        self._later(POLL_MS, self._poll)

    def _later(self, delay, callback):
        self.job = self.panel.after(delay, callback)

    def _cancel_job(self):
        if self.job is not None:
            try:
                self.panel.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _poll(self):
        self.job = None
        if self.phase != "wait":
            return
        native = self.native
        try:
            view = native.game_panel_view() if native else None
        except OSError:
            view = None
        now = time.monotonic()
        if view is None:
            self.front_since = None
            if now > self.deadline:
                self.phase = "nogame"
                self._update()
                return
            self._later(POLL_MS, self._poll)
            return
        if self.front_since is None:
            self.front_since = now
            self._later(SETTLE_MS, self._poll)
            return
        try:
            frame = native.capture_game_screen(view, READ_HEIGHT)
            book = native.capture_game_book(view)
        except OSError:
            logging.exception("Atlas-Import: Spielbild nicht aufgenommen.")
            frame = book = None
        if frame is None:
            self.front_since = None
            self._later(POLL_MS, self._poll)
            return
        self.phase = "read"
        self._update()
        result = queue.Queue(maxsize=1)
        tree = self.state.tree

        def work():
            reading, lines = None, ()
            try:
                width, height, data = frame
                reading = read_picture(tree, Picture(width, height, data, 4))
            except Exception:
                logging.exception("Atlas-Import: Baum nicht gelesen.")
            if reading is not None and book is not None:
                try:
                    lines = native.read_game_lines(book)
                except Exception:
                    logging.exception("Atlas-Import: Zähler nicht gelesen.")
            result.put((reading, lines))

        Thread(target=work, name="atlas-import", daemon=True).start()
        self._later(POLL_MS, lambda: self._collect(result))

    def _collect(self, result):
        self.job = None
        try:
            reading, lines = result.get_nowait()
        except queue.Empty:
            self._later(POLL_MS, lambda: self._collect(result))
            return
        self.take_reading(reading, lines)

    def take_reading(self, reading, lines=()):
        """Adds what one picture showed; the preview follows."""
        if reading is None:
            self.phase = "none"
            self._update()
            return
        self.dropped = bool(self.readings) and reading.subtree != self.readings[0].subtree
        if self.dropped:
            self.readings, self.fractions = [], []
        self.readings.append(reading)
        for fraction in counters(lines):
            if fraction not in self.fractions:
                self.fractions.append(fraction)
        state = self.state
        self.result = merge(state.tree, self.readings)
        state.preview = apply_import(state.mine, self.result)
        state.preview_tree = self.result.subtree
        state.choose_subtree(self.result.subtree)
        self.phase = "done"
        self._update()

    def take_over(self):
        """The preview becomes the own tree; its sub-tree shows the own tree, not a goal's suggestion."""
        state = self.state
        if state.preview is None:
            return
        state.mine = state.preview
        state.goals.pop(state.preview_tree, None)
        self.close(update=False)
        self._update(saved=True)

    def close(self, update=True):
        self._cancel_job()
        state = self.state
        state.preview = None
        state.preview_tree = None
        if getattr(self.panel, "atlas_import", None) is self:
            self.panel.atlas_import = None
        if update:
            self._update()

    def _update(self, saved=False):
        page = getattr(self.panel, "atlas_tree_page", None)
        if page is not None and page._alive():
            page._import_changed(saved)

    # What the page shows ----------------------------------------------------------------------------------------
    def lines(self, language):
        """(text, role) lines for the page's card: "note" for what to check or do, "danger" for a counter that
        differs or a failed picture, "ok" for the counter's tick."""
        phase = self.phase
        if phase in ("wait", "read", "nogame", "none"):
            return [(text(phase, language), "danger" if phase in ("nogame", "none") else "text")]
        result, tree = self.result, self.state.tree
        out = []
        if self.dropped:
            out.append((text("other", language), "muted"))
        out.append((text("found", language, tree=tree.tree_name(result.subtree, language),
                         points=points_text(result.points, language)), "text"))
        if len(self.readings) > 1:
            out.append((text("pictures", language, count=len(self.readings)), "muted"))
        if result.unseen:
            out.append((text("unseen", language, count=len(result.unseen)), "note"))
        if result.unread:
            names = ", ".join(sorted(tree.name(ident, language) for ident in result.unread))
            key = "unread" if len(result.unread) == 1 else "unread_many"
            out.append((text(key, language, count=len(result.unread), names=names), "note"))
        check = counter_check(result, self.fractions)
        if check is None:
            if not result.unseen:
                out.append((text("compare", language, points=points_text(result.points, language)), "muted"))
        elif check[0] == "ok":
            out.append((text("ok", language, spent=check[1][0], total=check[1][1]), "ok"))
        else:
            out.append((text("differs", language, spent=check[1][0], total=check[1][1], points=result.points),
                        "danger"))
        return out

    def buttons(self, language):
        """(label, action, primary) for the card's buttons."""
        if self.phase == "done":
            return [(text("take", language), self.take_over, True), (text("again", language), self.start, False),
                    (text("cancel", language), self.close, False)]
        if self.phase in ("nogame", "none"):
            return [(text("retry", language), self.start, True), (text("cancel", language), self.close, False)]
        return [(text("cancel", language), self.close, False)]
