"""What the price check views derive from the listings: the cheapest price, a selling range and each listing's
values of the chosen modifiers. Plain data, no Tk."""

from dataclasses import dataclass
import math
import re

from poe2_item_actions import (market_default_filters, market_map_filters, market_pseudo_totals, market_trade_bounds,
                               market_weapon_filters, trade_item)
from poe2_market import QUOTE_UNITS, WHOLE_UNITS, format_price, readable_price

# Short names of the usual price currencies; the icon beside them shows which orb it is.
SHORT_UNITS = {"Exalted Orb": ("Erhabene", "Exalted"), "Divine Orb": ("Göttliche", "Divine"),
               "Chaos Orb": ("Chaos", "Chaos"), "Orb of Annulment": ("Annullierung", "Annulment")}
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
# Listings within this share of the cheapest price count as priced like it.
ALIKE = .01
# The selling range runs from the cheapest listing to the fourth cheapest, within the cheaper half of the listings.
RANGE_DEPTH = 4
# How far a price may move when it becomes a whole number of a currency: the trade takes whole numbers only (Fabi's
# variant C, 20.12.2026: "1,4 Chaos" cannot be listed).
LISTABLE_LOSS = .1


# Words a short modifier name can do without, in both languages: "+26 to Strength" names "Strength".
FILLER = {"adds", "to", "total", "increased", "zu", "fügt", "angriffen", "bis", "hinzu", "erhöhte", "erhöhter",
          "erhöhtes", "erhöhten", "insgesamt", "gesamte", "gesamter", "gesamtes", "gesamten", "gesamtem"}
# German adjectives keep the case of "zu maximalem Mana"; on a chip they read as in a heading.
SHORTER = {"maximum": "max.", "maximalem": "max.", "maximalen": "max.", "maximaler": "max.", "maximales": "max.",
           "allen": "alle", "Elementarwiderständen": "Elementarwiderstände", "Widerständen": "Widerstände",
           "Attributen": "Attribute"}
SHORT_LENGTH = 26


def short_label(text, limit=SHORT_LENGTH):
    """A modifier without its numbers and filler words, cut to `limit` characters: chips and table headings. The
    roll range of advanced text goes, too: "+11(10-13)% to Chaos Resistance" is "Chaos Resistance"."""
    text = re.sub(r"\(-?\d[\d.,]*--?\d[\d.,]*\)", "", text)
    words = [SHORTER.get(word, word) for word in re.sub(r"[+-]?\d+(?:[.,]\d+)?\s*%?", " ", text).split()
             if word.casefold().strip("()") not in FILLER and word not in ("%", "+", "-", "–")]
    label = " ".join(words).rstrip(":") or text
    return label if len(label) <= limit else label[:limit - 1].rstrip() + "…"


def unit_label(currency, language):
    """The short name of a currency: German only in German, Hybrid names it as the game does in English."""
    names = SHORT_UNITS.get(currency)
    return names[language != "de"] if names else currency


def price_text(value, language, unit=None):
    """A price of `unit` as the HUD's market prices write it (poe2_market.format_price, Fabi 20.12.2026: the price
    check follows the HUD, "0,0034 [Divine]" reads "<0,1"): Exalted and Chaos Orbs whole, any other currency with
    one decimal. Without a unit, as the windows outside the price check still write it: whole numbers from 10, one
    decimal below, two below 1; below 0.1 two digits that are not zero, so a scroll worth 0.0126 Exalted Orbs reads
    0.013 instead of 0.01."""
    if unit is not None:
        return format_price(value, language, unit)
    if value >= 10:
        text = f"{round(value):d}"
    elif value >= 1:
        text = f"{round(value, 1):g}"
    elif value >= .1 or value <= 0:
        text = f"{round(value, 2):g}"
    else:
        text = f"{value:.{1 - math.floor(math.log10(value))}f}".rstrip("0")
    return text.replace(".", ",") if language != "en" else text


