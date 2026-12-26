"""Play the "interviewer" through a normal multimedia audio path.

Why this helper exists
----------------------
``SpeechSynthesizer.Speak()`` renders to the Windows *communications* endpoint.
On a Bluetooth headset that endpoint is the Hands-Free (HFP/SCO) link, whose
WASAPI loopback is a loud low-frequency rumble: the capture produces noise,
Whisper returns nothing and the end-to-end test fails for a reason that has
nothing to do with the app.

Meeting software (Zoom / Teams / 腾讯会议) renders to the *multimedia* endpoint
instead. To stay representative the tests render the sentence to a WAV with
SAPI and play that WAV back with ``System.Media.SoundPlayer`` (winmm), which is
the same path a normal media player uses.

Both helpers deliberately shell out to Windows PowerShell 5.1, where
``System.Speech`` and ``System.Media`` are available without extra assemblies.
"""

import base64
import os
import subprocess
import tempfile

DEFAULT_VOICE = "Microsoft Huihui Desktop"
DEFAULT_WAV = os.path.join(tempfile.gettempdir(), "ia_test_question.wav")

_RENDER_PS = r"""
Add-Type -AssemblyName System.Speech
$t = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:IA_TTS_B64))
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($env:IA_TTS_VOICE) { try { $s.SelectVoice($env:IA_TTS_VOICE) } catch {} }
$s.Rate = -1
$s.SetOutputToWaveFile($env:IA_TTS_WAV)
$s.Speak($t)
$s.Dispose()
"""

_PLAY_PS = r"""
$p = New-Object System.Media.SoundPlayer
$p.SoundLocation = $env:IA_TTS_WAV
$p.Load()
$p.PlaySync()
$p.Dispose()
"""


def render_tts(text: str, wav_path: str | None = None, voice: str = DEFAULT_VOICE) -> str:
    """Synthesise `text` into a WAV file (no playback). Returns the path."""
    wav_path = wav_path or DEFAULT_WAV
    env = dict(
        os.environ,
        IA_TTS_B64=base64.b64encode(text.encode("utf-8")).decode("ascii"),
        IA_TTS_WAV=wav_path,
        IA_TTS_VOICE=voice,
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", _RENDER_PS],
        env=env, check=False, capture_output=True,
    )
    if not os.path.exists(wav_path):
        raise RuntimeError(f"TTS render failed, no WAV produced: {wav_path}")
    return wav_path


def speak_async(wav_path: str) -> subprocess.Popen:
    """Play a rendered WAV through the default multimedia device."""
    env = dict(os.environ, IA_TTS_WAV=wav_path)
    return subprocess.Popen(
        ["powershell", "-NoProfile", "-Command", _PLAY_PS],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
    )


def speak(text: str, voice: str = DEFAULT_VOICE) -> int:
    """Render and play `text`, blocking until playback finishes."""
    proc = speak_async(render_tts(text, voice=voice))
    return proc.wait()
