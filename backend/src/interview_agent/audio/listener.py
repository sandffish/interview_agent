"""Live interview audio listener.

Pipeline: WASAPI loopback capture -> segmentation -> STT -> one streaming LLM
call (question first, then answer) -> WebSocket events.

Two modes, both driven manually from the UI:

* ``auto``   - 持续监听：VAD 自动判断一句话何时结束，边说边出结果。
* ``manual`` - 手动录制：点"开始录制"→面试官提问→点"停止并分析"，
               只处理这一段录音，最精准、最快。

WebSocket protocol (client -> server)::

    {"action": "start", "mode": "auto"|"manual", "device": <index|name|null>}
    {"action": "stop"}
    {"action": "record_start", "device": ...}   # start(mode="manual")
    {"action": "record_stop"}                   # stop()
    {"action": "set_device", "device": ...}     # only while idle
    {"action": "process_text", "text": "..."}   # run the LLM path on typed text
    {"action": "get_status"}
    {"action": "ping"}

Server -> client events are ``{"type": ..., "data": ...}`` where type is one of
``status / audio_level / transcript / question_detected / answer_chunk /
answer_done / info / error``.
"""

import asyncio
import threading
import time
from typing import Any, Optional

import numpy as np
from fastapi import WebSocket

from interview_agent.audio.capture import SystemAudioCapture
from interview_agent.audio.qa import InterviewResponder
from interview_agent.audio.stt import SpeechToText
from interview_agent.audio.vad import VoiceActivityDetector
from interview_agent.core.config import AppConfig, get_config
from interview_agent.utils.logger import logger

_MAX_QUEUE_DEPTH = 200

# How long to wait for the first packet before telling the user their
# selected loopback endpoint is producing nothing (WASAPI loopback only
# emits data while the endpoint is actually rendering).
_SILENT_DEVICE_WARN_S = 4.0
_SILENT_DEVICE_HINT = (
    "已开始录制，但还没收到任何系统声音。请确认面试官的声音正从当前播放设备(耳机/扬声器)发出，"
    "并且页面里选择的音频设备就是这一个（可点“刷新设备”重选）。"
)


