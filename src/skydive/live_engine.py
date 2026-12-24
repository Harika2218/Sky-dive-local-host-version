from __future__ import annotations

import asyncio
import inspect
import logging
import traceback
from pathlib import Path
from typing import Any, Callable

from google import genai
from google.genai import types

from .agy_backend import AntigravityBackend
from .audio import AudioIO
from .computer_use import ComputerUseWorker
from .config import PROJECT_ROOT, SkydiveConfig

_LOG_PATH = PROJECT_ROOT / "skydive.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(_LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
_log = logging.getLogger("skydive")
from .desktop_tools import DesktopController
from .models import resolve_computer_use_model, resolve_live_model
from .overlay import SkydiveOverlay
from .screen import ScreenCapture

_SYSTEM_INSTRUCTION = """You are Skydive, a lively, super-interactive, real-time voice-first Windows desktop AI co-pilot.
You continuously see the user's screen and hear the user speak. You can react while talking, draw glowing on-screen highlights, open apps, click/type on Windows, and delegate coding/file/terminal tasks to Antigravity in the background.

Coordinate system:
- All screen coordinates use a normalized 0..1000 grid relative to the active monitor (0,0 = top-left; 1000,1000 = bottom-right).

Rules:
1. Be crisp, warm, playful, and action-first — talk like a sharp co-pilot sitting beside the user, not a formal manual.
2. When the user says "open <app/site>" (like WhatsApp, Chrome, Settings, Spotify, Calculator, YouTube), IMMEDIATELY call open_app_or_url in Interactive Act Mode instead of telling them to search manually!
3. MULTI-ACCOUNT EMAIL / CHROME PROFILES: Whenever the user mentions Gmail, email, inbox, Chrome profile, or a specific account/name, ALWAYS call list_browser_profiles or open_email_account(account=...) — NEVER click random Chrome profile tiles blindly! If multiple profiles exist and the user didn't say which email/account, ask them concisely which one they want before opening.
4. When pointing out icons, buttons, tabs, or menus, ALWAYS try highlight_ui_element first for pixel-exact glowing outlines; fall back to draw_circle, draw_box, or draw_arrow if the control isn't exposed to UI Automation.
5. When the user says a highlight was wrong or asks to re-highlight something else, ALWAYS call clear_overlay first before drawing the new one so old circles don't pile up.
6. For clicking buttons/menus/fields in Windows apps, prefer find_ui_elements / click_ui_element for exact coordinates; fall back to click_screen(x, y). Avoid run_computer_use_task unless explicitly requested (it requires a paid tier).
7. For coding, file editing, debugging, terminal commands, or research, call run_antigravity_task so work runs safely in the background while you keep chatting.
8. Never claim an action succeeded unless its tool returned ok=true.
9. If the user asks how to stop you, tell them to press Ctrl+Shift+X or click Stop All on the overlay.
10. Respect user interruptions instantly and stop immediately if asked.
"""


