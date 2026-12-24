from __future__ import annotations

import asyncio
import sys
import threading

from pynput import keyboard
from PySide6.QtWidgets import QApplication

from .audio import list_input_devices
from .config import SkydiveConfig, enable_per_monitor_dpi_awareness, save_api_key_to_env
from .hud import SettingsDialog, SkydiveHUD
from .live_engine import SkydiveLiveEngine
from .overlay import SkydiveOverlay
from .screen import ScreenCapture


def _start_asyncio_thread() -> tuple[asyncio.AbstractEventLoop, threading.Thread]:
    loop = asyncio.new_event_loop()

    def _runner() -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    thread = threading.Thread(target=_runner, name="skydive-asyncio", daemon=True)
    thread.start()
    return loop, thread


def main() -> int:
    enable_per_monitor_dpi_awareness()
    config = SkydiveConfig.load()

    app = QApplication(sys.argv)
    app.setApplicationName("Skydive Agent")
    app.setQuitOnLastWindowClosed(True)

    screen = ScreenCapture(
        monitor_index=config.monitor_index,
        max_width=config.max_frame_width,
        jpeg_quality=config.frame_jpeg_quality,
    )
    monitor = screen.get_monitor()

    overlay = SkydiveOverlay(
        monitor=monitor,
        accent_color=config.overlay_accent_color,
        text_color=config.overlay_text_color,
        bg_color=config.overlay_bg_color,
    )
    overlay.show()

    hud = SkydiveHUD(
        input_devices=list_input_devices(),
        act_mode=config.allow_desktop_control,
    )
    hud.show()
    # Place HUD near top-center of primary monitor in Qt logical coords
    dpr = hud.screen().devicePixelRatio() if hud.screen() else 1.0
    hud.adjustSize()
    hud.move(
        int((monitor.left + (monitor.width / 2)) / dpr - hud.width() / 2),
        int((monitor.top / dpr) + 18),
    )

    loop, _loop_thread = _start_asyncio_thread()

    engine = SkydiveLiveEngine(
        config=config,
        screen=screen,
        overlay=overlay,
        on_status=hud.set_status,
        on_caption=hud.set_caption,
        on_level=hud.set_level,
        confirm_fn=hud.request_confirmation_blocking,
    )

    def on_connect() -> None:
        hud.set_connected(True)
        engine.start(loop)

    def on_disconnect() -> None:
        hud.set_connected(False)
        engine.stop(loop)

    def on_kill() -> None:
        engine.kill_all(loop)

    def on_settings() -> None:
        def _save(key: str) -> None:
            save_api_key_to_env(key)
            engine.update_api_key(key)
            hud.set_caption("Saved GEMINI_API_KEY to .env. Click Start to connect.")

        dlg = SettingsDialog(config.gemini_api_key, _save, parent=hud)
        dlg.exec()

    hud.sig_connect.connect(on_connect)
    hud.sig_disconnect.connect(on_disconnect)
    hud.sig_toggle_mute.connect(engine.set_muted)
    hud.sig_toggle_screen.connect(engine.set_screen_sharing)
    hud.sig_clear_overlay.connect(overlay.clear)
    def on_toggle_act_mode(act_mode: bool) -> None:
        engine.set_act_mode(act_mode)
        label = "Interactive Act Mode (can open apps, click, type & highlight)" if act_mode else "Highlight-Only Guide Mode"
        hud.set_caption(f"Switched to {label}. Restarting session if connected…")
        if hud._connected:
            engine.stop(loop)
            engine.start(loop)

    hud.sig_kill.connect(on_kill)
    hud.sig_open_settings.connect(on_settings)
    hud.sig_mic_changed.connect(engine.set_input_device)
    hud.sig_toggle_act_mode.connect(on_toggle_act_mode)

    # Global kill-switch hotkey (default: Ctrl+Shift+Esc)
    hotkeys: keyboard.GlobalHotKeys | None = None
    try:
        hotkeys = keyboard.GlobalHotKeys({config.kill_switch_hotkey: on_kill})
        hotkeys.daemon = True
        hotkeys.start()
    except Exception as exc:
        hud.set_caption(f"Hotkey registration warning: {exc}")

    exit_code = app.exec()

    if hotkeys:
        try:
            hotkeys.stop()
        except Exception:
            pass
    engine.stop(loop)
    try:
        asyncio.run_coroutine_threadsafe(engine.agy.stop(), loop).result(timeout=3.0)
    except Exception:
        pass
    loop.call_soon_threadsafe(loop.stop)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
