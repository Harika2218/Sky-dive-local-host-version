from __future__ import annotations

import io
import time
from dataclasses import dataclass

import mss
import numpy as np
from PIL import Image


@dataclass
class MonitorRect:
    index: int
    left: int
    top: int
    width: int
    height: int

    def norm_to_screen(self, x_norm: float, y_norm: float) -> tuple[int, int]:
        """Convert 0-1000 normalized coordinates to physical desktop pixel coordinates."""
        x_clamped = max(0.0, min(1000.0, float(x_norm)))
        y_clamped = max(0.0, min(1000.0, float(y_norm)))
        px = int(round(self.left + (x_clamped / 1000.0) * (self.width - 1)))
        py = int(round(self.top + (y_clamped / 1000.0) * (self.height - 1)))
        return px, py

    def screen_to_norm(self, px: int, py: int) -> tuple[float, float]:
        xn = ((px - self.left) / max(1, self.width - 1)) * 1000.0
        yn = ((py - self.top) / max(1, self.height - 1)) * 1000.0
        return xn, yn


@dataclass
class CapturedFrame:
    jpeg_bytes: bytes
    width: int
    height: int
    monitor: MonitorRect
    timestamp: float
    diff_score: float


class ScreenCapture:
    """Fast DPI-aware Windows screen capture with change-detection throttling."""

    def __init__(
        self,
        monitor_index: int = 1,
        max_width: int = 1280,
        jpeg_quality: int = 72,
    ) -> None:
        self.monitor_index = monitor_index
        self.max_width = max_width
        self.jpeg_quality = jpeg_quality
        self._last_thumb: np.ndarray | None = None

    def list_monitors(self) -> list[MonitorRect]:
        with mss.mss() as sct:
            rects: list[MonitorRect] = []
            for idx, m in enumerate(sct.monitors[1:], start=1):
                rects.append(
                    MonitorRect(
                        index=idx,
                        left=m["left"],
                        top=m["top"],
                        width=m["width"],
                        height=m["height"],
                    )
                )
            return rects

    def get_monitor(self) -> MonitorRect:
        monitors = self.list_monitors()
        if not monitors:
            raise RuntimeError("No displays detected.")
        for m in monitors:
            if m.index == self.monitor_index:
                return m
        return monitors[0]

    def grab_pil(self) -> tuple[Image.Image, MonitorRect]:
        with mss.mss() as sct:
            idx = self.monitor_index
            if idx < 1 or idx >= len(sct.monitors):
                idx = 1
            raw = sct.monitors[idx]
            shot = sct.grab(raw)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            rect = MonitorRect(
                index=idx,
                left=raw["left"],
                top=raw["top"],
                width=raw["width"],
                height=raw["height"],
            )
            return img, rect

    def capture_frame(self) -> CapturedFrame:
        img, rect = self.grab_pil()

        # Lightweight diff against previous thumbnail to detect screen motion
        thumb = np.asarray(img.resize((160, 90)).convert("L"), dtype=np.float32)
        if self._last_thumb is None or self._last_thumb.shape != thumb.shape:
            diff_score = 100.0
        else:
            diff_score = float(np.mean(np.abs(thumb - self._last_thumb)))
        self._last_thumb = thumb

        if img.width > self.max_width:
            scale = self.max_width / img.width
            img = img.resize((self.max_width, int(img.height * scale)), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=self.jpeg_quality, optimize=False)
        return CapturedFrame(
            jpeg_bytes=buf.getvalue(),
            width=img.width,
            height=img.height,
            monitor=rect,
            timestamp=time.monotonic(),
            diff_score=diff_score,
        )

    def capture_region_jpeg(
        self, x_norm: float, y_norm: float, w_norm: float, h_norm: float, quality: int = 85
    ) -> tuple[bytes, MonitorRect, tuple[int, int, int, int]]:
        """Capture a high-resolution crop using 0-1000 normalized coordinates."""
        img, rect = self.grab_pil()
        x1 = int(max(0, min(img.width - 1, (x_norm / 1000.0) * img.width)))
        y1 = int(max(0, min(img.height - 1, (y_norm / 1000.0) * img.height)))
        x2 = int(max(x1 + 1, min(img.width, ((x_norm + w_norm) / 1000.0) * img.width)))
        y2 = int(max(y1 + 1, min(img.height, ((y_norm + h_norm) / 1000.0) * img.height)))
        crop = img.crop((x1, y1, x2, y2))
        buf = io.BytesIO()
        crop.save(buf, format="JPEG", quality=quality)
        return buf.getvalue(), rect, (x1 + rect.left, y1 + rect.top, x2 + rect.left, y2 + rect.top)
