"""The example ring of the price check views and the title of the note on the key that checks an item's price.

The note itself is the price check page of the news window (poe2_onboarding_ui): the real price check window with
this ring and made-up listings beside it, instead of the window drawn by hand before (Fabi, 18.12.2026)."""

# The example as the game copies it; item_card shows its mods in the HUD's language.
SAMPLE_ITEM = """Item Class: Rings
Rarity: Rare
Doom Loop
Amethyst Ring
--------
Requires: Level 56
--------
Item Level: 81
--------
+153 to maximum Mana
+16% to all Elemental Resistances
+12% to Lightning Resistance"""


def item_check_title(key, language):
    """Title of the note for the key that opens "Item prüfen"."""
    return f"Check prices with {key}" if language == "en" else f"Preise prüfen mit {key}"
