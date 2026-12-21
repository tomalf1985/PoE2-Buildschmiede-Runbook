"""Map tips: which Atlas maps give many runes, tablets, waystones, bases or currency.

Two sources, each shown with its badge. Verified facts come with the Runbook in shared-data/map-tips.v1.json (GGG,
PoE2DB or an own test, with the source). Players report from the map card what they noticed; the website counts
the reports anonymously (one per map and day) and the Runbook shows a supply as a tip once THRESHOLD players
reported it and it is no rarity among that map's reports.
"""

from contextlib import closing
from datetime import date
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import json
import logging
from pathlib import Path
import random
import re
from threading import Lock, Thread
import time
from typing import NamedTuple
from urllib.parse import urlsplit

from poe2_files import replace_file
from poe2_overlay_version import BUILD_LABEL, VERSION
from poe2_website_content import TIMEOUT, ContentError, NotModified, api_base, fetch
from poe2_website_connection import website_response


TIPS_FILE = Path(__file__).parent / "shared-data" / "map-tips.v1.json"
SCHEMA = "buildschmiede.map-tips.v1"
COMMUNITY_SCHEMA = "buildschmiede.map-tips.community.v1"
SUPPLIES = ("waystones", "tablets", "runes", "bases", "currency", "items")
# What a player can report from the map card: up to MAX_DROP_REPORTS drops that came more often, and the map itself
# on a scale of three each (Fabi, 18.12.2026: "Warum gibt es kein schlechtes Layout?"): monsters few, normal or many,
# the layout bad, normal or good, the boss easy, normal or hard. The old kinds density, layout and boss stay the top
# of their scales, so reports of older Runbooks count the same; "none" is what older Runbooks sent for an ordinary
# run. A free note of up to NOTE_LIMIT characters goes to the team along with them and is never shown as a tip.
# Abyss little, normal or much fills the maps the Abyss list (patch 0.4) leaves out (Fabi, 18.12.2026); the card
# asks for it only where the map advice wants it (ASKED_RATINGS).
DROP_REPORTS = ("runes", "waystones", "tablets", "currency", "items", "bases", "strongboxes")
RATINGS = {"density": ("density-low", "density-normal", "density"),
           "layout": ("layout-bad", "layout-normal", "layout"),
           "boss": ("boss-easy", "boss-normal", "boss"),
           "abyss": ("abyss-low", "abyss-normal", "abyss")}
