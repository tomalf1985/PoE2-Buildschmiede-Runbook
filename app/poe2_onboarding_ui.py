"""The welcome page, the tutorial and the news since the last update, the first two with a live HUD preview.

Colour direction B (Fabi, 18.12.2026), as in the HUD: grey surfaces, the theme's dark blue for what is chosen and for
buttons, its sand only on the one main button, white headings and icons, round tiles and pills, no frames or rings.
"""

from __future__ import annotations

import logging
import tkinter as tk
import webbrowser
from tkinter import font as tkfont, ttk

import server
from poe2_experience import DEFAULT_GUIDE_MODE, EXPERIENCE_LEVELS, UNLOCK_MARK, experience_allows
from poe2_game_settings_ui import render_settings_panel
from poe2_hotkeys import ITEM_CHECK_ACTION, display_hotkey
from poe2_item_check_intro import item_check_title
from poe2_overlay_base import (
    BRAND_URL, CARD_ACCENTS, CARD_BACKGROUNDS, COLOR_INTENSITY, DANGER, DETAILED_DEFAULT_ZOOM, HUD_ICON_ART,
    MODE_LABELS, THEMES, THEME_APPEARANCE, WelcomeSample, theme_label,
)
from poe2_overlay_controls import AutoHideScrollbar, ScrollArrows, SettingsSwitch, bind_wheel, round_corners
from poe2_overlay_theme_art import mix_color
from poe2_overlay_version import APP_NAME, DISPLAY_LABEL, VERSION
from poe2_round_art import CARD_RADIUS, disc_icon, fold_chevron, pill_button
from plattform import place_window, window_origin

# The pages of the news since the last update (Fabi, 18.12.2026: "Neuerungen seit dem letzten Update"): the points
# below, then the price check with its views. Fabi writes the points of each new version here; a hotfix such as
# 2.2.1 keeps those of its release and shows none (poe2_overlay_version.news_release).
NEWS_PAGES = ("highlights", "price")
# The name the price check gives its standard view (the verdict view), the same in every language.
STANDARD_VIEW_NAME = "Intelligent"
# (art, glyph if the art is missing, title, text), each text per language: de with the German client's names,
# hybrid and en with the English ones (rulebook § 3).
NEWS_POINTS = (
    # v.2.2 (21.12.2026), from the release notes of 2.2.
    (HUD_ICON_ART["market_currency"][0], "currency",
     {"de": "Preis-Check aufgeräumt", "en": "Price check tidied up"},
     {"de": "Zwei Preise zum Einstellen: „Schnell weg“ und „Mit Geduld“. Darunter drei Knöpfe für Angebote, Suche "
            "sowie Mods & Filter. Die Mod-Art steht farbig, eine Leiste zeigt, wie hoch ein Mod gehen kann.",
      "en": "Two prices to list at: “Sells fast” and “With patience”. Below, three buttons for listings, search and "
            "mods & filters. Each modifier's stat in its colour, a bar shows how high a modifier can roll."}),
    (HUD_ICON_ART["market_uncut"][0], "lookup",
     {"de": "Weniger Trade-Sperren", "en": "Fewer trade lockouts"},
     {"de": "Ein Check braucht nur noch eine Suche. Uniques zeigen zuerst den Preis von poe.ninja. Mehr Suchen gibt "
            "es per Option „Genauere Suchen“.",
      "en": "A check now needs a single search. Uniques show the poe.ninja price first. The option “More exact "
            "searches” brings back the extra search."}),
    (HUD_ICON_ART["atlas_tablets"][0], "checklist",
     {"de": "Atlas-Planer und Farm", "en": "Atlas planner and Farm"},
     {"de": "Wähle ein Ziel, der Planer zeigt Atlasbaum, Atlasmeister, Wegstein und Tafeln mit Preis. Der Reiter "
            "„Farm“ im HUD führt dich Schritt für Schritt hin.",
      "en": "Pick a goal: the planner shows the Atlas tree, Atlas master, waystone and tablets with prices. The "
            "“Farm” tab in the HUD walks you there step by step."}),
    (None, "modifier",
     {"de": "Was wäre wenn", "en": "What if"},
     {"de": "Im Preis-Check einen Mod entfernen oder hinzufügen und sehen, was das Item dann wert wäre, etwa bevor "
            "du ein Omen einsetzt.",
      "en": "Remove or add a modifier in the price check and see what the item would be worth, for example before "
            "you use an Omen."}),
)


def news_text(texts, language):
    return texts.get(language) or texts["en" if language == "en" else "de"]


def pill(button, theme, *, primary=False, padx=12, pady=5):
    """A round button of direction B: the main one in the theme's sand with dark type, the others in its blue."""
    if primary:
        fill = theme.primary_color
        ink, hover = mix_color(fill, "#000000", .8), mix_color(fill, "#ffffff", .14)
    else:
        fill, ink, hover = theme.button_color, theme.text, theme.button_hover
    button.configure(fg=ink, activeforeground=ink, takefocus=True)
    return pill_button(button, fill, hover=hover, padx=padx, pady=pady)


def set_pill_text(button, **options):
    """New text on a pill: its capsule follows on <Configure>, which a shorter text alone does not cause."""
    button.configure(**options)
    try:
        button.event_generate("<Configure>")
    except tk.TclError:
        pass


