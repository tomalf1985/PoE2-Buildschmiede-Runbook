"""Guide shortcut names and parsing of configurable keys.

Platform neutral: named keys use Windows virtual-key codes where possible.
Printable symbols are resolved against the native keyboard layout.
"""

from __future__ import annotations

import re
from concurrent.futures import Future
from queue import Empty, SimpleQueue
from time import monotonic


HIDEOUT_ACTION = 19
HIDEOUT_COMMAND = "/hideout"
ITEM_CHECK_ACTION = 13
# The key "Item prüfen" had in 1.0.1 and 1.0.2; profiles still holding it move to Alt+E once.
ITEM_CHECK_OLD_DEFAULT = "Strg+D"
# Internal: "Item prüfen" was pressed in game, which copies the item under the mouse (Ctrl+C) along.
ITEM_COPY_ACTION = 20
# How long the item check in game waits for the player to let go of its keys before it copies.
ITEM_COPY_WAIT = 2.0
# The second Ctrl+C, sent when the game missed the first, holds its keys longer, and its answer is awaited this long
# (s, the first one's .45): at a vendor with both inventories open the game missed both quick tries in nine of ten
# presses (HotteMaxx, 20.12.2026).
ITEM_COPY_RETRY_WAIT = .9
# Opens the search and lets the player type right away, even while the HUD is locked.
SEARCH_FOCUS_ACTION = 21
# Internal: Escape, or B alone on a controller, closes the newest price check window, also with the game in front.
PRICE_CLOSE_ACTION = 22
PRICE_CLOSE_KEY = 0x1B  # Escape
PRICE_CLOSE_PAD = 0x2000  # B, the controller's "back"
# With the Runeshape book open: reads it once and shows each reward's price beside it (poe2_runeshape_ui).
RUNESHAPE_ACTION = 23
# Folds the HUD into its round Runbook button and opens it again from there; no key until the player sets one.
BUBBLE_ACTION = 24
# The item filter (poe2_item_filter_ui): in game the item under the mouse comes along as with "Item prüfen" and its
# pop-up opens; without an item the filter window (Fabi, 19.12.2026).
ITEM_FILTER_ACTION = 30
# Internal: the item filter key was pressed in game, which copies the item under the mouse along.
ITEM_FILTER_COPY_ACTION = 31
# Keys that let the game copy the item under the mouse first, and what follows the copy.
ITEM_COPY_ACTIONS = {ITEM_CHECK_ACTION: ITEM_COPY_ACTION, ITEM_FILTER_ACTION: ITEM_FILTER_COPY_ACTION}
# The Runbook key (Fabi, 20.12.2026): "Item prüfen" and "Runenbuch-Preise lesen" may share one key, no other two
# actions. Only "Item prüfen" goes to the native layer then; in game its copy and the book's reading start together
# (poe2_runeshape_ui.RuneshapeReader.runbook_key), and an item under the mouse wins.
RUNBOOK_KEY_ACTIONS = (ITEM_CHECK_ACTION, RUNESHAPE_ACTION)
HUD_HOTKEYS = {1: ("HUD anzeigen / verbergen", "F8"), 2: ("HUD bearbeiten", "F9"),
               3: ("Overlay beenden", "F10"), 4: ("Bedienung zurückholen", "Strg+Umschalt+F9"),
               5: ("Start / Pause / Weiter", ""), 6: ("Timer zurücksetzen", ""),
               7: ("Boss-Zeit Start / Stopp", ""), 8: ("Optionen öffnen", ""),
               9: ("HUD-Inhalte ein- / ausblenden", ""),
               BUBBLE_ACTION: ("Runbook zum Icon minimieren / öffnen", ""),
               10: ("Nachschlagen öffnen", ""),
               SEARCH_FOCUS_ACTION: ("In die Suche springen", "Strg+Umschalt+F"),
               11: ("Kompakt / Ausführlich umschalten", ""),
               12: ("Maus bei gesperrtem HUD durchlassen", ""),
               ITEM_CHECK_ACTION: ("Item prüfen öffnen", "Alt+E"), 14: ("Marktpreise öffnen", ""),
               15: ("Atlas öffnen", ""), 16: ("Build-Guide öffnen", ""),
               17: ("Zurück im Runbook", ""), 18: ("Zweitmonitor-Modus umschalten", ""),
               HIDEOUT_ACTION: ("Zum Versteck reisen (/hideout)", ""),
               RUNESHAPE_ACTION: ("Runenbuch-Preise lesen", "Alt+R"),
               ITEM_FILTER_ACTION: ("Itemfilter: Item ausblenden / bearbeiten", "Alt+F")}