ASKED_RATINGS = ("abyss",)
MAP_REPORTS = tuple(kind for scale in RATINGS.values() for kind in scale)
REPORTS = (*DROP_REPORTS, *MAP_REPORTS, "none")
# The middle of a scale and "none" are no tip; the low ends warn on the map card but never come up in the hideout.
NEUTRAL_REPORTS = frozenset(("none", *(scale[1] for scale in RATINGS.values())))
LOW_REPORTS = frozenset(scale[0] for scale in RATINGS.values())
MAX_DROP_REPORTS = 3
MAX_REPORT_KINDS = MAX_DROP_REPORTS + len(RATINGS)
# A website that does not name the kinds it counts (map-community.php before 18.12.2026) takes these, three at most.
LEGACY_REPORTS = (*DROP_REPORTS, "density", "layout", "boss", "none")
LEGACY_MAX_KINDS = 3
NOTE_LIMIT = 200
SUPPLY_LABELS = {
    "waystones": ("Wegsteine", "Waystones", "Waystones"),
    "tablets": ("Tafeln", "Tablets", "Tablets"),
    "runes": ("Runen", "Runes", "Runes"),
    "bases": ("Basen", "Bases", "Bases"),
    "currency": ("Währung", "Currency", "Currency"),
    "items": ("Besondere Drops", "Besondere Drops", "Special drops"),
}
REPORT_LABELS = {
    "runes": ("viele Runen", "viele Runes", "many runes"),
    "waystones": ("viele Wegsteine", "viele Waystones", "many waystones"),
    "tablets": ("Tafeln", "Tablets", "tablets"),
    "currency": ("viel Währung", "viel Currency", "much currency"),
    "items": ("besonderes Item", "besonderes Item", "a special item"),
    "bases": ("bestimmte Basen", "bestimmte Bases", "certain bases"),
    "strongboxes": ("viele Tresore", "viele Strongboxes", "many strongboxes"),
    "density-low": ("wenige Monster", "wenige Monster", "few monsters"),
    "density-normal": ("normal viele Monster", "normal viele Monster", "a normal number of monsters"),
    "density": ("viele Monster", "viele Monster", "many monsters"),
    "layout-bad": ("schlechtes Layout", "schlechtes Layout", "a bad layout"),
    "layout-normal": ("normales Layout", "normales Layout", "a normal layout"),
    "layout": ("gutes Layout", "gutes Layout", "a good layout"),
    "boss-easy": ("leichter Boss", "leichter Boss", "an easy boss"),
    "boss-normal": ("normaler Boss", "normaler Boss", "a normal boss"),
    "boss": ("schwerer Boss", "schwerer Boss", "a tough boss"),
    "abyss-low": ("wenig Abgrund", "wenig Abyss", "little Abyss"),
    "abyss-normal": ("normal viel Abgrund", "normal viel Abyss", "a normal amount of Abyss"),
    "abyss": ("viel Abgrund", "viel Abyss", "much Abyss"),
    "none": ("nichts Besonderes", "nichts Besonderes", "nothing special"),
}
# The scales on the map card: their name and the words of their three steps.
RATING_LABELS = {"density": ("Monster", "Monster", "Monsters"), "layout": ("Layout", "Layout", "Layout"),
                 "boss": ("Boss", "Boss", "Boss"), "abyss": ("Abgrund", "Abyss", "Abyss")}
RATING_STEPS = {"density": (("wenig", "wenig", "few"), ("normal", "normal", "normal"), ("viel", "viel", "many")),
                "layout": (("schlecht", "schlecht", "bad"), ("normal", "normal", "normal"), ("gut", "gut", "good")),
                "boss": (("leicht", "leicht", "easy"), ("normal", "normal", "normal"),
                         ("schwer", "schwer", "hard")),
                "abyss": (("wenig", "wenig", "little"), ("normal", "normal", "normal"), ("viel", "viel", "much"))}
# A reported tip names what players report in this form ("Spieler melden hier oft …").
REPORT_PHRASES = {**REPORT_LABELS, "items": ("besondere Items", "besondere Items", "special items"),
                  "layout": ("ein gutes Layout", "ein gutes Layout", "a good layout"),
                  "layout-bad": ("ein schlechtes Layout", "ein schlechtes Layout", "a bad layout"),
                  "boss": ("einen schweren Boss", "einen schweren Boss", "a tough boss"),
                  "boss-easy": ("einen leichten Boss", "einen leichten Boss", "an easy boss")}
# "Maps with many …" in the search and the tips name the supply in this form.
MANY_LABELS = {
    "waystones": ("Maps mit vielen Wegsteinen", "Maps mit vielen Waystones", "Maps with many waystones"),
    "tablets": ("Maps mit vielen Tafeln", "Maps mit vielen Tablets", "Maps with many tablets"),
    "runes": ("Maps mit vielen Runen", "Maps mit vielen Runes", "Maps with many runes"),
    "bases": ("Maps für bestimmte Basen", "Maps für bestimmte Bases", "Maps for certain bases"),
    "currency": ("Maps mit viel Währung", "Maps mit viel Currency", "Maps with much currency"),
    "items": ("Maps mit besonderen Drops", "Maps mit besonderen Drops", "Maps with special drops"),
}
SEARCH_WORDS = {
    "waystones": ("wegstein", "wegsteine", "wegsteinen", "waystone", "waystones"),
    "tablets": ("tafel", "tafeln", "tablet", "tablets", "vorläufertafel", "vorläufertafeln", "precursor tablet"),
    "runes": ("rune", "runen", "runes"),
    "bases": ("basis", "basen", "base", "bases", "item-basis", "item base"),
    "currency": ("währung", "currency", "orbs", "sphären", "gold"),
    "items": ("besondere drops", "special drops", "abstammung", "abstammungs-unterstützung",
              "abstammungs-unterstützungen", "lineage", "lineage support", "lineage supports", "krisenfragment",
              "krisenfragmente", "crisis fragment", "crisis fragments"),
}
# "client" marks what was read from the game files; its link names the public page closest to it.
SOURCE_KINDS = ("ggg", "poe2db", "wiki", "client", "test")
# Atlas regions a tip may hold for (an Atlas passive of that biome), in the lexicon's English names, and how the map
# card names them: German client names, in hybrid and English the English ones.
REGIONS = ("Desert", "Forest", "Grassland", "Mountains", "Swamp", "Water")
REGION_LABELS = {"Desert": ("Wüste", "Desert", "Desert"), "Forest": ("Wald", "Forest", "Forest"),
                 "Grassland": ("Grasland", "Grassland", "Grassland"), "Mountains": ("Gebirge", "Mountains", "Mountains"),
                 "Swamp": ("Sumpf", "Swamp", "Swamp"), "Water": ("Wasser", "Water", "Water")}
