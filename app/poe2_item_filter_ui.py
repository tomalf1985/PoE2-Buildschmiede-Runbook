"""The item filter in the Runbook: a pop-up for an item seen in game and a window for the whole filter (Fabi,
19.12.2026).

The hotkey (Alt+F) works like the price check: in game, the game copies the item under the mouse along. With an item
the pop-up opens beside the mouse and keeps the keyboard with the game (Escape closes it). Fabi's choice of
19.12.2026: it shows the item as the game draws it, big tiles that hide at once (this base, the class keeping the top
bases, the armour type, all but this base), "more" and "less prominent" along the steps of its kind, a ladder of every
step behind "Details" (one click straight to the top, like a Divine Orb) and, for stacks, "from N like Divine". Every
click writes the filter; undo takes it back. Without an item (or from the pop-up) the window opens with two big tabs:
what the filter shows, kind by kind, and the player's changes with before → after, on/off and undo.

After Fabi's test in game (20.12.2026): the pop-up moves by its head, "more" and "less prominent" show the label they
lead to, and the stack tile says what it does, with an i that explains it.

Why no HUD part: the filter is decided a few times an evening and needs no place on screen between those moments;
the pop-up is the quick path in game, the window the overview at the desk (decision in itemfilter.fertig).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import json
import logging
from pathlib import Path
import re
from threading import RLock, Thread
import time
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from poe2_build_import_interface_controls import Notice, PlanLooks, PlanMenu, Pill, RoundCard
from poe2_build_import_interface_workspace import chrome_family, plan_palette
from poe2_item_filter import (active_filter, base_info, bases_of_class, evaluate, filter_sources, game_folder,
                              german_class, parse_color, parse_filter, read_filter, read_item)
from poe2_item_filter_rules import (ARMOUR_CLASSES, DEFENCES, FAMILIES, FAMILY_NAMES, GEAR_RARITIES,
                                    JEWELLERY_CLASSES, LAYER_FILE, PALETTES, SECTION_NUMBER, TOP_LIKE, WEAPON_CLASSES,
                                    Choice, Layer, Rule, apply_layer, build_filter, choices_for, class_of_base,
                                    defence_label, describe_rule, explain, insert_place, known_classes,
                                    language_index, like_block, look_ladder, needs_update, pick_source, rule_look_name,
                                    rule_order, rule_valid, stack_steps, step_label, step_of, style_family,
                                    style_rank, style_strength, tier_outcomes, top_bases)
from poe2_hotkeys import ITEM_FILTER_ACTION
from poe2_language import display_label
from poe2_overlay_controls import BRAND_ICON_SIZE, BRAND_POINTS, BrandTitle, brand_sand, brand_title, title_close
from poe2_overlay_theme_art import mix_color
from poe2_round_art import DISC, disc_icon

POPUP_WIDTH = 560
BUILDER_WIDTH = 300  # inner width of the "Neue Regel" card in the window's first column
SHOWN_COLOR = "#56dc88"
HIDDEN_COLOR = "#ff907f"
SAND, SAND_TEXT = "#b9a482", "#1d1607"
BACKUP_DIR = "itemfilter-sicherung"

TEXT = {
    "title": ("Itemfilter", "Itemfilter", "Item filter"),
    "shown": ("Dein Filter zeigt das Item", "Dein Filter zeigt das Item", "Your filter shows this item"),
    "hidden": ("Dein Filter blendet das Item aus", "Dein Filter hidet das Item", "Your filter hides this item"),
    "shown_at": ("Dein Filter zeigt das Item bei {tiers}", "Dein Filter zeigt das Item bei {tiers}",
                 "Your filter shows this item at {tiers}"),
    "no_rule": ("Keine Regel greift", "Keine Regel greift", "No rule applies"),
    "tier": ("Tier im Spiel:", "Tier im Spiel:", "Tier in game:"),
    "tier_hint": ("Die Kopie nennt die Tier nicht. Tippe an, welche das Item im Spiel zeigt.",
                  "Die Kopie nennt die Tier nicht. Tippe an, welche das Item im Spiel zeigt.",
                  "The copy does not state the tier. Pick the one the game shows."),
    "what_hide": ("Was soll weg?", "Was soll weg?", "What should go?"),
    "what_show": ("Was soll wieder sichtbar sein?", "Was soll wieder sichtbar sein?", "What should show again?"),
    "rarity": ("Seltenheit", "Rarity", "Rarity"),
    "tiers": ("Tierstufen", "Tiers", "Tiers"),
    "all_tiers": ("Alle", "Alle", "All"),
    "up_to": ("bis T{tier}", "bis T{tier}", "up to T{tier}"),
    "from": ("ab T{tier}", "ab T{tier}", "from T{tier}"),
    "endgame": ("Nur Endgame", "Nur Endgame", "Endgame only"),
    "keep_top": ("Top-Basen behalten ({count})", "Top-Bases behalten ({count})", "Keep top bases ({count})"),
    "keep_top_hint": ("FilterBlades beste Basen dieser Klasse bleiben sichtbar, für den Markt.",
                      "FilterBlades beste Bases dieser Klasse bleiben sichtbar, für den Markt.",
                      "FilterBlade's best bases of this class stay visible, for the market."),
    "hide": ("Ausblenden", "Ausblenden", "Hide"),
    "show": ("Wieder zeigen", "Wieder zeigen", "Show again"),
    "cancel": ("Abbrechen", "Abbrechen", "Cancel"),
    "window": ("Alle Regeln", "Alle Regeln", "All rules"),
    "undo": ("Rückgängig", "Rückgängig", "Undo"),
    "done": ("Fertig", "Fertig", "Done"),
    "saved": ("Gespeichert: {rule}", "Gespeichert: {rule}", "Saved: {rule}"),
    "removed": ("Entfernt: {rule}", "Entfernt: {rule}", "Removed: {rule}"),
    "still_shown": ("Achtung: FilterBlade zeigt dieses Item schon vorher ({where}). Dort kommt keine eigene Regel "
                    "hin; schalte es in FilterBlade aus.",
                    "Achtung: FilterBlade zeigt dieses Item schon vorher ({where}). Dort kommt keine eigene Regel "
                    "hin; schalte es in FilterBlade aus.",
                    "Note: FilterBlade shows this item earlier ({where}), before your rules can act. Switch it off "
                    "in FilterBlade."),
    "maybe_still_shown": ("Achtung: FilterBlade zeigt dieses Item womöglich schon vorher ({where}), je nach Mods. "
                          "Dort kommt keine eigene Regel hin.",
                          "Achtung: FilterBlade zeigt dieses Item womöglich schon vorher ({where}), je nach Mods. "
                          "Dort kommt keine eigene Regel hin.",
                          "Note: FilterBlade may show this item earlier ({where}), depending on its mods. No own rule "
                          "reaches it there."),
    "maybe_still_hidden": ("Achtung: FilterBlade blendet dieses Item womöglich schon vorher aus ({where}), je nach "
                           "Mods. Dort kommt keine eigene Regel hin.",
                           "Achtung: FilterBlade blendet dieses Item womöglich schon vorher aus ({where}), je nach "
                           "Mods. Dort kommt keine eigene Regel hin.",
                           "Note: FilterBlade may hide this item earlier ({where}), depending on its mods. No own "
                           "rule reaches it there."),
    "still_hidden": ("Achtung: FilterBlade blendet dieses Item schon vorher aus ({where}). Dort kommt keine eigene "
                     "Regel hin; schalte es in FilterBlade ein.",
                     "Achtung: FilterBlade blendet dieses Item schon vorher aus ({where}). Dort kommt keine eigene "
                     "Regel hin; schalte es in FilterBlade ein.",
                     "Note: FilterBlade hides this item earlier ({where}), before your rules can act. Switch it on "
                     "in FilterBlade."),
    "remove_rule": ("Deine Regel zurücknehmen", "Deine Regel zurücknehmen", "Take your rule back"),
    "remove": ("Zurücknehmen", "Zurücknehmen", "Take back"),
    "reload": ("Im Spiel neu laden: Esc → Optionen → Spiel → Itemfilter → Neu-laden-Knopf (Kreispfeil).",
               "Im Spiel neu laden: Esc → Options → Game → Item Filter → Reload-Knopf (Kreispfeil).",
               "Reload in game: Esc → Options → Game → Item Filter → reload button (circular arrow)."),
    "choose_once": ("Einmalig: Dort „{name}“ auswählen. Ab dann reicht Neu laden.",
                    "Einmalig: Dort „{name}“ auswählen. Ab dann reicht Reload.",
                    "Once: pick “{name}” there. From then on, reloading is enough."),
    "active": ("Im Spiel aktiv: {name}", "Im Spiel aktiv: {name}", "Active in game: {name}"),
    "no_filter": ("Kein Itemfilter gefunden", "Kein Itemfilter gefunden", "No item filter found"),
    "no_filter_hint": ("Exportiere deinen Filter mit FilterBlade (oder synchronisiere ihn) und öffne das Fenster "
                       "erneut. Das Runbook sucht im Spielordner unter Dokumente/My Games/Path of Exile 2.",
                       "Exportiere deinen Filter mit FilterBlade (oder synce ihn) und öffne das Fenster erneut. "
                       "Das Runbook sucht im Spielordner unter Dokumente/My Games/Path of Exile 2.",
                       "Export your filter with FilterBlade (or sync it) and open this again. The Runbook looks in "
                       "Documents/My Games/Path of Exile 2."),
    "error": ("Konnte den Filter nicht schreiben: {error}", "Konnte den Filter nicht schreiben: {error}",
              "Could not write the filter: {error}"),
    "rules": ("Deine Regeln", "Deine Regeln", "Your rules"),
    "no_anchor": ("Dein Filter hat keinen Abschnitt [[0600]]. Deine Regeln stehen vor [[{section}]] und können "
                  "damit auch Items davor erreichen.",
                  "Dein Filter hat keinen Abschnitt [[0600]]. Deine Regeln stehen vor [[{section}]] und können "
                  "damit auch Items davor erreichen.",
                  "Your filter has no section [[0600]]. Your rules stand before [[{section}]] and may reach items "
                  "of earlier sections, too."),
    "no_anchor_top": ("Dein Filter ist kein FilterBlade-Export mit Abschnitten. Deine Regeln stehen ganz oben und "
                      "gelten vor allem anderen.",
                      "Dein Filter ist kein FilterBlade-Export mit Abschnitten. Deine Regeln stehen ganz oben und "
                      "gelten vor allem anderen.",
                      "Your filter is no FilterBlade export with sections. Your rules stand at the top and come "
                      "before everything else."),
    "always_show": ("Siehst du es im Spiel trotzdem, markiert das Spiel es als „immer zeigen“ (AlwaysShow). "
                    "FilterBlade zeigt solche Items vor allen Ausblende-Regeln; die Kopie verrät das Merkmal nicht.",
                    "Siehst du es im Spiel trotzdem, markiert das Spiel es als „immer zeigen“ (AlwaysShow). "
                    "FilterBlade zeigt solche Items vor allen Hide-Regeln; die Kopie verrät das Merkmal nicht.",
                    "If you still see it in game, the game marks it \"always shown\" (AlwaysShow). FilterBlade "
                    "shows such items before every hide rule; the copy does not tell."),
    "rules_order": ("Von oben nach unten gilt die erste passende Regel: einzelne Basen vor ganzen Klassen, "
                    "die neueste zuerst.",
                    "Von oben nach unten gilt die erste passende Regel: einzelne Bases vor ganzen Klassen, "
                    "die neueste zuerst.",
                    "Top to bottom, the first rule that fits decides: single bases before whole classes, the newest "
                    "first."),
    "no_rules": ("Noch keine eigenen Regeln. Drück im Spiel {hotkey} über einem Item, das du nicht sehen willst, "
                 "oder bau hier eine.",
                 "Noch keine eigenen Regeln. Drück im Spiel {hotkey} über einem Item, das du nicht sehen willst, "
                 "oder bau hier eine.",
                 "No rules of your own yet. Press {hotkey} over an item you do not want to see, or build one here."),
    "new_rule": ("Neue Regel", "Neue Regel", "New rule"),
    "weapons": ("Waffen", "Waffen", "Weapons"),
    "armour": ("Rüstung", "Armour", "Armour"),
    "jewellery": ("Schmuck", "Jewellery", "Jewellery"),
    "defence": ("Rüstungsart", "Defence Type", "Defence type"),
    "any_defence": ("Jede", "Jede", "Any"),
    "add": ("Regel hinzufügen", "Regel hinzufügen", "Add rule"),
    "need_class": ("Wähle mindestens eine Klasse.", "Wähle mindestens eine Klasse.", "Pick at least one class."),
    "on": ("An", "An", "On"),
    "off": ("Aus", "Aus", "Off"),
    "delete": ("Löschen", "Löschen", "Delete"),
    "structure": ("So ist dein Filter gebaut", "So ist dein Filter gebaut", "How your filter is built"),
    "section_counts": ("{show} zeigen · {hide} blenden aus · {off} aus", "{show} Show · {hide} Hide · {off} aus",
                       "{show} show · {hide} hide · {off} off"),
    "test": ("Item testen", "Item testen", "Test an item"),
    "test_hint": ("Item im Spiel mit Strg+C kopieren und hier einfügen.",
                  "Item im Spiel mit Strg+C kopieren und hier einfügen.",
                  "Copy an item in game with Ctrl+C and paste it here."),
    "colors": ("Farben", "Farben", "Colours"),
    "colors_hint": ("Die Wichtigkeit bleibt FilterBlades, die Farben kommen aus dem Set. Nur Schrift, Rahmen und "
                    "Hintergrund, Töne und Lichtsäulen bleiben.",
                    "Die Wichtigkeit bleibt FilterBlades, die Farben kommen aus dem Set. Nur Text, Border und "
                    "Background, Sounds und Beams bleiben.",
                    "FilterBlade keeps the order of importance, the set gives the colours. Text, border and "
                    "background only; sounds and beams stay."),
    "source": ("Quelle", "Quelle", "Source"),
    "before": ("FilterBlade", "FilterBlade", "FilterBlade"),
    "online": ("online (FilterBlade-Sync)", "online (FilterBlade-Sync)", "online (FilterBlade sync)"),
    "local": ("lokal", "lokal", "local"),
    "written": ("Geschrieben: {name}", "Geschrieben: {name}", "Written: {name}"),
    "not_written": ("Noch nicht geschrieben", "Noch nicht geschrieben", "Not written yet"),
    "update_taken": ("FilterBlade-Update übernommen, deine {count} Regeln sind wieder drin. Im Spiel neu laden.",
                     "FilterBlade-Update übernommen, deine {count} Regeln sind wieder drin. Im Spiel reloaden.",
                     "FilterBlade update taken over, your {count} rules are back in. Reload in game."),
    "kind_hide": ("Ausblenden", "Ausblenden", "Hide"),
    "kind_show": ("Zeigen", "Zeigen", "Show"),
    "rules_count": ("{count} Regeln", "{count} Regeln", "{count} rules"),
    # The pop-up of Fabi's choice A with the ladder of B (19.12.2026).
    "look": ("So sieht es aus", "So sieht es aus", "In game"),
    "stack": ("Stapel {n}", "Stack {n}", "stack {n}"),
    "what": ("Was willst du?", "Was willst du?", "What do you want?"),
    "how": ("Wie auffällig?", "Wie auffällig?", "How prominent?"),
    "only_out": ("Nur {base} weg", "Nur {base} weg", "Just {base} out"),
    "every_tier": ("diese Basis, jede Stufe", "diese Base, jedes Tier", "this base, every tier"),
    "base_out": ("{base} weg", "{base} weg", "{base} out"),
    "base_out_hint": ("ausblenden", "ausblenden", "hide it"),
    "class_out": ("Alle {klass} weg", "Alle {klass} weg", "All {klass} out"),
    "class_hint": ("jede Basis, jede Stufe", "jede Base, jedes Tier", "every base, every tier"),
    "top_stay": ("Top-Basen bleiben ({count})", "Top-Bases bleiben ({count})", "top bases stay ({count})"),
    "defence_out": ("Alle {label}-Teile weg", "Alle {label}-Teile weg", "All {label} pieces out"),
    "except_out": ("Alle weg, außer dieser", "Alle weg, außer dieser", "All out but this one"),
    "except_hint": ("{base} bleibt", "{base} bleibt", "{base} stays"),
    "more_prominent": ("Auffälliger", "Auffälliger", "More prominent"),
    "less_prominent": ("Dezenter", "Dezenter", "Less prominent"),
    "like_step": ("wie {step}", "wie {step}", "like {step}"),
    "at_top": ("schon ganz oben", "schon ganz oben", "already at the top"),
    "from_stack": ("ab {n} Stück", "ab {n} Stück", "from {n}"),
    "all_steps": ("Details", "Details", "Details"),
    "all_steps_hint": ("alle Stufen, direkt wählen", "alle Stufen, direkt wählen", "every step, pick one"),
    # The stack tile in words that need no question (Fabi, 20.12.2026: "ab Menge wie Divine Orbs, verstehe ich nicht
    # genau, was das bedeutet").
    "stack_big": ("Große Stapel hervorheben", "Große Stacks hervorheben", "Highlight big stacks"),
    "stack_big_hint": ("ab einer Stückzahl deiner Wahl so auffällig wie {top}",
                       "ab einer Stack-Größe deiner Wahl so auffällig wie {top}",
                       "from a stack size you pick, as prominent as {top}"),
    "stack_big_now": ("jetzt: ab {n} Stück so auffällig wie {top}", "jetzt: ab {n} Stück so auffällig wie {top}",
                      "now: from {n} on, as prominent as {top}"),
    "stack_big_tip": ("Ab der Stückzahl, die du im nächsten Schritt wählst, zeigt das Spiel einen Stapel {base} wie "
                      "{top}: gleiche Farben, gleicher Ton, gleiche Lichtsäule. Kleinere Stapel bleiben, wie sie "
                      "sind. Ausgeblendet wird nichts.",
                      "Ab der Stack-Größe, die du im nächsten Schritt wählst, zeigt das Spiel einen Stack {base} wie "
                      "{top}: gleiche Farben, gleicher Sound, gleicher Beam. Kleinere Stacks bleiben, wie sie sind. "
                      "Ausgeblendet wird nichts.",
                      "From the stack size you pick next, the game shows a stack of {base} like {top}: same "
                      "colours, same sound, same beam. Smaller stacks stay as they are. Nothing is hidden."),
    "stack_like_hint": ("Farbe, Ton und Lichtsäule von {top}", "Farbe, Sound und Beam von {top}",
                        "colour, sound and beam of {top}"),
    "ladder_title": ("Wie auffällig soll es sein?", "Wie auffällig soll es sein?", "How prominent should it be?"),
    "ladder_stacked": ("Jede Stapelgröße rückt gleich weit mit, andere Splitter bleiben, wie sie sind.",
                       "Jede Stack-Größe rückt gleich weit mit, andere Splinter bleiben, wie sie sind.",
                       "Every stack size moves the same way; other splinters stay as they are."),
    "step_hide": ("weg", "weg", "hidden"),
    "step_top": ("Top", "Top", "Top"),
    "now": ("jetzt", "jetzt", "now"),
    "filterblade": ("FilterBlade", "FilterBlade", "FilterBlade"),
    "amount_title": ("Ab wie vielen Stück wie {top}?", "Ab wie vielen Stück wie {top}?", "From how many like {top}?"),
    "back": ("‹ Zurück", "‹ Zurück", "‹ Back"),
    "more": ("Mehr", "Mehr", "More"),
    "msg_hide": ("Ausgeblendet: {rule}", "Ausgeblendet: {rule}", "Hidden: {rule}"),
    "msg_show": ("Wieder sichtbar: {rule}", "Wieder sichtbar: {rule}", "Shown again: {rule}"),
    "msg_style": ("{base} jetzt wie {step}", "{base} jetzt wie {step}", "{base} now like {step}"),
    "msg_shift_up": ("{base} {n}× auffälliger", "{base} {n}× auffälliger", "{base} {n}× more prominent"),
    "msg_shift_down": ("{base} {n}× dezenter", "{base} {n}× dezenter", "{base} {n}× less prominent"),
    "msg_back": ("{base} wieder wie FilterBlade", "{base} wieder wie FilterBlade", "{base} back to FilterBlade's look"),
    "msg_stack": ("{base} ab {n} Stück wie {top}", "{base} ab {n} Stück wie {top}", "{base} from {n} like {top}"),
    "still_styled": ("Achtung: FilterBlade gibt dem Item schon vorher sein Aussehen ({where}). Dort kommt keine "
                     "eigene Regel hin.",
                     "Achtung: FilterBlade gibt dem Item schon vorher sein Aussehen ({where}). Dort kommt keine "
                     "eigene Regel hin.",
                     "Note: FilterBlade gives this item its look earlier ({where}), before your rules can act."),
    # The window: two big tabs (Fabi, 19.12.2026).
    "tab_filter": ("Was dein Filter zeigt", "Was dein Filter zeigt", "What your filter shows"),
    "tab_changes": ("Deine Änderungen ({count})", "Deine Änderungen ({count})", "Your changes ({count})"),
    "in_game": ("im Spiel aktiv", "im Spiel aktiv", "active in game"),
    "kinds_hint": ("Ändern geht im Spiel: {hotkey} über einem Item.", "Ändern geht im Spiel: {hotkey} über einem Item.",
                   "Change things in game: {hotkey} over an item."),
    "steps": ("{count} Stufen", "{count} Stufen", "{count} steps"),
    "step_one": ("1 Stufe", "1 Stufe", "1 step"),
    "change_one": ("1 Änderung", "1 Änderung", "1 change"),
    "steps_of": ("{kind}: Stufen", "{kind}: Stufen", "{kind}: steps"),
    "change_count": ("{count} Änderungen", "{count} Änderungen", "{count} changes"),
    "pro": ("Filteraufbau (für Profis)", "Filteraufbau (für Profis)", "Filter structure (for experts)"),
    "today": ("Heute", "Heute", "Today"),
    "earlier": ("Früher", "Früher", "Earlier"),
    "new_rule_open": ("Regel ohne Item bauen", "Regel ohne Item bauen", "Build a rule without an item"),
    "every_step": ("jede Stufe", "jedes Tier", "every tier"),
    "title_hide": ("{what} weg", "{what} weg", "{what} hidden"),
    "title_show": ("{what} wieder sichtbar", "{what} wieder sichtbar", "{what} shown again"),
    "title_up": ("{what} {n}× auffälliger", "{what} {n}× auffälliger", "{what} {n}× more prominent"),
    "title_down": ("{what} {n}× dezenter", "{what} {n}× dezenter", "{what} {n}× less prominent"),
    "title_stack": ("{what} ab {n} Stück wie {look}", "{what} ab {n} Stück wie {look}", "{what} from {n} like {look}"),
    "title_like": ("{what} wie {look}", "{what} wie {look}", "{what} like {look}"),
    "pieces": ("{label}-Teile", "{label}-Teile", "{label} pieces"),
}
RARITY_NAMES = {"Normal": ("Normal", "Normal", "Normal"), "Magic": ("Magisch", "Magic", "Magic"),
                "Rare": ("Selten", "Rare", "Rare")}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def _theme_palette(theme):
    """The planner's palette of a HUD theme, as the price check builds it."""
    field = getattr(theme, "field_color", theme.control)
    palette = plan_palette(SimpleNamespace(
        panel=theme.panel, desktop_panel=getattr(theme, "desktop_panel", ""), control=theme.control,
        field_color=field, edge=getattr(theme, "edge", field), active=getattr(theme, "active", theme.control),
        text=theme.text, accent=theme.accent, signal_hover=getattr(theme, "signal_hover", theme.control)))
    # The one main button in the theme's main-button colour (direction B: the website's sand), as in the HUD.
    primary = getattr(theme, "primary_color", "") or theme.accent
    if primary != theme.accent:
        tones = dict(palette.tones, primary=(primary, primary, SAND_TEXT, mix_color(primary, "#ffffff", .16)))
        palette = palette._replace(tones=tones)
    return palette