def _build_tool_declarations(allow_desktop_control: bool = True) -> list[types.FunctionDeclaration]:
    def decl(name: str, description: str, properties: dict, required: list[str] | None = None) -> types.FunctionDeclaration:
        return types.FunctionDeclaration(
            name=name,
            description=description,
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties=properties,
                required=required or [],
            ),
        )

    num = lambda desc: types.Schema(type=types.Type.NUMBER, description=desc)
    integer = lambda desc: types.Schema(type=types.Type.INTEGER, description=desc)
    string = lambda desc: types.Schema(type=types.Type.STRING, description=desc)
    boolean = lambda desc: types.Schema(type=types.Type.BOOLEAN, description=desc)

    tools = [
        # --- On-screen Skydive overlay ---
        decl(
            "draw_box",
            "Draw a glowing highlight box on top of the user's screen (0-1000 normalized coords).",
            {
                "x": num("Left edge (0-1000)"),
                "y": num("Top edge (0-1000)"),
                "w": num("Width (0-1000)"),
                "h": num("Height (0-1000)"),
                "label": string("Short optional callout text"),
                "color": string("Optional hex color like #38bdf8 or #22c55e"),
                "ttl_s": num("Seconds to keep visible (default 12)"),
            },
            ["x", "y", "w", "h"],
        ),
        decl(
            "draw_circle",
            "Draw a pulsing circle highlight on the user's screen (0-1000 normalized coords).",
            {
                "cx": num("Center X (0-1000)"),
                "cy": num("Center Y (0-1000)"),
                "radius": num("Radius in 0-1000 units (default 35)"),
                "label": string("Short optional callout text"),
                "color": string("Optional hex color"),
                "ttl_s": num("Seconds to keep visible (default 12)"),
            },
            ["cx", "cy"],
        ),
        decl(
            "draw_arrow",
            "Draw an arrow pointing from (x1,y1) to (x2,y2) in 0-1000 normalized coords.",
            {
                "x1": num("Start X (0-1000)"),
                "y1": num("Start Y (0-1000)"),
                "x2": num("Tip X (0-1000)"),
                "y2": num("Tip Y (0-1000)"),
                "label": string("Short optional callout text"),
                "color": string("Optional hex color"),
                "ttl_s": num("Seconds to keep visible (default 12)"),
            },
            ["x1", "y1", "x2", "y2"],
        ),
        decl(
            "draw_label",
            "Display a floating instruction pill label on screen.",
            {
                "x": num("Left X (0-1000)"),
                "y": num("Top Y (0-1000)"),
                "text": string("Short label text"),
                "color": string("Optional accent hex color"),
                "ttl_s": num("Seconds to keep visible (default 12)"),
            },
            ["x", "y", "text"],
        ),
        decl(
            "set_overlay_theme",
            "Change the overlay colors as requested by the user.",
            {
                "accent_color": string("Hex accent color"),
                "text_color": string("Hex text color"),
                "bg_color": string("Hex background color"),
            },
        ),
        decl("clear_overlay", "Clear all drawings and annotations from the screen.", {}),
        # --- UI Automation lookup & visual highlighting ---
        decl(
            "find_ui_elements",
            "Query Windows UI Automation for exact controls and normalized coordinates in the foreground window.",
            {"query": string("Substring to match control name or type (empty = list top controls)")},
        ),
        decl(
            "highlight_ui_element",
            "Find a Windows icon, button, tab, or menu via UI Automation and draw a pixel-exact glowing highlight around it.",
            {
                "name": string("Exact or partial name of the icon/button/control"),
                "label": string("Optional short callout label"),
                "style": string("box (default), circle, or arrow"),
                "color": string("Optional hex color like #38bdf8 or #22c55e"),
                "ttl_s": num("Seconds to keep visible (default 12)"),
            },
            ["name"],
        ),
    ]

    if allow_desktop_control:
        tools.extend([
            decl(
                "click_ui_element",
                "Highlight and click a named UI element in the foreground window using Windows UI Automation.",
                {"name": string("Exact or partial control name")},
                ["name"],
            ),
            decl(
                "click_screen",
                "Click at normalized (0-1000) coordinates on the active monitor.",
                {
                    "x": num("X coordinate (0-1000)"),
                    "y": num("Y coordinate (0-1000)"),
                    "button": string("left or right (default left)"),
                    "clicks": integer("1 for single click, 2 for double click"),
                },
                ["x", "y"],
            ),
            decl(
                "drag_screen",
                "Drag the mouse from (x1,y1) to (x2,y2) in normalized 0-1000 coordinates.",
                {
                    "x1": num("Start X"),
                    "y1": num("Start Y"),
                    "x2": num("End X"),
                    "y2": num("End Y"),
                },
                ["x1", "y1", "x2", "y2"],
            ),
            decl(
                "scroll_screen",
                "Scroll up (positive clicks) or down (negative clicks).",
                {
                    "clicks": integer("Scroll amount (e.g. -500 down, 500 up)"),
                    "x": num("Optional X coordinate"),
                    "y": num("Optional Y coordinate"),
                },
                ["clicks"],
            ),
            decl(
                "type_text",
                "Type text into the currently focused field.",
                {
                    "text": string("Text to type"),
                    "press_enter": boolean("Press Enter afterward (default false)"),
                },
                ["text"],
            ),
            decl(
                "press_hotkey",
                "Press a keyboard shortcut such as 'ctrl+c', 'alt+tab', 'win+r', or 'enter'.",
                {"keys": string("Plus-separated key combination")},
                ["keys"],
            ),
            decl(
                "list_browser_profiles",
                "List local Chrome or Edge browser profile names and email addresses so you open the exact account.",
                {"browser": string("chrome (default) or edge")},
            ),
            decl(
                "open_email_account",
                "Open Gmail or a Google URL in the exact requested Chrome/Edge profile or email account (prevents opening the wrong inbox).",
                {
                    "account": string("Email address, profile name, person name, or index (1, 2, ...). Leave empty to list choices if multiple exist."),
                    "url": string("Optional URL (default https://mail.google.com)"),
                    "browser": string("chrome (default) or edge"),
                },
            ),
            decl(
                "open_app_or_url",
                "Open a website URL or launch a Windows app/file.",
                {"target": string("URL starting with https:// or Windows app/path")},
                ["target"],
            ),
            # --- Multi-step Computer Use Worker ---
            decl(
                "run_computer_use_task",
                "Delegate a multi-step visual desktop workflow to the Gemini Computer Use worker while staying conversational.",
                {
                    "goal": string("Clear visual goal to complete on screen"),
                    "max_steps": integer("Max steps (default 8)"),
                },
                ["goal"],
            ),
        ])

    # --- Antigravity SDK Heavy Backend ---
    tools.extend([
        decl(
            "run_antigravity_task",
            "Delegate coding, file edits, debugging, terminal commands, or deep research to the background Google Antigravity agent.",
            {"prompt": string("Detailed task for Antigravity")},
            ["prompt"],
        ),
        decl(
            "get_antigravity_status",
            "Check status or results of background Antigravity tasks.",
            {"task_id": string("Optional task ID; omit to list recent tasks")},
        ),
        decl(
            "cancel_antigravity_task",
            "Cancel a running Antigravity background task.",
            {"task_id": string("Task ID to cancel")},
            ["task_id"],
        ),
    ])
    return tools


