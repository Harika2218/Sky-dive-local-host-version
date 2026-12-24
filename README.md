# Skydive Agent (Local Windows Version)

A real-time, voice-first Windows desktop AI agent powered by **Gemini Live API** (`gemini-4-live`) and the **Google Antigravity SDK**.

## Features

- **Real-Time Voice & Vision (Gemini Live API):** Full-duplex WebSocket streaming with live screen awareness, natural voice responses, instant barge-in interruption, and automatic multi-turn handling.
- **Interactive `Act` & `Guide` Modes:** One-click toggle on the floating HUD pill between **Interactive Act Mode** (opens apps, clicks, types, scrolls, highlights) and **Highlight-Only Guide Mode** (visual coaching only, no mouse/keyboard actions).
- **Glowing Click-Through Overlay (PySide6):** Always-on-top, per-monitor DPI-aware Win32 click-through overlay with pulsing boxes, circles, arrows, labels, click ripples, and voice-customizable color themes.
- **Pixel-Exact Icon Highlighting & Clicking:** Uses **Windows UI Automation** (`highlight_ui_element`, `click_ui_element`, `find_ui_elements`) for accurate targeting across native apps and browsers.
- **Smart Windows App Launcher:** Opens native & Microsoft Store/UWP apps (WhatsApp, Spotify, Settings, Calculator, Notepad, VS Code, Terminal, etc.) via `Get-StartApps` and URI/URL aliases.
- **Multi-Account Email & Browser Profile Selector:** `list_browser_profiles` and `open_email_account` detect local Chrome/Edge profiles (names & emails only — never cookies or passwords) and launch directly with `--profile-directory` + `?authuser=`. Refuses to guess if multiple profiles exist.
- **Google Antigravity SDK Backend:** Runs coding, file edits, sandboxed terminal commands, and research asynchronously in the background while voice stays responsive.
- **Safety Guardrails:** Confirmation popups for sensitive actions (`delete`, `shutdown`, `restart`, `purchase`, `send email`, etc.) and a global kill switch (**`Ctrl+Shift+X`**) that clears the overlay and stops all actions immediately.

## Requirements

- Windows 10/11
- **Python 3.10–3.13** (recommended: **Python 3.11**, required for `google-antigravity` binary wheel compatibility)
- A Google AI Studio API key (free tier works for Live API + UI Automation + Antigravity; Google's dedicated Computer Use tool requires paid billing)

## Quickstart

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set your `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/app/api-keys) in `.env` (or click **Key** on the floating HUD after launch).

### Check Setup & Available Models

```powershell
python scripts\check_setup.py
```

### Run Skydive

```powershell
.\run.ps1
```

Or manually:

```powershell
$env:PYTHONPATH = "src"
python -m skydive.app
```

Wear headphones for the cleanest barge-in without speaker echo, click **Start**, and talk naturally. Press **`Ctrl+Shift+X`** (or click **Stop All**) anytime to stop all actions and clear the overlay.

## Project Structure

```text
├── scripts/
│   ├── check_setup.py      # Dependency, display, audio & model discovery check
│   ├── diag_audio.py       # Microphone level diagnostic helper
│   └── test_live_ping.py   # Live WebSocket handshake & audio reply test
├── src/skydive/
│   ├── app.py              # Qt + asyncio entrypoint & global hotkey
│   ├── agy_backend.py      # Google Antigravity SDK background agent
│   ├── audio.py            # Full-duplex PCM audio I/O with resample fallback
│   ├── computer_use.py     # Optional Gemini Computer Use worker (paid tier)
│   ├── config.py           # .env loader & per-monitor DPI awareness
│   ├── desktop_tools.py    # Win32 input, UI Automation, app & profile launchers
│   ├── hud.py              # Draggable floating control pill & dialogs
│   ├── live_engine.py      # Gemini Live WebSocket orchestrator & 21 tools
│   ├── models.py           # Dynamic Gemini Live & vision model discovery
│   ├── overlay.py          # Transparent click-through glowing annotation overlay
│   └── screen.py           # DPI-aware screen capture & change throttling
├── .env.example            # Safe configuration template (no secrets)
├── pyproject.toml
├── requirements.txt
└── run.ps1
```

## Privacy & Safety

- `.env` and `*.log` are excluded via `.gitignore` — never commit your API key or `skydive.log`.
- If using a **free-tier** Gemini API key, close passwords/banking windows while sharing your screen.
