"""Which PoE2 trade site a Trade link opens: de.pathofexile.com for a German game client, www.pathofexile.com else.

Abena_White (Twitch, 20.12.2026): plays the German client, yet "Trade ↗" opened the English trade site, and switching
the site to German there lost the search. Every link the Runbook opens on the trade site therefore goes straight to
the site in the client's language (`trade_site_url`); the HUD, Item prüfen, the Well of Souls, the Endgame's tablets
and waystones and the affinities all open it through here.

The language is the game client's, not the Runbook's: Hybrid usually means an English client with German Runbook
texts. In this order:
1. the option "Handelsseite" (Handeln & Preise) when it is not on automatic;
2. the language of the last item the game copied for the Runbook key (`note_copied_item`, kept in the preferences for
   the next start). The client wrote that text itself, so it cannot be wrong about the client's language; an item
   text the Runbook makes itself (a gem of the Runeshape book, a build's item) or one pasted from elsewhere does not
   count;
3. `language=` under [LANGUAGE] in the game's config (poe2_production_Config.ini, read only). The in-game option
   writes it, but many PoE2 configs have no [LANGUAGE] section at all;
4. www.

Only the host changes. The search ID GGG returns is the gzip-packed query itself (H4sI…): www and de return the same
ID for the same search, and stat IDs and league IDs are the same on both (20.12.2026, one search on each through
tools/trade_recherche.py). The Runbook's own searches and fetches keep going to www (TRADE_HOST).
"""

from __future__ import annotations

import logging
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

TRADE_HOSTS = {"en": "www.pathofexile.com", "de": "de.pathofexile.com"}
# The Trade API the Runbook asks (poe2_item_actions); its answers are the same on every language's host.
TRADE_HOST = TRADE_HOSTS["en"]
# The option on Handeln & Preise: automatic follows the game client.
TRADE_SITE_PREF = "trade_site"
TRADE_SITE_CHOICES = {"auto": ("Automatisch", "Automatic"), "de": ("Deutsch", "German"), "en": ("Englisch", "English")}
DEFAULT_TRADE_SITE = "auto"
# The language of the last item text the game copied, "de" or "en".
CLIENT_LANGUAGE_PREF = "trade_client_language"
# The first line of every item text the game copies, in the client's language.
ITEM_HEADER = re.compile(r"^\s*(Item Class|Rarity|Gegenstandsklasse|Seltenheit):", re.M)
GERMAN_HEADERS = ("Gegenstandsklasse", "Seltenheit")
# GGG's codes in the game's config (language=jp for Japanese: the codes of its sites), and spelled-out names.
CONFIG_CODES = {"de": "de", "german": "de", "deutsch": "de", "en": "en", "english": "en"}


def item_text_language(raw):
    """"de" or "en" for an item text the game copied, None for any other text."""
    found = ITEM_HEADER.search(raw) if isinstance(raw, str) else None
    if found is None:
        return None
    return "de" if found.group(1) in GERMAN_HEADERS else "en"


def note_copied_item(app, raw):
    """The game copied `raw` for the Runbook key: remember its language for the trade links (only when it changed)."""
    language = item_text_language(raw)
    prefs = getattr(app, "prefs", None)
    if language is None or not isinstance(prefs, dict) or prefs.get(CLIENT_LANGUAGE_PREF) == language:
        return language
    save = getattr(app, "save_preferences", None)
    if callable(save):
        save(**{CLIENT_LANGUAGE_PREF: language})
    return language


def config_language(folder):
    """"de" or "en" from `language=` under [LANGUAGE] in the game's config in `folder`; None without one."""
    if folder is None:
        return None
    folder = Path(folder)
    for config in sorted(folder.glob("*_Config.ini")) + [folder / "production_Config.ini"]:
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        section = ""
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().upper()
                continue
            key, equals, value = line.partition("=")
            if equals and section == "LANGUAGE" and key.strip().lower() == "language":
                code = value.strip().lower().replace("_", "-").split("-")[0]
                return CONFIG_CODES.get(code)
    return None


def _game_folder(app):
    """The game's documents folder: the one the item filter uses (it may have been picked by hand), else found."""
    folder = getattr(getattr(app, "item_filter", None), "folder", None)
    try:
        if callable(folder):
            return folder()
        from poe2_item_filter import game_folder

        return game_folder()
    except OSError:
        logging.info("Handelsseite: Spielordner nicht lesbar.", exc_info=True)
        return None


def client_language(app=None, folder=None):
    """"de" or "en" for the game client, None when nothing tells: the last copied item, else the game's config."""
    prefs = getattr(app, "prefs", None) or {}
    seen = prefs.get(CLIENT_LANGUAGE_PREF)
    if seen in TRADE_HOSTS:
        return seen
    return config_language(folder if folder is not None else _game_folder(app))


def trade_site_choice(app=None):
    """The option's value: "auto", "de" or "en"."""
    choice = (getattr(app, "prefs", None) or {}).get(TRADE_SITE_PREF, DEFAULT_TRADE_SITE)
    return choice if choice in TRADE_SITE_CHOICES else DEFAULT_TRADE_SITE


def trade_site_language(app=None, folder=None):
    """The language of the trade site a link opens: the option, else the client's, else English (www)."""
    choice = trade_site_choice(app)
    if choice in TRADE_HOSTS:
        return choice
    return client_language(app, folder) or "en"


def trade_site_url(url, app=None, *, language=None):
    """`url` on the trade site in the client's language (or `language`); any other address unchanged."""
    if not isinstance(url, str):
        return url
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() not in TRADE_HOSTS.values() \
            or not parts.path.startswith("/trade2"):
        return url
    host = TRADE_HOSTS.get(language) or TRADE_HOSTS[trade_site_language(app)]
    return urlunsplit(parts._replace(netloc=host))


def open_trade_site(url, app=None):
    """Open a Trade link in the browser, on the site in the client's language; True when the browser took it."""
    import webbrowser

    return webbrowser.open(trade_site_url(url, app))
