"""The hideout page of the tab "Gebiet" (Fabi's choice on L25, 18.12.2026): one block for what one plays now.

- "atlas", Nächste Map: the Atlas planner has a goal. The maps that serve it best (poe2_map_advice.judge, for Abyss
  with the pits of the Abyss list), the tablets of the goal's Map Device plan with what they fetch on the trade
  site (poe2_tablets.json) and the ways to the map index and the Atlas planner.
- "build", Build-Check: no Atlas goal, but the chosen build guide is in use. Its phase with the open tasks, as the
  build page counts them, and when the next phase starts.
- "market", Markt-Bilanz: neither. Divine in Exalted now and 24 hours ago with its course, and the biggest moves of
  the currency that is traded. What tablets fetch stands with the next map (Fabi, 18.12.2026).

A guide is in use when its phase is the one for the character's level or a later one. An earlier phase (Act 1 while
mapping) or a campaign phase in the endgame means the guide lies there unused. The menu band above the block picks
another one; the pick holds until one taps the automatic block's tab or enters another area (Fabi, 18.12.2026: no
note "chosen by you", one switches by hand).

What one did lately comes first (Fabi, 18.12.2026, see recent_block): many endgame maps in the last half hour show the
next map, the build guide opened often or towns visited back and forth show the build check, and a fresh login or a
fresh start of the Runbook without either shows the market report. Only without any of it the rule above decides.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import datetime
from pathlib import Path
import time
import tkinter as tk

from poe2_overlay_base import DANGER, HUD_ICON_ART, INFO, MUTED, SUCCESS
from poe2_overlay_theme_art import mix_color
from poe2_round_art import disc_icon


def currency_art(name):
    """The market's picture of a currency by its English name, "" without one."""
    from poe2_market import market_unit_art

    try:
        return market_unit_art(name) or ""
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return ""


BLOCKS = ("atlas", "build", "market")
BLOCK_LABELS = {"atlas": ("Nächste Map", "Next map"), "build": ("Build-Check", "Build check"),
                "market": ("Markt-Bilanz", "Market report")}
BLOCK_ICONS = {"atlas": "atlas_waystone", "build": "build", "market": "market"}
# The pictures of the menu bands of the hideout and the search a size larger (Fabi, 18.12.2026; was 16).
BAND_ICON = 22
# The band's words, apart from the search's tabs (Fabi, 18.12.2026).
BLOCK_SHORT = {"atlas": ("Nächste Map", "Next map"), "build": ("Mein Build", "My build"),
               "market": ("Marktlage", "Market")}
# Original pictures of the switch (Fabi's choice C, 18.12.2026): the build shows the portrait of the guide's class,
# the Uncut Skill Gem without one; the market the heap of gold, here and on the search start page (Fabi, 18.12.2026:
# the game's scales of the market did not please, not even drawn plastic).
UNCUT_SKILL_GEM_ART = "currency/c89e6e83a90040b96d4d9da48daa50419dfc8c54d3de4643a1f86ca6de02eb8e.webp"
MARKET_ART = "currency/982c35386a198dc591f8a593236307b9f8974fe33d8cbed511a563ff41ce0937.webp"
DAY = 24 * 3600
# A price stand counts as the one of yesterday when it lies at most this far from 24 hours ago.
DAY_SLACK = 3 * 3600
# Only currency with at least this much trade (poe.ninja's volume) counts for the biggest moves: a thinly traded
# orb jumps by chance.
MOVER_VOLUME = 50
MOVERS = 4
# Where to invest (Fabi, 19.12.2026): the main currencies, the most traded ones, whose worth in Divine Orbs rose
# steadily over the whole history, at least by INVEST_MIN percent; INVEST of them, the strongest first.
INVEST = 4
INVEST_CANDIDATES = 12
INVEST_MIN = 3
MAPS = 3
CURRENCY = "Currency"
EXALTED, DIVINE, CHAOS = "Exalted Orb", "Divine Orb", "Chaos Orb"


# "In letzter Zeit" of the hideout's choice: the last half hour; a login or a start of the Runbook counts as fresh for
# ten minutes; three map entries, or three among guide visits and town entries, count as "often".
RECENT_SECONDS = 30 * 60
FRESH_SECONDS = 10 * 60
OFTEN = 3
TOWNS = {"clearfell", "town", "ziggurat"}  # the hub kinds of poe2_r18_features but the hideout
STARTED = time.time()


def recent_block(trail, guide_visits, fresh_since, now=None):
    """The block what one did lately asks for, "" without a clear sign (Fabi, 18.12.2026).

    `trail` holds (time, kind, zone) of the areas entered since the login (server.LOCATION["zone_trail"]),
    `guide_visits` the times the build guide was opened, `fresh_since` the later of the login and the Runbook's start.
    Many endgame maps show the next map, the guide opened often or towns visited back and forth the build check (the
    more frequent of the two wins, the maps on a tie), and a fresh login or start without either the market."""
    from poe2_r18_features import hub_kind

    now = time.time() if now is None else now
    recent = [(when, kind, zone) for when, kind, zone in trail if now - when <= RECENT_SECONDS]
    maps = sum(1 for _, kind, _ in recent if kind == "map")
    build = sum(1 for when in guide_visits if now - when <= RECENT_SECONDS) \
        + sum(1 for _, _, zone in recent if hub_kind(zone) in TOWNS)
    if max(maps, build) >= OFTEN:
        return "atlas" if maps >= build else "build"
    if fresh_since is not None and now - fresh_since <= FRESH_SECONDS:
        return "market"
    return ""


def stale_prices(checked, today=None):
    """True when the trade prices' date (YYYY-MM-DD) is not today's: only then the page names it."""
    checked = str(checked or "")
    if len(checked) != 10:
        return False
    return checked != (today or datetime.date.today()).isoformat()


def endgame_phase(stage):
    """Whether a guide's phase serves the endgame: no act of the campaign, from level 65 on or a phase one picks by
    hand beyond the levels (Fabi, 18.12.2026: only then the band offers "Mein Build")."""
    if not stage or str(stage.get("guide_section") or "").startswith("act"):
        return False
    level = stage.get("min_level", 0)
    return level >= 65 or (bool(stage.get("manual_phase")) and level > 100)


def choose_block(atlas_goal, guide_in_use, lately="", build_offered=True):
    """The block the page picks by itself: what one did lately (recent_block), else the Atlas goal, then the build
    guide, else the market. Without an endgame phase of the guide (build_offered) the build never comes: then the
    next map or the market."""
    if lately in BLOCKS and (lately != "build" or build_offered):
        return lately
    return "atlas" if atlas_goal else "build" if guide_in_use and build_offered else "market"


def guide_in_use(build, stage, level, endgame):
    """Whether the chosen phase of the build guide fits the character (see the module's text)."""
    if not build or not stage:
        return False
    if endgame and str(stage.get("guide_section") or "").startswith("act"):
        return False
    if stage.get("manual_phase"):
        return True
    reached = [row["min_level"] for row in build.get("stages", ()) if row["min_level"] <= min(level, 100)]
    return not reached or stage["min_level"] >= max(reached)


