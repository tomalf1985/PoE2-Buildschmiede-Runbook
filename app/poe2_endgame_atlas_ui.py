"""Compact Tk guide for the bundled Endgame & Atlas data."""

from __future__ import annotations

import json
import math
import time
import tkinter as tk
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from tkinter import ttk
from urllib.parse import quote, urlencode
import webbrowser
from poe2_atlas_tree_ui import AtlasTreePage, AtlasTreeState
from poe2_build_art import build_icon
from poe2_build_import_interface_controls import photo, switch_grid
from poe2_overlay_controls import (FlowRow, RoundBar, RoundedSurface, ScrollArrows, detail_action, detail_variant,
                                   patch_badge)
from poe2_atlas_looks import measure, wrap_lines
from poe2_round_art import disc, disc_icon, progress_ring, round_check
from poe2_overlay_theme_art import mix_color
from poe2_hud_icons import hud_icon
from poe2_language import area_label, display_label, ui_text
from poe2_lexicon import league_guides
from poe2_lexicon_ui import LEAGUE_VISUALS, league_visual
from poe2_map_tips import SUPPLIES, SUPPLY_LABELS, label as supply_label
from poe2_r18_features import PALETTE, TERM_CATALOG, TIERS, hud_check_id, term_aliases, term_key, term_matches
from poe2_regex import LIMIT, query_length
from poe2_ritual_setup_ui import RitualSetupView


ATLAS_TABS = {
    "progression": (("Atlas-Fortschritt", "Atlas-Fortschritt", "Atlas Progression"), "atlas_progression"),
    "quests": (("Atlas-Quests", "Atlas-Quests", "Atlas quests"), "atlas_quests"),
    # The tree tab opens what is now the Atlas planner, so it carries its name (Fabi, 18.12.2026).
    "tree": (("Atlas-Planer", "Atlas-Planer", "Atlas planner"), "atlas_tree"),
    # The chosen farming strategy with its tablets takes the Map Device's place (Fabi, 20.12.2026; poe2_farm_page).
    "farm": (("Farm", "Farm", "Farm"), "endgame"),
}
# Fabi, 20.12.2026: the planner's tab keeps "Atlas-Planer" also in the narrow HUD where it fits; the tiny forms stand
# in only where the short ones do not fit in one row (English at 400 px: "Planner").
ATLAS_SHORT_TABS = {"progression": ("Fortschritt", "Fortschritt", "Progression"),
                    "quests": ("Quests", "Quests", "Quests"),
                    "tree": ("Atlas-Planer", "Atlas-Planer", "Atlas planner"),
                    "farm": ("Farm", "Farm", "Farm")}
ATLAS_TINY_TABS = {"tree": ("Planer", "Planer", "Planner")}
# The tier path names where each Waystone stage leads.
STAGE_GOALS = {
    "early": ("Wegbereiter-Festung", "Precursor Fortress", "Precursor Fortress"),
    "mid": ("Brennender Monolith", "Burning Monolith", "Burning Monolith"),
    "late": ("Turm des Ursprungs", "Origin Tower", "Origin Tower"),
}
PROGRESSION_QUEST_ANCHORS = ("atlas-precursors.start", "atlas-precursors.western", "atlas-precursors.patriarch")
# Checkpoint targets as a short value and what it refers to; the full sentence stays the fallback.
METRIC_SUMMARIES = {
    "75% each before tougher rolls": ("75 %", ("je Element, vor härteren Mods", "je Element, vor härteren Mods",
                                               "each, before tougher mods")),
    "75% each; spare resists for map penalties": ("75 %", ("je Element, mit Reserve für Kartenabzüge",
                                                           "je Element, mit Reserve für Map-Abzüge",
                                                           "each, with spare for map penalties")),
    "75% each; audit penetration and −max res": ("75 %", ("je Element, Durchdringung und −Maximum einrechnen",
                                                          "je Element, Penetration und −Max Res einrechnen",
                                                          "each, count penetration and −max res")),
    "Aim for 0% or better as a gearing target.": ("≥ 0 %", ("als Ausrüstungsziel", "als Gearing-Ziel",
                                                            "as a gearing target")),
    "Aim for +30% or better as a gearing target.": ("≥ +30 %", ("als Ausrüstungsziel", "als Gearing-Ziel",
                                                                "as a gearing target")),
    "Aim for +50% while gearing and work towards 75%.": ("+50 % → 75 %", ("beim Ausrüsten, dann ausbauen",
                                                                          "beim Gear-Ausbau, dann ausbauen",
                                                                          "while gearing, then build up")),
}
LOOT_FILTER_CAPTION = ("Stufe für diese Karten", "Stufe für diese Maps", "tier for these maps")
# The tiles name a target in a word beside its value, the full name and what it refers to on hover (Fabi, 18.12.2026:
# less text on the page, as on the Atlas tree).
METRIC_NAMES = {
    "Elemental Res": ("Elementar", "Elemental Res", "Elemental Res"),
    "Chaos Res": ("Chaos", "Chaos Res", "Chaos Res"),
    "Loot Filter Stage": ("Beutefilter", "Loot Filter", "Loot filter"),
}
PROGRESSION_TOPICS = (
    ("entry", "Einstieg", "Getting started", "success"),
    # Short enough for a third of a narrow reader: "Fortgeschrittene" broke inside the word at 380 px.
    ("advanced", "Für Erfahrene", "Experienced", "advanced"),
    ("supplies", "Vorräte", "Supplies", "info"),
)
PROGRESSION_ANCHORS = {"early": "atlas-plan-early", "mid": "atlas-plan-mid", "late": "atlas-plan-end"}
WAYSTONE_ART = "topics/waystones.webp"
TABLET_ART = "atlas/tablet-generic.webp"
# Game art instead of drawn signs on the four tabs (Fabi, 18.12.2026: "bessere Icons, die wir recyceln können"): the
# Waystone, a quest book, the Atlas tree's own button emblem from the game (AtlasButtonMain, Fabi: "hier ist das Icon
# aus dem Originalspiel") and a Precursor Tablet for the Farm with its tablets.
ATLAS_TAB_ART = {"progression": WAYSTONE_ART, "quests": "topics/book-of-specialisation.webp",
                 "tree": "topics/atlas-tree-button.png", "farm": TABLET_ART}
# The Tablets tab went into the Map Device (design D, 18.12.2026), the Map Device into the Farm (20.12.2026): old links,
# favourites and preferences go there.
ATLAS_TAB_ALIASES = {"tablets": "farm", "device": "farm"}
# White, yellow and red Waystone tiers from the Website Atlas guide.
TIER_COLORS = {"early": "#ebecef", "mid": "#ecd474", "late": "#f39a96"}
TABLET_ART_ROOT = "market/modules/site/images/topics"
QUEST_GROUPS = (
    ("main", "Hauptquest", "Main quest"),
    ("master", "Meister", "Masters"),
    ("mechanic", "Liga-Mechaniken", "League mechanics"),
)
TABLET_TONE = "#c5b49b"
QUEST_ART = {
    "abyss": "atlas/abyss.webp",
    "breach": "topics/breach.webp",
    "delirium": "atlas/delirium.webp",
    "expedition": "atlas/expedition.webp",
    "ritual": "topics/ritual.webp",
    "atziri": "atlas/atziris-temple.webp",
}
MASTER_QUEST_ICONS = {
    "atlas-doryani": ("#e5877f", "atlas_master_science"),
    "atlas-hilda": ("#8bb8ef", "atlas_master_hunt"),
    "atlas-jado": ("#e5c779", "atlas_master_spycraft"),
}
# The masters' faces from the game's NPC portraits (Fabi, 18.12.2026): NPCPortraits DoryaniHelmet, Hilda and Jado
# of the 1.0 client, cut to the head (tools/add_topic_art.py).
MASTER_QUEST_ART = {
    "atlas-doryani": "topics/masters/doryani.png",
    "atlas-hilda": "topics/masters/hilda.png",
    "atlas-jado": "topics/masters/jado.png",
}
DETAIL_LINE_LIMIT = 5
# A rebuilt page stays covered until Tk has arranged it, at the latest after this time.
# Freshly created native buttons show the system face colour until Tk draws them.
ATLAS_COVER_LIMIT_MS = 600
ATLAS_COVER_POLL_MS = 20
ATLAS_GLOSSARY_REFS = {
    term_key(name): ident
    for ident, names in (
        ("website.abyssal-depths-troves", ("Abyssal Depths", "Abgründige Tiefen", "Abgründigen Tiefen")),
        ("equipment.precursor_tablet", ("Tablet", "Tablets")),
        ("website.irradiated", ("Irradiated Tablet", "Irradiated Tablets", "Bestrahlte Tafel", "Bestrahlte Tafeln")),
        ("website.ritual", ("Ritual-Altar", "Ritual-Altäre", "Ritual-Altären", "Ritualaltar", "Ritualaltäre",
                            "Ritualaltären", "Ritual Altar", "Ritual Altars", "Ritual-Atlas", "Ritual Atlas",
                            "Ritual-Atlaspunkte", "Ritual Atlas points", "Ritual-Atlasfertigkeit",
                            "Ritual Atlas passive", "Rituals", "Rituale", "Ritualen")),
        ("website.arbiter-of-ash-lineage", ("Arbiter of Ash", "Richter der Asche")),
        ("website.arbiter-of-divinity-lineage", ("Arbiter of Divinity", "Richter der Göttlichkeit")),
        ("website.the-burning-monolith", ("Brennender Monolith", "Brennenden Monolithen")),
        ("boss.immured-fury", ("Immured Fury", "Fleischgewordener Zorn", "Fleischgewordenen Zorn")),
    )
    for name in names
}
RITUAL_STRATEGY_REFS = {
    **ATLAS_GLOSSARY_REFS,
    **{term_key(name): ident for ident, names in (
        ("atlas.ritual-reroll", ("Neuwurf", "Neuwürfe", "Neuwürfen", "zusätzliche Neuwürfe", "zusätzlichen Neuwürfen",
                                "günstigere Neuwürfe", "günstigeren Neuwürfen", "Neuwurfkosten", "neu würfeln",
                                "Reroll", "Rerolls", "extra rerolls", "extra-reroll", "Extra-Rerolls", "additional rerolls",
                                "cheaper rerolls", "günstigeren Rerolls", "reduced reroll cost", "reroll cost",
                                "Reroll-Kosten", "rerolling")),
        ("atlas.ritual-deferral", ("Aufbewahren", "aufbewahrst", "aufbewahrt", "günstigeres Aufbewahren", "Aufbewahrungskosten",
                                  "Defer", "Deferral", "Deferring", "cheaper deferral", "cheaper deferrals",
                                  "deferrals", "cheaper deferring", "cheaper defer", "defer cost", "günstigerem Aufbewahren",
                                  "günstigerem Defer", "Bewahre es auf")),
        ("atlas.ritual-omen", ("Omen", "Omens")),
        ("atlas.rite-of-the-nameless", ("Ritus", "Rite", "Ritus-Vorschau", "Rite preview")),
    ) for name in names},
}
# Endgame's names also cover quest objects that have no published article of their own.
ATLAS_TERM_ROLES = {
    term_key(name): role
    for role, names in (
        ("success", ("Abyssal Depths", "Abgründige Tiefen", "Abgründigen Tiefen")),
        ("blue", ("Ziggurat Refuge", "Zikkurat-Zuflucht", "Map Device", "Kartenapparat",
                  "Precursor Tower", "Wegbereiter-Turm", "Precursor Fortress", "Wegbereiter-Festung",
                  "Ancient Gateway", "Uralte Pforte", "Origin Tower", "Turm des Ursprungs",
                  "Patriarch Halls", "Hallen des Patriarchen", "Matriarch Halls", "Hallen der Matriarchin",
                  "Corrupted Nexus", "Verderbter Nexus", "Verderbten Nexus",
                  "Ancient Curiosity", "Uralte Kuriosität", "Genesis Tree", "Genesisbaum",
                  "Monastery of the Keepers", "Kloster der Hüter", "Doryani", "Doryanis", "Doryani's",
                  "Ailith", "Jado")),
        ("gold", ("Arbiter of Ash", "Richter der Asche", "Arbiter of Divinity", "Richter der Göttlichkeit",
                  "Immured Fury",
                  "Fleischgewordener Zorn", "Fleischgewordenen Zorn")),
        ("quest", ("Origin Spark", "Funke des Ursprungs", "Funken des Ursprungs",
                   "Origin Cradle", "Wiege des Ursprungs", "Origin Core", "Kern des Ursprungs",
                   "Wombgift", "Fruchtkeim")),
    )
    for name in names
}
ATLAS_LEAGUE_NAMES = {
    "ritual": ("Ritual", "Rituals", "Rituale", "Ritualen", "Ritualgaben",
               "Ritualaltar", "Ritualaltäre", "Ritualaltären", "Ritualtribut",
               "Ritual Tablet", "Ritual Tablets", "Ritual Precursor Tablet", "Ritual-Tafel", "Ritual-Tafeln",
               "Ritualtafel", "Ritualtafeln", "Ritual-Altar", "Ritual-Altäre", "Ritual-Altären",
               "Ritual Altar", "Ritual Altars", "Ritual Atlas", "Ritual-Atlas", "Ritual-Atlaspunkte",
               "Ritual Atlas points", "Ritual Atlas passive", "Ritual-Atlasfertigkeit"),
    "abyss": ("Abyss", "Abysses", "Abgrund", "Abgründe", "Abgründen",
              "Abyssal Depths", "Abgründige Tiefen", "Abgründigen Tiefen", "Abyss Tablet", "Abyss Tablets",
              "Abgrund-Tafel", "Abgrund-Tafeln", "Abgrundtafel", "Abgrundtafeln"),
    "breach": ("Breach", "Breaches", "Riss", "Risse", "Rissen", "Risses"),
    "delirium": ("Delirium", "Delirious", "Deliriumspiegel", "Deliriumspiegels",
                 "deliriöse", "deliriösen"),
    "expedition": ("Expedition", "Expeditionen", "Expeditions"),
    "azmeri-spirit": ("Azmeri Spirit", "Azmeri Spirits", "Azmeri-Geist", "Azmeri-Geister"),
    "atziri": ("Atziri's Temple", "Temple of Atziri", "Atziris Tempel", "Tempel von Atziri"),
}
ATLAS_LEAGUE_ROLES = {term_key(name): f"league-{slug}"
                      for slug, names in ATLAS_LEAGUE_NAMES.items() for name in names}
ATLAS_LEAGUE_COLORS = {f"league-{slug}": LEAGUE_VISUALS[slug][0] for slug in ATLAS_LEAGUE_NAMES}


def league_role(entry):
    """League color role of a league article, so a longer name of it ("Abyss Pits") keeps the league color."""
    slug = league_guides().get(entry.get("id"), {}).get("slug")
    return f"league-{slug}" if slug in ATLAS_LEAGUE_NAMES else None


@lru_cache(maxsize=3)
def atlas_term_roles(language):
    return {**{name: TERM_CATALOG[ident]["role"] for name, ident in term_aliases(language).items()},
            **ATLAS_TERM_ROLES}


# The rows of an open quest step: what it names, how it is labelled (de, hybrid, en).
QUEST_FACT_LABELS = {"where": ("Wo", "Wo", "Where"), "reward": ("Belohnung", "Belohnung", "Reward")}
QUEST_TIP_LABELS = {"tip": ("Tipp", "Tipp", "Tip"), "warn": ("Achtung", "Achtung", "Watch out")}
QUEST_OPEN_LABEL = ("Offen", "Offen", "Open")
# A quest step's "image" names a PNG or GIF in this folder next to the app; an empty name shows nothing.
QUEST_IMAGE_DIR = "quest-images"
QUEST_IMAGE_HEIGHT = 220
FARM_STRATEGY_ART = {
    "sustain": (WAYSTONE_ART, "atlas_progression"),
    "xp": (TABLET_ART, "atlas_tablets"),
    "jackpot": ("atlas/tablet-overseer.webp", "atlas_tablets"),
    "ritual-farming": ("topics/ritual.webp", "ritual"),
}
# Only facts the Atlas data states: shared map, uses, empty slots and Irradiation.
TABLET_RULES_TITLE = ("So greifen die Tafeln ineinander", "So greifen die Tablets ineinander",
                      "How Tablets work together")
TABLET_RULES = (
    ("Alle eingelegten Tafeln wirken auf dieselbe Karte. Jede bringt ihre eigenen Affixe mit.",
     "Alle eingelegten Tablets wirken auf dieselbe Map. Jedes bringt seine eigenen Affixe mit.",
     "Every placed Tablet affects the same map and brings its own affixes."),
    ("Gleiche Tafeln bündeln eine Mechanik. Eine andere Tafel im freien Platz bringt eine zweite Ertragsquelle.",
     "Gleiche Tablets bündeln eine Mechanik. Ein anderes Tablet im freien Slot bringt eine zweite Ertragsquelle.",
     "Matching Tablets stack one mechanic. A different Tablet in a free slot adds a second source of rewards."),
    ("Eine Quelle für Bestrahlung gibt +1 Monsterstufe. Weitere Bestrahlte Tafeln lohnen sich für ihre Affixe.",
     "Eine Irradiation-Quelle gibt +1 Monster Level. Weitere Irradiated Tablets lohnen sich für ihre Affixe.",
     "One source of Irradiation gives +1 monster level. Extra Irradiated Tablets are worth it for their affixes."),
    ("Jede eingelegte Tafel verbraucht beim Öffnen der Karte normalerweise eine Nutzung.",
     "Jedes eingelegte Tablet verbraucht beim Öffnen der Map normalerweise eine Nutzung.",
     "Each placed Tablet normally spends one use when the map opens."),
    ("Jeder leere Platz trägt zu zufälligen Liga-Begegnungen bei, auch ein gesperrter.",
     "Jeder leere Slot trägt zu zufälligem League-Content bei, auch ein gesperrter.",
     "Each empty slot, including a locked one, adds to random league content."),
)

# Where to go first in the Atlas, proposal B of the draft "Wohin zuerst im Atlas?" (Fabi, 20.12.2026: "schön
# minimalistisch"): under the tier bar a path of round pictures, a switch Softcore Trade / SSF and below it only the
# step of now. Texts as (de, hybrid, en): de takes the German client names, hybrid the English ones.
PATH_STEPS = ("tower", "master", "fortress", "leagues")
# SSF may play the league mechanic of an item it needs before the first Atlas Master point.
PATH_ORDER = {"trade": PATH_STEPS, "ssf": ("tower", "leagues", "master", "fortress")}
PATH_MODE_PREFERENCE = "atlas_path_mode"
# The league mechanics become the step of now once this Fortress boss fell: "ash" (Arbiter of Ash, T6–T10) as in the
# draft, or "divinity" (Arbiter of Divinity, T11–T15). Still open in the draft; one word to change.
LEAGUES_AFTER = "ash"
# Fabi's picture of the Precursor Fortress (20.12.2026), a round tower in the forest, in the topic pack.
FORTRESS_ART = "topics/precursor-fortress.webp"
# The first tower shows the Waystone of Doryani's first step, the Atlas Masters Hilda, the league mechanics Breach.
PATH_ART = {"tower": WAYSTONE_ART, "master": MASTER_QUEST_ART["atlas-hilda"], "fortress": FORTRESS_ART,
            "leagues": QUEST_ART["breach"]}
