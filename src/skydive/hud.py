from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class _LevelBar(QWidget):
    def __init__(self, color: str = "#38bdf8") -> None:
        super().__init__()
        self._level = 0.0
        self._color = color
        self.setFixedSize(46, 12)

    def set_level(self, level: float, color: str | None = None) -> None:
        self._level = max(0.0, min(1.0, level))
        if color:
            self._color = color
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor("#1e293b"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(0, 2, self.width(), 8, 4, 4)
        w = int(self.width() * self._level)
        if w > 0:
            p.setBrush(QColor(self._color))
            p.drawRoundedRect(0, 2, w, 8, 4, 4)


class SettingsDialog(QDialog):
    def __init__(self, current_key: str, on_save: Callable[[str], None], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Skydive Settings")
        self.setMinimumWidth(460)
        self._on_save = on_save

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Enter your Gemini API Key (Google AI Studio — paid tier recommended for Live API).\n"
                "Saved locally to skydive-agent/.env"
            )
        )
        self._key_edit = QLineEdit(current_key)
        self._key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._key_edit.setPlaceholderText("AIza...")
        layout.addWidget(self._key_edit)

        row = QHBoxLayout()
        show_btn = QPushButton("Show/Hide")
        show_btn.clicked.connect(self._toggle_echo)
        save_btn = QPushButton("Save Key")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        row.addWidget(show_btn)
        row.addStretch()
        row.addWidget(cancel_btn)
        row.addWidget(save_btn)
        layout.addLayout(row)

    def _toggle_echo(self) -> None:
        mode = (
            QLineEdit.EchoMode.Normal
            if self._key_edit.echoMode() == QLineEdit.EchoMode.Password
            else QLineEdit.EchoMode.Password
        )
        self._key_edit.setEchoMode(mode)

    def _save(self) -> None:
        key = self._key_edit.text().strip()
        self._on_save(key)
        self.accept()


