"""Live pipeline check: real audio file -> STT -> InterviewResponder (question first)."""
import asyncio
import os
import sys
import time

sys.path.insert(0, r"C:\Projects\interview_agent\backend\src")
os.chdir(r"C:\Projects\interview_agent\backend")

AUDIO = r"C:\Projects\interview_agent\unstructed_data\录音.m4a"


async def main():
    from interview_agent.audio.qa import InterviewResponder
    from interview_agent.audio.stt import SpeechToText
    from interview_agent.api.deps import get_chat_engine

    t0 = time.perf_counter()
    stt = SpeechToText()
    text = await stt.transcribe_file(AUDIO)
    print(f"[STT {time.perf_counter()-t0:.1f}s] provider={stt._provider} len={len(text)}")
    print(f"  text: {text[:200]}")
    if not text.strip():
        print("FAIL: empty transcript")
        return 1

    engine = get_chat_engine()
    session = engine.create_session()
    responder = InterviewResponder(engine)

    q_at = a_at = d_at = None
    answer = ""
    async for ev in responder.stream(text, session):
        now = time.perf_counter() - t0
        if ev["type"] == "question_detected":
            q_at = now
            data = ev["data"]
            print(f"[{now:.2f}s] QUESTION lat={data.get('latency_ms')}ms skipped={data.get('skipped')} fallback={data.get('fallback')}")
            print(f"    -> {data.get('question')}")
        elif ev["type"] == "answer_chunk":
            if a_at is None:
                a_at = now
            answer += ev["data"]
        elif ev["type"] == "answer_done":
            d_at = now
            print(f"[{now:.2f}s] DONE total={ev['data'].get('total_ms')}ms")
        elif ev["type"] == "error":
            print(f"ERROR: {ev['data']}")
            return 1

    print(f"  answer ({len(answer)} chars): {answer[:200]}")
    ok = q_at is not None and 0 < q_at < 15 and answer.strip()
    print("PIPELINE OK" if ok else "PIPELINE FAIL")
    return 0 if ok else 1


sys.exit(asyncio.run(main()))