"""System-wide hotkeys, so recording can be driven while Zoom has focus.

Windows only, implemented on top of the Win32 ``RegisterHotKey`` API through
``ctypes``: no third-party dependency and no admin rights for ordinary keys
such as ``F2``.

A registered key is *consumed* by this process -- while the assistant server
runs, F2 no longer reaches other applications. Call :meth:`GlobalHotkeys.stop`
to release every key again.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Callable, Mapping

logger = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_MOD_NAMES = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "super": MOD_WIN,
    "meta": MOD_WIN,
}

_VK_NAMES = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "insert": 0x2D,
    "delete": 0x2E,
    "`": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
}

# F1 = 0x70 ... F24 = 0x87
for _index in range(1, 25):
    _VK_NAMES[f"f{_index}"] = 0x6F + _index


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """Turn ``"ctrl+alt+x"`` / ``"f2"`` into ``(modifiers, virtual_key)``.

    Returns ``None`` when the spec cannot be understood.
    """
    if not spec:
        return None
    parts = [part.strip().lower() for part in spec.split("+") if part.strip()]
    if not parts:
        return None

    *modifier_names, key_name = parts
    modifiers = 0
    for name in modifier_names:
        value = _MOD_NAMES.get(name)
        if value is None:
            return None
        modifiers |= value

    virtual_key = _VK_NAMES.get(key_name)
    if virtual_key is None and len(key_name) == 1 and key_name.isalnum():
        # VK codes for A-Z and 0-9 match their ASCII uppercase values.
        virtual_key = ord(key_name.upper())
    if virtual_key is None:
        return None

    return modifiers | MOD_NOREPEAT, virtual_key


class GlobalHotkeys:
    """Registers system-wide hotkeys and dispatches them to callbacks."""

    def __init__(self, bindings: Mapping[str, Callable[[], None]]):
        self._bindings = dict(bindings)
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._registered: list[int] = []
        self._failed: list[str] = []
        self._stopping = False

    @property
    def failed(self) -> list[str]:
        """Key specs the OS refused (usually because another app owns them)."""
        return list(self._failed)

    def start(self) -> bool:
        """Register the keys on a helper thread. True if at least one worked."""
        if sys.platform != "win32":
            logger.info("Global hotkeys are Windows-only; skipping registration")
            return False
        if not self._bindings:
            return False
        if self._thread is not None:
            return bool(self._registered)

        self._thread = threading.Thread(target=self._run, name="global-hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)
        return bool(self._registered)

    def stop(self) -> None:
        """Unregister every key and stop the helper thread."""
        self._stopping = True
        if self._thread_id is not None:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception as exc:  # pragma: no cover - shutdown path
                logger.debug(f"Could not post WM_QUIT to hotkey thread: {exc}")
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._thread_id = None

    # ------------------------------------------------------------------

    def _run(self) -> None:  # pragma: no cover - requires a real Windows session
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()

        # Materialise this thread's message queue before anyone posts to it.
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)

        dispatch: dict[int, Callable[[], None]] = {}
        labels: dict[int, str] = {}
        for hotkey_id, (spec, callback) in enumerate(self._bindings.items(), start=1):
            parsed = parse_hotkey(spec)
            if parsed is None:
                self._failed.append(spec)
                logger.warning(f"Unrecognised hotkey spec: {spec!r}")
                continue
            modifiers, virtual_key = parsed
            if user32.RegisterHotKey(None, hotkey_id, modifiers, virtual_key):
                self._registered.append(hotkey_id)
                dispatch[hotkey_id] = callback
                labels[hotkey_id] = spec
                logger.info(f"Global hotkey registered: {spec}")
            else:
                self._failed.append(spec)
                logger.warning(f"Global hotkey {spec!r} is unavailable (already in use?)")
        self._ready.set()

        while True:
            result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if result in (0, -1):  # WM_QUIT or error
                logger.info(
                    f"Hotkey message loop ended (GetMessageW={result}, "
                    f"requested_stop={self._stopping})"
                )
                break
            if message.message != WM_HOTKEY:
                continue
            hotkey_id = int(message.wParam)
            callback = dispatch.get(hotkey_id)
            if callback is None:
                continue
            logger.info(f"Global hotkey pressed: {labels.get(hotkey_id, hotkey_id)}")
            try:
                callback()
            except Exception as exc:
                logger.error(f"Global hotkey callback failed: {exc}")

        for hotkey_id in self._registered:
            user32.UnregisterHotKey(None, hotkey_id)
        self._registered.clear()
        self._ready.set()