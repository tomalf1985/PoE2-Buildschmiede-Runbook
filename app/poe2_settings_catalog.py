"""Where every option of the Runbook lives (Fabi's draft "Optionen A + Suche aus C", approved 20.12.2026).

Pages follow the situation in the game (Kampagne, Gebietsabschnitte, Checkliste, Bosse, Level & Speedrun, Endgame,
Handeln & Preise, Streamen & Website) and the Runbook itself (Aussehen, Alle Tasten, Start & Updates). The five
campaign pages were one page "Leveln" until Fabi split it by its groups (20.12.2026: far too much at once). Each
option names its group, the words the search finds it by, the preferences it stores and where it stood in the options
before the rebuild. Plain data without Tk: the dialog (poe2_settings_dialog) builds its rows from here, the tests
check the search and that no option got lost.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

from poe2_hotkeys import (BUBBLE_ACTION, HIDEOUT_ACTION, HUD_HOTKEYS, ITEM_CHECK_ACTION, ITEM_FILTER_ACTION,
                          RUNESHAPE_ACTION)
from poe2_language import ui_text
from poe2_overlay_base import GUIDE_SECTIONS, HUD_QUICK, HUD_TABS, SEARCH_BAR_SECTIONS, SETTINGS_TABS

SECTIONS = {"game": ("IM SPIEL", "IN GAME"), "runbook": ("RUNBOOK", "RUNBOOK")}


class Page(NamedTuple):
    section: str
    icon: str
    lead: tuple

    @property
    def name(self):
        return SETTINGS_TABS[self.key]

    key: str = ""


def _page(key, section, icon, lead):
    return Page(section, icon, lead, key)


PAGES = {
    "kampagne": _page("kampagne", "game", "quest",
                      ("Ansicht des Guides, Hinweise, Kampagnenbuch und Zweitcharakter.",
                       "Guide view, tips, campaign book and second character.")),
    "abschnitte": _page("abschnitte", "game", "detailed",
                        ("Welche Abschnitte ein Gebiet zeigt.", "Which sections an area shows.")),
    "checkliste": _page("checkliste", "game", "checklist",
                        ("Aufgaben abhaken und erledigte Abschnitte einklappen.",
                         "Tick off tasks and fold completed sections.")),
    "bosse": _page("bosse", "game", "boss",
                   ("Boss-Guide und freie Sicht im Bosskampf.", "Boss guide and a clear view during boss fights.")),
    "level": _page("level", "game", "timer",
                   ("Level, XP-Ausbeute und Speedrun-Timer.", "Level, XP efficiency and speedrun timer.")),
    "endgame": _page("endgame", "game", "endgame",
                     ("Atlas, Maps und der Brunnen der Seelen.", "Atlas, maps and the Well of Souls.")),
    "handeln": _page("handeln", "game", "currency",
                     ("Items prüfen, verkaufen und ausblenden.", "Check, sell and hide items.")),
    "streamen": _page("streamen", "game", "external",
                      ("Inhalte von buildschmiede.de, Clips und OBS.", "Content from buildschmiede.de, clips and OBS.")),
    "aussehen": _page("aussehen", "runbook", "ritual",
                      ("Design, Größe, Farben und wo das Runbook sitzt.",
                       "Design, size, colours and where Runbook sits.")),
    "tasten": _page("tasten", "runbook", "keyboard",
                    ("Jede Taste an einem Ort. Feld anklicken und Taste drücken, Rücktaste = aus.",
                     "Every key in one place. Click a field and press the key, Backspace = off.")),
    "start": _page("start", "runbook", "home",
                   ("Funktionsumfang, Sprache und was beim Start passiert.",
                    "Feature profile, language and what happens at startup.")),
}
# The page the options open on without a request: the price check, the feature people come for (Dom and Fabi,
# 19.12.2026; the draft opens there too).
DEFAULT_PAGE = "handeln"
# Page keys before the rebuild: callers such as the HUD search's "Optionen › Design" keep landing on the right page.
# "leveln" was the one campaign page from the rebuild until its split (20.12.2026); it leads to the first of them.
OLD_PAGES = {"general": "start", "price": "handeln", "hud": "aussehen", "design": "aussehen", "hotkeys": "tasten",
             "campaign": "kampagne", "website": "streamen", "leveln": "kampagne"}
OLD_PAGE_NAMES = {"general": "Allgemein", "price": "Preis-Check", "hud": "Spielansicht", "design": "Design",
                  "hotkeys": "Tastenkürzel", "campaign": "Spiel", "website": "Website & Clips", "leveln": "Leveln"}

# Groups: (German, English, tip German, tip English).
G = {
    "campaign": ("Kampagne", "Campaign"),
    "sections": ("Gebietsabschnitte", "Area sections",
                 "Gilt für Listen und Intelligent. Intelligent zeigt „Jetzt“, solange Layout oder Quests eingeblendet sind.",
                 "Applies to lists and Intelligent. Intelligent shows “Now” while Layout or Quests are visible."),
    "checklist": ("Checkliste", "Checklist"),
    "bosses": ("Bosse", "Bosses"),
    "level": ("Level & Speedrun", "Level & speedrun"),
    "atlas": ("Atlas & Maps", "Atlas & maps"),
    "well": ("Brunnen der Seelen", "Well of Souls"),
    "runbook_key": ("Runbook-Taste", "Runbook key"),
    "price": ("Preis-Check", "Price check"),
    "filter": ("Itemfilter", "Item filter"),
    "website": ("Inhalte von buildschmiede.de", "Content from buildschmiede.de"),
    "clips": ("Boss-Clips", "Boss clips"),
    "obs": ("Stream (OBS)", "Stream (OBS)"),
    "design": ("Design", "Design"),
    "size": ("Größe", "Size"),
    "colors": ("Farben", "Colours"),
    "place": ("Wo das Runbook sitzt", "Where Runbook sits"),
    "controls": ("Bedienelemente", "Controls"),
    "tabs": ("Reiter der Spielansicht", "In-game tabs"),
    "search_bars": ("Suchleiste pro Seite", "Search bar by page"),
    "collapse": ("Einklappen", "Collapse",
                 "Bestimmt, wann Runbook eingeklappt oder ganz ausgeblendet wird.",
                 "Choose when Runbook collapses or hides completely."),
    "elsewhere": ("Bei ihren Funktionen", "With their features"),
    "keys": ("Runbook", "Runbook"),
    "profile": ("Funktionsumfang & Sprache", "Feature profile & language"),
    "startup": ("Beim Start", "Startup",
                "Lege fest, ob beim Start die Einrichtung und das Tutorial erscheinen.",
                "Choose whether setup and the tutorial appear when you launch Runbook."),
    "game": ("Verbindung zum Spiel", "Connection to the game"),
}
# The groups of each page in order.
PAGE_GROUPS = {
    "kampagne": ("campaign",),
    "abschnitte": ("sections",),
    "checkliste": ("checklist",),
    "bosse": ("bosses",),
    "level": ("level",),
    "endgame": ("atlas", "well"),
    "handeln": ("runbook_key", "price", "filter"),
    "streamen": ("website", "clips", "obs"),
    "aussehen": ("design", "size", "colors", "place", "controls", "tabs", "search_bars", "collapse"),
    "tasten": ("elsewhere", "keys"),
    "start": ("profile", "startup", "game"),
}


class Option(NamedTuple):
    """One row of the options. kind: switch, segments, choice, slider, key, runbook_key, button, buttons, layout,
    status, panels, clips, level, note, goto, obs, screen. `prefs` are the stored keys, `old` the old place (page key,
    German group), `needs` what must hold for the row to show at all, `when` what must hold for it to show now,
    `active` what must hold for it to be usable (else it shows greyed out, as before the rebuild)."""
    id: str
    page: str
    group: str
    label: tuple
    kind: str
    tip: tuple = ()
    words: str = ""
    prefs: tuple = ()
    old: tuple = ()
    needs: tuple = ()
    when: str = ""
    action: int | None = None
    active: str = ""


def _o(ident, page, group, label, kind, **fields):
    return Option(ident, page, group, label, kind, **fields)


_KEY_PLACES = {
    7: ("bosse", "bosses"), 5: ("level", "level"), 6: ("level", "level"), 16: ("level", "level"),
    15: ("endgame", "atlas"), HIDEOUT_ACTION: ("endgame", "atlas"),
    RUNESHAPE_ACTION: ("handeln", "runbook_key"), ITEM_CHECK_ACTION: ("handeln", "runbook_key"),
    14: ("handeln", "price"), ITEM_FILTER_ACTION: ("handeln", "filter"),
}
# Explanations the shortcuts page gave beside these keys (the Runbook key's from commit 9b1b1f5 stay word for word).
PRICE_KEY_HELP = ("Ins Feld klicken und die neue Taste drücken. Gilt sofort, auch im Spiel.",
                  "Click the field and press the new key. It works right away, in the game too.")
RUNBOOK_KEY_HELP = (" Auf der Taste der Runenbuch-Preise ist sie die Runbook-Taste: Ohne Item liest sie "
                    "Runenbuch, Brunnen oder Truhe.",
                    " On the book's key it is the Runbook key: without an item it reads the Runeshape book, "
                    "the Well of Souls or the stash.")
RUNBOOK_KEY_NOTE = ("Wird zur Runbook-Taste: Im Spiel prüft sie das Item unter der Maus, ohne Item liest sie "
                    "Runenbuch, Brunnen oder Truhe.",
                    "Becomes the Runbook key: in game it checks the item under the mouse, without one it "
                    "reads the Runeshape book, the Well of Souls or the stash.")
# Item prüfen shows PRICE_KEY_HELP as text under its field (poe2_settings_dialog), not in an i.
KEY_TIPS = {
    HIDEOUT_ACTION: ("/hideout bei geschlossenem Spielchat verwenden. Eingabe öffnet den Chat.",
                     "Use /hideout with the chat closed and Enter assigned to open it."),
}
KEY_WORDS = {
    ITEM_CHECK_ACTION: "item prüfen preis check preischeck hotkey taste ändern",
    RUNESHAPE_ACTION: "runbook taste runenbuch brunnen truhe preise lesen hotkey ändern",
    ITEM_FILTER_ACTION: "filter itemfilter ausblenden",
    7: "boss zeit timer", 5: "timer speedrun", 6: "timer speedrun", 16: "build guide",
    15: "atlas", HIDEOUT_ACTION: "versteck hideout reisen", 14: "markt preise",
    1: "hud anzeigen verbergen", 2: "verschieben bearbeiten", 21: "suche", BUBBLE_ACTION: "icon minimieren",
    12: "maus klicks durchlassen", 18: "zweitmonitor", 11: "kompakt ausführlich",
}


def _key_options():
    for action, (label, _default) in HUD_HOTKEYS.items():
        page, group = _KEY_PLACES.get(action, ("tasten", "keys"))
        kind = "runbook_key" if action == RUNESHAPE_ACTION else "key"
        yield _o(f"key:{action}", page, group, (label, ui_text(label, "en")), kind, tip=KEY_TIPS.get(action, ()),
                 words="taste hotkey kürzel shortcut keybind " + KEY_WORDS.get(action, ""), prefs=("hotkeys",),
                 old=("hotkeys", "Hotkeys"), action=action,
                 needs=("hideout_key",) if action == HIDEOUT_ACTION else ())


_PANEL_CHOICES = "sichtbar einklappen ausblenden"
OPTIONS = (
    # Kampagne, Gebietsabschnitte, Checkliste, Bosse, Level & Speedrun ---------------------------------------------
    _o("mode", "kampagne", "campaign", ("Standardansicht der Kampagne", "Default campaign view"), "segments",
       tip=("Intelligent zeigt das aktuelle Ziel. Kompakt und Ausführlich zeigen die Aufgaben des Gebiets als Liste.",
            "Intelligent shows the current objective. Compact and Detailed show the area's tasks as a list."),
       words="intelligent fokus focus kompakt ausführlich compact detailed zeilen text kürzer weniger lang zu viel "
             "zu groß guide route", prefs=("mode",), old=("campaign", "Standardansicht der Kampagne")),
    _o("context_tips", "kampagne", "campaign", ("Situative Kampagnenhinweise", "Contextual campaign tips"), "switch",
       tip=("Ergänzt Intelligent um passende Tipps zum Gebiet.", "Adds matching area tips to Intelligent."),
       words="intelligent fokus focus tipps hints gebiet quest hinweise zu viel text",
       prefs=("campaign_context_tips",), old=("campaign", "Kampagnenanzeige")),
    _o("campaign_book", "kampagne", "campaign", ("Kampagnenbuch anzeigen", "Show campaign book"), "switch",
       tip=("Öffnet alle Kampagnengebiete unter dem Guide.", "Opens every campaign area below the guide."),
       words="kampagnenbuch campaign book gebiete liste", prefs=("campaign_book",),
       old=("campaign", "Kampagnenanzeige")),
    _o("late_acts", "kampagne", "campaign", ("Guides für Akt 5 und 6 anzeigen", "Show guides for Acts 5 and 6"),
       "switch", tip=("Aus: Du erlebst das Ende der Geschichte spoilerfrei.",
                      "Off: experience the end of the story spoiler-free."),
       words="spoiler ende geschichte story akt", prefs=("late_act_guides",), old=("campaign", "Kampagnenanzeige")),
    _o("second_character", "kampagne", "campaign", ("Zweitcharaktermodus", "Second character mode"), "switch",
       tip=("second_character",), words="zweiter charakter liga freigeschaltet account",
       prefs=("second_character",), old=("campaign", "Kampagnenanzeige")),
    *(_o(f"section:{name}", "abschnitte", "sections",
         ("Quests und Questbelohnungen", "Quests and quest rewards") if name == "Quest"
         else (name, ui_text(name, "en")), "switch",
         words="abschnitt einblenden ausblenden spoiler", prefs=("hidden_sections",),
         old=("campaign", "Gebietsabschnitte"), needs=("campaign_tools",) if name == "Boss-Guide" else ())
      for name in GUIDE_SECTIONS),
    _o("section_presets", "abschnitte", "sections", ("Abschnitte auf einen Blick", "Sections at a glance"), "buttons",
       words="nur tipps ohne spoiler alle einblenden", old=("campaign", "Gebietsabschnitte")),
    _o("checklist", "checkliste", "checklist", ("Checkliste aktivieren", "Enable checklist"), "switch",
       words="haken abhaken aufgaben", prefs=("checklist_enabled",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",)),
    _o("checklist_detail", "checkliste", "checklist",
       ("Checkliste in Detailkacheln für Intelligent", "Checklist in Intelligent detail cards"), "switch",
       words="haken kacheln", prefs=("focus_detail_checklist",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",), active="checklist"),
    _o("checklist_fold", "checkliste", "checklist",
       ("Abgeschlossene Abschnitte automatisch einklappen", "Auto-collapse completed sections"), "switch",
       words="fertig erledigt", prefs=("checklist_fold_completed",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",), active="checklist"),
    _o("checklist_hide", "checkliste", "checklist",
       ("Abgeschlossene Abschnitte automatisch ausblenden", "Auto-hide completed sections"), "switch",
       words="fertig erledigt", prefs=("checklist_hide_completed",), old=("campaign", "Checkliste"),
       needs=("campaign_tools",), active="checklist"),
    _o("checklist_run", "checkliste", "checklist", ("Neue Run-Checkliste", "New run checklist"), "button",
       words="neu run charakter", old=("campaign", "Checkliste"), needs=("campaign_tools",)),
    _o("auto_boss", "bosse", "bosses",
       ("Boss-Guide in bekannten Boss-Gebieten automatisch öffnen", "Open the boss guide in known boss areas"),
       "switch", words="boss kampf automatisch öffnet stört", prefs=("auto_boss",),
       old=("campaign", "Gebietsabschnitte"), needs=("campaign_tools",)),
    _o("boss_visibility", "bosse", "bosses",
       ("Bei Bosskämpfen (vertikale Spielansicht)", "During boss fights (vertical view)"), "segments",
       tip=("Klappt das Runbook im Bosskampf weg oder blendet es aus, damit du freie Sicht hast.",
            "Collapses or hides Runbook during a boss fight so you can see the fight."),
       words="boss stört verdeckt einklappen kampf " + _PANEL_CHOICES, prefs=("boss_fight_visibility",),
       old=("campaign", "Automatische Sichtbarkeit"), active="boss_supported"),
    _o("level", "level", "level", ("Level und XP-Ausbeute anzeigen", "Show level and XP efficiency"), "level",
       words="erfahrung xp level manuell einstellen", prefs=("level_visible",), old=("campaign", "Levelanzeige"),
       needs=("campaign_tools",)),
    _o("timer", "level", "level", ("Speedrun-Timer anzeigen", "Show speedrun timer"), "switch",
       words="speedrun zeit timer stoppuhr", prefs=("timer",), old=("campaign", "Levelanzeige"),
       needs=("timers",)),
    # Endgame ------------------------------------------------------------------------------------------------------
    _o("map_tips", "endgame", "atlas", ("Map-Tipps im Versteck und in der Stadt", "Map tips in the hideout and town"),
       "switch", words="map tipps versteck stadt", prefs=("map_tip_frequency",),
       old=("campaign", "Gebietsabschnitte")),
    _o("hidden_tips", "endgame", "atlas", ("Ausgeblendete Tipps wieder zeigen", "Show hidden tips again"),
       "button", words="tipps zurück wieder weg verschwunden ausgeblendet auge", prefs=("hidden_tips",),
       old=("campaign", "Gebietsabschnitte")),
    _o("map_visibility", "endgame", "atlas", ("In Endgame-Maps", "In Endgame maps"), "segments",
       tip=("Was das Runbook auf einer Map macht, solange das Endgame offen ist.",
            "What Runbook does on a map while the endgame view is open."),
       words="map einklappen verdeckt " + _PANEL_CHOICES, prefs=("endgame_map_visibility",),
       old=("campaign", "Automatische Sichtbarkeit")),
    _o("well", "endgame", "well", ("Angebote lesen und Preise sehen", "Read the offers and see prices"), "goto",
       tip=("Am Brunnen der Seelen liest die Runbook-Taste die drei Angebote, die Preise stehen im Helfer.",
            "At the Well of Souls the Runbook key reads the three offers, the helper shows their prices."),
       words="brunnen well seelen angebote lesen"),
    # Handeln & Preise ---------------------------------------------------------------------------------------------
    _o("price_view", "handeln", "price", ("Preis-Check öffnet als", "Price check opens as"), "choice",
       tip=("So sieht das Fenster aus, das der Preis-Check-Hotkey öffnet.",
            "How the window the price check hotkey opens looks."),
       words="ansicht fenster preisfenster verdikt groß klein", prefs=("item_check_view",),
       old=("price", "Preis-Check-Ansicht")),
    # Variant C or the old range, both in whole numbers to list for (Fabi, 20.12.2026).
    _o("price_style", "handeln", "price", ("Verkaufspreis", "Selling price"), "segments",
       tip=("Im Verdikt: „Schnell weg“ (grün) und „Mit Geduld“ (gelb) als zwei Kacheln nebeneinander oder als "
            "Spanne von–bis. Beide in ganzen Zahlen, die sich so einstellen lassen.", "In Verdict: “Sells fast” "
            "(green) and “With patience” (yellow) as two tiles side by side or as one range. Both in whole numbers "
            "you can list for."),
       words="verkaufspreis spanne von bis schnell weg geduld zwei preise kacheln runden ganze zahlen einstellen "
             "verkaufen",
       prefs=("item_check_price_style",)),
    _o("close_on_leave", "handeln", "price", ("Beim Klick daneben schließen", "Close when clicking outside"),
       "switch", tip=("Ein Klick neben das Fenster, etwa zurück ins Spiel, schließt es. Ohne diese Option "
                      "schließen Escape und ×.", "A click beside the window, for example back into the game, closes "
                      "it. Without this, Escape and × close it."),
       words="preisfenster offen bleibt schließt zu klick daneben", prefs=("item_check_close_on_leave",),
       old=("price", "Fenster")),
    # Off unless switched on: players ran into GGG's trade lock, a third of the checks spent two searches (Fabi,
    # 21.12.2026). poe2_item_actions.EXACT_SEARCHES_PREF.
    _o("exact_searches", "handeln", "price",
       ("Genauere Suchen (verbraucht das Trade-Limit schneller)", "More exact searches (uses up the trade limit faster)"),
       "switch",
       tip=("Zeigt die erste Seite keine Angebote in Exalted oder Divine, sucht der Preis-Check ein zweites Mal "
            "nur nach diesen. Das findet günstige Angebote, die GGG weit hinten listet, kostet aber eine Suche mehr. "
            "Ohne diese Option kostet jeder Preis-Check eine Suche.",
            "When the first page shows no listings in Exalted or Divine, the price check searches a second time for "
            "those only. That finds cheap listings GGG lists far back, but costs one more search. Without this "
            "option every price check costs one search."),
       words="genauer genauere suche suchen zweite exalted divine trade limit sperre gesperrt rate limit preis",
       prefs=("item_check_exact_searches",)),
    _o("price_only", "handeln", "price", ("Nur Preis-Check (ohne HUD)", "Price check only (no HUD)"), "switch",
       tip=("Die Spielansicht bleibt verborgen, der Hotkey öffnet weiter den Preis-Check.",
            "The in-game view stays hidden; the hotkey still opens the price check."),
       words="ohne hud nur preis", prefs=("price_check_only",), old=("price", "Fenster")),
    # Abena_White (Twitch, 20.12.2026): German client, English trade site. Automatic follows the game client's
    # language (poe2_trade_site: the last copied item, else the game's config), not the Runbook's.
    _o("trade_site", "handeln", "price", ("Handelsseite", "Trade site"), "segments",
       tip=("Sprache der Handelsseite, die „Trade ↗“ öffnet. Automatisch nimmt die Sprache deines Spiels.",
            "Language of the trade site “Trade ↗” opens. Automatic uses your game's language."),
       words="handelsseite trade seite website pathofexile sprache deutsch englisch de www browser link handel",
       prefs=("trade_site",)),
    # Streamen & Website -------------------------------------------------------------------------------------------
    _o("website", "streamen", "website",
       ("Lexikon und Builds von buildschmiede.de laden", "Load glossary and builds from buildschmiede.de"),
       "switch", tip=("Neue Builds erscheinen nach dem nächsten Start.", "New builds appear after the next start."),
       words="website lexikon builds online laden", prefs=("website_content",),
       old=("website", "Website-Inhalte"), needs=("campaign_tools",)),
    _o("tooltips", "streamen", "website",
       ("Hervorgehobene Begriffe beim Überfahren erklären", "Explain highlighted terms on hover"), "switch",
       words="tooltip begriffe erklärung maus", prefs=("term_tooltips",), old=("website", "Website-Inhalte"),
       needs=("campaign_tools",)),
    _o("website_status", "streamen", "website", ("Stand", "Status"), "status",
       words="stand aktuell mitgeliefert", old=("website", "Website-Inhalte"), needs=("campaign_tools",)),
    _o("clips", "streamen", "clips", ("Clip-Liste laden", "Load clip list"), "clips",
       words="clips videos boss herunterladen offline", old=("website", "Boss-Clips"), needs=("endgame",)),
    _o("clips_staging", "streamen", "clips", ("Testumgebung verwenden", "Use staging website"), "switch",
       tip=("Lädt die Clips von der Testseite statt von buildschmiede.de. Nur für Tests.",
            "Loads the clips from the staging site instead of buildschmiede.de. For tests only."),
       words="test website staging", prefs=("boss_clips_staging",), old=("website", "Boss-Clips"),
       needs=("endgame", "experimental")),
    _o("obs", "streamen", "obs", ("Browserquelle für OBS", "OBS browser source"), "obs",
       tip=("Diese Adresse in OBS als Browserquelle (1920 × 1080) über das Spiel legen. Preis-Check und Pop-ups "
            "erscheinen dann mit im Stream.", "Add this address as a browser source (1920 × 1080) over the game in "
            "OBS. The price check and pop-ups then show in the stream as well."),
       words="obs stream browserquelle port twitch", needs=("campaign_tools",)),
    # Aussehen -----------------------------------------------------------------------------------------------------
    _o("theme", "aussehen", "design", ("Design", "Design"), "choice", words="farbe design thema theme dunkel",
       prefs=("theme", "beginner_theme"), old=("design", "Themes")),
    _o("font", "aussehen", "design", ("Schriftart", "Font"), "segments",
       tip=("Neutral verwendet die Kampagnenschrift. PoE2 verwendet die Serifenschrift.",
            "Neutral uses the campaign typeface. PoE2 uses the serif typeface."),
       words="schrift font", prefs=("font_style",), old=("design", "Schriftart")),
    _o("screen", "aussehen", "size", ("Bildschirm", "Screen"), "screen", words="auflösung dpi monitor",
       old=("design", "Anzeige")),
    _o("zoom", "aussehen", "size", ("Zoom", "Zoom"), "slider",
       words="groß klein zu groß zu klein schrift größe lesbar", prefs=("scale",), old=("design", "Anzeige")),
    _o("width", "aussehen", "size", ("Breite", "Width"), "slider", words="breit schmal zu groß größe",
       prefs=("width", "top_bar_width"), old=("design", "Anzeige"), when="overlay"),
    _o("height", "aussehen", "size", ("Maximale Höhe", "Maximum height"), "slider",
       tip=("Höher wird das Runbook nie. Längere Inhalte lassen sich darin scrollen.",
            "Runbook never grows taller. Longer content scrolls inside."),
       words="hoch höhe lang zu groß größe", prefs=("campaign_height_limit", "top_bar_height"),
       old=("design", "Anzeige"), when="overlay"),
    _o("transparency", "aussehen", "size", ("Transparenz", "Transparency"), "slider",
       words="durchsichtig transparent sehen dahinter", prefs=("transparency",), old=("design", "Anzeige"),
       when="overlay"),
    _o("desktop_hint", "aussehen", "size", ("Zweitmonitor", "Second monitor"), "note",
       words="fenster kanten ecken", old=("design", "Anzeige"), when="second_monitor"),
    _o("card_background", "aussehen", "colors", ("Kachelhintergrund", "Card background"), "choice",
       words="durchsichtig kacheln hintergrund", prefs=("card_background", "beginner_card_background"),
       old=("design", "Anzeige"), needs=("not_beginner",), when="overlay"),
    _o("card_accents", "aussehen", "colors", ("Abschnittsfarben", "Section colors"), "choice",
       tip=("Jeder Bereich (Kampagne, Build, Nachschlagen, Endgame) bekommt seine eigene Farbe.",
            "Each area (campaign, build, lookup, endgame) gets its own colour."),
       words="farben bunt", prefs=("card_accents",), old=("design", "Anzeige"), needs=("not_beginner",)),
    _o("vivid", "aussehen", "colors", ("Kräftige Abschnittsfarben", "Vivid section colors"), "switch",
       words="farben bunt kräftig blass", prefs=("color_intensity",), old=("design", "Anzeige"),
       needs=("not_beginner",)),
    _o("red_green", "aussehen", "colors", ("Rot-Grün-Schwäche", "Red–green color vision aid"), "switch",
       tip=("Ersetzt Rot und Grün durch gut unterscheidbare Farben.",
            "Replaces red and green with colours that are easy to tell apart."),
       words="farbenblind farbschwäche", prefs=("red_green_aid",), old=("design", "Anzeige")),
    _o("menu_background", "aussehen", "colors", ("Menüleisten-Hintergrund", "Menu background"), "choice",
       words="menü leiste durchsichtig", prefs=("menu_background",), old=("design", "Anzeige"),
       needs=("not_beginner",), when="overlay"),
    _o("solid_background", "aussehen", "colors",
       ("Deckender HUD-Hintergrund (zum Konzentrieren)", "Opaque HUD background (for focus)"), "switch",
       tip=("Fenster und Kacheln werden ganz deckend, das Spiel scheint nicht durch.",
            "Window and cards become fully opaque, the game no longer shows through."),
       words="durchsichtig konzentrieren deckend", prefs=("hud_background",), old=("design", "Anzeige"),
       needs=("not_beginner",), when="overlay"),
    _o("see_through", "aussehen", "colors",
       ("Durchsichtiger Hintergrund (nach Neustart)", "See-through background (after restart)"), "switch",
       words="linux durchsichtig transparent", prefs=("linux_transparent",), old=("design", "Anzeige"),
       needs=("not_beginner", "experimental", "mirror")),
    _o("layout", "aussehen", "place", ("Anordnung der Spielansicht", "In-game view layout"), "layout",
       tip=("Klassisch: ein Fenster neben dem Spiel. Vertikale Symbolleisten: eine flache Leiste oben mittig, Seiten "
            "klappen darunter auf. Zweitmonitor: ein normales Fenster auf dem zweiten Bildschirm.",
            "Classic: one window beside the game. Vertical icon bars: a flat bar at the top centre, pages fold out "
            "below it. Second monitor: a normal window on your second screen."),
       words="zweiter monitor zweitmonitor position wo rand verdeckt inventar leiste vertikal klassisch ausrichtung "
             "oben mittig vertical hud layout", prefs=("hud_layout", "second_monitor_mode"),
       old=("hud", "Anordnung der Spielansicht")),
    _o("bar_edge", "aussehen", "place", ("Position der Symbolleisten", "Icon bar position"), "segments",
       words="symbole leiste position oben unten", prefs=("top_bar_edge",), old=("hud", "Anordnung der Spielansicht"),
       when="vertical"),
    _o("page_height", "aussehen", "place", ("Höhe der Seiten", "Page height"), "segments",
       tip=("Kompakt: Seiten öffnen klein, mehr per „Ausklappen“. Ausgeklappt: gleich in voller Höhe.",
            "Compact: pages open small, more via “Expand”. Expanded: at full height right away."),
       words="seiten höhe kompakt ausgeklappt", prefs=("vertical_page_height",),
       old=("hud", "Anordnung der Spielansicht"), when="vertical"),
    # A player (20.12.2026): the price check stayed over YouTube and Twitch. Off by default since Fabi's test the
    # same day (windows invisible but clickable after a click elsewhere). The Tk thread lays the windows since then
    # (WindowsOverlay._keep_overlays); on by default again only after Fabi's own test.
    _o("overlays_follow_game", "aussehen", "place",
       ("Overlays nur über PoE2 und Runbook", "Overlays only over PoE2 and Runbook"), "switch",
       tip=("Ist ein anderes Programm vorne, etwa der Browser, legt sich das Runbook nicht darüber. Aus: immer "
            "obenauf wie bisher.", "When another program is in front, such as the browser, Runbook does not lie "
            "over it. Off: always on top as before."),
       words="overlay vordergrund oben obenauf immer browser youtube twitch video anderes programm verdeckt "
             "topmost alt tab", prefs=("overlays_follow_game",), active="native"),
    _o("quick", "aussehen", "controls", ("Schnelleinstellungen anzeigen", "Show quick settings"), "switch",
       tip=("Zeigt im HUD eine kleine Leiste mit dem Zahnrad und den Knöpfen darunter.",
            "Shows a small bar in the HUD with the gear and the buttons below."),
       words="schnell symbole zahnrad", prefs=("hud_quick_visible",), old=("hud", "Schnelleinstellungen")),
    *(_o(f"quick:{key}", "aussehen", "controls", (de, en), "switch", words="schnell symbol knopf",
         prefs=("hidden_hud_quick",), old=("hud", "Schnelleinstellungen"), when="quick")
      for key, (de, en, _feature) in HUD_QUICK.items()),
    _o("icon_labels", "aussehen", "controls",
       ("Beschriftungen unter Symbolen anzeigen", "Show labels below in-game icons"), "switch",
       words="symbole text beschriftung", prefs=("hud_icon_labels",), old=("hud", "Bedienung")),
    _o("favorites", "aussehen", "controls",
       ("Favoriten: Sterne und Liste im Nachschlagen", "Favorites: stars and list in Lookup"), "switch",
       words="favoriten sterne", prefs=("favorites_enabled",), old=("hud", "Bedienung")),
    _o("mouse_passthrough", "aussehen", "controls",
       ("Klicks bei gesperrter Spielansicht durchlassen", "Pass mouse input through when locked"), "switch",
       words="maus klicks gesperrt durchlassen", prefs=("mouse_passthrough_when_locked",), old=("hud", "Bedienung"),
       active="native"),
    *(_o(f"tab:{key}", "aussehen", "tabs", (de, en), "switch", words="reiter tab einblenden ausblenden",
         prefs=("hidden_hud_tabs",), old=("hud", "Reiter der Spielansicht"),
         needs=("not_beginner",) + ((feature,) if feature else ()))
      for key, (de, en, feature) in HUD_TABS.items()),
    *(_o(f"search_bar:{key}", "aussehen", "search_bars",
         ("Nachschlagen (immer sichtbar)", "Lookup (always visible)") if key == "lookup" else (de, en), "switch",
         words="suche einblenden ausblenden runbook search show hide suchleiste",
         prefs=("hidden_search_bars", "shown_vertical_search_bars"), old=("hud", "Suchleiste pro Seite"),
         needs=("not_beginner",) + ((feature,) if feature else ()))
      for key, (de, en, feature) in SEARCH_BAR_SECTIONS.items()),
    _o("collapse_hubs", "aussehen", "collapse",
       ("In Städten und Verstecken automatisch einklappen", "Automatically collapse in towns and hideouts"),
       "switch", tip=("Ist die Einstellung aus, ändern Städte und Verstecke die Sichtbarkeit des Runbooks nicht "
                      "automatisch.", "With this off, entering towns or hideouts does not change Runbook’s "
                      "visibility."),
       words="stadt versteck einklappen verdeckt stört zu groß auto hide autohide auto collapse",
       prefs=("collapse_in_hubs",), old=("campaign", "Automatische Sichtbarkeit")),
    _o("hide_hubs", "aussehen", "collapse",
       ("Spielansicht stattdessen ganz ausblenden", "Hide the view completely instead"), "switch",
       words="ausblenden stadt versteck", prefs=("hide_in_hubs",), old=("campaign", "Automatische Sichtbarkeit"),
       active="collapse_hubs"),
    _o("panels", "aussehen", "collapse", ("Bei geöffneten Spielfenstern", "When game panels are open"), "panels",
       tip=("Inventar, Gems oder Passivbaum offen: Das Runbook macht Platz. Braucht Windows-OCR oder X11 mit "
            "Tesseract.", "Inventory, gems or passive tree open: Runbook makes room. Needs Windows OCR or X11 with "
            "Tesseract."),
       words="inventar inventory fenster verdeckt passivbaum stört lagertruhe stash gems " + _PANEL_CHOICES,
       prefs=("collapse_when_panels_open", "game_panel_modes"), old=("campaign", "Automatische Sichtbarkeit")),
    _o("build_panels", "aussehen", "collapse",
       ("Bei passender Build-Guide-Seite sichtbar lassen", "Keep visible beside the matching build guide page"),
       "switch", tip=("Das Gem-Fenster lässt „Fertigkeiten & Supports“ offen, der Passivbaum "
                      "„Passivbaum & Aszendenz“.", "The gem window leaves “Skills & Supports” open, the passive tree "
                      "leaves “Passives & Ascendancy” open."),
       words="gem fenster gems passivbaum passive tree build guide sichtbar ausblenden",
       prefs=("build_guide_panels_visible",), old=("campaign", "Automatische Sichtbarkeit"), active="panels"),
    # Start & Updates ----------------------------------------------------------------------------------------------
    _o("experience", "start", "profile", ("Wie gut kennst du PoE 2?", "How well do you know PoE 2?"), "choice",
       tip=("Hier wählst du, wie viele Werkzeuge und Menüs das Runbook zeigt. Du kannst jederzeit wechseln.",
            "Choose how many tools and menus Runbook shows. You can switch at any time."),
       words="funktionsumfang werkzeuge menüs weniger mehr anfänger neu zu viel erfahrung profil",
       prefs=("experience_level",), old=("general", "Funktionsumfang")),
    _o("language", "start", "profile", ("Sprache", "Language"), "segments",
       tip=("Wählt die Sprache der Menüs und Guide-Texte. In Hybrid bleiben Spielbegriffe auf Englisch.",
            "Choose the language for menus and guides. Hybrid keeps game terms in English."),
       words="sprache englisch deutsch begriffe hybrid", prefs=("language",), old=("general", "Sprache")),
    _o("welcome", "start", "startup", ("Willkommen beim Start anzeigen", "Show welcome at startup"), "switch",
       tip=("Im Willkommensfenster kannst du das Runbook einrichten.", "Use the welcome screen to set up Runbook."),
       words="willkommen start einrichten", prefs=("show_welcome_on_start", "welcome_setup_completed"),
       old=("general", "Beim Start")),
    _o("tutorial", "start", "startup", ("Tutorial beim Start anzeigen", "Show tutorial at startup"), "switch",
       tip=("Das Tutorial zeigt dir Tipps für den Einstieg und die Bedienung.",
            "See tips for getting started and how to use Runbook."),
       words="tutorial tipps einstieg", prefs=("show_tutorial_on_start",), old=("general", "Beim Start")),
    _o("app_menu", "start", "startup", ("Im Anwendungsmenü anzeigen", "Show in application menu"), "switch",
       tip=("Startet diese AppImage aus dem Menü deines Desktops.", "Start this AppImage from the menu of your desktop."),
       words="appimage menü desktop", prefs=("appimage_menu_entry",), old=("general", "Beim Start"),
       needs=("appimage",)),
    _o("open_now", "start", "startup", ("Jetzt öffnen", "Open now"), "buttons",
       words="willkommen tutorial neuerungen neu", old=("general", "Beim Start")),
    _o("client_log", "start", "game", ("Gebietserkennung", "Area detection"), "status",
       tip=("Aus dieser Datei liest das Runbook, in welchem Gebiet du gerade bist. Nur ändern, wenn kein Gebiet "
            "erkannt wird.", "Runbook reads which area you are in from this file. Only change it when no area is "
            "detected."),
       words="client.txt log pfad zonenerkennung erkennung gebiet erkennt nicht client",
       prefs=("client_log_path",), old=("campaign", "Gebietserkennung"), needs=("not_beginner",)),
    _o("game_settings", "start", "game", ("Empfohlene Spieleinstellungen", "Recommended game settings"), "button",
       words="spiel einstellungen empfohlen grafik", old=("campaign", "Seitenkopf")),
    # Keys ---------------------------------------------------------------------------------------------------------
    # Fabi (20.12.2026): a key such as H could not be typed elsewhere. On by default; off, the keys act everywhere.
    _o("hotkeys_follow_game", "tasten", "keys",
       ("Tasten nur in PoE2 und Runbook", "Keys only in PoE2 and Runbook"), "switch",
       tip=("Ist ein anderes Programm vorne, bekommt es die Tasten unverändert, etwa zum Tippen. Aus: Die Tasten "
            "wirken überall.", "When another program is in front, it gets the keys unchanged, for typing say. Off: "
            "the keys act everywhere."),
       words="taste hotkey global überall andere programme browser tippen schreiben buchstabe blockiert geschluckt "
             "kürzel", prefs=("hotkeys_follow_game",), active="native"),
    *_key_options(),
    # Under the Runbook key, which reads the book: the names in the book's column (Fabi, 20.12.2026: off by default,
    # "falls man öfter Probleme halt bei sich hat"). It holds from the next book on.
    _o("runeshape_names", "handeln", "runbook_key", ("Runenbuch: Namen anzeigen (breiter)",
                                                     "Runeshape book: show names (wider)"), "switch",
       tip=("Schreibt neben jeden Preis den Namen der Buchzeile. Hilft, wenn die Preise neben den Zeilen verrutschen. "
            "Gilt ab dem nächsten Öffnen.", "Writes each book row's name beside its price. Helps when the prices slip "
            "beside the rows. Applies from the next time it opens."),
       words="runenbuch runeshape namen zeilen verrutscht breiter spalte preise buch", prefs=("runeshape_names",)),
    _o("game_keys", "tasten", "keys", ("PoE-2-Tastenbelegung", "PoE 2 key bindings"), "button",
       words="spiel tasten belegung poe2 tastatur", old=("hotkeys", "Seitenkopf")),
)
BY_ID = {option.id: option for option in OPTIONS}

# Questions the search offers as chips: each leads to the options that help (the draft's questions; "Bilder fehlen"
# waits for the map pictures from the website).
QUESTIONS = (
    (("Runbook ist zu groß", "Runbook is too big"), ("zoom", "height", "width", "mode", "collapse_hubs"), None),
    (("Preisfenster bleibt offen", "Price window stays open"), ("close_on_leave", "price_view", "price_only"), None),
    (("Taste ändern", "Change a key"), (f"key:{RUNESHAPE_ACTION}", f"key:{ITEM_CHECK_ACTION}",
                                         f"key:{ITEM_FILTER_ACTION}", "key:1"), "tasten"),
    (("Keine Spoiler", "No spoilers"), ("late_acts", "section_presets"), None),
    (("Stört beim Boss", "In the way at bosses"), ("boss_visibility", "auto_boss", "key:7"), None),
    (("Verdeckt das Inventar", "Covers the inventory"), ("panels", "layout", "collapse_hubs"), None),
    (("Zu viel Text", "Too much text"), ("mode", "context_tips", "experience"), None),
    (("Gebiet wird nicht erkannt", "Area not detected"), ("client_log", "game_settings"), None),
    (("Durchsichtiger machen", "More see-through"),
     ("transparency", "card_background", "solid_background", "menu_background"), None),
)
_STOP = {"ist", "mir", "zu", "das", "die", "der", "ein", "eine", "und", "mehr", "soll", "wird", "wie", "ich", "is",
         "the", "to", "a", "an", "too", "it", "my"}


def fold(text):
    """Lower case without accents, ß as ss, umlauts as ae/oe/ue; only letters, digits, + and spaces stay."""
    text = str(text).casefold().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9+]+", " ", text).split())


def page_of(option):
    return PAGES[option.page]


def haystack(option, value=""):
    """Everything the search may find an option by, in both languages: label, tip, group, page, the old place and
    its own words; a key's current text such as Alt+R too."""
    group = G[option.group]
    parts = [*option.label, *(option.tip if len(option.tip) == 2 else ()), group[0], group[1],
             *page_of(option).name, option.words]
    if option.old:
        parts += [OLD_PAGE_NAMES.get(option.old[0], ""), option.old[1]]
    if isinstance(value, str):
        parts.append(value)
    return fold(" ".join(parts))


