"""Affinities a unique jewel can grant (Pale Sovereign's Demand), from app/poe2_affinities.json.

tools/import_unique_affinities.py writes the file from PoE2DB and the 1.0 client: per tier (Lesser, Moderate,
Greater) the client mod, the trade stat and how many the jewel grants; per affinity its tag and its bonus per number
of equipped items with a matching modifier, English and German. The German client keeps the English affinity names
("Gewährt: Lesser Aegis Affinity"), so every language shows the English name.
"""

from __future__ import annotations

from functools import lru_cache
import json
import logging
from pathlib import Path
import re
from statistics import median
import threading
from time import monotonic, sleep

AFFINITIES = Path(__file__).with_name("poe2_affinities.json")
TIER_NAMES = {"lesser": "Lesser Affinity", "moderate": "Moderate Affinity", "greater": "Greater Affinity"}
TIER_WORDS = {"lesser": "Lesser", "moderate": "Moderate", "greater": "Greater"}
# The jewel's line as the game copies it: "Grants Moderate Insulation Affinity", in German
# "Gewährt: Moderate Insulation Affinity" (the German client keeps the English name).
GRANT_LINE = re.compile(r"^\s*(?:Grants|Gewährt:?)\s+((?:Lesser|Moderate|Greater) .+ Affinity)\s*$", re.IGNORECASE)


