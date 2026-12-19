"""Controls for the inline PoE 2 Regex Tool in the HUD."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog
import webbrowser

from poe2_build_art import build_icon
from poe2_overlay_controls import FlowRow, GuideSearchEntry
from poe2_overlay_lookup import search_text
from poe2_overlay_theme_art import mix_color
from poe2_round_art import fold_chevron
from poe2_regex import (
    BOUNDS, CATEGORIES, LIMIT, PRESETS, PROFILE_LIMIT, RARITIES, available, export_profile,
    fresh, load_export, preset_profile, query_length, search_query, type_names,
)


MODS_PER_PAGE = 8
REGEX_WEBSITE_URL = "https://buildschmiede.de/regex/"
CATEGORY_APPEARANCE = {
    "Vendor": ("inventory", "#e1c887"),
    "Waystones": ("atlas_waystone", "#b6cadb"),
    "Tablet": ("atlas_tablets", "#c5b49b"),
    "Relic": ("endgame", "#b89378"),
}
TABLET_ART = {
    "Abyss_Tablet": "atlas/abyss.webp",
    "Breach_Tablet": "topics/breach.webp",
    "Delirium_Tablet": "atlas/delirium.webp",
    "Expedition_Tablet": "atlas/expedition.webp",
    "Irradiated_Tablet": "atlas/tablet-generic.webp",
    "Overseer_Tablet": "atlas/tablet-overseer.webp",
    "Ritual_Tablet": "topics/ritual.webp",
    "Temple_Tablet": "atlas/atziris-temple.webp",
}
ITEM_FAMILIES = (
    (("Waffen", "Weapons"), (
        "Claws", "Daggers", "Wands", "One_Hand_Swords", "One_Hand_Axes", "One_Hand_Maces",
        "Sceptres", "Spears", "Flails", "Bows", "Staves", "Two_Hand_Swords", "Two_Hand_Axes",
        "Two_Hand_Maces", "Quarterstaves", "Crossbows", "Traps", "Talismans",
    )),
    (("Rüstung", "Armour"), ("Gloves", "Boots", "Body_Armours", "Helmets")),
    (("Schmuck", "Jewellery"), ("Amulets", "Rings", "Belts")),
    (("Nebenhand", "Off-hand"), ("Quivers", "Shields", "Bucklers", "Foci")),
)


@dataclass
class RegexState:
    profile: dict = field(default_factory=fresh)
    drafts: dict = field(default_factory=dict)
    query: str = ""
    page: int = 0
    category_open: bool = False
    show_types: bool = False
    show_filters: bool = False
    show_presets: bool = False
    item_family: int = 0

    def set_profile(self, profile):
        self.drafts[self.profile["cat"]] = self.profile
        self.profile = profile
        self.query = ""
        self.page = 0
        if profile["cat"] == "Vendor":
            first_type = next(iter(profile["types"]), None)
            self.item_family = next((i for i, (_, keys) in enumerate(ITEM_FAMILIES) if first_type in keys), 0)


def copy_regex(window, result, language, *, feedback=None):
    english = language == "en"
    try:
        window.window.clipboard_clear()
        window.window.clipboard_append(result)
    except tk.TclError:
        window.flash("Could not copy." if english else "Kopieren fehlgeschlagen.")
    else:
        window.flash(feedback or ("Search copied. Paste into the in-game search box with Ctrl+F." if english
                                  else "Suchtext kopiert. Im Spiel mit Strg+F einfügen."))


def render_regex(window, parent):
    state = window.app.regex_state
    profile = state.profile
    category = profile["cat"]
    language = window.app.language
    english = language == "en"
    client = "de" if language == "de" else "en"
    theme = window.theme
    px = window.layout.px

    def label(german, translated):
        return translated if english else german

    def row(container=parent, *, distribute=False, top=0):
        actions = FlowRow(container, bg=container.cget("background"), gap=px(4), distribute=distribute)
        actions.pack(fill="x", padx=px(4), pady=(px(top), px(4)))
        return actions

    def button(container, text, action, *, active=False, disabled=False, tone=None):
        control = window.small_button(container, text, action)
        surface = theme.selection_color if active else theme.control
        if tone:
            surface = mix_color(theme.control, tone, .23)
        ink = tone or (theme.selection_text if active else theme.text)
        control.configure(anchor="w", justify="left", padx=px(7), pady=px(4),
                          bg=surface, fg=ink, bd=0, relief="flat", overrelief="flat",
                          activebackground=mix_color(surface, theme.accent, .2), activeforeground=theme.text,
                          wraplength=max(px(72), window.layout.width - px(28)))
        if disabled:
            control.configure(state="disabled")
        return control

    def set_field(key, value):
        profile[key] = value
        window.refresh_guide()

    def toggle_panel(key):
        opened = not getattr(state, key)
        for panel in ("show_types", "show_presets", "show_filters"):
            setattr(state, panel, opened and panel == key)
        window.refresh_guide()

    def panel_button(container, title, key):
        opened = getattr(state, key)
        control = button(container, title, lambda: toggle_panel(key), active=opened)
        fold_chevron(control, opened, theme.accent)

    def choose_category(key):
        if key != category:
            state.set_profile(state.drafts.get(key) or fresh(key))
        state.category_open = True
        state.show_presets = False
        window.refresh_guide()

    def back_to_categories():
        state.category_open = False
        state.query, state.page = "", 0
        state.show_types = state.show_presets = state.show_filters = False
        window.refresh_guide()

    def reset():
        state.set_profile(fresh(category))
        state.drafts.pop(category, None)
        state.category_open = state.show_types = state.show_presets = state.show_filters = False
        window.refresh_guide()

    def select_profile(value):
        state.set_profile(value)
        state.category_open = True
        state.show_presets = False
        window.refresh_guide()

    def edit(title, initial, update, validate=None):
        window._open_input_dialog(title, initial, update, label("Übernehmen", "Apply"), validate=validate)

    def toggle(key, item):
        values = profile[key]
        if item in values:
            values.remove(item)
        else:
            values.append(item)
        if key == "types":
            mods = available(profile)
            profile["rules"] = [rule for rule in profile["rules"] if rule["key"] in mods]
            state.page = 0
        window.refresh_guide()

    try:
        result = search_query(profile, client)
        invalid = False
    except ValueError:
        result, invalid = "", True
    length = query_length(result)
    copy_enabled = bool(result) and length <= LIMIT

    def open_website():
        try:
            if webbrowser.open(REGEX_WEBSITE_URL):
                return
        except webbrowser.Error:
            pass
        window.flash(label("Website konnte nicht geöffnet werden.", "Could not open the website."))

    window.pack_message(parent, label("Regex-Tool", "Regex Tool"), tone="gold", points=12)
    if not state.category_open:
        window._lookup_grid(parent, (
            (names[english], *CATEGORY_APPEARANCE[key], lambda key=key: choose_category(key))
            for key, names in CATEGORIES.items()
        ), roomy=True)
    else:
        navigation = row()
        if state.show_types:
            button(navigation, f"← {CATEGORIES[category][english]}", lambda: toggle_panel("show_types"))
        else:
            button(navigation, label("← Bereiche", "← Categories"), back_to_categories)
            window.pack_message(parent, CATEGORIES[category][english], tone="gold", points=10)
        button(navigation, label("Eingaben löschen", "Reset inputs"), reset)

        def set_query(value):
            state.query = value[:96]
            state.page = 0
            render_matches()

        window.inline_search(parent, label("Mods suchen", "Search mods"), state.query, set_query)

    if result or invalid:
        output_card = tk.Frame(parent, bg=theme.field_color, padx=px(7), pady=px(5))
        output_card.pack(fill="x", pady=(px(3), px(5)))
        output_card.grid_columnconfigure(0, weight=1)
        client_label = "Deutsch" if client == "de" else label("Englisch", "English")
        warning = window.section_color("#ffbdb0")
        tk.Label(output_card, text=label("Suchtext fürs Spiel", "In-game search") + f" · {client_label}",
                 bg=theme.field_color, fg=theme.accent, font=window.title_font(10, "bold"),
                 anchor="w", justify="left", wraplength=max(1, window.layout.width - px(34))).grid(
                     row=0, column=0, columnspan=2, sticky="ew")
        if result:
            output = GuideSearchEntry(output_card, width=1, exportselection=False)
            window._style_search_entry(output)
            output.insert(0, result)
            output.configure(state="readonly", readonlybackground=theme.field_color,
                             font=window.layout.font("Courier", 9))
            output.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(4), px(3)), ipady=px(2))
            button(output_card, label("Regex kopieren", "Copy regex"), lambda: copy_regex(window, result, language),
                   tone=theme.accent if copy_enabled else None, disabled=not copy_enabled).grid(row=2, column=0, sticky="w")
            tk.Label(output_card, text=f"{length} / {LIMIT}", bg=theme.field_color,
                     fg=warning if length > LIMIT else theme.text, font=window.ui_font(9), anchor="e").grid(
                         row=2, column=1, sticky="e")
        if invalid or length > LIMIT:
            message = (label("Wertebereich oder Mod prüfen.", "Check range or modifier.") if invalid else
                       label("Suchtext kürzen.", "Shorten the search text."))
            tk.Label(output_card, text=message, bg=theme.field_color, fg=warning, font=window.ui_font(9),
                     anchor="w").grid(row=3, column=0, columnspan=2, sticky="ew")

    if not state.category_open:
        actions = row()
        button(actions, label("Beispiele", "Presets"), lambda: toggle_panel("show_presets"),
               active=state.show_presets)
        button(actions, label("Web-Ansicht ↗", "Web version ↗"), open_website)
        if result or invalid:
            button(actions, label("Eingaben löschen", "Reset inputs"), reset)
        if not state.show_presets:
            return
    elif not state.show_types:
        options = row()
        panel_button(options, label("Gegenstände", "Item types"), "show_types")
        panel_button(options, label("Filter & Profile", "Filters & profiles"), "show_filters")
        panel_button(options, label("Beispiele", "Presets"), "show_presets")
    if state.show_presets:
        presets = row()
        for preset in PRESETS:
            button(presets, preset[english], lambda preset=preset: select_profile(preset_profile(preset)))
        if not state.category_open:
            return

    names = type_names(category, client)
    chosen = profile["types"]
    keys = names
    if state.show_types:
        if category == "Vendor":
            window.pack_message(parent, label("Gegenstandsklassen", "Item classes"), tone="gold")
            families = row(distribute=True)

            def choose_family(index):
                state.item_family = index
                window.refresh_guide()

            for index, (titles, family_keys) in enumerate(ITEM_FAMILIES):
                count = sum(key in chosen for key in family_keys)
                title = label(*titles)
                button(families, f"{title} ({count})" if count else title,
                       lambda index=index: choose_family(index), active=index == state.item_family)
            keys = ITEM_FAMILIES[state.item_family][1]
        types = row(distribute=category == "Vendor")
        for key in keys:
            name = names[key].replace("One Hand ", "1H ").replace("Two Hand ", "2H ")
            selected = key in chosen
            control = button(types, f"✓ {name}" if selected else name,
                             lambda key=key: toggle("types", key), active=selected)
            if key in TABLET_ART:
                size = window._icon_pixels(22)
                control.hud_icon = build_icon(control, TABLET_ART[key], size)
                if control.hud_icon is not None:
                    control.configure(image=control.hud_icon, compound="left")
    if chosen:
        summary = " · ".join(names[key] for key in chosen)
        window.pack_message(parent, f"{label('Auswahl', 'Selected')} · {summary}", tone="muted", points=9)

    mods = available(profile)
    if state.show_filters:
        _render_filters(window, parent, profile, mods, copy_enabled, label, row, button, edit,
                        set_field, toggle, select_profile)
    selected = {rule["key"]: rule for rule in profile["rules"]}

    matches = tk.Frame(parent, bg=parent.cget("background"))
    matches.pack(fill="x")

    def render_matches():
        for child in matches.winfo_children():
            child.destroy()
        query = search_text(state.query).split()
        if not query:
            return
        filtered = []
        for key, mod in mods.items():
            if key not in selected:
                searchable = search_text(f"{mod['de']} {mod['en']} {key}")
                if all(word in searchable for word in query):
                    filtered.append((key, mod))
        page = min(state.page, max(0, (len(filtered) - 1) // MODS_PER_PAGE))
        start = page * MODS_PER_PAGE
        if not filtered:
            window.pack_message(matches, label("Keine passenden Mods.", "No matching mods."), tone="muted", points=9)
            return

        window.pack_message(matches, label("Mod hinzufügen", "Add a mod"), tone="gold", points=10)
        result_wrap = max(1, window.layout.width - px(54))
        for key, mod in filtered[start:start + MODS_PER_PAGE]:
            control = button(matches, "+  " + mod[client], lambda key=key: set_field(
                "rules", [*profile["rules"], {"key": key, "use": "want", "min": 0}]),
                tone=window.section_color("#8eb6ff"))
            control.configure(wraplength=result_wrap, pady=px(5))
            control.pack(fill="x", padx=px(6), pady=(0, px(3)))

        if len(filtered) > MODS_PER_PAGE:
            pages = row(matches)

            def go(offset):
                state.page = page + offset
                render_matches()

            button(pages, label("Vorherige", "Previous"), lambda: go(-1), disabled=not page)
            button(pages, label("Weiter", "Next"), lambda: go(1), disabled=start + MODS_PER_PAGE >= len(filtered))
            window.pack_message(matches, f"{start + 1}–{min(start + MODS_PER_PAGE, len(filtered))} / {len(filtered)}",
                                tone="muted", points=9)

    render_matches()
    if selected:
        window.pack_message(parent, label("Ausgewählte Mods", "Selected mods") + f" ({len(selected)})",
                            tone="gold", points=10)
        tones = {"want": window.section_color("#a0ee7d"), "avoid": window.section_color("#ffbdb0")}
        for key, rule in selected.items():
            mod = mods[key]
            color = tones[rule["use"]]
            surface = mix_color(theme.control, color, .12)
            card = tk.Frame(parent, bg=surface)
            card.guide_card_color = surface
            card.pack(fill="x", padx=px(4), pady=(0, px(5)))
            window.pack_message(card, mod[client], points=10, font=window.ui_font(10, "bold"))
            group = row(card)
            for use, title in (("want", label("Einschließen", "Include")), ("avoid", label("Ausschließen", "Exclude"))):
                active = use == rule["use"]
                button(group, ("✓ " if active else "") + title,
                       lambda rule=rule, use=use: _edit_rule(rule, "use", use, window),
                       tone=tones[use] if active else None)
            if mod.get(client + "Minimum") or rule["min"]:
                button(group, f"Min. {rule['min']}" if rule["min"] else "Min.", lambda rule=rule: edit(
                    label("Mindestwert (0–9999)", "Minimum (0–9999)"), str(rule["min"]),
                    lambda value: _edit_rule(rule, "min", int(value or 0), window),
                    lambda value: not value or (value.isascii() and value.isdecimal() and len(value) <= 4)),
                    active=bool(rule["min"]))
            button(group, label("Entfernen", "Remove"),
                   lambda key=key: set_field("rules", [rule for rule in profile["rules"] if rule["key"] != key]))
    actions = row()
    button(actions, label("Web-Ansicht ↗", "Web version ↗"), open_website)


def _edit_rule(rule, key, value, window):
    rule[key] = value
    window.refresh_guide()


def _render_filters(window, parent, profile, mods, copy_enabled, label, row, button, edit,
                    set_field, toggle, select_profile):
    category = profile["cat"]
    window.pack_message(parent, label("Seltenheit & Zustand", "Rarity & state") if category == "Waystones" else
                        label("Seltenheit", "Rarity"), tone="gold", points=10)
    flags = row()
    for key, names in RARITIES.items():
        button(flags, label(*names), lambda key=key: toggle("rarities", key), active=key in profile["rarities"])
    if category == "Waystones":
        for key, text in (("corrupt", label("Verderbt", "Corrupted")), ("clean", label("Unverderbt", "Uncorrupted"))):
            button(flags, text, lambda key=key: set_field("state", "" if profile["state"] == key else key),
                   active=profile["state"] == key)
        button(flags, "Delirium", lambda: set_field("delirious", not profile["delirious"]), active=profile["delirious"])
    bounds = None
    if BOUNDS[category]:
        window.pack_message(parent, label("Wertebereiche", "Value ranges"), tone="gold", points=10)
        bounds = row()
    for bound in BOUNDS[category]:
        name = label(bound.de, bound.en)
        low, high = profile["bounds"].get(bound.key, ("", ""))

        def edit_bound(bound=bound, name=name, low=low, high=high):
            def pair(value):
                lower, _, upper = value.partition("-")
                return [lower.strip(), upper.strip()]

            def valid(value):
                limits = pair(value)
                return all(not side or (side.isascii() and side.isdecimal() and len(side) <= 4 and int(side) <= bound.cap)
                           for side in limits) and int(limits[0] or 0) <= int(limits[1] or bound.cap)

            edit(f"{name} (Min-Max, 0–{bound.cap})", f"{low}-{high}" if low or high else "",
                 lambda value: set_field("bounds", {**profile["bounds"], bound.key: pair(value)}), valid)

        button(bounds, f"{name} {low}–{high}" if low or high else name, edit_bound, active=bool(low or high))

    window.pack_message(parent, label("Mod-Abgleich und Suchtext", "Match rules and search text"), tone="gold", points=10)
    actions = row()
    any_mode = profile["mode"] == "any"
    button(actions, label("Mind. ein Mod", "Any modifier") if any_mode else label("Alle Gruppen", "All groups"),
           lambda: set_field("mode", "all" if any_mode else "any"), active=any_mode)
    for group in dict.fromkeys(mods[rule["key"]].get("group", "Modifiers")
                               for rule in profile["rules"] if rule["use"] == "want"):
        current = profile["groups"].get(group, "all")
        button(actions, f"{group} · {label('Alle', 'All') if current == 'all' else label('Mind. einer', 'Any')}",
               lambda group=group, current=current: set_field(
                   "groups", {**profile["groups"], group: "any" if current == "all" else "all"}),
               active=current == "any", disabled=any_mode)
    button(actions, label("Mindestwerte abrunden", "Round minimums"),
           lambda: set_field("round", not profile["round"]), active=profile["round"])
    button(actions, label("Eigener Suchtext", "Custom search"), lambda: edit(
        label("Eigener Suchtext", "Custom search"), profile["custom"], lambda value: set_field("custom", value)))

    def import_file():
        path = filedialog.askopenfilename(parent=window.window, filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with Path(path).open("rb") as source:
                data = source.read(PROFILE_LIMIT + 1)
            if len(data) > PROFILE_LIMIT:
                raise ValueError("profile size")
            select_profile(load_export(json.loads(data)))
        except (OSError, ValueError):
            window.flash(label("Ungültiges Regex-Profil.", "Invalid Regex profile."))

    def export_file():
        path = filedialog.asksaveasfilename(parent=window.window, defaultextension=".json",
                                            initialfile="buildschmiede-regex.json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        client = "de" if window.app.language == "de" else "en"
        try:
            data = export_profile(profile, Path(path).stem, client)
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            window.flash(label("Profil konnte nicht gespeichert werden.", "Could not save profile."))

    window.pack_message(parent, label("Profile", "Profiles"), tone="gold", points=10)
    profiles = row()
    button(profiles, label("Profil importieren", "Import profile"), import_file)
    button(profiles, label("Profil exportieren", "Export profile"), export_file, disabled=not copy_enabled)
    button(profiles, label("Bereich zurücksetzen", "Reset category"), lambda: select_profile(fresh(category)))
