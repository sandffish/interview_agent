"""Verify the system-wide F2 hotkey really drives recording.

No browser, no page focus: the test only opens the WebSocket (which is what
registers the OS hotkey) and then injects real F2 keystrokes with the Win32
input API, exactly like the user pressing F2 while Zoom is focused.

Note on synthetic input: this test presses the key with ``SendInput``. Some
restricted sessions silently drop *synthesised* keystrokes before hotkey
matching runs (real key presses are unaffected), so a failure here usually means
"cannot automate the press", not "the hotkey is broken". Run
``test_hotkey_local.py`` for a deterministic check of the same plumbing, and see
``start.md`` for how to confirm with a real F2 press.

Usage: python backend/tests/test_hotkey_e2e.py ["question"] [mode]
Requires: backend running on 127.0.0.1:8000.
"""
import asyncio
import ctypes
import json
import os
import sys
import time
from pathlib import Path

from ctypes import wintypes

import websockets

URI = "ws://127.0.0.1:8000/api/audio/ws"
QUESTION = sys.argv[1] if len(sys.argv) > 1 else "请说说你在上一家公司主要负责哪一块业务？"
MODE = sys.argv[2] if len(sys.argv) > 2 else "manual"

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
    """Must be 40 bytes on x64; a keyboard-only union is 32 and SendInput fails."""

    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

# TTS goes through tests/_tts.py: render to WAV, play back with SoundPlayer,
# i.e. the multimedia path a meeting app uses (see that module for why).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _tts import render_tts, speak_async  # noqa: E402


def press_f2() -> None:
    """Inject an F2 press/release into the system input queue.

    A leading key-up clears any stuck state first, otherwise a key Windows still
    believes is held down produces no fresh key-down and no hotkey.
    """
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    scan = user32.MapVirtualKeyW(VK_F2, 0)
    events = (
        _INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(VK_F2, scan, KEYEVENTF_KEYUP, 0, 0))),
        _INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(VK_F2, scan, 0, 0, 0))),
        _INPUT(type=1, u=_INPUTUNION(ki=_KEYBDINPUT(VK_F2, scan, KEYEVENTF_KEYUP, 0, 0))),
    )
    for event in events:
        user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT))
        time.sleep(0.04)


async def wait_for(ws, predicate, timeout, log):
    """Read frames until predicate(msg) is true, collecting into log."""
    deadline = time.perf_counter() + timeout
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return None
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=remaining))
        except (asyncio.TimeoutError, TimeoutError):
            return None
        log.append((time.perf_counter(), msg))
        if predicate(msg):
            return msg


async def main() -> int:
    print(f"question : {QUESTION}")
    print(f"mode     : {MODE} (driven only by the global F2 key)\n")
    tts_wav = await asyncio.to_thread(render_tts, QUESTION)

    log: list[tuple[float, dict]] = []
    transcript = question = answer = ""
    question_at = done_at = t_start = None
    infos: list[str] = []

    def is_status(value):
        return lambda m: m.get("type") == "status" and m.get("data") == value

    async with websockets.connect(URI, max_size=None) as ws:
        init = json.loads(await ws.recv())
        print(f"WS init  : {init}")
        await ws.send(json.dumps({"action": "set_mode", "mode": MODE}))

        print("press F2 -> expecting recording to start ...")
        t_start = time.perf_counter()
        press_f2()
        started = await wait_for(ws, is_status("recording") or is_status("listening"), 8, log)
        if started is None:
            print(
                "\nF2 did NOT start recording. Check the server log for "
                "'Global hotkey active', and note that synthesised keys are "
                "dropped on some sessions (see this file's docstring)."
            )
            for _, m in log:
                print("   frame:", m)
            return 1
        print(f"   recording started via hotkey ({time.perf_counter() - t_start:.2f}s)")

        print("speaking : TTS -> default speakers ...")
        proc = speak_async(tts_wav)
        await asyncio.to_thread(proc.wait)

        print("press F2 -> expecting stop + analysis ...")
        press_f2()
        t_stop = time.perf_counter()

        while time.perf_counter() - t_stop < 45:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=45))
            log.append((time.perf_counter(), msg))
            mtype, data = msg.get("type"), msg.get("data")
            if mtype == "transcript" and isinstance(data, dict):
                transcript = data.get("text", "")
            elif mtype == "question_detected" and isinstance(data, dict):
                question_at = time.perf_counter()
                question = data.get("question", "")
            elif mtype == "answer_chunk":
                answer += data
            elif mtype == "answer_done":
                done_at = time.perf_counter()
                break
            elif mtype == "info" and isinstance(data, dict) and data.get("message"):
                infos.append(data["message"])

    print("\n" + "=" * 64)
    print(f"hotkey info  : {infos}")
    print(f"transcript   : {transcript}")
    print(f"QUESTION     : {question}")
    if question_at:
        print(f"  arrived at : +{question_at - t_stop:.2f}s after stop")
    print(f"ANSWER       : {answer[:180]}{'...' if len(answer) > 180 else ''}")
    if done_at:
        print(f"  completed  : +{done_at - t_stop:.2f}s after stop")
    print("=" * 64)

    ok = bool(transcript) and bool(question)
    print("HOTKEY E2E PASS" if ok else "HOTKEY E2E FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))