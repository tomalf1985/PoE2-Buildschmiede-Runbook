"""Runbook pop-ups without the system's title bar (Windows).

The brand line on top of a pop-up (poe2_overlay_controls.BrandTitle) names the window and carries its X, so the title
bar above it goes (Fabi, 20.12.2026: "Doppelt muss es nicht sein, aber dann das obere weg und der Platz eingespart
werden, sofern das mit dem X-Button nicht sich beißt").

The window keeps its style: its frame with shadow and the borders to resize it, its taskbar entry and its title for
Alt+Tab and OBS's window capture. Only its client area reaches up over the caption (WM_NCCALCSIZE in a subclass of
Tk's frame window). Taking WS_CAPTION out of the style instead leaves a light strip of sizing border on top in
Windows 10 and 11.

Tk sizes the frame window by AdjustWindowRectEx of the style it set, caption included: every size Tk asks for would
leave the caption's height as empty room at the bottom of the window. So the frame window's own size changes lose
that height (WM_WINDOWPOSCHANGING); sizes the system sets (dragging a border, maximize and restore, a new monitor
scale) stay as they come.

Moving: a press on the brand line hands the mouse to the system as a press on the title bar would (WM_NCLBUTTONDOWN
with HTCAPTION). The message is posted, so the system's move loop runs in Tk's own event loop: Aero Snap, moving
between monitors and Tk's events during the move work as with the title bar.

The window procedure is Python. It never calls into Tcl: Tk may be inside a call of its own when Windows calls it.
Neither may a garbage collection that starts in it: tkinter's finalizers call Tcl (a PhotoImage deletes its Tcl
image), and a Tcl call from a ctypes callback inside Tcl leaves tkinter without its thread state, so the next Python
callback of Tcl ends Python ("PyEval_RestoreThread: ... the GIL is released", test_item_actions in the night suite of
21.12.2026). in_window_procedure() tells poe2_overlay_controls.guard_tk_finalizers to leave them to its drain.
"""

from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import logging
import sys
from tkinter import TclError
from types import SimpleNamespace

GWLP_WNDPROC = -4
GA_ROOT = 2
WM_WINDOWPOSCHANGING = 0x0046
WM_NCDESTROY = 0x0082
WM_NCCALCSIZE = 0x0083
WM_NCLBUTTONDOWN = 0x00A1
WM_NCLBUTTONDBLCLK = 0x00A3
WM_SYSCOMMAND = 0x0112
WM_DPICHANGED = 0x02E0
HTCAPTION = 2
# The system's own sizes: dragging a border, moving (Aero Snap), minimize, maximize, restore.
SYSTEM_COMMANDS = frozenset({0xF000, 0xF010, 0xF020, 0xF030, 0xF120})  # SC_SIZE, SC_MOVE, SC_MINIMIZE, ...
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOOWNERZORDER = 0x0200
SWP_STATECHANGED = 0x8000  # set by the system while it minimizes, maximizes or restores a window
TCL_SERVICE_NONE = 0


class WindowPos(c.Structure):
    _fields_ = [("hwnd", w.HWND), ("after", w.HWND), ("x", c.c_int), ("y", c.c_int), ("cx", c.c_int),
                ("cy", c.c_int), ("flags", w.UINT)]


class CalcSizeParams(c.Structure):
    # NCCALCSIZE_PARAMS: the first rectangle comes in as the proposed frame and goes back as the client area.
    _fields_ = [("rects", w.RECT * 3), ("pos", c.POINTER(WindowPos))]


def _unsigned(address):
    """A window procedure's address as GetWindowLongPtr and ctypes both name it."""
    return address & ((1 << 8 * c.sizeof(c.c_void_p)) - 1)


def _bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = args
    return function


def tcl_service_mode():
    """Tcl_SetServiceMode of the Tcl tkinter loaded, None where none is found.

    Tk's window procedure ends by serving Tcl's pending events (Tcl_ServiceAll). Inside Tk's event loop that does
    nothing, but a call from Python code outside it (a test, the start before the main loop) would run the Python
    callbacks of those events while tkinter has let go of Tcl, which ends Python. hide() turns the serving off around
    the sizes it sends to the window, as Tcl's own event loop does.
    """
    kernel = c.WinDLL("kernel32", use_last_error=True)
    loaded = _bind(kernel, "GetModuleHandleW", c.c_void_p, w.LPCWSTR)
    for name in ("tcl90", "tcl90t", "tcl86t", "tcl86"):
        if loaded(name):
            return _bind(c.CDLL(name), "Tcl_SetServiceMode", c.c_int, c.c_int)
    return None