PATH_GLYPHS = {"tower": "atlas_progression", "master": "atlas_master_hunt", "fortress": "boss",
               "leagues": "atlas_quests"}
# Big enough to read on Fabi's 4K screen (the HUD scales it with px).
PATH_ICON_SIZE = 42
PATH_HEADING = ("Wohin zuerst?", "Wohin zuerst?", "Where to first?")
PATH_MODES = {"trade": ("Softcore-Trade", "Softcore Trade", "Softcore Trade"), "ssf": ("SSF", "SSF", "SSF")}
# What the line under the path calls the step it shows.
PATH_STATES = {"now": ("Jetzt", "Jetzt", "Now"), "done": ("Erledigt", "Erledigt", "Done"),
               "open": ("Nebenbei", "Nebenbei", "Alongside"), "later": ("Danach", "Danach", "Later")}
PATH_TEXT = {
    "tower": {
        "short": ("Erster Turm", "Erster Tower", "First Tower"),
        "title": ("Doryanis Wegstein und erster Wegbereiter-Turm", "Doryanis Waystone und erster Precursor Tower",
                  "Doryani’s Waystone and the first Precursor Tower"),
        "note": ("Das machst du immer zuerst. Die Schritte stehen unter „Nächste Atlasaufgabe“.",
                 "Das machst du immer zuerst. Die Schritte stehen unter „Nächste Atlasaufgabe“.",
                 "Always first. The steps are under “Next Atlas quest”."),
    },
    "master": {
        "short": ("Atlasmeister", "Atlas Master", "Atlas Master"),
        "title": ("Ersten Atlasmeister-Punkt holen", "Ersten Punkt bei einem Atlas Master holen",
                  "Earn your first Atlas Master point"),
        # Not verified that Hilda is usually closest (draft question 3): so only "usually", and any master works.
        "note": ("Meist Hilda, aber jeder Meister geht.", "Meist Hilda, aber jeder Atlas Master geht.",
                 "Usually Hilda, but any Atlas Master works."),
    },
    "fortress": {
        "short": ("Festung", "Fortress", "Fortress"),
        "title": ("Wegbereiter-Festung und ihre Bosse", "Precursor Fortress und ihre Bosse",
                  "The Precursor Fortress and its bosses"),
        "note": ("Karten in der Festung geben Atlaspunkte.", "Maps in der Fortress geben Atlas Points.",
                 "Maps in the Fortress give Atlas points."),
    },
    "leagues": {
        "short": ("Liga-Mechaniken", "Liga-Mechaniken", "League mechanics"),
        "title": ("Liga-Mechaniken nach Interesse", "Liga-Mechaniken nach Interesse", "League mechanics you like"),
        "note": ("Du musst nicht alle freischalten. Mach nur die Quests, die dich interessieren.",
                 "Du musst nicht alle freischalten. Mach nur die Quests, die dich interessieren.",
                 "You don’t need all of them. Only do the quests you care about."),
    },
}
# The league step in SSF while it comes before the Atlas Master.
PATH_SSF_LEAGUE = {
    "short": ("Liga für dein Item", "Liga für dein Item", "League for your item"),
    "title": ("Liga für dein Item", "Liga für dein Item", "League for your item"),
    "note": ("Brauchst du ein bestimmtes Item, kannst du zuerst die passende Liga-Mechanik spielen.",
             "Brauchst du ein bestimmtes Item, kannst du zuerst die passende Liga-Mechanik spielen.",
             "Need a specific item? You can play the matching league mechanic first."),
}
# Chips under the step: the Atlas Masters (Hilda first), the Fortress bosses with their tier and the league
# mechanics; each opens its questline, a finished one shows a check.
PATH_MASTERS = ("atlas-hilda", "atlas-doryani", "atlas-jado")
PATH_BOSSES = (("atlas-precursors.ash", "T6–T10"), ("atlas-precursors.divinity", "T11–T15"))
PATH_LEAGUES = {
    "atlas-delirium": ("Delirium", "Delirium", "Delirium"),
    "atlas-ritual": ("Ritual", "Ritual", "Ritual"),
    "atlas-breach": ("Riss", "Breach", "Breach"),
    "atlas-abyss": ("Abgrund", "Abyss", "Abyss"),
    "atlas-expedition": ("Expedition", "Expedition", "Expedition"),
    "atlas-temple": ("Tempel", "Temple", "Temple"),
}
# The tier's resistance and loot filter targets as a folded tip (Fabi, 20.12.2026: "ein Tipp, den man dann ausblenden
# kann, wenn man einmal gelesen hat ... was eben dann Platz spart für die Questreihen"). "Verstanden" hides it for good
# in the profile's hidden_tips, as the crossed-out eye hides the Well helper (poe2_well_endgame_view); one tip per tier,
# whose targets differ. The options' "Ausgeblendete Tipps wieder zeigen" and the page's "Tipp zeigen" bring it back.
TARGET_TIP = "atlas.targets.{stage}"
TARGET_TIP_TITLE = ("Tipp · Widerstände und Beutefilter", "Tipp · Resists und Loot Filter",
                    "Tip · Resistances and loot filter")
TIP_UNDERSTOOD = ("Verstanden", "Verstanden", "Got it")
TIP_SHOW = ("Tipp zeigen", "Tipp zeigen", "Show tip")


def atlas_path(stage_index, mode="trade", progress=None):
    """The path for a tier (0–2) and Softcore Trade or SSF: (order of the steps, state of each step, step of now).

    progress says what the checklist knows as done: tower, master, ash and divinity; a higher tier counts the earlier
    steps as done. A state is now, done, open (goes on alongside) or later.
    """
    progress = progress or {}
    order = PATH_ORDER.get(mode, PATH_STEPS)
    divinity = bool(progress.get("divinity"))
    ash = bool(progress.get("ash")) or divinity or stage_index >= 2
    # The Arbiter of Ash waits behind the first tower.
    tower = bool(progress.get("tower")) or ash or stage_index >= 1
    master = bool(progress.get("master")) or stage_index >= 1
    through = divinity if LEAGUES_AFTER == "divinity" else ash
    if not tower:
        now = "tower"
    elif not master:
        now = "leagues" if mode == "ssf" else "master"
    elif not through:
        now = "fortress"
    else:
        now = "leagues"
    done = {"tower": tower, "master": master, "fortress": divinity, "leagues": False}
    states = {}
    for step in order:
        if step == now:
            states[step] = "now"
        elif done[step]:
            states[step] = "done"
        elif (step == "fortress" and ash) or (step == "leagues" and mode == "ssf" and tower):
            states[step] = "open"
        else:
            states[step] = "later"
    return order, states, now


def path_text(step, field, language, mode="trade", states=None):
    """A text of a path step: short (under its picture), title or note. SSF names the league step after the item it
    needs while that step comes before the Atlas Master."""
    texts = PATH_TEXT[step]
    if step == "leagues" and mode == "ssf" and (states or {}).get("master") != "done":
        texts = PATH_SSF_LEAGUE
    return display_label(texts[field], language)


def atlas_text(data, value, language):
    return data.get("localized_text", {}).get(language, {}).get(value, value)