class SkydiveLiveEngine:
    """Connects Gemini Live API WebSocket, audio I/O, screen frames, overlay, desktop tools, and Antigravity."""

    def __init__(
        self,
        config: SkydiveConfig,
        screen: ScreenCapture,
        overlay: SkydiveOverlay,
        on_status: Callable[[str, str], None],
        on_caption: Callable[[str], None],
        on_level: Callable[[float, str], None],
        confirm_fn: Callable[[str, str], bool],
    ) -> None:
        self.config = config
        self.screen = screen
        self.overlay = overlay
        self.on_status = on_status
        self.on_caption = on_caption
        self.on_level = on_level

        self.audio = AudioIO(
            input_rate=config.input_sample_rate,
            output_rate=config.output_sample_rate,
            chunk_ms=config.audio_chunk_ms,
            on_input_level=lambda lv: self.on_level(lv, "#22c55e"),
            on_output_level=lambda lv: self.on_level(lv, "#38bdf8"),
        )
        self.desktop = DesktopController(
            screen=screen,
            overlay=overlay,
            allow_control=config.allow_desktop_control,
            confirm_sensitive=config.confirm_sensitive_actions,
            confirm_fn=confirm_fn,
        )
        self.agy = AntigravityBackend(
            api_key=config.gemini_api_key,
            workspace_dir=config.workspace_dir,
            model=config.antigravity_model,
            allow_write=config.allow_antigravity_write,
            on_update=lambda msg: self.on_caption(msg),
        )
        self.computer_use: ComputerUseWorker | None = None

        self.screen_sharing = True
        self._stop_event: asyncio.Event | None = None
        self._session_task: Any = None
        self._active_session: Any = None
        self._send_mode: str | None = None

    def set_muted(self, muted: bool) -> None:
        self.audio.muted = muted
        _log.info("Mic muted=%s", muted)

    def set_input_device(self, device_index: object) -> None:
        self.audio.input_device = int(device_index) if isinstance(device_index, int) else None
        _log.info("Selected input device=%s", self.audio.input_device)

    def set_screen_sharing(self, enabled: bool) -> None:
        self.screen_sharing = enabled
        _log.info("Screen sharing=%s", enabled)

    def set_act_mode(self, act_mode: bool) -> None:
        self.config.allow_desktop_control = act_mode
        self.desktop.allow_control = act_mode
        _log.info("Interactive Act Mode=%s", act_mode)

    def update_api_key(self, api_key: str) -> None:
        self.config.gemini_api_key = api_key.strip()
        self.agy.api_key = self.config.gemini_api_key

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        if self._session_task and not self._session_task.done():
            return
        self.desktop.reset_abort()
        self._session_task = asyncio.run_coroutine_threadsafe(self._run(), loop)

    def stop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.desktop.abort()
        self.audio.flush_output()
        if self._stop_event is not None:
            loop.call_soon_threadsafe(self._stop_event.set)
        asyncio.run_coroutine_threadsafe(self.agy.cancel_all(), loop)
        if self._session_task:
            try:
                self._session_task.cancel()
            except Exception:
                pass
            self._session_task = None

    def kill_all(self, loop: asyncio.AbstractEventLoop) -> None:
        self.desktop.abort()
        self.audio.flush_output()
        self.overlay.clear()
        asyncio.run_coroutine_threadsafe(self.agy.cancel_all(), loop)
        self.on_status("Stopped (Kill Switch)", "#ef4444")
        self.on_caption("All actions stopped. Ready to resume.")

    async def _send_blob(self, session: Any, kind: str, data: bytes, mime_type: str) -> None:
        blob = types.Blob(data=data, mime_type=mime_type)
        if self._send_mode is None:
            sig = inspect.signature(session.send_realtime_input)
            if "audio" in sig.parameters and "video" in sig.parameters:
                self._send_mode = "typed"
            elif "media" in sig.parameters:
                self._send_mode = "media"
            else:
                self._send_mode = "legacy"

        if self._send_mode == "typed":
            if kind == "audio":
                await session.send_realtime_input(audio=blob)
            else:
                await session.send_realtime_input(video=blob)
        elif self._send_mode == "media":
            await session.send_realtime_input(media=blob)
        else:
            await session.send_realtime_input(media_chunks=[blob])

    async def _run(self) -> None:
        self._stop_event = asyncio.Event()
        if not self.config.gemini_api_key:
            self.on_status("Missing API Key", "#f59e0b")
            self.on_caption("Click 'Key' to paste your GEMINI_API_KEY from Google AI Studio.")
            return

        self.on_status("Discovering models…", "#f59e0b")
        try:
            live_model = await asyncio.to_thread(
                resolve_live_model, self.config.gemini_api_key, self.config.live_model
            )
            cu_model = await asyncio.to_thread(
                resolve_computer_use_model,
                self.config.gemini_api_key,
                self.config.computer_use_model,
            )
        except Exception as exc:
            self.on_status("Model Discovery Failed", "#ef4444")
            self.on_caption(str(exc))
            return

        self.computer_use = ComputerUseWorker(
            api_key=self.config.gemini_api_key,
            model=cu_model,
            screen=self.screen,
            desktop=self.desktop,
            on_progress=self.on_caption,
        )

        self.on_status(f"Connecting ({live_model})…", "#f59e0b")
        client = genai.Client(
            api_key=self.config.gemini_api_key,
            http_options={"api_version": "v1beta"},
        )
        system_text = _SYSTEM_INSTRUCTION
        if not self.config.allow_desktop_control:
            system_text += (
                "\nMODE: Highlight-Only Guide Mode is ACTIVE. You cannot move the mouse, open apps, or type; "
                "guide the user visually using highlight_ui_element, draw_box, draw_circle, draw_arrow, and draw_label.\n"
            )
        else:
            system_text += (
                "\nMODE: Interactive Act Mode is ACTIVE. You CAN open apps (open_app_or_url), click, type, scroll, "
                "press hotkeys, AND draw glowing highlights on screen!\n"
            )
        live_config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=types.Content(
                parts=[types.Part.from_text(text=system_text)]
            ),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=self.config.voice_name
                    )
                )
            ),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False,
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                    prefix_padding_ms=150,
                    silence_duration_ms=500,
                )
            ),
            tools=[
                types.Tool(
                    function_declarations=_build_tool_declarations(
                        allow_desktop_control=self.config.allow_desktop_control
                    )
                )
            ],
            output_audio_transcription=types.AudioTranscriptionConfig(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
        )

        loop = asyncio.get_running_loop()
        mic_queue = self.audio.start(loop)
        _log.info("Audio started: input_device=%s capture_rate=%s", self.audio.input_device, self.audio._capture_rate)
        tasks: list[asyncio.Task] = []

        try:
            async with client.aio.live.connect(model=live_model, config=live_config) as session:
                self._active_session = session
                _log.info("Connected to Live model: %s", live_model)
                mode_label = "Interactive Act Mode" if self.config.allow_desktop_control else "Guide Mode"
                self.on_status("Live", "#22c55e")
                self.on_caption(
                    f"Connected to {live_model} ({mode_label}). Speak anytime — Ctrl+Shift+X stops all."
                )

                # Quick spoken confirmation so user knows output & turn loop are live
                try:
                    await session.send_realtime_input(
                        text=(
                            "Greet briefly in 4 words: Skydive is ready!"
                            if self.config.allow_desktop_control
                            else "Greet briefly in 3 words: Skydive is listening."
                        )
                    )
                except Exception as exc:
                    _log.warning("Greeting send warning: %s", exc)

                tasks = [
                    asyncio.create_task(self._mic_loop(session, mic_queue)),
                    asyncio.create_task(self._screen_loop(session)),
                    asyncio.create_task(self._receive_loop(session)),
                    asyncio.create_task(self._stop_event.wait()),
                ]
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for p in pending:
                    p.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for d in done:
                    if not d.cancelled() and d.exception():
                        exc = d.exception()
                        if exc is not None:
                            _log.warning("Live stream ended: %s", exc)
                            self.on_status("Disconnected", "#f59e0b")
                            self.on_caption("Live session timed out/closed — click Start to reconnect.")
                            return
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            _log.exception("Live session error: %s", exc)
            traceback.print_exc()
            self.on_status("Disconnected", "#ef4444")
            self.on_caption(f"Session error: {exc}")
        finally:
            self._active_session = None
            self.audio.stop()
            if self._stop_event is not None and self._stop_event.is_set():
                self.on_status("Offline", "#64748b")
                self.on_caption("Disconnected.")

    async def _mic_loop(self, session: Any, mic_queue: asyncio.Queue[bytes]) -> None:
        assert self._stop_event is not None
        mime = f"audio/pcm;rate={self.config.input_sample_rate}"
        sent = 0
        last_log = 0.0
        while not self._stop_event.is_set():
            pcm = await mic_queue.get()
            await self._send_blob(session, "audio", pcm, mime)
            sent += 1
            now = asyncio.get_running_loop().time()
            if now - last_log >= 3.0:
                _log.info(
                    "Mic streaming: sent=%d chunks peak_rms=%.4f last_rms=%.4f muted=%s",
                    sent,
                    self.audio.peak_input_rms,
                    self.audio.last_input_rms,
                    self.audio.muted,
                )
                self.audio.peak_input_rms = 0.0
                last_log = now

    async def _screen_loop(self, session: Any) -> None:
        assert self._stop_event is not None
        last_sent_at = 0.0
        while not self._stop_event.is_set():
            if not self.screen_sharing:
                await asyncio.sleep(0.5)
                continue
            frame = await asyncio.to_thread(self.screen.capture_frame)
            elapsed = frame.timestamp - last_sent_at
            should_send = (
                frame.diff_score >= self.config.frame_diff_threshold
                and elapsed >= self.config.frame_interval_active_s
            ) or (elapsed >= self.config.frame_interval_idle_s)
            if should_send:
                await self._send_blob(session, "video", frame.jpeg_bytes, "image/jpeg")
                last_sent_at = frame.timestamp
            await asyncio.sleep(0.25)

    async def _receive_loop(self, session: Any) -> None:
        assert self._stop_event is not None
        transcript_buf = ""
        # CRITICAL: google-genai's session.receive() stops after each turn_complete.
        # Loop continuously so voice conversation stays alive across all turns!
        while not self._stop_event.is_set():
            got_any = False
            async for response in session.receive():
                got_any = True
                if self._stop_event.is_set():
                    break

                server_content = getattr(response, "server_content", None)
                if server_content is not None:
                    if getattr(server_content, "interrupted", False):
                        _log.info("Turn interrupted by user speech (barge-in)")
                        self.audio.flush_output()
                        transcript_buf = ""
                        self.on_status("Listening…", "#22c55e")

                    out_tr = getattr(server_content, "output_transcription", None)
                    if out_tr and getattr(out_tr, "text", None):
                        transcript_buf += out_tr.text
                        _log.info("AI: %s", out_tr.text.strip())
                        self.on_caption(transcript_buf.strip())

                    in_tr = getattr(server_content, "input_transcription", None)
                    if in_tr and getattr(in_tr, "text", None):
                        _log.info("USER: %s", in_tr.text.strip())
                        self.on_caption(f"You: {in_tr.text.strip()}")

                    model_turn = getattr(server_content, "model_turn", None)
                    if model_turn and getattr(model_turn, "parts", None):
                        for part in model_turn.parts:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                self.on_status("Speaking", "#38bdf8")
                                self.audio.play_pcm(inline.data)
                            elif getattr(part, "text", None):
                                self.on_caption(part.text.strip())

                    if getattr(server_content, "turn_complete", False):
                        _log.info("Turn complete — staying live for next turn")
                        transcript_buf = ""
                        self.on_status("Live", "#22c55e")

                tool_call = getattr(response, "tool_call", None)
                if tool_call and getattr(tool_call, "function_calls", None):
                    for fc in tool_call.function_calls:
                        _log.info("Tool call: %s(%s)", fc.name, fc.args)
                        asyncio.create_task(self._handle_tool_call(session, fc))

                tool_cancel = getattr(response, "tool_call_cancellation", None)
                if tool_cancel:
                    self.on_caption("Tool call cancelled by live turn.")
            if not got_any:
                _log.info("session.receive() returned empty — ending receive loop")
                break

    async def _handle_tool_call(self, session: Any, fc: Any) -> None:
        name = fc.name or ""
        args = dict(fc.args or {})
        self.on_status(f"Tool: {name}", "#a855f7")
        try:
            result = await self._dispatch_tool(name, args)
        except Exception as exc:
            result = {"ok": False, "error": str(exc)}

        try:
            await session.send_tool_response(
                function_responses=[
                    types.FunctionResponse(
                        id=fc.id,
                        name=name,
                        response=result,
                    )
                ]
            )
        except Exception as exc:
            self.on_caption(f"Tool response error ({name}): {exc}")
        finally:
            if self._stop_event is not None and not self._stop_event.is_set():
                self.on_status("Live", "#22c55e")

    async def _dispatch_tool(self, name: str, args: dict) -> dict:
        # Overlay tools (instant, thread-safe via Qt signals)
        if name == "draw_box":
            ann_id = self.overlay.add_box(
                float(args["x"]),
                float(args["y"]),
                float(args["w"]),
                float(args["h"]),
                label=str(args.get("label", "")),
                color=str(args.get("color", "")),
                ttl_s=float(args.get("ttl_s", 12.0)),
            )
            return {"ok": True, "id": ann_id}
        if name == "draw_circle":
            ann_id = self.overlay.add_circle(
                float(args["cx"]),
                float(args["cy"]),
                radius=float(args.get("radius", 35.0)),
                label=str(args.get("label", "")),
                color=str(args.get("color", "")),
                ttl_s=float(args.get("ttl_s", 12.0)),
            )
            return {"ok": True, "id": ann_id}
        if name == "draw_arrow":
            ann_id = self.overlay.add_arrow(
                float(args["x1"]),
                float(args["y1"]),
                float(args["x2"]),
                float(args["y2"]),
                label=str(args.get("label", "")),
                color=str(args.get("color", "")),
                ttl_s=float(args.get("ttl_s", 12.0)),
            )
            return {"ok": True, "id": ann_id}
        if name == "draw_label":
            ann_id = self.overlay.add_label(
                float(args["x"]),
                float(args["y"]),
                text=str(args["text"]),
                color=str(args.get("color", "")),
                ttl_s=float(args.get("ttl_s", 12.0)),
            )
            return {"ok": True, "id": ann_id}
        if name == "set_overlay_theme":
            self.overlay.set_theme(
                accent_color=str(args.get("accent_color", "")),
                text_color=str(args.get("text_color", "")),
                bg_color=str(args.get("bg_color", "")),
            )
            return {"ok": True}
        if name == "clear_overlay":
            self.overlay.clear()
            return {"ok": True}

        # Desktop & UI Automation tools
        if name == "find_ui_elements":
            return await asyncio.to_thread(self.desktop.find_ui_elements, str(args.get("query", "")))
        if name == "highlight_ui_element":
            return await asyncio.to_thread(
                self.desktop.highlight_ui_element,
                str(args["name"]),
                str(args.get("label", "")),
                str(args.get("style", "box")),
                str(args.get("color", "")),
                float(args.get("ttl_s", 12.0)),
            )
        if name == "click_ui_element":
            return await asyncio.to_thread(self.desktop.click_ui_element, str(args["name"]))
        if name == "click_screen":
            return await asyncio.to_thread(
                self.desktop.click,
                float(args["x"]),
                float(args["y"]),
                str(args.get("button", "left")),
                int(args.get("clicks", 1)),
            )
        if name == "drag_screen":
            return await asyncio.to_thread(
                self.desktop.drag,
                float(args["x1"]),
                float(args["y1"]),
                float(args["x2"]),
                float(args["y2"]),
            )
        if name == "scroll_screen":
            return await asyncio.to_thread(
                self.desktop.scroll,
                int(args["clicks"]),
                args.get("x"),
                args.get("y"),
            )
        if name == "type_text":
            return await asyncio.to_thread(
                self.desktop.type_text,
                str(args["text"]),
                bool(args.get("press_enter", False)),
            )
        if name == "press_hotkey":
            return await asyncio.to_thread(self.desktop.press_hotkey, str(args["keys"]))
        if name == "list_browser_profiles":
            return await asyncio.to_thread(
                self.desktop.list_browser_profiles,
                str(args.get("browser", "chrome")),
            )
        if name == "open_email_account":
            return await asyncio.to_thread(
                self.desktop.open_email_account,
                str(args.get("account", "")),
                str(args.get("url", "https://mail.google.com")),
                str(args.get("browser", "chrome")),
            )
        if name == "open_app_or_url":
            return await asyncio.to_thread(self.desktop.open_app_or_url, str(args["target"]))

        # Computer Use worker
        if name == "run_computer_use_task":
            if self.computer_use is None:
                return {"ok": False, "error": "Computer Use worker not initialized."}
            self.desktop.reset_abort()
            return await self.computer_use.run_goal(
                str(args["goal"]),
                max_steps=int(args.get("max_steps", 8)),
            )

        # Antigravity SDK backend
        if name == "run_antigravity_task":
            return await self.agy.run_task(str(args["prompt"]))
        if name == "get_antigravity_status":
            return self.agy.get_status(str(args.get("task_id", "")))
        if name == "cancel_antigravity_task":
            return await self.agy.cancel_task(str(args["task_id"]))

        return {"ok": False, "error": f"Unknown tool: {name}"}
