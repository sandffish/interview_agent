"""Check the production STT path: warmup + transcribe a real loopback clip."""
import asyncio
import os
import sys
import time
import wave

import numpy as np

sys.path.insert(0, r"C:\Projects\interview_agent\backend\src")
os.chdir(r"C:\Projects\interview_agent\backend")

from interview_agent.audio.stt import SpeechToText
from interview_agent.core.config import get_config

CLIP = r"C:\Users\29068\AppData\Local\Temp\ia_clip.wav"


def read_wav(path):
    with wave.open(path, "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


async def main():
    cfg = get_config().audio.stt
    print(f"config: provider={cfg.provider} model={cfg.model_size} lang={cfg.language} beam={cfg.beam_size}")
    audio = read_wav(CLIP)
    print(f"clip  : {audio.size / 16000:.1f}s\n")

    stt = SpeechToText()
    t0 = time.perf_counter()
    await stt.warmup()
    print(f"warmup      : {time.perf_counter() - t0:6.2f}s (model loaded + 1 inference)")

    for i in range(3):
        t0 = time.perf_counter()
        text = await stt.transcribe(audio, 16000)
        print(f"transcribe#{i + 1}: {time.perf_counter() - t0:6.2f}s | {text}")


asyncio.run(main())