class SkydiveHUD(QWidget):
    """Draggable floating control pill for the Skydive desktop agent."""

    sig_connect = Signal()
    sig_disconnect = Signal()
    sig_toggle_mute = Signal(bool)
    sig_toggle_screen = Signal(bool)
    sig_clear_overlay = Signal()
    sig_kill = Signal()
    sig_open_settings = Signal()
    sig_mic_changed = Signal(object)
    sig_toggle_act_mode = Signal(bool)

    _sig_status = Signal(str, str)
    _sig_caption = Signal(str)
    _sig_level = Signal(float, str)
    _sig_confirm = Signal(str, str, object)

    def __init__(
        self,
        input_devices: list[tuple[int, str]] | None = None,
        act_mode: bool = True,
    ) -> None:
        super().__init__(None)
        self._drag_pos: QPoint | None = None
        self._connected = False
        self._muted = False
        self._sharing = True
        self._act_mode = act_mode

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self._card = QWidget()
        self._card.setObjectName("card")
        self._card.setStyleSheet(
            """
            #card {
                background-color: rgba(15, 23, 42, 235);
                border: 1px solid rgba(56, 189, 248, 120);
                border-radius: 14px;
            }
            QLabel { color: #f8fafc; font-family: 'Segoe UI'; }
            QPushButton {
                background-color: #1e293b;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 5px 10px;
                font-family: 'Segoe UI';
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #334155; }
            QPushButton#primary { background-color: #0284c7; border-color: #38bdf8; color: white; }
            QPushButton#danger { background-color: #991b1b; border-color: #ef4444; color: white; }
            QComboBox {
                background-color: #1e293b;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 3px 8px;
                font-family: 'Segoe UI';
                font-size: 11px;
                max-width: 170px;
            }
            """
        )

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)

        self._dot = QLabel("●")
        self._dot.setStyleSheet("color: #64748b; font-size: 14px;")
        top.addWidget(self._dot)

        self._status = QLabel("Offline")
        self._status.setStyleSheet("font-size: 12px; font-weight: 700;")
        top.addWidget(self._status)

        self._level = _LevelBar()
        top.addWidget(self._level)

        self._mic_combo = QComboBox()
        self._mic_combo.addItem("Default Mic", None)
        for dev_idx, dev_name in (input_devices or []):
            self._mic_combo.addItem(dev_name[:28], dev_idx)
        self._mic_combo.currentIndexChanged.connect(
            lambda: self.sig_mic_changed.emit(self._mic_combo.currentData())
        )
        top.addWidget(self._mic_combo)

        self._connect_btn = QPushButton("Start")
        self._connect_btn.setObjectName("primary")
        self._connect_btn.clicked.connect(self._on_connect_clicked)
        top.addWidget(self._connect_btn)

        self._mute_btn = QPushButton("Mic On")
        self._mute_btn.clicked.connect(self._on_mute_clicked)
        top.addWidget(self._mute_btn)

        self._screen_btn = QPushButton("Screen On")
        self._screen_btn.clicked.connect(self._on_screen_clicked)
        top.addWidget(self._screen_btn)

        self._mode_btn = QPushButton("Act" if self._act_mode else "Guide")
        self._mode_btn.setToolTip("Toggle between Interactive Act Mode (can open apps/click/type) and Highlight-Only Guide Mode")
        self._mode_btn.clicked.connect(self._on_mode_clicked)
        top.addWidget(self._mode_btn)

        self._clear_btn = QPushButton("Clear")
        self._clear_btn.clicked.connect(self.sig_clear_overlay.emit)
        top.addWidget(self._clear_btn)

        self._kill_btn = QPushButton("Stop All")
        self._kill_btn.setObjectName("danger")
        self._kill_btn.clicked.connect(self.sig_kill.emit)
        top.addWidget(self._kill_btn)

        self._settings_btn = QPushButton("Key")
        self._settings_btn.clicked.connect(self.sig_open_settings.emit)
        top.addWidget(self._settings_btn)

        card_layout.addLayout(top)

        self._caption = QLabel("Ready — click Start (or Key to configure GEMINI_API_KEY).")
        self._caption.setWordWrap(True)
        self._caption.setStyleSheet("color: #cbd5e1; font-size: 11px;")
        self._caption.setMaximumWidth(640)
        card_layout.addWidget(self._caption)

        outer.addWidget(self._card)

        self._sig_status.connect(self._apply_status)
        self._sig_caption.connect(self._apply_caption)
        self._sig_level.connect(self._level.set_level)
        self._sig_confirm.connect(self._show_confirm_dialog)

    # Thread-safe UI updaters
    def set_status(self, text: str, color: str = "#38bdf8") -> None:
        self._sig_status.emit(text, color)

    def set_caption(self, text: str) -> None:
        self._sig_caption.emit(text)

    def set_level(self, level: float, color: str = "#38bdf8") -> None:
        self._sig_level.emit(level, color)

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        self._connect_btn.setText("Stop" if connected else "Start")

    def request_confirmation_blocking(self, title: str, message: str, timeout_s: float = 45.0) -> bool:
        """Called from a worker thread to ask the user on the GUI thread before sensitive actions."""
        evt = threading.Event()
        holder = {"approved": False}
        self._sig_confirm.emit(title, message, (evt, holder))
        evt.wait(timeout=timeout_s)
        return bool(holder["approved"])

    def _apply_status(self, text: str, color: str) -> None:
        self._status.setText(text)
        self._dot.setStyleSheet(f"color: {color}; font-size: 14px;")

    def _apply_caption(self, text: str) -> None:
        self._caption.setText(text[:240] + ("…" if len(text) > 240 else ""))

    def _show_confirm_dialog(self, title: str, message: str, payload: object) -> None:
        evt, holder = payload  # type: ignore[misc]
        reply = QMessageBox.question(
            self,
            f"Skydive Confirm — {title}",
            message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        holder["approved"] = reply == QMessageBox.StandardButton.Yes
        evt.set()

    def _on_connect_clicked(self) -> None:
        if self._connected:
            self.sig_disconnect.emit()
        else:
            self.sig_connect.emit()

    def _on_mute_clicked(self) -> None:
        self._muted = not self._muted
        self._mute_btn.setText("Muted" if self._muted else "Mic On")
        self.sig_toggle_mute.emit(self._muted)

    def _on_screen_clicked(self) -> None:
        self._sharing = not self._sharing
        self._screen_btn.setText("Screen On" if self._sharing else "Screen Off")
        self.sig_toggle_screen.emit(self._sharing)

    def _on_mode_clicked(self) -> None:
        self._act_mode = not self._act_mode
        self._mode_btn.setText("Act" if self._act_mode else "Guide")
        self.sig_toggle_act_mode.emit(self._act_mode)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
