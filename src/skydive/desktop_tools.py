from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import webbrowser
from pathlib import Path
from typing import Callable
from urllib.parse import quote_plus

import pyautogui

from .overlay import SkydiveOverlay
from .screen import ScreenCapture

try:
    import uiautomation as auto  # type: ignore
except Exception:  # pragma: no cover
    auto = None

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.04


_SENSITIVE_HOTKEYS = {"delete", "del", "alt+f4", "win+l", "ctrl+alt+del"}
_SENSITIVE_WORDS = (
    "delete",
    "remove",
    "purchase",
    "buy now",
    "checkout",
    "pay ",
    "send email",
    "format ",
    "uninstall",
    "shutdown",
    "restart",
    "logoff",
    "rm -rf",
    "del /f",
)


class DesktopController:
    """Safe, DPI-aware Windows desktop input + UI Automation controller."""

    def __init__(
        self,
        screen: ScreenCapture,
        overlay: SkydiveOverlay | None = None,
        allow_control: bool = True,
        confirm_sensitive: bool = True,
        confirm_fn: Callable[[str, str], bool] | None = None,
    ) -> None:
        self.screen = screen
        self.overlay = overlay
        self.allow_control = allow_control
        self.confirm_sensitive = confirm_sensitive
        self.confirm_fn = confirm_fn
        self.abort_event = threading.Event()

    def reset_abort(self) -> None:
        self.abort_event.clear()

    def abort(self) -> None:
        self.abort_event.set()

    def _guard(self, action_desc: str, sensitive: bool = False) -> str | None:
        if not self.allow_control:
            return "Desktop control is disabled by configuration."
        if self.abort_event.is_set():
            return "Action aborted by kill switch."
        if sensitive and self.confirm_sensitive and self.confirm_fn:
            if not self.confirm_fn("Confirm Action", f"Allow Skydive to perform:\n\n{action_desc}?"):
                return "User declined this action."
        return None

    def click(
        self, x: float, y: float, button: str = "left", clicks: int = 1
    ) -> dict:
        err = self._guard(f"{button} click ({clicks}x) at ({x:.0f}, {y:.0f})")
        if err:
            return {"ok": False, "error": err}
        mon = self.screen.get_monitor()
        px, py = mon.norm_to_screen(x, y)
        if self.overlay:
            self.overlay.pulse_click(x, y)
        pyautogui.click(x=px, y=py, button=button, clicks=clicks, interval=0.06)
        return {"ok": True, "pixel": [px, py], "norm": [x, y], "button": button, "clicks": clicks}

    def move_mouse(self, x: float, y: float, duration: float = 0.15) -> dict:
        err = self._guard(f"move mouse to ({x:.0f}, {y:.0f})")
        if err:
            return {"ok": False, "error": err}
        mon = self.screen.get_monitor()
        px, py = mon.norm_to_screen(x, y)
        pyautogui.moveTo(x=px, y=py, duration=max(0.0, min(1.0, duration)))
        return {"ok": True, "pixel": [px, py]}

    def drag(self, x1: float, y1: float, x2: float, y2: float, duration: float = 0.3) -> dict:
        err = self._guard(f"drag from ({x1:.0f}, {y1:.0f}) to ({x2:.0f}, {y2:.0f})")
        if err:
            return {"ok": False, "error": err}
        mon = self.screen.get_monitor()
        sx, sy = mon.norm_to_screen(x1, y1)
        ex, ey = mon.norm_to_screen(x2, y2)
        pyautogui.moveTo(sx, sy)
        pyautogui.dragTo(ex, ey, duration=max(0.05, min(2.0, duration)), button="left")
        return {"ok": True, "from": [sx, sy], "to": [ex, ey]}

    def scroll(self, clicks: int, x: float | None = None, y: float | None = None) -> dict:
        err = self._guard(f"scroll {clicks}")
        if err:
            return {"ok": False, "error": err}
        if x is not None and y is not None:
            mon = self.screen.get_monitor()
            px, py = mon.norm_to_screen(x, y)
            pyautogui.moveTo(px, py)
        pyautogui.scroll(int(clicks))
        return {"ok": True, "clicks": int(clicks)}

    def type_text(self, text: str, press_enter: bool = False) -> dict:
        sensitive = any(w in text.lower() for w in _SENSITIVE_WORDS)
        err = self._guard(f"type text: {text[:120]}", sensitive=sensitive)
        if err:
            return {"ok": False, "error": err}
        pyautogui.write(text, interval=0.01)
        if press_enter:
            pyautogui.press("enter")
        return {"ok": True, "chars": len(text), "pressed_enter": press_enter}

    def press_hotkey(self, keys: str) -> dict:
        parts = [p.strip().lower() for p in keys.replace("-", "+").split("+") if p.strip()]
        normalized = "+".join(parts)
        sensitive = normalized in _SENSITIVE_HOTKEYS or any(p in {"delete", "del"} for p in parts)
        err = self._guard(f"press hotkey: {normalized}", sensitive=sensitive)
        if err:
            return {"ok": False, "error": err}
        pyautogui.hotkey(*parts)
        return {"ok": True, "keys": normalized}

    def _find_browser_exe(self, browser: str = "chrome") -> str | None:
        b = browser.strip().lower()
        if b == "edge":
            candidates = [
                shutil.which("msedge.exe"),
                shutil.which("msedge"),
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ]
        else:
            candidates = [
                shutil.which("chrome.exe"),
                shutil.which("chrome"),
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                str(Path.home() / "AppData/Local/Google/Chrome/Application/chrome.exe"),
            ]
        for c in candidates:
            if c and Path(c).exists():
                return c
        return None

    def list_browser_profiles(self, browser: str = "chrome") -> dict:
        """List local Chrome or Edge profile names and signed-in email addresses (no tokens/passwords)."""
        b = browser.strip().lower()
        if b == "edge":
            state_path = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Edge/User Data/Local State"
        else:
            state_path = Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/User Data/Local State"
        if not state_path.exists():
            return {"ok": True, "browser": b, "profiles": [], "note": "Local State not found."}
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            cache = data.get("profile", {}).get("info_cache", {}) or {}
            profiles: list[dict] = []
            for directory, info in cache.items():
                if not isinstance(info, dict):
                    continue
                profiles.append(
                    {
                        "directory": str(directory),
                        "name": str(info.get("name") or "").strip(),
                        "gaia_name": str(info.get("gaia_name") or "").strip(),
                        "email": str(info.get("user_name") or "").strip(),
                    }
                )
            profiles.sort(key=lambda p: (0 if p["directory"] == "Default" else 1, p["directory"]))
            return {"ok": True, "browser": b, "profiles": profiles}
        except Exception as exc:
            return {"ok": False, "browser": b, "error": str(exc), "profiles": []}

    def open_email_account(
        self,
        account: str = "",
        url: str = "https://mail.google.com",
        browser: str = "chrome",
    ) -> dict:
        """Open Gmail (or any Google URL) in the exact requested Chrome/Edge profile or authuser account."""
        err = self._guard(f"open email account '{account or 'unspecified'}' -> {url}")
        if err:
            return {"ok": False, "error": err}

        target_url = (url or "https://mail.google.com").strip()
        if not target_url.startswith(("http://", "https://")):
            target_url = "https://mail.google.com"

        info = self.list_browser_profiles(browser=browser)
        profiles = info.get("profiles") or []
        q = account.strip().lower()

        # No account specified & multiple profiles exist -> ask instead of guessing!
        if not q and len(profiles) > 1:
            return {
                "ok": False,
                "needs_choice": True,
                "error": "Multiple browser profiles exist. Ask the user which account/email to open.",
                "profiles": profiles,
            }

        chosen_profile: dict | None = None
        if q and profiles:
            matches: list[dict] = []
            for p in profiles:
                hay = f"{p['directory']} {p['name']} {p['gaia_name']} {p['email']}".lower()
                if q in hay:
                    matches.append(p)
            # Also handle ordinal hints like "first", "second", "profile 1", "1", "2"
            if not matches:
                ordinals = {"first": 0, "1st": 0, "1": 0, "second": 1, "2nd": 1, "2": 1, "third": 2, "3rd": 2, "3": 2, "fourth": 3, "4th": 3, "4": 3}
                if q in ordinals and ordinals[q] < len(profiles):
                    matches = [profiles[ordinals[q]]]

            if len(matches) == 1:
                chosen_profile = matches[0]
            elif len(matches) > 1:
                # Prefer exact email match if present
                exact = [m for m in matches if m["email"].lower() == q]
                if len(exact) == 1:
                    chosen_profile = exact[0]
                else:
                    return {
                        "ok": False,
                        "needs_choice": True,
                        "error": f"'{account}' matched multiple profiles. Ask the user to clarify.",
                        "profiles": matches,
                    }
        elif len(profiles) == 1:
            chosen_profile = profiles[0]

        # Build Google URL with authuser/account index when email/index is given (helps multi-login in 1 profile too!)
        launch_url = target_url
        if "mail.google.com" in target_url.lower() and "@" in account:
            sep = "&" if "?" in target_url else "?"
            launch_url = f"{target_url}{sep}authuser={quote_plus(account.strip())}"
        elif "mail.google.com" in target_url.lower() and q.isdigit():
            launch_url = f"https://mail.google.com/mail/u/{q}/"

        # If user gave an explicit email/name that didn't match any separate profile,
        # launch into default Chrome using ?authuser=<email> when an email was given, else ask!
        if chosen_profile is None and profiles and q:
            if "@" not in account and not q.isdigit():
                return {
                    "ok": False,
                    "needs_choice": True,
                    "error": f"No profile matched '{account}'. Ask the user which profile/email to use.",
                    "profiles": profiles,
                }

        exe = self._find_browser_exe(browser)
        if exe and chosen_profile:
            if self.overlay:
                label = chosen_profile.get("email") or chosen_profile.get("name") or chosen_profile["directory"]
                self.overlay.add_label(40, 900, f"Opening {label}…", color="#22c55e", ttl_s=3.5)
            subprocess.Popen([exe, f"--profile-directory={chosen_profile['directory']}", launch_url], shell=False)
            return {
                "ok": True,
                "browser": browser,
                "profile": chosen_profile,
                "url": launch_url,
            }

        if exe:
            if self.overlay:
                self.overlay.add_label(40, 900, f"Opening {account or launch_url}…", color="#22c55e", ttl_s=3.5)
            subprocess.Popen([exe, launch_url], shell=False)
            return {"ok": True, "browser": browser, "profile": None, "url": launch_url}

        webbrowser.open(launch_url)
        return {"ok": True, "browser": "default", "profile": None, "url": launch_url}

    def open_app_or_url(self, target: str) -> dict:
        low_check = target.strip().lower()
        sensitive = any(w in low_check for w in _SENSITIVE_WORDS)
        err = self._guard(f"open '{target}'", sensitive=sensitive)
        if err:
            return {"ok": False, "error": err}
        raw = target.strip()
        low = raw.lower()

        # Prevent blindly opening default Gmail account when multiple profiles exist!
        if low in {"gmail", "email", "mail", "google mail"} or low.startswith("https://mail.google.com"):
            if "authuser=" not in low and "/mail/u/" not in low:
                info = self.list_browser_profiles("chrome")
                if len(info.get("profiles") or []) > 1:
                    return {
                        "ok": False,
                        "needs_choice": True,
                        "error": (
                            "Multiple Chrome profiles found. Use open_email_account(account=...) "
                            "or ask the user which email account to open."
                        ),
                        "profiles": info["profiles"],
                    }

        # Visual confirmation pill on screen so launches feel snappy & interactive
        if self.overlay:
            self.overlay.add_label(40, 900, f"Opening {raw}…", color="#22c55e", ttl_s=3.5)

        if low.startswith(("http://", "https://")):
            webbrowser.open(raw)
            return {"ok": True, "opened_url": raw}

        if os.name != "nt":
            return {"ok": False, "error": "Unsupported OS"}

        # 1. Friendly aliases for common Windows & Microsoft Store apps
        aliases: dict[str, list[str]] = {
            "whatsapp": ["whatsapp:", "https://web.whatsapp.com"],
            "settings": ["ms-settings:"],
            "windows settings": ["ms-settings:"],
            "calculator": ["calc.exe"],
            "calc": ["calc.exe"],
            "notepad": ["notepad.exe"],
            "paint": ["mspaint.exe"],
            "explorer": ["explorer.exe"],
            "file explorer": ["explorer.exe"],
            "files": ["explorer.exe"],
            "task manager": ["taskmgr.exe"],
            "cmd": ["cmd.exe"],
            "terminal": ["wt.exe", "powershell.exe"],
            "powershell": ["powershell.exe"],
            "chrome": ["chrome.exe", "https://www.google.com"],
            "google chrome": ["chrome.exe", "https://www.google.com"],
            "edge": ["msedge.exe"],
            "microsoft edge": ["msedge.exe"],
            "spotify": ["spotify:", "https://open.spotify.com"],
            "vscode": ["code"],
            "vs code": ["code"],
            "visual studio code": ["code"],
            "youtube": ["https://www.youtube.com"],
            "gmail": ["https://mail.google.com"],
        }

        def _try_start_uri_or_exe(item: str) -> bool:
            if item.startswith(("http://", "https://")):
                webbrowser.open(item)
                return True
            try:
                os.startfile(item)  # type: ignore[attr-defined]
                return True
            except Exception:
                try:
                    subprocess.Popen([item], shell=False)
                    return True
                except Exception:
                    return False

        # First try matching Windows Start Apps (works for UWP/Store apps like WhatsApp Desktop!)
        if not raw.endswith(".exe") and ":" not in raw and "\\" not in raw:
            try:
                ps_query = (
                    "$apps = Get-StartApps | Where-Object { $_.Name -like '*"
                    + raw.replace("'", "")
                    + "*' } | Select-Object -First 1; if ($apps) { $apps.AppID }"
                )
                out = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-Command", ps_query],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                app_id = (out.stdout or "").strip().splitlines()
                if app_id and app_id[0].strip():
                    chosen = app_id[0].strip()
                    os.startfile(f"shell:AppsFolder\\{chosen}")  # type: ignore[attr-defined]
                    return {"ok": True, "launched_start_app": chosen, "target": raw}
            except Exception:
                pass

        # Next try alias URIs / executables (plus web fallback for apps like WhatsApp/Spotify)
        if low in aliases:
            for candidate in aliases[low]:
                if _try_start_uri_or_exe(candidate):
                    return {"ok": True, "launched": candidate, "target": raw}

        # Direct URI/path/exe attempt
        if _try_start_uri_or_exe(raw):
            return {"ok": True, "launched": raw}

        return {"ok": False, "error": f"Could not find or launch '{raw}'."}

    def find_ui_elements(self, query: str = "", max_results: int = 25) -> dict:
        """Inspect foreground window controls using Windows UI Automation for exact coordinates."""
        if auto is None:
            return {"ok": False, "error": "uiautomation library is unavailable."}
        mon = self.screen.get_monitor()
        q = query.strip().lower()
        results: list[dict] = []
        try:
            root = auto.GetForegroundControl()
            if not root:
                return {"ok": True, "window": "", "elements": []}
            window_name = root.Name or ""
            stack = [(root, 0)]
            visited = 0
            while stack and len(results) < max_results and visited < 800:
                ctrl, depth = stack.pop()
                visited += 1
                try:
                    name = (ctrl.Name or "").strip()
                    ctype = (ctrl.ControlTypeName or "").replace("Control", "")
                    rect = ctrl.BoundingRectangle
                    if name and rect and rect.width() > 2 and rect.height() > 2:
                        if not q or q in name.lower() or q in ctype.lower():
                            cx = (rect.left + rect.right) / 2
                            cy = (rect.top + rect.bottom) / 2
                            xn, yn = mon.screen_to_norm(int(cx), int(cy))
                            if 0 <= xn <= 1000 and 0 <= yn <= 1000:
                                results.append(
                                    {
                                        "name": name[:80],
                                        "type": ctype,
                                        "center_norm": [round(xn, 1), round(yn, 1)],
                                        "box_norm": [
                                            round(mon.screen_to_norm(rect.left, rect.top)[0], 1),
                                            round(mon.screen_to_norm(rect.left, rect.top)[1], 1),
                                            round((rect.width() / mon.width) * 1000.0, 1),
                                            round((rect.height() / mon.height) * 1000.0, 1),
                                        ],
                                    }
                                )
                    if depth < 9:
                        for child in reversed(ctrl.GetChildren() or []):
                            stack.append((child, depth + 1))
                except Exception:
                    continue
            return {"ok": True, "window": window_name, "elements": results}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def highlight_ui_element(
        self,
        name: str,
        label: str = "",
        style: str = "box",
        color: str = "",
        ttl_s: float = 12.0,
    ) -> dict:
        """Locate an icon, button, tab, or control via UI Automation and draw a glowing highlight on it."""
        if not self.overlay:
            return {"ok": False, "error": "Overlay is unavailable."}
        found = self.find_ui_elements(query=name, max_results=5)
        if not found.get("ok"):
            return found
        elems = found.get("elements") or []
        if not elems:
            return {"ok": False, "error": f"No UI element matching '{name}' found in foreground window."}
        best = elems[0]
        bx, by, bw, bh = best["box_norm"]
        cx, cy = best["center_norm"]
        text = label or best["name"]
        st = style.strip().lower()
        if st == "circle":
            rad = max(24.0, min(90.0, max(bw, bh) * 0.75))
            ann_id = self.overlay.add_circle(cx, cy, radius=rad, label=text, color=color, ttl_s=ttl_s)
        elif st == "arrow":
            start_x = max(20.0, cx - 90.0) if cx > 120 else min(980.0, cx + 90.0)
            start_y = max(20.0, cy - 70.0) if cy > 100 else min(980.0, cy + 70.0)
            ann_id = self.overlay.add_arrow(start_x, start_y, cx, cy, label=text, color=color, ttl_s=ttl_s)
        else:
            ann_id = self.overlay.add_box(bx, by, bw, bh, label=text, color=color, ttl_s=ttl_s)
        return {
            "ok": True,
            "id": ann_id,
            "element": best["name"],
            "type": best["type"],
            "box_norm": best["box_norm"],
            "center_norm": best["center_norm"],
        }

    def click_ui_element(self, name: str) -> dict:
        found = self.find_ui_elements(query=name, max_results=5)
        if not found.get("ok"):
            return found
        elems = found.get("elements") or []
        if not elems:
            return {"ok": False, "error": f"No UI element matching '{name}' found in foreground window."}
        best = elems[0]
        cx, cy = best["center_norm"]
        if self.overlay:
            bx, by, bw, bh = best["box_norm"]
            self.overlay.add_box(bx, by, bw, bh, label=best["name"], ttl_s=4.0)
        res = self.click(cx, cy)
        res["element"] = best["name"]
        return res
