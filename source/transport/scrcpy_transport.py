"""Optional headless scrcpy capture transport with automatic ADB fallback."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
from typing import Callable

import cv2
import numpy as np

from .base import Transport

logger = logging.getLogger(__name__)


def _read_exact(stream, size: int) -> bytes | None:
    """Read exactly size bytes from a binary stream, returning None on EOF."""
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class ScrcpyTransport:
    """Headless scrcpy frame capture transport with automatic fallback to ADB."""

    name: str = "scrcpy"

    def __init__(
        self,
        serial: str,
        adb_path: str,
        fallback: Transport,
        max_size: int = 1600,
        max_fps: int = 15,
        bit_rate: int = 2_000_000,
        stale_after_s: float = 3.0,
        scrcpy_bin: str | None = None,
        *,
        which_fn: Callable[[str], str | None] | None = None,
        clock_fn: Callable[[], float] | None = None,
        stream_starter: Callable[[], bool] | None = None,
    ) -> None:
        self.serial = serial
        self.adb_path = adb_path
        self.fallback = fallback
        self.max_size = int(max_size)
        self.max_fps = int(max_fps)
        self.bit_rate = int(bit_rate)
        self.stale_after_s = float(stale_after_s)
        self.scrcpy_bin = scrcpy_bin

        self._which_fn = which_fn
        self._clock_fn = clock_fn
        self._stream_starter = stream_starter

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._last_frame: np.ndarray | None = None
        self._last_frame_ts: float = 0.0
        self._has_buffered_frame: bool = False

        self._stream_active: bool = False
        self._stream_started_ts: float = 0.0
        self._binary_unavailable: bool = False
        self._fallback_warned: bool = False
        self._last_start_failure_ts: float = 0.0
        self._reconnect_cooldown_s: float = 5.0

        self._scrcpy_proc: subprocess.Popen | None = None
        self._ffmpeg_proc: subprocess.Popen | None = None
        self._reader_thread: threading.Thread | None = None

    def _now(self) -> float:
        return float(self._clock_fn() if self._clock_fn is not None else time.monotonic())

    def _which(self, binary_name: str) -> str | None:
        if self._which_fn is not None:
            return self._which_fn(binary_name)
        return shutil.which(binary_name)

    def _resolve_binary(self) -> str | None:
        if self.scrcpy_bin:
            if os.path.isfile(self.scrcpy_bin):
                return self.scrcpy_bin
            return self._which(self.scrcpy_bin)
        return self._which("scrcpy")

    def _warn_fallback_once(self, reason: str) -> None:
        if not self._fallback_warned:
            self._fallback_warned = True
            logger.warning(
                "scrcpy transport unavailable (%s); falling back to %s",
                reason,
                self.fallback.name,
            )

    @staticmethod
    def _normalize_frame(frame: object) -> np.ndarray | None:
        if not isinstance(frame, np.ndarray):
            return None
        if frame.ndim != 3 or frame.size == 0 or any(dim <= 0 for dim in frame.shape):
            return None
        if not np.issubdtype(frame.dtype, np.number):
            return None
        channels = frame.shape[2]
        if channels == 4:
            frame = frame[:, :, :3]
        elif channels != 3:
            return None
        if frame.dtype != np.uint8:
            frame = np.clip(frame, 0, 255).astype(np.uint8)
        return np.ascontiguousarray(frame)

    def push_frame(self, frame: object, ts: float | None = None) -> None:
        """Store a frame into the latest-frame buffer (thread-safe)."""
        stamp = self._now() if ts is None else float(ts)
        with self._lock:
            self._last_frame = frame  # type: ignore[assignment]
            self._last_frame_ts = stamp
            self._has_buffered_frame = True

    def _start_stream(self) -> bool:
        """Resolve binaries and launch the headless scrcpy reader stream."""
        binary = self._resolve_binary()
        if not binary:
            self._binary_unavailable = True
            self._warn_fallback_once("scrcpy binary not found")
            return False

        if self._stream_starter is not None:
            try:
                started = bool(self._stream_starter())
            except Exception as exc:
                self._warn_fallback_once(f"stream starter failed: {exc}")
                return False
            if not started:
                self._warn_fallback_once("stream failed to start")
                return False
            self._stream_active = True
            self._stream_started_ts = self._now()
            return True

        ffmpeg_bin = self._which("ffmpeg")
        if not ffmpeg_bin:
            self._warn_fallback_once("ffmpeg binary not found for stream decode")
            return False

        scrcpy_cmd = [
            binary,
            "--no-playback",
            "--no-audio",
            f"--max-size={self.max_size}",
            f"--max-fps={self.max_fps}",
            f"--video-bit-rate={self.bit_rate}",
            "--record=-",
            "--record-format=mkv",
        ]
        if self.serial:
            scrcpy_cmd.extend(["--serial", self.serial])

        env = os.environ.copy()
        if self.adb_path:
            env["ADB"] = self.adb_path

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        scrcpy_proc: subprocess.Popen | None = None
        ffmpeg_proc: subprocess.Popen | None = None
        try:
            scrcpy_proc = subprocess.Popen(
                scrcpy_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                creationflags=creationflags,
            )
            ffmpeg_proc = subprocess.Popen(
                [
                    ffmpeg_bin,
                    "-loglevel",
                    "error",
                    "-f",
                    "matroska",
                    "-i",
                    "pipe:0",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "bmp",
                    "pipe:1",
                ],
                stdin=scrcpy_proc.stdout,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            if scrcpy_proc.stdout is not None:
                scrcpy_proc.stdout.close()
        except OSError as exc:
            self._terminate_proc(ffmpeg_proc)
            self._terminate_proc(scrcpy_proc)
            self._warn_fallback_once(f"failed to start scrcpy stream: {exc}")
            return False

        if scrcpy_proc.poll() is not None or ffmpeg_proc.poll() is not None:
            self._terminate_proc(ffmpeg_proc)
            self._terminate_proc(scrcpy_proc)
            self._warn_fallback_once("scrcpy stream exited immediately")
            return False

        self._stop_event.clear()
        self._scrcpy_proc = scrcpy_proc
        self._ffmpeg_proc = ffmpeg_proc
        self._stream_active = True
        self._stream_started_ts = self._now()
        reader = threading.Thread(
            target=self._reader_loop,
            args=(ffmpeg_proc,),
            name="scrcpy-frame-reader",
            daemon=True,
        )
        self._reader_thread = reader
        reader.start()
        return True

    def _reader_loop(self, ffmpeg_proc: subprocess.Popen) -> None:
        stdout = ffmpeg_proc.stdout
        if stdout is None:
            return
        try:
            while not self._stop_event.is_set():
                header = _read_exact(stdout, 6)
                if header is None or len(header) < 6 or header[:2] != b"BM":
                    break
                total_size = int.from_bytes(header[2:6], "little")
                if total_size < 54 or total_size > 64 * 1024 * 1024:
                    break
                payload = _read_exact(stdout, total_size - 6)
                if payload is None:
                    break
                frame = cv2.imdecode(np.frombuffer(header + payload, np.uint8), cv2.IMREAD_COLOR)
                if self._stop_event.is_set():
                    break
                if frame is not None:
                    self.push_frame(frame)
        except Exception:
            pass
        finally:
            with self._lock:
                if self._ffmpeg_proc is ffmpeg_proc:
                    self._stream_active = False

    @staticmethod
    def _terminate_proc(proc: subprocess.Popen | None) -> None:
        if proc is None:
            return
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _teardown_stream(self) -> None:
        """Stop any running stream reader and clear the latest-frame buffer."""
        with self._lock:
            self._stop_event.set()
            scrcpy_proc = self._scrcpy_proc
            ffmpeg_proc = self._ffmpeg_proc
            reader = self._reader_thread
            self._scrcpy_proc = None
            self._ffmpeg_proc = None
            self._reader_thread = None
            self._stream_active = False
            self._stream_started_ts = 0.0
            self._last_frame = None
            self._last_frame_ts = 0.0
            self._has_buffered_frame = False
            self._last_start_failure_ts = 0.0

        for proc in (ffmpeg_proc, scrcpy_proc):
            self._terminate_proc(proc)
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=1.0)

    def _ensure_stream_locked(self, now: float) -> bool:
        if self._stream_active:
            return True
        if self._binary_unavailable:
            return False
        if self._last_start_failure_ts > 0.0 and (now - self._last_start_failure_ts) < self._reconnect_cooldown_s:
            return False
        started = self._start_stream()
        if not started:
            self._last_start_failure_ts = now
        else:
            self._last_start_failure_ts = 0.0
        return started

    def capture(self) -> np.ndarray | None:
        now = self._now()
        result: np.ndarray | None = None

        with self._lock:
            has_candidate = (
                self._stream_active
                or self._has_buffered_frame
                or self._last_frame is not None
                or self._last_frame_ts > 0.0
            )

            if not has_candidate:
                if self._ensure_stream_locked(now):
                    has_candidate = self._has_buffered_frame or self._last_frame is not None

            if has_candidate:
                frame = self._last_frame
                frame_ts = self._last_frame_ts
                if frame is None:
                    if self._stream_started_ts <= 0.0 or (now - self._stream_started_ts) > self.stale_after_s:
                        self._warn_fallback_once("empty frame buffer")
                        self._teardown_stream()
                elif frame_ts <= 0.0 or (now - frame_ts) > self.stale_after_s:
                    self._warn_fallback_once("stale scrcpy frame")
                    self._teardown_stream()
                else:
                    normalized = self._normalize_frame(frame)
                    if normalized is None:
                        self._warn_fallback_once("invalid scrcpy frame")
                        self._teardown_stream()
                    else:
                        result = normalized.copy()

        if result is None:
            return self.fallback.capture()
        return result

    def tap(self, x: int, y: int) -> bool:
        with self._lock:
            if not self._stream_active and not self._binary_unavailable:
                self._ensure_stream_locked(self._now())
        return self.fallback.tap(int(x), int(y))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> bool:
        with self._lock:
            if not self._stream_active and not self._binary_unavailable:
                self._ensure_stream_locked(self._now())
        return self.fallback.swipe(int(x1), int(y1), int(x2), int(y2), int(duration_ms))

    def close(self) -> None:
        self._teardown_stream()
        with self._lock:
            self._binary_unavailable = False
            self._last_start_failure_ts = 0.0
