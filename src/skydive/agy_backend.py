from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class AgentTaskRecord:
    task_id: str
    prompt: str
    status: str = "running"  # "running" | "done" | "cancelled" | "error"
    summary: str = ""
    response_obj: Any = None
    asyncio_task: asyncio.Task | None = None
    events: list[str] = field(default_factory=list)


class AntigravityBackend:
    """Async Google Antigravity SDK backend exposed as non-blocking tools to Gemini Live."""

    def __init__(
        self,
        api_key: str,
        workspace_dir: str,
        model: str = "",
        allow_write: bool = True,
        on_update: Callable[[str], None] | None = None,
    ) -> None:
        self.api_key = api_key
        self.workspace_dir = workspace_dir
        self.model = model
        self.allow_write = allow_write
        self.on_update = on_update

        self._agent: Any = None
        self._agent_cm: Any = None
        self._tasks: dict[str, AgentTaskRecord] = {}
        self._lock = asyncio.Lock()
        self.available = False
        self.unavailable_reason = ""

    def _emit(self, msg: str) -> None:
        if self.on_update:
            self.on_update(msg)

    async def start(self) -> bool:
        try:
            from google.antigravity import Agent, LocalAgentConfig, types
        except Exception as exc:
            self.available = False
            self.unavailable_reason = (
                f"google-antigravity SDK not installed/loadable ({exc}). "
                "Install it in a Python 3.10-3.13 venv."
            )
            return False

        async with self._lock:
            if self._agent is not None:
                return True
            try:
                kwargs: dict[str, Any] = {
                    "api_key": self.api_key,
                    "workspaces": [self.workspace_dir],
                    "system_instructions": (
                        "You are the background Antigravity engineering & automation engine for "
                        "the Skydive live desktop agent. Execute tasks accurately, safely, and "
                        "concisely inside the user's workspace, then summarize what you changed or found."
                    ),
                }
                if self.model:
                    kwargs["model"] = self.model
                if self.allow_write:
                    kwargs["capabilities"] = types.CapabilitiesConfig(
                        run_command_config=types.RunCommandConfig(enable_sandbox=True),
                    )

                config = LocalAgentConfig(**kwargs)
                self._agent_cm = Agent(config)
                self._agent = await self._agent_cm.__aenter__()
                self.available = True
                self.unavailable_reason = ""
                return True
            except Exception as exc:
                self.available = False
                self.unavailable_reason = f"Failed to initialize Antigravity Agent: {exc}"
                return False

    async def stop(self) -> None:
        await self.cancel_all()
        async with self._lock:
            if self._agent_cm is not None:
                try:
                    await self._agent_cm.__aexit__(None, None, None)
                except Exception:
                    pass
                self._agent_cm = None
                self._agent = None

    async def run_task(self, prompt: str) -> dict:
        if not self.available:
            ok = await self.start()
            if not ok:
                return {"ok": False, "error": self.unavailable_reason}

        task_id = uuid.uuid4().hex[:8]
        rec = AgentTaskRecord(task_id=task_id, prompt=prompt)
        self._tasks[task_id] = rec
        self._emit(f"Antigravity task {task_id} started.")

        try:
            response = await self._agent.chat(prompt)
            rec.response_obj = response
            chunks: list[str] = []
            async for token in response:
                chunks.append(str(token))
            text = "".join(chunks).strip()
            rec.status = "done"
            rec.summary = text[:2000]
            self._emit(f"Antigravity task {task_id} done.")
            return {"ok": True, "task_id": task_id, "status": "done", "result": rec.summary}
        except asyncio.CancelledError:
            rec.status = "cancelled"
            rec.summary = "Cancelled."
            self._emit(f"Antigravity task {task_id} cancelled.")
            return {"ok": False, "task_id": task_id, "status": "cancelled", "error": "Task cancelled."}
        except Exception as exc:
            rec.status = "error"
            rec.summary = str(exc)
            self._emit(f"Antigravity task {task_id} error: {exc}")
            return {"ok": False, "task_id": task_id, "status": "error", "error": str(exc)}

    def get_status(self, task_id: str = "") -> dict:
        if task_id:
            rec = self._tasks.get(task_id)
            if not rec:
                return {"ok": False, "error": f"Unknown task_id '{task_id}'."}
            return {
                "ok": True,
                "task_id": rec.task_id,
                "status": rec.status,
                "summary": rec.summary,
                "prompt": rec.prompt[:160],
            }
        return {
            "ok": True,
            "tasks": [
                {"task_id": r.task_id, "status": r.status, "prompt": r.prompt[:80]}
                for r in list(self._tasks.values())[-10:]
            ],
        }

    async def cancel_task(self, task_id: str) -> dict:
        rec = self._tasks.get(task_id)
        if not rec:
            return {"ok": False, "error": f"Unknown task_id '{task_id}'."}
        if rec.response_obj is not None and hasattr(rec.response_obj, "cancel"):
            try:
                await rec.response_obj.cancel()
            except Exception:
                pass
        if rec.asyncio_task and not rec.asyncio_task.done():
            rec.asyncio_task.cancel()
        rec.status = "cancelled"
        return {"ok": True, "task_id": task_id, "status": "cancelled"}

    async def cancel_all(self) -> None:
        for tid in list(self._tasks.keys()):
            rec = self._tasks[tid]
            if rec.status == "running":
                await self.cancel_task(tid)
