"""The Crafting helper of the Runbook search: a short page that leads to the crafting workbench.

The search hit opens the workbench itself (`poe2_lookup_view._pick_lookup`); this page stays beside it with the
workbench and the website's workbench. The old pickers for item type, base, level and state were taken out on
18.12.2026: the workbench does all of that with the 1.0 modifier pools.
"""

from dataclasses import dataclass
import logging
import webbrowser


TITLE = ("Crafting-Helfer", "Crafting Helper")


@dataclass
class CraftingHelperState:
    """Kept for the HUD, which holds one per session; the page itself has nothing to remember."""


def render_craft_helper(window, parent):
    _CraftingView(window, parent).draw()


class _CraftingView:
    def __init__(self, window, parent):
        self.window = window
        self.parent = parent
        self.language = window.app.language
        self.px = window.layout.px

    def text(self, german, english):
        return english if self.language == "en" else german

    def button(self, label, action, *, icon):
        padding = self.px(7), self.px(5)
        wrap = self.px(250)
        button = self.window._lookup_tile(self.parent, (label, icon, None, action), padding=padding, wrap=wrap,
                                          icon_size=19, points=10, new_tab=False)
        self.window._fit_lookup_label(button, padding[0], wrap)
        button.pack(fill="x", pady=(0, self.px(4)))

    def draw(self):
        self.window.pack_message(self.parent, self.text(*TITLE), tone="gold", points=14)
        opener = getattr(self.window.app, "open_crafting_window", None)
        if opener is not None:
            self.button(self.text("Crafting-Werkbank öffnen", "Open crafting workbench"), opener, icon="tools")
        self.button(self.text("Crafting-Werkbank auf der Website ↗", "Crafting workbench on the website ↗"),
                    self.open_website, icon="external")
        self.window.pack_message(self.parent, self.text(
            "In der Werkbank wählst du eine Basis, setzt Seltenheit und Mods oder übernimmst ein Item aus dem Spiel "
            "(Strg+C) und probierst Orbs und Omens aus. Der Crafting-Helfer schlägt Schritte zu deinem Wunschaffix "
            "vor.",
            "In the workbench you choose a base, set rarity and modifiers or take an item from the game (Ctrl+C) and "
            "try orbs and omens. The crafting helper suggests steps towards your wanted modifier."),
            tone="muted", points=10)

    def open_website(self):
        from poe2_item_actions import crafter_page

        try:
            webbrowser.open(crafter_page(self.language))
        except (OSError, webbrowser.Error):
            logging.exception("Crafting-Werkbank der Website konnte nicht geöffnet werden.")
