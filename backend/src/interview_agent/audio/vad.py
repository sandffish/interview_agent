import numpy as np
import torch
from typing import Optional
from interview_agent.utils.logger import logger


class VoiceActivityDetector:
    """Voice activity detection using silero-vad.

    Silero VAD requires 512 samples (at 16kHz) per inference call.
    This class handles chunking of larger audio arrays into 512-sample windows.
    """

    def __init__(self, threshold: float = 0.5, sample_rate: int = 16000):
        self.threshold = threshold
        self.sample_rate = sample_rate
        self._model = None
        self._chunk_size = 512 if sample_rate == 16000 else 256

    def _load_model(self):
        if self._model is not None:
            return

        try:
            from silero_vad import load_silero_vad
            self._model = load_silero_vad()
            logger.info("Silero VAD model loaded (via silero_vad package)")
        except Exception as e:
            logger.warning(f"Failed to load silero-vad, using energy-based VAD: {e}")
            self._model = False

    def has_speech(self, audio_chunk: np.ndarray) -> bool:
        """Check if audio chunk contains speech.

        Args:
            audio_chunk: float32 numpy array, values in [-1, 1]
        """
        return self.probability(audio_chunk) > self.threshold

    def probability(self, audio_chunk: np.ndarray) -> float:
        """Return the max speech probability across the chunk (0.0 - 1.0).

        Silero VAD only accepts fixed-size windows, so the chunk is scanned in
        512-sample steps and the highest score wins. That makes the detector
        fire as soon as *any* part of the chunk contains speech, which is what
        real-time segmentation needs.
        """
        self._load_model()

        if self._model is False:
            return 1.0 if self._energy_vad(audio_chunk) else 0.0

        if audio_chunk is None or len(audio_chunk) < self._chunk_size:
            return 0.0

        try:
            tensor = torch.from_numpy(np.ascontiguousarray(audio_chunk)).float()
            best = 0.0
            for i in range(0, len(tensor) - self._chunk_size + 1, self._chunk_size):
                window = tensor[i:i + self._chunk_size]
                score = float(self._model(window, self.sample_rate).item())
                if score > best:
                    best = score
            return best
        except Exception as e:
            logger.warning(f"Silero VAD inference error, falling back to energy: {e}")
            return 1.0 if self._energy_vad(audio_chunk) else 0.0

    def reset(self):
        """Clear the model's internal RNN state between listening sessions."""
        if self._model is None or self._model is False:
            return
        try:
            self._model.reset_states()
        except Exception:
            pass

    def _energy_vad(self, audio_chunk: np.ndarray) -> bool:
        """Fallback energy-based VAD."""
        energy = np.sqrt(np.mean(audio_chunk.astype(np.float32) ** 2))
        return energy > 0.01
