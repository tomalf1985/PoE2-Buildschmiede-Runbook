"""The Atlas planner: its own window with every setting and detail of the Atlas skill tree (layout B, Fabi's choice of
20.12.2026 on the draft page Doku/Entwurf-Atlas-Planer-Layout).

On top the sub-trees as round tabs, below them the goals of the shown sub-tree and beside them the farming strategies
of the goal as cards (poe2_atlas_strategy_ui), with where the goal goes on in the Runbook and its suggestion's
actions. Below three columns in the order one sets a farm up:

  1 Verstehen   what the strategy farms, Atlas tree | league tree, the tree's verdict as one row of chips (verdict,
                fit, choices), the tree to zoom and pan with its points and tools, the Atlas master's grid as in the
                game with the chosen choices. Fabi, 21.12.2026: no points, stacks, all values, "Tree leeren", master
                points or status in this column; the tree takes the room.
  2 Besorgen    the strategy's Waystone and Tablets with Trade and the stash search; without a strategy the Map
                Device's suggestion for the goal (poe2_device_strip).
  3 Loslegen    the maps that suit the strategy and what to set before one opens the map, with "Übernehmen".

The pop-ups of the strategy and the Atlas masters are gone: all of it stands in the page. Looking at a strategy is
not taking it; "Übernehmen" fills the planner's pillars (AtlasTreeState.choose_strategy). The planner shares its
state with the Endgame reader's Atlas page: every change is stored with the own tree at once and the page follows it,
and the other way round.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from poe2_atlas_looks import LEVEL_COLORS, MECHANIC_COLORS, TREE_ART, GoalGrid, LeagueBar, LinkChips, PillButton, \
    PointsRow, SlimScroll
from poe2_atlas_strategy_ui import (Checklist, Chip, ChoiceCard, ColumnHead, MapList, MasterGrid, MasterHead,
                                   Segments, StatLine, StrategyBook, StrategyStrip, TabletBoard, TargetsLine,
                                   WaystoneCard, location_view, strip_card, tablet_view, targets_view,
                                   text as strategy_text, waystone_view)
from poe2_atlas_tree import GOAL_BY_KEY, MAIN_TREE, TREE_ORDER
from poe2_atlas_tree_ui import (MASTER_POINTS, TREE_TONE, goal_items, link_chips, mastery_picks, strategy_placed,
                                strategy_suggestions, text as page_text)
from poe2_atlas_tree_view import AtlasTreeView, CardTip, points_label
from poe2_build_import_interface_controls import DANGER, Notice, PlanLooks
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_device_strip import DeviceActions, DeviceStrip, device_view, trade_league, text as device_text
from poe2_farming_strategies import (game_language, location_maps, status as farming_status, tablet_costs,
                                     tablet_search, tablet_trade, text as data_text, waystone_search,
                                     waystone_trade)
from poe2_language import display_label
from poe2_tablets import price_label
from poe2_overlay_controls import BrandTitle, brand_sand, brand_title, title_close

# The three columns: their least widths and how they share what the window has beyond them (the draft at 1600 px:
# about 560, 500 and 480).
COLUMNS = ((420, 8), (340, 10), (300, 12))
GOALS_WIDTH = (460, 680)  # the goal icons beside the strategies, about 42 % of the bar
MASTER_ICON = 32  # the master's grid below the tree, small enough to leave the tree its room
MASTER_SMALL = 24  # its icons in a short window, without the master's picture
TREE_LEAST = 220  # the tree's least height; below it the first column scrolls (Fabi, 21.12.2026: the tree taller)

TEXT = {
    "title": ("Atlas-Planer", "Atlas-Planer", "Atlas planner"),
    "overview": ("Übersicht", "Übersicht", "Overview"),
    "zoom_hint": ("Mausrad zoomt · Ziehen verschiebt · Klick wählt", "Mausrad zoomt · Ziehen verschiebt · Klick wählt",
                  "Wheel zooms · drag pans · click picks"),
    "nodes": ("{count} Knoten", "{count} Nodes", "{count} nodes"),
    "needs": ("Voraussetzungen", "Voraussetzungen", "Requirements"),
    "taken": ("{count} Empfehlungen übernommen.", "{count} Empfehlungen übernommen.", "{count} picks applied."),
    "adopted": ("Der Vorschlag ist jetzt dein eigener Baum.", "Der Vorschlag ist jetzt dein eigener Tree.",
                "The suggestion is now your own tree."),
    "budget_set": ("Vorschläge für {points} neu geplant.", "Vorschläge für {points} neu geplant.",
                   "Suggestions planned again for {points}."),
    "fits": ("{score} · passt zu {goal}", "{score} · passt zu {goal}", "{score} · fits {goal}"),
    "picks": ("{ok}/{total} Wahlen ✓", "{ok}/{total} Choices ✓", "{ok}/{total} choices ✓"),
    "picks_open": ("{ok}/{total} Wahlen · {open} offen", "{ok}/{total} Choices · {open} offen",
                   "{ok}/{total} choices · {open} open"),
    "no_goal_nodes": ("kein Atlas-Ziel · nur Strategie-Knoten", "kein Atlas-Ziel · nur Strategie-Nodes",
                      "no Atlas goal · only the strategy's nodes"),
    "generic": ("generisch · Vorschlag: {goal}", "generisch · Vorschlag: {goal}", "generic · suggestion: {goal}"),
    "take_suggestion": ("Vorschlag übernehmen", "Vorschlag übernehmen", "Take suggestion"),
    "strategies_all": ("Farming-Strategien", "Farming-Strategien", "Farming strategies"),
    "no_plan": ("Wähle oben ein Ziel oder eine Strategie: dann steht hier, was du für die Karte besorgst.",
                "Wähle oben ein Ziel oder eine Strategie: dann steht hier, was du für die Map besorgst.",
                "Pick a goal or a strategy above: then this says what to get for the map."),
    "plain_note": ("Eine Farming-Strategie füllt Wegstein, Tafeln und Ort; oben eine Karte wählen.",
                   "Eine Farming-Strategie füllt Waystone, Tablets und Location; oben eine Karte wählen.",
                   "A farming strategy fills Waystone, Tablets and location; pick a card above."),
    "check_device": ("Tafeln in den Kartenapparat", "Tablets ins Map Device", "Tablets into the Map Device"),
    "master_any": ("Atlas-Meister: {count} Wahlen", "Atlas Master: {count} Choices", "Atlas master: {count} choices"),
}


def text(key, language, **values):
    if key not in TEXT:
        return page_text(key, language, **values)
    return display_label(TEXT[key], language).format(**values)


# League bar and goals about 1.4 times their old size, as the HUD boosts its icons (Fabi, 18.12.2026: "etwas größer
# ... ähnlich wie schon im HUD, nicht übertrieben groß"); the goals a little smaller beside the strategies (B).
PLANNER_ICONS = (40, 48, 56)


class AtlasPlannerWindow:
    def __init__(self, app, state, save=None, resolve=None):
        self.app = app
        self.state = state
        self.tree = state.tree
        self.save = save
        self.resolve = resolve  # names and actions of links into the Endgame tabs (EndgamePanel.atlas_link)
        self.language = app.language
        self.theme = schmiedeplan_theme(app.theme)
        self.palette = plan_palette(app.theme)
        self.window = tk.Toplevel(app.root)
        self.window.title(brand_title(text("title", self.language)))
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None))
        self.px = self.looks.px
        self.family = chrome_family(app)
        width = min(self.window.winfo_screenwidth() - 40, self.px(1600))
        height = min(self.window.winfo_screenheight() - 80, self.px(1000))
        x = (self.window.winfo_screenwidth() - width) // 2
        y = max(0, (self.window.winfo_screenheight() - height - 34) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.minsize(min(width, self.px(1100)), min(height, self.px(640)))
        self.window.configure(bg=self.palette.shell)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.summary = None
        self.links = None
        self._book = None  # the strategies and masters, read on first use
        # The strategy the page shows: the one taken, or one looked at; "Übernehmen" takes it.
        self.shown = state.strategy
        self.master_shown = None  # the master below the tree, chosen by its face; else the strategy's
        self.master_hovered = None
        self.ticked = set()  # steps in the game one ticked off in "Vor dem Öffnen", for this session
        self.goals_width = self.px(GOALS_WIDTH[0])
        self.build()
        self.refresh()
        state.watch("planner", self._external_change)
        self.window.lift()
        self.looks.dress(self.window, caption=self.palette.bar)

    # ------------------------------------------------------------------ helpers

    def font(self, size=10, weight="normal"):
        return (self.family, size, weight)

    def close(self):
        self.state.forget("planner")
        # The tree's pending redraws and the column's fit die with the window; each cancelled by the widget that
        # set it, which also forgets its callback.
        for widget, job in ((self.canvas, getattr(self.view, "settle_job", None)),
                            (self.canvas, getattr(self.view, "redraw_job", None)), (self.window, self.fit_job)):
            if job:
                try:
                    widget.after_cancel(job)
                except tk.TclError:
                    pass
        self.fit_job = None
        self.tip.hide()
        self.notice.hide()
        self.window.destroy()

    def notify(self, message):
        self.notice.show(message, seconds=4)

    def pill(self, parent, label, command, *, primary=False, ground=None):
        colors = self.palette
        ground = ground or parent["bg"]
        return PillButton(parent, label, command, ground=ground, fill=colors.field, line=colors.line, text=colors.text,
                          px=self.px, font=self.font, primary=primary)

    def panel(self, kind, parent, ground=None, **values):
        colors = self.palette
        return kind(parent, ground=ground or colors.shell, card=colors.card, text=colors.text, muted=colors.muted,
                    px=self.px, font=self.font, on_action=self.act, **values)

    def label(self, parent, value, *, fg=None, size=9, weight="normal", **pack):
        widget = tk.Label(parent, text=value, bg=parent["bg"], fg=fg or self.palette.text, font=self.font(size, weight),
                          anchor="w", justify="left", wraplength=self.px(300))
        widget.pack(fill="x", **pack)
        # Wraps at the width the column gives it, whatever the window's size.
        widget.bind("<Configure>", lambda event: widget.configure(wraplength=max(1, event.width - 2)))
        return widget

    @property
    def book(self):
        if self._book is None:
            self._book = StrategyBook(self.tree)
        return self._book

    def entry(self):
        """The strategy the page shows, or None."""
        return self.book.entry(self.shown) if self.shown else None

    # ------------------------------------------------------------------ layout

    def build(self):
        colors, px, language = self.palette, self.px, self.language
        content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        bar = tk.Frame(content, bg=colors.bar, padx=px(12), pady=px(6))
        bar.pack(fill="x")
        # The brand over the sub-trees: what the stream shows of the window names the tool (Fabi, 20.12.2026).
        head = tk.Frame(bar, bg=colors.bar)
        head.pack(fill="x", padx=(px(4), 0), pady=(px(4), px(6)))
        self.brand = BrandTitle(head, text("title", language), px=px, family=self.family,
                                heading_family=chrome_family(self.app, heading=True), text=colors.text,
                                sand=brand_sand(self.app.theme))
        self.brand.pack(side="left")
        # Windows: the brand line is the title bar, with its X (poe2_overlay_controls.title_close).
        self.close_mark = title_close(self.window, head, bar, self.brand, looks=self.looks)
        if self.close_mark is not None:
            self.close_mark.pack(side="right")
        self.league_bar = LeagueBar(bar, ground=colors.bar, surface=colors.card, line=colors.line, text=colors.text,
                                    muted=colors.muted, px=px, font=self.font, on_pick=self.choose_subtree,
                                    names=True, icon=PLANNER_ICONS[0])
        self.league_bar.pack(fill="x")
        # The goals on the left, the strategies of the goal and where it goes on beside them (B).
        top = self.top = tk.Frame(bar, bg=colors.bar)
        top.pack(fill="x", pady=(px(6), px(2)))
        top.columnconfigure(0, minsize=self.goals_width)
        top.columnconfigure(1, weight=1)
        top.bind("<Configure>", self.fit_goals)
        self.goal_grid = GoalGrid(top, ground=colors.bar, text=colors.text, muted=colors.muted, px=px,
                                  font=self.font, on_pick=self.choose_goal, size=PLANNER_ICONS[1], widest=110)
        self.goal_grid.grid(row=0, column=0, sticky="new")
        strip_box = tk.Frame(top, bg=colors.bar)
        strip_box.grid(row=0, column=1, sticky="new", padx=(px(16), 0), pady=(px(2), 0))
        self.strip = self.panel(StrategyStrip, strip_box, ground=colors.bar, height=70)
        self.strip.pack(fill="x")
        self.goal_row = tk.Frame(strip_box, bg=colors.bar)
        tk.Frame(content, bg=colors.line, height=1).pack(fill="x")

        body = self.body = tk.Frame(content, bg=colors.shell, padx=px(14), pady=px(10))
        body.pack(fill="both", expand=True)
        for column, (least, weight) in enumerate(COLUMNS):
            body.columnconfigure(column, minsize=px(least), weight=weight)
        body.rowconfigure(0, weight=1)
        columns = []
        for column in range(3):
            # The columns share the width by their weights alone, whatever their content asks for.
            frame = tk.Frame(body, bg=colors.shell, width=1, height=1)
            frame.pack_propagate(False)
            frame.grid(row=0, column=column, sticky="nsew",
                       padx=(0 if column == 0 else px(8), 0 if column == 2 else px(8)))
            columns.append(frame)
        self.build_understand(columns[0])
        self.build_obtain(columns[1])
        self.build_start(columns[2])
        self.tip = CardTip(self.window, px, self.family)

    def build_understand(self, one):
        colors, px, language = self.palette, self.px, self.language
        self.head_one = self.panel(ColumnHead, one)
        self.head_one.pack(fill="x")
        self.head_one.show({"number": 1, "title": strategy_text("understand", language),
                            "sub": strategy_text("understand_sub", language)})
        # The column scrolls only in a short window: fit_column gives the tree what the window has beyond the rest,
        # at least TREE_LEAST, and makes the master smaller first.
        self.one = SlimScroll(one, colors.shell, px)
        self.one.frame.pack(fill="both", expand=True, pady=(px(4), 0))
        self.one.canvas.bind("<Configure>", lambda _event: self.schedule_fit(), add="+")
        one = self.one.body
        self.targets = self.panel(TargetsLine, one)
        self.segments = self.panel(Segments, one)
        self.stats = self.panel(StatLine, one)
        self.stats.pack(fill="x", pady=(px(4), px(6)))
        self.master_compact = False
        self.master_full = None  # (width, height) of the big master as last seen, while it is small
        self.fit_job = None
        # The tree with its points and tools under it.
        self.tree_box = tk.Frame(one, bg=colors.shell)
        self.tree_box.pack(fill="x")
        self.tree_box.rowconfigure(0, weight=1)
        self.tree_box.columnconfigure(0, weight=1)
        self.view = AtlasTreeView(self.tree_box, self.state, mode="planner", px=px, language=language,
                                  tone=TREE_TONE, danger=DANGER, font=self.font, on_change=self.view_changed,
                                  hide_tips=lambda: self.tip.hide(), edge=colors.line)
        self.canvas = self.view.canvas
        self.canvas.configure(height=px(TREE_LEAST))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Motion>", self.hover, add="+")
        self.canvas.bind("<Leave>", lambda _event: self.tip.hide(), add="+")
        # The Atlas master below the tree: faces to switch, the grid as in the game, the chosen choices.
        self.master_box = tk.Frame(one, bg=colors.shell)
        self.master_box.pack(fill="x")
        self.master_head = self.panel(MasterHead, self.master_box)
        self.master_head.pack(fill="x", pady=(px(10), px(6)))
        holder = tk.Frame(self.master_box, bg=colors.shell)
        holder.pack(fill="x")
        self.master_grid = MasterGrid(holder, ground=colors.shell, px=px, font=self.font, on_hover=self.master_hover,
                                      on_toggle=self.toggle_master, icon=MASTER_ICON, gap=6, art=True)
        self.master_grid.pack(side="left", anchor="n")
        self.master_detail = ChoiceCard(holder, ground=colors.shell, card=colors.shell, text=colors.text,
                                        muted=colors.muted, px=px, font=self.font)
        self.master_detail.pack(side="left", fill="x", expand=True, anchor="n", padx=(px(4), 0))
        # The chosen names may wrap beside the grid: the tree gives way once the master has its height.
        self.master_box.bind("<Configure>", lambda _event: self.schedule_fit(), add="+")
        tools = self.tools = tk.Frame(self.tree_box, bg=colors.shell)
        tools.grid(row=1, column=0, sticky="ew", pady=(px(6), 0))
        # The buttons first: a narrow column cuts the hint, not them.
        pills = []
        for label, command in (("+", lambda: self.view.scale_by(1.5)), ("−", lambda: self.view.scale_by(1 / 1.5)),
                               (text("overview", language), lambda: self.view.overview())):
            pills.append(self.pill(tools, label, command))
            pills[-1].pack(side="right", padx=(px(4), 0))
        self.points = PointsRow(tools, ground=colors.shell, control=colors.field, line=colors.line, text=colors.text,
                                muted=colors.muted, px=px, font=self.font,
                                on_step=lambda step: self.set_budget(self.state.budget + step),
                                on_all=lambda: self.set_budget(self.tree.size(self.state.subtree)), label="",
                                all_label=text("every", language))
        hint_text = text("zoom_hint", language)
        self.hint = tk.Label(tools, text=hint_text, bg=colors.shell, fg=colors.muted, font=self.font(9), anchor="w")
        needed = tkfont.Font(root=self.window, font=self.hint.cget("font")).measure(hint_text) + px(8)

        def fit_hint(event):
            # The hint whole or not at all.
            room = event.width - sum(pill.winfo_reqwidth() + px(4) for pill in pills)
            wanted = hint_text if room >= needed else ""
            if self.hint.cget("text") != wanted:
                self.hint.configure(text=wanted)
        tools.bind("<Configure>", fit_hint, add="+")

    def build_obtain(self, two):
        colors, px, language = self.palette, self.px, self.language
        self.head_two = self.panel(ColumnHead, two)
        self.head_two.pack(fill="x")
        self.head_two.show({"number": 2, "title": strategy_text("obtain", language),
                            "sub": strategy_text("obtain_sub", language)})
        self.two = SlimScroll(two, colors.shell, px)
        self.two.frame.pack(fill="both", expand=True, pady=(px(8), 0))
        body = self.two.body
        self.waystone = self.panel(WaystoneCard, body)
        self.tablets = self.panel(TabletBoard, body)
        # Without a strategy: the Map Device's suggestion for the goal (design D's strip, stacked in the column).
        self.device_box = tk.Frame(body, bg=colors.shell)
        links = {"highlight": self.show_synergy}
        if self.resolve and (found := self.resolve("device", "")):
            links["device"] = found[2]
        self.device_actions = DeviceActions(self.state, self.window, app=self.app, changed=self.changed,
                                            redraw=self.fill_device, links=links)
        self.device_strip = DeviceStrip(self.device_box, ground=colors.shell, text=colors.text, muted=colors.muted,
                                        px=px, font=self.font, on_slot=self.device_actions.slot,
                                        on_city=self.device_actions.city, on_chip=self.device_actions.chip,
                                        size=PLANNER_ICONS[2])
        self.device_strip.pack(fill="x")
        self.two_hint = tk.Label(body, text=text("no_plan", language), bg=colors.shell, fg=colors.muted,
                                 font=self.font(10), anchor="w", justify="left", wraplength=px(320))
        self.two_hint.bind("<Configure>", lambda event: self.two_hint.configure(wraplength=max(1, event.width - 2)))

    def build_start(self, three):
        colors, px, language = self.palette, self.px, self.language
        self.head_three = self.panel(ColumnHead, three)
        self.head_three.pack(fill="x")
        self.head_three.show({"number": 3, "title": strategy_text("start", language),
                              "sub": strategy_text("start_sub", language)})
        self.three = SlimScroll(three, colors.shell, px)
        self.three.frame.pack(fill="both", expand=True, pady=(px(8), 0))
        self.maps = self.panel(MapList, self.three.body)
        self.checklist = self.panel(Checklist, self.three.body)
        self.checklist.pack(fill="x")

    def fit_goals(self, event):
        """The goal icons take about 42 % of the bar, within their limits; the strategies the rest."""
        px = self.px
        wanted = max(px(GOALS_WIDTH[0]), min(px(GOALS_WIDTH[1]), int(event.width * .42)))
        if wanted != self.goals_width:
            self.goals_width = wanted
            self.top.columnconfigure(0, minsize=wanted)

    # ------------------------------------------------------------------ filling

    def refresh(self):
        """Everything from the state: tabs, goals, strategies, the columns and the tree."""
        state, language = self.state, self.language
        self.summary = state.summary(language, hint_limit=99)
        goal = state.advice_goal(self.summary)
        self.view.goal = goal
        spent = state.spent_by_tree()
        sizes = {key: self.tree.size(key) for key in TREE_ORDER}
        names = {key: self.tree.tree_name(key, language) for key in TREE_ORDER}
        self.league_bar.show(TREE_ORDER, state.subtree, spent, sizes, names)
        self.fill_goals()
        self.fill_strip()
        self.fill_understand(goal)
        self.fill_points(names)
        self.view.draw()
        self.fill_master()
        self.fill_obtain()
        self.fill_start()
        for scroll in (self.two, self.three):
            scroll.bind_wheel(scroll.body)
        # The wheel scrolls the first column everywhere but over the tree, where it zooms.
        for child in self.one.body.winfo_children():
            if child is not self.tree_box:
                self.one.bind_wheel(child)
        self.one.bind_wheel(self.tools)
        self.schedule_fit()

    # The goals and the strategies on top --------------------------------------------------------------------------
    def strategy_tiles(self):
        """Strategies without an Atlas goal of the shown league as goal tiles of their own (Heart of the Well)."""
        language, tiles = self.language, []
        for entry in self.book.strategies:
            if entry.get("goal", {}).get("atlas_goal") or entry.get("league") != self.state.subtree:
                continue
            targets = entry["goal"].get("targets", ())
            art = targets[0].get("art") if targets else None
            tiles.append((f"strategy:{entry['id']}", self.target_name(entry), art or TREE_ART.get(entry["league"]),
                          MECHANIC_COLORS.get(entry["league"], MECHANIC_COLORS[MAIN_TREE])))
        return tiles

    def fill_goals(self):
        state, entry = self.state, self.entry()
        selected = state.goal
        if entry is not None and not entry.get("goal", {}).get("atlas_goal") and entry.get("league") == state.subtree:
            selected = f"strategy:{entry['id']}"
        self.goal_grid.show(goal_items(state, self.language) + self.strategy_tiles(), selected)

    def strip_entries(self):
        """The strategies the strip shows: those of the chosen goal, else those of the shown league, on the bare Atlas
        tree all of them; the shown one always."""
        state, book = self.state, self.book
        if state.goal:
            found = [entry for entry in book.strategies if entry.get("goal", {}).get("atlas_goal") == state.goal]
        elif state.subtree == MAIN_TREE:
            found = list(book.strategies)
        else:
            found = [entry for entry in book.strategies if entry.get("league") == state.subtree]
        shown = self.entry()
        if shown is not None and shown not in found:
            found.insert(0, shown)
        return found

    def fill_strip(self):
        """The strategy cards and, below them, where the goal goes on and its suggestion's actions."""
        state, language, colors, px, book = self.state, self.language, self.palette, self.px, self.book
        entries = self.strip_entries()
        goal = GOAL_BY_KEY.get(state.goal)
        shown = self.entry()
        if shown is not None and not shown.get("goal", {}).get("atlas_goal") and (goal is None or shown in entries):
            label = self.target_name(shown)
        elif goal is not None:
            label = display_label(goal.labels, language)
        else:
            label = text("strategies_all", language)
        count = len(entries)
        sub = strategy_text("one_strategy", language) if count == 1 else \
            strategy_text("many_strategies", language, count=count) if count else strategy_text("no_strategy", language)
        self.strip.show({"label": label, "sub": sub, "cards": [strip_card(book, entry, language) for entry in entries],
                         "selected": self.shown})
        # Where the goal goes on, and its suggestion's actions (the goal card of before).
        row = self.goal_row
        for child in row.winfo_children():
            child.destroy()
        self.links = None
        chips = link_chips(state, language, self.resolve, on_goal=self.choose_goal, on_synergy=self.show_synergy)
        if not chips and goal is None:
            row.pack_forget()
            return
        row.pack(fill="x", pady=(px(8), 0))
        actions = tk.Frame(row, bg=colors.bar)
        actions.pack(side="right", anchor="n", padx=(px(10), 0))
        if goal is not None:
            if state.is_own():
                # Taken over: the goal stays, the suggestion is the own tree (Fabi, 18.12.2026).
                tk.Label(actions, text="✓ " + text("adopted", language), bg=colors.bar, fg=colors.muted,
                         font=self.font(9)).pack(side="left")
            else:
                # Sand only for the page's one main button: "Übernehmen" of a shown strategy comes first.
                self.pill(actions, text("adopt", language), self.adopt, primary=shown is None).pack(side="left")
            self.pill(actions, text("reset", language), self.reset_suggestion).pack(side="left", padx=(px(6), 0))
        if chips:
            self.links = LinkChips(row, ground=colors.bar, text=colors.text, px=px, font=self.font)
            self.links.pack(side="left", fill="x", expand=True)
            self.links.show(chips)

    def target_name(self, entry):
        """A strategy without an Atlas goal is named by its first target, as the game names it."""
        targets = entry.get("goal", {}).get("targets", ())
        if not targets:
            return self.book.title(entry, self.language)
        return data_text(targets[0], game_language(self.language))

    # 1 Verstehen ----------------------------------------------------------------------------------------------------
    def fill_understand(self, goal):
        state, language, px = self.state, self.language, self.px
        entry = self.entry()
        if entry is not None:
            self.targets.show(targets_view(self.book, entry, language))
            if not self.targets.winfo_manager():
                self.targets.pack(fill="x", pady=(px(8), px(4)), before=self.stats)
            league = entry.get("league")
            items = []
            if league in self.tree.trees:
                name = self.tree.tree_name(league, language)
                items.append((league, strategy_text("league_tree", language, tree=name), TREE_ART.get(league),
                              farming_status(entry, "league_tree")))
            items.append((MAIN_TREE, strategy_text("atlas_tree", language), TREE_ART[MAIN_TREE],
                          farming_status(entry, "atlas_tree")))
            self.segments.show({"items": items, "selected": state.subtree})
            if not self.segments.winfo_manager():
                self.segments.pack(fill="x", pady=(px(4), 0), before=self.stats)
        else:
            self.targets.pack_forget()
            self.segments.pack_forget()
        self.stats.show({"chips": self.stat_chips(goal), "points": 9})

    def stat_chips(self, goal):
        """What the shown tree does, in one row of chips (B): its verdict and fit and the choices; a strategy's generic
        suggestion as a chip one can take. The points stand under the tree; what it stacks and all its values are
        gone (Fabi, 21.12.2026)."""
        state, language, summary = self.state, self.language, self.summary
        subtree = state.subtree
        spent = state.allocation.spent(subtree)
        chips = []
        entry = self.entry()
        suggestion = strategy_suggestions(entry).get(subtree) if entry is not None else None
        if suggestion and state.goal != suggestion:
            name = display_label(GOAL_BY_KEY[suggestion].labels, language)
            chips.append(Chip(text("generic", language, goal=name), art=GOAL_BY_KEY[suggestion].icon, circle=True,
                              key="suggest"))
            chips.append(Chip(text("take_suggestion", language), bold=True, key="suggest"))
        if not state.goal and subtree in state.strategy_set:
            chips.append(Chip(text("no_goal_nodes", language), muted=True))
        elif spent or goal is not None:
            if summary.level is not None:
                chips.append(Chip(summary.title, color=LEVEL_COLORS[summary.level], bold=True))
            if summary.score is not None and summary.goal in GOAL_BY_KEY:
                chips.append(Chip(text("fits", language, score=summary.score,
                                       goal=display_label(GOAL_BY_KEY[summary.goal].labels, language))))
            items = mastery_picks(state, goal)
            if items:
                done = sum(1 for item in items if item.status == "ok")
                waiting = sum(1 for item in items if item.status in ("open", "change"))
                chips.append(Chip(text("picks_open" if waiting else "picks", language, ok=done, total=len(items),
                                       open=waiting), key="picks"))
        return chips

    def fill_points(self, names):
        """The points under the tree while a goal plans its suggestion; else the zoom hint."""
        state, px = self.state, self.px
        if state.goal:
            self.hint.pack_forget()
            self.points.show(state.budget, self.tree.size(state.subtree),
                             label=text("budget", self.language, tree=names[state.subtree]))
            if not self.points.winfo_manager():
                self.points.pack(side="left", fill="x", expand=True, padx=(0, px(8)))
        else:
            self.points.pack_forget()
            if not self.hint.winfo_manager():
                self.hint.pack(side="left", fill="x", expand=True)

    def schedule_fit(self):
        """fit_master once the column has its new content."""
        if self.fit_job is None:
            self.fit_job = self.window.after_idle(self._fit_now)

    def _fit_now(self):
        self.fit_job = None
        if self.window.winfo_exists():
            self.fit_column()

    def fit_column(self):
        """The tree as tall as the first column allows beside the rest, at least TREE_LEAST; the master's picture and
        big icons while they fit with that, else the grid alone with small icons; below that the column scrolls.

        A hovered choice's card is taller than the list of the chosen ones: while a choice is hovered the column
        stays as it is and scrolls if need be. The big master's height is kept while it is small, so the choice
        between big and small rests on what was measured, not on a guess (Fabi, 21.12.2026: hovering Doryani's
        choices made the column jump; the grid moved from under the pointer and back, and the switch between big
        and small never settled)."""
        px = self.px
        visible = self.one.canvas.winfo_height()
        if visible <= 1 or self.master_hovered is not None:
            return
        self.one.body.update_idletasks()
        head = self.master_head.winfo_reqheight() + px(16)
        sizes = {False: px(4 * MASTER_ICON + 3 * 6 + 12) + head, True: px(4 * MASTER_SMALL + 3 * 4 + 12) + head}
        rest = self.one.body.winfo_reqheight() - self.tree_box.winfo_reqheight() - self.master_box.winfo_reqheight()
        # Around the tree's canvas: its tools, their gap and the canvas' own border.
        tools = self.tree_box.winfo_reqheight() - int(float(self.canvas.cget("height")))
        # The full master as it stands (the chosen names may wrap beside the grid), else as it stood last at this
        # width, else as it would.
        width = self.master_box.winfo_width()
        if not self.master_compact:
            self.master_full = (width, self.master_box.winfo_reqheight())
        known = self.master_full[1] if self.master_full and self.master_full[0] == width else 0
        full = max(sizes[False], known)
        compact = rest + full + tools + px(TREE_LEAST) > visible
        if compact != self.master_compact:
            self.master_compact = compact
            grid = self.master_grid
            grid.icon, grid.gap, grid.art = (MASTER_SMALL, 4, False) if compact else (MASTER_ICON, 6, True)
            grid.configure(height=px(4 * grid.icon + 3 * grid.gap + 12))
            self.fill_master()
        master = max(sizes[compact], self.master_box.winfo_reqheight())
        tree = max(px(TREE_LEAST), visible - rest - master - tools)
        if int(float(self.canvas.cget("height"))) != tree:
            self.canvas.configure(height=tree)

    def master_ids(self):
        entry = self.entry()
        if self.master_shown:
            return self.master_shown
        if entry is not None:
            return entry["pillars"]["master"]["master"]
        return self.state.master or self.book.master_ids()[0]

    def fill_master(self):
        """The Atlas master below the tree: the strategy's, or the one chosen by its face."""
        book, language, state = self.book, self.language, self.state
        master = self.master_ids()
        chosen = state.master_choices(master)
        statuses = {key: book.status_label(key, language) for key in book.data["status"]}
        # Without the master's points and the pillar's status (Fabi, 21.12.2026).
        self.master_head.show({"masters": [(ident, book.master_name(ident, language), ident == master)
                                           for ident in book.master_ids()],
                               "points": "", "status": None, "statuses": statuses})
        self.master_grid.show(master, book.rows(master), chosen, book.color(master))
        self.master_grid.configure(width=self.master_grid.wanted_width())
        self.show_master_detail()

    def show_master_detail(self):
        book, language = self.book, self.language
        master = self.master_ids()
        chosen = self.state.master_choices(master)
        color = book.color(master)
        ident = self.master_hovered
        if ident is None or ident not in book.options:
            self.master_detail.show({"list": [(option, book.option_name(option, language), (), color)
                                              for option in chosen],
                                     "empty": strategy_text("none_chosen", language)})
            return
        row, column = book.position(ident)
        # The strategies that take the choice, with the status of their master's choices.
        chips = []
        for entry in book.strategies_with(ident):
            if entry["pillars"]["master"]["master"] == master:
                key = farming_status(entry, "master", "options")
                chips.append((book.status_label(key, language), key))
                chips.append((strategy_text("in", language, name=book.title(entry, language)), None))
        flavour = book.option(ident).get("flavour", {}).get(game_language(language), "")
        self.master_detail.show({"one": (ident, book.option_name(ident, language),
                                         strategy_text("place", language, row=row, column=column),
                                         book.option_lines(ident, language), flavour, chips, ident in chosen,
                                         color)})

    # 2 Besorgen -----------------------------------------------------------------------------------------------------
    def fill_obtain(self):
        entry, px = self.entry(), self.px
        for part in (self.waystone, self.tablets, self.device_box, self.two_hint):
            part.pack_forget()
        if entry is not None:
            self.waystone.show(waystone_view(self.book, entry, self.language))
            self.waystone.pack(fill="x")
            self.tablets.show(tablet_view(self.book, entry, self.language))
            self.tablets.pack(fill="x", pady=(px(10), 0))
            return
        if self.fill_device():
            self.device_box.pack(fill="x")
        else:
            self.two_hint.pack(fill="x")

    def fill_device(self):
        """The Map Device's suggestion for the goal while no strategy is shown; False while there is no plan."""
        extra = (("device", device_text("device", self.language), MECHANIC_COLORS[MAIN_TREE]),) \
            if "device" in self.device_actions.links else ()
        view = device_view(self.state, self.language, extra=extra, copied=self.device_actions.copied)
        if view is None:
            return False
        self.device_strip.show(view)
        return True

    # 3 Loslegen -----------------------------------------------------------------------------------------------------
    def fill_start(self):
        entry, px = self.entry(), self.px
        if entry is not None:
            self.maps.show(location_view(self.book, entry, self.language, clickable=self.resolve is not None))
            if not self.maps.winfo_manager():
                self.maps.pack(fill="x", before=self.checklist)
            self.checklist.pack_configure(pady=(px(10), 0))
            self.checklist.show(self.strategy_checklist(entry))
        else:
            self.maps.pack_forget()
            self.checklist.pack_configure(pady=(0, 0))
            self.checklist.show(self.plain_checklist())

    def tree_row(self, entry, pillar, key):
        """A tree's step of the checklist: (label, done, detail)."""
        state, language, tree = self.state, self.language, self.tree
        part = entry["pillars"][pillar]
        name = strategy_text("atlas_tree", language) if key == MAIN_TREE else \
            strategy_text("league_tree", language, tree=tree.tree_name(key, language))
        spent, size = state.allocation_of(key).spent(key), tree.size(key)
        detail = f"{spent}/{size}"
        placed = strategy_placed(entry, tree).get(key)
        if placed is not None:
            nodes = set(placed[0]) | set(placed[1])
            return (strategy_text("check_nodes", language, tree=name, count=len(nodes)), nodes <= state.mine.nodes,
                    detail)
        goal = state.strategy_goals.get(key) if state.strategy == entry["id"] else None
        if pillar == "league_tree" and part.get("all"):
            return strategy_text("check_all", language, tree=name), state.strategy == entry["id"] and spent >= size, \
                detail
        if goal:
            return (strategy_text("check_goal", language, tree=name,
                                  goal=display_label(GOAL_BY_KEY[goal].labels, language)), True, detail)
        suggestion = strategy_suggestions(entry).get(key)
        if suggestion:
            return (strategy_text("check_suggestion", language, tree=name,
                                  goal=display_label(GOAL_BY_KEY[suggestion].labels, language)), spent > 0, detail)
        return strategy_text("check_own", language, tree=name), spent > 0, detail

    def strategy_checklist(self, entry):
        """Before one opens the map: the trees and the master as the planner has them, the rest to tick in game."""
        state, language, book = self.state, self.language, self.book
        rows = []
        league = entry["pillars"]["league_tree"].get("tree")
        rows.append(("atlas", *self.tree_row(entry, "atlas_tree", MAIN_TREE), False))
        if league in self.tree.trees:
            rows.append(("league", *self.tree_row(entry, "league_tree", league), False))
        master = entry["pillars"]["master"]
        wanted = list(master.get("options", ()))
        have = [option for option in wanted if option in state.master_choices(master["master"])]
        rows.append(("master", strategy_text("check_master", language, master=master["master"], count=len(wanted)),
                     len(have) == len(wanted), f"{len(have)}/{len(wanted)}", False))
        part = entry["pillars"]["tablets"]
        slots = part.get("slots", ())
        count = sum(slot.get("count", 1) for slot in slots)
        if len(slots) == 1:
            tablets = f"{count}× {tablet_view(book, entry, language)['groups'][0]['name'].split('× ')[-1]}"
        else:
            tablets = strategy_text("tablet_count", language, count=count)
        costs = tablet_costs(part, book.tablets)
        known = [value * slot_count for _base, slot_count, value in costs if value is not None]
        uniques = sum(1 for _base, _count, value in costs if value is None)
        detail = f"≈ {price_label(sum(known), book.tablets)}" if known else ""
        if uniques:
            detail = " + ".join(filter(None, [detail, strategy_text("unique_count", language)]))
        rows.append(("tablets", strategy_text("check_tablets", language, tablets=tablets), "tablets" in self.ticked,
                     detail, True))
        way = entry["pillars"]["waystone"]
        label = strategy_text("check_waystone", language, tier=way["tier"])
        if way.get("irradiated") in ("preferred", "required"):
            label += ", " + strategy_text("irradiated_chip", language)
        rows.append(("waystone", label, "waystone" in self.ticked, "", True))
        maps, _source = location_maps(entry, limit=1)
        first = self.maps.view["rows"][0]["name"] + " …" if self.maps.view and self.maps.view["rows"] and maps \
            else ""
        kind = entry["pillars"]["location"].get("kind")
        rows.append(("map", strategy_text("check_city" if kind == "city" else "check_map", language),
                     "map" in self.ticked, first, True))
        applied = state.strategy == entry["id"]
        actions = [(strategy_text("applied", language), "", False) if applied else
                   (strategy_text("apply", language), "apply", True),
                   (strategy_text("all_trade", language), "trade:all", False)]
        return {"title": strategy_text("before", language), "rows": rows, "buttons": actions}

    def plain_checklist(self):
        """Without a strategy: the trees and the master as they are, the Map Device and the map to tick."""
        state, language, tree = self.state, self.language, self.tree
        rows = []
        for key in dict.fromkeys((MAIN_TREE, state.subtree)):
            name = strategy_text("atlas_tree", language) if key == MAIN_TREE else \
                strategy_text("league_tree", language, tree=tree.tree_name(key, language))
            spent = state.allocation_of(key).spent(key)
            goal = GOAL_BY_KEY.get(state.goals.get(key, ""))
            label = strategy_text("check_goal", language, tree=name, goal=display_label(goal.labels, language)) \
                if goal else strategy_text("check_own", language, tree=name)
            rows.append((f"tree:{key}", label, spent > 0, f"{spent}/{tree.size(key)}", False))
        master = state.master
        chosen = state.master_choices(master) if master else []
        label = strategy_text("check_master", language, master=master, count=MASTER_POINTS) if master else \
            text("master_any", language, count=MASTER_POINTS)
        rows.append(("master", label, len(chosen) == MASTER_POINTS, f"{len(chosen)}/{MASTER_POINTS}", False))
        rows.append(("tablets", text("check_device", language), "tablets" in self.ticked, "", True))
        rows.append(("map", strategy_text("check_map", language), "map" in self.ticked, "", True))
        return {"title": strategy_text("before", language), "rows": rows, "note": text("plain_note", language)}

    # ------------------------------------------------------------------ actions of the panels

    def act(self, key):
        """A click on a chip or button of the panels (poe2_atlas_strategy_ui.Panel)."""
        kind, _, rest = key.partition(":")
        if kind == "card":
            self.show_strategy(rest)
        elif kind == "seg":
            self.choose_subtree(rest)
        elif key == "suggest":
            entry = self.entry()
            suggestion = strategy_suggestions(entry).get(self.state.subtree) if entry is not None else None
            if suggestion:
                self.choose_goal(suggestion)
        elif key == "picks":
            self.show_pick()
        elif kind == "master":
            self.master_shown, self.master_hovered = rest, None
            self.fill_master()
        elif key == "waystone:trade":
            self.open_trade(waystone_trade(self.entry()["pillars"]["waystone"]))
        elif key == "waystone:copy":
            self.copy(waystone_search(self.entry()["pillars"]["waystone"], self.language, self.book.rules))
        elif kind == "tablet":
            action, _, index = rest.partition(":")
            part = self.entry()["pillars"]["tablets"]
            if action == "trade":
                self.open_trade(tablet_trade(part, int(index), self.book.tablets))
            else:
                self.copy(tablet_search(part, int(index), self.language, self.book.tablets))
        elif kind == "map" and self.resolve is not None:
            found = self.resolve("map", rest)
            if found:
                found[2]()
        elif key == "maps:tips":
            rows = (self.maps.view or {}).get("rows", ())
            if rows:
                self.act(f"map:{rows[0]['key']}")
        elif kind == "tick":
            self.ticked ^= {rest}
            self.fill_start()
        elif key == "apply":
            entry = self.entry()
            if entry is not None:
                self.apply_strategy(entry)
        elif key == "trade:all":
            self.trade_all()

    def show_strategy(self, ident):
        """A strategy in the page, without taking it; its master below the tree."""
        if self.book.entry(ident) is None:
            return
        self.shown, self.master_shown, self.master_hovered = ident, None, None
        self.refresh()

    def open_strategies(self, ident=None, pillar=None):
        """The way in from the HUD's Farm (poe2_farm_page.choose_strategy): a strategy in the page, without taking
        it, at its pillar: the tree of a tree pillar, the column of the Waystone, the Tablets or the maps. Without a
        strategy the one shown, else the first."""
        strategies = self.book.strategies
        entry = self.book.entry(ident or self.shown or (strategies[0]["id"] if strategies else ""))
        if entry is None:
            return
        self.shown, self.master_shown, self.master_hovered = entry["id"], None, None
        tree = {"atlas_tree": MAIN_TREE, "league_tree": entry["pillars"]["league_tree"].get("tree")}.get(
            pillar or "league_tree")
        if tree in TREE_ORDER and self.state.choose_subtree(tree):
            self.view.popup = None
            self.view.zoom, self.view.center = 1.0, None
            self.changed("subtree")
        else:
            self.refresh()
        scroll, part = {"waystone": (self.two, self.waystone), "tablets": (self.two, self.tablets),
                        "location": (self.three, self.maps)}.get(pillar, (None, None))
        if scroll is not None:
            self.window.update_idletasks()
            scroll.canvas.yview_moveto(part.winfo_y() / max(1, scroll.body.winfo_height()))

    def apply_strategy(self, entry):
        """A strategy fills every pillar of the planner (AtlasTreeState.choose_strategy); the page shows its league
        tree."""
        state = self.state
        state.choose_strategy(entry)
        self.shown, self.master_shown, self.master_hovered = entry["id"], None, None
        league = entry["pillars"]["league_tree"].get("tree")
        if league in self.tree.trees:
            state.choose_subtree(league)
        self.view.popup = None
        self.view.zoom, self.view.center = 1.0, None
        self.changed("strategy")
        self.notify(strategy_text("applied_note", self.language, name=self.book.title(entry, self.language)))

    def open_url(self, url):
        import webbrowser
        webbrowser.open(url)

    def open_trade(self, payload):
        if payload is None:
            return
        from poe2_item_actions import market_trade_url
        from poe2_trade_site import trade_site_url
        self.open_url(trade_site_url(market_trade_url(trade_league(self.app), payload), self.app))

    def trade_all(self):
        """The Waystone's and every tablet's trade search, each in a tab of its own."""
        entry = self.entry()
        if entry is None:
            return
        self.open_trade(waystone_trade(entry["pillars"]["waystone"]))
        part = entry["pillars"]["tablets"]
        for index in range(len(part.get("slots", ()))):
            self.open_trade(tablet_trade(part, index, self.book.tablets))

    def copy(self, query):
        if not query:
            return
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(query)
        except tk.TclError:
            return
        self.notify(strategy_text("copied", self.language))

    # ------------------------------------------------------------------ changes

    def changed(self, kind):
        """After every change: store it, tell the reader, show it."""
        if self.save:
            self.save(self.state)
        self.tip.hide()
        self.state.notify("planner", kind)
        if kind == "master":
            self.fill_master()
            self.fill_start()
            return
        if kind == "device":
            if self.entry() is None:
                self.fill_device()
            return
        self.refresh()

    def view_changed(self, kind):
        if kind == "select":
            self.tip.hide()
            self.state.notify("planner", kind)
            self.view.draw()
            return
        self.changed(kind)

    def _external_change(self, kind):
        """The reader changed the state: the planner shows it at once."""
        if not self.window.winfo_exists():
            self.state.forget("planner")
            return
        if kind == "device":
            if self.entry() is None:
                self.fill_device()
            return
        if kind == "strategy":
            self.shown = self.state.strategy or self.shown
        if kind in ("goal", "subtree", "budget", "adopt", "reset", "clear", "strategy"):
            self.view.popup = None
            if kind not in ("budget", "clear"):
                self.view.zoom, self.view.center = 1.0, None
        self.refresh()

    def set_budget(self, value):
        if self.state.set_budget(value):
            self.view.popup = None
            self.changed("budget")
            self.notify(text("budget_set", self.language, points=points_label(self.state.budget, self.language)))

    def choose_goal(self, key):
        """A goal tile: the goal with its suggestion and the strategy that serves it (taken, else the first); a
        strategy's own tile (no Atlas goal) shows the own tree with that strategy."""
        state = self.state
        if key.startswith("strategy:"):
            state.choose_goal("")
            self.shown, self.master_shown, self.master_hovered = key.partition(":")[2], None, None
        else:
            state.choose_goal(key)
            fitting = [entry["id"] for entry in self.book.strategies
                       if key and entry.get("goal", {}).get("atlas_goal") == key]
            self.shown = state.strategy if state.strategy in fitting else (fitting[0] if fitting else "")
            self.master_shown = self.master_hovered = None
        self.view.popup = None
        self.view.zoom, self.view.center = 1.0, None
        self.changed("goal")

    def choose_subtree(self, key):
        if self.state.choose_subtree(key):
            self.view.popup = None
            self.view.zoom, self.view.center = 1.0, None
            self.changed("subtree")

    def show_synergy(self, nodes):
        """Atlas nodes that work with the league goal: the Atlas tree with them ringed."""
        if self.state.choose_subtree("atlas", highlight=nodes):
            self.view.popup = None
            self.view.zoom, self.view.center = 1.0, None
            self.changed("subtree")

    def adopt(self):
        self.state.adopt()
        self.changed("adopt")
        self.notify(text("adopted", self.language))

    def reset_suggestion(self):
        self.state.reset_suggestion()
        self.view.popup = None
        self.changed("reset")

    def clear(self):
        self.state.allocation.clear(self.state.subtree)
        self.view.popup = None
        self.changed("clear")

    def toggle_master(self, option):
        master = self.master_ids()
        self.master_hovered = option
        if not self.state.toggle_master_choice(master, option):
            self.notify(strategy_text("full", self.language, total=MASTER_POINTS))
            return
        self.changed("master")

    def master_hover(self, option):
        self.master_hovered = option
        self.show_master_detail()

    def show_pick(self):
        """The next choice to set (else the most important one) opened at its node."""
        picks = mastery_picks(self.state, self.view.goal)
        if picks:
            pending = next((item for item in picks if item.status in ("open", "change")), picks[0])
            self.show_node(pending.node)

    def show_node(self, ident):
        """A node: its sub-tree, centred, with its options open when it has any."""
        state, view = self.state, self.view
        subtree = self.tree.tree_of(ident)
        if subtree != state.subtree:
            state.choose_subtree(subtree)
            view.zoom, view.center = 1.0, None
            self.changed("subtree")
        node = self.tree.nodes[ident]
        if view.zoom < 1.6:
            view.zoom = 1.6
        view.center = node["x"], node["y"]
        view.open_popup(ident)
        state.notify("planner", "select")

    def hover(self, event):
        view = self.view
        x, y = event.x, event.y
        if view.gesture is not None or view.in_popup(x, y):
            self.tip.hide()
            return
        ident = view.nearest(x, y)
        if not ident:
            self.tip.hide()
            return
        self.tip.show(ident, view.card(ident), event.x_root, event.y_root)