def tier_span(tiers):
    """"T3–T5" for a run of tiers, "T2, T5" otherwise."""
    tiers = sorted(tiers)
    if len(tiers) > 1 and tiers == list(range(tiers[0], tiers[-1] + 1)):
        return f"T{tiers[0]}–T{tiers[-1]}"
    return ", ".join(f"T{tier}" for tier in tiers)


def _hex(color):
    return "#%02x%02x%02x" % tuple(color[:3])


class ItemFilter:
    """The Runbook's side of the filter: its layer of rules, the source filter and the file it writes."""

    def __init__(self, app):
        self.app = app
        directory = Path(getattr(app, "directory", ".") or ".")
        self.layer_path = directory / LAYER_FILE
        self.backups = directory / BACKUP_DIR
        self.layer = Layer.load(self.layer_path)
        self.writing = RLock()  # the start's sync runs aside: one write at a time, the rules unchanged meanwhile
        self.cache = {}  # path -> (mtime, size, document)
        self.composed = None  # (source stamp and rules, the source with the rules)
        self.popup = None
        self.window = None
        self.sync_result = None

    # ---------------------------------------------------------------------------------------- data

    @property
    def language(self):
        return getattr(self.app, "language", "de") or "de"

    def folder(self):
        return game_folder(self.layer.game_folder or None)

    def sources(self):
        return filter_sources(self.folder())

    def source(self, sources=None):
        return pick_source(self.layer, self.sources() if sources is None else sources)

    def document(self, source):
        """The parsed source, read again only when the file changed."""
        if source is None:
            return None
        try:
            stat = source.path.stat()
        except OSError:
            return None
        key = str(source.path)
        cached = self.cache.get(key)
        if cached and cached[:2] == (stat.st_mtime, stat.st_size):
            return cached[2]
        document = read_filter(source.path)
        self.cache = {key: (stat.st_mtime, stat.st_size, document)}
        return document

    def effective(self, source):
        """The filter as the game reads it once the Runbook's file is reloaded: the source with the player's rules
        (colours aside). The pop-up and the item test judge with it, so an item a rule hides already says so."""
        document = self.document(source)
        rules = [rule for rule in self.layer.rules if rule.enabled]
        palette = self.layer.palette
        if document is None or (not rules and not palette):
            return document
        key = (str(source.path), self.cache.get(str(source.path), (None, None))[:2], palette,
               tuple(json.dumps(rule.dump(), sort_keys=True) for rule in rules))
        if self.composed is not None and self.composed[0] == key:
            return self.composed[1]
        # In the chosen colours, too: the pop-up shows each label as the game draws it.
        composed = parse_filter(build_filter(document, Layer(rules=rules, palette=palette)), source.path)
        self.composed = (key, composed)
        return composed

    def catch_up(self):
        """FilterBlade exported or synced while the Runbook ran: the rules go over the new export first."""
        try:
            source = self.source()
            if self.layer.written and needs_update(self.layer, source):
                self.write(source)
        except Exception:  # noqa: BLE001 - the pop-up still opens on the old file
            logging.warning("Itemfilter: Abgleich mit FilterBlade fehlgeschlagen.", exc_info=True)

    def write(self, source=None):
        """Lay the rules over the source and write the Runbook's filter; returns its path."""
        with self.writing:
            source = source or self.source()
            if source is None:
                raise FileNotFoundError(text("no_filter", self.language))
            path, _ = apply_layer(self.layer, source, self.folder(), self.backups, self.document(source))
            self.layer.save(self.layer_path)
            return path

    def add_rule(self, rule):
        with self.writing:
            self.layer.add(rule)
            try:
                return self.write()
            except Exception:
                self.layer.rules.remove(rule)
                raise

    def remove_rule(self, rule):
        with self.writing:
            if rule in self.layer.rules:
                self.layer.rules.remove(rule)
            return self.write()

    def set_rules(self, rules):
        """The layer with these rules, written at once; new rules get their ids. Back to the old list on failure."""
        with self.writing:
            old = list(self.layer.rules)
            self.layer.rules = [rule for rule in rules if rule.id]
            for rule in rules:
                if not rule.id:
                    self.layer.add(rule)
            try:
                return self.write()
            except Exception:
                self.layer.rules = old
                raise

    def in_game(self):
        """(name of the Runbook's filter, whether the game uses it)."""
        written = Path(self.layer.written) if self.layer.written else None
        if written is None:
            return "", False
        return written.stem, active_filter(self.folder()) in (written.stem, written.name)

    def area_level(self):
        """The level the filter's AreaLevel conditions see: the area the player is in, from the client log. Towns
        and hideouts have a low level of their own and say nothing about drops; there a campaign character counts
        its own level, anyone else the endgame's 80."""
        fallback = self.layer.area_level or 80
        try:
            import server
            from poe2_r18_features import hub_kind

            status = server.get_location_status()
            level, zone = status.get("area_level"), status.get("zone") or ""
            if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 100 and not hub_kind(zone):
                return level
            if getattr(self.app, "in_endgame", None) is False:
                character = status.get("character_level") or status.get("manual_level")
                if isinstance(character, int) and not isinstance(character, bool) and 1 <= character < 65:
                    return character
        except Exception:  # noqa: BLE001 - without the log the endgame's level stands
            logging.debug("Itemfilter: Gebietsstufe nicht gelesen.", exc_info=True)
        return fallback

    def hotkey_text(self):
        from poe2_hotkeys import display_hotkey

        key = getattr(self.app, "keys", {}).get(ITEM_FILTER_ACTION, "") or "Alt+F"
        return display_hotkey(key, self.language == "en")

    # ---------------------------------------------------------------------------------------- entry points

    def press(self, item_text=None):
        """The hotkey: an item copied in game opens the pop-up, nothing (or no item) the window."""
        item = read_item(item_text) if item_text else None
        self.catch_up()
        if item is None or not (item.base or item.item_class):
            self.open_window()
            return
        if self.popup is not None and self.popup.window.winfo_exists():
            self.popup.window.destroy()
        self.popup = FilterPopup(self, item)

    def open_window(self):
        if self.window is not None and self.window.window.winfo_exists():
            self.window.refresh()
            self.window.window.deiconify()
            self.window.window.lift()
            self.window.window.focus_force()
            return
        self.window = FilterWindow(self)

    def sync_in_background(self):
        """At start: FilterBlade exported or synced anew since the Runbook wrote its filter, so the rules go over the
        new export again. The file work runs aside; the HUD hears of it once it is done."""
        if not self.layer.rules or not self.layer.written:
            return

        def work():
            try:
                source = self.source()
                if needs_update(self.layer, source):
                    self.write(source)
                    self.sync_result = ("updated", len([rule for rule in self.layer.rules if rule.enabled]))
            except Exception as error:  # noqa: BLE001 - a broken filter must not stop the Runbook
                logging.warning("Itemfilter: Abgleich mit FilterBlade fehlgeschlagen.", exc_info=True)
                self.sync_result = ("error", str(error))

        Thread(target=work, name="item-filter-sync", daemon=True).start()
        self._await_sync(time.monotonic() + 30)

    def warm(self):
        """Ready the first press: read the filter aside and make the pop-up's button looks while the HUD idles.
        Without it the first pop-up took about 0.3 s, every later one 25-50 ms."""
        if not getattr(self.app, "keys", {}).get(ITEM_FILTER_ACTION, "Alt+F"):
            return  # no hotkey, no pop-up

        def work():
            try:
                self.effective(self.source())
            except Exception:  # noqa: BLE001 - the press reads it again and says what is wrong
                logging.debug("Itemfilter: Vorlesen fehlgeschlagen.", exc_info=True)

        Thread(target=work, name="item-filter-warm", daemon=True).start()
        root = getattr(self.app, "root", None)
        if root is not None:
            root.after(1500, self._warm_looks)

    def _warm_looks(self, step=0):
        """One button look per pass of the event loop (about 30 ms each), so the HUD does not stall."""
        guide = getattr(self.app, "current", None)
        if guide is None or getattr(self.app, "closed", False) or self.popup is not None:
            return
        try:
            window = guide.window
            family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
            colors = _theme_palette(guide.theme)
            looks = PlanLooks.of(window, colors, family, max(1.0, guide.layout.px(100) / 100))
            # The pills the pop-up draws: tiers on the card, options and buttons on the ground.
            wanted = (("plain", 10, colors.card), ("selected", 10, colors.card), ("plain", 10, colors.shell),
                      ("selected", 10, colors.shell), ("primary", 11, colors.shell))
            if step >= len(wanted):
                return
            tone, size, ground = wanted[step]
            looks.button(tone, ground, size=size)
            window.after(60, lambda: self._warm_looks(step + 1))
        except (tk.TclError, AttributeError, TypeError):
            logging.debug("Itemfilter: Aussehen nicht vorbereitet.", exc_info=True)

    def _await_sync(self, deadline):
        root = getattr(self.app, "root", None)
        if root is None:
            return
        if self.sync_result is None:
            if time.monotonic() < deadline:
                root.after(400, lambda: self._await_sync(deadline))
            return
        kind, value = self.sync_result
        self.sync_result = None
        if kind == "updated":
            message = text("update_taken", self.language, count=value)
            current = getattr(self.app, "current", None)
            if current is not None and hasattr(current, "flash"):
                current.flash(message)