@lru_cache(maxsize=1)
def affinity_data():
    try:
        return json.loads(AFFINITIES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logging.warning("Affinitäten fehlen: %s", AFFINITIES.name)
        return {}


def unique_affinities(name):
    """((tier, tier info, affinities), …) of a unique that grants affinities, else ()."""
    data = affinity_data()
    unique = data.get("uniques", {}).get(name)
    if not unique:
        return ()
    rows = data.get("affinities", ())
    return tuple((tier, data["tiers"][tier], tuple(row for row in rows if row["tier"] == tier))
                 for tier in unique["tiers"] if tier in data.get("tiers", {}))


def short_name(row):
    """The word that tells an affinity apart within its tier: "Lesser Aegis Affinity" -> "Aegis"."""
    words = row["name"].split()
    return " ".join(words[1:-1]) if len(words) > 2 else row["name"]


def tag_label(row, language):
    """The affinity's tag; German shows the German client keyword, Hybrid and English the English one."""
    tag = row.get("tag") or ""
    return affinity_data().get("tags", {}).get(tag, {}).get("de", tag) if language == "de" else tag


def effect_line(effect, language):
    return effect.get("de") or effect["en"] if language == "de" else effect["en"]


def affinity_rows():
    return tuple(affinity_data().get("affinities", ()))


@lru_cache(maxsize=1)
def _by_trade():
    return {row["trade"]: row for row in affinity_rows()}


@lru_cache(maxsize=1)
def _by_name():
    return {row["name"].casefold(): row for row in affinity_rows()}


def affinity_by_trade(ident):
    """The affinity of a trade filter id such as "explicit.stat_3850797892|52", else None."""
    return _by_trade().get(ident)


def is_affinity_stat(ident):
    """True for the trade id of an affinity. GGG lists each affinity as a stat of its own ("<stat>|<number>"),
    searched without a value: a filter {"option": 52} on the stat finds nothing (trade search 19.12.2026, Moderate
    Charged: 0 listings by option, 209 by id)."""
    return ident in _by_trade()


def affinity_rank(ident):
    """0 for a Lesser, 1 for a Moderate, 2 for a Greater affinity's trade id; -1 for any other id."""
    row = affinity_by_trade(ident)
    return list(TIER_NAMES).index(row["tier"]) if row else -1


def affinity_of_line(line):
    """The affinity a copied item line grants ("Grants Moderate Aegis Affinity"), else None."""
    match = GRANT_LINE.match(line or "")
    return _by_name().get(match.group(1).casefold()) if match else None


def unique_base(name):
    return affinity_data().get("uniques", {}).get(name, {}).get("base", "")


def search_payload(name, trade_ids, *, status="securable"):
    """The Trade search for the unique with these affinities (any for none), instant buyout, cheapest first."""
    query = {"status": {"option": status}, "name": name, "stats": [{"type": "and", "filters": [
        {"id": ident} for ident in sorted(trade_ids)]}]}
    if base := unique_base(name):
        query["type"] = base
    return {"query": query, "sort": {"price": "asc"}}


def matches(row, needle, language):
    """The line of the affinity that the search words find, "" when its name or tag does, None without a hit. Every
    word counts, in the shown language and in English."""
    words = [word for word in (needle or "").casefold().split() if word]
    if not words:
        return None
    names = " ".join((row["name"], row.get("tag", ""), tag_label(row, language))).casefold()
    lines = [effect_line(effect, language) for effect in row["effects"]]
    if language != "en":
        lines += [effect["en"] for effect in row["effects"]]
    if all(word in names for word in words):
        return ""
    return next((line for line in lines if all(word in (names + " " + line.casefold()) for word in words)), None)


# A price: the median of the cheapest PRICE_LISTINGS instant-buyout listings of one search (19.12.2026: any jewel from
# 135 Chaos, with Moderate Aegis 15 Divine, with Greater Aegis 47 Divine). It holds PRICE_SECONDS; a failed search is
# asked again after RETRY_SECONDS. The searches leave the price check room like the Runebook's: they wait while the
# Runbook's fullest search window has fewer than SPARE searches left, at most PATIENCE seconds.
PRICE_LISTINGS = 5
PRICE_SECONDS = 3600
RETRY_SECONDS = 120
SPARE = 2
PATIENCE = 45
REASON = "Affinitäten-Juwel"


def _search(league, payload):
    from poe2_item_actions import fetch_trade_offers

    return fetch_trade_offers(league, payload, reason=REASON).offers


def _searches_left():
    from poe2_runeshape import _searches_left as left

    return left()


def offer_value(offers, rates):
    """The price in the rates' unit (Divine Orbs): the median of the cheapest PRICE_LISTINGS with a rate; None."""
    values = sorted(offer.amount * rates[offer.currency] for offer in offers
                    if rates.get(offer.currency) and offer.amount > 0)[:PRICE_LISTINGS]
    return median(values) if values else None


class AffinityPrices:
    """The Trade prices of the jewel per choice of affinities, shared by every pop-up: one thread asks GGG for one
    choice after another, one search and one fetch each through the price check's limits.

    price(key) gives ("ok", value, quote), ("wait",) while asked, ("none",) without listings, ("off",) where the Trade
    could not be asked, None for a choice not asked yet. key is (unique, trade ids)."""

    def __init__(self, search=_search, left=_searches_left, clock=monotonic, pause=sleep):
        self.search, self.left, self.clock, self.pause = search, left, clock, pause
        self.known = {}
        self.lock = threading.Lock()
        self.jobs = None

    @staticmethod
    def key(name, trade_ids):
        return name, tuple(sorted(trade_ids))

    def price(self, key):
        with self.lock:
            entry = self.known.get(key)
        if entry is None:
            return None
        when, state = entry
        if state[0] == "wait":
            return state
        age = self.clock() - when
        return state if age < (PRICE_SECONDS if state[0] in ("ok", "none") else RETRY_SECONDS) else None

    def ask(self, key, league, rates):
        """Asks the Trade for the choice unless its price still holds; True while it is asked."""
        if not rates:
            return False
        state = self.price(key)
        if state is None:
            with self.lock:
                self.known[key] = (self.clock(), ("wait",))
            self._queue().put((key, league, dict(rates)))
            return True
        return state[0] == "wait"

    def _queue(self):
        if self.jobs is None:
            import queue

            self.jobs = queue.SimpleQueue()
            threading.Thread(target=self._work, name="affinity-prices", daemon=True).start()
        return self.jobs

    def _work(self):
        while True:
            key, league, rates = self.jobs.get()
            self.settle(key, self.fetch(key, league, rates))

    def settle(self, key, state):
        with self.lock:
            self.known[key] = (self.clock(), state)

    def fetch(self, key, league, rates):
        from poe2_item_actions import TradeOfferError
        from poe2_runeshape import gem_quote

        waited = 0.0
        while (left := self.left()) is not None and left < SPARE:
            if waited >= PATIENCE:
                return ("off",)
            self.pause(1.0)
            waited += 1.0
        name, trade_ids = key
        try:
            offers = self.search(league, search_payload(name, trade_ids))
        except (TradeOfferError, OSError, ValueError, KeyError):
            logging.info("Affinitäten: kein Trade-Preis für %s %s.", name, trade_ids, exc_info=True)
            return ("off",)
        value = offer_value(offers, rates)
        if value is None:
            return ("none",)
        return ("ok", value, gem_quote(value, rates))
