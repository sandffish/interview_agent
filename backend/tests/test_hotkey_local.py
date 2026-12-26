"""Deterministic checks for the system-wide hotkey plumbing.

Three layers, so a failure points at exactly the layer that broke:

1. ``parse_hotkey`` - spec -> (modifiers, virtual key).
2. ``GlobalHotkeys``   - registers the key with Windows, then runs the callback
   on its helper thread when a hotkey fires. Layer 2 is exercised by posting a
   real ``WM_HOTKEY`` message to the helper thread's queue, which is exactly what
   Windows does when the user presses the key. That keeps this part deterministic
   instead of depending on synthetic input.
3. ``SendInput`` F2 injection - a best-effort end-to-end check. On some
   restricted sessions a *synthesised* keystroke is never matched against
   ``RegisterHotKey`` (real key presses still are), so this layer is reported
   but does not decide pass/fail.

Usage: python backend/tests/test_hotkey_local.py
No server, no browser and no audio device required.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from interview_agent.audio.hotkey import (  # noqa: E402
    MOD_CONTROL,
    MOD_NOREPEAT,
    WM_HOTKEY,
    GlobalHotkeys,
    parse_hotkey,
)

VK_F2 = 0x71
KEYEVENTF_KEYUP = 0x0002
ULONG_PTR = ctypes.c_size_t


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    """Layout must match Win32 INPUT exactly, else SendInput refuses it.

    The union has to be as large as MOUSEINPUT (32 bytes on x64) so that
    ``sizeof(INPUT)`` is 40; a keyboard-only union yields 32 and the call fails
    with ERROR_INVALID_PARAMETER.
    """

    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _send_f2(user32) -> bool:
    """Press and release F2, with a clean release first so a stuck key cannot swallow it."""
    scan = user32.MapVirtualKeyW(VK_F2, 0)
    events = (
        _INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(VK_F2, scan, KEYEVENTF_KEYUP, 0, 0))),
        _INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(VK_F2, scan, 0, 0, 0))),
        _INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(VK_F2, scan, KEYEVENTF_KEYUP, 0, 0))),
    )
    sent = 0
    for event in events:
        sent += user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT))
        time.sleep(0.04)
    return sent == len(events)


def check_parse() -> bool:
    ok = True
    cases = [
        ("f2", (MOD_NOREPEAT, VK_F2)),
        ("F2", (MOD_NOREPEAT, VK_F2)),
        ("ctrl+alt+x", (MOD_NOREPEAT | MOD_CONTROL | 0x0001, ord("X"))),
    ]
    for spec, expected in cases:
        parsed = parse_hotkey(spec)
        good = parsed == expected
        ok &= good
        print(f"  {'ok ' if good else 'FAIL'} parse_hotkey({spec!r}) -> {parsed} (want {expected})")
    for bad in ("", "f99", "bogus", "ctrl+", "hyper+x"):
        good = parse_hotkey(bad) is None
        ok &= good
        print(f"  {'ok ' if good else 'FAIL'} parse_hotkey({bad!r}) -> None expected")
    return ok


def check_registration() -> bool:
    """Register F2 and deliver a real WM_HOTKEY to the helper thread."""
    fired = threading.Event()
    manager = GlobalHotkeys({"f2": fired.set})
    try:
        if not manager.start():
            print("  FAIL RegisterHotKey(f2) refused by Windows")
            return False
        if manager.failed:
            print(f"  note refused specs: {manager.failed}")

        thread_id = manager._thread_id
        print(f"  ok  registered f2 on helper thread {thread_id}")
        if not ctypes.windll.user32.PostThreadMessageW(thread_id, WM_HOTKEY, 1, 0):
            print("  FAIL PostThreadMessageW(WM_HOTKEY) rejected")
            return False
        if not fired.wait(3):
            print("  FAIL WM_HOTKEY posted but callback never ran")
            return False
        print("  ok  WM_HOTKEY -> callback fire on the hotkey thread")
        return True
    finally:
        manager.stop()
        manager.stop()  # must be idempotent


def check_synthetic_key() -> None:
    """Report-only: does a synthesised F2 travel the whole way through Windows?"""
    fired = threading.Event()
    manager = GlobalHotkeys({"f2": fired.set})
    if not manager.start():
        print("  skip  hotkey registration unavailable")
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
        user32.SendInput.restype = wintypes.UINT
        hits = 0
        for attempt in range(5):
            fired.clear()
            if _send_f2(user32) and fired.wait(1.0):
                hits += 1
            time.sleep(0.2)
        print(f"  info synthetic F2 delivered {hits}/5 (0 is normal in restricted sessions)")
    finally:
        manager.stop()


def main() -> int:
    print("== parse_hotkey ==")
    parse_ok = check_parse()
    print("\n== RegisterHotKey + WM_HOTKEY dispatch ==")
    register_ok = check_registration()
    print("\n== synthetic F2 (report only) ==")
    check_synthetic_key()

    print("\n" + "=" * 60)
    print("HOTKEY UNIT PASS" if (parse_ok and register_ok) else "HOTKEY UNIT FAIL")
    print("=" * 60)
    return 0 if (parse_ok and register_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())