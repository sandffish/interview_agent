"""Benchmark STT options on a real captured loopback clip."""
import asyncio
import os
import sys
import time
import wave

import numpy as np

sys.path.insert(0, r"C:\Projects\interview_agent\backend\src")
os.chdir(r"C:\Projects\interview_agent\backend")

CLIP = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\29068\AppData\Local\Temp\ia_clip.wav"


def read_wav(path):
    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000, w.getframerate()
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def bench_local(audio, size):
    from faster_whisper import WhisperModel
    t0 = time.perf_counter()
    model = WhisperModel(size, device="cpu", compute_type="int8")
    load = time.perf_counter() - t0
    t0 = time.perf_counter()
    segments, _ = model.transcribe(audio, language="zh", beam_size=1, vad_filter=False)
    text = "".join(s.text for s in segments).strip()
    infer = time.perf_counter() - t0
    return load, infer, text


async def main():
    audio = read_wav(CLIP)
    print(f"clip: {CLIP} ({audio.size / 16000:.1f}s)\n")

    from interview_agent.audio.stt import SpeechToText
    stt = SpeechToText()
    t0 = time.perf_counter()
    try:
        text = await stt.transcribe(audio, 16000)
        print(f"[api  SiliconFlow] {time.perf_counter() - t0:6.2f}s | {text}")
    except Exception as exc:
        print(f"[api  SiliconFlow] FAILED after {time.perf_counter() - t0:.2f}s: {exc}")

    for size in ("base", "small"):
        try:
            load, infer, text = bench_local(audio, size)
            print(f"[local {size:6s}    ] load={load:5.2f}s infer={infer:6.2f}s | {text}")
        except Exception as exc:
            print(f"[local {size}] FAILED: {exc}")


asyncio.run(main())