def search(query, available, values=None, limit=8):
    """(question or None, option ids) for the search field. `available`: the ids that show for this profile,
    `values`: {id: shown value} so a key such as "alt+r" finds its field."""
    values = values or {}
    folded = fold(query)
    if len(folded) < 2:
        return None, []
    words = [word for word in folded.split() if len(word) > 2]
    question = next((item for item in QUESTIONS
                     if len(folded) >= 3 and any(folded in fold(text) for text in item[0])
                     or words and any(all(word in fold(text) for word in words) for text in item[0])), None)
    tokens = [word for word in folded.split() if (len(word) > 1 and word not in _STOP) or "+" in word]
    complete, partial = [], []
    for option in OPTIONS:
        if option.id not in available:
            continue
        hay = haystack(option, values.get(option.id, ""))
        label = fold(" ".join(option.label))
        found = [token for token in tokens if token in hay]
        score = sum(3 if token in label else 1 for token in found)
        entry = (-score, OPTIONS.index(option), option.id)
        if tokens and len(found) == len(tokens):
            complete.append(entry)
        elif tokens and score >= len(tokens):
            partial.append(entry)
    # Options that have every word come first; only without them the draft's looser count decides.
    ids = [ident for ident in (question[1] if question else ()) if ident in available]
    ids += [ident for _, _, ident in sorted(complete or partial) if ident not in ids]
    return question, ids[:limit]


def old_to_new():
    """(old page, old group, new page, new group, label) for every option that had a place before."""
    for option in OPTIONS:
        if option.old:
            yield (OLD_PAGE_NAMES[option.old[0]], option.old[1], PAGES[option.page].name[0], G[option.group][0],
                   option.label[0])