TIMER_HOTKEY_ACTIONS = {5, 6, 7}
ADVANCED_HOTKEY_ACTIONS = {13, 14, 15, 16, 17, 18}
SYMBOL_KEY = 0x10000
KEYPAD_ENTER = 0x100
# Controller buttons pressed together: binding (0, PAD_KEY | mask). The mask uses the XInput button bits, the two
# triggers take the bits above them. Text form "Pad LB+A", in German "Pad Ansicht+Y".
PAD_KEY = 0x1000000
PAD_MASK = 0x3FFFF
PAD_TRIGGERS = (0x10000, 0x20000)  # LT, RT
# Display order: shoulder buttons and View first, the face buttons last, as the combination is pressed.
PAD_BUTTONS = (
    (0x0100, ("LB", "LB"), ("LB", "L1")),
    (0x0200, ("RB", "RB"), ("RB", "R1")),
    (0x10000, ("LT", "LT"), ("LT", "L2")),
    (0x20000, ("RT", "RT"), ("RT", "R2")),
    (0x0020, ("Ansicht", "View"), ("VIEW", "ANSICHT", "BACK", "SELECT", "SHARE")),
    (0x0010, ("Menü", "Menu"), ("MENU", "MENÜ", "START", "OPTIONS")),
    (0x0040, ("L3", "L3"), ("L3", "LS")),
    (0x0080, ("R3", "R3"), ("R3", "RS")),
    (0x0001, ("Oben", "Up"), ("UP", "OBEN", "HOCH", "DPADUP")),
    (0x0002, ("Unten", "Down"), ("DOWN", "UNTEN", "RUNTER", "DPADDOWN")),
    (0x0004, ("Links", "Left"), ("LEFT", "LINKS", "DPADLEFT")),
    (0x0008, ("Rechts", "Right"), ("RIGHT", "RECHTS", "DPADRIGHT")),
    (0x1000, ("A", "A"), ("A", "KREUZ", "CROSS")),
    (0x2000, ("B", "B"), ("B", "KREIS", "CIRCLE")),
    (0x4000, ("X", "X"), ("X", "QUADRAT", "SQUARE")),
    (0x8000, ("Y", "Y"), ("Y", "DREIECK", "TRIANGLE")),
)
PAD_ALIASES = {alias: mask for mask, _, aliases in PAD_BUTTONS for alias in aliases}
PAD_KNOWN = sum(mask for mask, _, _ in PAD_BUTTONS)  # drivers may set bits XInput leaves unused
PAD_PREFIX = re.compile(r"(?i)^\s*(?:pad|controller|gamepad)\s*:?\s+")

MODIFIERS = {"ALT": 1, "CTRL": 2, "CONTROL": 2, "STRG": 2, "SHIFT": 4, "UMSCHALT": 4,
             "WIN": 8, "WINDOWS": 8, "SUPER": 8, "META": 8}