def controller(app):
    """The app's one ItemFilter, made on first use."""
    found = getattr(app, "item_filter", None)
    if found is None:
        found = ItemFilter(app)
        app.item_filter = found
    return found


# -------------------------------------------------------------------------------------------- shared widgets


class _Looks:
    """Fonts, palette and small widget helpers shared by the pop-up and the window."""

    def setup_looks(self, window, theme, family, scale):
        self.colors = _theme_palette(theme)
        self.looks = PlanLooks.of(window, self.colors, family, scale)
        self.px = self.looks.px
        self.family = family
        self.sand = brand_sand(theme)

    def brand(self, parent, name, *, points=BRAND_POINTS, icon=BRAND_ICON_SIZE, **pack):
        """The brand line (poe2_overlay_controls.BrandTitle): icon, "Buildschmiede Runbook", sand dot, `name`."""
        widget = BrandTitle(parent, name, px=self.px, family=self.family, text=self.colors.text, sand=self.sand,
                            points=points, icon=icon)
        if pack:
            widget.pack(**pack)
        return widget

    def font(self, points, weight="normal"):
        return (self.family, points, weight)

    def t(self, key, **values):
        return text(key, self.language, **values)

    def label(self, parent, value, *, color=None, points=11, weight="normal", wrap=None, **pack):
        widget = tk.Label(parent, text=value, bg=parent.cget("bg"), fg=color or self.colors.text, bd=0,
                          font=self.font(points, weight), anchor="w", justify="left",
                          wraplength=self.px(wrap) if wrap else 0)
        if pack:
            widget.pack(**pack)
        return widget

    def card(self, parent, *, fill=None, padx=14, pady=10):
        fill = fill or self.colors.card
        return RoundCard(parent, self.looks, fill=fill, edge=fill, ground=parent.cget("bg"), padx=padx, pady=pady)

    def pill(self, parent, value, command, *, tone="plain", size=10, padx=10, pady=4):
        return Pill(parent, value, command, looks=self.looks, tone=tone, size=size, padx=padx, pady=pady,
                    ground=parent.cget("bg"))

    def flow(self, parent, entries, chosen, pick, *, width, size=9, into=None):
        """Pills that wrap into as many rows as the width (logical pixels) needs. into collects (key, pill)."""
        wrap = tk.Frame(parent, bg=parent.cget("bg"))
        pills = [self.pill(wrap, caption, lambda key=key: pick(key), tone="selected" if key in chosen else "plain",
                           size=size, padx=6, pady=1) for key, caption in entries]
        if into is not None:
            into += [(key, pill) for (key, _), pill in zip(entries, pills)]
        wrap.update_idletasks()
        limit, gap = self.px(width), self.px(4)
        row, used = None, 0
        for pill in pills:
            need = pill.winfo_reqwidth() + gap
            if row is None or used + need > limit:
                row = tk.Frame(wrap, bg=wrap.cget("bg"))
                row.pack(fill="x")
                used = 0
            pill.pack(in_=row, side="left", padx=(0, gap), pady=self.px(2))
            pill.lift(row)
            used += need
        return wrap

    def chip_row(self, parent, entries, chosen, pick, *, size=10, into=None):
        """Pills of which one or several are chosen (blue). into collects (key, pill)."""
        row = tk.Frame(parent, bg=parent.cget("bg"))
        for key, caption in entries:
            pill = self.pill(row, caption, lambda key=key: pick(key), tone="selected" if key in chosen else "plain",
                             size=size, padx=8, pady=2)
            pill.pack(side="left", padx=(0, self.px(5)), pady=self.px(2))
            if into is not None:
                into.append((key, pill))
        return row


# -------------------------------------------------------------------------------------------- the pop-up


def item_art(name):
    """The Runbook's picture of a base, unique or currency by its English name; "" without one."""
    try:
        from poe2_build_art import item_art_ref

        ref = item_art_ref(name, name)
    except Exception:  # noqa: BLE001 - a missing picture pack leaves the disc empty
        ref = ""
    if not ref:
        try:
            from poe2_market import market_unit_art

            ref = market_unit_art(name) or ""
        except Exception:  # noqa: BLE001
            ref = ""
    return ref


def look_of(blocks):
    """The look the game draws from the blocks an item met, in their order: Continue blocks first, the deciding one
    last; a later block sets what an earlier one set again."""
    look = {}
    for block in blocks:
        if block is None:
            continue
        for action in block.actions:
            if action.keyword != "Continue":
                look[action.keyword] = action.values
    return look


def verdict_look(verdict):
    if verdict is None or verdict.block is None:
        return {}
    return look_of([*verdict.decorators, verdict.block])


def without_rules(document):
    """The filter without the player's rules: what FilterBlade alone does, in the chosen colours."""
    if document is None:
        return None
    return replace(document, blocks=[block for block in document.blocks if not block.runbook])


def short_name(name, limit=15):
    """A base name that fits a small label: "Simulacrum Splinter" -> "Splinter"."""
    return name if len(name) <= limit else name.split()[-1]


BEAMS = {"Red": "#e0403a", "Purple": "#a64dff", "Blue": "#4a7dff", "Pink": "#ff5fd2", "Orange": "#ff9a2e",
         "Yellow": "#f2d04a", "White": "#f0f0f0", "Green": "#4ad46a", "Cyan": "#4ae0e0", "Brown": "#9a6a3a",
         "Grey": "#9a9a9a"}
SHAPES = {"Star": "★", "Kite": "◆", "Pentagon": "⬟", "Circle": "●", "Diamond": "◆", "Hexagon": "⬢", "Square": "■",
          "Triangle": "▲", "Cross": "✚", "Moon": "☾", "Raindrop": "●", "UpsideDownHouse": "⬟"}
GAME_SCENE = "#151515"  # the dark ground in game behind the labels
GONE = "#6d7178"
TIP_DELAY = 400  # ms over the i before its tooltip shows, as over a term in the HUD (poe2_term_tooltip.DELAY_MS)
TIP_WIDTH = 340  # logical pixels a tooltip line wraps at, as in the HUD (poe2_term_tooltip.MAX_WIDTH)
PREVIEW_SCALE = .2  # points per filter font size of the preview beside "more" and "less prominent"


def _label_points(look, scale):
    """The points a label of the game shows its name in, from the filter's font size (32 without one)."""
    values = look.get("SetFontSize", ("32",))
    size = int(values[0]) if values and values[0].isdigit() else 32
    return max(7, round(size * scale))


def _has_icon(look):
    icon = look.get("MinimapIcon")
    return bool(icon and len(icon) >= 3 and icon[0] != "-1")