class OnboardingMixin:
    """Methods of StandaloneOverlay, kept apart to keep the HUD module readable."""

    def open_welcome(self, *, on_done=None, startup=False):
        if self.welcome is not None:
            self.welcome.lift()
            self.welcome.focus_force()
            return
        if self.settings_open():
            self.settings.destroy()
        guide = self.current
        layout = guide.layout
        bounds = layout._work_area(layout.x, layout.y, layout.width, layout.height)
        theme = self.theme
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        self.welcome = dialog
        first_use = not self.prefs_path.is_file()
        language = tk.StringVar(dialog, value="hybrid" if first_use else self.language)
        experience = tk.StringVar(dialog, value=self.experience_level)
        mode = tk.StringVar(dialog, value=DEFAULT_GUIDE_MODE if first_use else self.mode)
        focus_detail = self.prefs.get("focus_detail_mode")
        theme_name = tk.StringVar(dialog, value=self.theme_name)
        background = tk.StringVar(dialog, value=self.card_background)
        accent = tk.StringVar(dialog, value=self.card_accents)
        intensity = tk.StringVar(dialog, value=self.color_intensity)
        customize = tk.BooleanVar(dialog, value=False)
        level_visible = tk.BooleanVar(dialog, value=self.level_visible)
        timer_visible = tk.BooleanVar(dialog, value=self.timer_visible)
        current_level = self.state.get("levelCheck", {}).get("characterLevel")
        character = tk.StringVar(dialog, value="existing" if current_level and current_level > 1 else "new")
        character_level = tk.StringVar(dialog, value=str(current_level) if current_level else "")
        level_error = tk.StringVar(dialog)
        preview = None
        after_welcome = on_done

        appearance_vars = (theme_name, background, accent, intensity)
        appearance_choices = {experience.get() == "first_steps": tuple(var.get() for var in appearance_vars)}

        def switch_appearance(level):
            beginner = level == "first_steps"
            if beginner == (experience.get() == "first_steps"):
                return
            appearance_choices[not beginner] = tuple(var.get() for var in appearance_vars)
            if beginner not in appearance_choices:
                name = self._preferred_profile_theme(level)
                defaults = THEME_APPEARANCE[name]
                if beginner:
                    stored_background = self.prefs.get("beginner_card_background")
                    values = defaults
                    if isinstance(stored_background, str) and stored_background in CARD_BACKGROUNDS:
                        values = (stored_background, *defaults[1:])
                else:
                    stored = (self.prefs.get("card_background"), self.prefs.get("card_accents"),
                              self.prefs.get("color_intensity"))
                    entries = (CARD_BACKGROUNDS, CARD_ACCENTS, COLOR_INTENSITY)
                    values = tuple(value if isinstance(value, str) and value in options else default
                                   for value, options, default in zip(stored, entries, defaults))
                appearance_choices[beginner] = (name, *values)
            for var, value in zip(appearance_vars, appearance_choices[beginner]):
                var.set(value)

        def sample():
            return WelcomeSample(language.get(), mode.get(), background.get(), accent.get(),
                                 theme_name.get(), intensity.get(), experience.get(), focus_detail=focus_detail,
                                 level_visible=level_visible.get(), timer_visible=timer_visible.get())

        def preview_zoom():
            return DETAILED_DEFAULT_ZOOM if mode.get() == "basis" and not layout.detailed_zoom_initialized else layout.scale

        dismiss_next = tk.BooleanVar(dialog, value=self.prefs.get("show_welcome_on_start") is not True)
        # A size larger than before (direction B); named fonts, as the round pills need them.
        font = tkfont.Font(root=dialog, family=self.theme_font(), size=11)
        button_font = tkfont.Font(root=dialog, family=self.theme_font(), size=12, weight="bold")
        dialog.onboarding_fonts = (font, button_font)

        def tr(de, en):
            return en if language.get() == "en" else de

        def forget(event):
            if event.widget is dialog:
                self.welcome = None
                if preview is not None:
                    preview.close()
                    if preview.preview_moved and not self.closed:
                        layout.x, layout.y = preview.layout.x, preview.layout.y
                        layout.has_geometry = True
                        layout.save()
                if not self.closed:
                    self._resume_after_welcome(self.after_startup_questions(after_welcome)
                                               if self.prefs.get("welcome_setup_completed") is True else after_welcome)

        dialog.protocol("WM_DELETE_WINDOW", lambda: None)
        dialog.bind("<Escape>", lambda _event: "break")
        dialog.bind("<Destroy>", forget)
        dialog.bind("<Configure>", lambda event: self.current._schedule_targets()
                    if event.widget is dialog and self.current else None)
        dialog.configure(bg=theme.panel, padx=0, pady=0)
        viewport = tk.Canvas(dialog, bg=theme.panel, bd=0, highlightthickness=0)
        viewport.pack(fill="both", expand=True)
        content_padding = layout.px(14)
        content = tk.Frame(viewport, bg=theme.panel, padx=content_padding, pady=13)
        sheet = viewport.create_window(0, 0, window=content, anchor="nw")
        footer = tk.Frame(dialog, bg=theme.panel, padx=18, pady=12)
        footer.pack(fill="x")
        left, top, right, bottom = bounds
        gap = layout.px(20)
        available_width, available_height = right - left, bottom - top
        beside = available_width >= layout.px(1020)
        preview_reserve = layout.px(310) + gap if beside else 0
        width = max(1, min(layout.px(740), available_width - preview_reserve - 2 * gap))
        columns_fit = 3 if width >= layout.px(560) else 2 if width >= layout.px(385) else 1

        welcome_mark = self.brand_mark(layout.px(43))
        title_pad = layout.px(5)
        title = tk.Label(content, bg=theme.panel, fg=theme.text,
                         image=welcome_mark, compound="left", padx=title_pad,
                         font=(self.theme_font(heading=True, fallback=self.brand_family), 18), anchor="w",
                         justify="left", wraplength=max(1, width - 2 * (content_padding + title_pad)
                                                       - welcome_mark.width()))
        title.pack(fill="x", pady=(0, 7))
        headings = {}
        cards = {}
        card_rows = []

        def keep_visible(widget):
            bounds = viewport.bbox(sheet)
            if bounds is None:
                return
            top = widget.winfo_rooty() - content.winfo_rooty()
            bottom = top + widget.winfo_height()
            height = viewport.winfo_height()
            visible_top = viewport.canvasy(0)
            if top < visible_top or bottom > visible_top + height:
                target = min(top, bottom - height) if top >= visible_top else top
                viewport.yview_moveto(max(0, target) / max(1, bounds[3]))

        def two_line_width(title, measure):
            words = title.split()
            return min(max(measure(" ".join(words[:i])), measure(" ".join(words[i:])))
                       for i in range(1, len(words) + 1))

        def group(parent, key, variable, values, *, columns=None):
            heading_font = (self.theme_font(heading=True), 12, "bold")
            heading = tk.Label(parent, bg=theme.panel, fg=theme.text, font=heading_font, anchor="w")
            heading.pack(fill="x", pady=(8, 4))
            headings[key] = heading
            row = tk.Frame(parent, bg=theme.panel)
            row.pack(fill="x")
            columns = min(columns or columns_fit, len(values))
            card_gap, card_padding = layout.px(3), layout.px(12)
            text_inset = card_gap + card_padding + layout.px(6)
            card_font = heading_font
            card_space = width - 2 * content_padding
            if key == "experience":
                card_padding = layout.px(10)
                text_inset = card_gap + card_padding + 2
                button_inset = layout.px(8)
                if columns > 1:
                    title_space = card_space // columns - 2 * text_inset - button_inset
                    for points in (12, 11):
                        card_font = (heading_font[0], points, "bold")
                        measure = tkfont.Font(root=dialog, font=card_font).measure
                        title_width = max(two_line_width(title, measure) for labels in EXPERIENCE_LEVELS.values()
                                          for title in labels[:2])
                        marker_width = measure("✓") + 2 * layout.px(2)
                        if title_width + marker_width <= title_space:
                            break
                    else:
                        columns = 1
                        card_font = heading_font
            wrap = max(1, card_space // columns - 2 * text_inset)
            values = tuple(values)
            for col in range(columns):
                row.columnconfigure(col, weight=1, uniform=key)
            for i, value in enumerate(values):
                # A round grey tile, the chosen one in the theme's blue; no frame (direction B).
                frame = tk.Frame(row, bd=0, highlightthickness=0, padx=card_padding, pady=layout.px(9))
                frame.grid(row=i // columns, column=i % columns, sticky="nsew", padx=card_gap, pady=layout.px(2))
                frame.columnconfigure(0, weight=1)
                def select(value=value):
                    nonlocal focus_detail
                    if key == "experience" and value != variable.get():
                        switch_appearance(value)
                        if value != "first_steps":
                            focus_detail = None
                    variable.set(value)
                    refresh()
                    resize_sheet()
                button = tk.Button(frame, command=select, font=card_font,
                                   anchor="nw", justify="left", wraplength=wrap, padx=0, pady=0,
                                   bd=0, highlightthickness=0, relief="flat", cursor="hand2")
                button.grid(row=0, column=0, sticky="new")
                button.bind("<FocusIn>", lambda event, frame=frame: keep_visible(frame))
                marker = None
                if key == "experience":
                    marker = tk.Label(frame, text="✓", font=card_font, bd=0,
                                      padx=layout.px(2), pady=1, cursor="hand2")
                    marker_width = marker.winfo_reqwidth()
                    frame.columnconfigure(1, minsize=marker_width)
                    button.configure(wraplength=max(1, wrap - marker_width - button_inset))
                    marker.grid(row=0, column=1, sticky="ne")
                    marker.bind("<Button-1>", lambda event, select=select: select())
                body_wrap = max(1, wrap - 4) if marker else wrap
                description = tk.Label(frame, font=font, anchor="nw", justify="left", wraplength=body_wrap,
                                       padx=1, pady=0, cursor="hand2")
                description.grid(row=1, column=0, columnspan=2 if marker else 1,
                                 sticky="new", pady=(layout.px(2 if marker else 4), 0))
                description.bind("<Button-1>", lambda event, select=select: select())
                frame.bind("<Button-1>", lambda event, select=select: select())
                cards[key, value] = (variable, frame, button, description, marker)
            if columns > 1:
                for i in range(0, len(values), columns):
                    card_rows.append([cards[key, value][2] for value in values[i:i + columns]])

        group(content, "language", language, ("de", "hybrid", "en"),
              columns=3 if width >= layout.px(440) else None)
        group(content, "experience", experience, EXPERIENCE_LEVELS, columns=2)
        group(content, "mode", mode, ("focus", "veteran", "basis"),
              columns=3 if width >= layout.px(440) else None)

        def refresh_welcome_display():
            refresh()
            resize_sheet()

        advanced = tk.Frame(content, bg=theme.panel)
        options_visible = tk.BooleanVar(dialog, value=False)
        def toggle_options():
            options_visible.set(not options_visible.get())
            refresh()
            resize_sheet()
            keep_visible(advanced if options_visible.get() else options_button)
        options_button = tk.Button(content, command=toggle_options, anchor="w", font=font,
                                   bg=theme.control, fg=theme.text, activebackground=theme.control,
                                   activeforeground=theme.text, padx=layout.px(12), pady=layout.px(7), bd=0,
                                   highlightthickness=0, relief="flat", cursor="hand2")
        options_button.pack(fill="x", pady=(9, 2))
        group(advanced, "character", character, ("new", "existing"))
        level_panel = tk.Frame(advanced, bg=theme.panel)
        level_label = tk.Label(level_panel, bg=theme.panel, fg=theme.text, font=font)
        level_label.grid(row=0, column=0, sticky="w", padx=(3, 9))
        level_entry = tk.Entry(level_panel, textvariable=character_level, width=6, justify="center", font=font,
                               bg=theme.field_color, fg=theme.text, insertbackground=theme.text,
                               selectbackground=theme.selection_color, selectforeground=theme.selection_text,
                               relief="flat", bd=layout.px(3), highlightthickness=0)
        level_entry.grid(row=0, column=1, sticky="w")
        tk.Label(level_panel, bg=theme.panel, fg=DANGER, font=font, textvariable=level_error,
                 wraplength=width-layout.px(46)).grid(row=2, column=0, columnspan=2, sticky="w", padx=3)
        display_options = tk.Frame(advanced, bg=theme.panel)
        display_options.pack(fill="x", pady=(layout.px(12), 0))
        appearance = tk.Frame(display_options, bg=theme.panel)
        status_options = tk.Frame(display_options, bg=theme.control, padx=layout.px(10), pady=layout.px(6))
        round_corners(status_options, layout.px(CARD_RADIUS), theme.control, theme.panel)
        display_options.columnconfigure(0, weight=1)
        appearance.grid(row=0, column=0, sticky="new")
        if width - 2 * content_padding >= layout.px(600):
            display_options.columnconfigure(1, weight=1)
            status_options.grid(row=0, column=1, sticky="new", padx=(layout.px(12), 0))
        else:
            status_options.grid(row=1, column=0, sticky="ew", pady=(layout.px(8), 0))
        family = self.theme_font()
        SettingsSwitch.configure_style(ttk.Style(dialog), theme, family, layout.px)
        level_switch = SettingsSwitch(status_options, variable=level_visible, language=language, px=layout.px,
                                      command=refresh_welcome_display)
        timer_switch = SettingsSwitch(status_options, variable=timer_visible, language=language, px=layout.px,
                                      command=refresh_welcome_display)
        for switch in (level_switch, timer_switch):
            switch.apply_theme(theme, family)
            switch.pack(fill="x")
        timer_hint = tk.Label(status_options, bg=theme.control, fg=theme.text, font=font, anchor="w", justify="left",
                              wraplength=max(1, min(layout.px(270), width - 2 * content_padding - layout.px(12))),
                              padx=layout.px(2), pady=layout.px(2))
        appearance_summary = tk.Label(appearance, bg=theme.panel, fg=theme.text,
                                      font=(self.theme_font(heading=True), 12, "bold"), anchor="w")
        appearance_summary.pack(fill="x")
        appearance_fields = tk.Frame(appearance, bg=theme.panel)
        appearance_fields.columnconfigure(1, weight=1)

        def toggle_appearance():
            customize.set(not customize.get())
            refresh()
            resize_sheet()
            keep_visible(appearance_fields if customize.get() else appearance_button)

        appearance_button = pill(tk.Button(appearance, command=toggle_appearance, font=font), theme,
                                 padx=layout.px(12), pady=layout.px(4))
        appearance_button.pack(anchor="w", pady=(layout.px(5), 0))
        def scroll_welcome(steps):
            first, last = viewport.yview()
            if (steps < 0 and first > 0) or (steps > 0 and last < 1):
                viewport.yview_scroll(steps, "units")
            return "break"

        choices = []
        for label_text, variable, entries in (
            (("Theme", "Theme"), theme_name, THEMES),
            (("Kachelhintergrund", "Card background"), background, CARD_BACKGROUNDS),
            (("Abschnittsfarben", "Section colors"), accent, CARD_ACCENTS),
            (("Farbstärke", "Color intensity"), intensity, COLOR_INTENSITY),
        ):
            row = len(choices)
            label = tk.Label(appearance_fields, bg=theme.panel, fg=theme.text, font=font,
                             anchor="w", justify="left", wraplength=width // 3)
            label.grid(row=row, column=0, sticky="ew", padx=(0, 10), pady=3)
            box = ttk.Combobox(appearance_fields, style="Guide.TCombobox", state="readonly", width=14, font=font)
            box.grid(row=row, column=1, sticky="ew", pady=3)
            bind_wheel(box, scroll_welcome)
            choices.append((label, label_text, box, variable, entries))

            def choose(event, box=box, variable=variable, entries=entries):
                index = box.current()
                if index < 0:
                    return
                selected = list(entries)[index]
                if variable == background and selected == "off" and background.get() != "off":
                    if not self._confirm_cards_off(dialog):
                        box.current(list(entries).index(background.get()))
                        return
                if variable == theme_name and selected != theme_name.get():
                    default_background, default_accents, default_intensity = THEME_APPEARANCE[selected]
                    if default_background == "off" and background.get() != "off" and not self._confirm_cards_off(dialog):
                        box.current(list(entries).index(theme_name.get()))
                        return
                    background.set(default_background)
                    accent.set(default_accents)
                    intensity.set(default_intensity)
                variable.set(selected)
                refresh()

            box.bind("<<ComboboxSelected>>", choose)
        checkbox = tk.Checkbutton(footer, variable=dismiss_next, bg=theme.panel, fg=theme.text,
                                  activebackground=theme.panel, activeforeground=theme.text,
                                  selectcolor=theme.control, font=font, anchor="w", bd=0, highlightthickness=0)
        checkbox.pack(side="left")

        def save():
            nonlocal after_welcome
            level = None
            if character.get() == "existing":
                raw = character_level.get().strip()
                if not (1 <= len(raw) <= 3 and raw.isdecimal() and 1 <= int(raw) <= 100):
                    level_error.set(tr("Gib ein ganzes Level von 1 bis 100 ein.", "Enter a whole level from 1 to 100."))
                    level_entry.focus_set()
                    return
                level = int(raw)
            new_mode = mode.get()
            changed_mode = False
            beginner = experience.get() == "first_steps"
            display_prefs = {"beginner_theme": theme_name.get(), "beginner_card_background": background.get()} if beginner else {
                "theme": theme_name.get(), "card_background": background.get(), "card_accents": accent.get(),
                "color_intensity": intensity.get(), "focus_detail_mode": focus_detail,
            }
            try:
                old_mode = server.load_guide_mode()
                if new_mode != old_mode:
                    server.save_guide_mode(new_mode)
                    changed_mode = True
                self.save_preferences(language=language.get(), experience_level=experience.get(),
                                      experience_unlock=UNLOCK_MARK, show_welcome_on_start=not dismiss_next.get(),
                                      welcome_setup_completed=True,
                                      level_visible=level_visible.get(), timer=timer_visible.get(),
                                      **display_prefs)
            except (OSError, ValueError) as error:
                if changed_mode:
                    try:
                        server.save_guide_mode(old_mode)
                    except (OSError, ValueError):
                        logging.exception("Ansichtsmodus konnte nicht zurückgesetzt werden.")
                self.inform(title.cget("text"), str(error), parent=dialog)
                return
            self.language = language.get()
            self.timer_visible = timer_visible.get()
            if not self.timer_visible:
                self.speedrun_details_open = False
            self.mode = new_mode
            self.apply_experience(experience.get())
            self._initialize_detailed_zoom()
            if level != self.state.get("levelCheck", {}).get("manualLevel"):
                server.set_manual_character_level(level)
            self.sync_state()
            self.current.apply_theme()
            if beginner:
                anchor = (dialog.winfo_x(), dialog.winfo_y(), dialog.winfo_width(), dialog.winfo_height())
                done = self._finish_startup_after_tutorial if startup else on_done
                after_welcome = lambda: self.open_tutorial(on_done=done, startup=startup, anchor=anchor)
            dialog.destroy()

        # The one main button of the page, in the theme's sand.
        confirm = pill(tk.Button(footer, command=save, font=button_font), theme, primary=True,
                       padx=layout.px(18), pady=layout.px(6))
        confirm.pack(side="right")
        confirm.bind("<Return>", lambda _event: confirm.invoke() or "break")
        level_entry.bind("<Return>", lambda event: save())
        arrows = ScrollArrows(viewport, viewport, theme.control, theme.text)
        viewport.configure(yscrollcommand=arrows.extent)
        bind_wheel(dialog, scroll_welcome)
        def refresh():
            title.configure(text=tr(f"Willkommen bei {APP_NAME}", f"Welcome to {APP_NAME}"))
            dialog.title(APP_NAME)
            headings["language"].configure(text="Sprache wählen · Choose your language")
            headings["experience"].configure(text=tr("Was kennst du schon aus Path of Exile 2?",
                                                     "What are you familiar with in Path of Exile 2?"))
            beginner = experience.get() == "first_steps"
            headings["mode"].configure(text=tr("Kampagnenansicht", "Campaign view"))
            headings["character"].configure(text=tr("Mit welchem Charakter spielst du?", "Which character are you playing?"))
            level_label.configure(text=tr("Aktuelles Level", "Current level"))
            level_error.set("")
            if character.get() == "existing":
                level_panel.pack(fill="x", pady=(5, 0), before=display_options)
            else:
                level_panel.pack_forget()
            if options_visible.get():
                advanced.pack(fill="x")
                options_button.configure(text=tr("Charakter und Anzeige", "Character and display"))
            else:
                advanced.pack_forget()
                options_button.configure(text=tr("Charakter und Anzeige anpassen", "Customize character and display"))
            # A round grey fold with the chevron disc of direction B instead of "▸ Title".
            fold_chevron(options_button, options_visible.get(), theme.text, ground=theme.control,
                         gap=layout.px(8))
            round_corners(options_button, layout.px(CARD_RADIUS), theme.control, theme.panel,
                          lit=mix_color(theme.control, theme.text, .06))
            level_switch.button.configure(text=tr("Level und XP-Ausbeute anzeigen", "Show level and XP efficiency"))
            timer_switch.button.configure(text=tr("Speedrun-Timer anzeigen", "Show speedrun timer"))
            can_time = experience_allows(experience.get(), "timers")
            timer_switch.state(("!disabled",) if can_time else ("disabled",))
            if can_time:
                timer_hint.pack_forget()
            else:
                timer_hint.configure(text=tr("Verfügbar ab dem dritten Profil.", "Available from the third profile."))
                timer_hint.pack(fill="x")
            labels = {
                ("character", "new"): (tr("Neuer Charakter", "New character"),
                                        tr("Du stehst am Anfang der Kampagne.", "You’re starting the campaign.")),
                ("character", "existing"): (tr("Bestehender Charakter", "Existing character"),
                                             tr("Du spielst schon einen hochstufigen Charakter? Gib dein Level ein.",
                                                "Already playing a high-level character? Enter your level.")),
                ("language", "de"): ("Deutsch", "Deutsche Texte und Spielbegriffe."),
                ("language", "en"): ("English", "English text and game terms."),
                ("language", "hybrid"): ("Hybrid", "Deutsche Texte, englische Spielbegriffe."),
            }
            mode_descriptions = {
                "focus": ("Führt dich Schritt für Schritt durch die Akte 1–4.",
                          "Guides you step by step through Acts 1–4."),
                "veteran": ("Zeigt eine kurze Checkliste für das Gebiet.", "Shows a short area checklist."),
                "basis": ("Zeigt Aufgaben und Hinweise mit Erklärungen.", "Shows tasks and tips with explanations."),
            }
            labels.update({("mode", value): (tr(*MODE_LABELS[value]), tr(*description))
                           for value, description in mode_descriptions.items()})
            profiles = {
                "first_steps": ("Kampagnenroute, Gebietsauswahl und Tipps.", "Campaign route, area selection and tips."),
                "campaign": ("Dazu Builds, Boss-Guides, Lexikon und Atlas.", "Adds builds, boss guides, the lexicon and Atlas."),
                "maps": ("Dazu weitere Werkzeuge fürs Endgame.", "Adds more endgame tools."),
                "experimental": ("Experimentelle Funktionen und Optionen.", "Experimental features and options."),
            }
            labels.update({("experience", value): (tr(*profile[:2]), tr(*profiles[value]))
                           for value, profile in EXPERIENCE_LEVELS.items()})
            for key, (variable, frame, button, description, marker) in cards.items():
                selected = variable.get() == key[1]
                shade = theme.active if selected else theme.control
                frame.configure(bg=shade)
                button.configure(text=("✓ " if selected and marker is None else "") + labels[key][0],
                                 bg=shade, fg=theme.text, activebackground=shade, activeforeground=theme.text)
                if marker is not None:
                    marker.configure(text="✓" if selected else "", bg=shade, fg=theme.text)
                description.configure(text=labels[key][1], bg=shade,
                                      fg=theme.text if selected else mix_color(theme.text, shade, .2))
                round_corners(frame, layout.px(CARD_RADIUS), shade, theme.panel)
            for row in card_rows:
                height = max(button.winfo_reqheight() for button in row)
                for button in row:
                    button.master.rowconfigure(0, minsize=height)
            appearance_summary.configure(text=theme_label(theme_name.get(), language.get()))
            set_pill_text(appearance_button,
                          text=tr("Theme-Optionen schließen", "Hide theme options") if customize.get()
                          else tr("Theme wählen", "Choose theme") if beginner
                          else tr("Theme anpassen", "Customize theme"))
            if customize.get():
                appearance_fields.pack(fill="x", pady=(6, 0))
            else:
                appearance_fields.pack_forget()
            for label, texts, box, variable, entries in choices:
                if beginner and variable != theme_name:
                    label.grid_remove()
                    box.grid_remove()
                    continue
                label.grid()
                box.grid()
                label.configure(text=tr(*texts))
                box.configure(values=[theme_label(name, language.get()) for name in entries] if variable == theme_name
                              else [tr(*pair) for pair in entries.values()])
                box.current(list(entries).index(variable.get()))
            checkbox.configure(text=tr("Beim nächsten Start nicht mehr anzeigen", "Don't show again at startup"))
            set_pill_text(confirm, text="Tutorial" if beginner
                          else tr("Losspielen", "Start playing") if on_done is not None
                          else tr("Speichern", "Save"))
            if preview is not None:
                previous_theme = preview.theme
                previous_experience = preview.welcome_sample.experience_level
                preview.welcome_sample = sample()
                if preview.layout.scale != preview_zoom():
                    preview.layout.scale = preview_zoom()
                    preview.layout._resize_fonts()
                if preview.theme != previous_theme or previous_experience != experience.get():
                    preview.apply_theme()
                else:
                    preview._draw_header()
                    preview.update(self.state, force=True)

        viewport.itemconfigure(sheet, width=width)
        refresh()
        dialog.update_idletasks()
        preview_height = min(layout.px(525), available_height - 2 * gap) if beside else (
            min(layout.px(260), available_height // 4))
        reserved = 0 if beside else preview_height + gap
        max_height = available_height - footer.winfo_reqheight() - layout.px(85) - reserved
        height = min(content.winfo_reqheight(), max_height)
        viewport.configure(width=width, height=max(1, height))
        def update_region(event=None):
            box = viewport.bbox(sheet)
            if box:
                extra = arrows.winfo_reqheight() + 4 if box[3] > viewport.winfo_height() else 0
                viewport.configure(scrollregion=(0, 0, box[2], max(viewport.winfo_height(), box[3] + extra)))
                if not extra:
                    viewport.yview_moveto(0)
        def resize_sheet():
            dialog.update_idletasks()
            x, y = window_origin(dialog)
            work_left, work_top, work_right, work_bottom = layout._work_area(x, y, dialog.winfo_width(),
                                                                             dialog.winfo_height())
            limit = max_height + work_bottom - work_top - available_height
            viewport.configure(height=max(1, min(content.winfo_reqheight(), limit)))
            dialog.update_idletasks()
            y = max(work_top + gap, min(y, work_bottom - gap - dialog.winfo_reqheight() - reserved))
            place_window(dialog, x, y)
            if not beside and preview is not None and not preview.preview_moved and not preview.layout.gesture:
                sample_x = min(max(x + (dialog.winfo_width() - preview_width) // 2, work_left),
                               work_right - preview_width)
                preview.layout.place(sample_x, y + dialog.winfo_reqheight() + gap, preview_width, preview_height)
        content.bind("<Configure>", update_region)
        viewport.bind("<Configure>", update_region)
        dialog.update_idletasks()
        guide.leave()
        self._refresh_speedrun_hud()
        preview = self.guide_type(self, welcome_sample=sample())
        preview.layout.dpi = layout.dpi
        preview.layout.scale = preview_zoom()
        preview.layout._resize_fonts()
        for button in (*preview.tabs.values(), preview.eye_button,
                       preview.lock_button, preview.options_button, preview.speedrun_clock):
            button.configure(state="disabled", disabledforeground=button.cget("fg"), cursor="arrow")
        dialog_width, dialog_height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
        preview_width = min(layout.width, preview.layout._width_limit(left, right, bottom - top),
                            available_width - dialog_width - 3 * gap if beside else available_width - 2 * gap)
        if beside:
            preview_x = left + (available_width - preview_width - gap - dialog_width) // 2
            dialog_x = preview_x + preview_width + gap
            dialog_y = top + (available_height - dialog_height) // 2
            preview_y = max(top + gap, min(dialog_y, bottom - preview_height - gap))
        else:
            dialog_x = left + (available_width - dialog_width) // 2
            preview_x = left + (available_width - preview_width) // 2
            dialog_y = top + (available_height - dialog_height - preview_height - gap) // 2
            preview_y = dialog_y + dialog_height + gap
        preview.window.deiconify()
        preview.window.update_idletasks()
        preview.layout.place(preview_x, preview_y, preview_width, preview_height)
        preview.set_click_mode(False)
        preview.window.update_idletasks()
        preview.apply_theme()
        dialog.geometry(f"+{dialog_x}+{dialog_y}")
        dialog.deiconify()
        if self.native:
            dialog.update_idletasks()
            self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.lift()
        confirm.focus_set()

    def configured_sample(self, *, fixed_size=False):
        """Preview the HUD exactly as it is configured, as the welcome page showed it before saving."""
        return WelcomeSample(self.language, self.mode, self.card_background, self.card_accents, self.theme_name,
                             self.color_intensity, self.experience_level, fixed_size=fixed_size,
                             focus_detail=self.prefs.get("focus_detail_mode"), level_visible=self.level_visible,
                             timer_visible=self.timer_visible)

    def _resume_after_welcome(self, on_done):
        if self.visible:
            self._sync_hub_content(server.get_location_status())
            self._sync_hud_visibility()
        if on_done is not None:
            self.root.after_idle(on_done)

    def open_tutorial(self, *, on_done=None, startup=False, anchor=None):
        self._open_pages("tutorial", on_done=on_done, startup=startup, anchor=anchor)

    def open_news(self, *, on_done=None, startup=False, anchor=None, pages=NEWS_PAGES):
        """What changed since the last update (Fabi, 18.12.2026): once after a new version, and from the tutorial and
        the options. pages picks some of NEWS_PAGES: ("price",) alone is the note on the price check key."""
        self._open_pages("news", on_done=on_done, startup=startup, anchor=anchor, news=tuple(pages))

    def _open_pages(self, kind, *, on_done=None, startup=False, anchor=None, news=()):
        """The tutorial or the news: pages in one window, the tutorial's with a live HUD preview beside it."""
        if self.closed:
            return
        if self.welcome is not None:
            self.welcome.lift()
            self.welcome.focus_force()
            return
        if self.settings_open():
            # The options open again on the page they showed (StandaloneOverlay.open_settings).
            self.settings_resume_page = self.settings.current_page()
            self.settings.destroy()
            if on_done is None:
                on_done = self.open_settings
        tutorial = kind == "tutorial"
        guide = self.current
        layout, theme = guide.layout, self.theme
        left, top, right, bottom = layout._work_area(*(anchor or (layout.x, layout.y, layout.width, layout.height)))
        work_width, work_height = right - left, bottom - top
        dpi = (self.native.dpi_for_window(self.native.hwnd(guide.window)) if self.native else 0) or layout.dpi
        dpi_scale = dpi / 96
        side_by_side = work_width >= 1010 * dpi_scale
        scale = min(dpi_scale, work_width / 570, work_height / (540 if side_by_side else 960))

        def px(value):
            return max(1, round(value * scale))

        english = self.language == "en"

        def tr(de, en):
            return en if english else de

        dialog = tk.Toplevel(self.root, bg=theme.panel)
        dialog.withdraw()
        dialog.title(f"{APP_NAME} · Tutorial" if tutorial
                     else f"{APP_NAME} · {tr('Neu seit dem letzten Update', 'New since the last update')}")
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        self.welcome = dialog
        self._sync_hud_visibility()
        panel = tk.Frame(dialog, bg=theme.panel, padx=px(24), pady=px(20))
        panel.pack(fill="both", expand=True)
        # A size larger than before (direction B); named fonts, as the round pills need them.
        heading_font = tkfont.Font(root=dialog, family=self.theme_font(heading=True), size=-px(25), weight="bold")
        label_font = tkfont.Font(root=dialog, family=self.theme_font(), size=-px(15), weight="bold")
        body_font = tkfont.Font(root=dialog, family=self.theme_font(), size=-px(15))
        dialog.onboarding_fonts = (heading_font, label_font, body_font)
        muted = mix_color(theme.text, theme.panel, .24)
        width = px(500)
        radius = px(CARD_RADIUS)
        preview = None
        tk.Frame(panel, width=width, height=1, bg=theme.panel).pack(fill="x")
        progress = tk.Label(panel, bg=theme.panel, fg=muted, font=label_font, anchor="w")
        heading = tk.Label(panel, bg=theme.panel, fg=theme.text, font=heading_font,
                           anchor="w", justify="left", wraplength=width, padx=0, pady=0)
        heading.pack(fill="x", pady=(0, px(12)))
        content = tk.Frame(panel, bg=theme.panel)
        content.pack(fill="x")
        footer = tk.Frame(panel, bg=theme.panel)
        footer.pack(side="bottom", fill="x", pady=(px(18), 0))

        def button(parent, *, primary=False, text="", command=None):
            control = pill(tk.Button(parent, text=text, command=command, font=label_font), theme, primary=primary,
                           padx=px(14), pady=px(6))
            control.bind("<Return>", lambda _event: control.invoke() or "break")
            return control

        back = button(footer)
        skip = button(footer)
        advance = button(footer, primary=True)
        step = 0
        beginner = self.experience_level == "first_steps"
        campaign_step = 2 if beginner else 0
        settings_canvas = None
        dialog_position = None
        manually_moved = False
        preview_job = None
        # The window of the price check view on its step, beside the window like the HUD preview.
        example = None

        def show_preview(x, y, preview_width, preview_height):
            nonlocal preview
            if preview is None:
                preview = self.guide_type(self, welcome_sample=self.configured_sample(fixed_size=True))
                preview.layout.dpi = dpi
                preview.layout.scale = max(1, round(layout.scale * scale / dpi_scale))
                preview.layout._resize_fonts()
                # Fit the sample beside the tutorial even on monitors with a narrow in-game HUD limit.
                preview.layout.unrestricted_preview = True
                preview.window.protocol("WM_DELETE_WINDOW", lambda: None)
            was_hidden = preview.window.state() == "withdrawn"
            if was_hidden:
                preview.window.geometry(f"{preview_width}x{preview_height}+{x}+{y}")
                preview.window.deiconify()
                preview.window.update_idletasks()
            preview.layout.place(x, y, preview_width, preview_height)
            if was_hidden:
                if self.native:
                    self.native.set_click_mode(preview.window, True, no_activate=True)
                preview.apply_theme()

        def has_preview():
            return tutorial and campaign_step <= step < campaign_step + 3

        def place_preview(x, y, window_width, window_height, bounds):
            work_left, work_top, work_right, work_bottom = bounds
            gap = px(10)
            preview_width, preview_height = px(432), px(386)
            before, after = x - work_left - gap, work_right - x - window_width - gap
            above, below = y - work_top - gap, work_bottom - y - window_height - gap
            horizontal, vertical = max(before, after), max(above, below)
            if horizontal * preview_height >= vertical * preview_width:
                preview_width = max(1, min(preview_width, horizontal))
                preview_x = x + window_width + gap if after >= before else x - preview_width - gap
                preview_y = max(work_top, min(y + (window_height - preview_height) // 2, work_bottom - preview_height))
            else:
                preview_height = max(1, min(preview_height, vertical))
                preview_x = max(work_left, min(x + (window_width - preview_width) // 2, work_right - preview_width))
                preview_y = y + window_height + gap if below >= above else y - preview_height - gap
            show_preview(preview_x, preview_y, preview_width, preview_height)
            preview.window.lower(dialog)

        def has_example():
            return example is not None and example.window.winfo_exists()

        def place_example(x, y, window_width, window_height, bounds):
            work_left, work_top, work_right, work_bottom = bounds
            gap = px(16)
            before, after = x - work_left - gap, work_right - x - window_width - gap
            example_width, example_height = example.fit(max(before, after) - gap)
            example_height = min(example_height, work_bottom - work_top - px(40))
            if after >= example_width or after >= before:
                example_x = max(work_left, min(x + window_width + gap, work_right - example_width))
            else:
                example_x = max(work_left, x - gap - example_width)
            example_y = max(work_top, min(y + (window_height - example_height) // 2,
                                          work_bottom - example_height - px(32)))
            example.place(example_x, example_y, example_width, example_height)

        def has_companion():
            return has_preview() or has_example()

        def place_companion(x, y, window_width, window_height, bounds):
            if has_preview():
                place_preview(x, y, window_width, window_height, bounds)
            elif has_example():
                place_example(x, y, window_width, window_height, bounds)

        def dialog_rect():
            # Where geometry() keeps it: KWin under Wayland reports the window below its title bar.
            return (*window_origin(dialog), dialog.winfo_width(), dialog.winfo_height())

        def sync_preview():
            nonlocal preview_job, manually_moved
            preview_job = None
            x, y, w, h = dialog_rect()
            if has_companion() and (x, y) != dialog_position:
                manually_moved = True
                place_companion(x, y, w, h, layout._work_area(x, y, w, h))

        def queue_preview(event):
            nonlocal preview_job
            if event.widget is dialog and has_companion() and window_origin(dialog) != dialog_position:
                if preview_job is not None:
                    dialog.after_cancel(preview_job)
                preview_job = dialog.after(70, sync_preview)

        def place_dialog():
            nonlocal dialog_position, manually_moved
            dialog.update_idletasks()
            window_width = dialog.winfo_reqwidth()
            window_height = max(dialog.winfo_reqheight(), px(386))
            visible = dialog.state() != "withdrawn"
            current_x, current_y, current_width, current_height = dialog_rect()
            if visible and dialog_position is not None and dialog_position != (current_x, current_y):
                manually_moved = True
            if manually_moved:
                bounds = layout._work_area(current_x, current_y, current_width, current_height)
                work_left, work_top, work_right, work_bottom = bounds
                x = max(work_left, min(current_x, work_right - window_width))
                y = max(work_top, min(current_y, work_bottom - window_height - px(32)))
                if has_companion():
                    place_companion(x, y, window_width, window_height, bounds)
            else:
                x = (left + right - window_width) // 2
                y = (top + bottom - window_height) // 2
                if has_preview():
                    preview_width, preview_height = px(432), px(386)
                    gap = px(22)
                    if side_by_side:
                        x = left + (work_width - window_width - preview_width - gap) // 2
                        preview_x = x + window_width + gap
                        preview_y = y + (window_height - preview_height) // 2
                    else:
                        preview_x = left + (work_width - preview_width) // 2
                        preview_y = top + (work_height - window_height - preview_height - gap - px(32)) // 2
                        y = preview_y + preview_height + gap
                    if visible:
                        show_preview(preview_x, preview_y, preview_width, preview_height)
                elif has_example():
                    gap = px(22)
                    # Room for the widest view: choosing another one leaves the window where it stands.
                    reserved = min(example.widest, max(work_width - window_width - 3 * gap, px(380)))
                    x = left + max(0, (work_width - window_width - gap - reserved) // 2)
                    if visible:
                        place_example(x, y, window_width, window_height, (left, top, right, bottom))
            if not has_preview() and preview is not None and preview.window.state() != "withdrawn":
                preview.layout.finish(persist=False)
                preview.leave()
            dialog_position = x, y
            place_window(dialog, x, y, window_width, window_height)

        def finish():
            dialog.destroy()

        def open_game_shortcuts():
            nonlocal on_done
            if on_done == self.open_settings:
                on_done = None
            finish()
            self.root.after_idle(lambda: self.open_lookup("shortcuts", subcategory="game"))

        def open_news_next():
            """The news from the tutorial's last page; what followed the tutorial follows the news."""
            nonlocal on_done
            then, spot = on_done, dialog_rect()
            on_done = lambda: self.open_news(on_done=then, startup=startup, anchor=spot)
            finish()

        def close(event):
            if event.widget is dialog:
                if preview_job is not None:
                    dialog.after_cancel(preview_job)
                if preview is not None:
                    preview.close()
                self.welcome = None
                if not self.closed:
                    seen = {}
                    if "highlights" in news:
                        seen["news_seen_version"] = VERSION
                    if "price" in news and self.keys.get(ITEM_CHECK_ACTION):
                        seen["item_check_intro_seen"] = True
                    if seen:
                        self.save_preferences(**seen)
                    self._resume_after_welcome(on_done)

        def shortcut(action):
            return self.keys.get(action) or tr("nicht belegt", "unassigned")

        full_lookup = self.allows("campaign_tools")
        tabs = [
            ("lookup", tr("Nachschlagen", "Lookup"),
             tr("Finde Gegenstände, Mechaniken, Guides und mehr. Tags wie #support filtern die Suche nach Themen.",
                "Find items, mechanics, guides, and more. Tags like #support narrow the search by topic.") if full_lookup else
             tr("Finde Gebiete, Gegenstände und Kampagnentipps. Tags wie #support grenzen die Suche ein.",
                "Find areas, items, and campaign tips. Tags like #support narrow the search.")),
        ]
        if guide.section_available("build"):
            tabs.append(("build", tr("Build-Guide", "Build guide"),
                         tr("Sieh dir den ausgewählten Build und seine Empfehlungen an.",
                            "See the selected build and its recommendations.")))
        if guide.section_available("endgame"):
            tabs.append(("endgame", "Endgame", tr("Öffne den Atlas und die Werkzeuge fürs Endgame.",
                                                 "Open the Atlas and endgame tools.")))
        if not full_lookup:
            tabs.insert(0, ("quest", tr("Gebiet", "Area"),
                            tr("Zeigt, was im aktuellen Gebiet wichtig ist: in der Kampagne das Gebiet, im Endgame die Map.",
                               "Shows what matters where you are: a campaign area or an endgame map.")))

        if self.mode == "focus":
            campaign_rows = (
                ("quest", tr("Aktuelles Ziel", "Current objective"),
                 tr("Die Ansicht „Intelligent“ zeigt dir in Akt 1–4 das aktuelle Ziel.",
                    "The Intelligent view shows your current objective in Acts 1–4.")),
                ("checkbox", tr("Erledigt", "Done"),
                 tr("Hake das Ziel ab, um den nächsten Schritt zu sehen.",
                    "Check off the objective to see the next step.")),
                ("detailed", "Route",
                 tr("Kacheln wie Route öffnen zusätzliche Informationen und Tipps zum Gebiet.",
                    "Tiles like Route open extra information and tips for the area.")),
            )
        else:
            overview = (tr("Du siehst kurze Aufgaben und Hinweise für das Gebiet.",
                           "See a short list of tasks and tips for the area.") if self.mode == "veteran" else
                        tr("Du siehst die Aufgaben und Hinweise des Gebiets mit ihren Erklärungen.",
                           "See the area's tasks and tips with their explanations."))
            campaign_rows = (
                ("detailed", tr(*MODE_LABELS[self.mode]), overview),
                ("checkbox", tr("Checkliste", "Checklist"),
                 tr("Hake erledigte Aufgaben ab. Mit einem Klick auf den Titel klappst du einen Abschnitt ein oder aus.",
                    "Check off finished tasks. Click a section title to collapse or expand it.")),
                ("quest", tr("In Städten", "In towns"),
                 tr("Die Jetzt-Kachel zeigt dir die nächste Aufgabe. Darunter findest du die Abschnitte deiner Ansicht.",
                    "The Now card shows your next objective. Your view's sections appear below it.")),
            )

        def card(icon, label, description, art=None):
            """One point of a page as a round grey tile: its picture in a dark disc, white title, muted text."""
            surface = theme.control
            tile = tk.Frame(content, bg=surface)
            tile.pack(fill="x", pady=(0, px(6)))
            tile.columnconfigure(1, weight=1)
            picture = tk.Label(tile, bg=surface, bd=0)
            picture.image = disc_icon(picture, px(38), art=art, glyph=icon, color=theme.text,
                                      ground=mix_color(surface, "#000000", .35))
            picture.configure(image=picture.image)
            picture.grid(row=0, column=0, rowspan=2, padx=px(12), pady=px(10))
            tk.Label(tile, text=label, bg=surface, fg=theme.text, font=label_font,
                     anchor="w", padx=0, pady=0).grid(row=0, column=1, sticky="ew", pady=(px(10), 0))
            tk.Label(tile, text=description, bg=surface, fg=muted, font=body_font, padx=0, pady=0,
                     anchor="w", justify="left", wraplength=width - px(76)).grid(
                         row=1, column=1, sticky="ew", padx=(0, px(12)), pady=(px(2), px(10)))
            round_corners(tile, radius, surface, theme.panel)
            return tile

        def close_example():
            nonlocal example
            if has_example():
                example.window.destroy()
            example = None

        def show_example(view, *, place=True):
            """The price check in `view`, with an example ring, beside the window."""
            from poe2_price_view_examples import open_example
            from poe2_price_views import FULL_VIEW

            nonlocal example
            close_example()
            example = open_example(dialog, theme, self.language, px, self, view,
                                   on_detailed=lambda: show_example(FULL_VIEW))
            if place:
                place_dialog()

        def price_view_page():
            # 18.12.2026 (Fabi): no choice here for now. The page shows the standard view, which the price check
            # calls "Intelligent", and leaves the player's saved view alone.
            from poe2_experience import PRICE_VIEW

            def text(value, **options):
                label = tk.Label(content, text=value, bg=theme.panel, fg=theme.text, font=body_font, anchor="nw",
                                 justify="left", wraplength=width, padx=0, pady=0)
                label.configure(**options)
                return label

            key = self.keys.get(ITEM_CHECK_ACTION)
            hotkey = display_hotkey(key, english) if key else ""
            text(tr(f"Fahre im Spiel mit der Maus über ein Item und drück {hotkey}. Das Runbook öffnet „Item prüfen“ "
                    "mit passenden Angeboten aus dem offiziellen Trade.",
                    f"In game, hover over an item and press {hotkey}. Runbook opens “Check item” with matching "
                    "listings from the official trade site.") if key else
                 tr("„Item prüfen“ zeigt den Preis eines Items mit passenden Angeboten aus dem offiziellen Trade.",
                    "“Check item” shows an item's price with matching listings from the official trade "
                    "site.")).pack(fill="x", pady=(0, px(12)))
            text(tr(f"Standard ist die Ansicht „{STANDARD_VIEW_NAME}“: ein Verkaufsvorschlag in einem Satz, "
                    "Angebote und Suche sind eingeklappt. Daneben siehst du sie mit einem Beispiel.",
                    f"The standard view is “{STANDARD_VIEW_NAME}”: a selling suggestion in one sentence, with "
                    "listings and search folded. An example shows beside this one.")).pack(fill="x")
            show_example(PRICE_VIEW, place=False)

        def news_page():
            for art, glyph, title, text in NEWS_POINTS:
                card(glyph, news_text(title, self.language), news_text(text, self.language), art=art)

        def beginner_intro_page():
            def paragraph(text):
                tk.Label(content, text=text, bg=theme.panel, fg=theme.text, font=body_font, anchor="w", justify="left",
                         wraplength=width, padx=0, pady=0).pack(fill="x", pady=(0, px(10)))

            paragraph(tr("Mach dich mit der Steuerung vertraut, folge den ersten Aufgaben und probiere Fertigkeiten aus, "
                         "bis du eine findest, die dir Spaß macht.",
                         "Get comfortable with the controls, follow the first quests, and try different skills "
                         "until you find one you enjoy."))
            paragraph(tr("Wenn du auf der Website anfangen möchtest, nimm den Wegweiser. Lass unbekannte Menüs und "
                         "Erklärungen auf der Website und im Runbook erst mal liegen. Du kannst darauf zurückkommen, "
                         "wenn du sie brauchst.",
                         "If you'd like to start on the website, open the site guide. Skip unfamiliar menus and "
                         "explanations on the site and in the Runbook until you need them."))
            # A web button of direction B: the theme's blue, no frame.
            link = button(content, text=tr("Buildschmiede-Wegweiser ↗", "Buildschmiede Site Guide ↗"),
                          command=lambda: webbrowser.open(f"{BRAND_URL}wegweiser/?sprache={self.language}"))
            link.pack(anchor="w", pady=(0, px(12)))
            paragraph(tr("Wenn du merkst, dass du Hilfe brauchst, nutze gern einen Guide. Gerade beim ersten Charakter "
                         "ist es völlig in Ordnung, ohne Guide, Website und Runbook zu spielen. Wenn dir vieles noch "
                         "fremd ist, genieß einfach das Spiel und seine schöne Kampagne.",
                         "Use a guide whenever you feel like you could use some help. For your first character, it's "
                         "perfectly fine to play without a guide, the website, or the Runbook. If it all feels unfamiliar, "
                         "take your time and enjoy the game and its campaign."))

        def game_settings_page():
            panel_height = px(360)
            viewer = tk.Frame(content, bg=theme.panel, height=panel_height)
            viewer.pack(fill="x")
            viewer.grid_propagate(False)
            viewer.columnconfigure(0, weight=1)
            viewport = tk.Canvas(viewer, bg=theme.panel, bd=0, highlightthickness=0,
                                 width=1, height=1)
            viewport.grid(row=0, column=0, sticky="ew")
            note = tk.Label(viewer, bg=theme.panel, fg=muted, font=body_font, width=1, wraplength=width,
                            anchor="w", justify="left", padx=0, pady=0,
                            text=tr("Diese Übersicht zeigt nur Einstellungen, für die wir einen bestimmten Wert oder "
                                    "eine Änderung empfehlen. Weitere Optionen findest du im Spiel.",
                                    "This list only shows settings where we recommend a specific value or change. "
                                    "You'll find the other options in the game."))
            note_gap = px(10)
            note.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(note_gap, 0))
            style = ttk.Style(dialog)
            style_name = "Tutorial.Vertical.TScrollbar"
            style.layout(style_name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": True, "sticky": "nswe"}),
            ]})])
            track = theme.control
            thumb = mix_color(theme.text, track, .42)
            style.configure(style_name, troughcolor=track, bordercolor=track, background=thumb,
                            lightcolor=thumb, darkcolor=thumb, borderwidth=0,
                            arrowsize=px(8), gripsize=0, sliderlength=px(18))
            style.map(style_name, background=[("active", theme.text)])
            scrollbar = AutoHideScrollbar(viewer, orient="vertical", command=viewport.yview, style=style_name)
            scrollbar.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))
            viewer.columnconfigure(1, minsize=scrollbar.winfo_reqwidth() + px(4))
            viewport.configure(yscrollcommand=scrollbar.set)
            sheet = tk.Frame(viewport, bg=theme.panel)
            item = viewport.create_window(0, 0, window=sheet, anchor="nw")

            def fit_menu(_event=None):
                bounds = viewport.bbox(item)
                if bounds is None:
                    return
                max_height = max(1, panel_height - note_gap - note.winfo_reqheight())
                menu_height = max(1, min(max_height, bounds[3]))
                if viewport.winfo_reqheight() != menu_height:
                    viewport.configure(height=menu_height)
                viewport.configure(scrollregion=(0, 0, bounds[2], max(bounds[3], viewport.winfo_height())))
                if bounds[3] <= viewport.winfo_height():
                    viewport.yview_moveto(0)

            def resize_menu(event):
                viewport.itemconfigure(item, width=event.width)
                fit_menu()

            viewport.bind("<Configure>", resize_menu)
            sheet.bind("<Configure>", fit_menu)

            def font(points, weight="normal"):
                return (self.theme_font(), -px(points * 4 / 3), weight)

            render_settings_panel(sheet, self.language, theme, px, font, on_navigate=lambda: viewport.yview_moveto(0))
            return viewport

        if tutorial:
            # The price check views moved to the news since the last update (Fabi, 18.12.2026).
            steps = (
                (tr("Kampagnenansichten", "Campaign views"), (
                    *campaign_rows,
                    ("settings", tr("Kampagnenansicht", "Campaign view"),
                     tr("Unter Optionen → Kampagne wählst du jederzeit zwischen Intelligent, Kompakt und Ausführlich.",
                        "In Options → Campaign, choose Intelligent, Compact, or Detailed at any time.")),
                )),
                (tr("Was steckt in den Reitern?", "What is in each tab?"), tabs),
                (tr("Die Spielansicht bedienen", "Control the in-game view"), (
                    ("settings", tr("Optionen", "Options"),
                     tr("Am Zahnrad neben dem Logo passt du Größe, Transparenz und weitere Einstellungen an.",
                        "Use the gear next to the logo to adjust size, opacity, and other settings.")),
                    ("eye", tr("Runbook einklappen", "Collapse Runbook"),
                     tr("Mit dem Auge klappst du das Runbook ein und wieder aus. Die Kopfzeile bleibt sichtbar.",
                        "Use the eye to collapse or expand the Runbook. The header stays visible.")),
                    ("locked", tr("Schloss", "Lock"),
                     tr("Entsperre die Spielansicht rechts am Schloss und ziehe sie dann an der Kopfzeile.",
                        "Use the lock on the right to unlock the in-game view, then drag it by the header.")),
                )),
                (tr("Die wichtigsten Runbook-Tastenkürzel", "Essential Runbook shortcuts"), (
                    ("eye", shortcut(1), tr("Blendet die gesamte Spielansicht ein oder aus.",
                                            "Shows or hides the entire in-game view.")),
                    ("locked", shortcut(2), tr("Sperrt oder entsperrt die Spielansicht.",
                                               "Locks or unlocks the in-game view.")),
                    ("settings", tr("Optionen → Alle Tasten", "Options → All keys"),
                     tr("Hier kannst du die Runbook-Tastenkürzel selbst belegen.",
                        "Assign your own Runbook shortcuts here.")),
                )),
            )
            if beginner:
                steps = ((tr("Spiel in deinem Tempo", "Play at your own pace"), beginner_intro_page),
                         (tr("Empfohlene Spieleinstellungen", "Recommended game settings"), game_settings_page), *steps)
        else:
            key = self.keys.get(ITEM_CHECK_ACTION)
            pages = {
                "highlights": (tr("Neu seit dem letzten Update", "New since the last update"), news_page),
                "price": (item_check_title(display_hotkey(key, english), self.language) if key
                          else tr("Preise prüfen", "Check prices"), price_view_page),
            }
            steps = tuple(pages[page] for page in news if page in pages)

        def scroll_settings(units):
            if settings_canvas is not None:
                settings_canvas.yview_scroll(units, "units")
                return "break"

        def show_focused_setting(event):
            if settings_canvas is None or not str(event.widget).startswith(f"{settings_canvas}."):
                return
            offset = event.widget.winfo_rooty() - settings_canvas.winfo_rooty()
            height = settings_canvas.winfo_height()
            delta = offset if offset < 0 else max(0, offset + event.widget.winfo_height() - height)
            if delta and (bounds := settings_canvas.bbox("all")):
                settings_canvas.yview_moveto((settings_canvas.canvasy(0) + delta) / max(1, bounds[3]))

        def render(index):
            nonlocal step, settings_canvas
            step = index
            settings_canvas = None
            close_example()
            for widget in content.winfo_children():
                widget.destroy()
            title, rows = steps[step]
            count = f"{step + 1} / {len(steps)}"
            progress.configure(text=count if tutorial else f"{count} · {DISPLAY_LABEL}" if len(steps) > 1 else DISPLAY_LABEL)
            progress.pack(before=heading, fill="x", pady=(0, px(3)))
            heading.configure(text=title)
            if callable(rows):
                settings_canvas = rows()
                rows = ()
            for row in rows:
                card(*row)
            for control in (back, skip, advance):
                control.pack_forget()
            last = step == len(steps) - 1
            if tutorial:
                end_label = tr("Losspielen", "Start playing") if startup else tr("Fertig", "Done")
            else:
                end_label = tr("Alles klar", "Got it")
            set_pill_text(advance, text=end_label if last else tr("Weiter", "Next"),
                          command=finish if last else lambda: render(step + 1))
            advance.pack(side="right")
            if not last:
                # Every page of the tutorial can end it, as "Fertig" does (Fabi, 18.12.2026).
                set_pill_text(skip, text=tr("Tutorial überspringen", "Skip tutorial") if tutorial
                              else tr("Schließen", "Close"), command=finish)
                skip.pack(side="right", padx=(0, px(8)))
            if step:
                set_pill_text(back, text=tr("Zurück", "Back"), command=lambda: render(step - 1))
                back.pack(side="left")
            if last and tutorial:
                links = tk.Frame(content, bg=theme.panel)
                links.pack(fill="x", pady=(px(6), 0))
                button(links, text=tr("PoE-2-Tastenbelegung", "PoE 2 key bindings"),
                       command=open_game_shortcuts).pack(side="left", padx=(0, px(8)))
                button(links, text=tr("Neu seit dem letzten Update", "New since the last update"),
                       command=open_news_next).pack(side="left")
            place_dialog()
            advance.focus_set()

        def move_step(event, delta):
            if isinstance(event.widget, tk.Entry):
                return
            index = step + delta
            if 0 <= index < len(steps):
                render(index)
            return "break"

        dialog.protocol("WM_DELETE_WINDOW", finish)
        dialog.bind("<Escape>", lambda _event: finish() or "break")
        dialog.bind("<Left>", lambda event: move_step(event, -1))
        dialog.bind("<Right>", lambda event: move_step(event, 1))
        dialog.bind("<FocusIn>", show_focused_setting)
        dialog.bind("<Configure>", queue_preview)
        dialog.bind("<Destroy>", close)
        bind_wheel(dialog, scroll_settings)
        render(0)
        dialog.deiconify()
        place_dialog()
        if self.native:
            dialog.update_idletasks()
            self.native.style_dialog(dialog, palette=(theme.edge, theme.panel, theme.text))
        dialog.lift()
        advance.focus_set()