NAMED_KEYS = {
    0x08: ("BACKSPACE", "RÜCKTASTE", "RÜCKSCHRITT"),
    0x09: ("TAB", "TABULATOR"),
    0x0C: ("CLEAR",),
    0x0D: ("ENTER", "RETURN", "EINGABE"),
    0x13: ("PAUSE", "BREAK"),
    0x14: ("CAPSLOCK", "FESTSTELLTASTE"),
    0x1B: ("ESC", "ESCAPE"),
    0x20: ("SPACE", "SPACEBAR", "LEER", "LEERTASTE"),
    0x21: ("PAGEUP", "PGUP", "BILDAUF", "BILDHOCH"),
    0x22: ("PAGEDOWN", "PGDN", "BILDAB", "BILDRUNTER"),
    0x23: ("END", "ENDE"),
    0x24: ("HOME", "POS1"),
    0x25: ("LEFT", "ARROWLEFT", "LINKS", "PFEILLINKS"),
    0x26: ("UP", "ARROWUP", "OBEN", "PFEILHOCH", "PFEILOBEN"),
    0x27: ("RIGHT", "ARROWRIGHT", "RECHTS", "PFEILRECHTS"),
    0x28: ("DOWN", "ARROWDOWN", "UNTEN", "PFEILRUNTER", "PFEILUNTEN"),
    0x2C: ("PRINTSCREEN", "PRINT", "PRTSC", "DRUCK"),
    0x2D: ("INSERT", "INS", "EINFG", "EINFÜGEN"),
    0x2E: ("DELETE", "DEL", "ENTF", "ENTFERNEN"),
    0x5D: ("MENU", "CONTEXTMENU", "MENÜ", "KONTEXTMENÜ"),
    0x6A: ("NUMMULTIPLY", "NUMASTERISK", "NUMMAL"),
    0x6B: ("NUMADD", "NUMPLUS"),
    0x6C: ("NUMSEPARATOR",),
    0x6D: ("NUMSUBTRACT", "NUMMINUS"),
    0x6E: ("NUMDECIMAL", "NUMDOT", "NUMPUNKT", "NUMKOMMA"),
    0x6F: ("NUMDIVIDE", "NUMSLASH", "NUMGETEILT"),
    0x90: ("NUMLOCK", "NUM"),
    0x91: ("SCROLLLOCK", "ROLLEN"),
    0xA6: ("BROWSERBACK",),
    0xA7: ("BROWSERFORWARD",),
    0xA8: ("BROWSERREFRESH",),
    0xA9: ("BROWSERSTOP",),
    0xAA: ("BROWSERSEARCH",),
    0xAB: ("BROWSERFAVORITES",),
    0xAC: ("BROWSERHOME",),
    0xAD: ("VOLUMEMUTE", "MUTE", "STUMM"),
    0xAE: ("VOLUMEDOWN", "LEISER"),
    0xAF: ("VOLUMEUP", "LAUTER"),
    0xB0: ("MEDIANEXT", "NEXTTRACK"),
    0xB1: ("MEDIAPREVIOUS", "PREVIOUSTRACK"),
    0xB2: ("MEDIASTOP",),
    0xB3: ("MEDIAPLAYPAUSE", "PLAYPAUSE"),
    0xB4: ("LAUNCHMAIL", "MAIL"),
    KEYPAD_ENTER: ("NUMENTER", "NUMEINGABE", "NUMRETURN"),
}
KEY_ALIASES = {alias: key for key, aliases in NAMED_KEYS.items() for alias in aliases}
KEY_ALIASES.update({f"NUM{digit}": 0x60 + digit for digit in range(10)})

# Pressed keys as the hotkey fields write them: Tk keysym -> (German, English). Every name parses above.
MODIFIER_KEYSYMS = {"Control_L": "ctrl", "Control_R": "ctrl", "Shift_L": "shift", "Shift_R": "shift",
                    "Alt_L": "alt", "Alt_R": "alt", "Meta_L": "alt", "Meta_R": "alt",
                    "Win_L": "win", "Win_R": "win", "Super_L": "win", "Super_R": "win"}
MODIFIER_NAMES = {"ctrl": ("Strg", "Ctrl"), "alt": ("Alt", "Alt"), "shift": ("Umschalt", "Shift"),
                  "win": ("Win", "Win")}
KEYSYM_NAMES = {
    "Return": ("Eingabe", "Enter"), "KP_Enter": ("NumEingabe", "NumEnter"), "space": ("Leertaste", "Space"),
    "Prior": ("BildAuf", "PageUp"), "Next": ("BildAb", "PageDown"), "Home": ("Pos1", "Home"),
    "End": ("Ende", "End"), "Insert": ("Einfg", "Insert"), "Delete": ("Entf", "Delete"),
    "BackSpace": ("Rücktaste", "Backspace"), "Left": ("Links", "Left"), "Right": ("Rechts", "Right"),
    "Up": ("Oben", "Up"), "Down": ("Unten", "Down"), "Pause": ("Pause", "Pause"),
    "Print": ("Druck", "PrintScreen"), "Scroll_Lock": ("Rollen", "ScrollLock"), "Num_Lock": ("Num", "NumLock"),
    "Caps_Lock": ("Feststelltaste", "CapsLock"), "Menu": ("Menü", "Menu"), "App": ("Menü", "Menu"),
    "KP_Add": ("NumPlus", "NumAdd"), "KP_Subtract": ("NumMinus", "NumSubtract"),
    "KP_Multiply": ("NumMal", "NumMultiply"), "KP_Divide": ("NumGeteilt", "NumDivide"),
    "KP_Decimal": ("NumKomma", "NumDecimal"), "KP_Separator": ("NumKomma", "NumDecimal"),
    # Keypad without NumLock: the keys of the navigation block.
    "KP_Prior": ("BildAuf", "PageUp"), "KP_Next": ("BildAb", "PageDown"), "KP_Home": ("Pos1", "Home"),
    "KP_End": ("Ende", "End"), "KP_Insert": ("Einfg", "Insert"), "KP_Delete": ("Entf", "Delete"),
    "KP_Left": ("Links", "Left"), "KP_Right": ("Rechts", "Right"), "KP_Up": ("Oben", "Up"),
    "KP_Down": ("Unten", "Down"),
}


