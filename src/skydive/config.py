from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"


def enable_per_monitor_dpi_awareness() -> None:
    """Ensure Windows coordinates match physical pixels across DPI scaling (e.g. 125%/150%)."""
    if os.name != "nt":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class SkydiveConfig:
    gemini_api_key: str = ""
    live_model: str = ""
    computer_use_model: str = ""
    antigravity_model: str = ""

    voice_name: str = "Aoede"
    monitor_index: int = 1
    max_frame_width: int = 1280
    frame_interval_active_s: float = 1.0
    frame_interval_idle_s: float = 3.0
    frame_jpeg_quality: int = 72
    frame_diff_threshold: float = 2.0

    input_sample_rate: int = 16000
    output_sample_rate: int = 24000
    audio_chunk_ms: int = 60

    kill_switch_hotkey: str = "<ctrl>+<shift>+x"
    confirm_sensitive_actions: bool = True
    allow_desktop_control: bool = True
    allow_antigravity_write: bool = True

    overlay_accent_color: str = "#38bdf8"
    overlay_text_color: str = "#f8fafc"
    overlay_bg_color: str = "#0f172a"
    workspace_dir: str = str(PROJECT_ROOT)

    @classmethod
    def load(cls, env_path: Path = ENV_PATH) -> "SkydiveConfig":
        if env_path.exists():
            load_dotenv(env_path, override=False)
        return cls(
            gemini_api_key=(
                os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
            ).strip(),
            live_model=os.getenv("LIVE_MODEL", "").strip(),
            computer_use_model=os.getenv("COMPUTER_USE_MODEL", "").strip(),
            antigravity_model=os.getenv("ANTIGRAVITY_MODEL", "").strip(),
            voice_name=os.getenv("VOICE_NAME", "Aoede").strip() or "Aoede",
            monitor_index=int(os.getenv("MONITOR_INDEX", "1")),
            max_frame_width=int(os.getenv("MAX_FRAME_WIDTH", "1280")),
            frame_interval_active_s=float(os.getenv("FRAME_INTERVAL_ACTIVE_S", "1.0")),
            frame_interval_idle_s=float(os.getenv("FRAME_INTERVAL_IDLE_S", "3.0")),
            frame_jpeg_quality=int(os.getenv("FRAME_JPEG_QUALITY", "72")),
            kill_switch_hotkey=os.getenv("KILL_SWITCH_HOTKEY", "<ctrl>+<shift>+x").strip(),
            confirm_sensitive_actions=_env_bool("CONFIRM_SENSITIVE_ACTIONS", True),
            allow_desktop_control=_env_bool("ALLOW_DESKTOP_CONTROL", True),
            allow_antigravity_write=_env_bool("ALLOW_ANTIGRAVITY_WRITE", True),
            overlay_accent_color=os.getenv("OVERLAY_ACCENT_COLOR", "#38bdf8").strip(),
            overlay_text_color=os.getenv("OVERLAY_TEXT_COLOR", "#f8fafc").strip(),
            overlay_bg_color=os.getenv("OVERLAY_BG_COLOR", "#0f172a").strip(),
        )


def save_api_key_to_env(api_key: str, env_path: Path = ENV_PATH) -> None:
    """Persist GEMINI_API_KEY into .env without clobbering other variables."""
    api_key = api_key.strip()
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    elif (PROJECT_ROOT / ".env.example").exists():
        lines = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()

    updated = False
    new_lines: list[str] = []
    for line in lines:
        if line.startswith("GEMINI_API_KEY="):
            new_lines.append(f"GEMINI_API_KEY={api_key}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.insert(0, f"GEMINI_API_KEY={api_key}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    os.environ["GEMINI_API_KEY"] = api_key