# A Waystone of tier N opens its map at area level WAYSTONE_LEVEL + N (1.0 client: Tier 1 = 65, Tier 16 = 80).
WAYSTONE_LEVEL, WAYSTONE_TIERS = 64, 16
THRESHOLD = 10
# A supply counts for a map when at least this share of the map's reporters named it.
MIN_SHARE = 1 / 3
REFRESH_SECONDS = 30 * 60
MAP_ID = re.compile(r"map\.[a-z0-9]+(?:-[a-z0-9]+)*")
LANGUAGES = ("de", "hybrid", "en")
# Market weight of a tip that names items (lineage supports, fragments): the dearest of them in Divine Orbs. From
# WORTH_HIGH the hideout shows the tip four times as often, from WORTH_MID twice; below WORTH_LOW it stays on the map
# card but no longer comes up in the hideout. Without market prices every tip weighs the same.
WORTH_HIGH, WORTH_MID, WORTH_LOW = 1.0, 0.25, 0.02


def label(labels, language):
    return labels[LANGUAGES.index(language)] if language in LANGUAGES else labels[0]


def tier_level(tier):
    """The area level a Waystone of that tier opens."""
    return WAYSTONE_LEVEL + tier


def level_tier(level):
    """The Waystone tier of an area level, None outside the tiers (a unique map, an area of the campaign)."""
    tier = level - WAYSTONE_LEVEL if isinstance(level, int) else None
    return tier if tier is not None and 1 <= tier <= WAYSTONE_TIERS else None


# An irradiated map is one area level higher (lexicon term website.irradiated, PoE2DB "Irradiated"): Irradiated
# Tablets and Atlas passives irradiate maps. So an area level of 66 to 80 is a tier, or the tier below on an
# irradiated map (Fabi, 18.12.2026: a T15 with Irradiated read as "T16 · live"). The Waystone copied last settles it
# for WAYSTONE_MEMORY seconds; the base types are "Waystone (Tier 15)" and "Wegstein (Level 15)" (1.0 client), a magic
# one carries its affixes on the same line ("Waystone (Tier 15) of Buffering", "Wegstein (Level 15) der Pufferung").
IRRADIATED_LEVELS = 1
WAYSTONE_MEMORY = 3 * 60 * 60
WAYSTONE_NAME = re.compile(r"(?:^|\s)(?:Waystone \(Tier (\d{1,2})\)|Wegstein \(Level (\d{1,2})\))(?=\s|$)")


class TierReading(NamedTuple):
    """What the area level of a run says about its Waystone: the tier, whether the map is irradiated (None when the
    level fits both), and then the other reading: the tier below on an irradiated map."""
    level: int
    tier: int
    irradiated: bool | None
    other: int | None = None


def copied_waystone(text):
    """The tier of a Waystone copied in game (English or German client), None for any other item. Only the name
    lines count, the block before the first separator."""
    match = WAYSTONE_NAME.search((text or "").split("--------", 1)[0])
    if not match:
        return None
    tier = int(match.group(1) or match.group(2))
    return tier if 1 <= tier <= WAYSTONE_TIERS else None