def pad_mask(text):
    """Button mask of a controller text such as "Pad LB+A", 0 for a controller text with an unknown button, None
    for keyboard text."""
    if not PAD_PREFIX.match(text):
        return None
    mask = 0
    for piece in PAD_PREFIX.sub("", text).split("+"):
        name = re.sub(r"[\s_-]+", "", piece.upper())
        if name not in PAD_ALIASES:
            return 0
        mask |= PAD_ALIASES[name]
    return mask


def pad_text(mask, english=False):
    """"Pad LB+A" for held buttons, in the HUD's language."""
    names = [pair[english] for bit, pair, _ in PAD_BUTTONS if mask & bit]
    return "Pad " + "+".join(names) if names else ""


def is_pad_binding(binding):
    return binding[1] >= PAD_KEY


class PadPresses:
    """Which controller combinations were just pressed. An action fires once, when all of its buttons are held.

    Part of a larger bound combination (Pad Y next to Pad Ansicht+Y) fires when its buttons are let go, and only if
    the larger one was not completed meanwhile: buttons pressed "together" reach the pad tens of milliseconds apart.
    """

    def __init__(self):
        self.masks = {}
        self.down = set()
        self.armed = set()

    def update(self, masks, buttons):
        held = {action for action, mask in masks.items() if mask and buttons & mask == mask}
        if masks != self.masks:
            # New or changed bindings wait until their buttons were let go, like the keyboard fallback.
            self.masks, self.down, self.armed = dict(masks), held, set()
            return []
        larger = {action: {other for other, mask in masks.items()
                           if mask != masks[action] and mask & masks[action] == masks[action]} for action in held}
        fired = []
        for action in sorted(held - self.down):
            (self.armed.add if larger[action] else fired.append)(action)
        for action in sorted(self.armed):
            if action in held and not larger[action] & held:
                continue
            self.armed.discard(action)
            if action not in held:
                fired.append(action)
        self.down = held
        return sorted(fired)


class PadCapture:
    """A hotkey field takes the controller combination pressed while it has focus: the largest set of buttons held
    together, once all of them are let go. Buttons held when the field got focus count only after their release, so
    a trigger that never quite returns to rest does not block the field."""

    def __init__(self, buttons):
        self.ignored = (buttons or 0) & PAD_KNOWN
        self.seen = 0

    def update(self, buttons):
        buttons = (buttons or 0) & PAD_KNOWN
        self.ignored &= buttons
        buttons &= ~self.ignored
        if buttons:
            if buttons.bit_count() > self.seen.bit_count():
                self.seen = buttons
            return None
        mask, self.seen = self.seen, 0
        return mask or None


def pad_close_pressed(before, buttons, masks):
    """B just pressed on its own closes the newest price window. Held with another button it belongs to that
    combination, and a bound "Pad B" keeps its action."""
    return (buttons == PRICE_CLOSE_PAD and not before & PRICE_CLOSE_PAD
            and PRICE_CLOSE_PAD not in masks.values())


def display_hotkey(text, english=False):
    """A saved key in the HUD's language: Strg+D reads Ctrl+D in English and the other way round."""
    if (mask := pad_mask(text)) is not None:
        return pad_text(mask, english) if mask else text.strip()
    names = {alias.upper(): pair for pair in MODIFIER_NAMES.values() for alias in pair}
    names.update({"CONTROL": MODIFIER_NAMES["ctrl"], "UMSCHALT": MODIFIER_NAMES["shift"]})
    prefix, name = _parts(text.strip())
    return "+".join([*(names[piece.upper()][english] if piece.upper() in names else piece for piece in prefix),
                     name]) if text.strip() else ""