def user32():
    """The few user32 calls of this module."""
    user = c.WinDLL("user32", use_last_error=True)
    wide = c.sizeof(c.c_void_p) == 8  # 32-bit Windows names the pointer-sized calls without Ptr
    return SimpleNamespace(
        get_long=_bind(user, "GetWindowLongPtrW" if wide else "GetWindowLongW", c.c_ssize_t, w.HWND, c.c_int),
        set_long=_bind(user, "SetWindowLongPtrW" if wide else "SetWindowLongW", c.c_ssize_t, w.HWND, c.c_int,
                       c.c_ssize_t),
        call=_bind(user, "CallWindowProcW", c.c_ssize_t, c.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
        default=_bind(user, "DefWindowProcW", c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
        ancestor=_bind(user, "GetAncestor", w.HWND, w.HWND, w.UINT),
        window_rect=_bind(user, "GetWindowRect", w.BOOL, w.HWND, c.POINTER(w.RECT)),
        client_to_screen=_bind(user, "ClientToScreen", w.BOOL, w.HWND, c.POINTER(w.POINT)),
        set_pos=_bind(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT),
        zoomed=_bind(user, "IsZoomed", w.BOOL, w.HWND),
        iconic=_bind(user, "IsIconic", w.BOOL, w.HWND),
        cursor=_bind(user, "GetCursorPos", w.BOOL, c.POINTER(w.POINT)),
        release_capture=_bind(user, "ReleaseCapture", w.BOOL),
        post=_bind(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
        service=tcl_service_mode())


class Frame:
    """A frame window without its caption: Tk's window procedure, the caption's height and whether the system is
    sizing the window right now."""

    __slots__ = ("original", "cut", "system")

    def __init__(self, original, cut):
        self.original, self.cut, self.system = original, cut, 0


class TitleBars:
    """The frame windows of the pop-ups whose brand line took the title bar's place. One window procedure serves all
    of them and lives as long as the process: Windows may call it until a frame window is gone."""

    def __init__(self, api=None, address=None):
        self.api = api or user32()
        if address is None:
            procedure = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)(self.procedure)
            self.callback = procedure
            address = c.cast(procedure, c.c_void_p).value
        self.address = address
        self.frames = {}  # frame window → Frame
        self.windows = {}  # Tk path of the toplevel → its frame window
        self.complained = False

    def frame_of(self, window):
        return self.api.ancestor(window.winfo_id(), GA_ROOT)

    def hide(self, window):
        """Takes the caption off the mapped toplevel `window`; True once it is off. The frame keeps its place, as Tk
        put it (geometry() places frames), and loses the caption's height; the content moves up into its place and
        keeps its size."""
        hwnd = self.frame_of(window)
        if not hwnd:
            return False
        if hwnd in self.frames:
            self.windows[str(window)] = hwnd
            return True
        rect, origin = w.RECT(), w.POINT()
        if (self.api.zoomed(hwnd) or self.api.iconic(hwnd) or not self.api.window_rect(hwnd, c.byref(rect))
                or not self.api.client_to_screen(hwnd, c.byref(origin))):
            return False
        cut = origin.y - rect.top
        original = self.api.get_long(hwnd, GWLP_WNDPROC)
        # Nothing over the client area (full screen, a frameless window): no title bar to take away.
        if cut <= 0 or not original:
            return False
        self.frames[hwnd] = Frame(original, cut)
        if not self.api.set_long(hwnd, GWLP_WNDPROC, self.address):
            del self.frames[hwnd]
            return False
        self.windows[str(window)] = hwnd
        # The procedure takes the caption's height off this size and the caption off the frame.
        service = self.api.service
        mode = service(TCL_SERVICE_NONE) if service else None
        try:
            self.api.set_pos(hwnd, None, rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top,
                             SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_FRAMECHANGED)
        finally:
            if service:
                service(mode)
        return True

    def forget(self, window):
        """Gives the frame window of `window` its own procedure back (the window closes). Where another procedure
        came on top of this one since, this one keeps passing the messages on until the frame window is gone."""
        hwnd = self.windows.pop(str(window), None)
        frame = self.frames.get(hwnd) if hwnd else None
        if frame is not None and _unsigned(self.api.get_long(hwnd, GWLP_WNDPROC)) == _unsigned(self.address):
            self.api.set_long(hwnd, GWLP_WNDPROC, frame.original)
            del self.frames[hwnd]

    def move(self, window):
        """Hands the held mouse button to the system as a press on the title bar: the window follows the mouse."""
        return self._on_caption(window, WM_NCLBUTTONDOWN)

    def double_click(self, window):
        """A double click as on the title bar: the system maximizes the window or brings it back where its style
        allows it, as it decides for the title bar."""
        return self._on_caption(window, WM_NCLBUTTONDBLCLK)

    def _on_caption(self, window, message):
        hwnd, point = self.frame_of(window), w.POINT()
        if not hwnd or not self.api.cursor(c.byref(point)):
            return False
        self.api.release_capture()
        where = ((point.y & 0xFFFF) << 16) | (point.x & 0xFFFF)  # screen position as POINTS
        return bool(self.api.post(hwnd, message, HTCAPTION, where))

    # ---- the window procedure

    def procedure(self, hwnd, message, wparam, lparam):
        """Tk's window procedure answers every message, exactly once; this one only corrects two answers."""
        frame = self.frames.get(hwnd)
        if frame is None:
            return self.api.default(hwnd, message, wparam, lparam)
        system = message == WM_DPICHANGED or (message == WM_SYSCOMMAND and (wparam & 0xFFF0) in SYSTEM_COMMANDS)
        rect = top = left = None
        if message == WM_NCCALCSIZE and lparam:
            rect = self._guarded(lambda: CalcSizeParams.from_address(lparam).rects[0] if wparam
                                 else w.RECT.from_address(lparam))
            top, left = (rect.top, rect.left) if rect is not None else (None, None)
        frame.system += system
        try:
            result = self.api.call(frame.original, hwnd, message, wparam, lparam)
        finally:
            frame.system -= system
        if rect is not None:
            self._guarded(lambda: self._lift(hwnd, frame, rect, top, left))
        elif message == WM_WINDOWPOSCHANGING and lparam:
            self._guarded(lambda: self._shorten(hwnd, frame, WindowPos.from_address(lparam)))
        elif message == WM_NCDESTROY:
            self.frames.pop(hwnd, None)
        return result

    def _guarded(self, step):
        try:
            return step()
        except Exception:  # never into Windows: the window keeps Tk's answer
            if not self.complained:
                self.complained = True
                logging.exception("Titelleiste der Pop-ups: Fensterprozedur gescheitert.")
            return None

    def _lift(self, hwnd, frame, rect, top, left):
        """The client area up to the frame's top edge, where the caption was."""
        if self.api.iconic(hwnd):
            return
        if self.api.zoomed(hwnd):
            # Maximized, the frame reaches past the screen by its border on every side: the content starts below.
            rect.top = top + max(0, rect.left - left)
            return
        if rect.top > top:
            frame.cut = rect.top - top
        rect.top = top

    def _shorten(self, hwnd, frame, pos):
        """A size Tk asks for, without the caption it counts in."""
        if (pos.flags & (SWP_NOSIZE | SWP_STATECHANGED) or frame.system or pos.cy <= frame.cut
                or self.api.zoomed(hwnd) or self.api.iconic(hwnd)):
            return
        pos.cy -= frame.cut


_title_bars = None


def _shared():
    global _title_bars
    if _title_bars is None:
        _title_bars = TitleBars()
    return _title_bars


def in_window_procedure():
    """True while Python runs inside the pop-ups' window procedure (TitleBars.procedure), however deep: Windows calls
    it in the middle of Tcl, so nothing there may call Tcl, a finalizer of the garbage collection included. The
    collection starts as the procedure's frame begins, so its frame stands on the stack before any of its lines."""
    if _title_bars is None:
        return False
    code = TitleBars.procedure.__code__
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_code is code:
            return True
        frame = frame.f_back
    return False


def _safely(action, window, fallback):
    try:
        return action(window)
    except (OSError, AttributeError, ValueError, RuntimeError, TclError) as error:
        logging.warning("Titelleiste der Pop-ups: %s", error)
        return fallback


def _hide(window):
    # Tk makes the frame window when the toplevel maps.
    return bool(window.winfo_ismapped()) and _shared().hide(window)


def hide_title_bar(window):
    """See plattform.hide_title_bar."""
    return _safely(_hide, window, False)


def forget_title_bar(window):
    """See plattform.forget_title_bar."""
    if _title_bars is not None:
        _safely(_title_bars.forget, window, None)


def move_window(window):
    """See plattform.move_with_mouse."""
    return _safely(lambda target: _shared().move(target), window, False)


def double_click_window(window):
    """See plattform.title_double_click."""
    return _safely(lambda target: _shared().double_click(target), window, False)
