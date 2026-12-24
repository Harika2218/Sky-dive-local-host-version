from __future__ import annotations

import asyncio
from typing import Callable

from google import genai
from google.genai import types

from .desktop_tools import DesktopController
from .screen import ScreenCapture


class ComputerUseWorker:
    """Runs multi-step visual desktop tasks via Gemini Computer Use without blocking Live voice."""

    def __init__(
        self,
        api_key: str,
        model: str,
        screen: ScreenCapture,
        desktop: DesktopController,
        on_progress: Callable[[str], None] | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.screen = screen
        self.desktop = desktop
        self.on_progress = on_progress

    def _emit(self, msg: str) -> None:
        if self.on_progress:
            self.on_progress(msg)

    async def run_goal(self, goal: str, max_steps: int = 8) -> dict:
        if not self.model:
            return {
                "ok": False,
                "error": "No Computer Use model configured. Set COMPUTER_USE_MODEL in .env.",
            }
        return await asyncio.to_thread(self._run_sync, goal, max_steps)

    def _run_sync(self, goal: str, max_steps: int) -> dict:
        client = genai.Client(api_key=self.api_key)
        env = types.Environment.ENVIRONMENT_DESKTOP
        config = types.GenerateContentConfig(
            tools=[
                types.Tool(
                    computer_use=types.ComputerUse(
                        environment=env,
                        enable_prompt_injection_detection=True,
                    ),
                )
            ]
        )

        contents: list = []
        history_notes: list[str] = []

        for step in range(1, max_steps + 1):
            if self.desktop.abort_event.is_set():
                return {"ok": False, "error": "Aborted by kill switch.", "steps": history_notes}

            frame = self.screen.capture_frame()
            if step == 1:
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(text=goal),
                            types.Part.from_bytes(data=frame.jpeg_bytes, mime_type="image/jpeg"),
                        ],
                    )
                )
            else:
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(text=f"Step {step} screen state after previous action."),
                            types.Part.from_bytes(data=frame.jpeg_bytes, mime_type="image/jpeg"),
                        ],
                    )
                )

            try:
                resp = client.models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                return {"ok": False, "error": f"Computer Use API error: {exc}", "steps": history_notes}

            fcs = list(resp.function_calls or [])
            if not fcs:
                summary = (getattr(resp, "text", None) or "Done.").strip()
                self._emit(f"Computer Use finished: {summary[:100]}")
                return {"ok": True, "summary": summary, "steps": history_notes}

            for fc in fcs:
                args = dict(fc.args or {})
                name = fc.name or ""
                intent = str(args.get("intent", name))
                self._emit(f"Step {step}: {intent[:80]}")
                res = self._execute_cu_action(name, args)
                history_notes.append(f"{step}. {name} ({intent}) -> {'ok' if res.get('ok') else res.get('error')}")
                if not res.get("ok"):
                    return {"ok": False, "error": res.get("error"), "steps": history_notes}

            if resp.candidates and resp.candidates[0].content:
                contents.append(resp.candidates[0].content)

        return {"ok": True, "summary": "Reached max steps.", "steps": history_notes}

    def _execute_cu_action(self, name: str, args: dict) -> dict:
        lname = name.lower()
        x = args.get("x")
        y = args.get("y")
        if "click" in lname and x is not None and y is not None:
            btn = "right" if "right" in lname else "left"
            clicks = 2 if "double" in lname else 1
            return self.desktop.click(float(x), float(y), button=btn, clicks=clicks)
        if "type" in lname and "text" in args:
            return self.desktop.type_text(str(args["text"]), press_enter=bool(args.get("press_enter", False)))
        if "scroll" in lname:
            direction = str(args.get("direction", "down")).lower()
            mag = int(args.get("magnitude", 400))
            signed = -mag if direction in {"down", "left"} else mag
            return self.desktop.scroll(signed, x=x, y=y)
        if "key" in lname or "hotkey" in lname:
            keys = args.get("keys") or args.get("key") or ""
            if isinstance(keys, list):
                keys = "+".join(str(k) for k in keys)
            return self.desktop.press_hotkey(str(keys))
        if "move" in lname and x is not None and y is not None:
            return self.desktop.move_mouse(float(x), float(y))
        return {"ok": False, "error": f"Unsupported Computer Use action: {name}"}
