import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from interview_agent.audio.capture import SystemAudioCapture
from interview_agent.audio.hotkey import GlobalHotkeys
from interview_agent.core.config import get_config
from interview_agent.utils.logger import logger

router = APIRouter(prefix="/api/audio", tags=["audio"])

# One OS-level hotkey registration serves every connected tab, so a second
# browser window does not fight the first one for the F2 key.
_active_listeners: set = set()
_hotkey_manager: GlobalHotkeys | None = None


async def _hotkey_toggle(listener) -> None:
    status = listener.active_status
    if status in ("recording", "listening"):
        await listener.notify("全局热键：停止录制")
        await listener.stop()
    elif status == "idle":
        label = "开始录制" if listener.mode == "manual" else "开始监听"
        await listener.notify(f"全局热键：{label}")
        await listener.toggle()


async def _hotkey_stop(listener) -> None:
    if listener.active_status != "idle":
        await listener.notify("全局热键：停止")
        await listener.stop()


def _bind_hotkeys(listener) -> None:
    """Register the system-wide hotkeys once, dispatching to every listener."""
    global _hotkey_manager
    _active_listeners.add(listener)
    if _hotkey_manager is not None:
        return

    cfg = get_config().audio.hotkeys
    if not cfg.enabled:
        logger.info("Global hotkeys disabled by config")
        return

    loop = asyncio.get_running_loop()

    def broadcast(factory) -> None:
        # Runs on the hotkey thread; hop back onto the event loop.
        for target in list(_active_listeners):
            try:
                loop.call_soon_threadsafe(
                    lambda t=target: asyncio.ensure_future(factory(t))
                )
            except RuntimeError:  # loop already closed
                pass

    bindings = {cfg.toggle: lambda: broadcast(_hotkey_toggle)}
    if cfg.stop:
        bindings[cfg.stop] = lambda: broadcast(_hotkey_stop)

    manager = GlobalHotkeys(bindings)
    if manager.start():
        _hotkey_manager = manager
        logger.info(f"Global hotkey active: {cfg.toggle} -> start/stop recording")
    else:
        logger.warning("Global hotkeys unavailable; falling back to page-only keys")


def _unbind_hotkeys(listener) -> None:
    global _hotkey_manager
    _active_listeners.discard(listener)
    if _active_listeners or _hotkey_manager is None:
        return
    _hotkey_manager.stop()
    _hotkey_manager = None
    logger.info("Global hotkeys released")


@router.get("/devices")
async def list_devices():
    """List every WASAPI loopback device we can tap (i.e. what you hear)."""
    try:
        return {"devices": SystemAudioCapture.list_loopback_devices()}
    except ImportError:
        return {
            "devices": [],
            "error": "pyaudiowpatch 未安装，请运行: pip install pyaudiowpatch",
        }
    except Exception as exc:
        logger.error(f"Failed to enumerate audio devices: {exc}")
        return {"devices": [], "error": str(exc)}


@router.get("/diagnostics")
async def diagnostics():
    """Report which parts of the audio stack are usable on this machine."""
    import importlib.util

    from interview_agent.core.config import get_config

    def has(module: str) -> bool:
        try:
            return importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            return False

    stt_cfg = get_config().audio.stt
    checks = {
        "pyaudiowpatch": has("pyaudiowpatch"),
        "silero_vad": has("silero_vad"),
        "faster_whisper": has("faster_whisper"),
        "torch": has("torch"),
    }
    devices: list[dict] = []
    device_error = None
    if checks["pyaudiowpatch"]:
        try:
            devices = SystemAudioCapture.list_loopback_devices()
        except Exception as exc:  # pragma: no cover - machine dependent
            device_error = str(exc)

    ready = checks["pyaudiowpatch"] and (
        stt_cfg.provider == "api" or checks["faster_whisper"]
    )
    return {
        "ready": ready,
        "checks": checks,
        "stt_provider": stt_cfg.provider,
        "loopback_devices": devices,
        "device_error": device_error,
    }


@router.websocket("/ws")
async def audio_websocket(websocket: WebSocket):
    """WebSocket endpoint for real-time interview audio monitoring.

    Client -> server::

        {"action": "start", "mode": "auto"|"manual", "device": <index|name|null>}
        {"action": "stop"}
        {"action": "record_start", "device": ...}
        {"action": "record_stop"}
        {"action": "set_device", "device": ...}
        {"action": "process_text", "text": "..."}
        {"action": "get_status"} / {"action": "ping"}

    Server -> client: ``{"type": ..., "data": ...}`` with type in
    ``status / audio_level / transcript / question_detected / answer_chunk /
    answer_done / info / error / pong``.
    """
    await websocket.accept()
    logger.info("Audio WebSocket connected")

    try:
        import pyaudiowpatch  # noqa: F401
    except ImportError as exc:
        await websocket.send_json(
            {
                "type": "error",
                "data": f"缺少音频依赖 ({exc})，请运行: pip install pyaudiowpatch",
            }
        )
        await websocket.close()
        return

    from interview_agent.audio.listener import AudioListener

    listener = AudioListener(websocket)
    _bind_hotkeys(listener)
    await websocket.send_json({"type": "status", "data": "connected"})

    hotkey_cfg = get_config().audio.hotkeys
    if hotkey_cfg.enabled:
        await websocket.send_json(
            {
                "type": "info",
                "data": {
                    "message": f"全局热键 {hotkey_cfg.toggle.upper()} 已启用：焦点在会议软件里也能开始/停止录制。",
                    "hotkeys": {"toggle": hotkey_cfg.toggle, "stop": hotkey_cfg.stop},
                },
            }
        )

    try:
        while True:
            payload = await websocket.receive_json()
            if not isinstance(payload, dict):
                continue
            action = payload.get("action")

            if action == "start":
                await listener.start(
                    mode=payload.get("mode") or "auto",
                    device=payload.get("device"),
                )
            elif action == "record_start":
                await listener.start(mode="manual", device=payload.get("device"))
            elif action in ("stop", "record_stop"):
                await listener.stop()
            elif action == "set_mode":
                await listener.set_mode(payload.get("mode"))
            elif action == "set_device":
                await listener.set_device(payload.get("device"))
            elif action == "process_text":
                await listener.process_text(payload.get("text", ""))
            elif action == "get_status":
                await websocket.send_json({"type": "status", "data": listener.active_status})
            elif action == "ping":
                await websocket.send_json({"type": "pong", "data": ""})
            else:
                await websocket.send_json({"type": "error", "data": f"未知指令: {action!r}"})

    except WebSocketDisconnect:
        logger.info("Audio WebSocket disconnected")
    except Exception as exc:
        logger.error(f"Audio WebSocket error: {exc}")
        try:
            await websocket.send_json({"type": "error", "data": str(exc)})
        except Exception:
            pass
    finally:
        _unbind_hotkeys(listener)
        # Cancel capture + any in-flight STT/LLM tail so nothing outlives the socket.
        try:
            await listener.shutdown()
        except Exception:
            pass