def next_phase(build, stage):
    """The phase after the shown one by level, None at the last."""
    later = [row for row in build.get("stages", ()) if row["min_level"] > stage["min_level"] and row["min_level"] <= 100]
    return min(later, key=lambda row: row["min_level"], default=None)


# ------------------------------------------------------------------------------------------------------ market

@dataclass(frozen=True)
class Mover:
    ident: str
    name: str
    icon: str  # the currency's own picture (poe2_market.market_art)
    value: float  # in Chaos Orbs
    change: float  # percent against 24 hours ago


@dataclass(frozen=True)
class Investment:
    ident: str
    name: str
    icon: str
    change: float  # percent of its worth in Divine Orbs over the history
    hours: float  # how long the history behind it is


@dataclass(frozen=True)
class MarketReport:
    """The market in Chaos Orbs (Fabi, 19.12.2026: Exalted hardly count any more in 1.0; the Divine in Chaos is the
    course that matters)."""
    time: int
    divine: float | None  # Chaos Orbs per Divine Orb now
    divine_day: float | None  # and 24 hours ago
    course: tuple  # Chaos Orbs per Divine Orb over the history, oldest first
    movers: tuple  # Mover, values in Chaos Orbs
    invest: tuple = ()  # Investment, the strongest first


def exchange(rates, unit, target, source=EXALTED):
    """How many of source one target is worth, from a stand's rates (the value of one of each in its unit)."""
    rates = dict(rates)
    value = lambda name: 1 if name == unit else rates.get(name)
    worth, base = value(target), value(source)
    return worth / base if worth and base else None


def _yesterday(points, now):
    if not points:
        return None
    best = min(points, key=lambda point: abs(point.timestamp - (now - DAY)))
    return best if abs(best.timestamp - (now - DAY)) <= DAY_SLACK else None


def _art(row):
    """The currency's own picture as the market shows it, by its English name (Fabi, 18.12.2026: every orb showed the
    market's sign before)."""
    from poe2_market import market_art

    try:
        return market_art(row) or row.icon
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return row.icon


def market_report(snapshot, history, language):
    """What changed since yesterday on the currency market, in Chaos Orbs; None without prices."""
    if snapshot is None:
        return None
    now = snapshot.timestamp
    divine = exchange(snapshot.rates, snapshot.unit, DIVINE, CHAOS)
    stands = ()
    if history is not None:
        stands = max((history.points(row.id) for row in snapshot.rows), key=len, default=())
    course = tuple(value for point in stands
                   if (value := exchange(point.rates, point.unit, DIVINE, CHAOS)) is not None)
    if course and divine is not None:
        course += (divine,)
    day = _yesterday(stands, now)
    divine_day = exchange(day.rates, day.unit, DIVINE, CHAOS) if day else None
    movers = []
    if history is not None:
        for row in snapshot.rows:
            if row.name in (CHAOS, DIVINE) or row.historical or (row.volume or 0) < MOVER_VOLUME:
                continue
            value = snapshot.quote(row, CHAOS)
            old = _yesterday(history.points(row.id), now)
            before = old.quote(CHAOS) if old else None
            if value and before:
                movers.append(Mover(row.id, row.label(language), _art(row), value, (value - before) / before * 100))
    movers.sort(key=lambda mover: -abs(mover.change))
    return MarketReport(now, divine, divine_day, course, tuple(movers[:MOVERS]),
                        investments(snapshot, history, language))


def investments(snapshot, history, language):
    """Main currencies worth holding now (Fabi, 19.12.2026: "Divines waren gestern noch 30 Chaos wert, jetzt nur noch
    17 … also wäre ein Investment in Chaos sinnvoll"): of the INVEST_CANDIDATES most traded, those whose worth in
    Divine Orbs rose the whole time, each third of the history above the one before and now above yesterday, by at
    least INVEST_MIN percent. The Chaos Orb counts like any other."""
    if history is None:
        return ()
    now = snapshot.timestamp
    rows = sorted((row for row in snapshot.rows if row.name != DIVINE and not row.historical
                   and (row.volume or 0) >= MOVER_VOLUME), key=lambda row: -(row.volume or 0))
    found = []
    for row in rows[:INVEST_CANDIDATES]:
        worth = snapshot.quote(row, DIVINE)
        points = sorted(history.points(row.id), key=lambda point: point.timestamp)
        values = [value for point in points if (value := point.quote(DIVINE))]
        if not worth or len(values) < 2:
            continue
        values.append(worth)
        third = len(values) // 3
        parts = (values[:third], values[third:len(values) - third], values[len(values) - third:])
        means = [sum(part) / len(part) for part in parts]
        day = _yesterday(points, now)
        before = day.quote(DIVINE) if day else None
        change = (worth - values[0]) / values[0] * 100
        if means[0] < means[1] < means[2] and (before is None or worth > before) and change >= INVEST_MIN:
            found.append(Investment(row.id, row.label(language), _art(row), change,
                                    (now - points[0].timestamp) / 3600))
    found.sort(key=lambda investment: -investment.change)
    return tuple(found[:INVEST])


def number(value, language):
    """12.345 / 12,3 / 0,25 in German, 12,345 / 12.3 / 0.25 in English."""
    if value >= 100:
        text = f"{value:,.0f}"
    elif value >= 1:
        text = f"{value:,.1f}"
    else:
        text = f"{value:.2f}"
    return text if language == "en" else text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def percent(change, language):
    sign = "+" if change >= 0 else "−"
    value = f"{abs(change):.0f}"
    return f"{sign}{value}%" if language == "en" else f"{sign}{value} %"


# -------------------------------------------------------------------------------------------------------- maps

def best_maps(goal, strategy, language, maps, count=MAPS):
    """The maps that serve the goal best: (map id, title, first reason, list row) of the good ones, best first. The
    list row is the map's row of a mechanic's list (rating and pits), None without one."""
    from poe2_map_advice import judge, load_content
    from poe2_atlas_tree import load_tree

    content, tree = load_content(), load_tree()
    found = []
    for ident, title in maps:
        try:
            judged = judge(ident, goal, language, strategy=strategy, content=content, tree=tree)
        except (KeyError, TypeError, ValueError) as error:
            logging.warning("Map-Urteil für %s nicht möglich: %s", ident, error)
            continue
        if judged.verdict == "good":
            plus = next((reason.text for reason in judged.reasons if reason.kind == "plus"), "")
            # Among equally good maps the one with more of the mechanic (the list's pits) comes first.
            listed = next((found_row for mechanic in content.get("density", {}).values()
                           if (found_row := (mechanic.get("maps") or {}).get(ident))), None)
            pits = (listed or {}).get("pits", 0)
            found.append((judged.score, pits, ident, title, plus, listed))
    found.sort(key=lambda row: (-row[0], -row[1], row[3]))
    return tuple((ident, title, plus, listed) for _, _, ident, title, plus, listed in found[:count])


