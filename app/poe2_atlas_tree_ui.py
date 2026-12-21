"""Atlas skill tree page of the Endgame reader: a compact overview of what matters while playing (design C).

The page lives in EndgamePanel's text like the other Endgame pages: the sub-trees as round tabs, the goals of the
shown sub-tree as icons, where the goal goes on in the Runbook, the points one has, the next pick as a mastery window
and the tree around that pick. Every value, the node cards and the zoom live in the Atlas planner window
(poe2_atlas_planner), which shares the page's state: what one sets there, the page shows at once, and the other way
round.

The quick view (Dom's feedback through Fabi, 18.12.2026): bigger icons and letters, as in the game, less text and
less room between the parts. The page shows only what is set; the Atlas planner sets it, and its button stands in
the theme's blue on the goal's card (on the tree while no goal is chosen). The goals are icons only; the chosen
one's card shows its icon and name and says in a sentence or two what the goal does, the score and the hints are the
planner's; the tablets share the width, the links fold away.
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from dataclasses import replace

from poe2_atlas_tree import (EXPLORE_ICON, FORMAT_VERSION, GOAL_BY_KEY, LEAGUE_LINKS, MAIN_TREE, TAGS, TREE_ORDER,
                             AtlasAllocation, advice_reason, advise, goal_links, goals_of, league_matches, load_tree,
                             map_title, plan, region_maps, summarize, synergies)
from poe2_atlas_looks import (EXPLORE_COLOR, SELECT, TEXT_LIGHT, TREE_ART, TREE_COLORS, GoalCard, GoalGrid,
                              LeagueBar, LinkChips, MasteryCard, PillButton, goal_color)
from poe2_atlas_import_ui import AtlasImport, text as import_text
from poe2_atlas_tree_view import AtlasTreeView, TREE_SURFACE
from poe2_farming_strategies import (load_masters, load_strategies, master_options, status as farming_status,
                                     strategy as find_strategy)
from poe2_language import display_label
from poe2_overlay_controls import patch_badge, round_corners
from poe2_overlay_theme_art import mix_color
from poe2_tablets import REGULAR_SLOTS, TREE_PLANS, load_tablets, parse_tablet, plan_for, slots as device_slots


TREE_TONE = "#8fb8de"
SOURCE_URL = "https://poe2db.tw/us/atlas-skill-tree/"
# Changes that rebuild the reader's page (the goal icons and the bands follow them); the rest update in place.
STRUCTURE = frozenset({"goal", "budget", "adopt", "reset", "subtree", "clear", "import", "strategy"})
STATUS_MARKS = {"ok": "✓", "change": "!", "open": "?", "free": "·"}
# At most this many Atlas nodes and league goals a link chip names.
LINK_LIMIT = 3
OWN_LIMIT = 12  # own tablets the Map Device keeps
MASTER_POINTS = 4  # choices of one Atlas master that work at once; the Atlas master quests give the points


def _tree_pillars(entry):
    pillars = entry["pillars"]
    return (("atlas_tree", MAIN_TREE), ("league_tree", pillars["league_tree"].get("tree")))


def suggestion_only(entry, pillar):
    """True for a tree pillar that names a goal but no nodes and is only "generisch": a suggestion the planner offers
    beside the own tree, not a goal that replaces it (Fabi, 20.12.2026: for a dedicated farm the normal Atlas tree
    matters little)."""
    part = entry["pillars"][pillar]
    return (part.get("goal") is not None and not part.get("nodes") and not part.get("choices")
            and farming_status(entry, pillar) == "generisch")


def strategy_trees(entry, tree):
    """The goals a strategy sets per tree and its picks of choice nodes: ({tree: goal}, {node: option}). A tree
    pillar's own goal counts unless it is only a suggestion, else the strategy's goal when it belongs to that tree."""
    goals, picks = {}, {}
    wanted = entry.get("goal", {}).get("atlas_goal")
    for pillar, key in _tree_pillars(entry):
        part = entry["pillars"][pillar]
        goal = None if suggestion_only(entry, pillar) else part.get("goal")
        if goal is None and wanted in GOAL_BY_KEY and GOAL_BY_KEY[wanted].tree == key:
            goal = wanted
        if goal in GOAL_BY_KEY and GOAL_BY_KEY[goal].tree == key:
            goals[key] = goal
        picks.update({ident: option for ident, option in part.get("choices", {}).items()
                      if option and ident in tree.nodes})
    return goals, picks


def strategy_suggestions(entry):
    """{tree: goal} of the tree pillars that only suggest a goal (suggestion_only)."""
    return {key: entry["pillars"][pillar]["goal"] for pillar, key in _tree_pillars(entry)
            if suggestion_only(entry, pillar) and entry["pillars"][pillar]["goal"] in GOAL_BY_KEY}


def strategy_placed(entry, tree):
    """{tree: (nodes, {node: option or None})} of the tree pillars that name nodes but set no goal there: the
    strategy puts these nodes into the own tree (Heart of the Well's Rogue Exile nodes), it does not only ring them."""
    goals, _picks = strategy_trees(entry, tree)
    placed = {}
    for pillar, key in _tree_pillars(entry):
        part = entry["pillars"][pillar]
        if key in goals or key not in tree.trees:
            continue
        nodes = tuple(ident for ident in part.get("nodes", ()) if ident in tree.nodes)
        choices = {ident: option for ident, option in part.get("choices", {}).items() if ident in tree.nodes}
        if nodes or choices:
            placed[key] = (nodes, choices)
    return placed


def strategy_nodes(entry, pillar):
    """The nodes a tree pillar of a strategy names, its choice nodes included: what the planner rings."""
    part = entry["pillars"][pillar]
    return tuple(dict.fromkeys([*part.get("nodes", ()), *part.get("choices", {})]))
OVERVIEW_WIDEST = 420  # the reader width (px) up to which the page's tree grows with it
FONT_STEP = 1  # the quick view's letters, one point above the reader's (Fabi, 18.12.2026)
# The quick view's icons in logical pixels (Fabi, 18.12.2026: the league bar's a step bigger again, the tablets a
# little smaller than 96); the tablets share the width.
LEAGUE_ICON, GOAL_ICON, SLOT_ICON = 48, 60, 76
# The tree's window is this much taller than the tree needs, room above and below it (Fabi, 18.12.2026).
TREE_ROOM = 1.1
MAP_ART = "topics/waystones.webp"
TABLET_ART = "atlas/tablet-generic.webp"

TEXT = {
    "planner": ("Atlas-Planer öffnen ↗", "Atlas-Planer öffnen ↗", "Open Atlas planner ↗"),
    "links_fold": ("Verknüpfungen ({count})", "Verknüpfungen ({count})", "Links ({count})"),
    "fit": ("Einpassen", "Einpassen", "Fit"),
    "budget": ("{tree}-Punkte", "{tree}-Points", "{tree} points"),
    "budget_own": ("Deine {tree}-Punkte", "Deine {tree}-Points", "Your {tree} points"),
    "all": ("alle", "alle", "all"),
    "every": ("Alle", "Alle", "All"),
    "goal": ("Ziel", "Ziel", "Goal"),
    # No goal: one plans the tree freely, a sandbox (Fabi, 18.12.2026: "Planungsmodus", not "Erkunden").
    "explore": ("Planungsmodus", "Planungsmodus", "Planning mode"),
    "explore_tip": ("Kein Ziel, du planst frei: Ein Klick auf einen Knoten setzt ihn samt Weg dorthin. Der Baum "
                    "zeigt deinen eigenen Stand.",
                    "Kein Ziel, du planst frei: Ein Klick auf einen Node setzt ihn samt Weg dorthin. Der Tree zeigt "
                    "deinen eigenen Stand.",
                    "No goal, you plan freely: a click on a node takes it and the way to it. The tree shows your own "
                    "picks."),
    "suggested": ("Vorschlag für {goal}: {points}. Du kannst ihn im Baum anpassen.",
                  "Vorschlag für {goal}: {points}. Du kannst ihn im Tree anpassen.",
                  "Suggestion for {goal}: {points}. You can change it in the tree."),
    "adopt": ("Als eigenen Baum übernehmen", "Als eigenen Tree übernehmen", "Use as my tree"),
    "reset": ("Vorschlag zurücksetzen", "Vorschlag zurücksetzen", "Reset suggestion"),
    "clear": ("Baum leeren", "Tree leeren", "Clear tree"),
    "advice": ("Wahl-Empfehlungen", "Choice-Empfehlungen", "Recommended picks"),
    "advice_for": ("Für {goal}: welche Option jeder Wahl-Knoten nehmen sollte.",
                   "Für {goal}: welche Option jeder Choice-Node nehmen sollte.",
                   "For {goal}: the option each choice node should take."),
    "advice_none": ("Wähle ein Ziel oder Knoten im Baum, dann steht hier die nächste Wahl.",
                    "Wähle ein Ziel oder Nodes im Tree, dann steht hier die nächste Wahl.",
                    "Pick a goal or nodes in the tree to see the next pick here."),
    "advice_empty": ("Im Baum ist noch kein Wahl-Knoten gewählt.", "Im Tree ist noch kein Choice-Node gewählt.",
                     "No choice node is allocated yet."),
    "take": ("Übernehmen", "Übernehmen", "Apply"),
    "take_all": ("Alle Empfehlungen übernehmen", "Alle Empfehlungen übernehmen", "Apply all"),
    "drop": ("Abwählen", "Abwählen", "Remove"),
    "level": ("Stufe {level}+", "Level {level}+", "Level {level}+"),
    "free_count": ("{count} Wahl-Knoten: für {topic} egal, freie Wahl.",
                   "{count} Choice-Nodes: für {topic} egal, freie Wahl.",
                   "{count} choice nodes: any pick, it does not matter for {topic}."),
    "summary": ("Auswertung", "Auswertung", "Summary"),
    "points": ("Punkte", "Points", "Points"),
    "source": ("Quelle: PoE2DB ↗", "Quelle: PoE2DB ↗", "Source: PoE2DB ↗"),
    "links": ("Verknüpfungen", "Verknüpfungen", "Links"),
    "link_tablet": ("Tafel · {name}", "Tablet · {name}", "Tablet · {name}"),
    "link_preset": ("Strategie · {name}", "Strategie · {name}", "Strategy · {name}"),
    "link_device": ("Apparat · {name}", "Device · {name}", "Device · {name}"),
    "link_lexicon": ("Lexikon · {name}", "Lexikon · {name}", "Lexicon · {name}"),
    "link_map": ("{name}", "{name}", "{name}"),
    "link_region": ("{name} · {count} Karten", "{name} · {count} Maps", "{name} · {count} maps"),
    "link_synergy": ("Atlas · {name} · {count} Knoten", "Atlas · {name} · {count} Nodes",
                     "Atlas · {name} · {count} nodes"),
    "link_goal": ("{tree} · {name}", "{tree} · {name}", "{tree} · {name}"),
    "synergy_tip": ("Atlas-Knoten mit „{name}“ wirken mit diesem Ziel zusammen; der Atlasbaum zeigt sie umrandet.",
                    "Atlas-Nodes mit „{name}“ wirken mit diesem Ziel zusammen; der Atlas Tree zeigt sie umrandet.",
                    "Atlas nodes with “{name}” work with this goal; the Atlas tree rings them."),
    "points_tip": ("{spent} von {size} Punkten", "{spent} von {size} Points", "{spent} of {size} points"),
}


def text(key, language, **values):
    return display_label(TEXT[key], language).format(**values)


def goal_items(state, language):
    """Explore and the goals of the shown sub-tree: (key, label, art, colour) for the goal icons."""
    items = [("", text("explore", language), EXPLORE_ICON, EXPLORE_COLOR)]
    for goal in goals_of(state.subtree):
        items.append((goal.key, display_label(goal.labels, language), goal.icon, goal_color(goal.key)))
    return items


def goal_tip(state, key, language):
    goal = GOAL_BY_KEY.get(key)
    if goal is None:
        return text("explore", language), text("explore_tip", language), EXPLORE_ICON
    return display_label(goal.labels, language), display_label(goal.summaries, language), goal.icon


def mastery_picks(state, goal):
    """The choice nodes of the shown sub-tree with a recommended option, most important first."""
    if goal is None:
        return []
    return [item for item in advise(state.allocation, goal)
            if item.option is not None and state.tree.tree_of(item.node) == state.subtree]


def mastery_content(state, goal, item, page, pages, language):
    """What the mastery window shows for one pick (poe2_atlas_looks.MasteryCard)."""
    tree = state.tree
    node = tree.nodes[item.node]
    # The own pick when it serves the goal as well, else the one to take.
    shown = item.picked if item.picked in item.accept else item.option
    options = [(entry["id"], tree.option_text(item.node, entry["id"], language), entry["id"] == item.picked,
                entry["id"] == shown) for entry in node.get("choices", ())]
    subtitle = advice_reason(item, goal, language)
    if node.get("level"):
        subtitle += " · " + text("level", language, level=node["level"])
    return {"node": item.node, "name": tree.name(item.node, language), "subtitle": subtitle,
            "icon": f"atlas/tree/{node['icon']}" if "icon" in node else "", "status": item.status,
            "options": options, "page": page, "pages": pages, "can_take": item.status in ("open", "change")}


def link_chips(state, language, resolve=None, *, on_goal=None, on_synergy=None):
    """Where the shown goal (or the shown league without a goal) goes on: (label, art, colour, command) chips.

    resolve(kind, target) gives (name, art, command) for links into other Endgame tabs and the Lexicon, or None when
    there is no such entry; without it those links name only what they point at.
    """
    tree = state.tree
    goal = GOAL_BY_KEY.get(state.goal)
    subtree = state.subtree
    color = TREE_COLORS.get(subtree, EXPLORE_COLOR)
    if goal is not None:
        links = goal_links(goal)
    else:
        links = LEAGUE_LINKS.get(subtree, ())
    chips = []
    for kind, target in links:
        if kind == "region":
            found = region_maps(target)
            if found:
                labels, count = found
                chips.append((text("link_region", language, name=display_label(labels, language), count=count),
                              MAP_ART, color, None))
            continue
        found = resolve(kind, target) if resolve else None
        if kind == "map":
            name = map_title(target, language)
            if name:
                chips.append((text("link_map", language, name=name), MAP_ART, color, found[2] if found else None))
            continue
        if kind == "lexicon":
            name = tree.tree_name(subtree, language)
            chips.append((text("link_lexicon", language, name=name), TREE_ART.get(subtree), color,
                          found[2] if found else None))
            continue
        if found:
            name, art, command = found
            chips.append((text(f"link_{kind}", language, name=name), art or TABLET_ART, color, command))
    if goal is not None:
        for tag, nodes in synergies(tree, goal)[:LINK_LIMIT]:
            name = next((display_label(item.labels, language) for item in TAGS if item.key == tag), tag)
            chips.append((text("link_synergy", language, name=name, count=len(nodes)), TREE_ART[MAIN_TREE],
                          TREE_COLORS[MAIN_TREE], (lambda nodes=nodes: on_synergy(nodes)) if on_synergy else None))
        for other in league_matches(tree, goal)[:LINK_LIMIT]:
            chips.append((text("link_goal", language, tree=tree.tree_name(other.tree, language),
                               name=display_label(other.labels, language)), other.icon,
                          TREE_COLORS.get(other.tree, color),
                          (lambda key=other.key: on_goal(key)) if on_goal else None))
    return chips


def planner_button(parent, label, command, *, ground, palette, px, font):
    """The way to the Atlas planner: a button in the theme's dark blue with light letters, no frame (Fabi,
    18.12.2026: blue, not sand; the Atlas HUD has no main button in sand)."""
    return PillButton(parent, label, command, ground=ground, fill=palette.get("active") or SELECT, line=None,
                      text=TEXT_LIGHT, px=px, font=font, tall=34, size=10)


def place_planner_button(host, button, px):
    """The button at the top right over its host, made after it so that it stands above it."""
    button.place(in_=host, relx=1, anchor="ne")
    host.reserve = int(button["width"]) + px(10)
    host.reserve_height = int(button["height"])
    host.draw()


def budget_label(state, language):
    if state.budget >= state.tree.size(state.subtree):
        return f"{state.budget} ({text('all', language)})"
    return str(state.budget)


class AtlasTreeState:
    """What the page and the planner show: the own tree, a goal and the points one has per sub-tree, the shown
    sub-tree.

    Every sub-tree has its own goal and points: the Atlas tree plans for currency while the Breach tree plans for
    Hiveblood. A sub-tree with a goal shows the goal's suggestion, one without it the own tree. goal and budget are
    those of the shown sub-tree. Both views register a listener; notify(source, kind) tells the other one what changed.
    """

    def __init__(self, tree=None, saved=None):
        self.tree = tree or load_tree()
        self.goals = {}
        self.budgets = {key: self.tree.size(key) for key in self.tree.trees}
        self.subtree = MAIN_TREE
        self.mine = AtlasAllocation(self.tree)
        # A tree read from the game (poe2_atlas_import_ui): its sub-tree shows it until one takes it over or not.
        self.preview = None
        self.preview_tree = None
        self.suggested = {}
        self.selected = None
        self.highlight = frozenset()  # Atlas nodes a league goal's link rings in the Atlas tree
        self.values_open = False
        # The Map Device (poe2_tablets): the City map's fourth slot, a base chosen per slot instead of the plan's,
        # the player's own tablets as the game copied them and which slot holds one of them; the open slot.
        self.device_city = False
        self.device_bases = {}
        self.own_tablets = []
        self.device_own = {}
        self.device_slot = None
        self.device_key = ""  # the goal the device planned for last: the bare Atlas tree keeps showing it
        # Farming strategies and the Atlas masters (poe2_farming_strategies): the chosen strategy, the choices
        # of every master, as in the game each master keeps its own, and the master the setup uses. A strategy's
        # picks in a tree (Steve's Ulaman where the goal's suggestion would take Amanamu) go into the suggestion of
        # that tree's goal while the strategy is chosen.
        self.strategy = ""
        self.masters = {}
        self.master = ""
        self.strategy_goals = {}
        self.strategy_picks = {}
        # Sub-trees where the strategy put its nodes into the own tree without a goal: no best goal is picked there.
        self.strategy_set = frozenset()
        self.listeners = {}
        self.restore(saved)

    def restore(self, data):
        if not isinstance(data, dict):
            return
        self.mine = AtlasAllocation.from_dict(self.tree, data.get("mine"))
        goals = data.get("goals") if isinstance(data.get("goals"), dict) else {MAIN_TREE: data.get("goal")}
        for key, value in goals.items():
            goal = GOAL_BY_KEY.get(value) if isinstance(value, str) else None
            if goal is not None and goal.tree == key:
                self.goals[key] = value
        if data.get("subtree") in self.tree.trees:
            self.subtree = data["subtree"]
        budgets = data.get("budgets") if isinstance(data.get("budgets"), dict) else {MAIN_TREE: data.get("budget")}
        for key, value in budgets.items():
            if key in self.budgets and isinstance(value, int) and not isinstance(value, bool):
                self.budgets[key] = max(0, min(self.tree.size(key), value))
        device = data.get("device") if isinstance(data.get("device"), dict) else {}
        self.device_city = device.get("city") is True
        self.device_key = device.get("goal") if device.get("goal") in GOAL_BY_KEY else ""
        bases = load_tablets()["bases"]
        slot_range = range(1, REGULAR_SLOTS + 2)
        self.device_bases = {int(key): value for key, value in (device.get("bases") or {}).items()
                             if str(key).isdecimal() and int(key) in slot_range and value in bases}
        own = device.get("own") if isinstance(device.get("own"), list) else []
        self.own_tablets = [raw for raw in own if isinstance(raw, str) and 0 < len(raw) <= 8000][:OWN_LIMIT]
        self.device_own = {int(key): value for key, value in (device.get("slots") or {}).items()
                           if str(key).isdecimal() and int(key) in slot_range and isinstance(value, int)
                           and not isinstance(value, bool) and 0 <= value < len(self.own_tablets)}
        masters = data.get("masters") if isinstance(data.get("masters"), dict) else {}
        known = master_options(load_masters())
        self.masters = {}
        for master, chosen in masters.items():
            if isinstance(chosen, list):
                kept = [ident for ident in dict.fromkeys(chosen) if known.get(ident, ("",))[0] == master]
                if kept:
                    self.masters[master] = kept[:MASTER_POINTS]
        owners = {owner for owner, _option in known.values()}
        self.master = data.get("master") if data.get("master") in owners else ""
        entry = find_strategy(load_strategies(), data.get("strategy")) if isinstance(data.get("strategy"), str) \
            else None
        self.strategy = entry["id"] if entry else ""
        self.strategy_goals, self.strategy_picks = strategy_trees(entry, self.tree) if entry else ({}, {})
        self.strategy_set = frozenset(strategy_placed(entry, self.tree)) if entry else frozenset()

    def to_dict(self):
        # "goal" and "budget" keep the Atlas tree's for older Runbooks.
        return {"version": FORMAT_VERSION, "goal": self.goals.get(MAIN_TREE, ""), "goals": dict(self.goals),
                "subtree": self.subtree, "budget": self.budgets[MAIN_TREE], "budgets": dict(self.budgets),
                "mine": self.mine.to_dict(),
                "device": {"city": self.device_city, "goal": self.device_key, "own": list(self.own_tablets),
                           "bases": {str(key): value for key, value in self.device_bases.items()},
                           "slots": {str(key): value for key, value in self.device_own.items()}},
                "strategy": self.strategy, "master": self.master,
                "masters": {key: list(value) for key, value in self.masters.items() if value}}

    # Farming strategies and the Atlas masters ---------------------------------------------------------------------
    def master_choices(self, master):
        return list(self.masters.get(master, ()))

    def toggle_master_choice(self, master, option):
        """A master's choice on or off; True when it changed. Without a free point a choice does not go in: the game
        lets 4 work at once (Points: free (all))."""
        chosen = self.masters.setdefault(master, [])
        if option in chosen:
            chosen.remove(option)
        elif len(chosen) >= MASTER_POINTS:
            return False
        else:
            chosen.append(option)
        self.master = master
        return True

    def choose_strategy(self, entry):
        """A strategy fills every pillar: the master and its choices, the goals of the Atlas and league tree with the
        strategy's picks, the full league tree where the strategy takes all of it, the Map Device's tablets and
        the City map's fourth slot. A tree pillar with nodes but no goal puts its nodes into the own tree (they are
        set, not only ringed); one that only suggests a goal leaves the own tree as it is (strategy_suggestions).
        None forgets the strategy and its picks; what it set stays."""
        self.suggested.clear()
        if not entry:
            self.strategy, self.strategy_goals, self.strategy_picks = "", {}, {}
            self.strategy_set = frozenset()
            return
        self.strategy = entry["id"]
        self.strategy_goals, self.strategy_picks = strategy_trees(entry, self.tree)
        pillars = entry["pillars"]
        part = pillars["master"]
        self.master = part["master"]
        self.masters[self.master] = list(part.get("options", ()))[:MASTER_POINTS]
        self.goals.update(self.strategy_goals)
        own_trees = strategy_placed(entry, self.tree)
        for key, (nodes, choices) in own_trees.items():
            # The own tree shows there: its nodes stay, the strategy's come on top.
            self.goals.pop(key, None)
            for ident in nodes:
                if ident not in self.mine.nodes:
                    self.mine.allocate(ident)
            for ident, option in choices.items():
                if option:
                    self.mine.choose(ident, option)
                elif ident not in self.mine.nodes:
                    self.mine.allocate(ident)
        self.strategy_set = frozenset(own_trees)
        league = pillars["league_tree"]
        if league.get("all") and league.get("tree") in self.budgets:
            self.budgets[league["tree"]] = self.tree.size(league["tree"])
        bases = load_tablets()["bases"]
        numbers = iter(range(1, REGULAR_SLOTS + 2))
        self.device_bases, self.device_own, self.device_slot, placed = {}, {}, None, 0
        for slot in pillars["tablets"].get("slots", ()):
            base = slot.get("tablet") or slot["base"]
            for _ in range(slot.get("count", 1)):
                number = next(numbers, None)
                if number is None:
                    break
                placed += 1
                if base in bases:
                    self.device_bases[number] = base
        self.device_city = pillars["location"].get("kind") == "city" or placed > REGULAR_SLOTS
        league_goal = self.strategy_goals.get(league.get("tree")) or TREE_PLANS.get(league.get("tree"), "")
        self.device_key = league_goal if league_goal in GOAL_BY_KEY else self.device_key
        self.selected = None
        self.highlight = frozenset()

    # The Map Device ---------------------------------------------------------------------------------------------
    def device_goal(self):
        """The goal the device plans for: the shown one, else the league tree's first, else the last one (the
        bare Atlas tree, also when the tablet nodes are ringed there)."""
        goal = GOAL_BY_KEY.get(self.goal) or GOAL_BY_KEY.get(TREE_PLANS.get(self.subtree, ""))
        if goal is not None:
            self.device_key = goal.key
        return goal or GOAL_BY_KEY.get(self.device_key)

    def device_plan(self):
        goal = self.device_goal()
        return plan_for(goal.key) if goal is not None else None

    def device_slots(self):
        """[(Slot, OwnTablet or None)]: the plan's slots with the bases one chose and the own tablets one put in."""
        plan = self.device_plan()
        if plan is None:
            return []
        if self.device_bases:
            bases = [self.device_bases.get(number, base)
                     for number, base in enumerate((*plan.slots, plan.city), 1)]
            plan = replace(plan, slots=tuple(bases[:REGULAR_SLOTS]), city=bases[REGULAR_SLOTS])
        result = []
        for slot in device_slots(plan, self.device_city):
            own = self.device_own.get(slot.number)
            tablet = parse_tablet(self.own_tablets[own]) if own is not None and own < len(self.own_tablets) else None
            if tablet is not None:
                slot = replace(slot, base=tablet.base)
            result.append((slot, tablet))
        return result

    def add_own_tablet(self, raw):
        """A tablet from the game's copied text; returns it, or None when the text is no tablet."""
        tablet = parse_tablet(raw)
        if tablet is None:
            return None
        if raw not in self.own_tablets:
            self.own_tablets.insert(0, raw)
            # Slots keep their tablet: every index moves one down; the oldest beyond the limit goes.
            self.device_own = {number: index + 1 for number, index in self.device_own.items()
                               if index + 1 < OWN_LIMIT}
            del self.own_tablets[OWN_LIMIT:]
        return tablet

    def remove_own_tablet(self, index):
        if not 0 <= index < len(self.own_tablets):
            return
        del self.own_tablets[index]
        self.device_own = {number: own - (own > index) for number, own in self.device_own.items() if own != index}

    def put_own_tablet(self, number, index):
        """An own tablet into a slot; None or the same tablet again takes it out."""
        if index is None or self.device_own.get(number) == index:
            self.device_own.pop(number, None)
        elif 0 <= index < len(self.own_tablets):
            self.device_own = {key: value for key, value in self.device_own.items() if value != index}
            self.device_own[number] = index

    def set_device_base(self, number, base):
        """Another base in a slot; the plan's base again forgets the choice."""
        plan = self.device_plan()
        planned = (*plan.slots, plan.city)[number - 1] if plan is not None and 0 < number <= len(plan.slots) + 1 else None
        if base == planned or base not in load_tablets()["bases"]:
            self.device_bases.pop(number, None)
        else:
            self.device_bases[number] = base
        self.device_own.pop(number, None)

    @property
    def goal(self):
        """The goal of the shown sub-tree, or "" while it shows the own tree."""
        return self.goals.get(self.subtree, "")

    @property
    def budget(self):
        """The points one has in the shown sub-tree."""
        return self.budgets[self.subtree]

    def allocation_of(self, subtree):
        """What a sub-tree shows: a tree read from the game, else the suggestion of its goal, else the own tree."""
        if self.preview is not None and subtree == self.preview_tree:
            return self.preview
        key = self.goals.get(subtree)
        if not key:
            return self.mine
        if key not in self.suggested:
            planned = plan(self.tree, GOAL_BY_KEY[key], self.budgets[subtree])
            if self.strategy_goals.get(subtree) == key and self.strategy_picks:
                planned = AtlasAllocation(self.tree, planned.nodes, {**planned.choices, **self.strategy_picks})
            self.suggested[key] = planned
        return self.suggested[key]

    @property
    def allocation(self):
        return self.allocation_of(self.subtree)

    def spent_by_tree(self):
        """The points every sub-tree spends as shown: by its suggestion or by the own tree."""
        return {key: self.allocation_of(key).spent(key) for key in self.tree.trees}

    def summary(self, language, *, hint_limit=3):
        return summarize(self.allocation, language, self.goal or None, hint_limit=hint_limit, budget=self.budget,
                         subtree=self.subtree)

    def advice_goal(self, summary=None):
        """The goal the picks follow: the chosen one, else the one the own tree serves best; none where the strategy
        set its nodes without a goal (it did not pick them for a goal of the tree)."""
        if self.goal:
            return GOAL_BY_KEY[self.goal]
        if self.subtree in self.strategy_set:
            return None
        return GOAL_BY_KEY.get(summary.goal) if summary is not None else None

    def set_budget(self, value):
        """The points one has in the shown sub-tree; its suggestion is planned again. True when they changed."""
        value = max(0, min(self.tree.size(self.subtree), int(value)))
        if value == self.budget:
            return False
        self.budgets[self.subtree] = value
        for key in [key for key in self.suggested if GOAL_BY_KEY[key].tree == self.subtree]:
            del self.suggested[key]
        return True

    def choose_goal(self, key):
        """A goal shows its sub-tree with the suggestion; "" goes back to the own tree of the shown sub-tree."""
        goal = GOAL_BY_KEY.get(key)
        if goal is None:
            self.goals.pop(self.subtree, None)
        else:
            self.goals[goal.tree] = key
            self.subtree = goal.tree
        self.selected = None
        self.highlight = frozenset()
        self.device_goal()

    def choose_subtree(self, key, highlight=()):
        """Show another sub-tree; highlight rings nodes of it, such as the Atlas nodes of a league goal."""
        self.device_goal()  # the device keeps the goal of the tree one leaves
        changed = key in self.tree.trees and key != self.subtree
        if changed:
            self.subtree = key
            self.selected = None
        if changed or highlight:
            self.highlight = frozenset(highlight)
        return changed or bool(highlight)

    def reset_suggestion(self):
        self.suggested.pop(self.goal, None)

    def adopt(self):
        """Every shown suggestion becomes the own tree; sub-trees without a goal keep the own picks. The goals
        stay chosen: the reader then shows the overview of the strategy one took, not the planning mode (Fabi,
        18.12.2026)."""
        tree = self.tree
        planned = {key: self.allocation_of(key) for key in self.goals}
        kept = {ident for ident in self.mine.nodes if tree.tree_of(ident) not in planned}
        choices = {ident: option for ident, option in self.mine.choices.items() if ident in kept}
        nodes = set(kept)
        for key, allocation in planned.items():
            part = {ident for ident in allocation.nodes if tree.tree_of(ident) == key}
            nodes |= part
            choices.update({ident: option for ident, option in allocation.choices.items() if ident in part})
        self.mine = AtlasAllocation(tree, nodes, choices)

    def is_own(self, subtree=None):
        """True when what the sub-tree shows is the own tree there: no goal, or its suggestion taken over."""
        key = subtree or self.subtree
        if not self.goals.get(key):
            return True
        tree, planned = self.tree, self.allocation_of(key)
        part = {ident for ident in planned.nodes if tree.tree_of(ident) == key}
        own = {ident for ident in self.mine.nodes if tree.tree_of(ident) == key}
        return part == own and all(self.mine.choices.get(ident) == option
                                   for ident, option in planned.choices.items() if ident in part)

    def take_advice(self, items):
        """Apply the recommended option of each advice item; returns how many picks changed."""
        allocation, changed = self.allocation, 0
        for item in items:
            if item.option is not None and item.status in ("open", "change"):
                allocation.choose(item.node, item.option)
                changed += 1
        return changed

    def watch(self, key, callback):
        self.listeners[key] = callback

    def forget(self, key):
        self.listeners.pop(key, None)

    def notify(self, source, kind):
        for key, callback in list(self.listeners.items()):
            if key != source:
                callback(kind)


class AtlasTreePage:
    """One render of the page into the panel's reader text."""

    def __init__(self, panel, state, on_change=None):
        self.panel = panel
        self.state = state
        self.tree = state.tree
        self.on_change = on_change
        self.language = panel.get_language()
        self.px = panel.px
        self.palette = panel.palette
        self.tone = panel.tab_colors.get("tree", TREE_TONE) if panel.color_headings else panel.palette["gold"]
        self.summary = None
        self.picks, self.pick_node = [], None
        self.rerender_job = None
        self.links = self.goal_card = None
        self._build()
        state.watch("hud", self._external_change)

    # Layout -----------------------------------------------------------------------------------------------------
    def _font(self, size, weight="normal", title=False):
        panel = self.panel
        return panel.make_font(panel.title_font if title else panel.ui_font, size + FONT_STEP, weight)

    def _surface(self, amount=.04):
        raw = mix_color(self.palette["control"], self.tone, amount) if self.panel.tint_sections \
            else self.palette["control"]
        return raw, self.panel.card_fill(raw)

    def _band(self, wraps=None, *, surface=None):
        """A frame on a line of its own as wide as the reader; the panel sizes it and wraps its labels."""
        frame = tk.Frame(self.panel.text, bg=surface or self.panel.text["bg"])
        frame.detail_inset = frame.detail_right = 0
        frame.columnconfigure(0, weight=1)
        self.panel.card_grids.append((frame, 1, wraps if wraps is not None else []))
        self.panel._embed_line(frame)
        return frame

    def _reader_width(self):
        """The reader's inner width. Like the quest pictures, a later resize draws the page anew."""
        panel = self.panel
        width = panel.text.winfo_width()
        if width > 1:
            panel.variant_content_width = width
        else:
            width = max(panel.winfo_width(), self.px(270))
        return width - 2 * (int(panel.text["padx"]) + int(panel.text["highlightthickness"]))

    def _tips(self, canvas, detail):
        """Hover text for a drawn row of icons, through the reader's term tooltips."""
        panel = self.panel
        canvas.detail_at_point = detail
        canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(canvas)

    def _pill(self, parent, label, command, *, primary=False, ground=None, tall=26, size=9):
        palette = self.palette
        ground = ground or parent["bg"]
        return PillButton(parent, label, command, ground=ground, fill=mix_color(ground, "#ffffff", .06),
                          line=mix_color(ground, "#ffffff", .14), text=palette["text"], px=self.px, font=self._font,
                          primary=primary, tall=tall, size=size)

    def _build(self):
        panel, language, state, palette = self.panel, self.language, self.state, self.palette
        ground = panel.text["bg"]
        summary = self.summary = state.summary(language)
        goal_key = state.advice_goal(summary)
        # What shows besides the bar, the goals and the tree: only parts with something in them.
        self.built = self._parts(summary, goal_key)

        # The sub-trees: each has its own goal and points; their names show where the reader is wide enough.
        raw, fill = self._surface()
        band = self._band()
        self.league_bar = LeagueBar(band, ground=ground, surface=fill, line=palette["edge"], text=palette["text"],
                                    muted=palette["muted"], px=self.px, font=self._font, on_pick=self._choose_subtree,
                                    names=True, icon=LEAGUE_ICON)
        self.league_bar.grid(row=0, column=0, sticky="ew", pady=(self.px(2), 0))
        self._tips(self.league_bar, self._league_tip)

        # The goals of the shown sub-tree as icons; the hover names them.
        band = self._band()
        self.goal_grid = GoalGrid(band, ground=ground, text=palette["text"], muted=palette["muted"], px=self.px,
                                  font=self._font, on_pick=self._choose_goal, size=GOAL_ICON, smallest=32, widest=88,
                                  labels=False)
        self.goal_grid.grid(row=0, column=0, sticky="ew")
        self._tips(self.goal_grid, self._goal_tip)

        # The points show in the league bar; the chosen goal's card and the tree follow right under the goals.
        has_card, has_mastery = self.built
        self.points = self.goal_card = self.mastery = None
        if has_card:
            # What one clicked and what it does, beside the way to the planner (Fabi, 18.12.2026: the score and
            # "Stark spezialisiert" are the planner's; the card keeps its tile and shows the goal's icon).
            band = self._band()
            self.goal_card = GoalCard(band, ground=ground, card=fill, line=palette["edge"], text=palette["text"],
                                      px=self.px, font=self._font)
            self.goal_card.grid(row=0, column=0, sticky="ew", pady=(self.px(2), self.px(2)))

        # The tree around the pick, above the pick's mastery window (Fabi, 18.12.); the whole tree is one click
        # away in the planner.
        holder = self._band()
        self.view = AtlasTreeView(holder, state, mode="overview", px=self.px, language=language, tone=self.tone,
                                  danger=palette["danger"], font=self._font, on_change=self._view_changed,
                                  hide_tips=panel.term_tips.hide if panel.term_tips else None,
                                  edge=palette["edge"])
        self.view.framing = self._frame_tree
        self.view.on_view = self._view_moved
        self.canvas = self.view.canvas
        self.hits = self.view.hits
        self.canvas.grid(row=0, column=0, sticky="ew", pady=(self.px(2), self.px(2)))
        self.canvas.configure(height=self._canvas_height())
        # Slightly rounded corners as the HUD's cards (Fabi, 18.12.2026), its edge along them.
        round_corners(self.canvas, self.px(8), self.canvas["bg"], ground, edge=self.canvas["highlightbackground"])
        self.canvas.detail_at_point = self.view.hover
        # Tooltips over the canvas count only where the reader shows it, not behind the footer. The wheel over the
        # tree zooms it, dragging moves it; once it shows the whole sub-tree, the wheel scrolls the reader again.
        self.canvas.detail_viewport = panel.text
        if panel.term_tips:
            panel.term_tips.register(self.canvas)
        views = getattr(panel, "wheel_zoom_views", None)
        if views is not None:
            views.add(self.canvas)
        # A new page (a goal, a sub-tree) keeps the player's zoom on the same sub-tree.
        kept = getattr(state, "overview_view", None)
        if kept and kept[0] == state.subtree and kept[1].user_view:
            self.view.user_view, self.view.zoom, self.view.center = True, kept[1].zoom, kept[1].center
        self.fit_button = self._pill(holder, text("fit", language), self.view.fit, ground=TREE_SURFACE)
        self._view_moved()
        self._planner_button(language, fill)
        self._import_parts(language, holder)

        # The tablets are not on this page: the Atlas tree is the tree, the Map Device its own page, and the Atlas
        # planner brings both together (Fabi, 18.12.2026); the node's card moves up under the tree.

        # The next pick as the game's mastery window, while there is one.
        if has_mastery:
            band = self._band()
            self.mastery = MasteryCard(band, ground=ground, card=fill, line=palette["edge"], text=palette["text"],
                                       muted=palette["muted"], px=self.px, font=self._font,
                                       texts={"take": text("take", language), "drop": text("drop", language),
                                              "empty": text("advice_none", language)},
                                       on_choose=self._choose_option, on_take=self._take_pick,
                                       on_drop=self._drop_node, on_page=self._page, on_node=self._show_node)
            self.mastery.grid(row=0, column=0, sticky="ew", pady=(self.px(2), self.px(2)))
        # The end of the page in one row that breaks where the reader is narrow (Fabi, 18.12.2026: "die 3 Knöpfe
        # nicht alle untereinander"): where the goal goes on in the Runbook, folded away so the quick view keeps its
        # text short; the checked game version; the source. How the page works is in the hover and the planner.
        self.links = self.links_toggle = None
        chips = link_chips(state, language, getattr(panel, "atlas_link", None), on_goal=self._goal_link,
                           on_synergy=self._synergy_link)
        row = panel.text
        start = row.index("end-1c")
        if chips:
            # The fold stays as the player left it while the reader is open.
            opened = getattr(panel, "atlas_links_open", False)
            self.links_toggle = self._pill(row, f"{text('links_fold', language, count=len(chips))} "
                                           f"{'▾' if opened else '▸'}", self._toggle_links)
            row.window_create("end", window=self.links_toggle, align="center")
            row.insert("end", "  ")
        badge = patch_badge(row, self.tree.patch, language, base=palette["control"], text=palette["text"],
                            font=self._font(8, "bold"), px=self.px)
        row.window_create("end", window=badge, align="center")
        row.insert("end", "  ")
        self.source_button = self._pill(row, text("source", language), lambda: webbrowser.open(SOURCE_URL))
        row.window_create("end", window=self.source_button, align="center")
        # The line ends behind the last chip: the reader trims an open last line, and with it the chip.
        row.insert("end", "\n")
        row.tag_add("quest-meta", start, "end-1c")
        if chips and opened:
            band = self._band()
            self.links = LinkChips(band, ground=ground, text=palette["text"], px=self.px, font=self._font)
            self.links.grid(row=0, column=0, sticky="ew", pady=(self.px(2), 0))
            self.links.show(chips)
        self._refresh()

    def _import_parts(self, language, holder):
        """The own tree from the game (Fabi, 18.12.2026): the button on the tree, while it runs a card below it with
        what was read and the way on."""
        panel = self.panel
        self.import_button = None
        flow = getattr(panel, "atlas_import", None)
        if flow is None:
            if AtlasImport.available(panel):
                self.import_button = self._pill(holder, import_text("button", language), self._start_import,
                                                ground=TREE_SURFACE)
                self.import_button.place(in_=self.canvas, relx=1, rely=1, x=-self.px(8), y=-self.px(8), anchor="se")
            return
        palette = self.palette
        raw, _ = self._surface()
        wraps = []
        band = self._band(wraps)
        card = panel.make_card(band, bg=band["bg"], fill=raw, border=palette["edge"], radius=self.px(10),
                               inset=self.px(3))
        card.grid(row=0, column=0, sticky="ew", pady=(self.px(2), self.px(2)))
        body = card.body
        body.columnconfigure(0, weight=1)
        ground = body["bg"]
        pad = self.px(10)
        tk.Label(body, text=import_text("title", language), bg=ground, fg=self.tone, font=self._font(10, "bold"),
                 anchor="w").grid(row=0, column=0, sticky="ew", padx=pad, pady=(self.px(6), 0))
        inks = {"text": palette["text"], "muted": palette["muted"], "danger": palette["danger"],
                "note": palette.get("gold", palette["text"]), "ok": palette.get("success", palette["text"])}
        row = 0
        for row, (line, role) in enumerate(flow.lines(language), start=1):
            label = tk.Label(body, text=line, bg=ground, fg=inks.get(role, palette["text"]), font=self._font(9),
                             anchor="w", justify="left", wraplength=1)
            label.grid(row=row, column=0, sticky="ew", padx=pad, pady=(self.px(3), 0))
            wraps.append(label)
        buttons = tk.Frame(body, bg=ground)
        buttons.grid(row=row + 1, column=0, sticky="ew", padx=pad, pady=(self.px(8), self.px(8)))
        pills = [self._pill(buttons, label, action, primary=primary, ground=ground)
                 for label, action, primary in flow.buttons(language)]

        def flow_pills(event=None):
            # The buttons break onto a second row where the reader is narrow.
            room, x, line, gap = buttons.winfo_width(), 0, 0, self.px(6)
            if room <= 1:
                room = self._reader_width() - 2 * pad
            for index, pill in enumerate(pills):
                width = pill.winfo_reqwidth()
                if index and x + width > room:
                    line, x = line + 1, 0
                pill.grid(row=line, column=0, sticky="w", padx=(x, 0), pady=(self.px(4) if line else 0, 0))
                x += width + gap

        buttons.columnconfigure(0, weight=1)
        flow_pills()
        buttons.bind("<Configure>", flow_pills, add="+")
        self.import_card = card

    def _start_import(self):
        panel = self.panel
        flow = panel.atlas_import = AtlasImport(panel, self.state)
        flow.start()
        self._rerender("import")

    def _import_changed(self, saved=False):
        """The take-over went a step on: the page shows its card and the preview in the tree."""
        if saved:
            self._save()
        self.state.notify("hud", "import")
        if self.rerender_job is None:
            self.rerender_job = self.canvas.after_idle(self._render_again)

    def _planner_button(self, language, card):
        """The Atlas planner's button: in the head row of the goal's card, in its last row where the head row cannot
        hold it (Fabi, 18.12.2026); on the tree while no goal is chosen."""
        self.planner_button = None
        panel = self.panel
        if not getattr(panel, "open_atlas_planner", None):
            return
        host, ground = (self.goal_card, card) if self.goal_card is not None else (self.canvas, TREE_SURFACE)
        button = planner_button(host.master, text("planner", language), panel.open_atlas_planner, ground=ground,
                                palette=self.palette, px=self.px, font=self._font)
        if host is self.goal_card:
            host.hold(button)
        else:
            button.place(in_=host, relx=1, x=-self.px(8), y=self.px(8), anchor="ne")
        self.planner_button = button

    def _parts(self, summary, goal_key):
        """(goal card, mastery window): which of them the page shows. The card shows for every mode, the planning
        mode included (Fabi, 18.12.2026: one sees what one has open)."""
        return True, bool(mastery_picks(self.state, goal_key))

    def _largest_scale(self):
        """Nodes no larger than in a reader about 420 px wide: a wider reader shows more of the tree, not bigger
        nodes."""
        left, _, right, _ = self.view.bounds()
        return (self.px(OVERVIEW_WIDEST) - self.view.margin()) / max(400, right - left)

    def _canvas_height(self):
        """As tall as the shown sub-tree needs at the reader's width; a short crop around the pick that grows a
        little with a wide reader."""
        text_widget = self.panel.text
        width = text_widget.winfo_width()
        width = (width if width > 1 else self.px(400)) - self.px(4)
        view = self.view
        left, top, right, bottom = view.bounds()
        margin = view.margin()
        scale = min((width - margin) / max(400, right - left), self._largest_scale())
        wanted = max(400, bottom - top) * scale + margin
        # Taller than before, so that more of the sub-tree shows (Fabi, 18.12.2026: "weiter rauszoombar"), and
        # TREE_ROOM more above and below it (Fabi, 18.12.2026: "10 % mehr Platz nach oben und unten").
        limit = max(self.px(360), min(self.px(560), width))
        return round(max(self.px(160), min(limit, wanted)) * TREE_ROOM)

    def _frame_tree(self, width, height):
        """The sub-tree across the width (nodes at most their size in a narrow reader), centred on the pick of the
        mastery window where it is taller."""
        view, nodes = self.view, self.tree.nodes
        left, top, right, bottom = view.bounds()
        margin = view.margin()
        across = min((width - margin) / max(400, right - left), self._largest_scale())
        fitted = min(across, (height - margin) / max(400, bottom - top))
        view.zoom = max(1.0, across / fitted) if fitted > 0 else 1.0
        middle = (top + bottom) / 2
        if view.focus in nodes and view.zoom > 1.0:
            half = (height / 2) / (fitted * view.zoom)
            spare = margin / (fitted * view.zoom)
            middle = min(max(nodes[view.focus]["y"], top + half - spare), bottom - half + spare)
        view.center = (left + right) / 2, middle

    # Filling ----------------------------------------------------------------------------------------------------
    def _refresh(self):
        state, language, palette = self.state, self.language, self.palette
        self.summary = state.summary(language)
        goal = state.advice_goal(self.summary)
        if self._parts(self.summary, goal) != self.built:
            # A part comes or goes (the first node, the last pick): the page is built again.
            if self.rerender_job is None:
                self.rerender_job = self.canvas.after_idle(self._render_again)
        self.view.goal = goal
        spent = state.spent_by_tree()
        # Spent of the points one has, as the game counts them.
        self.league_bar.show(TREE_ORDER, state.subtree, spent, {key: state.budgets[key] for key in TREE_ORDER},
                             {key: self.tree.tree_name(key, language) for key in TREE_ORDER})
        self.goal_grid.show(goal_items(state, language), state.goal)
        if self.points is not None:
            self.points.show(state.budget, self.tree.size(state.subtree))
        if self.goal_card is not None:
            self.goal_card.show(*goal_tip(state, state.goal, language), goal_color(state.goal))
        self._fill_mastery(goal)
        self.view.draw()

    def _fill_mastery(self, goal):
        state, language = self.state, self.language
        self.picks = mastery_picks(state, goal)
        if not self.picks or self.mastery is None:
            self.pick_node = None
            self.view.focus = None
            return
        nodes = [item.node for item in self.picks]
        if self.pick_node not in nodes:
            pending = next((item for item in self.picks if item.status in ("open", "change")), self.picks[0])
            self.pick_node = pending.node
        page = nodes.index(self.pick_node)
        self.view.focus = self.pick_node
        self.mastery.show(mastery_content(state, goal, self.picks[page], page, len(self.picks), language))

    def _league_tip(self, x, y):
        key = self.league_bar.tab_at(x, y)
        if key is None:
            return None
        spent = self.state.spent_by_tree().get(key, 0)
        return (f"atlas-league:{key}", (self.tree.tree_name(key, self.language),
                                        text("points_tip", self.language, spent=spent, size=self.tree.size(key)),
                                        None, TREE_ART.get(key)))

    def _goal_tip(self, x, y):
        key = self.goal_grid.goal_at(x, y)
        if key is None:
            return None
        title, summary, art = goal_tip(self.state, key, self.language)
        return f"atlas-goal:{key}", (title, summary, None, art)

    # Changes ----------------------------------------------------------------------------------------------------
    def _alive(self):
        return self.panel.atlas_tree_page is self and self.canvas.winfo_exists()

    def _changed(self, kind="node"):
        """In place after a change of the allocation or selection; the planner follows."""
        self._refresh()
        self.panel._fit_card_grids()
        self._save()
        self.state.notify("hud", kind)
        self.panel._schedule_fit()

    def _view_moved(self):
        """The player zoomed, moved or fitted the tree: "Fit" shows while it is not framed, the view is kept."""
        view = self.view
        # The view itself: its zoom and centre as they are when the next page is built.
        self.state.overview_view = (self.state.subtree, view) if view.user_view else None
        if view.user_view:
            self.fit_button.place(in_=self.canvas, relx=0, rely=1, x=self.px(8), y=-self.px(8), anchor="sw")
        else:
            self.fit_button.place_forget()

    def _view_changed(self, kind):
        if kind == "select":
            self.view.draw()
            self.state.notify("hud", kind)
            return
        self._changed(kind)

    def _save(self):
        if self.on_change:
            self.on_change(self.state)

    def _rerender(self, kind):
        self._save()
        self.state.notify("hud", kind)
        self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _external_change(self, kind):
        """The planner changed the state: the page shows it at once."""
        if not self._alive():
            return
        if kind == "device":
            return  # the tablets are on the Map Device page
        if kind in STRUCTURE:
            if self.rerender_job is None:
                self.rerender_job = self.canvas.after_idle(self._render_again)
            return
        self._refresh()
        self.panel._fit_card_grids()
        self.panel._schedule_fit()

    def _render_again(self):
        self.rerender_job = None
        if self._alive():
            self.panel.render(top_index=self.panel.text.index("@0,0"))

    def _choose_goal(self, key):
        self.state.choose_goal(key)
        self._rerender("goal")

    def _choose_subtree(self, key):
        if self.state.choose_subtree(key):
            self._rerender("subtree")

    def _goal_link(self, key):
        """A league goal that serves the same as the Atlas goal: its tree with that goal."""
        self._choose_goal(key)

    def _synergy_link(self, nodes):
        """Atlas nodes that work with the league goal: the Atlas tree with them ringed."""
        self.state.choose_subtree(MAIN_TREE, highlight=nodes)
        self._rerender("subtree")

    def _toggle_links(self):
        panel = self.panel
        panel.atlas_links_open = not getattr(panel, "atlas_links_open", False)
        panel.render(top_index=panel.text.index("@0,0"))

    def _choose_option(self, node, option):
        self.state.allocation.choose(node, option)
        self._changed("option")

    def _take_pick(self):
        item = next((item for item in self.picks if item.node == self.pick_node), None)
        if item is not None and self.state.take_advice([item]):
            self._changed("option")

    def _drop_node(self, node):
        self.state.allocation.deallocate(node)
        self.pick_node = None
        self._changed("node")

    def _page(self, step):
        nodes = [item.node for item in self.picks]
        if self.pick_node in nodes:
            self.pick_node = nodes[(nodes.index(self.pick_node) + step) % len(nodes)]
            self._fill_mastery(self.view.goal)
            self.view.draw()

    def _take(self, items):
        if self.state.take_advice(items):
            self._changed("option")

    def _show_node(self, ident):
        """A pick opens its node's options at the node, on the node's sub-tree."""
        state = self.state
        subtree = self.tree.tree_of(ident)
        if subtree != state.subtree:
            state.choose_subtree(subtree)
            state.selected = ident
            self._rerender("subtree")
            page = self.panel.atlas_tree_page
            if page is not None and page is not self:
                page.view.open_popup(ident)
            return
        self.view.open_popup(ident)