def tier_reading(level, waystone=None, now=None):
    """The TierReading of an area level, None outside the tiers. waystone is {"tier", "at"} of the Waystone copied
    last; within WAYSTONE_MEMORY seconds and when the level fits it, it tells the tier and whether the map is
    irradiated."""
    if not isinstance(level, int) or isinstance(level, bool):
        return None
    plain = level - WAYSTONE_LEVEL
    if isinstance(waystone, dict):
        tier, at = waystone.get("tier"), waystone.get("at")
        fresh = (isinstance(tier, int) and isinstance(at, (int, float))
                 and 0 <= (time.time() if now is None else now) - at <= WAYSTONE_MEMORY)
        if fresh and plain in (tier, tier + IRRADIATED_LEVELS):
            return TierReading(level, tier, plain != tier)
    if plain == WAYSTONE_TIERS + IRRADIATED_LEVELS:
        return TierReading(level, WAYSTONE_TIERS, True)
    if plain == 1:
        return TierReading(level, 1, False)
    if 1 < plain <= WAYSTONE_TIERS:
        return TierReading(level, plain, None, plain - IRRADIATED_LEVELS)
    return None


def _text(value, field, limit=400):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ContentError(f"{field} fehlt oder ist zu lang.")
    return value.strip()


def _localized(value, field, limit=400):
    if not isinstance(value, dict):
        raise ContentError(f"{field} fehlt.")
    return {language: _text(value.get(language), f"{field}.{language}", limit) for language in LANGUAGES}


