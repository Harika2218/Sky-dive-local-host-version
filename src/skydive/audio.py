from __future__ import annotations

import asyncio
import threading
from collections import deque
from typing import Callable

import numpy as np
import sounddevice as sd


def list_input_devices() -> list[tuple[int, str]]:
    """Return deduplicated MME input devices as (device_index, display_name)."""
    devices: list[tuple[int, str]] = []
    try:
        all_devs = sd.query_devices()
        default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
        for idx, info in enumerate(all_devs):
            if info["max_input_channels"] <= 0:
                continue
            if info["hostapi"] != 0:  # MME is the most reliable Windows host API
                continue
            name = str(info["name"]).strip()
            if name.lower().startswith("microsoft sound mapper"):
                continue
            label = f"{name} (default)" if idx == default_in else name
            devices.append((idx, label))
    except Exception:
        pass
    return devices


class AudioIO:
    """Full-duplex PCM audio I/O: 16 kHz mono mic in, 24 kHz mono speaker out with instant barge-in flush."""

    def __init__(
        self,
        input_rate: int = 16000,
        output_rate: int = 24000,
        chunk_ms: int = 60,
        input_device: int | None = None,
        on_input_level: Callable[[float], None] | None = None,
        on_output_level: Callable[[float], None] | None = None,
    ) -> None:
        self.input_rate = input_rate
        self.output_rate = output_rate
        self.chunk_ms = chunk_ms
        self.input_device = input_device
        self.input_block = int(input_rate * chunk_ms / 1000)
        self.output_block = int(output_rate * chunk_ms / 1000)
        self.on_input_level = on_input_level
        self.on_output_level = on_output_level

        self.muted = False
        self.last_input_rms = 0.0
        self.peak_input_rms = 0.0
        self.chunks_captured = 0

        self._running = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._mic_queue: asyncio.Queue[bytes] | None = None
        self._capture_rate = input_rate

        self._out_lock = threading.Lock()
        self._out_chunks: deque[bytes] = deque()
        self._out_buffer = bytearray()

        self._in_stream: sd.InputStream | None = None
        self._out_stream: sd.OutputStream | None = None

    @property
    def is_playing(self) -> bool:
        with self._out_lock:
            return bool(self._out_chunks or self._out_buffer)

    def _resample_to_target(self, samples: np.ndarray, src_rate: int) -> np.ndarray:
        if src_rate == self.input_rate or len(samples) == 0:
            return samples
        out_len = max(1, int(round(len(samples) * self.input_rate / src_rate)))
        x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
        return np.interp(x_new, x_old, samples.astype(np.float32)).astype(np.int16)

    def start(self, loop: asyncio.AbstractEventLoop) -> asyncio.Queue[bytes]:
        if self._running:
            assert self._mic_queue is not None
            return self._mic_queue

        self._loop = loop
        self._mic_queue = asyncio.Queue(maxsize=96)
        self._running = True
        self.chunks_captured = 0
        self.peak_input_rms = 0.0

        def _in_callback(indata: np.ndarray, frames: int, time_info, status) -> None:
            if not self._running or self.muted:
                self.last_input_rms = 0.0
                if self.on_input_level and not self.is_playing:
                    self.on_input_level(0.0)
                return
            samples = indata[:, 0]
            rms_norm = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) / 32768.0
            self.last_input_rms = rms_norm
            if rms_norm > self.peak_input_rms:
                self.peak_input_rms = rms_norm
            # Only push mic level when speaker isn't actively playing
            if self.on_input_level and not self.is_playing:
                self.on_input_level(min(1.0, rms_norm * 14.0))

            if self._capture_rate != self.input_rate:
                samples = self._resample_to_target(samples, self._capture_rate)
            pcm = np.ascontiguousarray(samples, dtype=np.int16).tobytes()
            self.chunks_captured += 1
            if self._loop and self._mic_queue:
                self._loop.call_soon_threadsafe(self._enqueue_mic, pcm)

        def _out_callback(outdata: np.ndarray, frames: int, time_info, status) -> None:
            needed_bytes = frames * 2  # int16 mono
            has_audio = False
            with self._out_lock:
                while len(self._out_buffer) < needed_bytes and self._out_chunks:
                    self._out_buffer.extend(self._out_chunks.popleft())
                if len(self._out_buffer) >= needed_bytes:
                    chunk = bytes(self._out_buffer[:needed_bytes])
                    del self._out_buffer[:needed_bytes]
                    has_audio = True
                elif self._out_buffer:
                    chunk = bytes(self._out_buffer) + b"\x00" * (needed_bytes - len(self._out_buffer))
                    self._out_buffer.clear()
                    has_audio = True
                else:
                    chunk = b"\x00" * needed_bytes

            arr = np.frombuffer(chunk, dtype=np.int16)
            outdata[:, 0] = arr
            # IMPORTANT: only emit output level when actually playing audio so mic meter isn't wiped!
            if has_audio and self.on_output_level:
                rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) / 32768.0
                self.on_output_level(min(1.0, rms * 10.0))

        # Open input stream at 16 kHz if supported; otherwise fall back to device default rate + resample
        try:
            self._capture_rate = self.input_rate
            self._in_stream = sd.InputStream(
                device=self.input_device,
                samplerate=self.input_rate,
                channels=1,
                dtype="int16",
                blocksize=self.input_block,
                callback=_in_callback,
            )
            self._in_stream.start()
        except Exception:
            dev_info = sd.query_devices(self.input_device, kind="input")
            native_rate = int(dev_info.get("default_samplerate", 48000))
            self._capture_rate = native_rate
            native_block = int(native_rate * self.chunk_ms / 1000)
            self._in_stream = sd.InputStream(
                device=self.input_device,
                samplerate=native_rate,
                channels=1,
                dtype="int16",
                blocksize=native_block,
                callback=_in_callback,
            )
            self._in_stream.start()

        self._out_stream = sd.OutputStream(
            samplerate=self.output_rate,
            channels=1,
            dtype="int16",
            blocksize=self.output_block,
            callback=_out_callback,
        )
        self._out_stream.start()
        return self._mic_queue

    def _enqueue_mic(self, pcm: bytes) -> None:
        if not self._mic_queue:
            return
        if self._mic_queue.full():
            try:
                self._mic_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            self._mic_queue.put_nowait(pcm)
        except asyncio.QueueFull:
            pass

    def play_pcm(self, pcm_bytes: bytes) -> None:
        if not pcm_bytes:
            return
        with self._out_lock:
            self._out_chunks.append(pcm_bytes)

    def flush_output(self) -> None:
        """Immediately stop queued playback (used on user barge-in or kill switch)."""
        with self._out_lock:
            self._out_chunks.clear()
            self._out_buffer.clear()

    def stop(self) -> None:
        self._running = False
        self.flush_output()
        for stream in (self._in_stream, self._out_stream):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
        self._in_stream = None
        self._out_stream = None
