"""Record N seconds of system loopback audio to a WAV file (test helper)."""
import os
import sys
import time
import wave

import numpy as np

sys.path.insert(0, r"C:\Projects\interview_agent\backend\src")
os.chdir(r"C:\Projects\interview_agent\backend")

from interview_agent.audio.capture import SystemAudioCapture

duration = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
out = sys.argv[2]

cap = SystemAudioCapture(sample_rate=16000, chunk_duration_ms=500)
frames = []
t0 = time.perf_counter()
for chunk in cap.start():
    frames.append(np.frombuffer(chunk, dtype=np.int16))
    if time.perf_counter() - t0 >= duration:
        break
cap.stop()

audio = np.concatenate(frames)
with wave.open(out, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(16000)
    w.writeframes(audio.tobytes())
print(f"saved {out}: {audio.size / 16000:.1f}s, peak={np.abs(audio).max()}")