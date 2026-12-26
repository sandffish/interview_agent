"""Test audio pipeline with a real m4a file (bypass system capture).

Tests: STT (SiliconFlow API) -> question detection -> RAG + chat answer.
"""
import asyncio
import sys
import os
import numpy as np

sys.path.insert(0, r"C:\projects\interview_agent\backend\src")
os.chdir(r"C:\projects\interview_agent\backend")


async def main():
    from interview_agent.audio.stt import SpeechToText
    from interview_agent.audio.detector import QuestionDetector
    from interview_agent.core.llm_client import LLMClient
    from interview_agent.core.rag_store import RagStore
    from interview_agent.chat.engine import ChatEngine

    audio_path = r"C:\projects\interview_agent\unstructed_data\录音.m4a"

    # Step 1: STT via SiliconFlow API
    print("=== Step 1: Speech-to-Text ===")
    stt = SpeechToText()
    print(f"  STT provider: {stt._provider}")

    text = await stt.transcribe_file(audio_path)
    print(f"  Transcript ({len(text)} chars): {text}")

    if not text.strip():
        print("ERROR: No transcription produced!")
        return

    # Step 2: Question detection
    print("\n=== Step 2: Question Detection ===")
    llm = LLMClient()
    detector = QuestionDetector(llm)
    is_q, question = await detector.is_question(text.strip())
    print(f"  Is question: {is_q}")
    print(f"  Question: {question}")

    if not is_q:
        question = text.strip()
        print(f"  Using raw text as question: {question}")

    # Step 3: RAG + Chat answer
    print("\n=== Step 3: RAG + Chat Answer ===")
    rag = RagStore()
    engine = ChatEngine(llm, rag)
    session = engine.create_session()

    print(f"  Question: {question}")
    print("  Streaming answer...")
    print("  " + "=" * 50)
    full_answer = ""
    async for chunk in engine.chat(question, session):
        full_answer += chunk
        print(chunk, end="", flush=True)
    print()
    print("  " + "=" * 50)

    # Summary
    print(f"\n=== Summary ===")
    print(f"  Transcript: {text[:150]}")
    print(f"  Question: {question}")
    print(f"  Answer length: {len(full_answer)} chars")
    print(f"  Turn: {session.turn_counter}")
    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
