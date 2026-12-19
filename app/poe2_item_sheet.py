"""Lexicon profile (design "Steckbrief"): a header card with art, chips and key facts, then cards and links.

The lexicon article collects its pieces as before and hands them here instead of stacking headings and prose.
Every section is its own card or list, so effect, values, practice and the next steps read apart at a glance.
Every lexicon group uses it: terms and leagues, passives and gems, items and currencies, modifiers.
"""

from contextlib import contextmanager, nullcontext
import tkinter as tk
import webbrowser
import re
from urllib.parse import urlsplit

from poe2_build_art import build_icon
from poe2_hud_icons import hud_icon
from poe2_language import display_label
from poe2_link_list import LinkList, web_icon
from poe2_overlay_controls import FlowRow
from poe2_overlay_theme_art import mix_color
from poe2_round_art import art_lead, as_font, disc_icon, fit_pill, pill_button, pill_image, pill_with_art

ART_SIZE = 52
FACT_LABELS = {
    "effect": ("Wirkung", "Wirkung", "Effect"),
    "meaning": ("Bedeutung", "Bedeutung", "Meaning"),
    "overview": ("Überblick", "Überblick", "Overview"),
    "answer": ("Antwort", "Antwort", "Answer"),
    "base": ("Basis", "Basis", "Base"),
    "family": ("Familie", "Familie", "Family"),
    "positions": ("Positionen", "Positionen", "Positions"),
    "source": ("Fundort", "Fundort", "Where to find"),
    "market": ("Markt", "Markt", "Market"),
}
PRICE_LABEL = ("Preis prüfen", "Preis prüfen", "Check price")
PRACTICE_LABEL = ("Praxis", "Praxis", "In practice")
# The Tips menu pairs the "learn" icon with this blue (INFO in poe2_standalone_overlay).
PRACTICE_COLOR = "#87ecff"
# Below the search bar every menu keeps the block gap of the Atlas and the Build Guide (EndgamePanel.block_gap).
# The search bar already leaves 3 of it, as the Atlas lead in poe2_standalone_overlay accounts for.
BLOCK_GAP, BAR_GAP = 9, 3
# pack_message draws its first line this far below the canvas top (its default padding).
PROSE_PADDING = 3


# Sentences end before a capital, a digit, a quote or an in-game command; abbreviations do not end one.
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ0-9„\"/])")
# A single letter with a dot is part of an abbreviation such as "z. B." or "d. h.".
ABBREVIATION_END = re.compile(r"(?:^|\s)(?:\w|bzw|ca|etc|usw|Nr|e\.g|i\.e|vs)\.$", re.IGNORECASE)


def _ascent(font):
    return font.metrics("ascent")


def prose_paragraphs(text, *, per_paragraph=2):
    """Split an answer into short paragraphs: the first sentence on its own, then pairs of sentences.
    Authored blank lines win over the split."""
    text = (text or "").strip()
    if not text:
        return []
    if "\n\n" in text:
        return [paragraph.strip() for paragraph in text.split("\n\n") if paragraph.strip()]
    sentences = []
    for piece in SENTENCE_BREAK.split(text):
        if sentences and ABBREVIATION_END.search(sentences[-1]):
            sentences[-1] += " " + piece
        else:
            sentences.append(piece)
    rest = sentences[1:]
    return [sentences[0], *(" ".join(rest[index:index + per_paragraph]) for index in range(0, len(rest), per_paragraph))]


def _greyish(color):
    """True for a colour without much hue (the neutral chips), which reads white on the blue."""
    try:
        red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
    except (TypeError, ValueError):
        return True
    return max(red, green, blue) - min(red, green, blue) < 40