def pressed_hotkey(keysym, char, modifiers, english=False, *, virtual_key=None):
    """Field text for a key pressed in a hotkey field, None while only modifiers are down or for unknown keys.

    modifiers: names from MODIFIER_KEYSYMS ("ctrl", "alt", "shift", "win") held with the key. virtual_key: the
    Windows virtual-key code (Tk's keycode there); it names digits and letters that Shift turned into symbols.
    """
    if virtual_key is not None and (0x30 <= virtual_key <= 0x39 or 0x41 <= virtual_key <= 0x5A) \
            and not re.fullmatch(r"[A-Za-z0-9]", keysym) and keysym not in KEYSYM_NAMES:
        keysym = chr(virtual_key)
    if keysym in MODIFIER_KEYSYMS or keysym in ("ISO_Level3_Shift", "Mode_switch"):
        return None
    if re.fullmatch(r"F(?:[1-9]|1[0-9]|2[0-4])", keysym):
        name = keysym
    elif re.fullmatch(r"KP_[0-9]", keysym):
        name = "Num" + keysym[3:]
    elif keysym in KEYSYM_NAMES:
        name = KEYSYM_NAMES[keysym][english]
    elif len(keysym) == 1 and keysym.isalnum() and keysym.isascii():
        name = keysym.upper()
    elif char and len(char) == 1 and char.isprintable() and not char.isspace() and "shift" not in modifiers:
        # Symbols of the native layout such as # or ß; parsing resolves them against the same layout.
        name = char.upper() if char.isalpha() else char
    else:
        return None
    order = [MODIFIER_NAMES[mod][english] for mod in ("ctrl", "alt", "shift", "win") if mod in modifiers]
    return "+".join([*order, name])


class HotkeyRegistrationError(ValueError):
    def __init__(self, reason, action=None):
        self.reason = reason
        self.action = action
        super().__init__({
            "layout": "{key} kann auf dieser Tastatur nicht als eigenes globales Tastenkürzel verwendet werden.",
            "duplicate": "{key} ist im Guide bereits belegt.",
            "busy": "{key} konnte nicht global registriert werden. Die Taste oder Kombination ist möglicherweise belegt.",
            "worker": "Globale Tastenkürzel sind momentan nicht verfügbar.",
        }[reason])


class HotkeyUpdates:
    """Submit a preference change to the thread which owns the native hotkeys."""

    def __init__(self):
        self.requests = SimpleQueue()

    def apply(self, bindings):
        result = Future()
        self.requests.put((bindings, result))
        try:
            result.result(timeout=1)
        except TimeoutError:
            if result.cancel():
                raise HotkeyRegistrationError("worker") from None
            # A started update must finish before another change can use its result.
            result.result()

    def take(self):
        while True:
            try:
                bindings, result = self.requests.get_nowait()
            except Empty:
                return None, None
            if result.set_running_or_notify_cancel():
                return bindings, result


class HideoutHotkey:
    """Keep the request bound to the game that was focused when the key was pressed.

    With ``ready`` (a threading.Event) the keys also wait until the guide is prepared for what the game answers.
    """

    def __init__(self, active_window, released, send, ready=None, wait=1.0):
        self.active_window = active_window
        self.released = released
        self.send = send
        self.ready = ready
        self.wait = wait
        self.pending = None

    def press(self, key):
        if target := self.active_window():
            if self.ready is not None:
                self.ready.clear()
            self.pending = target, key, monotonic() + self.wait
            return True
        return False

    def poll(self):
        if self.pending is None:
            return
        target, key, deadline = self.pending
        if monotonic() >= deadline or self.active_window() != target:
            self.pending = None
        elif self.released(key) and (self.ready is None or self.ready.is_set()):
            self.pending = None
            self.send(target)


def copied_text(sequence, read_sequence, read_text, previous):
    """The text a copy in game put on the clipboard, or None while there is none.

    sequence: the clipboard's copy counter noted before the copy, None without one (X11); read_sequence() reads it
    now, read_text() the clipboard. With a counter only a changed counter counts, and the text must lie between two
    equal readings of it: read just before a copy that lands meanwhile, it is the item before. Without a counter only
    a changed text counts. The item before is never handed out as the copied one (HotteMaxx, 20.12.2026: at a vendor
    the game copied nothing, and the item checked before showed again)."""
    if sequence is not None:
        counter = read_sequence()
        if counter == sequence:
            return None
        text = read_text()
        if read_sequence() != counter:
            return None
    else:
        text = read_text()
        if text == previous:
            return None
    return text if text.strip() else None


