# Skydive Agent (Local Windows Version)

A real-time, voice-first Windows desktop AI agent powered by **Gemini Live API** (`gemini-4-live`) and the **Google Antigravity SDK**.

---

## Features

- **Real-Time Voice & Vision (Gemini Live API):** Full-duplex WebSocket streaming with live screen awareness, natural voice responses, instant barge-in interruption, and multi-turn conversation handling.
- **Interactive `Act` & `Guide` Modes:** One-click toggle on the floating HUD pill between **Interactive Act Mode** (opens apps, clicks, types, scrolls, highlights) and **Highlight-Only Guide Mode** (visual coaching only, no mouse/keyboard actions).
- **Glowing Click-Through Overlay (PySide6):** Always-on-top, per-monitor DPI-aware Win32 click-through overlay with pulsing boxes, circles, arrows, labels, click ripples, and voice-customizable color themes.
- **Pixel-Exact Icon Highlighting & Clicking:** Uses **Windows UI Automation** (`highlight_ui_element`, `click_ui_element`, `find_ui_elements`) for accurate targeting across native apps and browsers.
- **Smart Windows App Launcher:** Opens native & Microsoft Store/UWP apps (WhatsApp, Spotify, Settings, Calculator, Notepad, VS Code, Terminal, etc.) via `Get-StartApps` and URI/URL aliases.
- **Multi-Account Email & Browser Profile Selector:** `list_browser_profiles` and `open_email_account` detect local Chrome/Edge profiles (names & emails only — never cookies or passwords) and launch directly with `--profile-directory` + `?authuser=`. Refuses to guess when multiple profiles exist.
- **Google Antigravity SDK Backend:** Runs coding, file edits, sandboxed terminal commands, and research asynchronously in the background while voice stays responsive.
- **Safety Guardrails:** Confirmation popups for sensitive actions (`delete`, `shutdown`, `restart`, `purchase`, `send email`, etc.) and a global kill switch (**`Ctrl+Shift+X`**) that clears the overlay and stops all actions immediately.

---

## Try Skydive on Your Laptop (Step-by-Step Guide)

### What You Need First (Prerequisites)