class ItemSheet:
    def __init__(self, window, parent, language, prose, into=None):
        self.window, self.parent, self.language, self.prose = window, parent, language, prose
        # into(container) sends the article's own message and row output into a card while it is open.
        self.into = into or (lambda container: nullcontext(container))
        self.facts = None
        self.fact_count = 0

    def _card(self):
        window = self.window
        px = window.layout.px
        surface = window.card_shell(self.parent, border=window.theme.edge, radius=px(9), inset=px(2))
        surface.pack(fill="x", padx=px(4), pady=(0, px(6)))
        surface.body.guide_card_color = surface.fill
        return surface

    def _frame(self, parent, fill, **options):
        frame = tk.Frame(parent, bg=fill, bd=0, highlightthickness=0, **options)
        frame.guide_card_color = fill
        return frame

    def header(self, title, ref, accent, chips, patch=None, subtitle=None, picture=None, art_scale=1.0):
        """Art and title side by side, chips under the title, the facts below both. Without art the title
        starts at the card edge, and a subtitle (the other names in Hybrid) sits muted under the title. picture,
        (master, size) -> image or None, puts a finished round picture there instead, such as a boss's screenshot;
        art_scale makes the picture a little larger (the Waystone of an Atlas map)."""
        window, theme = self.window, self.window.theme
        px = window.layout.px
        accent = accent or theme.accent
        surface = self._card()
        surface.pack_configure(pady=(max(0, px(BLOCK_GAP) - px(BAR_GAP)), px(6)))
        fill = surface.fill
        top = self._frame(surface.body, fill)
        top.pack(fill="x", padx=px(8), pady=(px(8), px(6)))
        # Design C: the item's picture sits in a large dark disc with a ring in its accent.
        slot = tk.Frame(top, bg=fill, bd=0, highlightthickness=0)
        art_size = px(round(ART_SIZE * art_scale))
        photo = picture(slot, art_size + px(12)) if picture else None
        if photo is not None:
            art = tk.Label(slot, image=photo, bg=fill, bd=0)
            art.icon = photo
            art.pack()
            slot.pack(side="left", anchor="n", padx=(0, px(10)))
        elif build_icon(slot, ref, art_size) if ref else None:
            image = disc_icon(slot, art_size + px(12), art=ref, ground=mix_color(fill, "#000000", .3),
                              edge=mix_color(fill, accent, .5), width=max(1, px(1)), fill_share=.8)
            art = tk.Label(slot, image=image, bg=fill, bd=0)
            art.icon = image
            art.pack()
            slot.pack(side="left", anchor="n", padx=(0, px(10)))
        else:
            slot.destroy()
            slot = None
        texts = self._frame(top, fill, width=1)
        texts.pack(side="left", fill="x", expand=True)
        name = tk.Label(texts, text=title, width=1, anchor="w", justify="left", bg=fill, fg=accent,
                        font=window.title_font(13, "bold"), bd=0, padx=0, pady=0)
        name.pack(fill="x")
        wrapped = [name]
        if subtitle:
            other = tk.Label(texts, text=subtitle, width=1, anchor="w", justify="left", bg=fill,
                             fg=mix_color(theme.text, fill, .42), font=window.ui_font(9), bd=0, padx=0, pady=0)
            other.pack(fill="x", pady=(px(1), 0))
            wrapped.append(other)
            surface.sheet_subtitle = other
        texts.bind("<Configure>", lambda event: [label.configure(wraplength=max(1, event.width)) for label in wrapped])
        # Chips and the patch badge wrap onto a second line when the HUD is narrow.
        badges = FlowRow(texts, bg=fill, gap=px(5))
        badges.guide_card_color = fill
        badges.pack(fill="x", pady=(px(5), 0))
        for label, color, action in chips:
            self._chip(badges, label, color, action)
        if patch:
            window.patch_badge(badges, patch[0], pady=(0, 0), status=patch[1], pack=False)
        self.facts_rule = tk.Frame(surface.body, bg=mix_color(fill, theme.edge, .75), height=max(1, px(1)))
        self.facts_rule.pack(fill="x", padx=px(8))
        self.facts = self._frame(surface.body, fill)
        self.facts.pack(fill="x", padx=px(8), pady=(px(4), px(7)))
        self.facts.columnconfigure(0, minsize=px(72))
        self.facts.columnconfigure(1, weight=1)
        surface.sheet_title, surface.sheet_chips, surface.sheet_art = name, badges, slot
        self.header_card = surface
        return surface

    def close_facts(self):
        """Without facts the header card ends under its chips, without an empty rule below them."""
        if self.facts is not None and not self.fact_count:
            self.facts_rule.destroy()
            self.facts.destroy()
            self.facts = None

    def header_chips(self, chips):
        """Chips under the header's title, such as the Atlas regions of a map: [(text, color, action)]. Plain in
        their colour even when they do something (Fabi, 18.12.2026). Returns the chips."""
        card = getattr(self, "header_card", None)
        if card is None or not chips:
            return []
        return [self._chip(card.sheet_chips, text, color, action, plain=True) for text, color, action in chips]

    def _chip(self, parent, label, color, action=None, art=None, *, plain=False):
        """Every chip is the same borderless label, tinted from the card so it stays visible on any card background.
        A league chip also opens the league article on click. plain keeps a chip that does something in its own
        colour instead of the buttons' blue."""
        window = self.window
        px = window.layout.px
        fill = parent.cget("bg")
        tint, lit = mix_color(fill, color, .20), mix_color(fill, color, .32)
        ink = color
        if action and not plain:
            # A chip that does something is a button: the Buildschmiede's dark blue like the round pills, a grey
            # one with white ink (Fabi, 18.12.2026: less pale and flat on the map card).
            active = window.theme.active
            tint, lit = active, mix_color(active, window.theme.text, .12)
            ink = window.theme.text if _greyish(color) else color
        # Design C: a round chip, its capsule a picture behind the label's text.
        font = window.ui_font(8, "bold")
        spot = None
        if art:
            # A small picture at the chip's start, such as the Abyss on an Atlas goal (Fabi, 18.12.2026).
            lead, size, left = art_lead(as_font(parent, font), px(8), px(2))
            label, spot = lead + label, (size, left)
        chip = tk.Label(parent, text=label, compound="center", padx=0, pady=0, font=font, bd=0,
                        bg=fill, fg=ink, highlightthickness=0)
        chip.lit = False

        def paint(width, height):
            chip.pills = pill_image(parent, width, height, tint), pill_image(parent, width, height, lit)
            if spot:
                chip.pills = tuple(pill_with_art(parent, pill, art, *spot) for pill in chip.pills)
            chip.pill = chip.pills[0]
            chip.configure(image=chip.pills[chip.lit])

        def light(lit):
            chip.lit = lit
            chip.configure(image=chip.pills[lit])

        fit_pill(chip, font, px(8), px(2), paint)
        if action:
            chip.configure(cursor="hand2")
            chip.bind("<Enter>", lambda _event: light(True), add="+")
            chip.bind("<Leave>", lambda _event: light(False), add="+")
            chip.bind("<ButtonRelease-1>", lambda _event: action(), add="+")
            # In the game the HUD passes a click only to controls with invoke() (ClickTargets).
            chip.invoke = action
        if not isinstance(parent, FlowRow):
            chip.pack(side="left", padx=(0, px(5)))
        chip.chip_action = action
        return chip

    def fact(self, key, value, action=None, *, label=None):
        """A key on the left, its prose or a link on the right. Paragraphs stay apart. label replaces the key's
        caption, such as the values of an Atlas map."""
        window, theme = self.window, self.window.theme
        px = window.layout.px
        if not value or self.facts is None:
            return None
        fill = self.facts.cget("bg")
        row = self.fact_count
        self.fact_count += 1
        muted = mix_color(theme.text, fill, .42)
        key_font = window.ui_font(9, "bold")
        caption = display_label(FACT_LABELS[key], self.language) if label is None else label
        key_label = tk.Label(self.facts, text=caption, anchor="nw",
                             justify="left", bg=fill, fg=muted, font=key_font, bd=0, padx=0, pady=0)
        cell = self._frame(self.facts, fill, width=1)
        cell.grid(row=row, column=1, sticky="ew", pady=(px(2), 0))
        if action:
            value_font = window.ui_font(10, "bold")
            link = window.small_button(cell, value + " ›", action)
            link.configure(anchor="w", bd=0, relief="flat", overrelief="flat", highlightthickness=0, padx=0,
                           pady=0, bg=fill, fg=theme.text, activebackground=fill, activeforeground=theme.text,
                           font=window.ui_font(9, "bold"))
            # A link fact is a round pill in the buttons' dark blue, without an edge (colour B, Fabi 18.12.2026).
            pill_button(link, theme.active, hover=mix_color(theme.active, theme.text, .12), padx=px(9),
                        pady=px(2))
            value_font = window.ui_font(9, "bold")
            # The link text starts where the prose lines start.
            link.pack(anchor="w", padx=(px(4), 0))
            link.fact_key = key
            text_top, result = (link.winfo_reqheight() - value_font.metrics("linespace")) // 2, link
        else:
            value_font = window.ui_font(10)
            for paragraph in value.split("\n\n"):
                self.prose(cell, paragraph, points=10)
            cell.fact_key = key
            text_top, result = px(PROSE_PADDING), cell
        # Key and value share one baseline, whatever their font sizes.
        key_top = px(2) + max(0, text_top + _ascent(value_font) - _ascent(key_font))
        key_label.grid(row=row, column=0, sticky="nw", padx=(0, px(8)), pady=(key_top, px(2)))
        # Baseline offset from each widget's own top edge, for the layout check in the tests.
        key_label.fact_baseline = _ascent(key_font)
        result.fact_baseline = text_top + _ascent(value_font)
        result.fact_label = key_label
        return result

    def fact_chips(self, caption, chips):
        """A key on the left, round chips on the right that wrap, such as the Atlas regions of a map: chips is
        [(text, color, action)]. Returns the chips, for a hover card each."""
        window = self.window
        px = window.layout.px
        if not chips or self.facts is None:
            return []
        fill = self.facts.cget("bg")
        row = self.fact_count
        self.fact_count += 1
        key_font, chip_font = window.ui_font(9, "bold"), window.ui_font(8, "bold")
        key_label = tk.Label(self.facts, text=caption, anchor="nw", justify="left", bg=fill,
                             fg=mix_color(window.theme.text, fill, .42), font=key_font, bd=0, padx=0, pady=0)
        flow = FlowRow(self.facts, bg=fill, gap=px(5))
        flow.grid(row=row, column=1, sticky="ew", padx=(px(4), 0), pady=(px(2), 0))
        made = [self._chip(flow, text, color, action, *art) for text, color, action, *art in chips]
        # Key and chip text share one baseline.
        text_top = (made[0].winfo_reqheight() - chip_font.metrics("linespace")) // 2
        key_top = px(2) + max(0, text_top + _ascent(chip_font) - _ascent(key_font))
        key_label.grid(row=row, column=0, sticky="nw", padx=(0, px(8)), pady=(key_top, px(2)))
        flow.fact_label = key_label
        return made

    def _tone_color(self, tone):
        # The overlay imports this module, so its tone colors are read when a card is drawn.
        from poe2_standalone_overlay import INFO, QUEST, SUCCESS
        colors = {"gold": self.window.theme.accent, "info": INFO, "quest": QUEST, "success": SUCCESS}
        return self.window.section_color(colors.get(tone, tone))

    def _section_card(self, heading, *, tone="gold", icon=None, toggle=None, compact=False, badge=None):
        """A card with a colored heading, an optional icon before it and the compact switch at its end.
        badge is (text, color) for a status tag beside the heading."""
        window, theme = self.window, self.window.theme
        px = window.layout.px
        surface = self._card()
        fill = surface.fill
        color = self._tone_color(tone)
        head = self._frame(surface.body, fill)
        head.pack(fill="x", padx=px(8), pady=(px(6), px(2)))
        if icon:
            mark = tk.Label(head, bg=fill, bd=0)
            window._set_hud_icon(mark, icon, window._icon_pixels(16), color)
            mark.pack(side="left", padx=(0, px(6)))
        title = tk.Label(head, text=heading, bg=fill, fg=color, anchor="w", justify="left",
                         font=window.ui_font(10, "bold"), bd=0, padx=0, pady=0)
        title.pack(side="left")
        if toggle:
            label, callback = toggle
            switch = window.small_button(head, label, callback)
            # The detail switch is a round pill in the buttons' blue, without a frame (Fabi, 18.12.2026).
            switch.configure(fg=theme.text, activeforeground=theme.text, font=window.ui_font(8, "bold"))
            pill_button(switch, theme.active, hover=mix_color(theme.active, theme.text, .08), padx=px(8),
                        pady=px(2))
            switch.icon = switch.pill_images[0]
            switch.pack(side="right")
            surface.sheet_switch = switch
        if badge:
            label, accent = badge
            tag = tk.Label(head, text=label, bg=mix_color(fill, accent, .18), fg=accent, bd=0,
                           highlightthickness=0, font=window.ui_font(8, "bold"),
                           padx=px(6), pady=px(1))
            tag.pack(side="right", padx=(0, px(6) if toggle else 0))
            surface.sheet_badge = tag
        body = self._frame(surface.body, fill)
        body.pack(fill="x", padx=px(8), pady=(0, px(6)))
        surface.sheet_heading, surface.sheet_body = title, body
        return surface, body

    @contextmanager
    def section(self, heading, *, tone="gold", icon=None, toggle=None, compact=False):
        """A card whose content the article writes with its usual message and row helpers.
        A card that stays empty is removed again."""
        surface, body = self._section_card(heading, tone=tone, icon=icon, toggle=toggle, compact=compact)
        with self.into(body):
            yield surface
        if not body.winfo_children():
            surface.destroy()

    def practice(self, paragraphs, toggle=None, *, compact=False, review=False):
        """Practice gets its own card with a colored heading and the compact switch beside it.
        review marks a hand text whose game text changed since its last check (IN PRÜFUNG)."""
        paragraphs = [paragraph for paragraph in paragraphs if paragraph]
        if not paragraphs:
            return None
        badge = None
        if review:
            from poe2_overlay_controls import PATCH_ACCENT, PATCH_STATUS
            badge = (PATCH_STATUS["review"].get(self.language, PATCH_STATUS["review"]["en"]), PATCH_ACCENT["review"])
        surface, body = self._section_card(display_label(PRACTICE_LABEL, self.language), tone=PRACTICE_COLOR,
                                           icon="learn", toggle=toggle, compact=compact, badge=badge)
        for paragraph in paragraphs:
            self.prose(body, paragraph, points=10)
        surface.sheet_practice = surface.sheet_heading
        return surface

    def text_card(self, heading, paragraphs, *, tone="gold", icon=None):
        """Longer prose in its own card under a colored heading, like Practice.
        The first paragraph is the short answer and reads a size larger."""
        paragraphs = [paragraph for paragraph in paragraphs if paragraph]
        if not paragraphs:
            return None
        surface, body = self._section_card(heading, tone=tone, icon=icon)
        for index, paragraph in enumerate(paragraphs):
            self.prose(body, paragraph, points=11 if index == 0 else 10, padding=4)
        surface.sheet_paragraphs = paragraphs
        return surface

    def links(self, heading, rows, *, external=False, stacked=False, parent=None):
        """Runbook targets in gold with ›, web pages in body ink with ↗, each list under a quiet heading (none
        without one). stacked puts them under each other; parent places them elsewhere (the HUD's footer)."""
        window = self.window
        px = window.layout.px
        rows = list(rows)
        if not rows:
            return None
        if heading:
            window.pack_message(self.parent, heading, tone="muted", points=9, plain=True)
        links = LinkList(window, parent or self.parent, external=external, stacked=stacked)
        if parent is None:
            links.pack(fill="x", padx=px(4), pady=(0, px(6)))
        else:
            links.pack(fill="x")
        for row in rows:
            if external:
                title, url = row
                if urlsplit(url).scheme != "https":
                    continue
                links.add(title, lambda url=url: webbrowser.open(url), icon=web_icon(url))
            else:
                title, action = row
                icon, art = getattr(action, "link_icon", ("", ""))
                links.add(title, action, icon=icon, art=art)
        return links
