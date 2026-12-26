import numpy as np
from typing import Any, Generator, Optional
from interview_agent.utils.logger import logger


class SystemAudioCapture:
    """Capture system audio using PyAudioWPatch WASAPI loopback.

    WASAPI loopback devices typically only support the device's native sample rate
    (e.g. 44100 or 48000). We capture at the device's native rate and resample
    to the target rate (default 16000) for downstream VAD/STT.

    `device` selects which loopback device to tap:
      - None            -> the system default output (what you actually hear)
      - int             -> the PyAudio device index
      - str             -> case-insensitive substring match on the device name
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        chunk_duration_ms: int = 500,
        device: int | str | None = None,
        on_device: Any = None,
    ):
        self.target_sample_rate = sample_rate
        self.chunk_duration_ms = chunk_duration_ms
        self.device = device
        # Called once the stream is open, with the resolved device description.
        # WASAPI loopback only delivers packets while the endpoint is rendering,
        # so callers must not have to wait for audio to learn which device is
        # being tapped.
        self._on_device = on_device
        self._pyaudio = None
        self._stream = None
        self._running = False
        self.device_info: Optional[dict] = None

    @staticmethod
    def list_loopback_devices() -> list[dict]:
        """Return every WASAPI loopback (speaker) device available for capture."""
        import pyaudiowpatch as pyaudio

        pa = pyaudio.PyAudio()
        try:
            devices: list[dict] = []
            try:
                default_index = pa.get_default_wasapi_loopback()["index"]
            except Exception:
                default_index = None
            for dev in pa.get_loopback_device_info_generator():
                devices.append(
                    {
                        "index": dev["index"],
                        "name": dev["name"],
                        "channels": int(dev["maxInputChannels"]),
                        "sample_rate": int(dev["defaultSampleRate"]),
                        "is_default": dev["index"] == default_index,
                    }
                )
            return devices
        finally:
            pa.terminate()

    def _resolve_device(self, pa: Any) -> dict:
        """Pick the loopback device info dict for `self.device`."""
        if self.device is None or self.device == "":
            try:
                return pa.get_default_wasapi_loopback()
            except Exception:
                loopback = list(pa.get_loopback_device_info_generator())
                if not loopback:
                    raise RuntimeError(
                        "未找到可用的系统回环(loopback)音频设备，请确认电脑有可用的播放设备"
                    )
                return loopback[0]

        if isinstance(self.device, int):
            info = pa.get_device_info_by_index(self.device)
            if int(info.get("maxInputChannels", 0)) <= 0:
                raise RuntimeError(f"设备 {self.device} 不支持音频输入/回环捕获")
            return info

        needle = str(self.device).strip().lower()
        matches = [
            d for d in pa.get_loopback_device_info_generator()
            if needle in str(d["name"]).lower()
        ]
        if not matches:
            raise RuntimeError(f"没有名称包含 {self.device!r} 的回环设备")
        exact = [d for d in matches if str(d["name"]).lower() == needle]
        return exact[0] if exact else matches[0]

    def _resample(self, audio_int16: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
        """Simple linear resampling from src_rate to dst_rate."""
        if src_rate == dst_rate:
            return audio_int16
        ratio = dst_rate / src_rate
        n_src = len(audio_int16)
        n_dst = int(n_src * ratio)
        indices = np.linspace(0, n_src - 1, n_dst)
        resampled = np.interp(indices, np.arange(n_src), audio_int16.astype(np.float64))
        return resampled.astype(np.int16)

    def start(self) -> Generator[bytes, None, None]:
        """Start capturing audio, yielding resampled 16kHz mono chunks."""
        try:
            import pyaudiowpatch as pyaudio
        except ImportError:
            logger.error("pyaudiowpatch not installed")
            raise

        self._pyaudio = pyaudio.PyAudio()

        default_speakers = self._resolve_device(self._pyaudio)
        self.device_info = {
            "index": default_speakers["index"],
            "name": str(default_speakers["name"]),
            "sample_rate": int(default_speakers["defaultSampleRate"]),
        }

        # Use the device's native sample rate
        device_rate = int(default_speakers["defaultSampleRate"])
        device_channels = int(default_speakers["maxInputChannels"])
        # Capture mono only
        capture_channels = min(device_channels, 2)

        # Chunk size at native rate
        native_chunk_size = int(device_rate * self.chunk_duration_ms / 1000)

        logger.info(
            f"Using audio device: {default_speakers['name']}, "
            f"native_rate={device_rate}, channels={capture_channels}, "
            f"target_rate={self.target_sample_rate}"
        )

        # Open stream at device's native rate
        self._stream = self._pyaudio.open(
            format=pyaudio.paInt16,
            channels=capture_channels,
            rate=device_rate,
            input=True,
            frames_per_buffer=native_chunk_size,
            input_device_index=default_speakers["index"],
        )

        self._running = True
        logger.info("Audio capture started")
        if self._on_device is not None:
            try:
                self._on_device(dict(self.device_info))
            except Exception as exc:  # pragma: no cover - callback is best effort
                logger.warning(f"on_device callback failed: {exc}")

        try:
            while self._running:
                data = self._stream.read(native_chunk_size, exception_on_overflow=False)
                audio = np.frombuffer(data, dtype=np.int16)

                # Downmix to mono if stereo
                if capture_channels > 1:
                    audio = audio.reshape(-1, capture_channels).mean(axis=1).astype(np.int16)

                # Resample to target rate
                audio = self._resample(audio, device_rate, self.target_sample_rate)

                yield audio.tobytes()
        finally:
            self.stop()

    def abort(self) -> None:
        """Release the stream from another thread to unblock a pending read().

        WASAPI loopback delivers nothing while the endpoint is idle, so the
        capture thread can sit inside ``stream.read()`` indefinitely - which is
        exactly what happens when the user stops recording during a pause in the
        conversation. Stopping the PortAudio stream from the control thread
        makes that blocked read return straight away.
        """
        self._running = False
        stream = self._stream
        if stream is None:
            return
        try:
            stream.stop_stream()
        except Exception:
            pass

    def stop(self):
        """Stop audio capture safely."""
        self._running = False
        # Close stream first
        if self._stream:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        # Then terminate pyaudio
        if self._pyaudio:
            try:
                self._pyaudio.terminate()
            except Exception:
                pass
            self._pyaudio = None
        logger.info("Audio capture stopped")

    @property
    def is_running(self) -> bool:
        return self._running