def _parts(text):
    if text == "+":
        return [], "+"
    *prefix, name = [piece.strip() for piece in text.split("+")]
    if not name and prefix and not prefix[-1]:
        return prefix[:-1], "+"
    return prefix, name


def _key_code(name):
    upper = name.upper()
    if re.fullmatch(r"F(?:[1-9]|1[0-9]|2[0-4])", upper):
        return 0x6F + int(upper[1:])
    if re.fullmatch(r"[A-Z0-9]", upper):
        return ord(upper)
    if len(name) == 1 and name.isprintable():
        lower = name.lower()
        return SYMBOL_KEY + ord(lower if len(lower) == 1 else name)
    named = re.sub(r"[\s_-]+", "", upper)
    for prefix in ("NUMPAD", "KEYPAD", "ZIFFERNBLOCK", "ZAHLENBLOCK"):
        if named.startswith(prefix):
            named = "NUM" + named[len(prefix):]
            break
    return KEY_ALIASES.get(named)


def hotkey_binding(text):
    """(modifiers, key) of one key text in German or English, or None if it is empty or unknown."""
    try:
        return timer_bindings({ITEM_CHECK_ACTION: text}).get(ITEM_CHECK_ACTION)
    except ValueError:
        return None


def shared_runbook_key(keys):
    """Whether "Item prüfen" and "Runenbuch-Preise lesen" share one key, the Runbook key. Compares the keys as
    parsed: Strg+R and Ctrl+R are one key. `keys`: {action: key text}."""
    item, book = (hotkey_binding(str(keys.get(action) or "")) for action in RUNBOOK_KEY_ACTIONS)
    return item is not None and item == book


def saved_hotkeys(saved):
    """{action: key} of a profile's saved keys ({"1": "F8", ...}), defaults for the rest. A shortcut added after the
    profile saved its keys gets its default only if no other action uses that key: the clash would otherwise reset
    every key the player chose."""
    saved = saved if isinstance(saved, dict) else {}
    keys = {action: str(saved.get(str(action), default)) for action, (_, default) in HUD_HOTKEYS.items()}
    for action, (_, default) in HUD_HOTKEYS.items():
        if not saved or not default or str(action) in saved:
            continue
        try:
            timer_bindings({other: key for other, key in keys.items() if other != action})
        except ValueError:
            continue  # another key is broken; loading resets the keys as before
        try:
            timer_bindings(keys)
        except ValueError:
            keys[action] = ""
        else:
            if action in RUNBOOK_KEY_ACTIONS and shared_runbook_key(keys):
                keys[action] = ""  # a default never makes the Runbook key, the player does
    return keys


def _parsed_binding(text, translate=str):
    """(modifiers, key) of one key text; ValueError with the field's message where it is not a key."""
    mask = pad_mask(text)
    if mask is not None:
        if not mask:
            raise ValueError(translate("Unbekannter Controller-Knopf: {key}. Nutze z. B. Pad LB+A.").format(key=text))
        return 0, PAD_KEY | mask
    prefix, name = _parts(text)
    if any(piece.upper() not in MODIFIERS for piece in prefix):
        raise ValueError(translate("Unbekannte Kombination: {key}").format(key=text))
    flags = 0
    for piece in prefix:
        flags |= MODIFIERS[piece.upper()]
    key = _key_code(name)
    if key is None:
        raise ValueError(translate("Ungültige Taste {key}. Nutze z. B. 9, F6 oder Strg+Alt+R.").format(key=text))
    return flags, key


def timer_bindings(values, translate=str):
    """{action: (modifiers, key)} for the native layer. Each key once; only the Runbook key (RUNBOOK_KEY_ACTIONS on
    one key) stands for two actions, and goes on as "Item prüfen" alone."""
    bindings = {}
    used = {}
    for action in HUD_HOTKEYS:
        text = values.get(action, "").strip()
        if not text:
            continue
        binding = _parsed_binding(text, translate)
        if binding in used:
            if {used[binding], action} != set(RUNBOOK_KEY_ACTIONS):
                raise ValueError(translate("{key} ist im Guide bereits belegt.").format(key=text))
            bindings.pop(RUNESHAPE_ACTION, None)
            bindings[ITEM_CHECK_ACTION] = binding
            continue
        used[binding] = action
        bindings[action] = binding
    return bindings