SUGGESTIONS_PATH = Path(__file__).with_name("poe2_map_suggestions.json")


@lru_cache(maxsize=1)
def _suggestions():
    try:
        return json.loads(SUGGESTIONS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def suggested_maps(goal, language, maps, count=MAPS):
    """A tip and suggested maps for a goal the Runbook's own map data does not judge yet (Fabi, 19.12.2026: rather a
    suggestion than "knows no maps"): (tip, ((map id, title, reason), ...)), ("", ()) without one. maps: the (id,
    title) of the map index; only those count. The sources are in poe2_map_suggestions.json."""
    from poe2_map_tips import label

    data = _suggestions()
    key = data.get("goals", {}).get(goal) or str(goal or "").split("-")[0]
    entry = data.get("mechanics", {}).get(key)
    if not isinstance(entry, dict):
        return "", ()
    titles = dict(maps)
    rows = tuple((row["id"], titles[row["id"]], label(row["reason"], language))
                 for row in entry.get("maps", ()) if row.get("id") in titles)
    return label(entry["tip"], language), rows[:count]


# ------------------------------------------------------------------------------------------------------- view

TEXT = {
    "auto": ("Automatisch gewählt", "Picked for you"),
    "picked": ("Von dir gewählt", "Picked by you"),
    "back_auto": ("Wieder automatisch", "Pick for me again"),
    "goal": ("Ziel: {goal}", "Goal: {goal}"),
    "goal_maps": ("Diese Maps passen am besten zu deinem Ziel.", "These maps suit your goal best."),
    "no_goal": ("Wähle im Atlas-Planer ein Ziel, dann stehen hier die Maps dafür.",
                "Pick a goal in the Atlas planner and the maps for it show here."),
    "no_maps": ("Für dieses Ziel kennt das Runbook noch keine besonders passenden Maps.",
                "The Runbook knows no map that suits this goal especially well yet."),
    "tablets": ("Tafeln dafür", "Tablets for it"),
    "map_index": ("Map-Verzeichnis", "Map index"),
    "planner": ("Atlas-Planer", "Atlas planner"),
    "no_build": ("Du hast noch keinen Build-Guide gewählt.", "You have not picked a build guide yet."),
    "unused": ("Die gewählte Stufe „{stage}“ passt nicht zu Level {level}: Der Guide wird gerade nicht genutzt.",
               "The chosen phase “{stage}” does not fit level {level}: the guide is not in use right now."),
    "level": ("Level {level}", "Level {level}"),
    "next_title": ("Nächste Stufe: {stage}", "Next phase: {stage}"),
    "next_level": ("ab Level {level}", "from level {level}"),
    "tasks": ("{done} von {total} Aufgaben dieser Stufe erledigt", "{done} of {total} tasks of this phase done"),
    "open_tasks": ("Offene Aufgaben", "Open tasks"),
    "now": ("Jetzt", "Now"),
    "all_done": ("Alle Aufgaben dieser Phase sind abgehakt.", "All tasks of this phase are checked off."),
    "news": ("Neu in dieser Phase", "New in this phase"),
    "no_news": ("Gegenüber der Phase davor ändert sich nichts.", "Nothing changes from the phase before."),
    "new_skill": ("neuer Skill", "new skill"),
    "no_endgame_phase": ("Im Build-Guide ist gerade keine Endgame-Phase gewählt: Hier ist dafür nichts hinterlegt.",
                         "The build guide has no endgame phase chosen right now: nothing is set for it here."),
    "no_tasks": ("Für diese Stufe sind keine Aufgaben hinterlegt.", "This phase has no written tasks."),
    "open_build": ("Build-Guide öffnen", "Open build guide"),
    "choose_build": ("Build wählen", "Pick a build"),
    "loading": ("Marktpreise werden geladen …", "Loading market prices …"),
    "offline": ("Ohne Verbindung zur Buildschmiede gibt es keine Marktpreise.",
                "Market prices need the connection to Buildschmiede."),
    # In Chaos Orbs since 19.12.2026 (Fabi: Divine in Chaos is the course that matters).
    "divine": ("1 Divine = {value} Chaos", "1 Divine = {value} Chaos"),
    # Fabi, 18.12.2026: "gestern 8,0 Ex · +58 %" did not say what it refers to.
    "yesterday": ("{change} seit gestern ({value} Chaos)", "{change} since yesterday ({value} Chaos)"),
    "no_day": ("Für gestern fehlt noch der Verlauf.", "The course of yesterday is still missing."),
    "movers": ("Größte Sprünge seit gestern", "Biggest moves since yesterday"),
    "no_movers": ("Seit gestern hat sich kaum etwas bewegt.", "Hardly anything moved since yesterday."),
    "invest": ("Worin du jetzt investieren kannst", "Where to invest now"),
    "invest_days": ("steigt seit {count} Tagen gegen Divine", "rising against Divine for {count} days"),
    "invest_hours": ("steigt seit {count} Std. gegen Divine", "rising against Divine for {count} h"),
    "no_invest": ("Gerade steigt keine Hauptwährung stetig.", "No main currency is rising steadily right now."),
    "all_prices": ("Alle Marktpreise", "All market prices"),
    "stand": ("Stand {time}", "As of {time}"),
}


def say(key, language, **values):
    return TEXT[key][language == "en"].format(**values)


class HideoutViewMixin:
    """The hideout page of the GuideWindow (see the module's text)."""

    hideout_pick = None

    def hideout_here(self, zone):
        """Whether the page shows the live hideout the character stands in."""
        import server
        from poe2_overlay_base import zone_key
        from poe2_r18_features import hub_kind

        if self.guide_section != "quest" or self.campaign_book_open or hub_kind(zone) != "hideout":
            return False
        status = server.get_location_status()
        return (status.get("status") in ("detected", "last_log_entry")
                and zone_key(status.get("zone", "")) == zone_key(zone))

    # The facts the choice rests on ----------------------------------------------------------------------------

    def _hideout_strategy(self):
        from poe2_map_advice import strategy_from_state
        from poe2_map_tips_ui import atlas_state

        state = atlas_state(self)
        try:
            return strategy_from_state(state) if state is not None else None
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            logging.warning("Atlas-Strategie für den Hideout nicht lesbar: %s", error)
            return None

    def _hideout_level(self):
        import server

        level = server.get_location_status().get("character_level") or 0
        progress = self.app.state.get("progress", {}) if isinstance(self.app.state, dict) else {}
        return max(1, int(level or progress.get("level", 1) or 1))

    def _hideout_endgame(self, level):
        return bool(getattr(self, "endgame_mode", False)) or level >= 65

    def _hideout_build(self, level):
        """(build, phase) of the chosen guide, (None, None) without one."""
        build = self.companion.current_build()
        if build is None or not build.get("stages"):
            return None, None
        return build, self.companion.stage_for_level(build, level)

    def hideout_choice(self):
        """(shown block, automatic block, facts) for the page and its content key."""
        strategy = self._hideout_strategy()
        goal = strategy.goal if strategy is not None else ""
        level = self._hideout_level()
        endgame = self._hideout_endgame(level)
        build, stage = self._hideout_build(level)
        # The band keeps all three tabs (Fabi, 18.12.2026); without an endgame phase the build is never the
        # automatic block and says so when one picks it.
        offered = build is not None and endgame_phase(stage)
        in_use = offered and guide_in_use(build, stage, level, endgame)
        lately = self._hideout_lately()
        automatic = choose_block(goal and endgame, in_use, lately, offered)
        if self.hideout_pick is not None and getattr(self, "hideout_pick_entry", None) != self._hideout_entry():
            self.hideout_pick = None
        shown = self.hideout_pick if self.hideout_pick in BLOCKS else automatic
        facts = dict(strategy=strategy, goal=goal, level=level, endgame=endgame, build=build, stage=stage,
                     in_use=in_use, lately=lately, offered=offered)
        return shown, automatic, facts

    def note_guide_section(self, section):
        """Remembers when the build guide was opened, for the hideout's choice (recent_block)."""
        if section == "build":
            visits = getattr(self, "hideout_guide_visits", None)
            if visits is None:
                visits = self.hideout_guide_visits = []
            now = time.time()
            visits[:] = [when for when in visits if now - when <= RECENT_SECONDS] + [now]

    def _hideout_entry(self):
        """The area entered last (its log line), so a pick of the band lasts only while one stays in the hideout."""
        import server

        status = server.get_location_status()
        return status.get("zone", ""), status.get("last_log_time", "")

    def _hideout_lately(self):
        import server

        status = server.get_location_status()
        login = status.get("session_seen")
        fresh = max(STARTED, login) if login else STARTED
        return recent_block(status.get("zone_trail") or (), getattr(self, "hideout_guide_visits", ()), fresh)

    def hideout_market(self):
        """(report, status) of the currency market: status loading, offline or ready."""
        from poe2_market import market_active_league

        online = self.app.website_enabled
        market = self.app.market
        leagues = market.get_leagues(online=online)
        active = market_active_league(leagues)
        state = market.get(CURRENCY, online=online, league=active.id if active else "", current=True,
                           unit=EXALTED)
        if state.snapshot is None:
            return None, "loading" if state.status == "loading" or market.leagues_pending else "offline"
        history, loading = market.get_history(CURRENCY, state.snapshot, online=online)
        report = market_report(state.snapshot, history, self.app.language)
        if (state.status == "loading" or loading) and getattr(self, "hideout_poll_job", None) is None \
                and self.window.winfo_ismapped() and not self.content_hidden:
            self.hideout_poll_job = self.window.after(400, self._poll_hideout)
        return report, "loading" if loading and history is None else "ready"

    def _poll_hideout(self):
        self.hideout_poll_job = None
        if self.guide_section == "quest" and self.window.winfo_ismapped() and not self.content_hidden:
            self.update(self.app.state)

    def hideout_key(self, zone):
        """What the hideout page shows, for the GuideWindow's content key: None outside the hideout."""
        if not self.hideout_here(zone):
            return None
        shown, automatic, facts = self.hideout_choice()
        stage = facts["stage"]
        market = None
        if shown == "market":
            report, status = self.hideout_market()
            market = (status, report.time if report else 0, len(report.course) if report else 0)
        strategy = facts["strategy"]
        return (shown, automatic, facts["goal"], strategy.tablets if strategy else (), facts["level"],
                facts["endgame"], stage["id"] if stage else None, market, facts["offered"])

    # The page --------------------------------------------------------------------------------------------------

    def render_hideout(self, parent):
        language = self.app.language
        shown, automatic, facts = self.hideout_choice()
        # The three blocks as the page's menu band on top, like the Atlas page's and the search's (Fabi, 18.12.2026:
        # the band names the block, so the block has no title of its own).
        self._hideout_switch(parent, language, shown, automatic)
        {"atlas": self._hideout_atlas, "build": self._hideout_build_check, "market": self._hideout_market}[shown](
            parent, language, facts)

    def _hideout_wide(self):
        """The wide window of the second monitor (Fabi, 18.12.2026): the parts of a block side by side and larger
        pictures instead of everything stretched across."""
        if not self.desktop_mode:
            return False
        width = max(getattr(self.layout, "width", 0) or 0, self.window.winfo_width())
        return width >= self.layout.px(560)

    def _hideout_icon(self, size):
        return self._icon_pixels(size * (1.3 if self._hideout_wide() else 1))

    def _hideout_card(self, parent, block, language):
        """The block's body without a card of its own and without a title (the menu band above names it): its
        lines tiles straight on the HUD (Fabi, 18.12.2026: no tiles in a tile, half-transparent they vanished in the
        card)."""
        body = tk.Frame(parent, bg=parent.cget("bg"))
        body.pack(fill="x")
        body.hideout_block = block
        return body

    def _hideout_columns(self, body):
        """(left, right): two columns side by side in the wide window, the body twice elsewhere."""
        if not self._hideout_wide():
            return body, body
        px = self.layout.px
        grid = tk.Frame(body, bg=body.cget("bg"))
        grid.pack(fill="x")
        grid.columnconfigure((0, 1), weight=1, uniform="hideout_columns")
        columns = []
        for index in range(2):
            column = tk.Frame(grid, bg=grid.cget("bg"))
            column.grid(row=0, column=index, sticky="new", padx=(px(8) if index else 0, 0))
            column.guide_card_color = column.cget("bg")
            columns.append(column)
        body.hideout_columns = tuple(columns)
        return tuple(columns)

    def _hideout_part(self, column, title, *, first=False):
        """Where a part of a block goes: its column, a later part under its title as a bold line, the first one
        under the block's own title."""
        if not first:
            self._hideout_line(column, title, points=11, font=self.ui_font(11, "bold"))
        return column

    def _hideout_line(self, parent, text, *, tone="text", points=10, font=None):
        return self.pack_message(parent, text, tone=tone, points=points, font=font)

    def hideout_pill(self, parent, label, action, *, primary=False):
        """A round pill a size larger than the small ones (Dom's wish: larger buttons and type), the main one in
        sand."""
        from poe2_map_tips_ui import round_pill

        return round_pill(self, parent, label, action, self.theme.accent, primary=primary, points=10, padx=10,
                          pady=6)

    def hideout_text(self, parent, text, *, points=10, bold=False, ink=None, highlight=None, value="text",
                     colors=None, icons=None):
        """Text as the guide writes it (pack_message): glossary terms in their colour with their tooltip, links
        that open (Fabi, 18.12.2026: the hideout lost the colours and tooltips of the running text). ink is the
        colour of the rest, highlight a value in it in the tone `value`, by default the text colour: a price stands
        out by weight, not in blue (Fabi, 19.12.2026, as on the Well's page), colour only where it means something.
        colors {phrase: colour} more phrases in their colour (a skill as a gem). Every "Ex" of a price stands as the
        Exalted Orb's picture without the word (Fabi, 19.12.2026), icons {word: picture} more words shown as their
        picture (the Divine in "1 Divine = 271 Ex")."""
        parent.guide_card_color = parent.cget("bg")
        return self.pack_message(parent, text, tone=value if highlight else "text", points=points, padding=1,
                                 highlight=highlight, font=self.ui_font(points, "bold" if bold else "normal"),
                                 body_color=ink or self.theme.text, manual_colors=colors,
                                 word_icons={**self._hideout_unit_art(), **(icons or {})})

    def _hideout_unit_art(self):
        """{word: picture} of the price unit: the small Exalted Orb in place of "Ex" (Fabi, 18. and 19.12.2026)."""
        if getattr(self, "_hideout_unit_ref", None) is None:
            self._hideout_unit_ref = currency_art(EXALTED)
        ref = self._hideout_unit_ref
        return {"Ex": ref, "ex": ref} if ref else {}

    def _hideout_click(self, widgets, action):
        """A click anywhere on a card opens `action`, except on a link inside its text."""
        def click(event, widget):
            if isinstance(widget, tk.Canvas) and self.link_at(widget, event) is not None:
                return
            action()

        for widget in widgets:
            widget.bind("<ButtonRelease-1>", lambda event, widget=widget: click(event, widget), add="+")
            widget.configure(cursor="hand2")

    def hideout_row(self, parent, title, action, *, art="", glyph="", picture=None, subtitle="", badge="",
                    badge_color=None, highlight=None, bold=True, icons=None, subtitle_icons=None, price=None):
        """One line of the hideout as a grey tile: its picture in a dark disc,
        the title large and light with the glossary's colours, one muted line below, a coloured value at the right.
        The whole line opens `action`. subtitle_icons {word: picture} for the line below (a price's unit).
        price (number, currency) stands at the right on the title's height, bold in the text colour with the
        currency's picture behind it, the badge smaller below it (Fabi's choice a, 20.12.2026: the biggest moves)."""
        px, theme = self.layout.px, self.theme
        shell, inner, surface = self._hideout_surface(parent, 12)
        shell.pack(fill="x", pady=(0, px(4)))
        size = self._hideout_icon(30)
        image = picture or disc_icon(inner, size, art=art or None, glyph=glyph or "currency", color=theme.text,
                                     ground=mix_color(theme.control, "#000000", .35))
        row = tk.Frame(inner, bg=surface, cursor="hand2")
        row.pack(fill="x", padx=px(4), pady=px(3))
        disc = tk.Label(row, image=image, bg=surface, bd=0, cursor="hand2")
        disc.image = image
        disc.pack(side="left", padx=(0, px(8)))
        parts = [row, disc]
        if price:
            column = tk.Frame(row, bg=surface, cursor="hand2")
            column.pack(side="right", anchor="n", padx=(px(6), px(2)))
            amount = self.hideout_amount(column, *price, surface)
            amount.pack(anchor="e")
            parts += [column, amount]
            if badge:
                value = tk.Label(column, text=badge, bg=surface, fg=badge_color or theme.text,
                                 font=self.ui_font(10, "bold"), bd=0, padx=0, pady=0, cursor="hand2")
                value.pack(anchor="e")
                parts.append(value)
            row.hideout_price = amount
        elif badge:
            value = tk.Label(row, text=badge, bg=surface, fg=badge_color or theme.text, font=self.ui_font(11, "bold"),
                             cursor="hand2")
            value.pack(side="right", padx=(px(6), px(2)))
            parts.append(value)
        words = tk.Frame(row, bg=surface, cursor="hand2")
        words.pack(side="left", fill="x", expand=True)
        parts += [words, self.hideout_text(words, title, points=11 if bold else 10, bold=bold, icons=icons)]
        if subtitle:
            # A value below the title is bold in the text colour (Fabi, 19.12.2026: no blue prices).
            parts.append(self.hideout_text(words, subtitle, points=10, ink=MUTED, highlight=highlight,
                                           bold=bool(highlight), icons=subtitle_icons))
        self._hideout_click(parts, action)
        row.invoke, row.hideout_title, shell.hideout_row = action, title, row
        return row

    def hideout_amount(self, parent, number, currency, surface, *, points=11, icon=22):
        """A price bold in the text colour with the picture of its currency (English name) behind it, never its word
        (Fabi, 19.12.2026), as the Well's market writes its prices."""
        from poe2_build_art import build_icon

        image = build_icon(self.window, currency_art(currency), self.layout.px(icon))
        label = tk.Label(parent, text=number + " ", image=image or "", compound="right", bg=surface,
                         fg=self.theme.text, font=self.ui_font(points, "bold"), bd=0, padx=0, pady=0)
        label.icon, label.hideout_amount = image, (number, currency)
        return label

    def _hideout_surface(self, parent, radius):
        """(outer, inner, colour) of a line: a grey tile of its own."""
        px, theme = self.layout.px, self.theme
        fill = mix_color(theme.control, theme.text, .05)
        # One edge for every card on the page: the light line of the map card (Fabi, 18.12.2026).
        shell = self.card_shell(parent, fill=fill, border=theme.edge, radius=px(radius),
                                inset=px(3 if radius > 10 else 2))
        return shell, shell.body, shell.fill

    def hideout_tiles(self, parent, tiles):
        """Short facts side by side as tiles, each its sign in a dark disc and a short text in the guide's colours with its tooltips: (art, glyph, text, value, color),
        value a part of the text coloured as a value, color the whole text's colour (a skill in the gems'
        turquoise)."""
        px, theme = self.layout.px, self.theme
        surface = parent.cget("bg")
        grid = tk.Frame(parent, bg=surface)
        grid.pack(fill="x", pady=(px(2), px(4)))
        grid.columnconfigure(tuple(range(len(tiles))), weight=1, uniform="hideout_tiles")
        size = self._hideout_icon(26)
        made = []
        for index, (art, glyph, text, highlight, color) in enumerate(tiles):
            shell, tile, surface = self._hideout_surface(grid, 10)
            shell.grid(row=0, column=index, sticky="nsew", padx=(px(4) if index else 0, 0), pady=px(1))
            tile = tk.Frame(tile, bg=surface)
            tile.pack(fill="x", padx=px(3), pady=px(3))
            image = disc_icon(tile, size, art=art or None, glyph=glyph or "gem", color=theme.text,
                              ground=mix_color(theme.control, "#000000", .35))
            disc = tk.Label(tile, image=image, bg=surface, bd=0)
            disc.image = image
            disc.pack(side="left", padx=(0, px(5)))
            words = tk.Frame(tile, bg=surface)
            words.pack(side="left", fill="x", expand=True)
            tile.text = self.hideout_text(words, text, points=10, bold=True, highlight=highlight,
                                          colors={text: color} if color else None)
            made.append(tile)
        grid.hideout_tiles = made
        return grid

    def _hideout_buttons(self, parent, buttons):
        """The block's buttons at the foot of the HUD, on the left in the row of the map index, so the switch moves
        up under the block (Fabi, 18.12.2026)."""
        px = self.layout.px
        links = getattr(self, "route_links", None)
        if links is not None and links.winfo_exists():
            row = tk.Frame(links, bg=links.cget("bg"))
            row.pack(side="left", anchor="n", pady=(px(4), 0))
        else:
            row = tk.Frame(parent, bg=parent.cget("bg"))
            row.pack(fill="x", pady=(px(6), px(2)))
        row.hideout_actions = True
        parent.hideout_actions = row
        for index, (label, action) in enumerate(buttons):
            button = self.hideout_pill(row, label, action, primary=index == 0)
            button.hideout_action = label
        if row.master is links and callable(place := getattr(self, "_place_route_links", None)):
            # A block drawn again on its own (the switch) does not pass the footer's sync: once the buttons have
            # their size the footer decides whether they fit beside the book's pill or take a row above it (Fabi,
            # 18.12.2026: a squeezed "Build-Guide öffnen" lost its round ends).
            self.window.after_idle(lambda: links.winfo_exists() and links.winfo_manager() and place())
        return row

    def _hideout_atlas(self, parent, language, facts):
        body = self._hideout_card(parent, "atlas", language)
        goal, strategy = facts["goal"], facts["strategy"]
        left, right = self._hideout_columns(body)
        part = self._hideout_part(left, BLOCK_LABELS["atlas"][language == "en"], first=True)
        if not goal:
            self._hideout_line(part, say("no_goal", language), tone="muted")
            self._hideout_buttons(body, self._hideout_atlas_ways(language, planner_first=True))
            return
        index = [(row[1], row[2]) for row in self._map_index_rows(language) if row[0] == "map"]
        maps = best_maps(goal, strategy, language, index)
        body.hideout_maps = tuple(ident for ident, _, _, _ in maps)
        self._hideout_goal(part, goal, language, bool(maps))
        tip, suggested = ("", ()) if maps else suggested_maps(goal, language, index)
        body.hideout_suggested = tuple(ident for ident, _, _ in suggested)
        if maps:
            from poe2_map_advice import DENSITY_LABELS
            from poe2_map_tips import label as advice_label

            for ident, title, reason, listed in maps:
                # Only the map and how well it suits the goal (Fabi, 18.12.2026: the pits count only one encounter);
                # the reasons are on the map card a click away.
                badge = ""
                if listed and listed.get("rating") in DENSITY_LABELS:
                    badge = advice_label(DENSITY_LABELS[listed["rating"]], language)
                self.hideout_row(part, title, lambda ident=ident: self._open_map_index_entry(ident),
                                 art=HUD_ICON_ART["atlas_waystone"][0], subtitle="" if badge else reason, badge=badge,
                                 badge_color=SUCCESS if listed and listed.get("rating") in ("outstanding", "very-good")
                                 else INFO)
        elif tip or suggested:
            # Without the Runbook's own verdict a suggestion with its reason, from the sources of the map list.
            if tip:
                self._hideout_line(part, tip, tone="muted")
            for ident, title, reason in suggested:
                self.hideout_row(part, title, lambda ident=ident: self._open_map_index_entry(ident),
                                 art=HUD_ICON_ART["atlas_waystone"][0], subtitle=reason)
        else:
            self._hideout_line(part, say("no_maps", language), tone="muted")
        self._hideout_tablets(right, language, strategy)
        self._hideout_buttons(body, self._hideout_atlas_ways(language))

    def _hideout_goal(self, parent, goal, language, maps):
        """The Atlas goal on top with its own picture (Fabi, 18.12.2026); a click opens the Atlas planner."""
        from poe2_map_advice import GOAL_BY_KEY, goal_label

        px, theme = self.layout.px, self.theme
        shell, inner, fill = self._hideout_surface(parent, 12)
        shell.pack(fill="x", pady=(0, px(4)))
        row = tk.Frame(inner, bg=fill, cursor="hand2")
        row.pack(fill="x", padx=px(4), pady=px(4))
        image = disc_icon(row, self._hideout_icon(34), art=getattr(GOAL_BY_KEY.get(goal), "icon", "") or None,
                          glyph="atlas_waystone", color=theme.text, ground=mix_color(theme.control, "#000000", .35))
        disc = tk.Label(row, image=image, bg=fill, bd=0, cursor="hand2")
        disc.image = image
        disc.pack(side="left", padx=(px(2), px(8)))
        words = tk.Frame(row, bg=fill, cursor="hand2")
        words.pack(side="left", fill="x", expand=True)
        parts = [row, disc, words, self.hideout_text(words, say("goal", language, goal=goal_label(goal, language)),
                                                     points=12, bold=True)]
        if maps:
            parts.append(self.hideout_text(words, say("goal_maps", language), ink=MUTED))
        self._hideout_click(parts, self._open_hideout_planner)
        parent.hideout_goal = row
        return row

    def _hideout_atlas_ways(self, language, *, planner_first=False):
        """The Atlas planner, and the map index where the foot of the page does not offer it already (Fabi,
        18.12.2026: in the hideout the campaign book turns into the map index by itself)."""
        planner = (say("planner", language), self._open_hideout_planner)
        if self.campaign_book_enabled:
            return (planner,)
        index = (say("map_index", language), self.open_map_index)
        return (planner, index) if planner_first else (index, planner)

    def _hideout_tablets(self, column, language, strategy):
        """The tablets of the goal's plan with their own pictures, without prices (Fabi, 19.12.2026): plain bases
        cost about an Exalted Orb each and the stored trade prices aged by the day; prices come back once the
        valuable modifiers are priced."""
        from poe2_tablets import base_name, load_tablets, tablet_art

        data = load_tablets()
        counts = {}
        for base in strategy.tablets:
            if base in data.get("bases", {}):
                counts[base] = counts.get(base, 0) + 1
        if not counts:
            return
        part = self._hideout_part(column, say("tablets", language))
        for base, count in counts.items():
            title = base_name(base, language, data) + (f" ×{count}" if count > 1 else "")
            try:
                art = tablet_art(base, data)
            except (KeyError, TypeError):
                art = HUD_ICON_ART["atlas_tablets"][0]
            self.hideout_row(part, title, self._open_farm_tablets, art=art)

    def _open_farm_tablets(self):
        """The Farm with its tablets unfolded: what goes into the Map Device for the chosen strategy."""
        self.endgame.farm_tablets_open = self.endgame.farm_tablets_jump = True
        self.open_atlas_tab("farm")

    def _open_hideout_planner(self):
        opener = getattr(self.endgame, "open_atlas_planner", None)
        if callable(opener):
            opener()

    def _hideout_build_check(self, parent, language, facts):
        """Mein Build, only for an endgame phase of the guide (Fabi, 18.12.2026): the Jetzt card in short and what
        the phase changes against the one before, nothing else."""
        body = self._hideout_card(parent, "build", language)
        build, stage = facts["build"], facts["stage"]
        if build is None or stage is None:
            self._hideout_line(body, say("no_build", language), tone="muted")
            self._hideout_buttons(body, ((say("choose_build", language), self._open_hideout_build),))
            return
        if not facts["offered"]:
            self._hideout_line(body, say("no_endgame_phase", language), tone="muted")
            self._hideout_buttons(body, ((say("open_build", language), self._open_hideout_build),))
            return
        from poe2_build_editorial import plain_guide_text, stage_view

        view = stage_view(stage, language, keep_references=True)
        left, right = self._hideout_columns(body)
        # Jetzt: the first open task of the phase and how many are done, as the build page's card counts them.
        part = self._hideout_part(left, say("now", language))
        tasks = self._hideout_tasks(build, stage, view, language)
        checks = self.app.checklist["checked"] if self.app.checklist_enabled else {}
        remaining = [text for text, task in tasks if not checks.get(task)]
        if remaining:
            self.hideout_row(part, plain_guide_text(remaining[0]), self._open_hideout_build, glyph="checkbox",
                             subtitle=say("tasks", language, done=len(tasks) - len(remaining), total=len(tasks)))
        elif tasks:
            self._hideout_line(part, say("all_done", language), tone="success")
        else:
            self._hideout_line(part, say("no_tasks", language), tone="muted")
        body.hideout_now = part
        # Neu in dieser Phase: the items it changes and the skills it adds.
        part = self._hideout_part(right, say("news", language))
        news = self._hideout_news(build, stage, language)
        for title, subtitle, art, glyph in news:
            self.hideout_row(part, title, self._open_hideout_build, art=art, glyph=glyph, subtitle=subtitle)
        if not news:
            self._hideout_line(part, say("no_news", language), tone="muted")
        body.hideout_news = tuple(title for title, _, _, _ in news)
        self._hideout_buttons(body, ((say("open_build", language), self._open_hideout_build),))

    def _hideout_news(self, build, stage, language):
        """(title, subtitle, picture, sign) of what the phase changes against the one before: its new items as the
        build page's card "Neu in dieser Phase" lists them, then its new skills."""
        from poe2_build_art import item_art_ref
        from poe2_build_gear_ui import phase_news, previous_stage, say as gear_say
        from poe2_build_loadout import slot_label
        from poe2_build_loadout_ui import _item_caption

        def art(slot):
            if slot.item:
                return item_art_ref((slot.item.record or {}).get("name") or slot.item.name, slot.base) \
                    or slot.item.icon or ""
            return item_art_ref(slot.base) if slot.base else ""

        rows = []
        try:
            for key, old, new in phase_news(build, stage, language):
                note = gear_say("replaces", language, name=_item_caption(old)) if old is not None \
                    else gear_say("fresh", language)
                rows.append((_item_caption(new), f"{slot_label(key, language)} · {note}", art(new), "build"))
            before = previous_stage(build, stage)
            if before is not None:
                known = {name for name, _ in self._hideout_skills(before, language, limit=None)}
                for name, icon in self._hideout_skills(stage, language, limit=None):
                    if name not in known:
                        rows.append((name, say("new_skill", language), icon, "gem"))
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            logging.warning("Neuerungen der Build-Stufe nicht lesbar: %s", error)
        return rows[:6]

    def _hideout_skills(self, stage, language, limit=3):
        """(name, gem picture) of the phase's main skills, at most `limit`."""
        from poe2_build_loadout import stage_loadout

        try:
            groups = stage_loadout(stage, language).gems
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            logging.warning("Skills der Build-Stufe nicht lesbar: %s", error)
            return []
        found = {}
        for group in groups:
            if group.enabled and group.skill.name:
                found.setdefault(group.skill.name, group.skill.icon)
        return list(found.items())[:limit]

    def _hideout_tasks(self, build, stage, view, language):
        from poe2_companion_ui import _stage_upgrades

        groups = self.companion._build_tasks(("build", build["id"], stage["id"]), view,
                                             _stage_upgrades(build, view), language)
        return [task for group in groups.values() for task in group]

    def _open_hideout_build(self):
        self.select_guide_section("build")

    def _hideout_market(self, parent, language, facts):
        body = self._hideout_card(parent, "market", language)
        report, status = self.hideout_market()
        body.hideout_report = report
        part = self._hideout_part(body, BLOCK_LABELS["market"][language == "en"], first=True)
        if report is None:
            self._hideout_line(part, say("loading" if status == "loading" else "offline", language), tone="muted")
            return
        if report.divine:
            course = self._hideout_divine(part, report, language)
            if course is not None:
                body.hideout_course = course
        # The price at the right on the name's height, its change in green or red below it (Fabi's choice a in round 5
        # of the Well's draft, 20.12.2026).
        movers = [lambda where, mover=mover: self.hideout_row(
            where, mover.name, lambda name=mover.name: self._open_hideout_price(name), art=mover.icon,
            price=(number(mover.value, language), CHAOS), badge=percent(mover.change, language),
            badge_color=SUCCESS if mover.change >= 0 else DANGER) for mover in report.movers]
        invest = []
        for tip in report.invest:
            count = round(tip.hours / 24) if tip.hours >= 36 else max(1, round(tip.hours))
            span = say("invest_days" if tip.hours >= 36 else "invest_hours", language, count=count)
            invest.append(lambda where, tip=tip, span=span: self.hideout_row(
                where, tip.name, lambda name=tip.name: self._open_hideout_price(name), art=tip.icon,
                badge=percent(tip.change, language), badge_color=SUCCESS, subtitle=span,
                subtitle_icons={"Divine": currency_art(DIVINE)}))
        # The moves and where to invest fold in round cards like the build guide's sections (Fabi, 19.12.2026); a
        # card stays as the player left it while the page refreshes.
        self._hideout_fold(body, "movers", say("movers", language), movers, say("no_movers", language))
        self._hideout_fold(body, "invest", say("invest", language), invest, say("no_invest", language))
        # The tablets' prices stand with the next map (Fabi, 18.12.2026: no tablet in the market report).
        self._hideout_buttons(body, ((say("all_prices", language), lambda: self._open_hideout_price("")),))

    def _hideout_fold(self, body, key, title, rows, empty):
        """A folding round card of the market block with its rows; in the wide window the rows fill two columns,
        row by row (Fabi, 18.12.2026: the Divine stood alone on the left above empty room while the moves ran down the
        right)."""
        from poe2_build_gear_ui import fold_card

        folds = getattr(self, "hideout_folds", None)
        if folds is None:
            folds = self.hideout_folds = {}

        def populate(holder):
            columns = [holder]
            if self._hideout_wide() and rows:
                px = self.layout.px
                grid = tk.Frame(holder, bg=holder.cget("bg"))
                grid.pack(fill="x")
                grid.columnconfigure((0, 1), weight=1, uniform=f"hideout_{key}")
                columns = []
                for index in range(2):
                    column = tk.Frame(grid, bg=grid.cget("bg"))
                    column.grid(row=0, column=index, sticky="new", padx=(px(8) if index else 0, 0))
                    column.guide_card_color = column.cget("bg")
                    columns.append(column)
                if key == "movers":
                    body.hideout_columns = tuple(columns)
            for index, row in enumerate(rows):
                row(columns[index % len(columns)])
            if not rows:
                self._hideout_line(holder, empty, tone="muted", points=10)

        card = fold_card(self, body, title, populate, opened=folds.get(key, True),
                         on_toggle=lambda opened: folds.__setitem__(key, opened))
        card.hideout_fold = key
        return card

    def _hideout_divine(self, parent, report, language):
        """The Divine in Chaos, its change since yesterday and its course as one tile (Fabi, 18.12.2026: the course
        belongs in a tile of its own; in Chaos since 19.12.2026). Returns the course's canvas, None without one."""
        px, theme = self.layout.px, self.theme
        shell, inner, surface = self._hideout_surface(parent, 12)
        shell.pack(fill="x", pady=(0, px(4)))
        tile = tk.Frame(inner, bg=surface, cursor="hand2")
        tile.pack(fill="x", padx=px(5), pady=px(5))
        top = tk.Frame(tile, bg=surface, cursor="hand2")
        top.pack(fill="x")
        image = disc_icon(top, self._hideout_icon(36), art=currency_art(DIVINE) or None, glyph="currency",
                          color=theme.text, ground=mix_color(theme.control, "#000000", .35))
        disc = tk.Label(top, image=image, bg=surface, bd=0, cursor="hand2")
        disc.image = image
        disc.pack(side="left", padx=(0, px(8)))
        words = tk.Frame(top, bg=surface, cursor="hand2")
        words.pack(side="left", fill="x", expand=True)
        parts = [tile, top, disc, words,
                 self.hideout_text(words, say("divine", language, value=number(report.divine, language)), points=13,
                                   bold=True, icons={"Divine": currency_art(DIVINE), "Chaos": currency_art(CHAOS)})]
        if report.divine_day:
            change = (report.divine - report.divine_day) / report.divine_day * 100
            parts.append(self.hideout_text(words, say("yesterday", language, value=number(report.divine_day, language),
                                                      change=percent(change, language)),
                                           ink=SUCCESS if change >= 0 else DANGER, bold=True,
                                           icons={"Chaos": currency_art(CHAOS)}))
        else:
            parts.append(self.hideout_text(words, say("no_day", language), ink=MUTED))
        course = None
        if len(report.course) > 1:
            course = self._hideout_course(tile, report.course)
            parts.append(course)
        self._hideout_click(parts, lambda: self._open_hideout_price(DIVINE))
        return course

    def _hideout_course(self, parent, course):
        """The Divine's course in Chaos as a thin line across the tile, oldest left."""
        px = self.layout.px
        height = px(48 if self._hideout_wide() else 36)
        canvas = tk.Canvas(parent, width=1, height=height, bg=parent.cget("bg"), highlightthickness=0, bd=0,
                           cursor="hand2")
        canvas.pack(fill="x", pady=(px(4), 0))
        color = SUCCESS if course[-1] >= course[0] else DANGER
        low, high = min(course), max(course)
        span = (high - low) or 1

        def draw(event):
            if event.width <= 1:
                return
            canvas.delete("course")
            step = (event.width - px(4)) / (len(course) - 1)
            points = []
            for index, value in enumerate(course):
                points += [px(2) + index * step, height - px(3) - (value - low) / span * (height - px(6))]
            canvas.create_line(*points, fill=color, width=max(1, px(2)), smooth=False, capstyle="round",
                               joinstyle="round", tags=("course",))

        canvas.bind("<Configure>", draw)
        return canvas


    def _open_hideout_price(self, name):
        self.guide_section = "lookup"
        self._style_tabs()
        self.market_type = CURRENCY
        self._set_lookup("market", query=name)

    def _hideout_switch(self, parent, language, shown, automatic):
        """The three blocks as the menu band of the page, like the Atlas page's and the search start page's
        (poe2_lookup_view._lookup_home_band; Fabi, 18.12.2026): a picture with the short word below, the shown block
        on the theme's blue. Below it a quiet note says whether the page chose by itself."""
        from poe2_overlay_theme_art import mix_color as blend

        theme, px = self.theme, self.layout.px
        english = language == "en"
        band = self.card_shell(parent, fill=theme.control, border=theme.edge, radius=px(16), inset=px(3))
        band.pack(fill="x", pady=(0, px(4)))
        band.hideout_band = True
        inner = band.body
        buttons = {}
        for column, block in enumerate(BLOCKS):
            selected = block == shown
            fill = theme.active if selected else theme.control
            surface = self.card_shell(inner, fill=fill, border=fill, radius=px(12), inset=px(2))
            if not selected:
                surface.set_colors(fill=inner.cget("bg"), border=inner.cget("bg"))
            # Each tab shows an original picture: the Waystone like the map index, the class portrait, gold.
            tile = (BLOCK_SHORT[block][english], BLOCK_ICONS[block], None,
                    lambda block=block: self.pick_hideout_block(block), None, self.topic_art(block))
            # Pictures a size larger and no room under the word (Fabi, 18.12.2026), as in the search's band.
            button = self._lookup_tile(surface.body, tile, padding=(px(3), px(3)), wrap=0, icon_size=BAND_ICON,
                                       points=11, grouped=True, stacked=True, goal=True, new_tab=False)
            button.configure(font=self.ui_font(10, "bold" if selected else "normal"), pady=0)
            if selected:
                button.configure(activebackground=blend(theme.active, theme.text, .1))
            surface.activate(button)
            button.pack(fill="both", expand=True, pady=(px(3), 0))
            last = column + 1 == len(BLOCKS)
            surface.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else px(2), 0 if last else px(2)))
            inner.columnconfigure(column, weight=1, uniform="hideout-band")
            button.hideout_block, button.guide_surface = block, surface
            buttons[block] = button
        parent.hideout_switch = buttons

    def topic_art(self, block):
        """The picture of a topic tile: atlas, build or market (also the tabs of the search start page)."""
        if block == "atlas":
            return HUD_ICON_ART.get(BLOCK_ICONS[block], ("",))[0]
        if block == "market":
            return MARKET_ART
        from poe2_build_art import build_icon
        from poe2_companion_ui import build_class_ref, build_entry_class

        # The guide open now or used last: the app keeps its id while another page is shown.
        build = self.companion.current_build()
        class_key = build_entry_class(build) if build else ""
        if class_key and build_icon(self.window, ref := build_class_ref(class_key), 16) is not None:
            return ref
        return UNCUT_SKILL_GEM_ART

    def pick_hideout_block(self, block):
        """Shows `block`; the automatic block's own tab, or None, lets the page choose again."""
        automatic = self.hideout_choice()[1] if block in BLOCKS else None
        self.hideout_pick = block if block in BLOCKS and block != automatic else None
        self.hideout_pick_entry = self._hideout_entry()
        self.update(self.app.state, force=True)


__all__ = ["BLOCKS", "HideoutViewMixin", "MarketReport", "Mover", "best_maps", "choose_block", "endgame_phase", "stale_prices",
           "suggested_maps",
           "exchange", "recent_block",
           "guide_in_use", "market_report", "next_phase"]
