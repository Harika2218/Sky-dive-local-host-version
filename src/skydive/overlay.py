from __future__ import annotations

import ctypes
import math
import os
import time
import uuid
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .screen import MonitorRect


@dataclass
class Annotation:
    ann_id: str
    kind: str  # "box" | "circle" | "arrow" | "label"
    coords: tuple[float, ...]  # 0-1000 normalized
    label: str = ""
    color: str = ""
    created_at: float = field(default_factory=time.monotonic)
    ttl_s: float = 12.0


def _make_win32_click_through(hwnd: int) -> None:
    if os.name != "nt":
        return
    try:
        gwl_exstyle = -20
        ws_ex_layered = 0x00080000
        ws_ex_transparent = 0x00000020
        ws_ex_toolwindow = 0x00000080
        ws_ex_noactivate = 0x08000000
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, gwl_exstyle)
        style |= ws_ex_layered | ws_ex_transparent | ws_ex_toolwindow | ws_ex_noactivate
        user32.SetWindowLongW(hwnd, gwl_exstyle, style)
    except Exception:
        pass


class SkydiveOverlay(QWidget):
    """Transparent, always-on-top, click-through overlay that draws live Skydive annotations."""

    _request_add = Signal(object)
    _request_remove = Signal(str)
    _request_clear = Signal()
    _request_theme = Signal(str, str, str)
    _request_cursor_pulse = Signal(float, float, str)

    def __init__(
        self,
        monitor: MonitorRect,
        accent_color: str = "#38bdf8",
        text_color: str = "#f8fafc",
        bg_color: str = "#0f172a",
    ) -> None:
        super().__init__(None)
        self.monitor = monitor
        self.accent_color = accent_color
        self.text_color = text_color
        self.bg_color = bg_color
        self._annotations: list[Annotation] = []
        self._pulses: list[tuple[float, float, str, float]] = []

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._apply_monitor_geometry()

        self._request_add.connect(self._on_add)
        self._request_remove.connect(self._on_remove)
        self._request_clear.connect(self._on_clear)
        self._request_theme.connect(self._on_theme)
        self._request_cursor_pulse.connect(self._on_cursor_pulse)

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 fps smooth animation
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _apply_monitor_geometry(self) -> None:
        # Qt uses device-independent coords; divide by screen DPR when mapping physical mss bounds.
        screen = self.screen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        self.setGeometry(
            int(round(self.monitor.left / dpr)),
            int(round(self.monitor.top / dpr)),
            int(round(self.monitor.width / dpr)),
            int(round(self.monitor.height / dpr)),
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _make_win32_click_through(int(self.winId()))

    def update_monitor(self, monitor: MonitorRect) -> None:
        self.monitor = monitor
        self._apply_monitor_geometry()

    # Thread-safe public API callable from asyncio worker threads
    def add_box(
        self, x: float, y: float, w: float, h: float, label: str = "", color: str = "", ttl_s: float = 12.0
    ) -> str:
        ann_id = uuid.uuid4().hex[:8]
        self._request_add.emit(
            Annotation(ann_id, "box", (x, y, w, h), label=label, color=color, ttl_s=ttl_s)
        )
        return ann_id

    def add_circle(
        self, cx: float, cy: float, radius: float = 35.0, label: str = "", color: str = "", ttl_s: float = 12.0
    ) -> str:
        ann_id = uuid.uuid4().hex[:8]
        self._request_add.emit(
            Annotation(ann_id, "circle", (cx, cy, radius), label=label, color=color, ttl_s=ttl_s)
        )
        return ann_id

    def add_arrow(
        self, x1: float, y1: float, x2: float, y2: float, label: str = "", color: str = "", ttl_s: float = 12.0
    ) -> str:
        ann_id = uuid.uuid4().hex[:8]
        self._request_add.emit(
            Annotation(ann_id, "arrow", (x1, y1, x2, y2), label=label, color=color, ttl_s=ttl_s)
        )
        return ann_id

    def add_label(
        self, x: float, y: float, text: str, color: str = "", ttl_s: float = 12.0
    ) -> str:
        ann_id = uuid.uuid4().hex[:8]
        self._request_add.emit(
            Annotation(ann_id, "label", (x, y), label=text, color=color, ttl_s=ttl_s)
        )
        return ann_id

    def pulse_click(self, x: float, y: float, color: str = "") -> None:
        self._request_cursor_pulse.emit(x, y, color or self.accent_color)

    def remove(self, ann_id: str) -> None:
        self._request_remove.emit(ann_id)

    def clear(self) -> None:
        self._request_clear.emit()

    def set_theme(self, accent_color: str = "", text_color: str = "", bg_color: str = "") -> None:
        self._request_theme.emit(accent_color, text_color, bg_color)

    # Slots on Qt GUI thread
    def _on_add(self, ann: Annotation) -> None:
        self._annotations.append(ann)
        self.update()

    def _on_remove(self, ann_id: str) -> None:
        self._annotations = [a for a in self._annotations if a.ann_id != ann_id]
        self.update()

    def _on_clear(self) -> None:
        self._annotations.clear()
        self._pulses.clear()
        self.update()

    def _on_theme(self, accent: str, text: str, bg: str) -> None:
        if accent:
            self.accent_color = accent
        if text:
            self.text_color = text
        if bg:
            self.bg_color = bg
        self.update()

    def _on_cursor_pulse(self, x: float, y: float, color: str) -> None:
        self._pulses.append((x, y, color, time.monotonic()))
        self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        had_items = bool(self._annotations or self._pulses)
        self._annotations = [
            a for a in self._annotations if a.ttl_s <= 0 or (now - a.created_at) < a.ttl_s
        ]
        self._pulses = [p for p in self._pulses if (now - p[3]) < 0.7]
        if had_items or self._annotations or self._pulses:
            self.update()

    def _to_px(self, x_norm: float, y_norm: float) -> tuple[float, float]:
        return (x_norm / 1000.0) * self.width(), (y_norm / 1000.0) * self.height()

    def _draw_pill_label(
        self, painter: QPainter, x: float, y: float, text: str, accent: QColor, alpha: float
    ) -> None:
        if not text:
            return
        font = QFont("Segoe UI", 11, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        pad_x, pad_y = 10, 6
        tw = fm.horizontalAdvance(text)
        th = fm.height()
        rx = max(8.0, min(self.width() - tw - pad_x * 2 - 8.0, x))
        ry = max(8.0, min(self.height() - th - pad_y * 2 - 8.0, y))
        rect = QRectF(rx, ry, tw + pad_x * 2, th + pad_y * 2)

        bg = QColor(self.bg_color)
        bg.setAlphaF(0.88 * alpha)
        border = QColor(accent)
        border.setAlphaF(0.95 * alpha)
        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.5))
        painter.drawRoundedRect(rect, 8, 8)

        tc = QColor(self.text_color)
        tc.setAlphaF(alpha)
        painter.setPen(tc)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, event) -> None:
        if not self._annotations and not self._pulses:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.monotonic()

        for ann in self._annotations:
            age = now - ann.created_at
            fade_in = min(1.0, age / 0.18)
            fade_out = 1.0
            if ann.ttl_s > 0 and ann.ttl_s - age < 0.8:
                fade_out = max(0.0, (ann.ttl_s - age) / 0.8)
            alpha = fade_in * fade_out
            pulse = 0.85 + 0.15 * math.sin(age * 6.0)

            accent = QColor(ann.color or self.accent_color)
            accent.setAlphaF(alpha * pulse)
            fill = QColor(ann.color or self.accent_color)
            fill.setAlphaF(0.11 * alpha)

            pen = QPen(accent, 3.0)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)

            # Soft outer glow halo so highlighted icons pop on any background
            glow = QColor(ann.color or self.accent_color)
            glow.setAlphaF(0.28 * alpha * pulse)
            glow_pen = QPen(glow, 9.0)
            glow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)

            if ann.kind == "box":
                x, y, w, h = ann.coords
                px, py = self._to_px(x, y)
                pw = max(16.0, (w / 1000.0) * self.width())
                ph = max(16.0, (h / 1000.0) * self.height())
                rect = QRectF(px - 3, py - 3, pw + 6, ph + 6)
                painter.setPen(glow_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect, 10, 10)
                painter.setPen(pen)
                painter.setBrush(fill)
                painter.drawRoundedRect(rect, 10, 10)
                if ann.label:
                    self._draw_pill_label(painter, px, py - 38, ann.label, accent, alpha)

            elif ann.kind == "circle":
                cx, cy, r_norm = ann.coords
                px, py = self._to_px(cx, cy)
                rad = max(18.0, (r_norm / 1000.0) * min(self.width(), self.height()))
                painter.setPen(glow_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(px, py), rad, rad)
                painter.setPen(pen)
                painter.setBrush(fill)
                painter.drawEllipse(QPointF(px, py), rad, rad)
                if ann.label:
                    self._draw_pill_label(painter, px - 20, py - rad - 38, ann.label, accent, alpha)

            elif ann.kind == "arrow":
                x1, y1, x2, y2 = ann.coords
                sx, sy = self._to_px(x1, y1)
                ex, ey = self._to_px(x2, y2)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(QPointF(sx, sy), QPointF(ex, ey))
                angle = math.atan2(ey - sy, ex - sx)
                head = 16.0
                p1 = QPointF(
                    ex - head * math.cos(angle - math.pi / 6),
                    ey - head * math.sin(angle - math.pi / 6),
                )
                p2 = QPointF(
                    ex - head * math.cos(angle + math.pi / 6),
                    ey - head * math.sin(angle + math.pi / 6),
                )
                path = QPainterPath()
                path.moveTo(QPointF(ex, ey))
                path.lineTo(p1)
                path.lineTo(p2)
                path.closeSubpath()
                painter.setBrush(accent)
                painter.drawPath(path)
                if ann.label:
                    self._draw_pill_label(painter, (sx + ex) / 2, (sy + ey) / 2 - 28, ann.label, accent, alpha)

            elif ann.kind == "label":
                x, y = ann.coords
                px, py = self._to_px(x, y)
                self._draw_pill_label(painter, px, py, ann.label, accent, alpha)

        # Animated click ripple pulses
        for x, y, color, t0 in self._pulses:
            progress = (now - t0) / 0.7
            if progress >= 1.0:
                continue
            px, py = self._to_px(x, y)
            rad = 10.0 + progress * 44.0
            c = QColor(color)
            c.setAlphaF(1.0 - progress)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(c, 3.0))
            painter.drawEllipse(QPointF(px, py), rad, rad)
