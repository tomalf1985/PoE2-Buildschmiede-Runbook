"""The Atlas planner: its own window with every setting and detail of the Atlas skill tree (design C).

Built in the Schmiedeplan look of the crafting workbench and the Build Import Interface: the sub-trees as round tabs
on top; on the left the goals of the shown sub-tree, where the goal goes on in the Runbook, the points one has and the
points of every sub-tree; the tree to zoom and pan in the middle; on the right the rings of points, fit and picks, the
next pick as the game's mastery window, what the tree stacks and the node card. It shares its state with the Endgame
reader's Atlas page: every change is stored with the own tree at once and the page follows it, and the other way
round.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from poe2_atlas_looks import (LEVEL_COLORS, STATUS_COLORS, TREE_COLORS, GoalGrid, LeagueBar, LinkChips, MasteryCard,
                              PillButton, PointsRow, RingStats, SlimScroll, StackBars, TreeList)
from poe2_atlas_tree import GOAL_BY_KEY, TREE_ORDER, advise, summed_lines
from poe2_atlas_tree_ui import (TREE_TONE, goal_items, link_chips, mastery_content, mastery_picks,
                                text as page_text)
from poe2_atlas_tree_view import AtlasTreeView, CardTip, points_label
from poe2_build_import_interface_controls import DANGER, Notice, PlanLooks, RoundCard
from poe2_build_import_interface_workspace import chrome_family, plan_palette, schmiedeplan_theme
from poe2_device_strip import DeviceActions, DeviceStrip, device_view, text as device_text
from poe2_language import display_label
from poe2_overlay_version import APP_NAME

# The side columns grow with the window between these widths; the tree takes the rest.
RAIL_WIDTH = (260, 380)
COLUMN_WIDTH = (320, 540)
# Lines of "What the tree stacks" before "All values".
STACK_LINES = 4

TEXT = {
    "title": ("Atlas-Planer", "Atlas-Planer", "Atlas planner"),
    "overview": ("Übersicht", "Übersicht", "Overview"),
    "click": ("Klicke einen Knoten an, um ihn hier zu sehen.", "Klicke einen Node an, um ihn hier zu sehen.",
              "Click a node to see it here."),
    "zoom_hint": ("Mausrad zoomt · Ziehen verschiebt · Klick wählt", "Mausrad zoomt · Ziehen verschiebt · Klick wählt",
                  "Wheel zooms · drag pans · click picks"),
    "node": ("Knoten", "Node", "Node"),
    "pick": ("Wählen", "Wählen", "Allocate"),
    "options": ("Optionen am Knoten zeigen", "Optionen am Node zeigen", "Show options at the node"),
    "values": ("Alle Werte ({count})", "Alle Werte ({count})", "All values ({count})"),
    "nodes": ("{count} Knoten", "{count} Nodes", "{count} nodes"),
    "needs": ("Voraussetzungen", "Voraussetzungen", "Requirements"),
    "taken": ("{count} Empfehlungen übernommen.", "{count} Empfehlungen übernommen.", "{count} picks applied."),
    "adopted": ("Der Vorschlag ist jetzt dein eigener Baum.", "Der Vorschlag ist jetzt dein eigener Tree.",
                "The suggestion is now your own tree."),
    "budget_set": ("Vorschläge für {points} neu geplant.", "Vorschläge für {points} neu geplant.",
                   "Suggestions planned again for {points}."),
    "per_tree": ("Punkte je Baum", "Points pro Tree", "Points per tree"),
    "of": ("von {count}", "von {count}", "of {count}"),
    "fits": ("Passt zu {goal}", "Passt zu {goal}", "Fits {goal}"),
    "no_goal": ("Kein klares Ziel", "Kein klares Ziel", "No clear goal"),
    "picks": ("Wahlen", "Choices", "Picks"),
    "picks_state": ("{change} ändern · {open} offen", "{change} ändern · {open} offen",
                    "{change} to change · {open} open"),
    "picks_done": ("alle passen", "alle passen", "all fit"),
    "stack": ("Was der Baum stapelt", "Was der Tree stapelt", "What the tree stacks"),
    "stack_none": ("Noch keine Werte, die mehrere Knoten zusammen geben.",
                   "Noch keine Werte, die mehrere Nodes zusammen geben.",
                   "No values that several nodes add up to yet."),
}


def text(key, language, **values):
    if key not in TEXT:
        return page_text(key, language, **values)
    return display_label(TEXT[key], language).format(**values)


# League bar, goals and Map Device slots about 1.4 times their old size, as the HUD boosts its icons (Fabi,
# 18.12.2026: "etwas größer ... ähnlich wie schon im HUD, nicht übertrieben groß").
PLANNER_ICONS = (40, 56, 56)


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
        self.window.title(f"{text('title', self.language)} · {APP_NAME}")
        scale = max(1.0, self.window.winfo_fpixels("1i") / 96)
        self.looks = PlanLooks.of(self.window, self.palette, chrome_family(app), scale,
                                  heading_family=chrome_family(app, heading=True), native=getattr(app, "native", None))
        self.px = self.looks.px
        self.family = chrome_family(app)
        width = min(self.window.winfo_screenwidth() - 40, self.px(1360))
        height = min(self.window.winfo_screenheight() - 80, self.px(900))
        x = (self.window.winfo_screenwidth() - width) // 2
        y = max(0, (self.window.winfo_screenheight() - height - 34) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.minsize(min(width, self.px(1000)), min(height, self.px(600)))
        self.window.configure(bg=self.palette.shell)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.summary = None
        self.picks, self.pick_node = [], None
        self.links = None
        self.shown_cards = set()
        self.widths = (self.px(RAIL_WIDTH[0]), self.px(COLUMN_WIDTH[0]))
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
        self.tip.hide()
        self.notice.hide()
        self.window.destroy()

    def notify(self, message):
        self.notice.show(message, seconds=4)

    def label(self, parent, value, *, fg=None, size=10, weight="normal", wrap=None, **pack):
        colors = self.palette
        widget = tk.Label(parent, text=value, bg=parent["bg"], fg=fg or colors.text, font=self.font(size, weight),
                          anchor="w", justify="left", wraplength=self.px(wrap or COLUMN_WIDTH[0] - 60))
        widget.pack(fill="x", **pack)
        # Wraps at the width the column gives it, whatever the window's size.
        widget.bind("<Configure>", lambda event: widget.configure(wraplength=max(1, event.width - 2)))
        return widget

    def heading(self, parent, value, **pack):
        widget = tk.Label(parent, text=value, bg=parent["bg"], fg=TREE_COLORS["atlas"], font=self.font(11, "bold"),
                          anchor="w")
        widget.pack(fill="x", **pack)
        return widget

    def pill(self, parent, label, command, *, primary=False, ground=None):
        colors = self.palette
        ground = ground or parent["bg"]
        return PillButton(parent, label, command, ground=ground, fill=colors.field, line=colors.line, text=colors.text,
                          px=self.px, font=self.font, primary=primary)

    def card(self, parent, ground, **pack):
        card = RoundCard(parent, self.looks, fill=self.palette.card, ground=ground)
        card.pack(fill="x", **pack)
        return card

    # ------------------------------------------------------------------ layout

    def build(self):
        colors, px, language = self.palette, self.px, self.language
        content = tk.Frame(self.window, bg=colors.shell)
        content.pack(fill="both", expand=True)
        self.notice = Notice(content, self.looks)
        # On top the sub-trees and, in one row below them, the goals of the shown one.
        bar = tk.Frame(content, bg=colors.bar, padx=px(12), pady=px(6))
        bar.pack(fill="x")
        self.league_bar = LeagueBar(bar, ground=colors.bar, surface=colors.card, line=colors.line, text=colors.text,
                                    muted=colors.muted, px=px, font=self.font, on_pick=self.choose_subtree,
                                    names=True, icon=PLANNER_ICONS[0])
        self.league_bar.pack(fill="x")
        self.goal_grid = GoalGrid(bar, ground=colors.bar, text=colors.text, muted=colors.muted, px=px,
                                  font=self.font, on_pick=self.choose_goal, size=PLANNER_ICONS[1])
        self.goal_grid.pack(fill="x", pady=(px(4), 0))
        tk.Frame(content, bg=colors.line, height=1).pack(fill="x")
        # Design D: the Map Device for the goal in a narrow strip above the trees; shown while there is a plan.
        self.device_frame = tk.Frame(content, bg=colors.shell, padx=px(16), pady=px(8))
        links = {"highlight": self.show_synergy}
        if self.resolve and (found := self.resolve("device", "")):
            links["device"] = found[2]
        self.device_actions = DeviceActions(self.state, self.window, app=self.app, changed=self.changed,
                                            redraw=self.fill_device, links=links)
        self.device_strip = DeviceStrip(self.device_frame, ground=colors.shell, text=colors.text, muted=colors.muted,
                                        px=px, font=self.font, on_slot=self.device_actions.slot,
                                        on_city=self.device_actions.city, on_chip=self.device_actions.chip,
                                        size=PLANNER_ICONS[2], band=True)
        self.device_strip.pack(fill="x")
        self.device_line = tk.Frame(content, bg=colors.line, height=1)

        body = self.body = tk.Frame(content, bg=colors.shell)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, minsize=self.widths[0])
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        body.bind("<Configure>", self.fit_columns)

        # Left: the goal, its links, the points and the points of every sub-tree.
        self.rail = SlimScroll(body, colors.shell, px)
        self.rail.frame.grid(row=0, column=0, sticky="nsew", padx=(px(12), px(4)), pady=px(10))
        rail = self.rail.body
        self.goal_card = self.card(rail, colors.shell)
        self.points_card = self.card(rail, colors.shell, pady=(px(10), 0))
        self.points = PointsRow(self.points_card.body, ground=colors.card, control=colors.field, line=colors.line,
                                text=colors.text, muted=colors.muted, px=px, font=self.font,
                                on_step=lambda step: self.set_budget(self.state.budget + step),
                                on_all=lambda: self.set_budget(self.tree.size(self.state.subtree)), label="",
                                all_label=text("every", language), big=True)
        self.points.pack(fill="x")
        self.per_tree = self.heading(rail, text("per_tree", language), pady=(px(14), px(4)))
        self.tree_list = TreeList(rail, ground=colors.shell, text=colors.text, muted=colors.muted, px=px,
                                  font=self.font, on_pick=self.choose_subtree)
        self.tree_list.pack(fill="x")

        # Middle: the tree.
        middle = tk.Frame(body, bg=colors.shell)
        middle.grid(row=0, column=1, sticky="nsew", padx=px(6), pady=px(10))
        middle.rowconfigure(0, weight=1)
        middle.columnconfigure(0, weight=1)
        self.view = AtlasTreeView(middle, self.state, mode="planner", px=px, language=language, tone=TREE_TONE,
                                  danger=DANGER, font=self.font, on_change=self.view_changed,
                                  hide_tips=lambda: self.tip.hide(), edge=colors.line)
        self.canvas = self.view.canvas
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Motion>", self.hover, add="+")
        self.canvas.bind("<Leave>", lambda _event: self.tip.hide(), add="+")
        tools = tk.Frame(middle, bg=colors.shell)
        tools.grid(row=1, column=0, sticky="ew", pady=(px(6), 0))
        # The buttons first: a narrow window cuts the hint, not them.
        pills = []
        for label, command in (("+", lambda: self.view.scale_by(1.5)), ("−", lambda: self.view.scale_by(1 / 1.5)),
                               (text("overview", language), lambda: self.view.overview()),
                               (text("clear", language), self.clear)):
            pills.append(self.pill(tools, label, command))
            pills[-1].pack(side="right", padx=(px(4), 0))
        hint_text = text("zoom_hint", language)
        hint = tk.Label(tools, text=hint_text, bg=colors.shell, fg=colors.muted, font=self.font(9), anchor="w")
        hint.pack(side="left", fill="x", expand=True)
        needed = tkfont.Font(root=self.window, font=hint.cget("font")).measure(hint_text) + px(8)

        def fit_hint(event):
            # The hint whole or not at all.
            room = event.width - sum(pill.winfo_reqwidth() + px(4) for pill in pills)
            wanted = hint_text if room >= needed else ""
            if hint.cget("text") != wanted:
                hint.configure(text=wanted)
        tools.bind("<Configure>", fit_hint)
        self.tip = CardTip(self.window, px, self.family)

        # Right: rings, the next pick, what the tree stacks and the node card; hidden while all of it is empty.
        self.column = SlimScroll(body, colors.shell, px)
        self.column.frame.grid(row=0, column=2, sticky="nsew", padx=(px(4), px(12)), pady=px(10))
        column = self.column.body
        self.stats_card = self.card(column, colors.shell, pady=(0, px(10)))
        self.rings = RingStats(self.stats_card.body, ground=colors.card, text=colors.text, muted=colors.muted, px=px,
                               font=self.font)
        self.rings.pack(fill="x")
        self.verdict = tk.Frame(self.stats_card.body, bg=colors.card)
        self.verdict.pack(fill="x")
        self.mastery = MasteryCard(column, ground=colors.shell, card=colors.card, line=colors.line, text=colors.text,
                                   muted=colors.muted, px=px, font=self.font,
                                   texts={"take": text("take", language), "drop": text("drop", language),
                                          "empty": text("advice_none", language)},
                                   on_choose=self.choose_option, on_take=self.take_pick, on_drop=self.drop_node,
                                   on_page=self.page, on_node=self.show_node)
        self.mastery.pack(fill="x", pady=(0, px(10)))
        self.stack_card = self.card(column, colors.shell, pady=(0, px(10)))
        self.node_card = self.card(column, colors.shell, pady=(0, px(10)))
        self.order = (self.stats_card, self.mastery, self.stack_card, self.node_card)

    def fit_columns(self, event):
        """Side columns in proportion to the window, within their limits; the tree takes the rest."""
        px, width = self.px, event.width
        rail = max(px(RAIL_WIDTH[0]), min(px(RAIL_WIDTH[1]), int(width * .21)))
        column = max(px(COLUMN_WIDTH[0]), min(px(COLUMN_WIDTH[1]), int(width * .29)))
        if (rail, column) != self.widths:
            self.widths = rail, column
            self.body.columnconfigure(0, minsize=rail)
            self.body.columnconfigure(2, minsize=column if self.shown_cards else 0)

    def place_cards(self, shown):
        """The cards of the right column in their order, only those with something to show; the column itself only
        while one of them does, so the tree takes the room."""
        self.shown_cards = set(shown)
        wanted = [card for card in self.order if card in shown]
        if [card for card in self.order if card.winfo_manager() == "pack"] != wanted:
            for card in self.order:
                card.pack_forget()
            for card in wanted:
                card.pack(fill="x", pady=(0, self.px(10)))
        if wanted:
            self.column.frame.grid()
            self.body.columnconfigure(2, minsize=self.widths[1])
        else:
            self.column.frame.grid_remove()
            self.body.columnconfigure(2, minsize=0)

    def refill(self, card, shown):
        self.place_cards((self.shown_cards | {card}) if shown else (self.shown_cards - {card}))

    # ------------------------------------------------------------------ filling

    def refresh(self):
        """Everything from the state: tabs, goals, points, the tree and the column."""
        state, language = self.state, self.language
        self.summary = state.summary(language, hint_limit=99)
        goal = state.advice_goal(self.summary)
        self.view.goal = goal
        spent = state.spent_by_tree()
        sizes = {key: self.tree.size(key) for key in TREE_ORDER}
        names = {key: self.tree.tree_name(key, language) for key in TREE_ORDER}
        self.league_bar.show(TREE_ORDER, state.subtree, spent, sizes, names)
        self.goal_grid.show(goal_items(state, language), state.goal)
        self.points.show(state.budget, sizes[state.subtree],
                         label=text("budget", language, tree=names[state.subtree]))
        self.tree_list.show([(key, names[key], spent.get(key, 0), sizes[key]) for key in TREE_ORDER], state.subtree)
        self.fill_goal()
        self.fill_device()
        picks = self.fill_mastery(goal)
        self.view.draw()
        stats = self.fill_stats(goal)
        stack = self.fill_stack()
        node = self.fill_node()
        self.place_cards({card for card, shown in ((self.stats_card, stats), (self.mastery, picks),
                                                   (self.stack_card, stack), (self.node_card, node)) if shown})
        for scroll in (self.rail, self.column):
            scroll.bind_wheel(scroll.body)

    def fill_device(self):
        """The Map Device strip for the goal, above the trees; gone while there is no plan."""
        extra = (("device", device_text("device", self.language), TREE_COLORS["atlas"]),) \
            if "device" in self.device_actions.links else ()
        view = device_view(self.state, self.language, extra=extra, copied=self.device_actions.copied)
        if view is None:
            self.device_frame.pack_forget()
            self.device_line.pack_forget()
            return
        if not self.device_frame.winfo_manager():
            self.device_frame.pack(fill="x", before=self.body)
            self.device_line.pack(fill="x", before=self.body)
        self.device_strip.show(view)

    def clear_card(self, card):
        for child in card.body.winfo_children():
            child.destroy()
        return card.body

    def fill_goal(self):
        """What the goal does, where it goes on and the suggestion's actions; hidden while there is nothing."""
        body = self.clear_card(self.goal_card)
        self.links = None
        state, language, colors, px = self.state, self.language, self.palette, self.px
        goal = GOAL_BY_KEY.get(state.goal)
        chips = link_chips(state, language, self.resolve, on_goal=self.choose_goal, on_synergy=self.show_synergy)
        # The goal card when there is a goal or a link, the points only with a goal: they plan its suggestion.
        for card in (self.goal_card, self.points_card):
            card.pack_forget()
        if goal is not None or chips:
            self.goal_card.pack(fill="x", before=self.per_tree)
        if goal is not None:
            self.points_card.pack(fill="x", pady=(px(10), 0), before=self.per_tree)
        if goal is None and not chips:
            return
        if goal is not None:
            tk.Label(body, text=display_label(goal.labels, language), bg=colors.card, fg=colors.text,
                     font=self.font(11, "bold"), anchor="w").pack(fill="x")
            self.label(body, display_label(goal.summaries, language), fg=colors.muted, size=9, wrap=RAIL_WIDTH[0] - 90,
                       pady=(px(2), 0))
        if chips:
            self.links = LinkChips(body, ground=colors.card, text=colors.text, px=px, font=self.font)
            self.links.pack(fill="x", pady=(px(8) if goal is not None else 0, 0))
            self.links.show(chips)
        if goal is not None and state.is_own():
            # Taken over: the goal stays, the suggestion is the own tree (Fabi, 18.12.2026).
            self.label(body, "✓ " + text("adopted", language), fg=colors.muted, size=9, wrap=RAIL_WIDTH[0] - 90,
                       pady=(px(10), 0))
        elif goal is not None:
            self.pill(body, text("adopt", language), self.adopt, primary=True).pack(anchor="w", pady=(px(10), 0))
        if goal is not None:
            self.pill(body, text("reset", language), self.reset_suggestion).pack(anchor="w", pady=(px(6), 0))

    def fill_mastery(self, goal):
        state, language = self.state, self.language
        self.picks = mastery_picks(state, goal)
        if not self.picks:
            self.pick_node = None
            self.view.focus = None
            self.mastery.texts["empty"] = text("advice_none" if goal is None else "advice_empty", language)
            self.mastery.show(None)
            return False
        nodes = [item.node for item in self.picks]
        if self.pick_node not in nodes:
            pending = next((item for item in self.picks if item.status in ("open", "change")), self.picks[0])
            self.pick_node = pending.node
        page = nodes.index(self.pick_node)
        self.view.focus = self.pick_node
        self.mastery.show(mastery_content(state, goal, self.picks[page], page, len(self.picks), language))
        return True

    def fill_stats(self, goal):
        """Rings of the points, how well the tree fits its goal and how many picks fit; the verdict and hints."""
        state, language, colors, px, summary = self.state, self.language, self.palette, self.px, self.summary
        subtree = state.subtree
        color = TREE_COLORS.get(subtree, TREE_COLORS["atlas"])
        spent = state.allocation.spent(subtree)
        if goal is None and not spent:
            return False  # nothing picked and no goal: no rings of zeros
        budget = max(1, state.budget)
        name = self.tree.tree_name(subtree, language)
        rings = [(((0, min(1.0, spent / budget), color),), str(spent), text("of", language, count=state.budget),
                  text("budget", language, tree=name), None)]
        if summary.score is not None:
            rings.append((((0, summary.score / 100, LEVEL_COLORS[summary.level]),), str(summary.score),
                          text("of", language, count=100),
                          text("fits", language, goal=display_label(GOAL_BY_KEY[summary.goal].labels, language)),
                          None))
        else:
            rings.append(((), "–", "", text("no_goal", language), colors.muted))
        items = [item for item in advise(state.allocation, goal) if item.option is not None
                 and self.tree.tree_of(item.node) == subtree] if goal is not None else []
        counts = {status: sum(1 for item in items if item.status == status) for status in ("ok", "change", "open")}
        total = len(items)
        parts, start = [], 0.0
        for status in ("ok", "change", "open"):
            if counts[status]:
                share = counts[status] / total
                parts.append((start, start + share, STATUS_COLORS[status]))
                start += share
        caption = (text("picks_state", language, change=counts["change"], open=counts["open"])
                   if counts["change"] or counts["open"] else text("picks_done", language) if total else "")
        tone = STATUS_COLORS["open"] if counts["open"] else STATUS_COLORS["change"] if counts["change"] else None
        rings.append((tuple(parts), f"{counts['ok']}/{total}", text("picks", language), caption, tone))
        self.rings.show(rings)
        for child in self.verdict.winfo_children():
            child.destroy()
        colour = LEVEL_COLORS[summary.level] if summary.level is not None else colors.text
        tk.Label(self.verdict, text=summary.title, bg=colors.card, fg=colour, font=self.font(11, "bold"),
                 anchor="w").pack(fill="x", pady=(px(6), 0))
        if summary.goal != state.goal:
            self.label(self.verdict, summary.detail, fg=colors.muted, size=9)
        for hint in summary.hints[:3]:
            self.label(self.verdict, f"• {hint}", fg="#f0ede7", size=9, pady=(px(2), 0))
        return True

    def fill_stack(self):
        body = self.clear_card(self.stack_card)
        state, language, colors, px = self.state, self.language, self.palette, self.px
        tk.Label(body, text=text("stack", language), bg=colors.card, fg=colors.text, font=self.font(11, "bold"),
                 anchor="w").pack(fill="x")
        lines = summed_lines(state.allocation, language, state.subtree)
        if not lines:
            return False
        stacked = [(line.text, line.count) for line in lines if line.count > 1]
        if stacked:
            bars = StackBars(body, ground=colors.card, text=colors.text, muted=colors.muted, px=px, font=self.font,
                             tone=TREE_COLORS.get(state.subtree, TREE_COLORS["atlas"]))
            bars.pack(fill="x", pady=(px(8), 0))
            bars.show(stacked[:STACK_LINES])
        else:
            self.label(body, text("stack_none", language), fg=colors.muted, size=9, pady=(px(4), 0))
        marker = "▾" if state.values_open else "▸"
        self.pill(body, f"{text('values', language, count=len(lines))}  {marker}", self.toggle_values).pack(
            anchor="w", pady=(px(10), 0))
        if state.values_open:
            for line in lines:
                value = line.text
                if line.count > 1:
                    value += f"  ·  {text('nodes', language, count=line.count)}"
                self.label(body, value, size=9, pady=(px(2), 0))
            if self.summary.requirements:
                self.label(body, text("needs", language), fg=colors.muted, size=9, weight="bold", pady=(px(8), 0))
                for line in self.summary.requirements:
                    self.label(body, f"• {line}", fg=colors.muted, size=9)
        return True

    def fill_node(self):
        """The card of a node picked in the tree, unless the mastery window shows it."""
        body = self.clear_card(self.node_card)
        colors, language, px, state = self.palette, self.language, self.px, self.state
        ident = state.selected
        if ident is None or ident not in self.tree.nodes or ident == self.pick_node:
            return False
        tk.Label(body, text=text("node", language), bg=colors.card, fg=colors.text, font=self.font(11, "bold"),
                 anchor="w").pack(fill="x")
        frame = tk.Frame(body, bg="#554b34", padx=1, pady=1)
        frame.pack(fill="x", pady=(px(6), 0))
        self.view.card(ident).build_card(frame, px, self.family).pack(fill="x")
        if ident in self.tree.start_ids:
            return True
        actions = tk.Frame(body, bg=colors.card)
        actions.pack(fill="x", pady=(px(8), 0))
        chosen = ident in state.allocation.nodes
        self.pill(actions, text("drop" if chosen else "pick", language), lambda: self.toggle(ident)).pack(side="left")
        if self.tree.nodes[ident].get("choices"):
            self.pill(actions, text("options", language), lambda: self.show_node(ident)).pack(
                side="left", padx=(px(6), 0))
        return True

    # ------------------------------------------------------------------ changes

    def changed(self, kind):
        """After every change: store it, tell the reader, show it."""
        if self.save:
            self.save(self.state)
        self.tip.hide()
        self.state.notify("planner", kind)
        if kind == "device":
            # Only the strip shows the Map Device.
            self.fill_device()
            return
        self.refresh()

    def view_changed(self, kind):
        if kind == "select":
            self.tip.hide()
            self.state.notify("planner", kind)
            self.view.draw()
            self.refill(self.node_card, self.fill_node())
            self.column.bind_wheel(self.column.body)
            return
        self.changed(kind)

    def _external_change(self, kind):
        """The reader changed the state: the planner shows it at once."""
        if not self.window.winfo_exists():
            self.state.forget("planner")
            return
        if kind == "device":
            self.fill_device()
            return
        if kind in ("goal", "subtree", "budget", "adopt", "reset", "clear"):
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
        self.state.choose_goal(key)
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

    def toggle(self, ident):
        self.state.allocation.toggle(ident)
        self.state.selected = ident
        self.view.popup = None
        self.changed("node")

    def choose_option(self, node, option):
        self.state.allocation.choose(node, option)
        self.view.popup = None
        self.changed("option")

    def take_pick(self):
        item = next((item for item in self.picks if item.node == self.pick_node), None)
        if item is not None:
            self.take([item])

    def take(self, items):
        count = self.state.take_advice(items)
        if count:
            self.changed("option")
            self.notify(text("taken", self.language, count=count))

    def drop_node(self, node):
        self.state.allocation.deallocate(node)
        self.pick_node = None
        self.view.popup = None
        self.changed("node")

    def page(self, step):
        nodes = [item.node for item in self.picks]
        if self.pick_node in nodes:
            self.pick_node = nodes[(nodes.index(self.pick_node) + step) % len(nodes)]
            self.fill_mastery(self.view.goal)
            self.view.draw()
            self.refill(self.node_card, self.fill_node())

    def toggle_values(self):
        self.state.values_open = not self.state.values_open
        self.refill(self.stack_card, self.fill_stack())
        self.column.bind_wheel(self.column.body)

    def show_node(self, ident):
        """A node from the list: its sub-tree, centred, with its options open when it has any."""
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
        self.refill(self.node_card, self.fill_node())
        self.column.bind_wheel(self.column.body)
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