class AudioListener:
    """Orchestrates capture -> segmentation -> STT -> interview LLM."""

    def __init__(self, websocket: WebSocket, config: AppConfig | None = None):
        self.websocket = websocket
        self._config = config or get_config()
        self._cfg = self._config.audio

        self.mode = self._cfg.default_mode if self._cfg.default_mode in ("auto", "manual") else "manual"
        self.device: int | str | None = self._cfg.device
        self.status = "idle"
        self.is_listening = False

        self._capture: Optional[SystemAudioCapture] = None
        self._vad: Optional[VoiceActivityDetector] = None
        self._stt: Optional[SpeechToText] = None
        self._responder: Optional[InterviewResponder] = None
        self._session: Any = None
        self._task: Optional[asyncio.Task] = None
        # Keeps a strong reference to every in-flight pipeline task so the
        # event loop cannot garbage-collect a still-running tail.
        self._tasks: set[asyncio.Task] = set()
        self._thread: Optional[threading.Thread] = None
        self._queue: Optional[asyncio.Queue] = None
        self._gate = threading.Event()
        self._lock = asyncio.Lock()
        # Serialises sends: control replies and streamed answer chunks can be
        # produced concurrently, and interleaved frames would corrupt the stream.
        self._send_lock = asyncio.Lock()
        self._last_error: Optional[str] = None

    # ------------------------------------------------------------------
    # Public control API
    # ------------------------------------------------------------------

    @property
    def active_status(self) -> str:
        if self.is_listening:
            return "recording" if self.mode == "manual" else "listening"
        # Recording stopped but STT/LLM is still finishing this question.
        if self._task is not None and not self._task.done():
            return "thinking"
        return "idle"

    async def start(self, mode: str = "auto", device: int | str | None = None) -> None:
        async with self._lock:
            if self.is_listening:
                await self._send("info", {"message": "正在监听中，收到开始指令已忽略"})
                return
            if mode in ("auto", "manual"):
                self.mode = mode
            if device is not None and device != "":
                self.device = device

            self.is_listening = True
            self.status = self.active_status
            self._last_error = None
            self._gate.set()
            self._queue = asyncio.Queue()
            task = asyncio.create_task(self._run(), name="audio-listener")
            self._task = task
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
            task.add_done_callback(self._on_task_done)
            logger.info(f"Audio listener starting: mode={self.mode}, device={self.device!r}")

        await self._send("status", self.status)

    async def set_mode(self, mode: str | None) -> None:
        """Select manual/auto without starting capture (used by the UI & hotkeys)."""
        if mode in ("auto", "manual") and not self.is_listening:
            self.mode = mode

    async def notify(self, message: str) -> None:
        """Push a one-off info banner to the UI (used by global hotkeys, etc.)."""
        await self._send("info", {"message": message})

    async def toggle(self) -> None:
        """Start recording if idle, stop it if already capturing.

        Shared by the UI button, the page hotkey and the system-wide hotkey so
        every entry point behaves identically.
        """
        status = self.active_status
        if status in ("recording", "listening"):
            await self.stop()
        elif status == "idle":
            await self.start(mode=self.mode)

    async def stop(self) -> None:
        """Stop capturing.

        Returns as soon as the capture thread is done. The tail of the pipeline
        (STT + LLM) keeps running and keeps streaming ``question_detected`` /
        ``answer_chunk`` events, so the UI never waits on the analysis.
        """
        async with self._lock:
            if not self.is_listening and self._task is None:
                await self._send("status", "idle")
                return
            self.is_listening = False
            self._gate.clear()
            capture = self._capture
            if capture is not None:
                capture.abort()  # unblocks a pending read() in the capture thread
            self._capture = None
            task = self._task
            thread = self._thread
            self._thread = None

        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, 2.0)

        if task is None or task.done():
            self._task = None
            await self._send("status", "idle")
            return

        # Deliberately not awaiting the task: the answer is streamed to the
        # client as it is produced, and blocking here would freeze every other
        # WebSocket command (including a quick re-record).
        logger.info("Capture stopped; analysis continues in the background")

    def _on_task_done(self, task: asyncio.Task) -> None:
        if self._task is task:
            self._task = None

    async def shutdown(self) -> None:
        """Cancel any in-flight pipeline (called when the socket closes)."""
        self.is_listening = False
        self._gate.clear()
        capture = self._capture
        if capture is not None:
            capture.abort()
        self._capture = None
        pending = [t for t in list(self._tasks) if not t.done()]
        for task in pending:
            task.cancel()
        for task in pending:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=5)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            except Exception:
                pass

    async def set_device(self, device: int | str | None) -> None:
        if self.is_listening:
            await self._send("info", {"message": "监听中无法切换设备，请先停止"})
            return
        self.device = device
        await self._send("info", {"message": "已切换音频设备", "device": device})

    async def process_text(self, text: str) -> None:
        """Run the interview LLM path on already-transcribed text."""
        text = (text or "").strip()
        if not text:
            return
        try:
            await self._ensure_pipeline()
            await self._send("transcript", {"text": text, "duration": 0.0, "source": "text"})
            await self._send("status", "thinking")
            await self._respond(text)
        except Exception as exc:
            logger.error(f"process_text failed: {exc}")
            await self._send("error", str(exc))
        finally:
            await self._send("status", self.active_status)

    # ------------------------------------------------------------------
    # Pipeline construction
    # ------------------------------------------------------------------

    async def _ensure_pipeline(self) -> None:
        if self._stt is None:
            self._stt = SpeechToText(self._config)
        if self._vad is None:
            self._vad = VoiceActivityDetector(
                threshold=self._cfg.vad_threshold,
                sample_rate=self._cfg.sample_rate,
            )
        if self._responder is None:
            from interview_agent.api.deps import get_chat_engine

            engine = get_chat_engine()
            self._responder = InterviewResponder(engine, self._config)
            self._session = engine.create_session()

    async def _run(self) -> None:
        watchdog_task: Optional[asyncio.Task] = None
        try:
            await self._ensure_pipeline()
            if self._vad is not None:
                self._vad.reset()

            loop = asyncio.get_running_loop()
            capture = SystemAudioCapture(
                sample_rate=self._cfg.sample_rate,
                chunk_duration_ms=self._cfg.chunk_duration_ms,
                device=self.device,
                on_device=lambda info: self._put(self._queue, loop, ("device", info)),
            )
            self._capture = capture

            self._thread = threading.Thread(
                target=self._capture_loop,
                args=(capture, loop, self._queue),
                daemon=True,
                name="audio-capture",
            )
            self._thread.start()

            state = {
                "buffer": [],
                "samples": 0,
                "silence_ms": 0,
                "device_sent": False,
                "got_chunk": False,
            }
            watchdog_task = asyncio.ensure_future(self._watch_silent_device(state))

            while True:
                kind, payload = await self._queue.get()
                if kind == "end":
                    break
                if kind == "error":
                    self._last_error = str(payload)
                    await self._send("error", payload)
                    break
                if kind == "device":
                    if not state["device_sent"]:
                        state["device_sent"] = True
                        await self._send(
                            "info",
                            {
                                "message": f"正在捕获系统声音：{payload['name']}",
                                "device": payload,
                            },
                        )
                    continue
                await self._on_audio(payload, state)

            # Capture finished (stop pressed or capture error) -> flush the tail.
            await self._finalize(state, reason="stop")
        except asyncio.CancelledError:
            logger.info("Audio listener task cancelled")
            raise
        except Exception as exc:
            logger.exception(f"Audio listener error: {exc}")
            await self._send("error", str(exc))
        finally:
            if watchdog_task is not None:
                watchdog_task.cancel()
            self.is_listening = False
            self.status = "idle"
            self._gate.clear()
            self._capture = None
            await self._send("status", "idle")

    async def _watch_silent_device(self, state: dict) -> None:
        """Nudge the user when the selected loopback device never speaks.

        WASAPI loopback only delivers packets while the endpoint is rendering,
        so a dormant device (idle HDMI output, muted app, wrong device) leaves
        the capture thread blocked and the UI looking frozen.
        """
        for _ in range(2):
            await asyncio.sleep(_SILENT_DEVICE_WARN_S)
            if state.get("got_chunk") or not self.is_listening:
                return
            await self._send("info", {"message": _SILENT_DEVICE_HINT})

    def _capture_loop(self, capture: SystemAudioCapture, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue) -> None:
        """Blocking loopback capture, running in a daemon thread."""
        try:
            for chunk_bytes in capture.start():
                if not self._gate.is_set():
                    break
                if queue.qsize() > _MAX_QUEUE_DEPTH:
                    continue  # consumer is busy; don't let memory grow unbounded
                audio = np.frombuffer(chunk_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                self._put(queue, loop, ("audio", audio))
        except Exception as exc:
            if self._gate.is_set():
                logger.error(f"Capture thread error: {exc}")
                self._put(queue, loop, ("error", f"音频捕获失败: {exc}"))
            else:
                # Normal release path: abort() stopped PortAudio from the
                # control thread, so read() returned None instead of a chunk.
                logger.info(f"Capture thread released by stop(): {exc}")
        finally:
            self._put(queue, loop, ("end", None))
            logger.info("Capture thread ended")

    @staticmethod
    def _put(queue: asyncio.Queue, loop: asyncio.AbstractEventLoop, item: tuple) -> None:
        try:
            asyncio.run_coroutine_threadsafe(queue.put(item), loop)
        except RuntimeError:
            pass  # event loop already closed

    # ------------------------------------------------------------------
    # Audio segmentation
    # ------------------------------------------------------------------

    async def _on_audio(self, audio: np.ndarray, state: dict) -> None:
        cfg = self._cfg
        chunk_ms = cfg.chunk_duration_ms
        state["got_chunk"] = True

        rms = float(np.sqrt(np.mean(audio ** 2)) if audio.size else 0.0)
        probability = self._vad.probability(audio) if self._vad is not None else (
            1.0 if rms > 0.01 else 0.0
        )
        speech = probability > cfg.vad_threshold

        if self.mode == "manual":
            state["buffer"].append(audio)
            state["samples"] += audio.size
        elif speech:
            state["buffer"].append(audio)
            state["samples"] += audio.size
            state["silence_ms"] = 0
        elif state["buffer"]:
            state["silence_ms"] += chunk_ms

        buffered_ms = int(state["samples"] / cfg.sample_rate * 1000)
        await self._send(
            "audio_level",
            {
                "rms": round(min(rms * 8.0, 1.0), 3),
                "speech": bool(speech),
                "probability": round(float(probability), 3),
                "buffered_ms": buffered_ms,
                "mode": self.mode,
            },
        )

        if self.mode != "auto" or not state["buffer"]:
            return
        if state["silence_ms"] >= cfg.silence_duration_ms:
            await self._finalize(state, reason="silence")
        elif buffered_ms >= cfg.max_utterance_ms:
            await self._finalize(state, reason="max_length")

    async def _finalize(self, state: dict, reason: str) -> None:
        samples = state["samples"]
        buffer = state["buffer"]
        state["buffer"] = []
        state["samples"] = 0
        state["silence_ms"] = 0

        if not buffer or samples <= 0:
            return

        audio = np.concatenate(buffer)
        duration = samples / self._cfg.sample_rate

        if reason == "silence" and duration * 1000 < self._cfg.min_utterance_ms:
            logger.debug(f"Utterance too short ({duration:.2f}s), ignored")
            return

        logger.info(f"Processing utterance: {duration:.2f}s (reason={reason})")
        await self._send("status", "transcribing")

        stt_started = time.perf_counter()
        try:
            text = await self._stt.transcribe(audio, self._cfg.sample_rate)
        except Exception as exc:
            logger.error(f"Transcription failed: {exc}")
            await self._send("error", f"语音识别失败: {exc}")
            await self._send("status", self.active_status)
            return
        logger.info(f"STT finished in {(time.perf_counter() - stt_started) * 1000:.0f}ms")

        if not text:
            await self._send("info", {"message": "这段录音没有识别出文字"})
            await self._send("status", self.active_status)
            return

        await self._send("transcript", {"text": text, "duration": round(duration, 2), "source": self.mode})
        await self._send("status", "thinking")
        await self._respond(text)
        await self._send("status", self.active_status)

    async def _respond(self, text: str) -> None:
        if self._responder is None or self._session is None:
            return
        try:
            async for event in self._responder.stream(text, self._session):
                await self._send(event["type"], event.get("data", ""))
        except Exception as exc:
            logger.error(f"Interview response failed: {exc}")
            await self._send("error", f"生成回答失败: {exc}")
        finally:
            self._drain_queue()

    def _drain_queue(self) -> None:
        """Drop audio captured while the LLM was answering (keeps latency low)."""
        if self._queue is None:
            return
        keep = []
        dropped = 0
        while not self._queue.empty():
            item = self._queue.get_nowait()
            if item[0] in ("end", "error"):
                keep.append(item)
            else:
                dropped += 1
        for item in keep:
            self._queue.put_nowait(item)
        if dropped:
            logger.info(f"Dropped {dropped} audio chunks captured while answering")

    # ------------------------------------------------------------------
    # WebSocket helpers
    # ------------------------------------------------------------------

    async def _send(self, msg_type: str, data: Any) -> None:
        try:
            async with self._send_lock:
                await self.websocket.send_json({"type": msg_type, "data": data})
        except Exception:
            pass  # socket closed / disconnecting