class EndgamePanel(tk.Frame):
    def __init__(self, parent, path: Path, palette: dict, ui_font: str, title_font: str,
                 make_font=None, on_view_change=None, fit_height=None,
                 get_language=None, on_check=None, term_tips=None, scale_pixels=None, *,
                 embedded_navigation=True, on_tab_select=None,
                 make_card=None, card_fill=None, set_card_colors=None, layout_delay=None,
                 allow_experimental=None):
        super().__init__(parent, bg=palette["bg"], bd=0, highlightthickness=0)
        self.path = path
        self.palette = palette
        self.ui_font = ui_font
        self.title_font = title_font
        self.make_font = make_font or (lambda family, points, weight="normal": (family, points, weight))
        self.make_card = make_card or RoundedSurface
        self.card_fill = card_fill or (lambda color: color)
        self.set_card_colors = set_card_colors or RoundedSurface.set_colors
        self.px = scale_pixels or int
        self.embedded_navigation = embedded_navigation
        self.on_tab_select = on_tab_select or (lambda tab: self._set("tab", tab))
        self.tab_colors = {}
        self.color_headings = True
        self.tint_sections = True
        self.roomy = False
        # The vertical HUD is low: tabs and tier cards there keep their icon and caption beside the label.
        self.flat_tiles = lambda: False
        self.card_border = 0
        self.fit_job = None
        self.layout_delay = layout_delay or (lambda: 0)
        self.layout_pending = 0
        self.cover = None
        self.cover_job = None
        self.cover_deadline = 0
        self.cover_signature = None
        self.cover_stable = 0
        self.scroll_target_job = None
        self.keep_top_job = None
        self.copy_feedback_jobs = {}
        self.on_view_change = on_view_change
        self.fit_height = fit_height
        self.get_language = get_language or (lambda: "hybrid")
        self.allow_experimental = allow_experimental or (lambda: False)
        self.on_check = on_check
        self.term_tips = term_tips
        self.term_colors = {**PALETTE, "blue": palette["info"], "info": palette["info"],
                            "gold": palette["gold"], "success": palette["success"], **ATLAS_LEAGUE_COLORS}
        self.term_underlines_enabled = bool(term_tips and term_tips.enabled)
        self.reader_decoration_job = None
        self.term_strokes = []
        self.detail_gutters = []
        self.checklist = None
        self.rendered_language = None
        self.rendered_tab = None
        self.mode = "veteran"
        self.detail_overrides = {}
        self.variant_heading_width = 0
        self.variant_content_width = None
        self.variant_resize_job = None
        # The HUD opens the Atlas tree as the Atlas home (Fabi, 18.12.2026); the panel alone starts with progression.
        self.tab = "progression"
        self.encounter = None
        self.stage_index = 0
        self.progression_topic = "entry"
        # The supply advisor (map tips, variant 1): what runs out, and the source of the tips with map names and
        # the way to a map's card, given by the HUD.
        self.supply = ""
        self.map_tips_source = lambda: None
        self.map_title = lambda map_id: map_id
        self.open_map = None
        self.open_term = None  # opens a Lexicon entry by its id
        # The progression page starts folded, also after a restart: the next quest and the sections open on a click
        # (Fabi, 18.12.2026: the page looked bloated).
        self.progression_quest_open = False
        self.progression_quest_card = None
        # Where to go first (proposal B): the step a click on the path shows, as (tier, step), and whether the tier's
        # targets tip is open; both start anew with the HUD, folded. The HUD hands in its preferences as (get, save)
        # for the Trade/SSF choice and the hidden tips; the panel alone keeps them in memory.
        self.path_shown = None
        self.path_now = None
        self.path_buttons = []
        self.path_mode_buttons = {}
        self.target_tip_open = False
        self.target_tip_card = None
        self.tip_show_button = None
        self.tip_understood_button = None
        self.preferences = None
        self.local_preferences = {}
        self.guide_sections = {}
        self.guide_section_index = ""
        self.quest_index = 0
        self.quest_chooser = True
        self.quest_step = ""
        self.quest_jump = False
        self.quest_from_menu = False
        self.quest_category_state = {}
        self.quest_steps = {}
        self.quest_choices = []
        self.quest_detail_index = ""
        self.tab_buttons = []
        self.tab_layout = None
        self.tab_text_widths = {}
        self.progression_cards = []
        self.quest_categories = {}
        self.card_grids = []
        self.detail_backgrounds = {}
        # Detail blocks without a painted line background: the colour-key HUD shades them from behind.
        self.detail_surfaces = {}
        # Text insets of the open detail block, how deep blocks nest and the tags of the innermost one.
        self.detail_inset = 0
        self.detail_right = 0
        self.detail_depth = 0
        self.detail_tag_names = None
        self.tablet_goal_index = ""
        self.reader_surface = self.palette["bg"]
        self.quest_preview = None
        # Quest step pictures by (path, mtime) and scaled copies by (path, mtime, factor).
        self.quest_image_cache = {}
        self.slot_index = 0
        self.build_index = 0
        self.layer_index = 0
        self.craft_view = "steps"
        self.preset_index = None
        self.ritual_setup = RitualSetupView()
        # The Atlas skill tree page: its state outlives renders; the HUD hands in where the own tree is stored
        # (load, save), how the Atlas planner window opens and the set of views the wheel zooms.
        self.atlas_tree_state = None
        self.atlas_tree_page = None
        self.atlas_tree_store = None
        self.open_atlas_planner = None
        self.wheel_zoom_views = None
        # The Farm page (poe2_farm_page): its last render, the base its affix list shows, whether its tablets are
        # unfolded and whether the card is folded by hand (None: folded in a map, open elsewhere).
        self.farm_page = None
        self.device_explore = ""
        self.farm_tablets_open = False
        self.farm_folded = None
        # The steps folded by hand, the tablets' budget picked below them ("" for the strategy's own) and whether
        # the next render goes to the unfolded Tablets (Fabi, 21.12.2026).
        self.farm_steps_folded = set()
        self.farm_budget = ""
        self.farm_tablets_jump = False
        self.stage_cards = []
        self.metric_frame = None
        self.deferred_switch = None
        self.page = 0
        self.focus_title = None
        self.lower_tiers = False
        self.details = False
        self.farming_open = False
        self.data = None
        self.rendered_mode = None
        self.default_compact = True
        self.rendered_compact = None
        self._build_ui()

    def _build_ui(self):
        px = self.px
        # Design C: the tabs stand in one round bar; only the chosen tab shows its own gold edge.
        self.nav = RoundBar(self, bg=self.palette["bg"], fill=self.palette["bg"], border=self.palette["edge"],
                            radius=px(16), pad=px(3))
        self.nav.columnconfigure(tuple(range(len(ATLAS_TABS))), weight=1, uniform="atlas-tabs")
        if self.embedded_navigation:
            self.nav.pack(fill="x", pady=(0, self.block_gap))
        self.selectors = tk.Frame(self, bg=self.palette["bg"])
        self.controls = tk.Frame(self, bg=self.palette["bg"])
        self.controls.columnconfigure(0, weight=1)
        self.controls.pack(side="bottom", fill="x", pady=(0, px(5)))
        self.control_buttons = FlowRow(self.controls, bg=self.palette["bg"], gap=self.tile_gap)
        self.control_buttons.grid(row=0, column=0, sticky="nsew")
        display = tk.Frame(self, bg=self.palette["bg"])
        display.pack(fill="both", expand=True)
        # Two distances only: blocks stand one block gap apart, tiles in a grid one tile gap.
        # Every line ends with the block gap, so the next block needs no space of its own.
        self.text = tk.Text(
            display, bg=self.palette["bg"], fg=self.palette["text"], font=self.make_font(self.ui_font, 10),
            relief="flat", bd=0, highlightthickness=0, takefocus=False, wrap="word",
            width=1, height=1, padx=0, pady=0, spacing1=0, spacing2=px(2), spacing3=self.block_gap,
            cursor="arrow",
        )
        # A heading introduces what follows it.
        self.text.tag_configure("heading", foreground=self.palette["gold"],
                                font=self.make_font(self.title_font, 12, "bold"),
                                spacing1=0, spacing3=self.tile_gap)
        self.text.tag_configure("variant-heading", tabstyle="wordprocessor")
        self.text.tag_configure("value", foreground=self.palette["info"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("muted", foreground=self.palette["muted"], font=self.make_font(self.ui_font, 9))
        self.text.tag_configure("warning", foreground=self.palette["danger"])
        self.text.tag_configure("response", foreground=self.palette["success"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("decision", foreground=self.palette["gold"], font=self.make_font(self.ui_font, 10, "bold"))
        self.text.tag_configure("atlas-card-line", lmargin1=px(7), lmargin2=px(7), rmargin=px(5),
                                spacing1=px(3), spacing3=px(5))
        self.text.tag_configure("list", lmargin2=px(17))
        self.text.tag_configure("task", lmargin2=px(17))
        self.text.tag_configure("quest-step", lmargin1=px(27), lmargin2=px(27))
        # The progress line labels the steps below it.
        self.text.tag_configure("quest-meta", lmargin1=px(10), lmargin2=px(10), rmargin=px(10),
                                spacing1=0, spacing3=self.tile_gap, font=self.make_font(self.ui_font, 9))
        self.text.tag_configure("atlas-term", underline=False)
        if self.term_tips:
            self.text.lexicon_at_point = self._lexicon_at
            self.term_tips.register(self.text)
        for kind, color in self.term_colors.items():
            self.text.tag_configure("item_" + kind, foreground=color)
        self.text.bindtags((str(self.text), str(self.winfo_toplevel()), "all"))
        self.text.tag_configure("card-grid", spacing1=0)
        # Closes a detail block: its padding stays on the surface, the block gap follows outside it.
        self.text.tag_configure("block-gap", spacing1=0, spacing2=0)
        # "attached" and "gap-after" are raised above every block tag where used:
        # a card and the content it opens, a closing note.
        self._configure_gaps()
        self.text.tag_configure("atlas-query", font=self.make_font("Consolas", 9, "bold"))
        self.text.tag_configure("atlas-affix-title", font=self.make_font(self.ui_font, 10, "bold"))
        self.text.bind("<Configure>", self._fit_card_grids, add="+")
        self.text.bind("<Map>", self._schedule_reader_decoration, add="+")
        self.text.bind("<<WidgetViewSync>>", self._schedule_reader_decoration, add="+")
        self.text.pack(side="left", fill="both", expand=True)
        self.scrollbar = ScrollArrows(self.controls, self.text, self.palette["control"],
                                     self.palette["gold"], inset=px(4), inline=True)
        self.text.configure(yscrollcommand=self._scroll_extent, state="disabled")
        for widget in (self.nav, self.selectors, self.controls):
            widget.bind("<Configure>", self._schedule_fit)

    def apply_theme(self, theme, *, surface, body_family, heading_family, control_family,
                    info, success, danger, tab_colors, accents, tint_sections, term_colors=None, roomy=False):
        self.palette.update(edge=theme.edge, text=theme.text, control=theme.control, active=theme.active,
                            gold=theme.accent, info=info, success=success, danger=danger,
                            selection=theme.selection_color, selected_text=theme.selection_text,
                            muted=mix_color(theme.text, theme.control, 0.27))
        self.tab_colors = tab_colors
        self.color_headings = accents
        self.tint_sections = tint_sections
        self.roomy = roomy
        treatment = theme.treatment
        self.ui_font = body_family
        self.title_font = body_family if treatment.motif == "classic" else heading_family
        self.card_border = treatment.card_border
        self.reader_surface = surface
        for frame in (self, self.nav, self.selectors, self.controls, self.control_buttons, self.text.master):
            frame.configure(bg=self.palette["bg"])
        self.text.configure(bg=surface, fg=theme.text,
                            highlightthickness=treatment.card_border, highlightbackground=theme.edge,
                            font=self.make_font(body_family, 10))
        self.text.tag_configure("heading", font=self.make_font(self.title_font, 12, "bold"))
        for tag in ("value", "decision"):
            self.text.tag_configure(tag, font=self.make_font(body_family, 10, "bold"))
        self.text.tag_configure("muted", foreground=self.palette["muted"], font=self.make_font(body_family, 9))
        self.text.tag_configure("quest-meta", foreground=self.palette["muted"], font=self.make_font(body_family, 9))
        self.text.tag_configure("atlas-query", foreground=theme.accent, font=self.make_font("Consolas", 9, "bold"))
        self.text.tag_configure("atlas-affix-title", font=self.make_font(body_family, 10, "bold"))
        self.text.tag_configure("value", foreground=info)
        self.text.tag_configure("warning", foreground=danger)
        self.text.tag_configure("response", foreground=success, font=self.make_font(body_family, 10, "bold"))
        if term_colors is not None:
            self.term_colors = {**term_colors, **ATLAS_LEAGUE_COLORS}
            for role, color in self.term_colors.items():
                self.text.tag_configure(f"item_{role}", foreground=color)
                self.text.tag_raise(f"item_{role}")
        self.scrollbar.colors(theme.control, theme.accent)
        self.tab_layout = None
        self.invalidate()

    def display(self, mode: str, checklist=None, *, default_compact=None):
        checklist_changed = checklist != self.checklist
        self.checklist = checklist
        self.default_compact = mode == "veteran" if default_compact is None else default_compact
        if (mode != self.rendered_mode or self.default_compact != self.rendered_compact
                or self.get_language() != self.rendered_language or self.tab != self.rendered_tab):
            self.mode = mode
            scroll = self.text.yview()[0] if self.tab == self.rendered_tab == "quests" else 0
            self.render(scroll=scroll)
        elif checklist_changed:
            self.render(scroll=self.text.yview()[0])

    def _button(self, parent, label, command, active=False, disabled=False, *, tone=None, fill=None, edge=None,
                hover=None):
        """A round button (Design C pill). The button sits in its pill: place button.pill, not the button."""
        if parent is self.controls:
            parent = self.control_buttons
        palette = self.palette
        accent = self.tab_colors.get(tone, palette["gold"]) if self.color_headings else palette["gold"]
        selection = palette.get("selection", palette["active"])
        # Colour direction B (Fabi, 18.12.2026): pills without a frame; the chosen one in the theme's active
        # colour, its caption in the tab's colour where the reader colours its tabs.
        background, foreground = palette["control"], palette["text"]
        if active:
            background = palette["active"]
            foreground = accent if tone and self.color_headings and accent != palette["gold"] else palette["text"]
        border = background
        background, border = fill or background, edge or border
        pill = self.make_card(parent, bg=parent["bg"], fill=background, border=border, radius=self.px(13),
                              inset=self.px(1), border_inset=0)
        button = tk.Button(
            pill.body, text=self._text(label), command=command, bd=0, padx=self.px(8), pady=self.px(3),
            cursor="hand2", font=self.make_font(self.ui_font, 9, "bold"),
            fg=foreground, bg=pill.fill,
            activebackground=self.card_fill(hover or (background if active else palette["active"])),
            activeforeground=foreground if active else palette["gold"],
            disabledforeground=palette["muted"], highlightthickness=0,
            highlightbackground=border, highlightcolor=accent, relief="flat", overrelief="flat",
            state="disabled" if disabled else "normal",
        )
        button.pack(fill="both", expand=True)
        pill.activate(button)
        button.pill = pill
        button.card_backdrop_color = background
        if isinstance(parent, FlowRow):
            parent.reflow()
        elif parent is not self.text:
            pill.pack(side="left", padx=(0, self.tile_gap),
                      pady=(0, self.block_gap) if parent is self.selectors else 0)
        return button

    @staticmethod
    def _pill(button):
        """The widget to place for a button made by _button."""
        return getattr(button, "pill", button)

    def _bar_fill(self):
        """The raw colour of a round tab or segment bar: the card colour, so an unchosen choice is the bar."""
        return self.palette["control"]

    def _round_bar(self, parent):
        p, px = self.palette, self.px
        raw = self._bar_fill()
        # Colour direction B (Fabi, 18.12.2026): bars, cards and choices without a frame; the chosen one in the
        # theme's active colour.
        bar = RoundBar(parent, bg=parent["bg"], fill=self.card_fill(raw), border=self.card_fill(raw),
                       radius=px(16), pad=px(3))
        # A see-through HUD shades the whole round bar from behind, so its unchosen choices do not stand out
        # as tiles of their own.
        bar.raw_fill = bar.card_backdrop_color = raw
        return bar

    @staticmethod
    def _bar_gap(index, count, gap, pad):
        """Padding of one choice in a bar: the bar's pad at its outer edges, half the tile gap between choices."""
        half = gap // 2
        return (pad if index == 0 else half, pad if index + 1 == count else half)

    def _switch_image(self, on):
        p = self.palette
        root = self._root()
        cache = root.__dict__.setdefault("_atlas_switches", {})
        ground = self.card_fill(p["control"])
        track = mix_color(p["control"], p["gold"], .55) if on else mix_color(p["control"], p["text"], .18)
        knob = p["gold"] if on else mix_color(p["text"], p["control"], .2)
        key = (self.px(34), self.px(18), track, knob, ground, on)
        if key not in cache:
            cache[key] = photo(root, switch_grid(*key))
        return cache[key]

    @property
    def block_gap(self):
        """Space between blocks: cards, rows, text fields and the selector rows. The same as in the Build Guide."""
        return self.px(9)

    @property
    def tile_gap(self):
        """Space between tiles of one grid, and between a card and the content it opens."""
        return self.px(4)

    def _configure_gaps(self):
        """Line gaps follow the current HUD scale, which is only known once the HUD is shown."""
        key = self.px(100), self.ui_font
        if getattr(self, "gap_key", None) == key:
            return
        self.gap_key = key
        text, block, tile = self.text, self.block_gap, self.tile_gap
        text.configure(spacing3=block)
        for tag in ("heading", "quest-meta", "attached"):
            text.tag_configure(tag, spacing3=tile)
        for tag in ("card-grid", "gap-after"):
            text.tag_configure(tag, spacing3=block)
        # The spacer line after a detail block counts its own height towards the block gap.
        font = (self.ui_font, -1)
        line = int(self.tk.call("font", "metrics", font, "-linespace"))
        text.tag_configure("block-gap", font=font, spacing3=max(0, block - line))
        self.control_buttons.gap = tile
        if self.nav.winfo_manager() == "pack":
            self.nav.pack_configure(pady=(0, block))

    def _render_tabs(self):
        language = self.get_language()
        layout = (self.tab, language, self.ui_font, self.px(100), self.flat_tiles())
        if self.tab_layout == layout:
            return
        self.tab_layout = layout
        for child in self.nav.winfo_children():
            child.destroy()
        self.tab_buttons.clear()
        palette = self.palette
        raw = self._bar_fill()
        self.nav.raw_fill = self.nav.card_backdrop_color = raw
        self.nav.set_colors(bg=palette["bg"], fill=self.card_fill(raw), border=self.card_fill(raw))
        labels_and_weights = []
        for column, (tab, (labels, icon)) in enumerate(ATLAS_TABS.items()):
            selected = self.tab == tab
            color = self.tab_colors.get(tab, palette["gold"])
            label = display_label(labels, language)
            short = display_label(ATLAS_SHORT_TABS.get(tab, labels), language)
            tiny = display_label(ATLAS_TINY_TABS[tab], language) if tab in ATLAS_TINY_TABS else short
            labels_and_weights.append((label, short, tiny, "bold" if selected else "normal"))
            surface, button = self._card_button(self.nav, label, color, selected,
                                                lambda tab=tab: self._select_tab(tab), ATLAS_TAB_ART.get(tab), icon,
                                                nav=True)
            surface.grid(row=0, column=column, sticky="nsew",
                         padx=self._bar_gap(column, len(ATLAS_TABS), self.tile_gap, self.nav.pad),
                         pady=self.nav.pad)
            self.tab_buttons.append(button)
        self.nav.tab_rows = None
        self._fit_tab_labels(labels_and_weights)

    def _grid_tabs(self, rows):
        """Lay the tabs out in one row, or in two full-width rows when even short captions no longer fit."""
        if getattr(self.nav, "tab_rows", None) == rows:
            return
        self.nav.tab_rows = rows
        surfaces = [button.atlas_surface for button in self.tab_buttons]
        count = len(surfaces)
        upper = math.ceil(count / rows)
        groups = [surfaces[:upper], surfaces[upper:]] if rows == 2 else [surfaces]
        total = math.lcm(*(len(group) for group in groups if group))
        used = max(total, int(self.nav.grid_size()[0]))
        for column in range(used):
            if column < total:
                self.nav.columnconfigure(column, weight=1, uniform="atlas-tabs")
            else:
                self.nav.columnconfigure(column, weight=0, uniform="")
        for row, group in enumerate(groups):
            span = total // len(group)
            pad = self.nav.pad
            for index, surface in enumerate(group):
                surface.grid_configure(row=row, column=index * span, columnspan=span,
                                       padx=self._bar_gap(index, len(group), self.tile_gap, pad),
                                       pady=(pad if row == 0 else 0, pad if row + 1 == len(groups) else self.tile_gap))

    def _column_gap(self, index, columns):
        """Neighbouring tiles stand one tile gap apart, the outer edges stay flush with the reader."""
        half = self.tile_gap // 2
        return (half if index else 0, half if index + 1 < columns else 0)

    def _fit_tab_labels(self, labels_and_weights):
        buttons = tuple(self.tab_buttons)
        count = len(buttons)
        variants = {}
        scale = self.px(100)

        def measure(font, label):
            key = (str(font), label, scale)
            if key not in self.tab_text_widths:
                self.tab_text_widths[key] = int(self.tk.call("font", "measure", font, label))
            return self.tab_text_widths[key]

        for size in (9, 8, 7):
            choices = []
            bold = self.make_font(self.ui_font, size, "bold")
            for long, short, tiny, weight in labels_and_weights:
                font = self.make_font(self.ui_font, size, weight)
                choices.append(((long, measure(bold, long)), (short, measure(bold, short)),
                                (tiny, measure(bold, tiny)), font))
            variants[size] = choices

        def caption(choice, form, limit):
            """The longest form of a tab's caption up to form ("long", "short", "tiny") that fits the limit."""
            long, short, tiny, _font = choice
            for name, value in (("long", long), ("short", short), ("tiny", tiny)):
                if value[1] <= limit or name == form:
                    return value
            return tiny

        def resize(event=None):
            width = event.width if event else self.nav.winfo_width()
            if width <= 1:
                width = max(self.winfo_width(), self.master.winfo_width(), self.px(270))
            # Keep tab captions on one line. The selected caption is bold, so fit it
            # as well rather than assuming it occupies the same width as its neighbors.
            # The short captions come first, the tiny ones (the planner's "Planer") only when the short ones would
            # need the smallest letters; when even they overflow, the tabs move into two rows.
            inset = self.px(20) + (self.px(26) if self.flat_tiles() else 0)
            for rows in (1, 2) if count > 2 else (1,):
                limit = max(self.px(16), width // math.ceil(count / rows) - inset)
                for size, form in ((9, "long"), (8, "long"), (9, "short"), (8, "short"), (9, "tiny"), (8, "tiny"),
                                   (7, "tiny")):
                    captions = [(caption(choice, form, limit), choice[3]) for choice in variants[size]]
                    fits = all(found[1] <= limit for found, _ in captions)
                    if fits:
                        break
                if fits:
                    break
            self._grid_tabs(rows)
            for button, ((label, length), font) in zip(buttons, captions):
                wrap = 0 if length <= limit else limit
                if (str(button["text"]) != label or str(button["font"]) != str(font)
                        or button.winfo_pixels(button["wraplength"]) != wrap):
                    button.configure(text=label, font=font, wraplength=wrap)
            self._schedule_fit()

        if binding := getattr(self.nav, "atlas_wrap_binding", None):
            self.nav.unbind("<Configure>", binding)
        self.nav.atlas_wrap_binding = self.nav.bind("<Configure>", resize)
        resize()

    def _select_tab(self, tab):
        if self.tab != tab:
            self.on_tab_select(tab)

    def _wrap_grid_buttons(self, frame, columns, buttons):
        def resize(event=None):
            width = (event.width if event else frame.winfo_width())
            if width <= 1:
                width = max(self.winfo_width(), self.master.winfo_width(), self.px(270))
            for button in buttons:
                icon = getattr(button, "icon", None)
                icon_width = icon.width() if icon else 0
                inset = self.px(20)
                limit = max(self.px(16), width // columns - icon_width - inset)
                if button.winfo_pixels(button["wraplength"]) != limit:
                    button.configure(wraplength=limit)

        if binding := getattr(frame, "atlas_wrap_binding", None):
            frame.unbind("<Configure>", binding)
        frame.atlas_wrap_binding = frame.bind("<Configure>", resize)
        resize()

    def _set(self, field, value):
        setattr(self, field, value)
        self.page = 0
        self.details = False
        self.farming_open = False
        self.render()

    def _view_header(self, label, color, art, fallback):
        if not self.color_headings:
            color = self.palette["text"]
        heading = tk.Label(self.selectors, text=label, anchor="w", bg=self.palette["bg"], fg=color,
                           font=self.make_font(self.title_font, 12, "bold"), compound="left", padx=self.px(2))
        icon = build_icon(heading, art, self.px(25)) or hud_icon(heading, fallback, self.px(22), color)
        heading.configure(image=icon)
        heading.icon = icon
        heading.pack(fill="x", pady=(0, self.tile_gap))

    def _card_button(self, parent, label, color, selected, command, art=None, fallback=None, *,
                     nav=False, centered=False, number=None, color_label=False, roomy=False, bold=None):
        p = self.palette
        # Colour direction B (Fabi, 18.12.2026): the chosen tab or choice in the theme's pure blue; mixed with the
        # section's colour it turned a pale grey blue ("der falsche Farbton").
        background = p["active"] if selected else p["control"]
        if self.tint_sections and not selected:
            background = mix_color(background, color, .05)
        border = background
        bar = parent if isinstance(parent, RoundBar) else None
        ground = parent["bg"]
        if bar is not None:
            # Design C: a choice in a tab or segment bar shows its own round edge only when chosen.
            ground = bar.fill
            if not selected:
                background = bar.raw_fill
                border = self.card_fill(bar.raw_fill)
        surface = self.make_card(parent, bg=ground, fill=background, border=border,
                                 radius=self.px(10), inset=self.px(2))
        align = "center" if nav or centered else "w"
        ink = color if color_label else p["text"]
        flat = nav and self.flat_tiles()
        padding_y = 9 if roomy else 3 if flat else 4 if nav else 5
        if bar is not None:
            # The round edge already holds the choice away from the bar.
            padding_y = max(1, padding_y - 2)
        button = tk.Button(surface.body, text=label, command=command, width=1,
                           font=self.make_font(self.ui_font, 9 if nav else 10,
                                               "bold" if (selected if bold is None else bold) else "normal"),
                           anchor=align, justify="center" if nav or centered else "left",
                           compound="top" if nav and not flat else "left", padx=self.px(3 if nav else 7),
                           pady=0 if nav and not flat else self.px(padding_y), fg=ink, bg=surface.fill,
                           activeforeground=ink, bd=0, cursor="hand2", highlightthickness=0,
                           highlightbackground=border, highlightcolor=p["gold"],
                           activebackground=self.card_fill(mix_color(background, p["text"], .07)))
        icon_ink = color if self.color_headings else p["text"]
        if fallback in ("checkbox", "checked"):
            icon = round_check(button, self.px(18), fallback == "checked",
                               p["success"] if fallback == "checked" else icon_ink)
        elif art or fallback:
            # Design C: art and signs sit in a dark disc with a thin ring, gold when chosen.
            # The tab icons a little larger (Fabi, 18.12.2026), and once more in the band like the search's.
            size = self.px(36 if roomy else 26 if flat else 38 if nav else 28)
            edge = p["gold"] if selected else mix_color(p["edge"], icon_ink, .25)
            icon = disc_icon(button, size, art=art, glyph=fallback, color=icon_ink,
                             ground=mix_color(p["control"], "#000000", .35), edge=edge,
                             width=max(1, self.px(1.5)) if selected else 1)
        else:
            icon = None
        if icon:
            button.configure(image=icon)
            button.icon = icon
        button.icon_art = art
        if number is not None:
            badge_size = self.px(22)
            badge = tk.Label(surface.body, image=disc(surface.body, badge_size, self.card_fill(p["control"]), p["gold"],
                                                      max(1, self.px(1.5))),
                             text=str(number), compound="center", bg=surface.fill, fg=p["gold"],
                             font=self.make_font(self.ui_font, 9, "bold"), padx=0, pady=0, bd=0, cursor="hand2")
            badge.bind("<ButtonRelease-1>", lambda _event: button.invoke())
            badge.pack(side="left", padx=(self.px(5), 0))
            button.number_badge = badge
        # A band's tab keeps its room above the picture and none under the word (Fabi, 18.12.2026).
        button.pack(side="top" if nav else "left", fill="both", expand=True,
                    pady=(self.px(padding_y), 0) if nav and not flat else 0)
        surface.activate(button)
        button.atlas_surface = surface
        return surface, button

    def _fit_card_grids(self, event=None):
        self._schedule_reader_decoration()
        width = self.text.winfo_width()
        if event is not None and self.variant_content_width not in (None, width):
            if self.variant_resize_job is not None:
                self.after_cancel(self.variant_resize_job)
            delay = self.layout_delay() if self.variant_content_width > 1 else 0
            self.variant_resize_job = (self.after(delay, self._refit_variants) if delay
                                       else self.after_idle(self._refit_variants))
        if width <= 1:
            width = self.px(250)
        inset = int(self.text["padx"]) + int(self.text["highlightthickness"])
        header_width = max(1, width - 2 * inset)
        if header_width != self.variant_heading_width:
            self.variant_heading_width = header_width
            self.text.tag_configure("variant-heading", tabs=(max(1, header_width - 2 * self.px(10)), "right"))
        for frame, columns, buttons in self.card_grids:
            left = getattr(frame, "detail_inset", 0)
            grid_width = max(1, header_width - left - getattr(frame, "detail_right", left))
            if not frame.winfo_exists() or getattr(frame, "card_width", None) == grid_width:
                continue
            frame.card_width = grid_width
            cell, extra = divmod(grid_width, columns)
            cell = max(1, cell)
            for column in range(columns):
                frame.columnconfigure(column, minsize=cell + int(column < extra))
            for button in buttons:
                icon = getattr(button, "icon", None)
                badge = getattr(button, "number_badge", None)
                button_inset = self.px(20) + getattr(button, "row_indent", 0)
                if badge is not None:
                    button_inset += badge.winfo_reqwidth() + self.px(5)
                icon_width = icon.width() if icon and button.cget("compound") != "top" else 0
                wrap = max(1, cell - button_inset - icon_width)
                if button.winfo_pixels(button["wraplength"]) != wrap:
                    button.configure(wraplength=wrap)

    def _refit_variants(self):
        self.variant_resize_job = None
        if self.winfo_ismapped() and self.variant_content_width not in (None, self.text.winfo_width()):
            self.render(top_index=self.text.index("@0,0"))

    def _control_cards(self, choices, *, color_labels=False):
        columns = len(choices)
        frame = self._round_bar(self.selectors)
        frame.columnconfigure(tuple(range(columns)), weight=1, uniform="atlas-choices")
        frame.pack(fill="x", pady=(0, self.block_gap))
        buttons = []
        for position, choice in enumerate(choices):
            row, column = divmod(position, columns)
            surface, button = self._card_button(frame, *choice, centered=True, color_label=color_labels)
            surface.grid(row=row, column=column, sticky="nsew",
                         padx=self._bar_gap(column, columns, self.tile_gap, frame.pad), pady=frame.pad)
            buttons.append(button)
        self._wrap_grid_buttons(frame, columns, buttons)
        return buttons

    def _text_cards(self, choices, columns, *, inset=0, roomy=False, stacked=False, bold=None, segment=False):
        """Cards in the reader; segment=True puts one row of choices into a round segment bar."""
        frame = self._round_bar(self.text) if segment else tk.Frame(self.text, bg=self.text["bg"])
        frame.detail_inset, frame.detail_right = self.detail_inset + inset, self.detail_right + inset
        buttons = []
        for position, choice in enumerate(choices):
            row, column = divmod(position, columns)
            surface, button = self._card_button(frame, *choice, roomy=roomy, centered=stacked or segment, bold=bold)
            if stacked:
                button.configure(compound="top", pady=self.px(7))
            if segment:
                surface.grid(row=row, column=column, sticky="nsew",
                             padx=self._bar_gap(column, columns, self.tile_gap, frame.pad), pady=frame.pad)
            else:
                surface.grid(row=row, column=column, sticky="nsew",
                             padx=self._column_gap(column, columns), pady=(self.tile_gap if row else 0, 0))
            buttons.append(button)
        self.card_grids.append((frame, columns, buttons))
        self._embed_line(frame, padx=inset)
        return buttons

    def _goal_icons(self, choices, columns, *, size=46):
        """Design C: goals as round pictures with their name below, in as many columns as their words allow; the
        chosen goal has a gold ring and a check. choices: (label, colour, selected, command, art, fallback)."""
        p, px = self.palette, self.px
        frame = tk.Frame(self.text, bg=self.text["bg"])
        frame.detail_inset, frame.detail_right = self.detail_inset, self.detail_right
        labels = [choice[0] for choice in choices]
        width = self.text.winfo_width()
        width = width if width > 1 else max(self.winfo_width(), self.master.winfo_width(), px(270))
        wanted = columns
        # Names break at spaces and after hyphens, so one long word needs no column of its own; a smaller font
        # keeps the row whole before a column goes.
        for points in (9, 8):
            font, bold = self.make_font(self.ui_font, points), self.make_font(self.ui_font, points, "bold")
            widest = max((measure(self, bold, piece) for label in labels
                          for piece in wrap_lines(self, bold, label, 1)), default=0)
            columns = wanted
            while columns > 1 and width // columns - px(12) < widest:
                columns -= 1
            if columns == wanted:
                break
        frame.columnconfigure(tuple(range(columns)), weight=1, uniform="atlas-goals")
        ground = mix_color(p["control"], "#000000", .35)
        buttons = []
        for position, (label, color, selected, command, art, fallback) in enumerate(choices):
            row, column = divmod(position, columns)
            ink = color if self.color_headings else p["text"]
            icon = disc_icon(frame, px(size), art=art, glyph=fallback, color=ink, ground=ground,
                             edge=p["gold"] if selected else mix_color(p["edge"], ink, .3),
                             width=max(2, px(2)) if selected else 1, badge=p["gold"] if selected else None)
            button = tk.Button(frame, text=label, image=icon, compound="top", command=command, width=1,
                               font=bold if selected else font, fg=p["gold"] if selected else p["text"],
                               activeforeground=p["gold"], bg=self.text["bg"], activebackground=self.text["bg"],
                               justify="center", anchor="n", bd=0, padx=px(2), pady=px(3), cursor="hand2",
                               highlightthickness=0, relief="flat", overrelief="flat")
            button.icon = icon
            button.goal_label, button.goal_font = label, bold if selected else font
            # The reader's wrap width keeps 12 px of the cell free, as the wrap below.
            button.row_indent = -px(8)
            button.grid(row=row, column=column, sticky="nsew", pady=(self.tile_gap if row else 0, 0))
            buttons.append(button)

        def wrap(event):
            limit = max(px(30), event.width // columns - px(12))
            for button in buttons:
                caption = "\n".join(wrap_lines(self, button.goal_font, button.goal_label, limit))
                if button["text"] != caption:
                    button.configure(text=caption)

        frame.bind("<Configure>", wrap)
        self.card_grids.append((frame, columns, buttons))
        self._embed_line(frame)
        self._fit_card_grids()
        return buttons

    def _embed_line(self, window, *, padx=0, align="center"):
        """An embedded grid or row on a line of its own, tagged as a whole so the block gap follows it."""
        start = self.text.index("end-1c")
        self.text.window_create("end", window=window, padx=padx, align=align)
        self.text.insert("end", "\n")
        self.text.tag_add("card-grid", start, "end-1c")

    def _attach_next(self):
        """The content a card opens follows it at the tile gap instead of the block gap."""
        line = self.text.index("end-1c -1 lines")
        self.text.tag_add("attached", f"{line} linestart", "end-1c")
        self.text.tag_raise("attached")

    def _guide_section(self, scope, key, title, tone, show, *, default=""):
        expanded = self.guide_sections.get(scope, default) == key
        label = self._text(title)

        def toggle():
            self.guide_sections[scope] = "" if expanded else key
            self.render(top_index=self.text.index("@0,0"))

        if expanded and label == self.focus_title:
            self.guide_section_index = self.text.index("end-1c")
        card = (label + ("  ▾" if expanded else "  ▸"), tone, expanded, toggle)
        self._text_cards((card,), 1)
        if expanded:
            self._attach_next()
            with self._detail_block(tone):
                show()

    def _detail_padding(self):
        return self.px(12 if self.roomy else 10)

    def _detail_tags(self, left, right):
        pad = self._detail_padding()
        block, continued = f"detail-block-{left}-{right}", f"detail-list-{left}"
        self.text.tag_configure(block, lmargin1=left + pad, lmargin2=left + pad, rmargin=right + pad,
                                spacing1=self.px(5 if self.roomy else 3), spacing2=self.px(3 if self.roomy else 2),
                                spacing3=self.px(6 if self.roomy else 4))
        self.text.tag_configure(continued, lmargin2=left + pad + self.px(17))
        return block, continued

    @contextmanager
    def _detail_block(self, tone, *, indent=0):
        """A free text field on its own translucent surface, flush with the cards around it, without rules.

        ``indent`` lines the block up with a card that starts further in, such as a quest step.
        """
        p = self.palette
        previous = self.detail_inset, self.detail_right, self.detail_tag_names
        left, right = indent, 0
        block, continued = self._detail_tags(left, right)
        pad = self._detail_padding()
        self.detail_inset, self.detail_right = left + pad, right + pad
        self.detail_tag_names = block, continued
        start = self.text.index("end-1c")
        color = mix_color(p["control"], tone, .06) if self.tint_sections else p["control"]
        fill = self.card_fill(color)
        self.text.tag_configure(block, background=fill if fill != self.text["bg"] else "")
        if fill != self.text["bg"]:
            self.detail_backgrounds[block] = (left, right)
        else:
            self.detail_surfaces[block] = (left, right, color)
        self.detail_depth += 1
        try:
            yield
        finally:
            self.detail_depth -= 1
            end = self.text.index("end-1c")
            self.text.tag_add(block, start, end)
            for tag in ("list", "task"):
                cursor = start
                while span := self.text.tag_nextrange(tag, cursor, end):
                    self.text.tag_add(continued, *span)
                    cursor = span[1]
            if self.text.compare(start, "<", end):
                # The first and last line carry the padding of the surface, above every block tag.
                edge = self.px(8 if self.roomy else 6)
                self.text.tag_configure("detail-first", spacing1=edge)
                self.text.tag_configure("detail-last", spacing3=edge)
                self.text.tag_add("detail-first", start, f"{start} lineend +1c")
                self.text.tag_add("detail-last", f"{end} -1 lines linestart", end)
                self.text.tag_raise("detail-first")
                self.text.tag_raise("detail-last")
            if not self.detail_depth:
                self.text.insert("end", "\n", "block-gap")
            self.detail_inset, self.detail_right, self.detail_tag_names = previous

    def _metric_tile(self, name, value, language):
        """(short name, value, (full name, what it refers to)) of a target tile; without a known short value the
        whole sentence is the tile's text."""
        short = display_label(METRIC_NAMES[name], language) if name in METRIC_NAMES else self._text(name)
        if summary := METRIC_SUMMARIES.get(value):
            number, caption = summary
            number = number.replace(" %", "%") if language == "en" else number
            return short, number, (self._text(name), display_label(caption, language))
        if name == "Loot Filter Stage":
            return short, self._text(value), (self._text(name), display_label(LOOT_FILTER_CAPTION, language))
        return self._text(name), "", (self._text(name), self._text(value))

    def _metric_cards(self, tiles):
        """Targets as tiles: a short name and the value; the full name and what it refers to on hover."""
        px = self.px
        color = self.tab_colors.get("progression", self.palette["info"])
        raw = mix_color(self.palette["control"], color, .10) if self.tint_sections else self.palette["control"]
        surface = self.card_fill(raw)
        frame = tk.Frame(self.text, bg=self.text["bg"])
        frame.detail_inset, frame.detail_right = self.detail_inset, self.detail_right
        value_font = self.make_font(self.ui_font, 12, "bold")
        name_font = self.make_font(self.ui_font, 9, "bold")
        widest = max(self._widest_word(name_font, [name for name, _, _ in tiles]),
                     self._widest_word(value_font, [value for _, value, _ in tiles]))
        width = self.text.winfo_width()
        width = width if width > 1 else max(self.winfo_width(), self.px(270))
        columns = len(tiles)
        while columns > 1 and width // columns - px(20) < widest:
            columns -= 1
        labels = []
        self.metric_tips = []
        for position, (name, value, tip) in enumerate(tiles):
            row, column = divmod(position, columns)
            last = position == len(tiles) - 1 and column == 0 and columns > 1
            # Design C: every target is a round card of its own.
            shell = self.make_card(frame, bg=frame["bg"], fill=raw, border=raw, radius=px(12), inset=px(3))
            card = shell.body
            surface = shell.fill
            card.card_backdrop_color = raw
            shell.grid(row=row, column=column, columnspan=columns if last else 1, sticky="nsew",
                       padx=self._column_gap(column, columns), pady=(self.tile_gap if row else 0, 0))
            title = tk.Label(card, text=name, bg=surface,
                             fg=color if self.color_headings else self.palette["muted"], anchor="w", justify="left",
                             font=name_font)
            title.pack(fill="x", padx=px(6), pady=(px(5), px(1)))
            labels.append(title)
            if value:
                number = tk.Label(card, text=value, bg=surface, fg=self.palette["info"], anchor="w", justify="left",
                                  font=value_font)
                number.pack(fill="x", padx=px(6), pady=(0, px(6)))
                labels.append(number)
            else:
                body = tk.Label(card, text=tip[1], bg=surface, fg=self.palette["text"], anchor="w", justify="left",
                                font=self.make_font(self.ui_font, 9))
                body.pack(fill="x", padx=px(6), pady=(px(1), px(6)))
                labels.append(body)
            # The full name and what the value refers to as the hover card of the tile.
            shell.detail_at_point = lambda _x, _y, name=name, tip=tip: (("metric", name), tip)
            shell.detail_viewport = self.text
            self.metric_tips.append(shell)
            if self.term_tips:
                self.term_tips.register(shell)
        self.metric_frame = frame
        self.card_grids.append((frame, columns, labels))
        self._embed_line(frame)
        self._fit_card_grids()

    def _dropdown(self, label, field, names, parent=None, *, index=None, on_change=None):
        parent = self.selectors if parent is None else parent
        cell = tk.Frame(parent, bg=self.palette["bg"])
        tk.Label(cell, text=self._text(label), anchor="w", fg=self.palette["muted"], bg=self.palette["bg"],
                 font=self.make_font(self.ui_font, 8)).pack(fill="x")
        box = ttk.Combobox(cell, values=[self._text(name) for name in names], width=14, state="readonly", style="Atlas.TCombobox",
                           font=self.make_font(self.ui_font, 9))
        box.current(getattr(self, field) if index is None else index)
        box.pack(fill="x")
        change = on_change or (lambda value: self._set(field, value))
        box.bind("<<ComboboxSelected>>", lambda event: change(box.current()))
        if isinstance(parent, FlowRow):
            parent.reflow()
        else:
            cell.pack(fill="x", pady=(0, self.tile_gap) if parent is self.selectors else 0)

    def _text(self, value):
        return atlas_text(self.data or {}, value, self.get_language())

    def _task(self, value, prefix=""):
        return self._task_on(self.tab, value, prefix)

    def _task_on(self, tab, value, prefix=""):
        """The check id of a line on an Atlas tab, also from another tab (the path reads the quests' checks)."""
        key = self.data.get("checklist_keys", {}).get(value, value)
        return hud_check_id("atlas", tab, prefix + key)

    def _task_button(self, parent, task, color):
        done = self.checklist["checked"].get(task, False)
        color = self.palette["success"] if done else color
        icon = round_check(parent, self.px(15), done, color)
        checkbox = tk.Button(parent, image=icon, command=lambda: self.on_check(task, not done),
                             bg=parent.cget("bg"), activebackground=self.palette["active"],
                             bd=0, padx=0, pady=0, highlightthickness=0, cursor="hand2")
        checkbox.icon = icon
        return checkbox

    def _line(self, value="", tag=None, *, task=None, label="", label_tag="decision",
              label_separator=" · ", checkable=True, check_color=None, card=False, color_terms=True,
              glossary=True):
        base_tag = tag or ()
        line_start = self.text.index("end-1c linestart")
        if label:
            self._write_prose(label + label_separator, label_tag)
        check = checkable and self.on_check and self.checklist is not None and self.tab != "boss" and value and tag != "heading"
        if check:
            task = task or self._task(value)
            color = check_color or self.tab_colors.get(self.tab, self.palette["gold"])
            checkbox = self._task_button(self.text, task, color)
            self.text.window_create(line_start, window=checkbox, align="center", padx=self.px(2))
        value = self._text(value)
        if check:
            value = value.removeprefix("•  ")
        self._write_prose(value, tag, color_terms=color_terms, glossary=glossary)
        self.text.insert("end", "\n", base_tag)
        if card:
            self.text.tag_add("atlas-card-line", line_start, "end-1c")
        if check:
            self.text.tag_add("task", line_start, "end-1c")

    def _write_prose(self, value, tag, *, color_terms=True, glossary=True):
        origin = self.text.index("end-1c")
        self.text.insert("end", value, tag or ())
        if not value or tag == "atlas-query":
            return
        roles = list(term_matches(value, atlas_term_roles(self.get_language())))
        roles.extend(term_matches(value, ATLAS_LEAGUE_ROLES))
        scoped_names = tuple(term_matches(value, ATLAS_TERM_ROLES))
        if self.term_tips and glossary:
            references = ATLAS_GLOSSARY_REFS
            if self.tab == "farm" and self.preset_index is not None:
                if self.data["tablets"]["presets"][self.preset_index]["id"] == "ritual-farming":
                    references = RITUAL_STRATEGY_REFS
            for start, end, entry in self.term_tips.term_entries(value, references, prefer_longer_inferred=True):
                if any(left <= start and end <= right and (start, end) != (left, right)
                       for left, right, _ in scoped_names):
                    continue
                first, last = f"{origin}+{start}c", f"{origin}+{end}c"
                self.text.tag_add("atlas-term", first, last)
                self.text.tag_add(f'lexicon:{entry["id"]}', first, last)
                role = next((role for left, right, role in scoped_names if start <= left and right <= end),
                            None) or league_role(entry) or entry.get("role")
                if role in self.term_colors and not any(left == start and right == end for left, right, _ in roles):
                    # The definition can describe a full phrase whose individual words have their own colours.
                    roles = [span for span in roles if not (start <= span[0] and span[1] <= end)]
                    roles.append((start, end, role))
        if color_terms and not (tag and tag.startswith("item_")):
            for start, end, role in roles:
                if role in self.term_colors:
                    self.text.tag_add(f"item_{role}", f"{origin}+{start}c", f"{origin}+{end}c")

    def scroll_pixels(self, pixels):
        """Scroll the reader and move its drawn underlines and gutters in the same pass, not one frame later."""
        self.text.yview_scroll(pixels, "pixels")
        if self.reader_decoration_job is not None:
            self.after_cancel(self.reader_decoration_job)
            self.reader_decoration_job = None
        self._draw_reader_decoration()

    def set_term_tooltips(self, enabled):
        self.term_underlines_enabled = bool(enabled)
        self._schedule_reader_decoration()

    def _schedule_reader_decoration(self, event=None):
        if self.reader_decoration_job is None and (
                self.term_underlines_enabled or self.term_strokes or self.detail_backgrounds or self.detail_gutters):
            self.reader_decoration_job = self.after_idle(self._draw_reader_decoration)

    def _draw_reader_decoration(self):
        self.reader_decoration_job = None
        self._draw_detail_gutters()
        self._draw_term_underlines()

    def _visible_detail_spans(self, blocks=None):
        """(left, right, top, bottom) of the visible detail blocks, by default those with a painted background."""
        text = self.text
        blocks = self.detail_backgrounds if blocks is None else blocks
        if not (blocks and text.winfo_viewable()):
            return
        height = text.winfo_height()
        edge = text.winfo_pixels(text["pady"]) + text.winfo_pixels(text["highlightthickness"])
        top = text.index("@0,0 display linestart")
        bottom = text.index(f"@0,{height - 1} display lineend +1c")
        for tag, (left, right) in blocks.items():
            ranges = text.tag_ranges(tag)
            for start, stop in zip(ranges[::2], ranges[1::2]):
                if text.compare(stop, "<=", top):
                    continue
                if text.compare(start, ">=", bottom):
                    break
                first = text.dlineinfo(start)
                last = text.dlineinfo(f"{stop} -1c")
                y1 = max(edge, first[1]) if first else edge
                y2 = min(height - edge, last[1] + last[3]) if last else height - edge
                if y1 < y2:
                    yield left, right, y1, y2

    def backdrop_surfaces(self):
        """Visible detail blocks a see-through reader needs shaded from behind: (x1, y1, x2, y2, colour)."""
        width = self.text.winfo_width()
        for tag, (left, right, color) in self.detail_surfaces.items():
            for _, _, y1, y2 in self._visible_detail_spans({tag: (left, right)}):
                yield left, y1, width - right, y2, color

    def _draw_detail_gutters(self):
        # Tk's line background ignores text margins. Cover the painted gutters
        # while keeping text, badges and interactive content in one scrolling reader.
        text = self.text
        width = text.winfo_width()
        count = 0
        for count, (left, right, y1, y2) in enumerate(self._visible_detail_spans(), 1):
            if count > len(self.detail_gutters):
                self.detail_gutters.append((tk.Frame(text), tk.Frame(text)))
            for gutter, x, size in zip(self.detail_gutters[count - 1], (0, width - right), (left, right)):
                if not size:
                    gutter.place_forget()
                    continue
                if gutter["bg"] != text["bg"]:
                    gutter.configure(bg=text["bg"])
                box = (x, y1, size, y2 - y1)
                if getattr(gutter, "detail_box", None) != box or not gutter.winfo_manager():
                    gutter.place(x=x, y=y1, width=size, height=y2 - y1, bordermode="ignore")
                    gutter.detail_box = box
        for pair in self.detail_gutters[count:]:
            for gutter in pair:
                gutter.place_forget()

    def _visible_term_spans(self):
        if not (self.term_underlines_enabled and self.text.winfo_viewable()):
            return
        text = self.text
        height = max(1, self.px(1))
        top = text.index("@0,0 display linestart")
        bottom = text.index(f"@0,{text.winfo_height() - 1} display lineend +1c")
        ranges = text.tag_ranges("atlas-term")
        for start, stop in zip(ranges[::2], ranges[1::2]):
            if text.compare(stop, "<=", top):
                continue
            if text.compare(start, ">=", bottom):
                break
            start = top if text.compare(start, "<", top) else start
            stop = bottom if text.compare(stop, ">", bottom) else stop
            while text.compare(start, "<", stop):
                end = text.index(f"{start} display lineend +1c")
                if text.compare(end, ">", stop):
                    end = stop
                first, last = text.bbox(start), text.bbox(f"{end} -1c")
                line = text.dlineinfo(start)
                if first and last and line:
                    x = max(0, first[0])
                    width = min(text.winfo_width(), last[0] + last[2]) - x
                    y = min(line[1] + line[3] - height, line[1] + line[4] + max(1, self.px(2)))
                    if width > 1 and 0 <= y <= text.winfo_height() - height:
                        background = next((color for tag in reversed(text.tag_names(start))
                                           if (color := text.tag_cget(tag, "background"))), text["bg"])
                        yield x, y, width, background
                start = end

    def _draw_term_underlines(self):
        count = 0
        height = max(1, self.px(1))
        dot_width, pitch = max(1, self.px(2)), max(3, self.px(5))
        for count, (x, y, width, background) in enumerate(self._visible_term_spans(), 1):
            if count > len(self.term_strokes):
                stroke = tk.Canvas(self.text, bd=0, highlightthickness=0, takefocus=False, height=1)
                self.term_strokes.append(stroke)
            stroke = self.term_strokes[count - 1]
            style = (x, y, width, background, self.palette["gold"], height, dot_width, pitch)
            previous = getattr(stroke, "underline_style", ())
            if previous[2:] != style[2:]:
                stroke.configure(bg=background)
                stroke.delete("underline")
                # Win32 rounds one-pixel Canvas dashes up. Draw the dots with exact gaps.
                for left in range(0, width, pitch):
                    stroke.create_rectangle(left, 0, min(left + dot_width, width), height,
                                            width=0, fill=self.palette["gold"], tags="underline")
            if previous != style or not stroke.winfo_manager():
                stroke.place(x=x, y=y, width=width, height=height, bordermode="ignore")
                stroke.underline_style = style
        for stroke in self.term_strokes[count:]:
            stroke.place_forget()

    def _lexicon_at(self, x, y):
        index = self.text.index(f"@{x},{y}")
        box = self.text.bbox(index)
        if box and box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]:
            for tag in self.text.tag_names(index):
                if tag.startswith("lexicon:"):
                    return tag.removeprefix("lexicon:"), box[0], box[1] + box[3]

    def _list(self, lines, ordered=False):
        for index, line in enumerate(lines, start=1):
            prefix = f"{index}. " if ordered else "•  "
            self._line(prefix + self._text(line), "list", task=self._task(line, prefix))

    def _toggle_details(self):
        self.details = not self.details
        self.render()

    def _detail_button(self, label):
        self._button(self.controls, "Back" if self.details else label, self._toggle_details, self.details)

    def _toggle_farming(self):
        self.farming_open = not self.farming_open
        self.render()

    def _farming(self, farming):
        fields = ("rule", "drop_note", "early_note")
        compact = self.data.get("compact_farming", {})
        brief = [compact.get(field, {}).get(self.get_language(), farming[field]) for field in fields]
        condensed = self._variant_heading("Base farming & iLvl breakpoints", brief,
                                          [farming[field] for field in fields], ("atlas-farming",), body_tag=None)
        rule, drop, early = brief if condensed else [farming[field] for field in fields]
        self._line(rule, task=self._task(farming["rule"]))
        for row in farming["breakpoints"]:
            self.text.insert("end", f'iLvl {row["min_ilvl"]} · ', "value")
            self._line(row["unlocks"])
            self._line(f'{self._text("Regular maps")} · {self._text(row["standard"])}', "muted", checkable=False)
            if row.get("irradiated"):
                self._line(f'{self._text("Irradiated")} · {self._text(row["irradiated"])}', "muted", checkable=False)
        self._line(drop, "muted", task=self._task(farming["drop_note"]))
        self._line(early, "muted", task=self._task(farming["early_note"]))

    def _change_page(self, delta):
        self.page += delta
        self.render()

    def _pager(self, count, page_size, label="Page", *, show_position=True):
        pages = (count + page_size - 1) // page_size
        if pages <= 1:
            return
        self._button(self.controls, "Previous", lambda: self._change_page(-1), disabled=self.page == 0)
        if show_position:
            tk.Label(self.control_buttons, text=f'{self._text(label)} {self.page + 1} / {pages}', fg=self.palette["muted"],
                     bg=self.palette["bg"], font=self.make_font(self.ui_font, 8))
            self.control_buttons.reflow()
        self._button(self.controls, "Next", lambda: self._change_page(1), disabled=self.page + 1 >= pages)

    def _variant_copy(self, copy):
        if isinstance(copy, dict):
            return tuple((self._text(label), self._text(line).strip()) for label, line in copy.items() if line.strip())
        if isinstance(copy, str):
            copy = (copy,)
        return tuple(self._text(line).strip() for line in copy or () if line.strip())

    def _detail_exceeds_line_limit(self, paragraphs, tag, *, ordered):
        if len(paragraphs) > DETAIL_LINE_LIMIT:
            return True
        if self.text.winfo_width() <= 1:
            return False
        # Use the actual Text widget to measure wrapping with its current font and margins.
        start = self.text.index("end-1c")
        tags = (tag,) if tag else ()
        checklist = tag == "list" and self.on_check and self.checklist is not None
        if self.detail_tag_names:
            block, continued = self.detail_tag_names
            tags += (block, continued) if tag == "list" else (block,)
        if checklist:
            self.text.tag_configure("variant-check-width", lmargin1=self.detail_inset + self.px(13) + 2 * self.px(2))
            self.text.tag_raise("variant-check-width")
            tags += ("variant-check-width",)
        try:
            for index, paragraph in enumerate(paragraphs, 1):
                line = " · ".join(paragraph) if isinstance(paragraph, tuple) else paragraph
                if ordered:
                    line = f"{index}. {line}"
                elif tag == "list" and not checklist:
                    line = "•  " + line
                self.text.insert("end", line + "\n", tags)
            lines = self.text.tk.call(str(self.text), "count", "-displaylines", start, "end-1c")
            return lines > DETAIL_LINE_LIMIT
        finally:
            self.text.delete(start, "end-1c")

    def _variant_heading(self, title, compact, detailed, key, *, body_tag="list", ordered=False,
                         color_terms=True, art=None, defer_switch=False):
        self.deferred_switch = None
        full = self._variant_copy(detailed)
        use_compact, switch = detail_variant(self._variant_copy(compact), full,
                                             default_compact=self.default_compact,
                                             overrides=self.detail_overrides, key=key)
        if switch:
            self.variant_content_width = self.text.winfo_width()
            if not self._detail_exceeds_line_limit(full, body_tag, ordered=ordered):
                use_compact = switch = False
        start = self.text.index("end-1c")
        if title:
            if art and (icon := build_icon(self.text, art, self.px(26))):
                self.heading_icon = icon
                self.text.image_create("end", image=icon, align="center", padx=self.px(3))
            self._line(title, "heading", color_terms=color_terms)
        if not switch:
            return use_compact

        def toggle():
            top = self.text.index("@0,0")
            self.detail_overrides[key] = not use_compact
            self.render(top_index=top)

        color = self.tab_colors.get(self.tab, self.palette["gold"])
        background = mix_color(self.palette["control"], color, .22)
        button = self._button(self.text, *detail_action(use_compact, self.get_language(), toggle), fill=background,
                              edge=mix_color(self.palette["edge"], color, .43),
                              hover=mix_color(self.palette["control"], color, .34))
        button.configure(activeforeground=self.palette["text"])
        if defer_switch and not title:
            self.deferred_switch = button
            return use_compact
        if not title:
            self.text.window_create("end", window=self._pill(button), align="center")
            self.text.insert("end", "\n", "quest-step")
            return use_compact
        self.text.insert("end-2c", "\t", "heading")
        self.text.window_create("end-2c", window=self._pill(button), align="center")
        self.text.tag_add("heading", "end-3c", "end-1c")
        self.text.tag_add("variant-heading", start, "end-1c")
        return use_compact

    def _website_sections(self, placement):
        for entry in self.data.get("website_sections", []):
            if entry["placement"] == placement:
                self._website_section(entry, entry["title"][self.get_language()])

    def _website_section(self, entry, title):
        language = self.get_language()
        short = entry.get("compact", {}).get(language, ())
        full = entry["body"].get(language, ())
        use_compact = self._variant_heading(title, short, full, ("website", entry["id"]))
        for index, line in enumerate((short if use_compact else full) or ()):
            self._line("•  " + line, "list", task=hud_check_id("atlas-reference", entry["id"], index))

    def _website_section_cards(self, placement, scope, tone, *, default=""):
        for entry in self.data.get("website_sections", []):
            if entry["placement"] == placement:
                self._guide_section(scope, entry["id"], entry["title"][self.get_language()], tone,
                                    lambda entry=entry: self._website_section(entry, ""), default=default)

    def _web_guide(self, anchor="", *, label="Web guide ↗"):
        query = urlencode({"sprache": self.get_language()})
        fragment = "#" + quote(anchor.lstrip("#")) if anchor else ""
        url = f"https://buildschmiede.de/endgame-atlas/?{query}{fragment}"
        return self._button(self.controls, label, lambda: webbrowser.open(url))

    def _questlines(self):
        if self.quest_preview is None:
            path = self.path.parent / "shared-data" / "atlas-quests-preview.v1.json"
            try:
                preview = json.loads(path.read_text(encoding="utf-8"))
                if preview.get("schema") != "buildschmiede.atlas-questvorschau" or not preview.get("questlines"):
                    raise ValueError("Invalid Atlas quest catalogue")
                self.quest_preview = preview
            except (OSError, ValueError, AttributeError):
                return ()
        return self.quest_preview["questlines"]

    def select_quest_target(self, anchor):
        anchor = anchor.removeprefix("#")
        quests = self._questlines()
        if quests:
            self._remember_quest_category(quests[min(self.quest_index, len(quests) - 1)]["type"])
        self.quest_chooser = False
        self.quest_from_menu = False
        self.quest_jump = True
        for index, quest in enumerate(quests):
            if anchor == quest["id"]:
                self.quest_index, self.quest_step = index, ""
                return
            if any(step["id"] == anchor for step in quest["steps"]):
                self.quest_index, self.quest_step = index, anchor
                return
        self.quest_index, self.quest_step = 0, ""

    def _choose_quest(self, index):
        expanded = not self.quest_chooser and self.quest_index == index
        self.quest_index, self.quest_step = index, ""
        self.quest_chooser = expanded
        self.quest_from_menu = not expanded
        self.quest_jump = True
        self.render(scroll=self.text.yview()[0])

    def _choose_quest_category(self, index):
        quests = self._questlines()
        kind = quests[index]["type"]
        previous = quests[self.quest_index]["type"]
        if kind == previous:
            return
        self._remember_quest_category(previous)
        state = self.quest_category_state.get(kind, (index, True, "", False))
        self.quest_index, self.quest_chooser, self.quest_step, self.quest_from_menu = state
        self.render()

    def _remember_quest_category(self, kind):
        state = (self.quest_index, self.quest_chooser, self.quest_step, self.quest_from_menu)
        self.quest_category_state = {**self.quest_category_state, kind: state}

    def back_from_quests(self):
        if self.quest_chooser or not self.quest_from_menu:
            return False
        self._choose_quest(self.quest_index)
        return True

    def _quest_visual(self, quest):
        kind = quest["type"]
        accent = self.tab_colors.get("quests", self.palette["gold"])
        if kind == "main":
            return accent, None, "atlas_quests"
        if kind == "master":
            color, icon = MASTER_QUEST_ICONS.get(quest["id"], (self.palette["info"], "atlas_quests"))
            return color, MASTER_QUEST_ART.get(quest["id"]), icon
        slug = quest["id"].removeprefix("atlas-")
        slug = "atziri" if slug == "temple" else slug
        color, ref = league_visual(slug)
        return color or accent, QUEST_ART.get(slug, ref), "atlas_quests"

    def _quests(self):
        language = self.get_language()
        english = language == "en"
        quests = self._questlines()
        if not quests:
            message = "Quest preview unavailable." if english else "Questvorschau nicht verfügbar."
            self._line(message, "warning", checkable=False)
            self._button(self.controls, "Retry", self.render)
            self._web_guide("atlas-questvorschau")
            return

        self.quest_index = min(self.quest_index, len(quests) - 1)
        current_kind = quests[self.quest_index]["type"]
        categories = []
        for kind, de, en in QUEST_GROUPS:
            first = next((index for index, quest in enumerate(quests) if quest["type"] == kind), None)
            if first is not None:
                categories.append((kind, (en if english else de, self.palette["gold"], kind == current_kind,
                                          lambda index=first: self._choose_quest_category(index))))
        buttons = self._control_cards([row for _, row in categories])
        self.quest_categories.update(zip((kind for kind, _ in categories), buttons))
        for index, quest in enumerate(quests):
            if quest["type"] != current_kind:
                continue
            color, ref, icon = self._quest_visual(quest)
            selected = not self.quest_chooser and index == self.quest_index
            title = quest["title"][language] + ("  ▾" if selected else "  ▸")
            if index == self.quest_index:
                self.quest_detail_index = self.text.index("end-1c")
            card = (title, color, selected, lambda index=index: self._choose_quest(index), ref, icon)
            self.quest_choices.extend(self._text_cards((card,), 1))
            if selected:
                self._attach_next()
                button = self.quest_choices[-1]
                palette = self.palette
                fill = mix_color(palette["control"], color, .13) if self.tint_sections else palette["control"]
                edge = fill
                self.set_card_colors(button.atlas_surface, fill=fill, border=edge)
                button.configure(font=self.make_font(self.ui_font, 11, "bold"),
                                 bg=button.atlas_surface.fill, fg=palette["text"], highlightbackground=edge,
                                 activebackground=self.card_fill(mix_color(fill, palette["text"], .07)))
                self._quest_detail(quest, color, language)

    def _quest_detail(self, quest, color, language):
        english = language == "en"
        palette, px = self.palette, self.px
        foreground = color if self.color_headings else palette["text"]
        steps = quest["steps"]
        checks = self.checklist["checked"] if self.checklist is not None else None
        if checks is None:
            progress = f"{len(steps)} steps" if english else f"{len(steps)} Schritte"
        else:
            done = sum(bool(checks.get(self._task(step["id"]))) for step in steps)
            progress = f"{done} of {len(steps)} complete" if english else f"{done} von {len(steps)} erledigt"
        self.text.tag_configure("quest-meta", foreground=palette["muted"])
        self._line(progress, "quest-meta", checkable=False)
        for number, step in enumerate(steps, 1):
            ident = step["id"]
            selected = ident == self.quest_step
            self.quest_steps[ident] = self.text.index("end-1c")
            indent = self._quest_step_row(number, self._quest_step_title(step, language), ident, foreground,
                                          selected)
            if not selected:
                continue
            self._attach_next()
            with self._detail_block(color, indent=indent):
                self._quest_step_detail(step, language)
        preview = self.quest_preview
        note = self.text.index("end-1c")
        badge = patch_badge(self.text, preview.get("patch") or preview["last_patch_considered"], language,
                            base=self.palette["control"], text=self.palette["text"],
                            font=self.make_font(self.ui_font, 8, "bold"), px=self.px,
                            status=preview.get("patchStatus"))
        self.text.window_create("end", window=badge, align="center")
        checked = "As of" if english else "Stand"
        self._line(f'  {checked} · {preview["checked_on"]}', "quest-meta", checkable=False)
        # The preview note closes the questline: the next questline follows at the block gap.
        self.text.tag_add("gap-after", note, "end-1c")
        self.text.tag_raise("gap-after")
        anchor = self.quest_step or quest["id"]
        if self.quest_step:
            label = "Step on website" if english else "Schritt im Web"
        else:
            label = "Questline on website" if english else "Questreihe im Web"
        link = self._web_guide(anchor, label=label)
        link.icon = hud_icon(link, "external", px(13), palette["text"])
        link.configure(image=link.icon, compound="left")

    def _quest_step_title(self, step, language):
        """The heading of a quest step (or of the step with this id): its title, else its first sentence."""
        if isinstance(step, str):
            step = next((entry for quest in self._questlines() for entry in quest["steps"] if entry["id"] == step),
                        {"text": {language: step}})
        return step.get("title", {}).get(language) or step["text"][language].split(". ", 1)[0]

    def _quest_step_detail(self, step, language):
        """An open quest step in Design C: its picture, the walkthrough, where it happens and what it gives, then
        tips, open points and the sources as round links. The compact view keeps the short line, the facts and the
        sources; the switch appears once the walkthrough with its tips passes the line limit."""
        palette, px = self.palette, self.px
        position = ("de", "hybrid", "en").index(language)
        tips = [(entry.get("kind", "tip"), entry["text"][language]) for entry in step.get("tips", ())]
        unknown = [entry[language] for entry in step.get("open", ())]
        full = step["text"][language]
        short = step.get("short", {}).get(language)
        use_compact = self._variant_heading("", short, [full, *(line for _, line in tips), *unknown],
                                            ("atlas-quest-step", step["id"]), body_tag="quest-step")
        self._quest_image(step.get("image", ""))
        self._line(short if use_compact else full, "quest-step", checkable=False)
        tones = {"fact": palette["muted"], "tip": palette["info"], "warn": palette["danger"],
                 "open": mix_color(palette["danger"], palette["gold"], .5)}
        for kind, tone in tones.items():
            self.text.tag_configure(f"quest-label-{kind}", foreground=tone,
                                    font=self.make_font(self.ui_font, 9, "bold"))
        self.text.tag_configure("quest-section", spacing1=px(6))
        rows = [("fact", QUEST_FACT_LABELS[key], step[key][language]) for key in QUEST_FACT_LABELS if step.get(key)]
        if not use_compact:
            rows += [(kind, QUEST_TIP_LABELS.get(kind, QUEST_TIP_LABELS["tip"]), line) for kind, line in tips]
            rows += [("open", QUEST_OPEN_LABEL, line) for line in unknown]
        previous = None
        for kind, labels, line in rows:
            start = self.text.index("end-1c")
            self._line(line, "quest-step", label=labels[position], label_tag=f"quest-label-{kind}",
                       label_separator="  ", checkable=False)
            if kind != previous:
                # Facts, tips and open points each start with a small gap.
                self.text.tag_add("quest-section", start, "end-1c")
            previous = kind
        self._quest_sources(step, language)
        self.text.tag_raise("quest-section")

    def _quest_image(self, name):
        """The picture of a quest step from app/quest-images, scaled down to the detail width and a modest height
        so the walkthrough stays in view; none without one."""
        if not name or Path(name).name != name:
            return
        path = self.path.parent / QUEST_IMAGE_DIR / name
        try:
            stamp = path.stat().st_mtime_ns
            picture = self.quest_image_cache.get((path, stamp))
            if picture is None:
                picture = self.quest_image_cache[(path, stamp)] = tk.PhotoImage(master=self.text, file=str(path))
        except (OSError, tk.TclError):
            return
        width = self.text.winfo_width()
        if width > 1:
            # A resize renders again, like a detail switch, so the picture refits.
            self.variant_content_width = width
        else:
            width = max(self.winfo_width(), self.px(270))
        room = max(1, width - self.detail_inset - self.detail_right - 2 * int(self.text["padx"]))
        factor = max(-(-picture.width() // room), -(-picture.height() // self.px(QUEST_IMAGE_HEIGHT)))
        if factor > 1:
            key = (path, stamp, factor)
            picture = self.quest_image_cache.get(key) or self.quest_image_cache.setdefault(
                key, picture.subsample(factor))
        start = self.text.index("end-1c")
        self.text.image_create("end", image=picture, align="center")
        self.text.insert("end", "\n")
        self.text.tag_add("quest-image", start, "end-1c")

    def _quest_sources(self, step, language):
        """The sources of a quest step as small round links, one per page."""
        palette, px = self.palette, self.px
        sources = self.quest_preview.get("sources", {})
        links = {}
        for ident in step.get("sources", ()):
            source = sources.get(ident) or {}
            url = source.get("url")
            if url and url not in links:
                name = source.get("short") or source.get("label") or ident
                links[url] = name.get(language) or name["en"] if isinstance(name, dict) else name
        if not links:
            return
        start = self.text.index("end-1c")
        ground = palette["control"]
        for url, name in links.items():
            link = self._button(self.text, f"{name} ↗", lambda url=url: webbrowser.open(url),
                                fill=mix_color(ground, palette["text"], .07),
                                edge=mix_color(ground, palette["text"], .18),
                                hover=mix_color(ground, palette["text"], .14))
            link.configure(font=self.make_font(self.ui_font, 8, "bold"), fg=palette["muted"], padx=px(7), pady=px(1))
            link.quest_source = url
            self.text.window_create("end", window=self._pill(link), align="center", padx=px(1))
            self.text.insert("end", " ", "quest-step")
        self.text.insert("end", "\n", "quest-step")
        self.text.tag_add("quest-section", start, "end-1c")

    def _quest_step_row(self, number, title, ident, color, selected):
        px = self.px
        frame = tk.Frame(self.text, bg=self.text["bg"])
        row = tk.Frame(frame, bg=self.text["bg"])
        inset = px(10)
        row.grid(row=0, column=0, sticky="nsew", padx=(inset, 0))
        if self.on_check and self.checklist is not None:
            checkbox = self._task_button(row, self._task(ident), color)
            checkbox.pack(side="left", padx=(0, px(4)))
            inset += px(17)
        indicator = "▾" if selected else "▸"
        surface, button = self._card_button(row, f"{title}  {indicator}", color, selected,
                                            lambda: self._choose_quest_step(ident), number=number)
        button.row_indent = inset
        surface.pack(side="left", fill="x", expand=True)
        self.card_grids.append((frame, 1, (button,)))
        self._embed_line(frame)
        return inset

    def _choose_quest_step(self, ident):
        top = self.text.index("@0,0")
        self.quest_step = "" if self.quest_step == ident else ident
        self.render(top_index=top)
        if self.quest_step:
            detail = f"{self.quest_steps[ident]}+1line"
            self.scroll_target_job = self.after_idle(self._scroll_to_target, detail, True)

    def _progression(self):
        language = self.get_language()
        english = language == "en"
        progression = self.data["progression"]
        stages = progression["stages"]
        stage = stages[self.stage_index]
        self._stage_cards(stages, language)
        if self.farming_open:
            self._farming(progression["farming"])
            self._button(self.controls, "Back" if english else "Zurück", self._toggle_farming, active=True)
            self._web_guide("atlas-base-farming", label="Base farming on website ↗" if english else "Basen im Web ↗")
            return

        if self.encounter:
            label = "Area boss guide" if english else "Boss-Guide für dieses Gebiet"
            self._button(self.controls, label, lambda: self._set("tab", "boss"))

        self._atlas_path(language)
        self._progression_quest(stage, language)
        self._target_tip(stage, progression, language)
        tones = {key: self.palette.get(tone, self.tab_colors.get(tone, "#c6a9ec"))
                 for key, _, _, tone in PROGRESSION_TOPICS}
        # Getting started and the experienced view share one switch below the targets.
        choices = [(en if english else de, tones[key], key == self.progression_topic,
                    lambda key=key: self._choose_progression_topic(key))
                   for key, de, en, _ in PROGRESSION_TOPICS]
        self.progression_cards.extend(self._text_cards(choices, len(choices), segment=True))
        if self.progression_topic in tones:
            self._progression_sections(self.progression_topic, stage, progression, language,
                                       tones[self.progression_topic])
        self._web_guide(PROGRESSION_ANCHORS.get(stage.get("id"), "guide-atlas-progression"),
                        label="Tier on website ↗" if english else "Stufe im Web ↗")

    def _stage_cards(self, stages, language):
        """Tier path: the tier in its colour, the goal of the stage in a smaller line below."""
        p, px = self.palette, self.px
        columns = len(stages)
        flat = self.flat_tiles()
        # Design C: the tiers are one round segment bar, the chosen tier with its own gold edge.
        frame = self._round_bar(self.selectors)
        frame.columnconfigure(tuple(range(columns)), weight=1, uniform="atlas-choices")
        frame.pack(fill="x", pady=(0, self.block_gap))
        buttons, captions = [], []
        for column, stage in enumerate(stages):
            selected = column == self.stage_index
            tone = TIER_COLORS.get(stage["id"], p["info"])
            background = p["active"] if selected else frame.raw_fill
            if self.tint_sections and selected:
                background = mix_color(background, tone, .10)
            border = background if selected else self.card_fill(frame.raw_fill)
            surface = self.make_card(frame, bg=frame.fill, fill=background, border=border, radius=px(10),
                                     inset=px(2))
            hover = self.card_fill(mix_color(background, p["text"], .07))
            title = tk.Button(surface.body, text=stage["label"].removeprefix("Waystones "), width=1,
                              command=lambda index=column: self._set("stage_index", index),
                              font=self.make_font(self.ui_font, 10, "bold"), anchor="center", justify="center",
                              padx=px(3), pady=0, fg=tone, bg=surface.fill, activeforeground=tone,
                              activebackground=hover, bd=0, cursor="hand2", highlightthickness=0,
                              highlightcolor=p["gold"])
            goal = STAGE_GOALS.get(stage["id"])
            caption_font = self.make_font(self.ui_font, 8)
            caption = tk.Label(surface.body, text=display_label(goal, language) if goal else "", justify="center",
                               font=caption_font, fg=p["text"] if selected else p["muted"],
                               bg=surface.fill, padx=px(3), cursor="hand2")
            if flat:
                # One line: the tier, then its goal.
                title.configure(width=0)
                title.pack(side="left", padx=(px(4), 0), pady=px(4))
                caption.configure(justify="left", anchor="w")
                caption.pack(side="left", fill="x", expand=True, pady=px(4))
            else:
                title.pack(fill="x", pady=(px(5), 0))
                caption.pack(fill="x", pady=(px(1), px(5)))
            caption.bind("<ButtonRelease-1>", lambda _event, button=title: button.invoke())
            if goal and self.term_tips:
                # Where the goal would wrap it leaves the card and shows on hover (Fabi, 18.12.2026: short lines).
                title.detail_at_point = lambda _x, _y, caption=caption, stage=stage: (
                    None if caption.winfo_manager() else (("tier", stage["id"]),
                                                           (stage["label"].removeprefix("Waystones "), caption["text"])))
                title.detail_viewport = title
                self.term_tips.register(title)
            surface.activate(title)
            surface.grid(row=0, column=column, sticky="nsew",
                         padx=self._bar_gap(column, columns, self.tile_gap, frame.pad), pady=frame.pad)
            title.atlas_surface, title.atlas_caption, caption.atlas_font = surface, caption, caption_font
            buttons.append(title)
            captions.append(caption)

        def wrap(event):
            for title, caption in zip(buttons, captions):
                limit = max(px(30), event.width // columns - px(14) - (title.winfo_reqwidth() if flat else 0))
                if flat:
                    if caption.winfo_pixels(caption["wraplength"]) != limit:
                        caption.configure(wraplength=limit)
                    continue
                # Upright cards: the goal in one line or not at all.
                fits = int(self.tk.call("font", "measure", caption.atlas_font, caption["text"])) <= limit
                if fits and not caption.winfo_manager():
                    title.pack_configure(pady=(px(5), 0))
                    caption.pack(fill="x", pady=(px(1), px(5)))
                elif not fits and caption.winfo_manager():
                    caption.pack_forget()
                    title.pack_configure(pady=px(5))

        frame.bind("<Configure>", wrap)
        self.stage_cards = buttons
        return buttons

    def _choose_progression_topic(self, key):
        top = self.text.index("@0,0")
        self.progression_topic = "" if key == self.progression_topic else key
        self.details = False
        self.render(top_index=top)

    def _progression_quest(self, stage, language):
        english = language == "en"
        anchor = PROGRESSION_QUEST_ANCHORS[self.stage_index]
        milestones = stage["milestones"]
        color = self.palette["gold"]
        title = self._quest_step_title(anchor, language)
        label = f'{"Next Atlas quest" if english else "Nächste Atlasaufgabe"} · {title}'
        if self.on_check and self.checklist is not None:
            checked = self.checklist["checked"]
            done = sum(bool(checked.get(self._task(line, f"{index}. ")))
                       for index, line in enumerate(milestones, start=1))
            label += f"  ·  {done}/{len(milestones)}"
        label += "  ▾" if self.progression_quest_open else "  ▸"
        card = (label, color, self.progression_quest_open, self._toggle_progression_quest)
        self.progression_quest_card = button = self._text_cards((card,), 1)[0]
        if self.on_check and self.checklist is not None:
            # Design C: the steps done of this quest as a ring beside its name.
            ring = progress_ring(button, self.px(26), done, len(milestones), self.palette["gold"],
                                 track=mix_color(self.palette["control"], self.palette["text"], .16))
            button.configure(image=ring, compound="left", padx=self.px(8))
            button.icon = ring
        label = "View quest steps" if english else "Zu den Questschritten"
        if not self.progression_quest_open:
            self._button(self.controls, label, lambda: self._open_progression_quest(anchor))
            return
        self._attach_next()
        with self._detail_block(color):
            switch = self._progression_checklist(stage, "milestones", "", language, ordered=True, defer_switch=True)
            link = self._button(self.text, label + " →", lambda: self._open_progression_quest(anchor))
            self.text.window_create("end", window=self._pill(link), align="center", padx=self.px(2))
            if switch is not None:
                self.text.window_create("end", window=self._pill(switch), align="center", padx=self.px(4))
            self.text.insert("end", "\n")

    # Where to go first: proposal B (Fabi, 20.12.2026) -------------------------------------------------------------

    def _preference(self, key, default=None):
        if self.preferences:
            return self.preferences[0](key, default)
        return self.local_preferences.get(key, default)

    def _save_preferences(self, **changes):
        if self.preferences:
            self.preferences[1](**changes)
        else:
            self.local_preferences.update(changes)

    def path_mode(self):
        mode = self._preference(PATH_MODE_PREFERENCE, "trade")
        return mode if mode in PATH_ORDER else "trade"

    def set_path_mode(self, mode):
        if mode not in PATH_ORDER or mode == self.path_mode():
            return
        self._save_preferences(**{PATH_MODE_PREFERENCE: mode})
        self.path_shown = None
        self.render(top_index=self.text.index("@0,0"))

    def _checked(self, task):
        return bool(self.on_check and self.checklist is not None and self.checklist["checked"].get(task))

    def _quest_step_done(self, ident):
        return self._checked(self._task_on("quests", ident))

    def _questline_done(self, ident):
        quest = next((quest for quest in self._questlines() if quest["id"] == ident), None)
        return bool(quest and quest["steps"]) and all(self._quest_step_done(step["id"]) for step in quest["steps"])

    def path_progress(self):
        """What the checklist knows as done for the path: a tier's milestones or the matching quest steps."""
        stages = self.data["progression"]["stages"]

        def tier_done(index):
            milestones = stages[index]["milestones"] if index < len(stages) else ()
            return bool(milestones) and all(self._checked(self._task_on("progression", line, f"{number}. "))
                                            for number, line in enumerate(milestones, start=1))

        return {"tower": tier_done(0) or self._quest_step_done("atlas-precursors.tower"),
                "master": any(self._questline_done(ident) for ident in PATH_MASTERS),
                "ash": tier_done(1) or self._quest_step_done("atlas-precursors.ash"),
                "divinity": tier_done(2) or self._quest_step_done("atlas-precursors.divinity")}

    def _show_path_step(self, step):
        """A click on a picture shows that step below the path; the step of now, or the shown one again, goes back."""
        top = self.text.index("@0,0")
        shown = self.path_shown[1] if self.path_shown and self.path_shown[0] == self.stage_index else self.path_now
        self.path_shown = None if step in (shown, self.path_now) else (self.stage_index, step)
        self.render(top_index=top)

    def _atlas_path(self, language):
        """Proposal B: "Where to first?" with the switch Softcore Trade / SSF, the path as round pictures and below it
        only the step of now (or the one clicked)."""
        tone = self.tab_colors.get("progression", self.palette["info"])
        mode = self.path_mode()
        progress = self.path_progress()
        order, states, now = atlas_path(self.stage_index, mode, progress)
        self.path_now = now
        shown = now
        if self.path_shown and self.path_shown[0] == self.stage_index and self.path_shown[1] in states:
            shown = self.path_shown[1]
        self._path_header(language, mode, tone)
        self.path_buttons = self._path_icons(order, states, shown, language, mode)
        self._path_step(shown, states, language, mode, progress, tone)

    def _path_header(self, language, mode, tone):
        p, px = self.palette, self.px
        outer = tk.Frame(self.text, bg=self.text["bg"])
        outer.detail_inset, outer.detail_right = self.detail_inset, self.detail_right
        row = tk.Frame(outer, bg=self.text["bg"])
        row.grid(row=0, column=0, sticky="ew")
        row.columnconfigure(0, weight=1)
        title = tk.Label(row, text=display_label(PATH_HEADING, language), anchor="w", bg=self.text["bg"],
                         fg=p["text"], font=self.make_font(self.ui_font, 11, "bold"), padx=0, pady=0)
        title.grid(row=0, column=0, sticky="w")
        # The switch as two small chips at the right: chosen in the theme's blue, never sand.
        bar = self._round_bar(row)
        bar.grid(row=0, column=1, sticky="e")
        self.path_mode_buttons = {}
        for column, key in enumerate(PATH_ORDER):
            selected = key == mode
            surface, button = self._card_button(bar, display_label(PATH_MODES[key], language), tone, selected,
                                                lambda key=key: self.set_path_mode(key), centered=True)
            button.configure(width=0, padx=px(9), font=self.make_font(self.ui_font, 9, "bold" if selected else "normal"),
                             fg=p["text"] if selected else p["muted"])
            surface.grid(row=0, column=column, sticky="nsew",
                         padx=self._bar_gap(column, len(PATH_ORDER), self.tile_gap, bar.pad), pady=bar.pad)
            self.path_mode_buttons[key] = button
        self.card_grids.append((outer, 1, ()))
        self._embed_line(outer)

    def _path_icons(self, order, states, shown, language, mode):
        """The steps as round pictures with their name below and a small arrow between them, like the goals of the
        Atlas planner: the step of now on the theme's blue, done ones with a green check, later ones dimmed."""
        p, px = self.palette, self.px
        outer = tk.Frame(self.text, bg=self.text["bg"])
        outer.detail_inset, outer.detail_right = self.detail_inset, self.detail_right
        frame = tk.Frame(outer, bg=self.text["bg"])
        frame.grid(row=0, column=0, sticky="ew")
        count = len(order)
        for column in range(2 * count - 1):
            if column % 2:
                frame.columnconfigure(column, weight=0)
            else:
                frame.columnconfigure(column, weight=1, uniform="atlas-path")
        font, bold = self.make_font(self.ui_font, 9), self.make_font(self.ui_font, 9, "bold")
        ground = mix_color(p["control"], "#000000", .35)
        size = px(PATH_ICON_SIZE)
        buttons = []
        for position, step in enumerate(order):
            state = states[step]
            ink = p["muted"] if state == "later" else p["text"]
            icon = disc_icon(frame, size, art=PATH_ART[step], glyph=PATH_GLYPHS[step], color=ink,
                             ground=p["active"] if state == "now" else ground, shade=.55 if state == "later" else 1.0,
                             badge=p["success"] if state == "done" else None)
            label = path_text(step, "short", language, mode, states)
            strong = step == shown
            button = tk.Button(frame, text=label, image=icon, compound="top", width=1,
                               command=lambda step=step: self._show_path_step(step),
                               font=bold if strong else font, fg=p["text"] if strong else ink,
                               activeforeground=p["text"], bg=self.text["bg"], activebackground=self.text["bg"],
                               justify="center", anchor="n", bd=0, padx=px(2), pady=px(3), cursor="hand2",
                               highlightthickness=0, relief="flat", overrelief="flat")
            button.icon = icon
            button.path_step, button.path_state = step, state
            button.goal_label, button.goal_font = label, bold if strong else font
            button.grid(row=0, column=2 * position, sticky="nsew")
            buttons.append(button)
            if position + 1 < count:
                arrow = tk.Label(frame, text="›", bg=self.text["bg"], fg=p["muted"],
                                 font=self.make_font(self.ui_font, 13, "bold"), padx=0, pady=0)
                arrow.grid(row=0, column=2 * position + 1, sticky="n", pady=(max(0, size // 2 - px(10)), 0))

        def wrap(event):
            limit = max(px(30), (event.width - px(14) * (count - 1)) // count - px(6))
            for button in buttons:
                caption = "\n".join(wrap_lines(self, button.goal_font, button.goal_label, limit))
                if button["text"] != caption:
                    button.configure(text=caption)

        frame.bind("<Configure>", wrap)
        self.card_grids.append((outer, 1, ()))
        self._embed_line(outer)
        return buttons

    def _path_step(self, step, states, language, mode, progress, tone):
        """The shown step: its state and title, one short line and its chips."""
        state = states[step]
        with self._detail_block(tone):
            self._line(path_text(step, "title", language, mode, states),
                       label=display_label(PATH_STATES[state], language), checkable=False)
            self._line(path_text(step, "note", language, mode, states), "muted", checkable=False)
            if step == "master":
                self._path_chips([(name, MASTER_QUEST_ART.get(ident), "atlas_master_hunt", ident,
                                   self._questline_done(ident))
                                  for ident, name in ((ident, ident.removeprefix("atlas-").title())
                                                      for ident in PATH_MASTERS)])
            elif step == "fortress":
                self._path_chips(self._boss_chips(language, progress))
            elif step == "leagues":
                self._path_chips(self._league_chips(language))
                if states.get("fortress") == "open":
                    # The Fortress goes on alongside up to its last boss.
                    chips = [chip for chip in self._boss_chips(language, progress) if not chip[4]]
                    if chips:
                        self.text.insert("end", display_label(PATH_STATES["open"], language) + "  ", "muted")
                        self._path_chips(chips)

    def _boss_chips(self, language, progress):
        done = {"atlas-precursors.ash": progress.get("ash") or progress.get("divinity") or self.stage_index >= 2,
                "atlas-precursors.divinity": progress.get("divinity")}
        return [(f"{self._quest_step_title(ident, language)} · {tier}", None, "boss", ident, bool(done[ident]))
                for ident, tier in PATH_BOSSES]

    def _league_chips(self, language):
        chips = []
        for quest in self._questlines():
            names = PATH_LEAGUES.get(quest["id"])
            if names:
                _, art, glyph = self._quest_visual(quest)
                chips.append((display_label(names, language), art, glyph, quest["id"],
                              self._questline_done(quest["id"])))
        return chips

    def _path_chips(self, chips):
        """Small chips in one wrapping line: (name, art, glyph, quest or step id, done). A click opens the quest."""
        if not chips:
            return
        p, px = self.palette, self.px
        fill = self.card_fill(mix_color(p["control"], p["text"], .08))
        for name, art, glyph, anchor, done in chips:
            chip = self._button(self.text, name, lambda anchor=anchor: self._open_progression_quest(anchor),
                                fill=fill, edge=fill)
            if done:
                icon = round_check(chip, px(16), True, p["success"])
            else:
                icon = disc_icon(chip, px(20), art=art, glyph=glyph, color=p["text"],
                                 ground=mix_color(p["control"], "#000000", .35))
            chip.configure(image=icon, compound="left", font=self.make_font(self.ui_font, 9), padx=px(6),
                           pady=px(2))
            chip.icon = icon
            chip.path_anchor, chip.path_done = anchor, done
            self.text.window_create("end", window=self._pill(chip), align="center", padx=px(2))
        self.text.insert("end", "\n")

    def tip_hidden(self, tip):
        hidden = self._preference("hidden_tips")
        return isinstance(hidden, list) and tip in hidden

    def _hidden_tips(self):
        hidden = self._preference("hidden_tips")
        return [item for item in hidden if isinstance(item, str)] if isinstance(hidden, list) else []

    def hide_tip(self, tip):
        hidden = self._hidden_tips()
        if tip not in hidden:
            self._save_preferences(hidden_tips=[*hidden, tip])
        self.target_tip_open = False
        self.render(top_index=self.text.index("@0,0"))

    def show_tip(self, tip):
        hidden = self._hidden_tips()
        if tip in hidden:
            self._save_preferences(hidden_tips=[item for item in hidden if item != tip])
        self.target_tip_open = True
        self.render(top_index=self.text.index("@0,0"))

    def _toggle_target_tip(self):
        top = self.text.index("@0,0")
        self.target_tip_open = not self.target_tip_open
        self.render(top_index=top)

    def _target_tip(self, stage, progression, language):
        """The tier's resistance and loot filter targets: one folded line with an i; open, the target tiles, the note
        and "Verstanden", which hides the tip; then only a small "Tipp zeigen" at the foot brings it back."""
        checkpoints = stage.get("checkpoints")
        if not checkpoints:
            return
        p, px = self.palette, self.px
        tip = TARGET_TIP.format(stage=stage["id"])
        if self.tip_hidden(tip):
            button = self._button(self.controls, display_label(TIP_SHOW, language), lambda: self.show_tip(tip))
            icon = hud_icon(button, "eye", px(13), p["muted"])
            button.configure(image=icon, compound="left", fg=p["muted"], font=self.make_font(self.ui_font, 9))
            button.icon = icon
            self.tip_show_button = button
            return
        opened = self.target_tip_open
        self.target_tip_card = self._tip_row(display_label(TARGET_TIP_TITLE, language) + ("  ▾" if opened else "  ▸"),
                                             opened, self._toggle_target_tip)
        if not opened:
            return
        self._attach_next()
        with self._detail_block(self.tab_colors.get("progression", p["info"])):
            self._metric_cards([self._metric_tile(name, value, language) for name, value in checkpoints.items()])
            note = progression.get("compact_notes", {}).get("note", {}).get(language) or self._text(progression["note"])
            self._line(note, "muted", checkable=False)
            understood = self._button(self.text, display_label(TIP_UNDERSTOOD, language), lambda: self.hide_tip(tip))
            self.text.window_create("end", window=self._pill(understood), align="center", padx=px(2))
            self.text.insert("end", "\n")
            self.tip_understood_button = understood

    def _tip_row(self, label, opened, command):
        """A quiet line: an i in a small ring and the tip's name, muted until it is open."""
        p, px = self.palette, self.px
        outer = tk.Frame(self.text, bg=self.text["bg"])
        outer.detail_inset, outer.detail_right = self.detail_inset, self.detail_right
        row = tk.Frame(outer, bg=self.text["bg"])
        row.grid(row=0, column=0, sticky="ew")
        row.columnconfigure(1, weight=1)
        ring = disc(row, px(18), self.card_fill(p["control"]), p["muted"], max(1, px(1.2)))
        badge = tk.Label(row, image=ring, text="i", compound="center", bg=self.text["bg"], fg=p["text"],
                         font=self.make_font(self.ui_font, 8, "bold"), bd=0, padx=0, pady=0, cursor="hand2")
        badge.ring = ring
        badge.grid(row=0, column=0, padx=(px(6), 0))
        button = tk.Button(row, text=label, command=command, width=1, anchor="w", justify="left",
                           font=self.make_font(self.ui_font, 9, "bold" if opened else "normal"),
                           fg=p["text"] if opened else p["muted"], activeforeground=p["text"],
                           bg=self.text["bg"], activebackground=self.text["bg"], bd=0, relief="flat",
                           overrelief="flat", highlightthickness=0, padx=px(6), pady=px(2), cursor="hand2")
        button.grid(row=0, column=1, sticky="ew")
        # A click on the i opens the tip too; invoke() makes it a click target of the HUD in the game.
        badge.invoke = button.invoke
        badge.bind("<ButtonRelease-1>", lambda _event: button.invoke())
        button.row_indent = px(30)
        button.tip_badge = badge
        self.card_grids.append((outer, 1, (button,)))
        self._embed_line(outer)
        return button

    def _toggle_progression_quest(self):
        top = self.text.index("@0,0")
        self.progression_quest_open = not self.progression_quest_open
        self.render(top_index=top)

    def _progression_sections(self, key, stage, progression, language, tone):
        english = language == "en"
        scope = ("progression", stage["id"], key)
        if key == "supplies":
            self._supplies(language, tone)
            return
        if key == "entry":
            # Every section folded until one is clicked (Fabi, 18.12.2026), the first Atlas step too.
            default = ""
            if self.stage_index == 0:
                self._website_section_cards("atlas-entry", scope, tone, default=default)
            title = "Playing this tier" if english else "So spielst du diese Stufe"
            self._guide_section(scope, "tier", title, tone, lambda: self._tier_steps(stage), default=default)
            self._website_section_cards("progression", scope, tone, default=default)
            quick = stage.get("quick")
            if quick:
                title = "Gear to farm" if english else "Ausrüstung farmen"
                self._guide_section(scope, "farming", title, tone, lambda: self._line(quick["farm"]),
                                    default=default)
        else:
            title = "Map tactics" if english else "Spielweise"
            self._guide_section(scope, "tactics", title, tone,
                                lambda: self._progression_checklist(stage, "veteran", "", language))
            title = "Tablet slots" if english else "Tafelplätze" if language == "de" else "Tablet-Slots"
            self._guide_section(scope, "slots", title, tone,
                                lambda: self._progression_tablet_slots(progression, language))
            self._website_section_cards("atlas-details", scope, tone)
            if progression.get("farming"):
                self._button(self.controls, "Bases & iLvl" if english else "Basen & iLvl",
                             self._toggle_farming)

    def _choose_supply(self, supply):
        top = self.text.index("@0,0")
        self.supply = "" if supply == self.supply else supply
        self.render(top_index=top)

    def _supplies(self, language, tone):
        """What runs out: the maps known to give more of it, each with its reason and source (verified or the
        number of players who reported it), and the verified rules that hold on every map."""
        from poe2_map_tips_ui import badge_text, tip_text

        english = language == "en"
        tips = self.map_tips_source()
        self._line("What are you looking for?" if english else "Was suchst du?", "decision", checkable=False)
        choices = [(supply_label(SUPPLY_LABELS[supply], language), tone, supply == self.supply,
                    lambda supply=supply: self._choose_supply(supply)) for supply in SUPPLIES]
        self.supply_cards = self._text_cards(choices, 3)
        if not self.supply or tips is None:
            return
        rows = tips.maps_for(self.supply)
        rules = tips.general(self.supply)
        with self._detail_block(tone):
            for map_id, tip in rows[:10]:
                name = self.map_title(map_id)
                if self.open_map:
                    link = self._button(self.text, name + " →", lambda map_id=map_id: self.open_map(map_id))
                    self.text.window_create("end", window=self._pill(link), align="center", padx=self.px(2))
                else:
                    self.text.insert("end", name, "decision")
                self.text.insert("end", "  " + badge_text(tip, language) + "\n", "muted")
                self._line(tip_text(tip, language), checkable=False, glossary=False)
            for rule in rules:
                shown = {**rule, "badge": "verified", "count": 0}
                self._line(f'{rule["text"][language]} ({badge_text(shown, language)})', "muted", checkable=False,
                           glossary=False)
            if not rows:
                self._line("No map is known for this yet. In a map, the campaign page asks what you noticed: from "
                           "10 reports the Runbook shows it here." if english else
                           "Dazu ist noch keine Map bekannt. In einer Map fragt die Kampagnenseite, was dir aufgefallen "
                           "ist: Ab 10 Meldungen zeigt das Runbook es hier.", "muted", checkable=False, glossary=False)

    def _progression_tablet_slots(self, progression, language):
        slots = " · ".join(f'{row["waystone_mods"]} → {row["slots"]}' for row in progression["tablet_slots"])
        self._line(slots, "value", label=self._text("Waystone mods → Tablet slots"), checkable=False)
        self._progression_note(progression, "city_bonus", language)

    def _progression_note(self, progression, field, language):
        full = progression[field]
        short = progression.get("compact_notes", {}).get(field, {}).get(language)
        compact = self._variant_heading("", short, full, ("atlas-progression-note", field), body_tag=None)
        self._line(short if compact else full, task=self._task(full))

    def _progression_checklist(self, stage, field, title, language, *, ordered=False, defer_switch=False):
        original = stage[field]
        compact_key = "compact_milestones" if field == "milestones" else "compact_advanced"
        brief = stage.get(compact_key, {}).get(language, ())
        if len(brief) != len(original):
            brief = original
        use_compact = self._variant_heading(title, brief, original,
                                            ("atlas-progression", stage["id"], field), ordered=ordered,
                                            color_terms=field != "milestones", defer_switch=defer_switch)
        switch = self.deferred_switch
        if not use_compact:
            self._list(original, ordered=ordered)
            return switch
        for index, (canonical, line) in enumerate(zip(original, brief), start=1):
            prefix = f"{index}. " if ordered else "•  "
            self._line(prefix + self._text(line), "list", task=self._task(canonical, prefix))
        return switch

    def select_progression_target(self, anchor):
        anchor = anchor.removeprefix("#")
        topics = {"basis": "entry", "veteran": "advanced"}
        for index, path in enumerate(PROGRESSION_ANCHORS.values()):
            if anchor == path or anchor.startswith(path + "-"):
                self.stage_index = index
                topic = anchor.removeprefix(path + "-")
                if topic in topics:
                    self.progression_topic = topics[topic]
                else:
                    self.progression_quest_open = True
                return
        if anchor == "atlas-start":
            self.stage_index, self.progression_topic = 0, "entry"

    def _open_progression_quest(self, anchor):
        self.select_quest_target(anchor)
        self.on_tab_select("quests")

    def _tier_steps(self, stage):
        quick = stage.get("quick", {})
        short = quick.get("veteran", stage.get("veteran"))
        full = stage["basis"]
        if stage["id"] != "early":
            full = [*quick.get("basis", ()), *full]
        use_compact = self._variant_heading("", short, full, ("progression", stage["id"]))
        if use_compact and isinstance(short, dict):
            for label, tip in short.items():
                self._line(tip, label=self._text(label), label_tag="warning" if label == "Reroll" else "decision")
        else:
            self._list((short if use_compact else full) or ())

    def _toggle_tiers(self):
        self._set("lower_tiers", not self.lower_tiers)

    def _crafting(self, affix_only=False):
        self._web_guide("#guide-crafting")
        data = self.data["crafting"]
        english = self.get_language() == "en"
        color = self.tab_colors.get(self.tab, self.palette["gold"])
        if not affix_only:
            self._view_header("Crafting guides" if english else "Crafting-Guides", color, None, "build")
            self._control_cards([(self._text(label), color, self.craft_view == view,
                                  lambda view=view: self._set("craft_view", view))
                                 for view, label in (("steps", "Crafting Steps"), ("layers", "Special Layers"))])
        fields = FlowRow(self.selectors, bg=self.palette["bg"])
        fields.pack(fill="x", pady=(5, 0))
        if not affix_only and self.craft_view == "layers":
            layers = data["special_layers"]
            self._dropdown("Crafting layer", "layer_index", [item["label"] for item in layers], parent=fields)
            layer = layers[self.layer_index]
            short, full = layer.get("veteran"), layer.get("basis")
            use_compact = self._variant_heading(layer["label"], short, full, ("crafting-layer", layer["id"]),
                                                 body_tag=None)
            self._line((short if use_compact else full) or "")
            if self.details:
                for example in layer["examples"]:
                    self._line(example["label"], "value")
                    self._line(example["text"])
            self._website_sections("crafting")
            self._detail_button("Examples & eligible items")
            return
        slots, builds = data["slots"], data["builds"]
        self._dropdown("Item slot", "slot_index", [item["label"] for item in slots], parent=fields)
        self._dropdown("Build", "build_index", ["All builds"] + [item["label"] for item in builds], parent=fields)
        slot = slots[self.slot_index]
        build = builds[self.build_index - 1] if self.build_index else None
        if not affix_only and self.craft_view == "steps":
            title = f'{self._text(slot["label"])} · {self._text("Crafting Steps")}'
            short, full = slot.get("veteran_craft"), slot.get("basis_craft")
            use_compact = self._variant_heading(title, short, full, ("crafting-steps", slot["id"]), ordered=True)
            self._list((short if use_compact else full) or (), ordered=True)
            if build:
                self._line(build["label"], "heading")
                self._line(build["priorities"], checkable=False)
            self._website_sections("crafting")
            return
        groups = set(build.get("affix_groups", [build["id"]])) if build else set()
        rows = []
        for mod in data["affixes"]:
            if slot["id"] not in mod["slots"] or groups and mod["builds"] and not groups.intersection(mod["builds"]):
                continue
            for group in TIERS.get(mod["id"], []):
                rows.append((mod, group))
        self._website_sections("affixes")
        self._line(data["tier_note"], "muted", checkable=False)
        if build:
            self._line(build["priorities"], "muted")
        if not rows:
            self._line("No curated base affixes for this selection.")
        for mod, group in rows[self.page * 3:(self.page + 1) * 3]:
            self._line(f'{self._text(mod["label"])} · {self._text(mod["side"])}', "item_mod", checkable=False)
            self._line(" / ".join(self._text(source["label"]) for source in group["sources"]) + (
                " · " + self._text(group["restriction"]) if group.get("restriction") else ""), "muted", checkable=False)
            for tier in (group["rows"] if self.lower_tiers else group["rows"][:1]):
                game = f'T{tier["game_tier"]}' if tier.get("game_tier") else self._text("Unverified")
                self._line(f'#{tier["rank"]} · {self._text("In-game tier")} {game} · iLvl {tier["ilvl"]}', "muted", checkable=False)
                self._line(tier["roll"], "item_mod", checkable=False)
            if group.get("count", 3) in (1, 2):
                self._line(f'{group["count"]} {self._text("tiers in pool")}', "muted", checkable=False)
        self._button(self.controls, "Top 3", self._toggle_tiers, self.lower_tiers)
        self._pager(len(rows), 3)

    def _copy(self, pattern, button):
        try:
            self.clipboard_clear()
            self.clipboard_append(pattern)
            button.configure(text=self._text("Copied!"), fg=self.palette["success"])
        except tk.TclError:
            button.configure(text=self._text("Copy failed"), fg=self.palette["danger"])
        previous_job = self.copy_feedback_jobs.pop(button, None)
        if previous_job is not None:
            self.after_cancel(previous_job)

        def reset_feedback():
            self.copy_feedback_jobs.pop(button, None)
            if button.winfo_exists():
                button.configure(text=self._text("Copy"), fg=self.palette["text"])

        self.copy_feedback_jobs[button] = self.after(1600, reset_feedback)

    def _tablet_rules(self, language):
        for rule in TABLET_RULES:
            self._line("•  " + display_label(rule, language), "list", checkable=False)

    def _choose_tablet_strategy(self, index):
        self.preset_index = None if index == self.preset_index else index
        preset = self.data["tablets"]["presets"][index]
        if self.preset_index is not None and preset["id"] == "ritual-farming":
            self.focus_title = self._text(preset["label"])
        self.render(top_index=self.text.index("@0,0"))

    def _tablet_preset_available(self, preset):
        return not preset.get("experimental") or self.allow_experimental()

    def _tablet_strategy_detail(self, data, preset, tone):
        if preset["id"] == "ritual-farming":
            self.ritual_setup.render(self, self.data, preset, tone)
            return
        english = self.get_language() == "en"
        scope = ("tablet-preset", preset["id"])
        with self._detail_block(tone):
            self._line(preset["setup"], checkable=False)
        if sections := preset.get("sections"):
            for section in sections:
                key = section["id"]
                self._guide_section(scope, key, section["label"], tone,
                                    lambda section=section, key=key: self._tablet_strategy_steps(section, (*scope, key)))
        else:
            self._guide_section(scope, "steps", "Step by step" if english else "Ablauf", tone,
                                lambda: self._tablet_strategy_steps(preset, scope))
        title = "Affix priorities" if english else "Affix-Prioritäten"
        self._guide_section(scope, "priorities", title, tone, lambda: self._tablet_strategy_affixes(data, preset))
        self._website_section_cards("tablets", scope, tone)

    def _tablet_strategy_steps(self, section, scope):
        short, full = section.get("veteran"), section.get("basis")
        use_compact = self._variant_heading("", short, full, scope)
        self._list((short if use_compact else full) or ())

    def _tablet_strategy_affixes(self, data, preset):
        all_affixes = {mod["id"]: mod for item in data["types"] for mod in item["affixes"]}
        for id_ in preset["priorities"]:
            self._line("•  " + self._text(all_affixes[id_]["label"]), "list", checkable=False)

    def atlas_state(self):
        """The Atlas tree's state, shared by the page and the Atlas planner window; made from the saved own tree."""
        if self.atlas_tree_state is None:
            load = (self.atlas_tree_store or (None, None))[0]
            self.atlas_tree_state = AtlasTreeState(saved=load() if load else None)
        return self.atlas_tree_state

    def save_atlas_state(self, state=None):
        save = (self.atlas_tree_store or (None, None))[1]
        if save:
            save((state or self.atlas_state()).to_dict())

    def _atlas_tree(self):
        self.atlas_tree_page = AtlasTreePage(self, self.atlas_state(), on_change=self.save_atlas_state)

    def _farm(self):
        """The Farm (Fabi, 20.12.2026): the chosen farming strategy with its tablets and the check of own ones."""
        from poe2_farm_page import FarmPage
        self.atlas_tree_page = None
        FarmPage(self, self.atlas_state(), on_change=self.save_atlas_state)

    def farm_map_changed(self, in_map):
        """The player went into a map or out of it: in a map the Farm's card folds and the ticks of Kaufen and
        Öffnen start again for the next map; outside it opens again."""
        from poe2_farm_page import clear_map_checks
        self.farm_folded = None
        if in_map:
            clear_map_checks(self._preference, self._save_preferences)
        if self.tab == "farm" and self.rendered_tab == "farm" and self.winfo_ismapped():
            self.render(top_index=self.text.index("@0,0"))
        elif self.tab == "farm":
            self.invalidate()

    def _device_strategies(self, presets, tone):
        """The farming strategies of the Atlas guide, each opening its own detail."""
        data = self.data["tablets"]
        for index, preset in enumerate(presets):
            if not self._tablet_preset_available(preset):
                continue
            selected = index == self.preset_index
            card = (self._text(preset["label"]), tone, selected,
                    lambda index=index: self._choose_tablet_strategy(index),
                    *FARM_STRATEGY_ART.get(preset["id"], (TABLET_ART, "atlas_tablets")))
            if selected and preset["id"] == "ritual-farming" and self.focus_title == card[0]:
                self.guide_section_index = self.text.index("end-1c")
            self._text_cards((card,), 1)
            if selected:
                self._attach_next()
                self._tablet_strategy_detail(data, preset, tone)
        language = self.get_language()
        self._guide_section(("tablets",), "rules", display_label(TABLET_RULES_TITLE, language), tone,
                            lambda: self._tablet_rules(language))

    def _device_crafting(self):
        crafting = self.data["tablets"]["crafting"]
        short, full = crafting.get("veteran"), crafting.get("basis")
        use_compact = self._variant_heading("", short, full, ("tablet-crafting",), ordered=True)
        self._list((short if use_compact else full) or (), ordered=True)
        self._line(crafting["caveat"], "warning")

    def _widest_word(self, font, labels):
        return max((int(self.tk.call("font", "measure", font, word)) for label in labels for word in label.split()),
                   default=0)

    def _word_columns(self, labels, columns, *, font=None, reserve=0):
        """Use fewer columns when a single word would otherwise be split inside a card."""
        width = self.text.winfo_width()
        if width <= 1:
            width = max(self.winfo_width(), self.master.winfo_width(), self.px(270))
        font = font or self.make_font(self.ui_font, 10, "bold")
        widest = max((int(self.tk.call("font", "measure", font, word)) for label in labels for word in label.split()),
                     default=0)
        while columns > 1 and width // columns - self.px(32) - reserve < widest:
            columns -= 1
        return columns

    def _open_farm(self, section="", *, tablets=False):
        if section:
            self.guide_sections[("farm",)] = section
        if tablets:
            self.farm_tablets_open = self.farm_tablets_jump = True
        self.on_tab_select("farm")

    def atlas_link(self, kind, target):
        """Name, art and action of a link of an Atlas tree goal (poe2_atlas_tree.goal_links) into the other Endgame
        tabs and the Lexicon; None when the Endgame data has no such entry or a setting hides it."""
        tablets = (self.data or {}).get("tablets", {})
        if kind == "device":
            # The Farm with its tablets unfolded (the planner's Map Device strip leads there).
            name = display_label(ATLAS_TABS["farm"][0], self.get_language())
            return name, TABLET_ART, lambda: self._open_farm(tablets=True)
        if kind == "preset":
            entry = next((item for item in tablets.get("presets", ()) if item["id"] == target), None)
            if entry is None or not self._tablet_preset_available(entry):
                return None
            return self._text(entry["label"]), TABLET_ART, lambda: self._open_tablet_strategy(target)
        if kind == "map":
            open_map = getattr(self, "open_map", None)
            return ("", "", (lambda: open_map(target))) if open_map else None
        if kind == "lexicon":
            open_term = getattr(self, "open_term", None)
            return ("", "", (lambda: open_term(target))) if open_term else None
        return None

    def _open_tablet_strategy(self, preset_id):
        presets = self.data["tablets"]["presets"]
        self.preset_index = next((index for index, item in enumerate(presets) if item["id"] == preset_id), None)
        self._open_farm("strategies")

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("schema_version") == 1 and all(key in data for key in ("progression", "crafting", "tablets")):
                self.data = data
        except (OSError, ValueError, AttributeError):
            self.data = None

    def invalidate(self):
        self.rendered_mode = None

    def set_encounter(self, encounter):
        if encounter != self.encounter:
            self.encounter = encounter
            if not encounter and self.tab == "boss":
                self.tab = "progression"
            self.invalidate()

    def _boss(self):
        if not self.encounter:
            self.tab = "progression"
            self._progression()
            return
        language = self.get_language()
        if self.embedded_navigation:
            label = "← Back to Atlas" if language == "en" else "← Zurück zum Atlas"
            self._button(self.selectors, label, lambda: self._set("tab", "progression"))
        translation = self.encounter.get("de", {}) if language == "hybrid" else self.encounter.get(language, {})
        if language == "hybrid":
            translation = {key: value for key, value in translation.items() if key != "name"}
        boss = {**self.encounter, **translation}
        self._line(boss["name"], "heading")
        with self._detail_block(self.tab_colors.get("boss", self.palette["danger"])):
            self._line(ui_text("Angriffe & Phasen", language), "warning")
            self._line(boss["cue"], label=ui_text("Signal", language))
            self._line(boss["response"], label=ui_text("Reaktion", language), label_tag="response")
            if boss.get("window"):
                self._line(boss["window"], label=ui_text("Konter", language), label_tag="response")
            self._line()
            self._line(ui_text("Fundort", language), "heading")
            for zone in boss["areas"]:
                url = boss.get("areaUrl")
                if url:
                    if language == "de":
                        url = url.replace("poe2db.tw/us/", "poe2db.tw/de/")
                    self._button(self.controls, area_label(zone, language) + " ↗",
                                 lambda url=url: webbrowser.open(url)).configure(fg=self.palette["gold"])
                else:
                    self._line(area_label(zone, language))
        self._button(self.controls, ui_text("Quellen", language),
                     lambda: webbrowser.open(boss["source"])).configure(fg=self.palette["muted"])

    def _scroll_extent(self, first, last):
        self._schedule_reader_decoration()
        footer_height = self.control_buttons.winfo_reqheight()
        if self.scrollbar.winfo_manager():
            footer_height = max(footer_height, self.scrollbar.winfo_reqheight())
        # A stale viewport from the preceding geometry pass would toggle the inline arrows again.
        if not self.winfo_ismapped() or self.controls.winfo_height() == footer_height:
            self.scrollbar.extent(first, last)
        if self.on_view_change:
            self.on_view_change()
        self._schedule_fit()

    def _schedule_fit(self, event=None):
        if not self.fit_height or self.fit_job is not None:
            return
        if self.layout_pending:
            self.fit_job = self.after(self.layout_pending, self._queue_fit)
        else:
            self._queue_fit()

    def _queue_fit(self):
        self.fit_job = self.after_idle(self._fit)

    @property
    def covering(self):
        return self.cover is not None and bool(self.cover.winfo_manager())

    def _cover_content(self):
        delay = self.layout_delay()
        if not delay:
            return
        if self.cover is None:
            self.cover = tk.Frame(self, bd=0, highlightthickness=0)
        self.cover.configure(bg=self.palette["bg"])
        self.cover.place(x=0, y=0, relwidth=1, relheight=1)
        self.cover.lift()
        if self.cover_job is not None:
            self.after_cancel(self.cover_job)
        self.cover_deadline = time.monotonic() + ATLAS_COVER_LIMIT_MS / 1000
        self.cover_signature = None
        self.cover_stable = 0
        self.cover_job = self.after(delay, self._uncover_when_arranged)

    def _uncover_when_arranged(self):
        self.cover_job = None
        # Fitting the HUD height shows more lines, whose embedded cards are created only then.
        signature = (self.winfo_toplevel().winfo_height(), self.text.winfo_width(), self.text.winfo_height(),
                     len(self.text.window_names()))
        # Hiding the scroll arrows can still enlarge the reader after one quiet poll.
        self.cover_stable = self.cover_stable + 1 if signature == self.cover_signature else 0
        self.cover_signature = signature
        settled = self.cover_stable >= 2
        waiting = time.monotonic() < self.cover_deadline
        if waiting and (not settled or self.fit_job is not None or self.variant_resize_job is not None
                        or self.scroll_target_job is not None or self._arrangement_pending()):
            self.cover_job = self.after(ATLAS_COVER_POLL_MS, self._uncover_when_arranged)
            return
        self.cover.place_forget()

    def _arrangement_pending(self):
        if self.text.winfo_height() < self.text.winfo_reqheight():
            # The reader is squeezed while a new HUD height propagates.
            return True
        stack = [self]
        while stack:
            current = stack.pop()
            for child in current.winfo_children():
                manager = child.winfo_manager()
                if not manager or child is self.cover:
                    continue
                if manager == "text" and not child.winfo_ismapped():
                    # Embedded windows outside the visible lines stay unmapped.
                    if current.bbox(child) is None:
                        continue
                    return True
                if not child.winfo_ismapped() or child.winfo_height() <= 1 < child.winfo_reqheight():
                    return True
                stack.append(child)
        return False

    def destroy(self):
        if self.reader_decoration_job is not None:
            self.after_cancel(self.reader_decoration_job)
        if self.variant_resize_job is not None:
            self.after_cancel(self.variant_resize_job)
            self.variant_resize_job = None
        if self.fit_job is not None:
            self.after_cancel(self.fit_job)
            self.fit_job = None
        if self.scroll_target_job is not None:
            self.after_cancel(self.scroll_target_job)
            self.scroll_target_job = None
        if self.cover_job is not None:
            self.after_cancel(self.cover_job)
            self.cover_job = None
        for job in self.copy_feedback_jobs.values():
            self.after_cancel(job)
        self.copy_feedback_jobs.clear()
        super().destroy()

    def _fit(self):
        self.fit_job = None
        settled = self.layout_pending
        self.layout_pending = 0
        if not self.winfo_ismapped():
            return
        if self.fit_height:
            pixels = self.text.tk.call(str(self.text), "count", "-update", "-ypixels", "1.0", "end")
            if pixels:
                # Measure the controls independently of the current viewport height. During a
                # resize, the toplevel and its packed children can report different layout passes.
                controls = tuple(widget for widget in (self.nav, self.selectors, self.controls) if widget.winfo_manager())
                # The previous viewport can still have scroll arrows at this point.
                footer = self.control_buttons.winfo_reqheight()
                chrome = footer + sum(widget.winfo_reqheight() for widget in controls if widget is not self.controls)
                for widget in (*controls, self.text.master):
                    padding = widget.pack_info()["pady"]
                    chrome += sum(padding) if isinstance(padding, tuple) else 2 * int(padding)
                text_padding = int(self.text.cget("pady")) + int(self.text.cget("highlightthickness"))
                text_height = pixels + 2 * text_padding
                # The reader frame and the controls share one layout pass, the text inside lags behind.
                # Mixing both counted the arrow row twice: the arrows vanished and came back endlessly.
                arrow_space = max(0, self.controls.winfo_height() - footer)
                if self.scrollbar.winfo_manager() and self.text.master.winfo_height() + arrow_space >= text_height:
                    self.scrollbar.grid_remove()
                self.fit_height(chrome + text_height)
        if settled and self.on_view_change:
            self.on_view_change()

    def _focus_search_result(self):
        title = self.focus_title
        if not title:
            return
        for section in self.data.get("website_sections", ()):
            if title not in section["title"].values():
                continue
            placement = section["placement"]
            if placement == "atlas-details":
                self.progression_topic = "advanced"
            elif placement == "atlas-entry":
                self.stage_index, self.progression_topic = 0, "entry"
            elif placement == "progression":
                self.progression_topic = "entry"
            elif placement == "tablets":
                self.guide_sections[("farm",)] = "strategies"
                if self.preset_index is None:
                    self.preset_index = 0
                preset = self.data["tablets"]["presets"][self.preset_index]
                self.guide_sections[("tablet-preset", preset["id"])] = section["id"]
            if placement in ("atlas-entry", "progression", "atlas-details"):
                stage = self.data["progression"]["stages"][self.stage_index]
                self.guide_sections[("progression", stage["id"], self.progression_topic)] = section["id"]
            return

        crafting = self.data["crafting"]
        tablets = self.data["tablets"]
        selectors = {
            "progression": (("stage_index", self.data["progression"]["stages"], {}),),
            "crafting": (("slot_index", crafting["slots"], {"craft_view": "steps"}),
                         ("layer_index", crafting["special_layers"], {"craft_view": "layers"})),
            "farm": (("preset_index", tablets["presets"], {}),),
        }
        for field, rows, view in selectors.get(self.tab, ()):
            for index, row in enumerate(rows):
                if field == "preset_index" and not self._tablet_preset_available(row):
                    continue
                if self._text(row["label"]) == title:
                    setattr(self, field, index)
                    for key, value in view.items():
                        setattr(self, key, value)
                    if field == "preset_index":
                        self.guide_sections[("farm",)] = "strategies"
                    self.page = 0
                    return
        if self.tab == "farm":
            # A tablet base from the search: its affixes.
            from poe2_tablets import base_name, load_tablets
            bases = load_tablets()["bases"]
            found = next((key for key in bases for language in ("de", "en") if base_name(key, language) == title),
                         None)
            if found:
                self.device_explore = found
                self.guide_sections[("farm",)] = "explore"

    def render(self, *, scroll=0, top_index=None):
        if self.variant_resize_job is not None:
            self.after_cancel(self.variant_resize_job)
            self.variant_resize_job = None
        self.variant_content_width = None
        if self.fit_job is not None:
            self.after_cancel(self.fit_job)
            self.fit_job = None
        self.layout_pending = self.layout_delay() if self.fit_height else 0
        # A tab of an older Runbook (the Map Device, the Tablets) opens the Farm in its place.
        self.tab = ATLAS_TAB_ALIASES.get(self.tab, self.tab)
        self._cover_content()
        if self.scroll_target_job is not None:
            self.after_cancel(self.scroll_target_job)
            self.scroll_target_job = None
        if self.keep_top_job is not None:
            self.after_cancel(self.keep_top_job)
            self.keep_top_job = None
        self._configure_gaps()
        self.rendered_mode = self.mode
        self.rendered_compact = self.default_compact
        self.rendered_language = self.get_language()
        self.rendered_tab = self.tab
        for parent in (self.selectors, self.control_buttons):
            for child in parent.winfo_children():
                child.destroy()
        accent = self.tab_colors.get(self.tab, self.palette["gold"])
        heading = self.palette["gold"] if self.tab == "progression" else accent
        # Endgame pages keep the reader see-through: only cards, buttons and detail blocks carry a surface.
        see_through = self.tab in {*ATLAS_TABS, "boss"}
        modern = see_through or self.tab == "crafting"
        self.scrollbar.colors(self.palette["control"], self.palette["gold"])
        self.text.tag_configure("heading",
                                foreground=heading if self.color_headings else self.palette["text"],
                                background=self.card_fill(mix_color(self.palette["control"], accent, 0.18))
                                if self.tint_sections and not modern else "")
        self.text.tag_configure("decision", foreground=accent if self.color_headings else self.palette["text"])
        self.text.tag_configure("atlas-card-line", background=self.card_fill(mix_color(self.palette["control"], accent, 0.08))
                                if self.tint_sections else "")
        surface = self.palette["bg"] if see_through else self.reader_surface
        self.text.configure(state="normal", bg=surface, highlightthickness=0 if modern else self.card_border)
        self.progression_cards.clear()
        self.quest_categories.clear()
        self.quest_choices.clear()
        self.card_grids.clear()
        # The last target tiles would otherwise keep their whole destroyed page until the next ones.
        self.metric_frame, self.metric_tips = None, []
        self.path_buttons, self.path_mode_buttons = [], {}
        self.target_tip_card = self.tip_show_button = self.tip_understood_button = None
        self.detail_backgrounds.clear()
        self.detail_surfaces.clear()
        self.detail_inset = self.detail_right = self.detail_depth = 0
        self.detail_tag_names = None
        self.guide_section_index = ""
        self.tablet_goal_index = ""
        for window in self.text.window_names():
            self.text.nametowidget(str(window)).destroy()
        self.text.delete("1.0", "end")
        self.quest_steps.clear()
        self.quest_detail_index = ""
        if self.data is None:
            self._load()
        if self.data is None:
            self._line("Atlas data could not be loaded.", "warning")
            self._button(self.controls, "Retry", self.render)
        else:
            if self.preset_index is not None and not self._tablet_preset_available(
                    self.data["tablets"]["presets"][self.preset_index]):
                self.preset_index = None
            self._focus_search_result()
            if self.embedded_navigation:
                self._render_tabs()
            {
                "progression": self._progression, "crafting": self._crafting,
                "affixes": lambda: self._crafting(affix_only=True),
                "boss": self._boss, "quests": self._quests,
                "farm": self._farm, "tree": self._atlas_tree,
            }[self.tab]()
        if self.selectors.winfo_children():
            self.selectors.pack(before=self.text.master, fill="x")
        else:
            self.selectors.pack_forget()
        spacer = "block-gap" in self.text.tag_names("end-2c")
        self.text.delete("end-2c", "end-1c")
        if spacer:
            # The last line of the reader stays: as the closing spacer it keeps the block gap
            # instead of a full empty line at the end of the page.
            self.text.tag_add("block-gap", "end-1c")
        self.text.configure(state="disabled")
        target, self.focus_title = self.focus_title, None
        index = self.guide_section_index or (
            self.text.search(target, "1.0", stopindex="end", nocase=True) if target else "")
        if target and self.tablet_goal_index:
            index = self.tablet_goal_index
        quest_jump = self.tab == "quests" and self.quest_jump
        if quest_jump:
            index = self.quest_steps.get(self.quest_step, self.quest_detail_index)
            self.quest_jump = False
        self._fit_card_grids()
        if index and (quest_jump or self.guide_section_index):
            self.scroll_target_job = self.after_idle(self._scroll_to_target, index)
        elif index or top_index:
            self.text.yview(index or top_index)
            reached = self.text.index("@0,0")
            if top_index and not index and self.text.compare(reached, "<", f"{top_index} linestart"):
                # New cards take their size only when Tk is idle; until then the page is too short to keep the
                # line that was on top there, so it is put back once they have it.
                self.keep_top_job = self.after_idle(self._keep_top, top_index, reached)
        else:
            self.text.yview_moveto(scroll)
        self.control_buttons.reflow()
        self._schedule_fit()

    def _keep_top(self, top, reached):
        self.keep_top_job = None
        if not self.text.winfo_exists() or self.scroll_target_job is not None:
            return
        # Only while nothing else moved the page since.
        if self.text.index("@0,0") != reached:
            return
        self.text.update_idletasks()
        self.text.yview(top)
        self._schedule_reader_decoration()

    def _scroll_to_target(self, index, ensure_visible=False):
        self.scroll_target_job = None
        # A newly displayed group can still be resizing its embedded Tk windows.
        self.text.update_idletasks()
        if not self.text.winfo_exists() or self.scroll_target_job is not None:
            return
        if ensure_visible:
            # The whole paragraph where it fits, its start in any case.
            self.text.see(f"{index} lineend")
            self.text.see(index)
        else:
            self.text.yview(index)
        self._schedule_reader_decoration()
