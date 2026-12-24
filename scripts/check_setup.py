from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from skydive.config import SkydiveConfig, enable_per_monitor_dpi_awareness


def check_pkg(name: str, import_name: str | None = None) -> bool:
    mod_name = import_name or name
    try:
        mod = importlib.import_module(mod_name)
        ver = getattr(mod, "__version__", "installed")
        print(f"  [OK] {name}: {ver}")
        return True
    except Exception as exc:
        print(f"  [MISSING] {name}: {exc}")
        return False


def main() -> int:
    enable_per_monitor_dpi_awareness()
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    print("\nDependencies:")
    pkgs = [
        ("google-genai", "google.genai"),
        ("google-antigravity", "google.antigravity"),
        ("PySide6", "PySide6"),
        ("sounddevice", "sounddevice"),
        ("mss", "mss"),
        ("Pillow", "PIL"),
        ("numpy", "numpy"),
        ("pyautogui", "pyautogui"),
        ("pynput", "pynput"),
        ("uiautomation", "uiautomation"),
        ("python-dotenv", "dotenv"),
    ]
    for pkg, mod in pkgs:
        check_pkg(pkg, mod)

    print("\nDisplays:")
    try:
        from skydive.screen import ScreenCapture

        for m in ScreenCapture().list_monitors():
            print(f"  Monitor {m.index}: {m.width}x{m.height} at ({m.left}, {m.top})")
    except Exception as exc:
        print(f"  [WARN] Screen check failed: {exc}")

    print("\nAudio Devices:")
    try:
        import sounddevice as sd

        print(f"  Default devices (in, out): {sd.default.device}")
        in_info = sd.query_devices(kind="input")
        out_info = sd.query_devices(kind="output")
        print(f"  Mic:     {in_info['name']}")
        print(f"  Speaker: {out_info['name']}")
    except Exception as exc:
        print(f"  [WARN] Audio check failed: {exc}")

    cfg = SkydiveConfig.load()
    print(f"\nGEMINI_API_KEY: {'SET' if cfg.gemini_api_key else 'NOT SET'}")
    if cfg.gemini_api_key:
        print("\nDiscovering Gemini models on your API key...")
        try:
            from skydive.models import discover_models

            d = discover_models(cfg.gemini_api_key)
            print(f"  Recommended Live model:         {d.recommended_live or '(none found)'}")
            print(f"  Recommended Computer Use model: {d.recommended_computer_use or '(none found)'}")
            print(f"  All Live-capable models ({len(d.live_models)}): {', '.join(d.live_models[:10])}")
        except Exception as exc:
            print(f"  [ERROR] Model discovery failed: {exc}")
    else:
        print("  -> Get a key at https://aistudio.google.com/app/api-keys")
        print("  -> Paste it into skydive-agent/.env or click 'Key' in the Skydive HUD.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