@dataclass(frozen=True)
class PriceSummary:
    """The listings' prices in the currency of the cheapest one; with exchange rates an Exalted price worth a Chaos
    Orb or more in Chaos Orbs (poe2_market.readable_price, Fabi 19.12.2026: "21 Chaos", not "300 Ex"). `values`
    holds each listing's price in list order, None where it cannot be compared (another currency without exchange
    rates)."""
    count: int
    amount: float
    currency: str
    alike: int
    values: tuple

    @property
    def known(self):
        return sorted(value for value in self.values if value is not None)

    def sell_range(self):
        """(low, high): quick sale at the cheapest price, patient sale at the fourth cheapest; with few listings
        within the cheaper half, so one expensive listing does not stretch the range."""
        known = self.known
        if not known:
            return None
        return known[0], known[min(RANGE_DEPTH, (len(known) + 1) // 2) - 1]

    def next_price(self):
        """The first price above the cheapest one, None if all match."""
        return next((value for value in self.known if value > self.known[0] * (1 + ALIKE)), None)


def _rate(rates, currency):
    value = (rates or {}).get(currency)
    return float(value) if type(value) in (int, float) and value > 0 else None


def _amounts(value, currency, rates):
    """(amount, currency) of a price of `value` `currency` in each of Divine, Chaos and Exalted Orbs and its own
    currency that `rates` knows, the most valuable first; without its own rate only as it is."""
    own = _rate(rates, currency)
    units = [currency]
    if own:
        units = sorted(dict.fromkeys((*(unit for unit in QUOTE_UNITS if _rate(rates, unit)), currency)),
                       key=lambda unit: -_rate(rates, unit))
    return [(value if unit == currency else value * own / _rate(rates, unit), unit) for unit in units]


def shown_price(value, currency, rates=None, *, loss=LISTABLE_LOSS):
    """(amount, currency) a converted price reads in (Fabi, 20.12.2026): as poe2_market.readable_unit the most
    valuable of Divine, Chaos and Exalted Orbs and its own currency the price is worth at least one of, but only where
    its number as format_price writes it (whole, or one decimal in Divine Orbs) lies within `loss` of the price.
    1,43 Chaos Orbs read "10 [Exalted]", not "1 [Chaos]"; 1,5 Divine Orbs stay. Below every such number the least
    valuable, as it is: 0,3 Exalted Orbs read "<1"."""
    amounts = _amounts(value, currency, rates)
    for amount, unit in amounts:
        step = 1 if unit in WHOLE_UNITS else .1
        shown = math.floor(amount / step + .5) * step
        if amount >= 1 and abs(shown - amount) <= loss * amount:
            return amount, unit
    return amounts[-1]


def shown_quote(quote):
    """A market quote (poe2_market.MarketQuote) in the currency it reads in as the HUD writes prices (shown_price):
    10 Exalted Orbs as "10 [Exalted]", not as 1,43 Chaos Orbs, "1 [Chaos]" (Fabi, 20.12.2026)."""
    if not quote.values:
        return quote.priced_in(None)
    auto = quote.priced_in(None)
    rates = {unit: 1 / value for unit, value in quote.values if value}
    return quote.priced_in(shown_price(auto.value, auto.unit, rates)[1])


def count_text(value, language):
    """How many of an item one orb buys, "310" or "2,5": whole from 10 on, one decimal below, as format_price writes
    Chaos and Divine Orbs."""
    return format_price(value, language, "Chaos Orb" if value >= 10 else "Divine Orb")


def shown_text(value, currency, rates, language):
    """(text, currency) of shown_price: "10", "Exalted Orb"."""
    amount, unit = shown_price(value, currency, rates)
    return price_text(amount, language, unit), unit


def listable_price(value, currency, rates=None, *, loss=LISTABLE_LOSS):
    """(whole number, currency) a player lists a price of `value` `currency` for (Fabi's variant C, 20.12.2026): in
    the most valuable of Divine, Chaos and Exalted Orbs and the price's own currency whose nearest whole number lies
    within `loss` of the price. With 1 Chaos Orb at 7 Exalted Orbs, 1.4 Chaos Orbs list for 10 Exalted Orbs (1 Chaos
    Orb would lose 29 %), 2 Chaos Orbs stay 2 and 1.5 Divine Orbs list in Chaos Orbs. Below every such number the
    least valuable of them, at least 1: an item worth 0.3 Exalted Orbs lists for 1. Without exchange rates the price
    keeps its currency. `rates` holds each currency's value in any one unit, as market_exchange_rates gives it."""
    amounts = _amounts(value, currency, rates)
    for amount, unit in amounts:
        whole = math.floor(amount + .5)
        if whole >= 1 and abs(whole - amount) <= loss * amount:
            return whole, unit
    amount, unit = amounts[-1]
    return max(1, math.floor(amount + .5)), unit


def sale_prices(low, high, currency, rates=None):
    """("Schnell weg", "Mit Geduld") of a selling range from `low` to `high` `currency`, each as a player lists it
    (listable_price): the first from the cheapest comparable listing, the second from the top of the range. The second
    is None where it would not list for more than the first, as with a single listing; both may differ in currency."""
    quick, patient = listable_price(low, currency, rates), listable_price(high, currency, rates)

    def worth(price):
        return price[0] * (_rate(rates, price[1]) or 1)

    return (quick, patient) if worth(patient) > worth(quick) * (1 + 1e-9) else (quick, None)


def sale_range(quick, patient):
    """The two prices of sale_prices as the old range with the same whole numbers (option "Spanne", Fabi,
    20.12.2026): (number, currency) parts, one "10–14" where both list in one currency, "10" and "2" where they do not
    ("10 [Exalted] – 2 [Chaos]"), the quick price alone without a patient one."""
    if patient is None:
        return ((str(quick[0]), quick[1]),)
    if patient[1] == quick[1]:
        return ((f"{quick[0]}–{patient[0]}", quick[1]),)
    return ((str(quick[0]), quick[1]), (str(patient[0]), patient[1]))


def listed_text(price, language):
    """"10 Erhabene": a listable price with its currency's short name, which the prose shows as the currency's
    picture."""
    amount, currency = price
    return f"{amount} {unit_label(currency, language)}"


def summarize_prices(prices, rates=None):
    """A PriceSummary of (amount, currency) per listing, or None without a usable price.

    With exchange rates all listings in a currency with a rate compare, and the summary names them in the unit the
    cheapest one reads best in (readable_price); without them only those in the first listing's currency, as
    listed."""
    prices = [(float(amount), currency) for amount, currency in prices
              if type(amount) in (int, float) and amount > 0 and currency]
    if not prices:
        return None
    worth = [amount * rate if (rate := _rate(rates, currency)) else None for amount, currency in prices]
    if any(value is not None for value in worth):
        cheapest = min((index for index, value in enumerate(worth) if value is not None), key=worth.__getitem__)
        amount, currency = readable_price(*prices[cheapest], rates)
        unit = worth[cheapest] / amount
        # A listing in the summary's own currency keeps its amount as listed, without rounding errors.
        values = tuple(None if value is None else listed if kind == currency else value / unit
                       for value, (listed, kind) in zip(worth, prices))
    else:
        currency = prices[0][1]
        values = tuple(amount if unit == currency else None for amount, unit in prices)
        amount = min(value for value in values if value is not None)
    alike = sum(value is not None and value <= amount * (1 + ALIKE) for value in values)
    return PriceSummary(len(prices), amount, currency, alike, values)


def _roll(row):
    """A modifier's value as one number: the roll, or the middle of a damage range such as "Adds 4 to 7"."""
    lower, upper = market_trade_bounds(row, 0)
    if lower is None:
        return upper
    if upper is None or upper == lower:
        return lower
    return (lower + upper) / 2


def _shown(row, value):
    """The value as the line prints it: "4–7" for a damage range, the roll otherwise."""
    numbers = NUMBER.findall(row.text)
    if row.group not in ("weapon", "map") and 1 <= len(numbers) <= 2:
        return "–".join(numbers)
    return f"{value:g}"


def _stat(ident):
    """The stat of a filter id without its kind: "explicit.stat_1" and "fractured.stat_1" are the same stat."""
    return ident.split(".", 1)[-1]


def modifier_values(gear):
    """{filter id: (number, text)} for each modifier, total and weapon value of an item, as the price check
    reads its own item. Empty when the item text is not readable."""
    listing = trade_item(gear) if gear else None
    if listing is None:
        return {}
    rows = [*market_default_filters(listing), *market_map_filters(listing), *market_weapon_filters(listing),
            *(total.row for total in market_pseudo_totals(listing))]
    values = {}
    for row in rows:
        try:
            value = _roll(row)
        except ValueError:
            continue
        if value is not None:
            values.setdefault(row.id, (value, _shown(row, value)))
    return values


def value_of(values, ident):
    """The listing's value of a filter, also when the listing has the stat as another kind (fractured …)."""
    if ident in values:
        return values[ident]
    stat = _stat(ident)
    return next((found for key, found in values.items() if _stat(key) == stat and "." in key), None)


def row_value(row):
    """The item's own value of a filter row, None without a single number."""
    try:
        return _roll(row)
    except ValueError:
        return None
