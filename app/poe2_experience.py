"""Labels and feature availability for the Companion's experience choices."""

DEFAULT_GUIDE_MODE = "focus"

EXPERIENCE_LEVELS = {
    "first_steps": (
        "Ich bin neu in PoE 2", "I’m new to PoE 2",
        "Kampagne, Gebietsauswahl und Tipps. Weniger Buttons, Menüs und Erklärungen machen den Einstieg leichter.",
        "Campaign, area selection and tips. Fewer buttons, menus and explanations make it easier to start.",
    ),
    "campaign": (
        "Die ersten Schritte sind mir vertraut.", "I know how to get started.",
        "Einstieg plus Builds, Boss-Guides, Lexikon, Atlas und Crafting.",
        "Beginner features plus builds, boss guides, the lexicon, Atlas and crafting.",
    ),
    "maps": (
        "Ich kenne auch die tieferen Spielmechaniken.", "I know the deeper game mechanics too.",
        "Alle bisherigen Funktionen plus weitere Werkzeuge.",
        "Previous features plus more tools.",
    ),
    "experimental": (
        "Ich öffne zuerst PoB und dann das Spiel.", "I open PoB before I launch the game.",
        "Experimentelle Funktionen und zusätzliche Optionen. Für den Einstieg derzeit nicht empfohlen.",
        "Experimental features and extra settings. Currently not recommended for new players.",
    ),
}

_RANK = {key: i for i, key in enumerate(EXPERIENCE_LEVELS)}
_FEATURES = {
    "campaign_tools": "campaign",
    "atlas": "campaign",
    "crafting": "campaign",
    "endgame": "maps",
    "timers": "maps",
    "experimental": "experimental",
}


# 18.12.2026 (Fabi): many new features show only on "experimental". Every existing profile moves there once, so
# nobody wonders where they went; the catalogue of which level sees what follows later. Afterwards the choice is
# the player's again: a new mark moves everyone once more.
UNLOCK_MARK = "2026-12-18"


def unlocked_experience(prefs):
    """The one-time move of an existing profile to experimental: the preferences to save, or {}."""
    if prefs.get("experience_unlock") == UNLOCK_MARK:
        return {}
    if prefs.get("welcome_setup_completed") is not True and "experience_level" not in prefs:
        return {}  # a new profile chooses in the welcome, which keeps that choice
    return {"experience_level": "experimental", "experience_unlock": UNLOCK_MARK}


# 18.12.2026 (Fabi): the new price check, the verdict view, is everyone's view once, whatever they picked before.
# What a player picks afterwards stays; items of the Currency Exchange keep their market view.
PRICE_VIEW = "verdict"


def moved_price_view(prefs):
    """The one-time move of every profile to the verdict view of the price check: the preferences to save, or {}."""
    if prefs.get("item_check_view_move") == UNLOCK_MARK:
        return {}
    return {"item_check_view": PRICE_VIEW, "item_check_view_move": UNLOCK_MARK}


def saved_experience(prefs):
    default = "maps" if prefs.get("welcome_setup_completed") is True else "first_steps"
    value = prefs.get("experience_level")
    return value if isinstance(value, str) and value in EXPERIENCE_LEVELS else default


def focus_detail_mode(level, preferred=None):
    if level == "first_steps":
        return "basis"
    if preferred in ("basis", "veteran"):
        return preferred
    return "veteran" if level in ("maps", "experimental") else "basis"


def experience_allows(level, feature):
    return _RANK[level] >= _RANK[_FEATURES[feature]]