class FilterPopup(_Looks):
    """Beside the mouse over the game (Fabi's choice A, 19.12.2026): the item as the game shows it, big tiles that act
    at once, "more" and "less prominent", and the ladder of every step behind "Details"."""

    def __init__(self, owner, item):
        self.owner, self.app, self.item = owner, owner.app, item
        self.language = owner.language
        guide = self.app.current
        self.guide = guide
        self.window = window = tk.Toplevel(guide.window)
        window.withdraw()
        window.overrideredirect(True)
        family = tkfont.Font(root=window, font=guide.ui_font(10)).actual("family")
        self.setup_looks(window, guide.theme, family, max(1.0, guide.layout.px(100) / 100))
        window.configure(bg=self.colors.shell)
        self.body = None
        self.drag = None  # (pointer x, pointer y, window x, window y) while the head is dragged
        self.tip = self.tip_job = None  # the i's tooltip and its timer
        self.previews = {}  # +1/-1: the look "more" / "less prominent" lead to, None for hidden
        self.notice = Notice(window, self.looks)
        self.sources = owner.sources()
        self.source = owner.source(self.sources)
        self.area_level = owner.area_level()
        self.tier = item.unid_tier
        self.view = "main"  # "main", "ladder" (Details) or "amount" (from a stack like Divine)
        self.history = []  # (rules before, message, hide tile) of each change, for undo
        self.message = ""
        self.made = None  # the hide tile the player pressed here
        self.offered = []  # the tiles as they were when it was pressed
        self.blocked_by = None
        self.blocked_maybe = False
        self.options = False  # "Mehr" open
        self.rarities = {item.rarity} if item.rarity in GEAR_RARITIES else set()
        self.endgame = self.area_level >= 65  # a rule made in the campaign counts there, too
        self.keep_top = True
        self._read()
        self._evaluate()
        self.draw()
        self.place()

    # ---------------------------------------------------------------------------------------- state

    def _read(self):
        try:
            self.document = self.owner.effective(self.source)
        except OSError:
            logging.warning("Itemfilter: Filter nicht lesbar.", exc_info=True)
            self.document = None
        self.filterblade = without_rules(self.document)

    def _judged_item(self):
        tier = self.tier or (self.shown_tiers[0] if getattr(self, "shown_tiers", None) else None)
        return replace(self.item, unid_tier=tier) if tier else self.item

    def _evaluate(self):
        document = self.document
        self.tiers = tier_outcomes(document, self.item, self.area_level) if document else {}
        self.shown_tiers = None
        if document is None:
            self.verdict = None
        elif self.tier is None and self.tiers:
            # The copy does not say the tier, and the player sees the item: it lies at a tier the filter shows. The
            # rule of the lowest such tier explains it; none at all means the filter hides it at every tier.
            self.shown_tiers = [tier for tier, verdict in self.tiers.items() if verdict.shown is not False]
            self.verdict = self.tiers[self.shown_tiers[0]] if self.shown_tiers else self.tiers[max(self.tiers)]
        else:
            self.verdict = evaluate(document, self._judged_item(), self.area_level)
        shown = self.verdict is None or self.verdict.shown is not False
        self.choices = choices_for(self.item, document, self.language, shown=shown) if document else []
        block = self.verdict.block if self.verdict else None
        self.own = next((rule for rule in self.owner.layer.rules if block is not None and block.runbook
                         and rule.id == block.tier), None)
        if self.own is not None and self.own.kind != "style":
            self.choices.insert(0, Choice("remove", self.t("remove_rule"), describe_rule(self.own, self.language),
                                          self.own))
        if self.made is not None and self.offered:
            # A tile stays where it was while it is chosen: pressing it again takes it back.
            self.choices = list(self.offered)
        self._ladder(block)

    def _ladder(self, block):
        # The ladder: FilterBlade's own decision names the kind, the player's rule the step it shows now.
        self.base_verdict = evaluate(self.filterblade, self._judged_item(), self.area_level) \
            if self.filterblade is not None else None
        base_block = self.base_verdict.block if self.base_verdict else None
        family_style = "" if base_block is not None and base_block.kind != "Hide" else self._show_style()
        self.steps = look_ladder(self.filterblade, base_block, family_style)
        self.base_step = step_of(self.steps, base_block)
        now = step_of(self.steps, block)
        self.step = now if now is not None else (self.base_step or 0)
        self.stacked = bool(base_block is not None and self.item.stack_size and any(
            step.stack for step in self.steps))
        self.stacks = stack_steps(self.filterblade, base_block) if self._stackable() else ()

    def _stackable(self):
        return self.item.rarity not in GEAR_RARITIES + ("Unique",) and bool(self.item.base) and bool(
            re.search(r"Stack Size|Stapelgröße", self.item.raw or ""))

    def _show_style(self):
        """The style FilterBlade gives such an item where it shows it: the look a hidden one comes back in."""
        if self.document is None:
            return ""
        for tier in (5, 4, 3):
            verdict = self.tiers.get(tier)
            if verdict and verdict.shown and verdict.block is not None and verdict.block.style \
                    and not verdict.block.runbook:
                return verdict.block.style
        return "gear_highlightedsize" if self.item.rarity in GEAR_RARITIES else ""

    def _bases(self):
        return (self.item.base, *self.item.alternatives) if self.item.resolved else ()

    def _scope(self):
        """The items a change of look is about: this base (in this rarity, at this tier when the copy names one)."""
        bases = self._bases()
        if not bases:
            return None
        rarities = (self.item.rarity,) if self.item.rarity in GEAR_RARITIES + ("Unique",) else ()
        tier = self.tier if not self.item.identified and self.item.rarity in ("Magic", "Rare") else None
        classes = (self.item.item_class,) if self.item.item_class in known_classes() else ()
        return Rule("", kind="style", classes=classes, bases=bases, rarities=rarities, endgame=False,
                    min_tier=tier, max_tier=tier)

    def rule(self, key):
        """The hide (or show) rule a tile would write, with the options of "Mehr"."""
        choice = next((choice for choice in self.choices if choice.key == key), None)
        if choice is None:
            return None
        if key == "remove":
            return choice.rule
        rule = replace(choice.rule)
        if rule.rarities and self.rarities:
            rule.rarities = tuple(rarity for rarity in GEAR_RARITIES if rarity in self.rarities) or rule.rarities
        if rule.kind == "show":
            rule.style = self._show_style()
        rule.endgame = self.endgame
        if key not in ("class", "except") or not self.keep_top:
            rule.keep_bases = ()
        elif self.item.base in rule.keep_bases:
            # The player pressed on one of the top bases: that one goes, the other top bases stay.
            own = self._bases()
            rule.drop_bases = own
            rule.keep_bases = tuple(base for base in rule.keep_bases if base not in own)
        return rule

    def _kept(self, rule):
        """The top bases a class rule keeps: the pressed item goes even if it is one of them."""
        own = self._bases()
        return [base for base in rule.keep_bases if base not in own]

    # ---------------------------------------------------------------------------------------- words

    def base_name(self):
        info = base_info(self.item.base)
        return info[0] if info and self.language == "de" else self.item.base

    def class_name(self):
        klass = self.item.item_class
        return german_class(klass) if self.language == "de" else klass

    def _item_line(self):
        item = self.item
        rarity = display_label(RARITY_NAMES[item.rarity], self.language) if item.rarity in RARITY_NAMES else ""
        tier = self.tier or (self.shown_tiers[0] if self.shown_tiers and len(self.shown_tiers) == 1 else None)
        stack = self.t("stack", n=item.stack_size) if self._stackable() else ""
        defence = defence_label(item.defence, self.language) if item.item_class in ARMOUR_CLASSES else ""
        parts = (self.class_name(), rarity, f"T{tier}" if tier else "", stack, defence)
        return " · ".join(part for part in parts if part)

    def step_words(self, index):
        """What a step is called: "T3 (ab 4 Stück)", "Divine Orb", "weg"."""
        step = self.steps[index]
        if step.key == "hide":
            return self.t("step_hide")
        if step.key.startswith("like:"):
            name = step.key[5:]
            info = base_info(name)
            return info[0] if info and self.language == "de" else name
        if step.stack:
            return f"{step.label} ({self.t('from_stack', n=step.stack)})"
        return step.label

    def tile_words(self, choice):
        rule = choice.rule
        base, klass = self.base_name(), self.class_name()
        gear = self.item.rarity in GEAR_RARITIES
        if choice.key == "base":
            if gear:
                return self.t("only_out", base=base), self.t("every_tier")
            return self.t("base_out", base=base), self.t("base_out_hint")
        if choice.key == "class":
            hint = self.t("class_hint")
            kept = self._kept(rule)
            if kept and self.keep_top:
                hint += " · " + self.t("top_stay", count=len(kept))
            return self.t("class_out", klass=klass), hint
        if choice.key == "defence":
            return self.t("defence_out", label=defence_label(self.item.defence, self.language)), choice.detail
        if choice.key == "except":
            return self.t("except_out"), self.t("except_hint", base=base)
        return choice.title, choice.detail

    # ---------------------------------------------------------------------------------------- drawing

    def draw(self):
        """Build the content in a new frame and swap it in at once. Its widgets are made before they show, which
        is several times faster than in the visible pop-up, and no half-drawn state flickers."""
        px = self.px
        self.hide_tip()  # its i goes with the old content
        self.previews = {}
        body = tk.Frame(self.window, bg=self.colors.shell)
        content = tk.Frame(body, bg=self.colors.shell)
        content.pack(fill="both", expand=True, padx=px(16), pady=(px(12), px(14)))
        if self.document is None:
            self._draw_missing(content)
        else:
            self._draw_head(content)
            if self.view == "ladder":
                self._draw_ladder(content)
            elif self.view == "amount":
                self._draw_amount(content)
            else:
                self._draw_main(content)
            self._draw_toast(content)
            self._draw_buttons(content)
        old, self.body = self.body, body
        if old is not None:
            old.destroy()
        body.pack(fill="both", expand=True)
        if self.notice.text():
            self.notice.card.tk.call("raise", self.notice.card._w)

    def disc(self, parent, ref, size, *, glyph=None, sign=None, color=None, **pack):
        """A round picture of Design C: the item's art, a glyph, or a sign (▲ ▼) in the dark disc."""
        px, bg = self.px, parent.cget("bg")
        if sign:
            canvas = tk.Canvas(parent, width=px(size), height=px(size), bg=bg, highlightthickness=0, bd=0)
            canvas.create_oval(1, 1, px(size) - 1, px(size) - 1, fill=DISC, width=0)
            canvas.create_text(px(size) / 2, px(size) / 2, text=sign, fill=color or self.colors.text,
                               font=self.font(max(8, round(size * .32)), "bold"))
            widget = canvas
        else:
            image = disc_icon(self.window, px(size), art=ref or None, glyph=None if ref else glyph,
                              color=color or self.colors.text)
            widget = tk.Label(parent, image=image, bg=bg, bd=0)
            widget.image = image
        if pack:
            widget.pack(**pack)
        return widget

    def game_label(self, parent, look, text, *, small=False, gone=False, marks=None, scale=None):
        """The label as the game draws it: colours, frame and size from the filter, with its sound, beam and
        minimap icon beside it. A small label leaves them out; marks=True gives it beam and minimap icon (the
        preview beside "more" and "less prominent"). scale: points per filter font size."""
        px = self.px
        box = tk.Frame(parent, bg=GAME_SCENE)
        inner = tk.Frame(box, bg=GAME_SCENE)
        inner.pack(padx=px(6 if small else 8), pady=px(4 if small else 6))
        if gone:
            tk.Label(inner, text=text, bg=GAME_SCENE, fg=GONE, font=self.font(9 if small else 10, "overstrike"),
                     bd=0, padx=px(4), pady=px(1)).pack(side="left")
            return box
        points = _label_points(look, scale or (.22 if small else .3))
        fg = _over(parse_color(look.get("SetTextColor", ())) or (200, 200, 200, 255))
        bg = _over(parse_color(look.get("SetBackgroundColor", ())) or (0, 0, 0, 240))
        edge = _over(parse_color(look.get("SetBorderColor", ()))) if look.get("SetBorderColor") else bg
        tk.Label(inner, text=text, bg=bg, fg=fg, font=self.font(points, "bold"), bd=0, padx=px(6), pady=px(1),
                 highlightthickness=max(1, px(1.5)), highlightbackground=edge,
                 highlightcolor=edge).pack(side="left")
        if not (marks if marks is not None else not small):
            return box
        signs = []
        effect = look.get("PlayEffect")
        if effect:
            signs.append(("┃", BEAMS.get(effect[0], "#cccccc")))
        icon = look.get("MinimapIcon")
        if _has_icon(look):
            signs.append((SHAPES.get(icon[2], "●"), BEAMS.get(icon[1], "#cccccc")))
        sound = look.get("PlayAlertSound") or look.get("PlayAlertSoundPositional")
        if sound and not small:
            signs.append((f"♪{sound[0]}", self.colors.muted))
        if signs:
            side = tk.Frame(inner, bg=GAME_SCENE)
            side.pack(side="left", padx=(px(4 if small else 6), 0))
            for sign, color in signs:
                tk.Label(side, text=sign, bg=GAME_SCENE, fg=color, font=self.font(9, "bold"), bd=0).pack(
                    side="left", padx=(0, px(2 if small else 3)))
        return box

    def _draw_head(self, parent):
        px = self.px
        head = tk.Frame(parent, bg=self.colors.shell)
        head.pack(fill="x")
        # The brand on top, the cross beside it (Fabi, 20.12.2026: the stream names the tool).
        top = tk.Frame(head, bg=self.colors.shell)
        top.pack(fill="x", pady=(0, px(10)))
        close = self.label(top, "✕", color=self.colors.muted, points=12, side="right")
        close.configure(cursor="hand2")
        close.bind("<Button-1>", lambda _event: self.close())
        self.brand(top, self.t("title"), points=12, icon=32, side="left")
        row = tk.Frame(head, bg=self.colors.shell)
        row.pack(fill="x")
        self.disc(row, item_art(self.item.base) if self.item.resolved else "", 52, glyph="inventory", side="left",
                  padx=(0, px(12)))
        right = tk.Frame(row, bg=self.colors.shell)
        right.pack(side="right", padx=(px(8), px(10)))
        words = tk.Frame(row, bg=self.colors.shell)
        words.pack(side="left", fill="x", expand=True)
        title = self.item.name or self.base_name()
        self.label(words, title, points=14, weight="bold", fill="x")
        if self.item.name:
            self.label(words, self.base_name(), points=10, fill="x")
        self.label(words, self._item_line(), color=self.colors.muted, points=10, fill="x")
        verdict = self.verdict
        shown = verdict is None or verdict.shown is not False
        self.label(right, self.t("look"), color=self.colors.muted, points=8, anchor="e", fill="x")
        text = (f"{self.item.stack_size}x " if self._stackable() and self.item.stack_size > 1 else "") + \
            short_name(self.base_name(), 22)
        self.game_label(right, verdict_look(verdict), text, gone=not shown).pack(anchor="e")
        # The head moves the pop-up (Fabi, 20.12.2026: "Das Pop-up kann man auch nicht verschieben"), and so does the
        # margin around the content; the cross still closes.
        self.drag_by(*(widget for widget in _family(head) if widget is not close))
        self.drag_by(parent, cursor="")
        what, where = explain(verdict.block if verdict else None, self.language)
        line = tk.Frame(parent, bg=self.colors.shell)
        line.pack(fill="x", pady=(px(6), 0))
        self.label(line, what + (f" · {where}" if where else ""), color=self.colors.muted, points=9, fill="x",
                   wrap=POPUP_WIDTH - 40)
        if not shown and self._always_shown(verdict):
            self.label(parent, self.t("always_show"), color=SAND, points=9, fill="x", pady=(px(2), 0),
                       wrap=POPUP_WIDTH - 40)
        if self.tiers and self.view == "main":
            row = tk.Frame(parent, bg=self.colors.shell)
            row.pack(fill="x", pady=(px(6), 0))
            self.label(row, self.t("tier"), color=self.colors.muted, points=9, side="left", padx=(0, px(6)))
            for tier, outcome in self.tiers.items():
                mark = "✓" if outcome.shown else "–"
                tone = "selected" if tier == self.tier else "plain"
                self.pill(row, f"T{tier} {mark}", lambda tier=tier: self.pick_tier(tier), tone=tone, size=9, padx=6,
                          pady=1).pack(side="left", padx=(0, px(4)))
            if self.tier is None:
                self.label(parent, self.t("tier_hint"), color=self.colors.muted, points=9, fill="x",
                           pady=(px(2), 0), wrap=POPUP_WIDTH - 40)

    @staticmethod
    def _always_shown(verdict):
        """FilterBlade shows items the game marks "always shown" (AlwaysShow) before its hide layers. The copy does
        not say whether the game marks this one, so the pop-up cannot know: it says so."""
        return verdict is not None and any(
            block.kind == "Show" and not block.runbook and any(c.keyword == "AlwaysShow" for c in block.conditions)
            for block in verdict.maybe)

    def tile(self, parent, ref, title, detail, action, *, glyph=None, sign=None, color=None, chosen=False,
             enabled=True, info=None, width=None):
        """A big tile that acts at once. info: (title, text) of an i in its corner; the i does not press the tile.
        width: logical pixels its words wrap at, by default those of a tile in two columns."""
        px = self.px
        fill = self.colors.tones["selected"][0] if chosen else self.colors.card
        card = self.card(parent, fill=fill, padx=12, pady=9)
        body = card.body
        icon = self.disc(body, ref, 38, glyph=glyph, sign=sign, color=color if enabled else self.colors.muted,
                         side="left", padx=(0, px(10)))
        if info is not None:
            self.info_dot(body, *info).pack(side="right", anchor="n", padx=(px(4), 0))
        words = tk.Frame(body, bg=fill)
        words.pack(side="left", fill="x", expand=True)
        width = (width or (POPUP_WIDTH - 40) // 2 - 80) - (22 if info is not None else 0)
        self.label(words, title, points=11, weight="bold", fill="x", wrap=width,
                   color=None if enabled else self.colors.muted)
        if detail:
            self.label(words, detail, color=self.colors.muted, points=9, fill="x", wrap=width)
        if enabled:
            for widget in (card, body, icon, words, *words.winfo_children()):
                widget.bind("<Button-1>", lambda _event: action(), add="+")
                widget.configure(cursor="hand2")
        return card

    def grid(self, parent, makers):
        px = self.px
        frame = tk.Frame(parent, bg=parent.cget("bg"))
        frame.pack(fill="x")
        frame.columnconfigure((0, 1), weight=1, uniform="tiles")
        for index, make in enumerate(makers):
            card = make(frame)
            card.grid(row=index // 2, column=index % 2, sticky="nsew",
                      padx=(0, px(4)) if index % 2 == 0 else (px(4), 0), pady=(0, px(8)))
        return frame

    def section(self, parent, words):
        self.label(parent, words, points=12, weight="bold", fill="x", pady=(self.px(10), self.px(6)))

    def _draw_main(self, parent):
        if self.choices:
            self.section(parent, self.t("what"))
            makers = []
            for choice in self.choices:
                title, detail = self.tile_words(choice)
                ref, glyph = self._choice_art(choice)
                makers.append(lambda frame, choice=choice, title=title, detail=detail, ref=ref, glyph=glyph:
                              self.tile(frame, ref, title, detail, lambda: self.pick(choice.key), glyph=glyph,
                                        chosen=self.made == choice.key))
            if self.stacks and self._scope() is not None:
                title, detail, info = self.stack_words()
                makers.append(lambda frame: self.tile(
                    frame, item_art(TOP_LIKE), title, detail, lambda: self.show_view("amount"),
                    chosen=self._like_rule() is not None, info=info))
            self.grid(parent, makers)
        if self._scope() is None or len(self.steps) < 2:
            return
        self.section(parent, self.t("how"))
        row = tk.Frame(parent, bg=self.colors.shell)
        row.pack(fill="x")
        row.columnconfigure((0, 1, 2), weight=1, uniform="how")
        cards = (
            self.step_tile(row, 1),
            self.step_tile(row, -1),
            # In three columns its line wraps instead of running out of the tile ("alle Stufen, direkt" cut off).
            self.tile(row, None, self.t("all_steps"), self.t("all_steps_hint"), lambda: self.show_view("ladder"),
                      sign="⋯", width=(POPUP_WIDTH - 40) // 3 - 75),
        )
        for column, card in enumerate(cards):
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else self.px(4),
                                                                 0 if column == 2 else self.px(4)))

    def _choice_art(self, choice):
        if choice.key in ("base", "except", "show_base"):
            return item_art(self.item.base), "inventory"
        if choice.key in ("class", "show_class"):
            others = [base for base in top_bases(self.filterblade, self.item.item_class) if base != self.item.base] \
                if self.filterblade is not None else []
            return item_art(others[0] if others else self.item.base), "inventory"
        if choice.key == "remove":
            return None, "back"
        return None, "eye_off"

    def _neighbour(self, delta):
        """The step "more" (+1) or "less prominent" (-1) leads to, None at the end of the ladder."""
        target = self.step + delta
        if 0 <= target < len(self.steps):
            return target
        return None

    def step_tile(self, parent, delta):
        """"More" (+1) or "less prominent" (-1) with the label as the game draws it on the step it leads to: colours,
        frame, size, beam and minimap icon (Fabi, 20.12.2026: "da sollte aber direkt das entsprechende Icon daneben
        sein, wie es dann aussehen würde"). The bottom of the ladder shows the label struck out."""
        px, colors = self.px, self.colors
        target = self._neighbour(delta)
        up, enabled = delta > 0, target is not None
        fill = colors.card
        card = self.card(parent, fill=fill, padx=10, pady=9)
        body = card.body
        head = tk.Frame(body, bg=fill)
        head.pack(fill="x")
        self.disc(head, None, 26, sign="▲" if up else "▼", color=(SAND if up else None) if enabled else colors.muted,
                  side="left", padx=(0, px(8)))
        self.label(head, self.t("more_prominent" if up else "less_prominent"), points=11, weight="bold",
                   color=None if enabled else colors.muted, side="left")
        if not enabled:
            if up:
                self.label(body, self.t("at_top"), color=colors.muted, points=9, fill="x", pady=(px(4), 0))
            return card
        step = self.steps[target]
        self.label(body, self.t("like_step", step=self.step_words(target)), color=colors.muted, points=9, fill="x",
                   pady=(px(3), 0), wrap=(POPUP_WIDTH - 40) // 3 - 30)
        look = look_of([step.block]) if step.block is not None else None
        self.previews[delta] = look
        self.game_label(body, look or {}, self.preview_name(look), small=True, gone=look is None, marks=True,
                        scale=PREVIEW_SCALE).pack(anchor="w", pady=(px(5), 0))
        for widget in _family(card):
            widget.bind("<Button-1>", lambda _event: self.move(delta), add="+")
            widget.configure(cursor="hand2")
        return card

    def preview_name(self, look):
        """The base's name on a preview: whole where it fits the tile, else its last word ("Erhabene Sphäre" may
        become "Sphäre"). look None: the struck-out label of a hidden item."""
        name = short_name(self.base_name(), 22)
        if look is None:
            font, marks = tkfont.Font(root=self.window, family=self.family, size=9, overstrike=True), 0
        else:
            font = tkfont.Font(root=self.window, family=self.family, size=_label_points(look, PREVIEW_SCALE),
                               weight="bold")
            marks = bool(look.get("PlayEffect")) + _has_icon(look)
        # A tile of three in a row, less its padding, the label's frame and the beam and minimap icon beside it.
        room = self.px((POPUP_WIDTH - 48) // 3 - 20 - 31 - 12 * marks)
        return name if font.measure(name) <= room else name.split()[-1]

    def stack_words(self):
        """Title, line and i of the tile for "from N like Divine", in words that need no question (Fabi, 20.12.2026:
        "was der genau macht, ab Menge wie Divine Orbs, verstehe ich nicht genau"). The line names the amount once
        one is chosen."""
        top, current = self.top_name(), self._like_rule()
        title = self.t("stack_big")
        detail = (self.t("stack_big_now", n=current.min_stack, top=top) if current is not None
                  else self.t("stack_big_hint", top=top))
        return title, detail, (title, self.t("stack_big_tip", base=self.base_name(), top=top))

    # ---------------------------------------------------------------------------------------- the i and its tooltip

    def info_dot(self, parent, title, body):
        """A small i: over it, or pressed, a tooltip explains in the look of the HUD's tooltips."""
        px, colors = self.px, self.colors
        size = px(18)
        dot = tk.Canvas(parent, width=size, height=size, bg=parent.cget("bg"), highlightthickness=0, bd=0,
                        cursor="question_arrow")
        ring = dot.create_oval(1, 1, size - 2, size - 2, outline=colors.muted, width=max(1, px(1.2)))
        mark = dot.create_text(size / 2, size / 2, text="i", fill=colors.muted, font=self.font(9, "bold"))

        def light(on):
            color = colors.text if on else colors.muted
            dot.itemconfigure(ring, outline=color)
            dot.itemconfigure(mark, fill=color)

        def enter(_event):
            light(True)
            self.hide_tip()
            self.tip_job = self.window.after(TIP_DELAY, lambda: self.show_tip(dot))

        def leave(_event):
            light(False)
            self.hide_tip()

        dot.bind("<Enter>", enter)
        dot.bind("<Leave>", leave)
        dot.bind("<Button-1>", lambda _event: self.show_tip(dot))
        dot.tip = (title, body)
        return dot

    def show_tip(self, dot):
        """The tooltip of an i as the HUD draws its own (poe2_term_tooltip): a thin edge, the title in the accent
        colour, the text below, beside the i and inside the screen. It lets clicks through and leaves the keyboard
        with the game."""
        if self.tip_job is not None:
            self.window.after_cancel(self.tip_job)
            self.tip_job = None
        if not dot.winfo_exists():
            return
        px, theme = self.px, self.guide.theme
        tip = self.tip
        if tip is None or not tip.winfo_exists():
            tip = self.tip = tk.Toplevel(self.window)
            tip.withdraw()
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            tip.frame = tk.Frame(tip, padx=px(10), pady=px(7))
            tip.frame.pack(fill="both", expand=True)
            tip.title_label = tk.Label(tip.frame, anchor="w", justify="left", bd=0)
            tip.title_label.pack(anchor="w")
            tip.body_label = tk.Label(tip.frame, anchor="w", justify="left", bd=0)
            tip.body_label.pack(anchor="w", pady=(px(3), 0))
        title, body = dot.tip
        control = getattr(theme, "control", self.colors.card)
        tip.configure(bg=getattr(theme, "edge", self.colors.muted), padx=1, pady=1)
        tip.frame.configure(bg=control)
        heading = self.family
        if callable(getattr(self.app, "theme_font", None)):
            try:
                heading = self.app.theme_font(heading=True) or heading
            except (AttributeError, KeyError, TypeError):
                logging.debug("Itemfilter: Überschrift-Schrift fehlt.", exc_info=True)
        tip.title_label.configure(text=title, bg=control, fg=theme.accent, font=(heading, 10, "bold"),
                                  wraplength=px(TIP_WIDTH))
        tip.body_label.configure(text=body, bg=control, fg=theme.text, font=self.font(10), wraplength=px(TIP_WIDTH))
        tip.update_idletasks()
        width, height = tip.winfo_reqwidth(), tip.winfo_reqheight()
        x, y = dot.winfo_rootx(), dot.winfo_rooty() + dot.winfo_height() + px(6)
        left, top, right, bottom = self._area((x, y))
        if x + width > right:
            x = max(left, dot.winfo_rootx() + dot.winfo_width() - width)
        if y + height > bottom:
            y = max(top, dot.winfo_rooty() - px(6) - height)
        tip.geometry(f"+{x}+{y}")
        tip.deiconify()
        tip.lift()
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "set_click_mode"):
            try:
                tip.update_idletasks()
                native.set_click_mode(tip, True, no_activate=True)
            except (OSError, tk.TclError):
                logging.debug("Itemfilter: Tooltip ohne Klickdurchlässigkeit.", exc_info=True)

    def hide_tip(self):
        if self.tip_job is not None:
            try:
                self.window.after_cancel(self.tip_job)
            except tk.TclError:
                pass
            self.tip_job = None
        if self.tip is not None and self.tip.winfo_exists():
            self.tip.withdraw()

    # ---------------------------------------------------------------------------------------- moving

    def drag_by(self, *widgets, cursor="fleur"):
        """Pressing one of these widgets and moving the mouse moves the pop-up; it stays on the monitor."""
        for widget in widgets:
            widget.bind("<ButtonPress-1>", self._drag_start, add="+")
            widget.bind("<B1-Motion>", self._drag_move, add="+")
            widget.bind("<ButtonRelease-1>", self._drag_end, add="+")
            if cursor:
                widget.configure(cursor=cursor)

    def _drag_start(self, event):
        self.hide_tip()
        self.drag = (event.x_root, event.y_root, *self.origin())

    def _drag_move(self, event):
        if self.drag is None:
            return
        start_x, start_y, x, y = self.drag
        left, top, right, bottom = self._area((event.x_root, event.y_root))
        width, height = self.window.winfo_width(), self.window.winfo_height()
        x = max(left, min(x + event.x_root - start_x, right - width))
        y = max(top, min(y + event.y_root - start_y, bottom - height))
        self.window.geometry(f"+{x}+{y}")

    def _drag_end(self, _event):
        self.drag = None

    def origin(self):
        """(x, y) of the pop-up's top left corner, as last placed."""
        found = re.search(r"\+(-?\d+)\+(-?\d+)$", self.window.geometry())
        if found:
            return int(found.group(1)), int(found.group(2))
        return self.window.winfo_rootx(), self.window.winfo_rooty()

    def _area(self, point):
        """(left, top, right, bottom) of the work area of the monitor at a point."""
        native = getattr(self.app, "native", None)
        if native is not None and hasattr(native, "work_area"):
            try:
                area = native.work_area(point=point)
            except (OSError, tk.TclError):
                area = None
            if area:
                return area
        return 0, 0, self.window.winfo_screenwidth(), self.window.winfo_screenheight()

    def top_name(self):
        info = base_info(TOP_LIKE)
        return info[0] if info and self.language == "de" else TOP_LIKE

    def _draw_ladder(self, parent):
        px = self.px
        self.section(parent, self.t("ladder_title"))
        grid = tk.Frame(parent, bg=self.colors.shell)
        grid.pack(fill="x")
        columns = 4
        grid.columnconfigure(tuple(range(columns)), weight=1, uniform="steps")
        text = short_name(self.base_name())
        for index, step in enumerate(self.steps):
            chosen = index == self.step
            fill = self.colors.tones["selected"][0] if chosen else self.colors.card
            card = self.card(grid, fill=fill, padx=6, pady=7)
            card.grid(row=index // columns, column=index % columns, sticky="nsew", padx=px(3), pady=px(3))
            body = card.body
            if step.block is None:
                preview = self.game_label(body, {}, text, small=True, gone=True)
            else:
                preview = self.game_label(body, look_of([step.block]), text, small=True)
            preview.pack()
            caption = self.t("step_top") if step.key.startswith("like:") else step.label or self.t("step_hide")
            if step.stack:
                caption += " · " + self.t("from_stack", n=step.stack)
            self.label(body, caption, points=9, weight="bold", anchor="center", fill="x", pady=(px(3), 0))
            mark = self.t("now") if chosen else self.t("filterblade") if index == self.base_step else " "
            self.label(body, mark, color=SAND if chosen else self.colors.muted, points=8, anchor="center", fill="x")
            for widget in (card, body, preview, *body.winfo_children(), *preview.winfo_children()):
                widget.bind("<Button-1>", lambda _event, index=index: self.set_step(index), add="+")
                widget.configure(cursor="hand2")
        if self.stacked:
            self.label(parent, self.t("ladder_stacked"), color=self.colors.muted, points=9, fill="x",
                       pady=(px(6), 0), wrap=POPUP_WIDTH - 40)

    def _like_rule(self):
        scope = self._scope()
        if scope is None:
            return None
        return next((rule for rule in self.owner.layer.rules if rule.like and rule.min_stack
                     and rule.bases == scope.bases
                     and rule.classes == scope.classes), None)

    def _draw_amount(self, parent):
        px = self.px
        top = self.top_name()
        self.section(parent, self.t("amount_title", top=top))
        current = self._like_rule()
        chosen = {current.min_stack} if current is not None else set()
        self.chip_row(parent, [(n, str(n)) for n in self.stacks], chosen, self.pick_amount, size=11).pack(fill="x")
        row = tk.Frame(parent, bg=self.colors.shell)
        row.pack(fill="x", pady=(px(10), 0))
        self.disc(row, item_art(TOP_LIKE), 40, side="left", padx=(0, px(10)))
        self.label(row, self.t("stack_like_hint", top=top), color=self.colors.muted, points=10, side="left",
                   wrap=200)
        best = next((step for step in self.steps if step.key.startswith("like:")), None)
        block = best.block if best is not None else like_block(self.filterblade, TOP_LIKE)
        if block is not None:
            amount = current.min_stack if current is not None else self.stacks[0]
            self.game_label(row, look_of([block]), f"{amount}x {short_name(self.base_name(), 22)}").pack(
                side="right")

    def _draw_toast(self, parent):
        px = self.px
        if not self.message:
            return
        card = self.card(parent, fill=mix_color(self.colors.card, "#ffffff", .04), padx=12, pady=8)
        card.pack(fill="x", pady=(px(10), 0))
        top = tk.Frame(card.body, bg=card.body.cget("bg"))
        top.pack(fill="x")
        self.pill(top, "↺ " + self.t("undo"), self.undo, size=9, padx=8, pady=2).pack(side="right")
        self.label(top, "✓  " + self.message, points=10, weight="bold", side="left", wrap=POPUP_WIDTH - 180)
        notes = []
        if self.blocked_by is not None:
            where = explain(self.blocked_by, self.language)[1] or f"[{self.blocked_by.section}]"
            key = {"hide": "still_shown", "show": "still_hidden", "style": "still_styled"}[self.blocked_kind]
            if self.blocked_maybe and key != "still_styled":
                key = "maybe_" + key
            notes.append(self.t(key, where=where))
        place = insert_place(self.document)
        if place:
            notes.append(self.t("no_anchor_top" if place == "top" else "no_anchor", section=place))
        name, active = self.owner.in_game()
        if name and not active:
            notes.append(self.t("choose_once", name=name))
        for note in notes:
            self.label(card.body, note, color=SAND, points=9, fill="x", pady=(px(4), 0), wrap=POPUP_WIDTH - 70)
        self.label(card.body, self.t("reload"), color=self.colors.muted, points=9, fill="x", pady=(px(4), 0),
                   wrap=POPUP_WIDTH - 70)

    def _draw_buttons(self, parent):
        px, colors = self.px, self.colors
        if self.options and self.view == "main":
            self._draw_options(parent)
        buttons = tk.Frame(parent, bg=colors.shell)
        buttons.pack(fill="x", pady=(px(10), 0))
        self.pill(buttons, self.t("done"), self.close, tone="primary", size=11, padx=14, pady=5).pack(side="right")
        if self.view != "main":
            self.pill(buttons, self.t("back"), lambda: self.show_view("main"), size=10).pack(side="left")
            return
        self.pill(buttons, self.t("more") + (" ▴" if self.options else " ▾"), self.toggle_options,
                  size=10).pack(side="left")
        self.pill(buttons, self.t("window"), self.open_window, size=10).pack(side="left", padx=(px(6), 0))

    def _draw_options(self, parent):
        """For the next hide tile: rarity, endgame and the top bases a class keeps."""
        px, colors = self.px, self.colors
        options = tk.Frame(parent, bg=colors.shell)
        options.pack(fill="x", pady=(px(8), 0))
        if self.item.rarity in GEAR_RARITIES:
            line = tk.Frame(options, bg=colors.shell)
            line.pack(fill="x")
            self.label(line, self.t("rarity"), color=colors.muted, points=9, side="left", padx=(0, px(8)))
            self.chip_row(line, [(rarity, display_label(RARITY_NAMES[rarity], self.language))
                                 for rarity in GEAR_RARITIES], self.rarities, self.pick_rarity, size=9).pack(side="left")
        toggles = [("endgame", self.t("endgame"))]
        chosen = {"endgame"} if self.endgame else set()
        class_choice = next((choice for choice in self.choices if choice.key == "class"), None)
        kept = self._kept(class_choice.rule) if class_choice is not None else []
        if kept:
            toggles.append(("keep_top", self.t("keep_top", count=len(kept))))
            if self.keep_top:
                chosen.add("keep_top")
        self.chip_row(options, toggles, chosen, self.toggle, size=9).pack(fill="x", pady=(px(4), 0))

    def _draw_missing(self, parent):
        card = self.card(parent)
        card.pack(fill="x")
        self.label(card.body, self.t("no_filter"), points=12, weight="bold", fill="x")
        self.label(card.body, self.t("no_filter_hint"), color=self.colors.muted, fill="x", pady=(self.px(4), 0),
                   wrap=POPUP_WIDTH - 60)
        buttons = tk.Frame(parent, bg=self.colors.shell)
        buttons.pack(fill="x", pady=(self.px(12), 0))
        self.pill(buttons, self.t("done"), self.close, tone="primary", size=11).pack(side="right")

    def place(self):
        window, px = self.window, self.px
        width = px(POPUP_WIDTH)
        window.update_idletasks()
        x, y = window.winfo_pointerxy()
        native = getattr(self.app, "native", None)
        left, top, right, bottom = self._area((x, y))
        height = min(self.body.winfo_reqheight(), bottom - top - px(40))
        place_x = x + px(24) if x + px(24) + width <= right else x - px(24) - width
        place_y = min(max(top, y - px(60)), bottom - height - px(8))
        window.geometry(f"{width}x{height}+{max(left, place_x)}+{max(top, place_y)}")
        if not window.winfo_viewable():
            window.deiconify()
            window.lift()
            window.attributes("-topmost", True)
            if native is not None and hasattr(native, "set_click_mode"):
                try:
                    window.update_idletasks()
                    native.set_click_mode(window, False, no_activate=True)
                except (OSError, tk.TclError):
                    logging.debug("Itemfilter-Fenster nimmt dem Spiel den Fokus.", exc_info=True)
            track = getattr(self.app, "track_price_window", None)
            if callable(track):
                track(window)

    def redraw(self):
        """The new content where the pop-up stands, also where the player moved it; grown, it stays on the monitor."""
        self.draw()
        window, px = self.window, self.px
        window.update_idletasks()
        x, y = self.origin()
        left, top, right, bottom = self._area((x, y))
        height = min(self.body.winfo_reqheight(), bottom - top - px(40))
        y = max(top, min(y, bottom - height - px(8)))
        window.geometry(f"{px(POPUP_WIDTH)}x{height}+{x}+{y}")

    # ---------------------------------------------------------------------------------------- actions

    def show_view(self, view):
        self.view = view
        self.redraw()

    def toggle_options(self):
        self.options = not self.options
        self.redraw()

    def pick_tier(self, tier):
        self.tier = None if tier == self.tier else tier
        self._evaluate()
        self.redraw()

    def pick_rarity(self, rarity):
        self.rarities ^= {rarity}
        if not self.rarities:
            self.rarities = {rarity}
        self.redraw()

    def toggle(self, key):
        if key == "endgame":
            self.endgame = not self.endgame
        elif key == "keep_top":
            self.keep_top = not self.keep_top
        self.redraw()

    def pick(self, key):
        """A tile: hide (or show again, or take back) at once. The tile pressed before gives way; pressing the
        chosen one again takes it back."""
        if key == self.made and self.history:
            self.undo()
            return
        rule = self.rule(key)
        if rule is None or (key != "remove" and not rule_valid(rule)):
            return
        rules = list(self.owner.layer.rules)
        if self.made is not None and self.history:
            rules = list(self.history[-1][0])  # the tile pressed before gives way to this one
        if key == "remove":
            rules = [old for old in rules if old is not rule]
            message = self.t("removed", rule=describe_rule(rule, self.language))
            kind = "show" if rule.kind == "hide" else "hide"
        else:
            rules = [old for old in rules if old.scope() != rule.scope()]
            rules.append(rule)
            message = self.t("msg_hide" if rule.kind == "hide" else "msg_show",
                             rule=self.tile_words(next(c for c in self.choices if c.key == key))[0])
            kind = rule.kind
        replacing = bool(self.made is not None and self.history)
        if not replacing:
            self.offered = list(self.choices)
        self._apply(rules, message, made=None if key == "remove" else key, replace_last=replacing,
                    check=lambda: self._decided_earlier(rule if key != "remove" else None, kind))

    def move(self, delta):
        target = self._neighbour(delta)
        if target is not None:
            self.set_step(target)

    def set_step(self, index):
        """A step of the ladder for this base: FilterBlade's own takes the player's rule away, the bottom hides,
        any other gives the look of that step. Kinds stepped by stack size move as a whole."""
        scope = self._scope()
        if scope is None or not 0 <= index < len(self.steps):
            return
        step = self.steps[index]
        base = self.base_name()
        # A rule about the same items gives way ("from 20 like Divine" is about other items: its stacks).
        rules = [old for old in self.owner.layer.rules if old.scope() != scope.scope()]
        if index == self.base_step:
            message = self.t("msg_back", base=base)
        elif step.block is None:  # the bottom: the base goes, every stack of it
            rules.append(replace(scope, kind="hide"))
            message = self.t("msg_hide", rule=base)
        elif self.stacked and self.base_step:
            shift = index - self.base_step
            base_block = self.base_verdict.block
            rule = replace(scope, shift=shift, look=f"{base_block.type_path}|{base_block.tier}",
                           style=step.style)
            rules.append(rule)
            message = self.t("msg_shift_up" if shift > 0 else "msg_shift_down", base=base, n=abs(shift))
        else:
            like = step.key[5:] if step.key.startswith("like:") else ""
            rules.append(replace(scope, style=step.style, look=step.look, like=like))
            message = self.t("msg_style", base=base, step=self.step_words(index))
        def check():
            own = next((rule for rule in self.owner.layer.rules if rule.scope() == scope.scope()), None)
            return self._decided_earlier(own, "hide" if own is not None and own.kind == "hide" else "style")

        self._apply(rules, message, check=check)

    def pick_amount(self, amount):
        """From a stack of this size the base looks and sounds like the top currency (Divine Orb); the chosen size
        again takes it back."""
        scope = self._scope()
        if scope is None:
            return
        current = self._like_rule()
        rules = [old for old in self.owner.layer.rules if old is not current]
        base, top = self.base_name(), self.top_name()
        if current is not None and current.min_stack == amount:
            message = self.t("removed", rule=self.t("msg_stack", base=base, n=amount, top=top))
        else:
            block = like_block(self.filterblade, TOP_LIKE)
            rules.append(replace(scope, min_tier=None, max_tier=None, min_stack=amount, like=TOP_LIKE,
                                 style=block.style if block is not None else ""))
            message = self.t("msg_stack", base=base, n=amount, top=top)
        self._apply(rules, message)

    def _apply(self, rules, message, *, made=None, replace_last=False, check=None):
        """Write the layer with these rules; the change can be undone. A tile pressed after another replaces that
        change (replace_last): undo then goes back to before both."""
        before = list(self.owner.layer.rules)
        started = time.perf_counter()
        try:
            self.owner.set_rules(rules)
        except Exception as error:  # noqa: BLE001 - the player sees why, the log keeps the rest
            logging.exception("Itemfilter: Schreiben fehlgeschlagen.")
            self.notice.show(self.t("error", error=error))
            return False
        logging.info("Itemfilter: Filter geschrieben in %.0f ms.", (time.perf_counter() - started) * 1000)
        if not replace_last:
            self.history.append((before, self.message, self.made))
        self.message, self.made = message, made
        self.blocked_by, self.blocked_maybe = None, False
        self._read()
        self._evaluate()
        if check is not None:
            self.blocked_by = check()
        self.redraw()
        self._refresh_window()
        return True

    def undo(self):
        if not self.history:
            return
        rules, message, made = self.history.pop()
        try:
            self.owner.set_rules(rules)
        except Exception as error:  # noqa: BLE001
            logging.exception("Itemfilter: Rückgängig fehlgeschlagen.")
            self.notice.show(self.t("error", error=error))
            self.history.append((rules, message, made))
            return
        self.message, self.made = message, made
        self.blocked_by, self.blocked_maybe = None, False
        self._read()
        self._evaluate()
        self.redraw()
        self._refresh_window()

    def _refresh_window(self):
        window = self.owner.window
        if window is not None and window.window.winfo_exists():
            window.refresh()

    def _decided_earlier(self, rule, kind):
        """The block of an earlier FilterBlade section (exotic bases, exceptional items ...) that still decides the
        item against the new rule: the game reads it before the Runbook's section, so the rule cannot reach it."""
        self.blocked_kind = kind
        self.blocked_maybe = False
        if rule is None or self.document is None:
            return None
        verdict = evaluate(self.document, self._judged_item(), self.area_level)
        block = verdict.block
        if block is not None and block.runbook:
            return None
        if kind == "style":
            wanted = verdict.shown is not False and block is not None
        else:
            wanted = (verdict.shown is not False) == (kind == "hide")
        if block is not None and not block.continues and block.section and block.section < SECTION_NUMBER \
                and wanted:
            return block
        # A block the copy cannot settle (mods of an identified item, without the advanced copy) may come first.
        for maybe in verdict.maybe:
            if maybe.runbook or not maybe.section or maybe.section >= SECTION_NUMBER or maybe.continues:
                continue
            if kind == "style" or (maybe.kind != "Hide") == (kind == "hide"):
                self.blocked_maybe = True
                return maybe
        return None

    def open_window(self):
        # The window wants the keyboard: closing the pop-up must not hand it back to the game.
        if hasattr(self.app, "price_from_game"):
            self.app.price_from_game = False
        self.close()
        self.owner.open_window()

    def close(self):
        if self.window.winfo_exists():
            self.notice.hide()  # its timer would call into the closed window
            self.hide_tip()
            self.window.destroy()


def _family(widget):
    """The widget and everything in it."""
    found = [widget]
    for child in widget.winfo_children():
        found += _family(child)
    return found


def _over(color, scene=GAME_SCENE):
    """A filter colour with its alpha laid over the dark ground of the game, as "#rrggbb"."""
    if color is None:
        return scene
    ground = tuple(int(scene[index:index + 2], 16) for index in (1, 3, 5))
    alpha = (color[3] if len(color) > 3 else 255) / 255
    return "#%02x%02x%02x" % tuple(round(value * alpha + base * (1 - alpha)) for value, base in zip(color[:3], ground))


# -------------------------------------------------------------------------------------------- the window


def rule_example(rule):
    """An item a rule is about, for its "before → after": its first base, else the best base of its class (of its
    armour type), as a stack or at a tier the rule names."""
    from poe2_item_filter import ItemFacts, defence_kind

    bases = [base for base in rule.bases if base_info(base)]
    if not bases:
        kept = set(rule.keep_bases) | set(rule.exceptions)
        for klass in rule.classes:
            bases += [base for base in bases_of_class(klass) if base not in kept and base_info(base)
                      and (not rule.defence or defence_kind(base) == rule.defence)]
        bases.sort(key=lambda base: -(base_info(base)[2] or 0))
    if not bases:
        return None
    base = bases[0]
    klass = class_of_base(base)
    rarity = rule.rarities[-1] if rule.rarities else ("Currency" if "Currency" in klass or "Gem" in klass
                                                      else "Normal")
    unidentified = rarity in ("Magic", "Rare")
    tier = rule.min_tier or rule.max_tier or (5 if unidentified else None)
    stack = rule.min_stack or 1
    if rule.shift and rule.look:
        found = re.search(r"\|t(\d+)$", rule.look)
        stack = {"t4": 2, "t3": 4, "t2": 8, "t1": 20}.get(f"t{found.group(1)}" if found else "", 1)
    return ItemFacts(item_class=klass, base=base, rarity=rarity, identified=not unidentified, unid_tier=tier,
                     stack_size=stack, item_level=82, resolved=True)


class FilterWindow(_Looks):
    """The whole filter in two big tabs (Fabi, 19.12.2026): what the filter shows, kind by kind with its steps, and
    the player's changes with before → after, on/off and undo."""

    def __init__(self, owner):
        self.owner, self.app = owner, owner.app
        self.language = owner.language
        app = self.app
        self.window = window = tk.Toplevel(app.root)
        window.withdraw()
        window.title(brand_title(self.t("title")))
        scale = max(1.0, window.winfo_fpixels("1i") / 96)
        theme = getattr(app, "theme", None) or app.current.theme
        family = chrome_family(app) if hasattr(app, "theme_font") else "Segoe UI"
        self.setup_looks(window, theme, family, scale)
        px = self.px
        width = min(window.winfo_screenwidth() - 40, px(1180))
        height = min(window.winfo_screenheight() - 80, px(820))
        x = (window.winfo_screenwidth() - width) // 2
        y = max(0, (window.winfo_screenheight() - height - 34) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.minsize(min(width, px(860)), min(height, px(520)))
        window.configure(bg=self.colors.shell)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.tab = "changes" if owner.layer.rules else "filter"
        self.kind = None  # the kind opened on the first tab
        self.pro_open = False  # "Filteraufbau (für Profis)"
        self.builder_open = False  # "Regel ohne Item bauen"
        self.draft = self._new_draft()
        self.open_sections = set()
        self.test_text = ""
        self.structure = None
        self.build()
        self.refresh()
        window.deiconify()
        window.lift()
        window.focus_force()
        try:
            self.looks.dress(window, caption=self.colors.bar)
        except tk.TclError:
            pass

    def close(self):
        self.notice.hide()
        self.window.destroy()

    # ---------------------------------------------------------------------------------------- layout

    def build(self):
        colors, px = self.colors, self.px
        content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        self.bar = tk.Frame(content, bg=colors.bar, padx=px(16), pady=px(10))
        self.bar.pack(fill="x")
        tk.Frame(content, bg=colors.line, height=1).pack(fill="x")
        self.tabs = tk.Frame(content, bg=colors.shell, padx=px(16), pady=px(10))
        self.tabs.pack(fill="x")
        from poe2_atlas_looks import SlimScroll

        self.scroll = SlimScroll(content, colors.shell, px, thumb=mix_color(colors.line, colors.text, .2))
        self.scroll.frame.pack(fill="both", expand=True, padx=(px(16), px(8)), pady=(0, px(8)))
        for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.window.bind(name, self.wheel, add="+")
        self.footer = tk.Frame(content, bg=colors.bar, padx=px(16), pady=px(8))
        self.footer.pack(fill="x", side="bottom")

    def refresh(self):
        """Draw everything again from the layer and the source."""
        self.sources = self.owner.sources()
        self.source = self.owner.source(self.sources)
        try:
            self.document = self.owner.document(self.source)
            # What the game shows: the filter with the player's rules and colours; without the rules, FilterBlade's.
            self.judged = self.owner.effective(self.source)
        except OSError:
            self.document = self.judged = None
        self.filterblade = without_rules(self.judged)
        self.fill_bar()
        self.fill_tabs()
        self.fill_page()
        self.fill_footer()

    def clear(self, frame):
        for child in frame.winfo_children():
            child.destroy()

    def wheel(self, event):
        """The mouse wheel scrolls the page under the pointer. One binding on the window serves every widget:
        binding each new widget on its own cost thousands of Tk calls per rebuild."""
        name = str(event.widget)
        path = str(self.scroll.frame)
        if name == path or name.startswith(path + "."):
            return self.scroll._scroll(event)
        return None

    def swap(self, holder, frame, _index=0):
        """Show a frame built aside in place of the holder's old content, in one step: making widgets in a shown
        window costs several times as much, and no half-built state shows."""
        for child in holder.winfo_children():
            if child is not frame:
                child.destroy()
        frame.pack(fill="x")

    def fill_bar(self):
        colors, px = self.colors, self.px
        self.clear(self.bar)
        brand = self.brand(self.bar, self.t("title"), side="left")
        # Windows: the brand line is the title bar, its X at the right end (poe2_overlay_controls.title_close).
        self.close_mark = title_close(self.window, self.bar, brand, looks=self.looks, points=10, pady=5)
        if self.close_mark is not None:
            self.close_mark.pack(side="right", padx=(px(12), 0))
        if self.source is None:
            self.label(self.bar, self.t("no_filter"), color=HIDDEN_COLOR, side="left", padx=(px(14), 0))
            return
        menu = PlanMenu(self.bar, self.looks)
        for source in self.sources:
            if source.runbook:
                continue
            kind = self.t("online") if source.online else self.t("local")
            menu.add_command(label=f"{source.name} · {kind}" + ("  ●" if source.active else ""),
                             command=lambda source=source: self.choose_source(source))
        Pill(self.bar, f"{self.source.name} ▾", looks=self.looks, tone="plain", size=10, menu=menu,
             ground=colors.bar).pack(side="left", padx=(px(16), 0))
        index = language_index(self.language)
        colours = PlanMenu(self.bar, self.looks)
        for key, palette in PALETTES.items():
            colours.add_command(label=palette.names[index] + ("  ●" if key == self.owner.layer.palette else ""),
                                command=lambda key=key: self.choose_palette(key))
        current = (PALETTES.get(self.owner.layer.palette) or PALETTES[""]).names[index]
        Pill(self.bar, f"{self.t('colors')}: {current} ▾", looks=self.looks, tone="plain", size=10, menu=colours,
             ground=colors.bar).pack(side="left", padx=(px(6), 0))
        name, active = self.owner.in_game()
        if name and active:
            self.label(self.bar, "✓ " + self.t("in_game"), color=SHOWN_COLOR, points=10, side="right")

    def fill_tabs(self):
        self.clear(self.tabs)
        count = len(self.owner.layer.rules)
        for key, caption in (("filter", self.t("tab_filter")), ("changes", self.t("tab_changes", count=count))):
            self.pill(self.tabs, caption, lambda key=key: self.show_tab(key),
                      tone="selected" if key == self.tab else "plain", size=12, padx=18, pady=6).pack(
                side="left", padx=(0, self.px(8)))

    def show_tab(self, key):
        self.tab = key
        self.fill_tabs()
        self.fill_page()
        self.scroll.canvas.yview_moveto(0)

    def fill_page(self):
        if self.tab == "changes":
            self.fill_rules()
        else:
            self.fill_kinds()

    def fill_footer(self):
        colors, px = self.colors, self.px
        self.clear(self.footer)
        name, active = self.owner.in_game()
        state = tk.Frame(self.footer, bg=colors.bar)
        state.pack(fill="x")
        if name:
            self.label(state, self.t("written", name=name), side="left")
            if not active:
                self.label(state, self.t("choose_once", name=name), color=SAND, side="left", padx=(px(12), 0))
        else:
            self.label(state, self.t("not_written"), color=colors.muted, side="left")
        self.label(self.footer, self.t("reload"), color=colors.muted, fill="x", pady=(px(2), 0))

    # ---------------------------------------------------------------------------------------- shared drawing

    disc = FilterPopup.disc
    game_label = FilterPopup.game_label

    def collapsible(self, parent, caption, opened, toggle):
        self.pill(parent, ("▾ " if opened else "▸ ") + caption, toggle, size=10).pack(anchor="w",
                                                                                    pady=(self.px(14), self.px(6)))

    # ---------------------------------------------------------------------------------------- tab 1: the filter

    def kinds(self):
        """The kinds the filter shows (families of FilterBlade's styles), each with its steps, most prominent
        first, and a base that shows in it: [(family, [(style, block)], example)]."""
        if self.filterblade is None:
            return []
        found = {}
        for block in self.filterblade.blocks:
            if not block.enabled or block.continues or block.kind == "Hide" or not block.style:
                continue
            family = style_family(block.style)
            styles = found.setdefault(family, {})
            styles.setdefault(block.style, block)
        rows = []
        for family, styles in found.items():
            # Most prominent first, as FilterBlade ranks them within a kind (fragments_splinter1 before 5).
            steps = sorted(styles.items(), key=lambda entry: (style_rank(entry[0])[0], -style_rank(entry[0])[1],
                                                              style_strength(entry[1].colors())))
            names = [name for _, block in steps for name in block.names("BaseType") if base_info(name)]
            example = next((name for name in names if name == TOP_LIKE), "") or next(
                (name for name in names if item_art(name)), "") or (names[0] if names else "")
            rows.append((family, steps, example))
        order = {family: index for index, family in enumerate(FAMILIES)}
        rows.sort(key=lambda row: order.get(row[0], len(order)))
        return rows

    def fill_kinds(self):
        colors, px = self.colors, self.px
        page = tk.Frame(self.scroll.body, bg=colors.shell)
        kinds = self.kinds()
        if self.kind is None and kinds:
            self.kind = kinds[0][0]
        self.label(page, self.t("kinds_hint", hotkey=self.owner.hotkey_text()), color=colors.muted, points=10,
                   fill="x", pady=(0, px(8)))
        grid = tk.Frame(page, bg=colors.shell)
        grid.pack(fill="x")
        columns = 4
        grid.columnconfigure(tuple(range(columns)), weight=1, uniform="kinds")
        changes = self._changes_by_family()
        for index, (family, steps, example) in enumerate(kinds):
            chosen = family == self.kind
            fill = colors.tones["selected"][0] if chosen else colors.card
            card = self.card(grid, fill=fill, padx=12, pady=10)
            card.grid(row=index // columns, column=index % columns, sticky="nsew", padx=(0, px(8)), pady=(0, px(8)))
            row = tk.Frame(card.body, bg=fill)
            row.pack(fill="x")
            self.disc(row, item_art(example) if example else "", 38, glyph="inventory", side="left",
                      padx=(0, px(10)))
            words = tk.Frame(row, bg=fill)
            words.pack(side="left", fill="x", expand=True)
            self.label(words, display_label(FAMILY_NAMES.get(family, (family,) * 3), self.language), points=11,
                       weight="bold", fill="x")
            count = changes.get(family, 0)
            steps_words = self.t("steps", count=len(steps)) if len(steps) != 1 else self.t("step_one")
            changes_words = self.t("change_count", count=count) if count != 1 else self.t("change_one")
            self.label(words, changes_words if count else steps_words,
                       color=SAND if count else colors.muted, points=9, fill="x")
            preview = self.game_label(card.body, look_of([steps[0][1]]),
                                      short_name(self._name(example) or "Item", 22), small=True)
            preview.pack(anchor="w", pady=(px(6), 0))
            for widget in (card, card.body, row, words, preview, *row.winfo_children(), *words.winfo_children(),
                           *preview.winfo_children()):
                widget.bind("<Button-1>", lambda _event, family=family: self.open_kind(family), add="+")
                widget.configure(cursor="hand2")
        current = next((row for row in kinds if row[0] == self.kind), None)
        if current is not None:
            family, steps, example = current
            name = display_label(FAMILY_NAMES.get(family, (family,) * 3), self.language)
            self.label(page, self.t("steps_of", kind=name), points=13, weight="bold", fill="x",
                       pady=(px(10), px(6)))
            row = tk.Frame(page, bg=colors.shell)
            row.pack(fill="x")
            per_row = 5
            row.columnconfigure(tuple(range(per_row)), weight=1, uniform="steps")
            for index, (style, block) in enumerate(steps):
                card = self.card(row, padx=8, pady=8)
                card.grid(row=index // per_row, column=index % per_row, sticky="nsew", padx=(0, px(6)),
                          pady=(0, px(6)))
                names = [name for name in block.names("BaseType") if base_info(name)]
                text = short_name(self._name(example if example in names or not names else names[0]) or "Item", 22)
                self.game_label(card.body, look_of([block]), text, small=True).pack()
                caption = step_label(style, block.tier)
                stack = block.condition("StackSize")
                if stack is not None and stack.values and stack.operator == ">=":
                    caption += " · " + self.t("from_stack", n=stack.values[0])
                self.label(card.body, caption, points=9, weight="bold", anchor="center", fill="x",
                           pady=(px(3), 0))
        self.collapsible(page, self.t("pro"), self.pro_open, self.toggle_pro)
        self.pro = tk.Frame(page, bg=colors.shell)
        self.pro.pack(fill="x")
        if self.pro_open:
            self.fill_structure()
        self.swap(self.scroll.body, page)

    def _name(self, base):
        info = base_info(base) if base else None
        return info[0] if info and self.language == "de" else base

    def _changes_by_family(self):
        counts = {}
        if self.filterblade is None:
            return counts
        for rule in self.owner.layer.rules:
            example = rule_example(rule)
            if example is None:
                continue
            block = evaluate(self.filterblade, example, 80).block
            if block is not None and block.style:
                family = style_family(block.style)
                counts[family] = counts.get(family, 0) + 1
        return counts

    def open_kind(self, family):
        self.kind = family
        self.fill_kinds()

    def toggle_pro(self):
        self.pro_open = not self.pro_open
        self.fill_kinds()

    # ---------------------------------------------------------------------------------------- tab 2: the changes

    def fill_rules(self):
        colors, px = self.colors, self.px
        page = tk.Frame(self.scroll.body, bg=colors.shell)
        rules = rule_order(self.owner.layer.rules)  # as the game reads them: the first that fits decides
        if not rules:
            self.label(page, self.t("no_rules", hotkey=self.owner.hotkey_text()), color=colors.muted, fill="x",
                       wrap=700)
        today = datetime.now().date().isoformat()
        groups = (("today", [rule for rule in rules if rule.created.startswith(today)]),
                  ("earlier", [rule for rule in rules if not rule.created.startswith(today)]))
        for key, entries in groups:
            if not entries:
                continue
            self.label(page, self.t(key), color=colors.muted, points=9, fill="x", pady=(px(4), px(6)))
            for rule in entries:
                self._change_card(page, rule)
        if len(rules) > 1:
            self.label(page, self.t("rules_order"), color=colors.muted, points=9, fill="x", pady=(px(2), 0))
        self.collapsible(page, self.t("new_rule_open"), self.builder_open, self.toggle_builder)
        self.builder = tk.Frame(page, bg=colors.shell)
        self.builder.pack(fill="x")
        if self.builder_open:
            self.fill_builder()
        self.swap(self.scroll.body, page)

    def _change_card(self, parent, rule):
        colors, px = self.colors, self.px
        card = self.card(parent, padx=12, pady=10)
        card.pack(fill="x", pady=(0, px(8)))
        body = card.body
        example = rule_example(rule)
        art = item_art(rule.like) if rule.like else item_art(example.base) if example is not None else ""
        self.disc(body, art, 42, glyph="inventory", side="left", padx=(0, px(12)))
        right = tk.Frame(body, bg=body.cget("bg"))
        right.pack(side="right")
        self.pill(right, self.t("on" if rule.enabled else "off"), lambda: self.toggle_rule(rule),
                  tone="selected" if rule.enabled else "plain", size=9, padx=8, pady=2).pack(side="left",
                                                                                           padx=(0, px(6)))
        self.pill(right, "↺", lambda: self.delete_rule(rule), size=9, padx=6, pady=2).pack(side="left")
        looks = tk.Frame(body, bg=body.cget("bg"))
        looks.pack(side="right", padx=(px(10), px(10)))
        if example is not None and self.filterblade is not None:
            text = short_name(self._name(example.base), 22)
            if example.stack_size > 1:
                text = f"{example.stack_size}x {text}"
            before = evaluate(self.filterblade, example, 80)
            after = evaluate(self.judged, example, 80) if rule.enabled else before
            for verdict, sign in ((before, " → "), (after, "")):
                shown = verdict.shown is not False
                self.game_label(looks, verdict_look(verdict), text if shown else self.t("step_hide"), small=True,
                                gone=not shown).pack(side="left")
                if sign:
                    self.label(looks, sign, color=colors.muted, points=10, side="left")
        words = tk.Frame(body, bg=body.cget("bg"))
        words.pack(side="left", fill="x", expand=True)
        self.label(words, self.change_title(rule), points=11, weight="bold", fill="x", wrap=420,
                   color=None if rule.enabled else colors.muted)
        detail = self.change_detail(rule)
        if detail:
            self.label(words, detail, color=colors.muted, points=9, fill="x", wrap=420)

    def change_title(self, rule):
        if rule.defence and len(rule.classes) > 1:
            words = self.t("pieces", label=defence_label(rule.defence, self.language))
        else:
            words = describe_rule(replace(rule, defence="", min_tier=None, max_tier=None, min_stack=None,
                                          exceptions=(), label=""), self.language)
        if rule.kind == "hide":
            return self.t("title_hide", what=words)
        if rule.kind == "show":
            return self.t("title_show", what=words)
        if rule.shift:
            key = "title_up" if rule.shift > 0 else "title_down"
            return self.t(key, what=words, n=abs(rule.shift))
        if rule.min_stack:
            return self.t("title_stack", what=words, n=rule.min_stack, look=rule_look_name(rule, self.language))
        return self.t("title_like", what=words, look=rule_look_name(rule, self.language))

    def change_detail(self, rule):
        parts = []
        if rule.defence and len(rule.classes) == 1:
            parts.append(defence_label(rule.defence, self.language))
        if rule.min_tier and rule.min_tier == rule.max_tier:
            parts.append(f"T{rule.min_tier}")
        elif rule.kind != "style" and not rule.min_tier and not rule.max_tier and rule.rarities:
            parts.append(self.t("every_step"))
        if rule.exceptions:
            names = [self._name(base) for base in rule.exceptions]
            parts.append(self.t("except_hint", base=", ".join(dict.fromkeys(names))))
        if rule.keep_bases:
            parts.append(self.t("top_stay", count=len(rule.keep_bases)))
        rarities = ", ".join(display_label(RARITY_NAMES[rarity], self.language) for rarity in rule.rarities
                             if rarity in RARITY_NAMES)
        if rarities and rule.kind != "style":
            parts.append(rarities)
        if rule.endgame:
            parts.append(self.t("endgame"))
        return " · ".join(parts)

    def toggle_builder(self):
        self.builder_open = not self.builder_open
        self.fill_rules()

    def fill_builder(self):
        """The "Neue Regel" card alone: a click on one of its pills rebuilds nothing else."""
        colors, px = self.colors, self.px
        draft = self.draft
        chosen = self._draft_chosen()
        self.builder_shape = self._draft_shape()
        pills = self.builder_pills = {group: [] for group in chosen}
        frame = tk.Frame(self.builder, bg=colors.shell)
        card = self.card(frame)
        card.pack(fill="x", pady=(px(10), 0))
        body = card.body
        self.label(body, self.t("new_rule"), points=12, weight="bold", fill="x", pady=(0, px(6)))
        self.chip_row(body, [("hide", self.t("kind_hide")), ("show", self.t("kind_show"))], chosen["kind"],
                      self.draft_kind, into=pills["kind"]).pack(fill="x")
        names = (lambda klass: german_class(klass)) if self.language == "de" else (lambda klass: klass)
        for key, classes in (("weapons", WEAPON_CLASSES), ("armour", ARMOUR_CLASSES),
                             ("jewellery", JEWELLERY_CLASSES)):
            self.label(body, self.t(key), color=colors.muted, points=10, fill="x", pady=(px(6), 0))
            self.flow(body, [(klass, names(klass)) for klass in classes], chosen["class"], self.draft_class,
                      width=BUILDER_WIDTH, into=pills["class"]).pack(fill="x")
        if any(klass in ARMOUR_CLASSES for klass in draft.classes):
            self.label(body, self.t("defence"), color=colors.muted, points=10, fill="x", pady=(px(6), 0))
            entries = [("", self.t("any_defence"))] + [(key, defence_label(key, self.language)) for key in DEFENCES]
            self.flow(body, entries, chosen["defence"], self.draft_defence, width=BUILDER_WIDTH,
                      into=pills["defence"]).pack(fill="x")
        self.label(body, self.t("rarity"), color=colors.muted, points=10, fill="x", pady=(px(6), 0))
        self.chip_row(body, [(rarity, display_label(RARITY_NAMES[rarity], self.language)) for rarity in GEAR_RARITIES],
                      chosen["rarity"], self.draft_rarity, size=9, into=pills["rarity"]).pack(fill="x")
        self.label(body, self.t("tiers"), color=colors.muted, points=10, fill="x", pady=(px(6), 0))
        if draft.kind == "hide":
            entries = [(None, self.t("all_tiers"))] + [(tier, self.t("up_to", tier=tier)) for tier in (2, 3, 4)]
        else:
            entries = [(None, self.t("all_tiers"))] + [(tier, self.t("from", tier=tier)) for tier in (3, 4, 5)]
        self.chip_row(body, entries, chosen["tier"], self.draft_tier, size=9, into=pills["tier"]).pack(fill="x")
        toggles = [("endgame", self.t("endgame"))]
        top = self._draft_top()
        if top:
            toggles.append(("keep_top", self.t("keep_top", count=len(top))))
        self.chip_row(body, toggles, chosen["toggle"], self.draft_toggle, size=9,
                      into=pills["toggle"]).pack(fill="x", pady=(px(6), 0))
        self.pill(body, self.t("add"), self.add_draft, tone="primary", size=10, padx=12,
                  pady=4).pack(anchor="e", pady=(px(10), 0))
        self.swap(self.builder, frame, 0)

    def _draft_chosen(self):
        draft = self.draft
        return {"kind": {draft.kind}, "class": set(draft.classes), "defence": {draft.defence},
                "rarity": set(draft.rarities), "tier": {draft.max_tier if draft.kind == "hide" else draft.min_tier},
                "toggle": ({"endgame"} if draft.endgame else set()) | ({"keep_top"} if draft.keep_bases else set())}

    def _draft_shape(self):
        """What decides which rows and captions the card has; the chosen pills alone do not."""
        return (self.draft.kind, any(klass in ARMOUR_CLASSES for klass in self.draft.classes), bool(self._draft_top()))

    def update_builder(self):
        """After a click in the card: only the pills change colour, unless a row comes or goes. Rebuilding the card
        for every click took about a fifth of a second."""
        if getattr(self, "builder_shape", None) != self._draft_shape():
            self.fill_builder()
            return
        chosen = self._draft_chosen()
        for group, entries in self.builder_pills.items():
            for key, pill in entries:
                pill.set_tone("selected" if key in chosen[group] else "plain")
                if key == "keep_top":
                    pill.button.configure(text=self.t("keep_top", count=len(self._draft_top())))

    def _draft_top(self):
        if self.document is None or self.draft.kind != "hide":
            return ()
        found = []
        for klass in self.draft.classes:
            found += top_bases(self.document, klass)
        return tuple(sorted(set(found)))

    def draft_kind(self, kind):
        self.draft.kind = kind
        self.draft.max_tier = self.draft.min_tier = None
        self.draft.keep_bases = ()
        self.fill_builder()

    def draft_class(self, klass):
        classes = list(self.draft.classes)
        classes.remove(klass) if klass in classes else classes.append(klass)
        self.draft.classes = tuple(classes)
        if klass in classes and klass not in ARMOUR_CLASSES:
            self.draft.defence = ""  # a weapon or jewellery has no armour type
        if not any(item in ARMOUR_CLASSES for item in classes):
            self.draft.defence = ""
        if self.draft.keep_bases:
            self.draft.keep_bases = self._draft_top()
        self.update_builder()

    def draft_defence(self, defence):
        self.draft.defence = defence
        if defence:  # a defence only armour has: weapons and jewellery would silently drop out of the rule
            self.draft.classes = tuple(klass for klass in self.draft.classes if klass in ARMOUR_CLASSES)
        self.update_builder()

    def draft_rarity(self, rarity):
        chosen = set(self.draft.rarities) ^ {rarity}
        self.draft.rarities = tuple(item for item in GEAR_RARITIES if item in chosen) or (rarity,)
        self.update_builder()

    def draft_tier(self, tier):
        if self.draft.kind == "hide":
            self.draft.max_tier = tier
        else:
            self.draft.min_tier = tier
        self.update_builder()

    def draft_toggle(self, key):
        if key == "endgame":
            self.draft.endgame = not self.draft.endgame
        elif key == "keep_top":
            self.draft.keep_bases = () if self.draft.keep_bases else self._draft_top()
        self.update_builder()

    def _new_draft(self):
        """An empty rule; in the campaign it counts there, too, like a rule made in the pop-up."""
        return Rule("", classes=(), rarities=GEAR_RARITIES, endgame=self.owner.area_level() >= 65)

    def add_draft(self):
        draft = self.draft
        if not draft.classes:
            self.notice.show(self.t("need_class"))
            return
        rule = replace(draft, id="", created="")
        if rule.kind == "show":
            rule.style = "gear_highlightedsize"
            if self.document is not None:
                for block in self.document.blocks:
                    if block.enabled and block.type_path == "ut->rare" and block.kind == "Show" and block.style:
                        rule.style = block.style
                        break
        self._change(lambda: self.owner.add_rule(rule))
        self.draft = self._new_draft()
        self.fill_tabs()
        self.fill_rules()

    def toggle_rule(self, rule):
        rule.enabled = not rule.enabled
        self._change(self.owner.write)
        self.fill_page()

    def delete_rule(self, rule):
        self._change(lambda: self.owner.remove_rule(rule))
        self.fill_tabs()
        self.fill_page()

    def choose_source(self, source):
        self.owner.layer.source = source.key
        self.owner.layer.source_path = str(source.path)
        if self.owner.layer.rules or self.owner.layer.palette:
            self._change(lambda: self.owner.write(source))
        else:
            self.owner.layer.save(self.owner.layer_path)
        self.refresh()

    def _change(self, action):
        started = time.perf_counter()
        try:
            action()
        except Exception as error:  # noqa: BLE001
            logging.exception("Itemfilter: Schreiben fehlgeschlagen.")
            self.notice.show(self.t("error", error=error))
            return False
        logging.info("Itemfilter: Filter geschrieben in %.0f ms.", (time.perf_counter() - started) * 1000)
        if self.document is not None:
            judged = self.owner.effective(self.source)
            if judged is not self.judged:  # the rules or the colours changed
                self.judged = judged
                self.filterblade = without_rules(judged)
        name, _ = self.owner.in_game()
        self.notice.show(self.t("written", name=name) + "\n" + self.t("reload"), seconds=6)
        self.fill_bar()
        self.fill_footer()
        return True

    # ---------------------------------------------------------------------------------------- structure column

    def fill_structure(self):
        colors, px = self.colors, self.px
        holder = getattr(self, "pro", None)
        if holder is None or not holder.winfo_exists():
            return
        column = tk.Frame(holder, bg=colors.shell)
        self.label(column, self.t("test"), points=13, weight="bold", fill="x", pady=(0, px(6)))
        test = self.card(column, pady=8)
        test.pack(fill="x", pady=(0, px(12)))
        self.label(test.body, self.t("test_hint"), color=colors.muted, points=10, fill="x")
        entry = tk.Text(test.body, height=3, bg=colors.field, fg=colors.text, insertbackground=colors.text, bd=0,
                        highlightthickness=0, font=self.font(10), wrap="word")
        entry.pack(fill="x", pady=(px(4), 0))
        if self.test_text:
            entry.insert("1.0", self.test_text)
        result = tk.Frame(test.body, bg=test.body.cget("bg"))
        result.pack(fill="x")

        def tested(_event=None):
            self.test_text = entry.get("1.0", "end").strip()
            self.clear(result)
            item = read_item(self.test_text)
            if item is None or self.judged is None:
                return
            level = self.owner.area_level()
            verdict = evaluate(self.judged, item, level)
            what, where = explain(verdict.block, self.language)
            shown = verdict.shown is not False
            self.label(result, ("● " if shown else "○ ") + self.t("shown" if shown else "hidden"),
                       color=SHOWN_COLOR if shown else HIDDEN_COLOR, weight="bold", fill="x", pady=(px(4), 0))
            self.label(result, f"{item.base} · {item.item_class}", color=colors.text, fill="x")
            self.label(result, what + (f" — {where}" if where else ""), color=colors.muted, points=10, fill="x",
                       wrap=560)
            for tier, outcome in tier_outcomes(self.judged, item, level).items():
                self.label(result, f"T{tier}: {'✓' if outcome.shown else '–'}  {explain(outcome.block, self.language)[0]}",
                           color=colors.muted, points=10, fill="x")

        entry.bind("<KeyRelease>", lambda _event: self.window.after_idle(tested), add="+")
        entry.bind("<<Paste>>", lambda _event: self.window.after(20, tested), add="+")
        tested()
        self.label(column, self.t("structure"), points=13, weight="bold", fill="x", pady=(0, px(6)))
        self.sections = {}  # number -> (title, counts and blocks)
        self.structure = None
        if self.judged is None:
            self.swap(holder, column)
            return
        counts = {}
        for block in self.judged.blocks:
            entry_count = counts.setdefault(block.section, {"show": 0, "hide": 0, "off": 0, "blocks": []})
            entry_count["blocks"].append(block)
            if not block.enabled:
                entry_count["off"] += 1
            elif block.kind == "Hide":
                entry_count["hide"] += 1
            else:
                entry_count["show"] += 1
        titles = {number: title for number, title, _ in self.judged.sections}
        self.sections = {number: (titles.get(number, ""), entry_count) for number, entry_count in counts.items()
                         if number}
        # One text widget holds every section and opened block: a widget per line made this column 260 widgets,
        # most of the time the window took to open, and each opened section another hundred.
        card = self.card(column, pady=8)
        card.pack(fill="x")
        fill = card.body.cget("bg")
        box = tk.Frame(card.body, bg=fill, height=1)
        box.pack_propagate(False)
        box.pack(fill="x")
        text = tk.Text(box, bg=fill, fg=colors.text, bd=0, highlightthickness=0, wrap="word", font=self.font(9),
                       cursor="arrow", padx=0, pady=0, takefocus=False, selectbackground=colors.line,
                       inactiveselectbackground=colors.line, insertwidth=0)
        text.pack(fill="both", expand=True)
        text.tag_configure("section", font=self.font(11, "bold"), spacing1=px(7), spacing3=px(2), lmargin2=px(18))
        text.tag_configure("first", spacing1=0)
        text.tag_configure("counts", font=self.font(9), foreground=colors.muted)
        text.tag_configure("block", spacing1=px(4), lmargin1=px(14), lmargin2=px(14))
        try:
            text.tag_configure("block", lmargincolor=fill)  # the swatch's background stays off the indent
        except tk.TclError:
            pass  # Tk before 8.6.6
        text.tag_configure("show", font=self.font(9, "bold"), foreground=SHOWN_COLOR)
        text.tag_configure("hide", font=self.font(9, "bold"), foreground=HIDDEN_COLOR)
        text.tag_configure("off", font=self.font(9, "bold"), foreground=colors.muted)
        text.tag_configure("muted", foreground=colors.muted)
        text.tag_configure("conditions", foreground=colors.muted, lmargin1=px(18), lmargin2=px(18))
        for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            text.bind(name, lambda event: (self.wheel(event), "break")[1])
        text.bind("<Configure>", lambda event: self._fit_structure(event.width))
        self.structure = (box, text)
        self._fill_sections()
        self.swap(holder, column)

    def _fill_sections(self):
        box, text = self.structure
        px = self.px
        text.configure(state="normal")
        text.delete("1.0", "end")
        for index, (number, (title, entry_count)) in enumerate(self.sections.items()):
            opened = number in self.open_sections
            tag = f"section:{number}"
            tags = ("section", tag) + (("first",) if index == 0 else ())
            text.insert("end", ("▾ " if opened else "▸ ") + f"[{number}] {title}", tags)
            # One unit with non-breaking spaces: beside a long title the counts move whole to the next line.
            counts = self.t("section_counts", show=entry_count["show"], hide=entry_count["hide"],
                            off=entry_count["off"]).replace(" ", "\u00a0")
            text.insert("end", "\t" + counts, (tag, "counts"))
            text.insert("end", "\n", tags)
            text.tag_bind(tag, "<Button-1>", lambda _event, number=number: self.toggle_section(number))
            text.tag_bind(tag, "<Enter>", lambda _event: text.configure(cursor="hand2"))
            text.tag_bind(tag, "<Leave>", lambda _event: text.configure(cursor="arrow"))
            if opened:
                for block in entry_count["blocks"][:60]:
                    self._block_line(text, block)
        if text.get("end-2c") == "\n":
            text.delete("end-2c")
        text.configure(state="disabled")
        self._fit_structure(text.winfo_width())

    def _fit_structure(self, width):
        """The list is as tall as its lines at the column's width; the column scrolls, not the list."""
        box, text = self.structure
        if width <= 1:
            return  # not laid out yet: at one pixel wide every letter would wrap; <Configure> comes with the width
        text.configure(tabs=(width - self.px(2), "right"))
        height = int(text.tk.call(text._w, "count", "-update", "-ypixels", "1.0", "end"))
        if abs(box.winfo_reqheight() - height) > 1:
            box.configure(height=max(1, height))

    def _block_line(self, text, block):
        kind = ("show" if block.kind != "Hide" else "hide") if block.enabled else "off"
        swatch = block.colors()
        if swatch:
            fg = _hex(swatch.get("SetTextColor", (200, 200, 200)))
            bg = _hex(swatch.get("SetBackgroundColor", (0, 0, 0)))
            tag = f"swatch:{fg}:{bg}"
            text.tag_configure(tag, foreground=fg, background=bg, font=self.font(9, "bold"))
            text.insert("end", " Aa ", ("block", tag))
            text.insert("end", " ", "block")
        word = ("Show" if kind == "show" else "Hide") if block.enabled else self.t("off")
        text.insert("end", word + "  ", ("block", kind))
        words = explain(block, self.language)[0] if block.type_path or block.tier else "—"
        text.insert("end", words + "\n", ("block",) if block.enabled else ("block", "muted"))
        conditions = " · ".join(self._condition_text(statement) for statement in block.conditions[:5])
        if conditions:
            text.insert("end", conditions + "\n", "conditions")

    def _condition_text(self, statement):
        values = statement.values
        shown = ", ".join(values[:3]) + (f" +{len(values) - 3}" if len(values) > 3 else "")
        return f"{statement.keyword} {statement.operator} {shown}".replace("  ", " ")

    def toggle_section(self, number):
        self.open_sections ^= {number}
        if getattr(self, "structure", None) is not None and number in self.sections \
                and self.structure[1].winfo_exists():
            self._fill_sections()
        else:
            self.fill_structure()

    def choose_palette(self, key):
        self.owner.layer.palette = key
        if self.source is not None:
            self._change(self.owner.write)
        else:
            self.owner.layer.save(self.owner.layer_path)
        self.fill_page()


# -------------------------------------------------------------------------------------------- hooks for the overlay


def press(app, item_text=None):
    """Alt+F: the copied item (or None) goes to the app's item filter."""
    try:
        controller(app).press(item_text)
    except Exception:  # noqa: BLE001 - the hotkey must never take the Runbook down
        logging.exception("Itemfilter: Öffnen fehlgeschlagen.")


def start(app):
    """Runbook start: take a new FilterBlade export over with the player's rules."""
    try:
        owner = controller(app)
        owner.sync_in_background()
        owner.warm()
    except Exception:  # noqa: BLE001
        logging.warning("Itemfilter: Start-Abgleich fehlgeschlagen.", exc_info=True)


