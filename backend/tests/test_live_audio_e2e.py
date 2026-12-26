"""TRUE end-to-end test of the interview listener.

Speaks a Chinese question through the default speakers (mimicking the interviewer
coming out of Zoom / Tencent Meeting), captures it via the real WASAPI loopback
device, lets the backend transcribe + ask the LLM, and measures latency.

Requires: backend running on 127.0.0.1:8000.

Usage: python backend/tests/test_live_audio_e2e.py ["question text"] [mode] [device]
       mode = manual (default) | auto
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import websockets

# The interviewer's voice must be played through a normal multimedia render
# path; see tests/_tts.py for why SpeechSynthesizer.Speak() is not representative.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _tts import render_tts, speak_async  # noqa: E402

URI = "ws://127.0.0.1:8000/api/audio/ws"
QUESTION = sys.argv[1] if len(sys.argv) > 1 else "请结合你的项目经历，讲讲你是怎么设计RAG检索链路的，遇到过什么问题？"
MODE = sys.argv[2] if len(sys.argv) > 2 else "manual"
_raw_device = sys.argv[3].strip() if len(sys.argv) > 3 else ""
DEVICE = int(_raw_device) if _raw_device.isdigit() else (_raw_device or None)


async def main() -> int:
    print(f"question : {QUESTION}")
    print(f"mode     : {MODE}")
    print(f"device   : {DEVICE}\n")
    # Render before we open the socket so the recording window stays tight.
    tts_wav = await asyncio.to_thread(render_tts, QUESTION)

    log: list[tuple[float, dict]] = []
    question_at = answer_at = done_at = None
    question_text = answer_text = ""
    transcript = ""
    peak_rms = 0.0
    errors: list[str] = []
    stopped_at = None

    def handle(msg: dict) -> None:
        nonlocal question_at, answer_at, done_at, question_text, answer_text
        nonlocal transcript, peak_rms, stopped_at
        now = time.perf_counter()
        log.append((now, msg))
        mtype, data = msg.get("type"), msg.get("data")
        if mtype == "audio_level" and isinstance(data, dict):
            peak_rms = max(peak_rms, float(data.get("rms", 0.0)))
        elif mtype == "transcript":
            transcript = data.get("text", "") if isinstance(data, dict) else str(data)
        elif mtype == "question_detected":
            question_at = now
            question_text = data.get("question", "")
        elif mtype == "answer_chunk":
            if answer_at is None:
                answer_at = now
            answer_text += data
        elif mtype == "answer_done":
            done_at = now
        elif mtype == "error":
            errors.append(str(data))

    async with websockets.connect(URI, max_size=None) as ws:
        init = json.loads(await ws.recv())
        print(f"WS init  : {init}")

        payload = {"action": "record_start" if MODE == "manual" else "start", "mode": MODE}
        if DEVICE is not None:
            payload["device"] = DEVICE
        await ws.send(json.dumps(payload))

        # 1. Wait until the loopback stream is open. The server reports the
        #    tapped device as soon as the stream opens. WASAPI loopback only
        #    delivers packets while the endpoint is rendering, so we must NOT
        #    wait for audio_level before playing the question.
        t_wait = time.perf_counter()
        while time.perf_counter() - t_wait < 20:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            except (asyncio.TimeoutError, ValueError):
                continue
            handle(msg)
            data = msg.get("data")
            if msg.get("type") == "info":
                print(f"info     : {data}")
                if isinstance(data, dict) and data.get("device"):
                    print(f"capture  : tapping {data['device'].get('name')} "
                          f"@{data['device'].get('sample_rate')}Hz")
                    break
            if msg.get("type") == "error":
                print(f"FAIL: {data}")
                return 1
        else:
            print("FAIL: loopback capture never opened")
            return 1

        # 2. Play the interviewer's voice through the speakers.
        print("speaking : TTS -> default speakers ...")
        proc = speak_async(tts_wav)
        speak_done = False
        while not speak_done:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                handle(msg)
            except asyncio.TimeoutError:
                pass
            except ValueError:
                pass
            speak_done = proc.poll() is not None

        # 3. Let the tail of the sentence land in the buffer, then stop.
        drain_until = time.perf_counter() + 1.0
        while time.perf_counter() < drain_until:
            try:
                handle(json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0)))
            except (asyncio.TimeoutError, ValueError):
                break

        print("stopping : record_stop -> transcribe + LLM\n")
        await ws.send(json.dumps({"action": "record_stop"}))
        stopped_at = time.perf_counter()

        # 4. Collect until the interview answer is complete.
        while time.perf_counter() - stopped_at < 120:
            try:
                handle(json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0)))
            except asyncio.TimeoutError:
                if done_at:
                    break
                continue
            except ValueError:
                continue
            if done_at:
                break

    def rel(mark):
        return f"{mark - stopped_at:+.2f}s" if mark else "n/a"

    print("=" * 64)
    print(f"peak rms      : {peak_rms}")
    print(f"transcript    : {transcript}")
    print(f"QUESTION      : {question_text}")
    print(f"  arrived at  : {rel(question_at)}  (first answer token {rel(answer_at)})")
    print(f"ANSWER        : {answer_text[:220]}{'...' if len(answer_text) > 220 else ''}")
    print(f"  completed at: {rel(done_at)}")
    if errors:
        print(f"ERRORS        : {errors}")
    print("=" * 64)
    print("statuses      :", [m['data'] for _, m in log if m.get('type') == 'status'])

    ok = bool(transcript.strip()) and bool(question_text.strip()) and bool(answer_text.strip()) \
        and not errors and done_at is not None
    print("E2E PASS" if ok else "E2E FAIL")
    return 0 if ok else 1


sys.exit(asyncio.run(main()))