def validate_tips(data):
    """The verified map tips: each names a supply, the maps it is about (none for a general rule), a short text in
    all three languages and its source. A tip with regions holds for every map of those Atlas regions (an Atlas
    passive of a biome): it shows on those maps' cards and among the rules, not in the lists of maps for a supply.
    Optional: a short tag for the map card, the topic of its heading where the supply's name would mislead (Castaway
    turns every drop into Gold: "Gold knapp?", not "Currency knapp?", Fabi 20.12.2026; older Runbooks ignore it), the
    area level from which the rule holds and the group of an Atlas mastery's choices (one of them at a time)."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("tips"), list):
        raise ContentError("Ungültige Map-Tipps.")
    known = data.get("maps")
    if known is not None and (not isinstance(known, list) or not all(isinstance(map_id, str) and MAP_ID.fullmatch(map_id)
                                                                      for map_id in known)):
        raise ContentError("Ungültige Map-Liste.")
    seen = set()
    tips = []
    for tip in data["tips"]:
        if not isinstance(tip, dict):
            raise ContentError("Ungültiger Map-Tipp.")
        ident, supply, maps, source = tip.get("id"), tip.get("supply"), tip.get("maps", []), tip.get("source")
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,80}", ident) or ident in seen:
            raise ContentError("Map-Tipp ohne gültige ID.")
        if supply not in SUPPLIES:
            raise ContentError(f"{ident}: unbekannter Vorrat.")
        if not isinstance(maps, list) or not all(isinstance(map_id, str) and MAP_ID.fullmatch(map_id) for map_id in maps):
            raise ContentError(f"{ident}: ungültige Map-IDs.")
        if known is not None and set(maps) - set(known):
            raise ContentError(f"{ident}: unbekannte Map {sorted(set(maps) - set(known))[0]}.")
        if (not isinstance(source, dict) or source.get("kind") not in SOURCE_KINDS
                or not isinstance(source.get("url"), str) or not source["url"].startswith("https://")):
            raise ContentError(f"{ident}: Quelle fehlt.")
        items = tip.get("items", [])
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ContentError(f"{ident}: ungültige Items.")
        regions = tip.get("regions", [])
        if not isinstance(regions, list) or not all(region in REGIONS for region in regions):
            raise ContentError(f"{ident}: unbekannte Atlas-Region.")
        level, group = tip.get("level"), tip.get("group")
        if level is not None and (not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 100):
            raise ContentError(f"{ident}: ungültige Gebietsstufe.")
        if group is not None and (not isinstance(group, str) or not re.fullmatch(r"[a-z0-9-]{1,40}", group)):
            raise ContentError(f"{ident}: ungültige Gruppe.")
        seen.add(ident)
        tips.append({"id": ident, "supply": supply, "maps": tuple(maps), "regions": tuple(regions),
                     "text": _localized(tip.get("text"), ident),
                     "tag": _localized(tip["tag"], f"{ident}.tag", 60) if "tag" in tip else None,
                     "topic": _localized(tip["topic"], f"{ident}.topic", 30) if "topic" in tip else None,
                     "level": level, "group": group or "",
                     "items": tuple(_localized(item, f"{ident}.items") for item in items),
                     "source": {"kind": source["kind"], "url": source["url"],
                                "label": _text(source.get("label") or source["kind"], f"{ident}.source.label", 80)},
                     "patch": str(tip.get("patch") or "")})
    return {"source": data.get("source") or {}, "maps": tuple(known or ()), "tips": tuple(tips)}


def validate_community(data):
    """The website's count of anonymous reports: per map the number of reporters and of those who named each
    supply."""
    if not isinstance(data, dict) or data.get("schema") != COMMUNITY_SCHEMA:
        raise ContentError("Ungültige Map-Meldungen.")
    source = data.get("source")
    if not isinstance(source, dict) or not isinstance(source.get("revision"), str) or not source["revision"]:
        raise ContentError("Standskennung der Map-Meldungen fehlt.")
    maps = data.get("maps")
    if not isinstance(maps, dict) or len(maps) > 2000:
        raise ContentError("Ungültige Map-Meldungen.")
    counts = {}
    for map_id, row in maps.items():
        if not isinstance(map_id, str) or not MAP_ID.fullmatch(map_id) or not isinstance(row, dict):
            raise ContentError("Ungültige Map-Meldung.")
        values = {key: row.get(key, 0) for key in ("reports", *REPORTS)}
        if not all(type(value) is int and 0 <= value <= 10_000_000 for value in values.values()):
            raise ContentError(f"{map_id}: ungültige Zahl.")
        counts[map_id] = values
    threshold = data.get("threshold", THRESHOLD)
    if type(threshold) is not int or not 1 <= threshold <= 1000:
        threshold = THRESHOLD
    return {"source": source, "threshold": max(threshold, THRESHOLD), "maps": counts, **accepted_reports(data)}


def accepted_reports(data):
    """{"kinds", "maxKinds"}: what the website takes in a report. Since 18.12.2026 its counts name the kinds and how
    many one report may have; a website that names none takes LEGACY_REPORTS, at most LEGACY_MAX_KINDS. A website
    that takes more points than this Runbook knows gets at most MAX_REPORT_KINDS."""
    kinds, most = data.get("kinds"), data.get("maxKinds")
    if not isinstance(kinds, list) or not all(isinstance(kind, str) for kind in kinds):
        return {"kinds": LEGACY_REPORTS, "maxKinds": LEGACY_MAX_KINDS}
    most = min(most, MAX_REPORT_KINDS) if type(most) is int and most >= 1 else LEGACY_MAX_KINDS
    return {"kinds": tuple(kind for kind in REPORTS if kind in kinds), "maxKinds": most}


def report_kinds(drops, ratings, accepted=LEGACY_REPORTS):
    """The kinds one report sends: the drops, then a step of each rated scale. A website that does not count the
    middle of a scale gets "none" for a run rated only normal, and nothing for a scale rated normal beside other
    points."""
    kinds = [*drops, *(ratings[scale] for scale in RATINGS if ratings.get(scale))]
    sent = [kind for kind in kinds if kind in accepted]
    if kinds and not sent and all(kind in NEUTRAL_REPORTS for kind in kinds) and "none" in accepted:
        return ["none"]
    return sent


def load_tips(path=TIPS_FILE):
    try:
        return validate_tips(json.loads(Path(path).read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {"source": {}, "maps": (), "tips": ()}
    except (OSError, ValueError) as error:
        logging.warning("Map-Tipps konnten nicht geladen werden: %s", error)
        return {"source": {}, "maps": (), "tips": ()}


def clean_note(note):
    """A free note as the website stores it: one line, printable characters, at most NOTE_LIMIT of them."""
    text = "".join(char if char.isprintable() else " " for char in str(note or ""))
    return " ".join(text.split())[:NOTE_LIMIT]


def tip_worth(tip, price_of):
    """(value in Divine Orbs, item) of the dearest item a tip names, or None when the market prices none of them."""
    best = None
    for item in tip.get("items") or ():
        value = price_of(item["en"])
        if value is not None and (best is None or value > best[0]):
            best = (value, item)
    return best


def tip_weight(worth):
    """How often the hideout shows a tip, from its market worth; 0 keeps it out."""
    if worth is None:
        return 1
    value = worth[0]
    return 4 if value >= WORTH_HIGH else 2 if value >= WORTH_MID else 1 if value >= WORTH_LOW else 0


def supply_for_query(query):
    """The supply a search asks for ("runen", "Waystones"), or None."""
    text = " ".join(str(query or "").casefold().split())
    if not text:
        return None
    for supply, words in SEARCH_WORDS.items():
        if text in words:
            return supply
    return None


def _post(path, payload, base=None):
    url = urlsplit(f"{base or api_base()}/{path}")
    connection_type = HTTPSConnection if url.scheme == "https" else HTTPConnection
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json", "Content-Type": "application/json",
               "User-Agent": f"Buildschmiede-Runbook/{BUILD_LABEL}"}
    with website_response(connection_type, url.hostname, url.port, "POST",
                          url.path + ("?" + url.query if url.query else ""), timeout=TIMEOUT, headers=headers,
                          body=body, secure=url.scheme == "https") as response:
        answer = response.read(4096)
    return response.status, answer


def _shown(tip):
    """A verified tip as the views show it."""
    return {"supply": tip["supply"], "text": tip["text"], "badge": "verified", "source": tip["source"], "count": 0,
            "id": tip["id"], "items": tip["items"], "patch": tip["patch"], "tag": tip.get("tag"),
            "level": tip.get("level"), "group": tip.get("group", ""), "regions": tip.get("regions", ()),
            "topic": tip.get("topic")}


def _community_tip(map_id, supply, count):
    """What enough players reported about a map, as the views show it."""
    return {"supply": supply, "text": None, "badge": "community", "source": None, "count": count,
            "id": f"community:{map_id}:{supply}", "items": (), "patch": "", "tag": None, "level": None, "group": "",
            "regions": ()}


class MapTips:
    """Verified tips, the website's report counts (cached in the user folder) and the reports sent today."""

    def __init__(self, directory, *, tips=None, post=_post, fetcher=fetch, clock=time.time):
        self.folder = Path(directory) / "website"
        self.cache = self.folder / "map-tips.json"
        self.log = Path(directory) / "map-reports.json"
        self.verified = tips if tips is not None else load_tips()
        self.post, self.fetcher, self.clock = post, fetcher, clock
        self.lock = Lock()
        self.community = None
        self.checked = 0.0
        self.loading = False
        try:
            self.community = validate_community(json.loads(self.cache.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            logging.info("Map-Meldungen im Cache ungültig, werden ignoriert: %s", error)

    # Website counts ------------------------------------------------------------------------------

    def refresh(self, base=None):
        """Fetch the website's counts (304 while unchanged); keep the last copy on any failure."""
        with self.lock:
            kept = self.community
            self.checked = self.clock()
        try:
            data = validate_community(self.fetcher("map-tips", base, revision=kept["source"]["revision"] if kept else None))
        except NotModified:
            return False
        except (OSError, HTTPException, ContentError) as error:
            logging.info("Map-Meldungen nicht aktualisiert (%s).", error)
            return False
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.cache.with_suffix(".tmp")
        temporary.write_text(json.dumps({"schema": COMMUNITY_SCHEMA, "source": data["source"],
                                         "threshold": data["threshold"], "maps": data["maps"],
                                         "kinds": list(data["kinds"]), "maxKinds": data["maxKinds"]},
                                        ensure_ascii=False) + "\n", encoding="utf-8")
        replace_file(temporary, self.cache)
        with self.lock:
            self.community = data
        return True

    def refresh_soon(self, on_done=None):
        """Fetch the counts in the background at most every REFRESH_SECONDS; on_done runs (in that thread) when
        they changed."""
        with self.lock:
            if self.loading or self.clock() - self.checked < REFRESH_SECONDS:
                return None
            self.loading = True

        def work():
            try:
                changed = self.refresh()
            finally:
                with self.lock:
                    self.loading = False
            if changed and on_done:
                on_done()
        thread = Thread(target=work, name="map-tips", daemon=True)
        thread.start()
        return thread

    def counts(self, map_id):
        with self.lock:
            community = self.community
        return (community or {}).get("maps", {}).get(map_id, {})

    def accepted(self):
        """(kinds, most): what the website takes in one report, from its last counts."""
        with self.lock:
            community = self.community
        return ((community["kinds"], community["maxKinds"]) if community
                else (LEGACY_REPORTS, LEGACY_MAX_KINDS))

    def community_supplies(self, map_id):
        """The supplies players named often enough for this map, with the number of players, most first. Of a
        scale only its leading step counts, and not its middle: a map rated good by 12 and bad by 15 is bad."""
        with self.lock:
            community = self.community
        if not community:
            return []
        row = community["maps"].get(map_id) or {}
        reporters = max(row.get("reports", 0), 1)
        beaten = {kind for scale in RATINGS.values() for kind in scale
                  if any(row.get(other, 0) >= row.get(kind, 0) for other in scale if other != kind)}
        found = [(supply, row.get(supply, 0)) for supply in REPORTS if supply not in NEUTRAL_REPORTS | beaten
                 if row.get(supply, 0) >= community["threshold"] and row.get(supply, 0) / reporters >= MIN_SHARE]
        return sorted(found, key=lambda item: -item[1])

    # Tips ----------------------------------------------------------------------------------------

    def for_map(self, map_id):
        """The tips of one map: verified ones first, then what players report often enough."""
        tips = [{**_shown(tip), "regional": bool(tip["regions"])} for tip in self.verified["tips"]
                if map_id in tip["maps"]]
        # A rule of the map's biome does not hide what players report about the map itself.
        verified = {tip["supply"] for tip in tips if not tip["regional"]}
        tips += [_community_tip(map_id, supply, count) for supply, count in self.community_supplies(map_id)
                 if supply not in verified]
        return tips

    def maps_for(self, supply, query=""):
        """(map id, tip) for every map known to be good for a supply, verified first, then by reports. With a query
        of a base, only the tips naming that item."""
        wanted = " ".join(str(query or "").casefold().split())
        rows, seen = [], set()
        for tip in self.verified["tips"]:
            # A tip with a topic of its own is about that, not the supply: Castaway turns every drop into Gold, so it is
            # no map for much currency (Fabi, 20.12.2026).
            if tip["supply"] != supply or not tip["maps"] or tip["regions"] or tip.get("topic"):
                continue
            if wanted and supply_for_query(wanted) is None and not any(
                    wanted in name.casefold() for item in tip["items"] for name in item.values()):
                continue
            for map_id in tip["maps"]:
                if map_id not in seen:
                    seen.add(map_id)
                    rows.append((map_id, _shown(tip)))
        if supply in REPORTS and (not wanted or supply_for_query(wanted)):
            with self.lock:
                community = self.community
            found = [(map_id, count) for map_id in (community or {}).get("maps", {})
                     for named, count in self.community_supplies(map_id) if named == supply and map_id not in seen]
            rows += [(map_id, _community_tip(map_id, supply, count))
                     for map_id, count in sorted(found, key=lambda item: -item[1])]
        return rows

    def general(self, supply):
        """Verified rules about a supply that hold on every map or every map of a biome."""
        return [tip for tip in self.verified["tips"] if tip["supply"] == supply and (not tip["maps"] or tip["regions"])]

    def item_query(self, query):
        """The supply whose verified tips name an item matching a search ("Warlord Cuirass"), or None."""
        wanted = " ".join(str(query or "").casefold().split())
        if len(wanted) < 4:
            return None
        for tip in self.verified["tips"]:
            if any(wanted in name.casefold() for item in tip["items"] for name in item.values()):
                return tip["supply"]
        return None

    def random_tip(self, rng=random, shown=(), price_of=None):
        """One tip about a map for the hideout or town: a verified one or one enough players reported; tips shown
        lately come last. price_of(English name) gives an item's market value in Divine Orbs: tips about dear items
        come up more often, tips about items the market no longer pays for not at all. None without any."""
        kinds = dict.fromkeys(kind for kind in (*SUPPLIES, *REPORTS) if kind not in NEUTRAL_REPORTS | LOW_REPORTS)
        pool = [(map_id, tip) for supply in kinds for map_id, tip in self.maps_for(supply)]
        # Tips with a topic of their own stand in no supply's list, but still come up here ("Tipp: Gold knapp?").
        pool += [(map_id, _shown(tip)) for tip in self.verified["tips"]
                 if tip.get("topic") and not tip["regions"] for map_id in tip["maps"]]
        weighted = [(row, weight) for row in pool
                    if (weight := tip_weight(tip_worth(row[1], price_of) if price_of else None))]
        if not weighted:
            return None
        fresh = [item for item in weighted if item[0][1]["id"] not in shown] or weighted
        rows, weights = zip(*fresh)
        return rng.choices(rows, weights=weights)[0]

    # Reports -------------------------------------------------------------------------------------

    def _reported(self):
        try:
            data = json.loads(self.log.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        today = date.fromtimestamp(self.clock()).isoformat()
        return {key: value for key, value in data.items() if key == today and isinstance(value, dict)}

    def reported_today(self, map_id):
        """What this Runbook reported for the map today (the kinds, "note" for a note alone), or None."""
        today = date.fromtimestamp(self.clock()).isoformat()
        value = self._reported().get(today, {}).get(map_id)
        value = [value] if isinstance(value, str) else value
        if isinstance(value, list) and value and all(kind in (*REPORTS, "note") for kind in value):
            return tuple(value)
        return None

    def report(self, map_id, kinds, language="de", base=None, *, note=""):
        """Send one anonymous report of the kinds the website takes (at most one step of each scale) and an optional
        note; one per map and day. Returns "sent", "today" (already reported) or "failed"."""
        kinds = (kinds,) if isinstance(kinds, str) else tuple(dict.fromkeys(kinds))
        note = clean_note(note)
        accepted, most = self.accepted()
        if (not MAP_ID.fullmatch(map_id or "") or not all(kind in accepted for kind in kinds)
                or len(kinds) > most or not (kinds or note) or "none" in kinds and len(kinds) > 1
                or sum(kind in DROP_REPORTS for kind in kinds) > MAX_DROP_REPORTS
                or any(sum(kind in scale for kind in kinds) > 1 for scale in RATINGS.values())):
            raise ValueError("Ungültige Meldung.")
        if self.reported_today(map_id):
            return "today"
        payload = {"map": map_id, "supply": kinds[0] if kinds else "note", "supplies": list(kinds), "client": "runbook",
                   "version": VERSION, "language": language}
        if note:
            payload["note"] = note
        try:
            status, _ = self.post("map-report", payload, base)
        except (OSError, HTTPException, ContentError) as error:
            logging.info("Map-Meldung nicht gesendet (%s).", error)
            return "failed"
        if status not in (200, 201, 409):
            logging.info("Map-Meldung abgelehnt (HTTP %s).", status)
            return "failed"
        today = date.fromtimestamp(self.clock()).isoformat()
        log = self._reported()
        log.setdefault(today, {})[map_id] = list(kinds) or ["note"]
        self.log.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.log.with_suffix(".tmp")
        temporary.write_text(json.dumps(log) + "\n", encoding="utf-8")
        replace_file(temporary, self.log)
        return "sent" if status != 409 else "today"
