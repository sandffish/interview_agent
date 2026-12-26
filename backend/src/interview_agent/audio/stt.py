import asyncio
import importlib.util
import io
import threading
import wave
from typing import Optional

import numpy as np

from interview_agent.core.config import AppConfig, get_config
from interview_agent.utils.logger import logger

# Whisper models are ~500MB and take seconds to load. Share one instance across
# every SpeechToText (startup warmup + the live listener) so the model is only
# loaded once per process.
_MODEL_CACHE: dict[tuple, object] = {}
# (model, device, compute) combos that failed to load, so the CUDA probe is
# only paid once per process instead of on every new WebSocket connection.
_MODEL_FAILURES: set[tuple] = set()
_MODEL_CACHE_LOCK = threading.Lock()


class SpeechToText:
    """Speech-to-text with two backends.

    ``local`` - faster-whisper on CPU (default). ~1-2s for a 10s question and no
                network round trip, which is what the live interview flow needs.
    ``api``   - SiliconFlow SenseVoice (OpenAI-compatible). Convenient but the
                round trip measured on this machine was 25-60s per clip, so it
                is only used as an explicit choice or as a fallback.

    Either backend transparently falls back to the other one, so a missing
    model download or a broken API key never kills the pipeline.
    """

    def __init__(self, config: AppConfig | None = None):
        self._config = config or get_config()
        self._stt_cfg = self._config.audio.stt
        self._model = None  # faster-whisper model
        self._client = None  # SiliconFlow client
        self._api_model = ""

        self._provider = getattr(self._stt_cfg, "provider", "local") or "local"
        self._language = getattr(self._stt_cfg, "language", "zh") or "zh"
        self._beam_size = int(getattr(self._stt_cfg, "beam_size", 1) or 1)
        self._initial_prompt = getattr(self._stt_cfg, "initial_prompt", "") or None
        self._load_lock = threading.Lock()

        if self._provider == "api":
            self._init_api()
            logger.info(f"STT provider: api (SiliconFlow, model={self._api_model})")
        else:
            logger.info(
                f"STT provider: local (faster-whisper, model={self._stt_cfg.model_size})"
            )

    # ------------------------------------------------------------------
    # Backend availability
    # ------------------------------------------------------------------

    @property
    def provider(self) -> str:
        return self._provider

    def _local_available(self) -> bool:
        try:
            return importlib.util.find_spec("faster_whisper") is not None
        except (ImportError, ValueError):
            return False

    def _api_available(self) -> bool:
        if not self._api_available_key:
            return False
        if self._client is None:
            try:
                self._init_api()
            except Exception as exc:  # pragma: no cover - config dependent
                logger.warning(f"Cannot initialise STT API client: {exc}")
                return False
        return self._client is not None

    # ------------------------------------------------------------------
    # Warmup
    # ------------------------------------------------------------------

    async def warmup(self) -> None:
        """Preload the model so the first real question is not slowed down."""
        if self._provider != "local" or not self._local_available():
            return
        try:
            await asyncio.to_thread(self._preload_and_warm)
        except Exception as exc:  # pragma: no cover - machine dependent
            logger.warning(f"STT warmup failed (will load on demand): {exc}")

    def _preload_and_warm(self) -> None:
        self._load_local_model()
        # One throwaway inference so the first real call doesn't pay
        # for lazy graph/allocation setup.
        rng = np.random.default_rng(0)
        silence = (rng.normal(0.0, 1e-4, 16000) * 1.0).astype(np.float32)
        list(self._model.transcribe(silence, language=self._language, beam_size=1)[0])
        logger.info("STT warmup complete")

    # ------------------------------------------------------------------
    # API backend
    # ------------------------------------------------------------------

    @property
    def _api_available_key(self) -> bool:
        return bool(self._config.embedding.api.api_key)

    def _init_api(self):
        from openai import AsyncOpenAI

        timeout = float(getattr(self._stt_cfg, "api_timeout_s", 20) or 20)
        self._client = AsyncOpenAI(
            base_url=self._config.embedding.api.base_url,
            api_key=self._config.embedding.api.api_key,
            timeout=timeout,
            max_retries=0,  # fail fast -> local fallback, don't stall the interview
        )
        self._api_model = getattr(self._stt_cfg, "api_model", "") or "FunAudioLLM/SenseVoiceSmall"

    async def _transcribe_api(self, audio: np.ndarray, sample_rate: int) -> str:
        wav_buf = self._numpy_to_wav_bytes(audio, sample_rate)
        wav_buf.name = "audio.wav"
        result = await self._client.audio.transcriptions.create(
            model=self._api_model,
            file=("audio.wav", wav_buf, "audio/wav"),
        )
        return result.text.strip() if result.text else ""

    # ------------------------------------------------------------------
    # Local backend
    # ------------------------------------------------------------------

    def _load_local_model(self):
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            import os

            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            from faster_whisper import WhisperModel

            requested = str(getattr(self._stt_cfg, "device", "auto") or "auto").lower()
            explicit_compute = getattr(self._stt_cfg, "compute_type", "") or ""
            if requested in ("auto", "cuda", "gpu"):
                # GPU is roughly an order of magnitude faster; keep CPU int8 as the
                # fallback for machines without the CUDA runtime / cuDNN libraries.
                candidates = [("cuda", "float16"), ("cpu", "int8")]
            elif requested == "cpu":
                candidates = [("cpu", "int8")]
            else:
                candidates = [(requested, "float16")]

            cpu_threads = int(getattr(self._stt_cfg, "cpu_threads", 0) or 0)
            last_error = None
            for device, default_compute in candidates:
                compute_type = explicit_compute or default_compute
                if device == "cpu" and compute_type not in ("int8", "int8_float32", "float32"):
                    compute_type = "int8"
                key = (self._stt_cfg.model_size, device, compute_type)
                with _MODEL_CACHE_LOCK:
                    cached = _MODEL_CACHE.get(key)
                if cached is None:
                    if key in _MODEL_FAILURES:
                        continue
                    try:
                        cached = WhisperModel(
                            self._stt_cfg.model_size,
                            device=device,
                            compute_type=compute_type,
                            cpu_threads=cpu_threads if device == "cpu" else 0,
                        )
                        # Constructing the model on CUDA succeeds even when the
                        # runtime libraries are missing; the failure only shows up
                        # on the first inference, so probe with 0.5s of silence.
                        if device != "cpu":
                            probe = np.zeros(8000, dtype=np.float32)
                            list(cached.transcribe(
                                probe, language=self._language, beam_size=1)[0])
                    except Exception as exc:
                        last_error = exc
                        with _MODEL_CACHE_LOCK:
                            _MODEL_FAILURES.add(key)
                        logger.warning(
                            f"faster-whisper {device}/{compute_type} 不可用，改用下一个后端: {exc}"
                        )
                        continue
                    with _MODEL_CACHE_LOCK:
                        _MODEL_CACHE[key] = cached
                    logger.info(
                        f"faster-whisper loaded: model={self._stt_cfg.model_size} "
                        f"device={device} compute={compute_type}"
                    )
                else:
                    logger.info(f"faster-whisper reused cached model: {self._stt_cfg.model_size}")
                self._model = cached
                break

            if self._model is None:
                raise RuntimeError(f"无法加载 faster-whisper 模型: {last_error}")

    def _transcribe_local(self, audio: np.ndarray, sample_rate: int) -> str:
        self._load_local_model()

        if sample_rate != 16000:
            ratio = 16000 / sample_rate
            n_dst = max(1, int(len(audio) * ratio))
            indices = np.linspace(0, len(audio) - 1, n_dst)
            audio = np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)

        segments, _ = self._model.transcribe(
            audio,
            language=self._language,
            beam_size=self._beam_size,
            vad_filter=False,  # already segmented upstream; saves time
            condition_on_previous_text=False,
            initial_prompt=self._initial_prompt,
        )
        return "".join(seg.text for seg in segments).strip()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def _numpy_to_wav_bytes(self, audio: np.ndarray, sample_rate: int = 16000) -> io.BytesIO:
        """Convert a float32 [-1, 1] array to in-memory WAV bytes."""
        audio_int16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(audio_int16.tobytes())
        buf.seek(0)
        return buf

    async def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        """Transcribe a float32 mono audio buffer; returns "" when nothing usable."""
        if audio is None or len(audio) == 0:
            return ""

        order = ["local", "api"] if self._provider != "api" else ["api", "local"]
        errors: list[str] = []
        for backend in order:
            if backend == "local" and not self._local_available():
                continue
            if backend == "api" and not self._api_available():
                continue
            try:
                if backend == "local":
                    # Inference is CPU-bound and would otherwise block the
                    # event loop (and therefore the whole WebSocket).
                    return await asyncio.to_thread(self._transcribe_local, audio, sample_rate)
                return await self._transcribe_api(audio, sample_rate)
            except Exception as exc:
                errors.append(f"{backend}: {exc}")
                logger.warning(f"STT backend '{backend}' failed: {exc}")

        if errors:
            logger.error(f"All STT backends failed: {'; '.join(errors)}")
        return ""

    async def transcribe_file(self, file_path: str) -> str:
        """Transcribe an audio file directly (used by tests/scripts)."""
        if self._provider == "api" and self._api_available():
            with open(file_path, "rb") as f:
                result = await self._client.audio.transcriptions.create(
                    model=self._api_model, file=f
                )
                return result.text.strip()
        self._load_local_model()
        segments, _ = self._model.transcribe(
            file_path,
            language=self._language,
            beam_size=self._beam_size,
            vad_filter=True,
            initial_prompt=self._initial_prompt,
        )
        return "".join(seg.text for seg in segments).strip()