- **OS:** Windows 10 or Windows 11
- **Python:** **Python 3.10–3.13** (**Python 3.11 recommended** — `google-antigravity` wheels do not yet target Python 3.14)
- **Git:** [Install Git for Windows](https://git-scm.com/download/win)
- **Gemini API Key:** Create one in [Google AI Studio](https://aistudio.google.com/app/api-keys)
  - A **free-tier key works** for Live API voice/vision, glowing highlights, UI Automation, app launching, and Antigravity background tasks.
  - A **paid-tier key** is only required for higher rate limits and Google's dedicated `run_computer_use_task` tool.
- **Audio:** **Headphones/earbuds strongly recommended** so speaker sound doesn't bleed into your microphone and trigger accidental barge-in.

---

### Step 1: Clone the Repository

Open **PowerShell** and run:

```powershell
git clone https://github.com/Harika2218/Sky-dive-local-host-version.git
cd Sky-dive-local-host-version
```

### Step 2: Set Up a Python 3.11 Virtual Environment

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> **Tip:** If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or skip activation and call `.\.venv\Scripts\python.exe` directly.

### Step 3: Add Your Gemini API Key

Copy the template config file:

```powershell
Copy-Item .env.example .env
```

Open `.env` in Notepad or VS Code and add your key:

```env
GEMINI_API_KEY=your_api_key_here
LIVE_MODEL=gemini-4-live
ALLOW_DESKTOP_CONTROL=true
KILL_SWITCH_HOTKEY=<ctrl>+<shift>+x
```

*(You can also leave `GEMINI_API_KEY=` blank and paste it later using the **Key** button on the floating HUD.)*

> **Never commit `.env`!** It is already listed in `.gitignore`.

### Step 4: Check Your Setup & Test Live Connection

Verify dependencies, display resolution/DPI, microphone, and Gemini models enabled on your account:

```powershell
.\.venv\Scripts\python.exe scripts\check_setup.py
```

Optional — verify your microphone levels if you have both a laptop mic and a Bluetooth headset:

```powershell
.\.venv\Scripts\python.exe scripts\diag_audio.py
```

Optional — confirm Gemini Live WebSocket handshake and audio reply:

```powershell
.\.venv\Scripts\python.exe scripts\test_live_ping.py
```

### Step 5: Launch Skydive

```powershell
.\run.ps1
```

Or launch manually:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m skydive.app
```

You should see a dark floating **Skydive HUD pill** near the top-center of your screen.

1. Pick your microphone from the dropdown (keep **Default Mic** if it hears you cleanly).
2. Click **Start** — wait for the dot to turn **green (`Live`)**. You'll hear *"Skydive is ready!"*
3. Watch the level bar turn **green** when you speak and **blue** when Skydive speaks.
4. Interrupt it mid-sentence anytime — it stops speaking immediately and listens.

---

## Things to Try First (Voice Commands)

### Visual Icon Highlighting
- *"Highlight the [button or tab name] on my screen."*
- *"Circle the search bar in green."*
- *"Draw an arrow pointing to the Start button with a label 'Click here'."*
- *"No, clear that and highlight [other item] instead."*
- *"Change your overlay color to orange."*
- *"Clear the screen."*

### Opening Apps & Multi-Account Email
- *"Open WhatsApp."* / *"Open Calculator."* / *"Open Windows Settings."* / *"Open YouTube."*
- *"Which Chrome profiles do I have?"*
- *"Open Gmail for [profile name or email]."*
- *"Open Gmail."* (Skydive will ask which account to open instead of guessing.)

### Mouse, Keyboard & Antigravity Tasks
- *"Click the [button name]."* / *"Scroll down."* / *"Type hello from Skydive."*
- *"Press Ctrl+T."* / *"Switch windows with Alt+Tab."*
- *"Use Antigravity to create a file called `notes.txt` with a short summary."*
- *"What's the status of my Antigravity task?"*

### Controls & Modes
- **`Act` / `Guide` button:** Toggle between **Interactive Act Mode** (full control) and **Highlight-Only Guide Mode** (safe visual coaching only — no mouse/keyboard actions).
- **`Screen On` / `Screen Off`:** Pause live screenshots anytime to save API quota or protect privacy.
- **`Mic On` / `Muted`:** Mute your microphone without disconnecting.
- **`Ctrl+Shift+X`** (or **Stop All**): Emergency kill switch — aborts actions, stops speech, and clears the overlay immediately.

---

## Safety & Privacy Guidelines

1. **Protect your API key:** Never share screenshots of `.env` or commit `.env` to GitHub.
2. **Protect your logs:** `skydive.log` records your voice transcripts and tool calls locally for debugging. It is `.gitignore`d — review or delete it before sharing anything.
3. **Free-tier privacy:** Google may use prompts and screenshots sent on the **free tier** to improve its products. **Close passwords, banking, and private chats** while sharing your screen.
4. **Start in `Guide` mode if you want to be extra cautious:** Click **`Act` → `Guide`** on the HUD pill so Skydive can only talk and draw highlights until you're comfortable.
5. **Sensitive actions ask first:** Actions containing risky keywords (`delete`, `shutdown`, `restart`, `purchase`, `send email`, `format`, `uninstall`, etc.) trigger a **Yes / No** confirmation popup before running.
6. **Always know your kill switch:** Press **`Ctrl+Shift+X`** (or move the mouse rapidly to a screen corner for PyAutoGUI's failsafe) to halt actions immediately.

---

## Troubleshooting

| Problem | Fix |
| :--- | :--- |
| `google-antigravity` fails to install | Make sure your venv uses **Python 3.10–3.13** (use `py -3.11 -m venv .venv`), not Python 3.14. |
| Skydive isn't hearing your voice | Run `.\.venv\Scripts\python.exe scripts\diag_audio.py` to check which mic has strong RMS levels, and select it in the HUD dropdown. On some Bluetooth headsets, the headset mic stays quiet until activated — using your laptop mic + Bluetooth headphones works well. |
| `1007 ... This model only supports Interactions API` | Don't use `gemini-live-duplex-1` on the WebSocket Live API. Leave `LIVE_MODEL=` blank (auto-select) or set `LIVE_MODEL=gemini-4-live` in `.env`. |
| Highlight lands slightly off on a web/canvas icon | Apps without Windows accessibility labels fall back to visual coordinates from a `1280×720` frame. Say *"clear that and circle [item] again"*, or maximize the window for sharper targeting. |
| Session closes after a few minutes | Normal WebSocket idle/timeout limit on Live API (especially free tier). Click **Start** on the HUD pill to reconnect. |
| Free-tier rate limit / quota errors | Increase `FRAME_INTERVAL_ACTIVE_S` (e.g. `3.0`) and `FRAME_INTERVAL_IDLE_S` (e.g. `8.0`) in `.env`, or click **Screen Off** when you only need voice. |
| Need to inspect what happened | Open `skydive.log` in the project folder to see mic levels, transcripts, tool calls, and errors. |

---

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
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── run.ps1
```

## Contributing

Issues and pull requests are welcome! When reporting a bug, please include your Python version, Windows scaling (e.g. 100% / 125% / 150%), and any relevant **non-sensitive** error lines from `skydive.log` (never paste your API key or personal transcripts).
