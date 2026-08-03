"""Periodic window screenshot capture for recording sessions.

Enumerates visible application windows, captures a selected window at a fixed
interval on a background thread, skips frames identical to the previous one,
and saves PNGs with a full timestamp in the filename.

Cross-platform:
- Windows: uses the win32 API (pywin32) + Pillow.
- macOS: uses Quartz (pyobjc-framework-Quartz) + Pillow.
On unsupported platforms the functions degrade gracefully (no windows / no
capture) so the rest of the application keeps working.
"""

import hashlib
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

# Default location for saved screenshots. The GUI overrides this with a path
# derived from the configurable output directory, so it stays consistent with
# where recordings and transcriptions are written on either OS.
DEFAULT_SCREENSHOT_DIR = Path("meeting_output") / "recordings" / "Screenshots"
DEFAULT_INTERVAL_SECONDS = 10


def has_screen_recording_permission() -> bool:
    """Return True if the host process can capture the screen.

    On macOS (10.15+), screen capture requires explicit Screen Recording
    permission granted to the running application. Uses Quartz's preflight
    check, which does not trigger a permission prompt.

    On Windows and other platforms there is no equivalent restriction, so this
    always returns True.
    """
    if sys.platform != "darwin":
        return True
    try:
        from Quartz import CGPreflightScreenCaptureAccess
        return bool(CGPreflightScreenCaptureAccess())
    except Exception:
        # If the symbol is unavailable (older macOS) assume permission is fine;
        # the actual capture will still fail gracefully if it isn't.
        return True


def request_screen_recording_permission() -> bool:
    """Prompt the user for Screen Recording permission on macOS.

    Triggers the system permission dialog the first time it is called. Returns
    True if access is already granted. No-op (returns True) off macOS.
    """
    if sys.platform != "darwin":
        return True
    try:
        from Quartz import CGRequestScreenCaptureAccess
        return bool(CGRequestScreenCaptureAccess())
    except Exception:
        return True


def list_windows() -> list[tuple[int, str]]:
    """Return a list of (window_id, title) for visible application windows.

    Dispatches to the platform-specific implementation. ``window_id`` is an
    OS-native handle: an HWND on Windows, a CGWindowID on macOS.
    Returns an empty list on unsupported platforms or on failure.
    """
    if sys.platform == "win32":
        return _list_windows_windows()
    if sys.platform == "darwin":
        return _list_windows_macos()
    return []


def capture_window(window_id: int) -> Optional["object"]:
    """Capture the given window and return a PIL.Image, or None on failure.

    Dispatches to the platform-specific implementation.
    """
    if sys.platform == "win32":
        return _capture_window_windows(window_id)
    if sys.platform == "darwin":
        return _capture_window_macos(window_id)
    return None


def _list_windows_windows() -> list[tuple[int, str]]:
    """Return a list of (hwnd, title) for visible top-level application windows.

    Filters out windows without a title and invisible/zero-size windows.
    Returns an empty list if the win32 API is unavailable.
    """
    try:
        import win32gui
    except Exception:
        return []

    windows: list[tuple[int, str]] = []
    seen_titles: set[str] = set()

    def _enum(hwnd, _lparam):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not title or not title.strip():
            return
        # Skip zero-size windows
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            if (right - left) <= 0 or (bottom - top) <= 0:
                return
        except Exception:
            return
        if title in seen_titles:
            return
        seen_titles.add(title)
        windows.append((hwnd, title))

    try:
        win32gui.EnumWindows(_enum, None)
    except Exception:
        return []

    windows.sort(key=lambda w: w[1].lower())
    return windows


def _capture_window_windows(hwnd: int) -> Optional["object"]:
    """Capture a window on Windows and return a PIL.Image, or None on failure.

    Uses PrintWindow with PW_RENDERFULLCONTENT so it works even when the
    window is partially obscured or hardware-accelerated. Falls back to a
    screen-region grab if PrintWindow fails.
    """
    try:
        import win32gui
        import win32ui
        from ctypes import windll
        from PIL import Image
    except Exception:
        return None

    try:
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            return None

        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        save_bitmap = win32ui.CreateBitmap()
        save_bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(save_bitmap)

        # PW_RENDERFULLCONTENT = 0x00000002
        result = windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)

        bmpinfo = save_bitmap.GetInfo()
        bmpstr = save_bitmap.GetBitmapBits(True)
        img = Image.frombuffer(
            "RGB",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr,
            "raw",
            "BGRX",
            0,
            1,
        )

        win32gui.DeleteObject(save_bitmap.GetHandle())
        save_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)

        if result == 1:
            return img
        # PrintWindow reported failure — fall back to a region grab below
    except Exception:
        pass

    # Fallback: grab the screen region where the window sits (must be visible)
    try:
        from PIL import ImageGrab
        import win32gui
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        return ImageGrab.grab(bbox=(left, top, right, bottom))
    except Exception:
        return None


def _list_windows_macos() -> list[tuple[int, str]]:
    """Return a list of (window_id, title) for on-screen macOS app windows.

    Uses Quartz CGWindowList. Only normal application windows (layer 0) with a
    non-empty owner/title are returned. Empty list if Quartz is unavailable.
    """
    try:
        from Quartz import (
            CGWindowListCopyWindowInfo,
            kCGWindowListOptionOnScreenOnly,
            kCGNullWindowID,
        )
    except Exception:
        return []

    windows: list[tuple[int, str]] = []
    seen_titles: set[str] = set()
    try:
        infos = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly, kCGNullWindowID
        )
        for info in infos or []:
            # Layer 0 = normal application windows (skip menubar, dock, etc.)
            if int(info.get("kCGWindowLayer", 0)) != 0:
                continue
            window_id = int(info.get("kCGWindowNumber", 0))
            owner = (info.get("kCGWindowOwnerName") or "").strip()
            name = (info.get("kCGWindowName") or "").strip()
            title = f"{owner} - {name}" if name else owner
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)
            windows.append((window_id, title))
    except Exception:
        return []

    windows.sort(key=lambda w: w[1].lower())
    return windows


def _capture_window_macos(window_id: int) -> Optional["object"]:
    """Capture a window on macOS and return a PIL.Image, or None on failure.

    Uses Quartz CGWindowListCreateImage, which captures the window content
    even when it is partially obscured.
    """
    try:
        from Quartz import (
            CGWindowListCreateImage,
            CGRectNull,
            kCGWindowListOptionIncludingWindow,
            kCGWindowImageBoundsIgnoreFraming,
            CGImageGetWidth,
            CGImageGetHeight,
            CGImageGetBytesPerRow,
            CGImageGetDataProvider,
            CGDataProviderCopyData,
        )
        from PIL import Image
    except Exception:
        return None

    try:
        image = CGWindowListCreateImage(
            CGRectNull,
            kCGWindowListOptionIncludingWindow,
            window_id,
            kCGWindowImageBoundsIgnoreFraming,
        )
        if image is None:
            return None

        width = int(CGImageGetWidth(image))
        height = int(CGImageGetHeight(image))
        if width == 0 or height == 0:
            return None

        bytes_per_row = int(CGImageGetBytesPerRow(image))
        provider = CGImageGetDataProvider(image)
        data = CGDataProviderCopyData(provider)
        buf = bytes(data)

        # CGImage pixels are BGRA; honor the row stride which may include padding.
        img = Image.frombuffer(
            "RGBA", (width, height), buf, "raw", "BGRA", bytes_per_row, 1
        )
        return img.convert("RGB")
    except Exception:
        return None


def _is_camera_feed(img) -> bool:
    """Determine if an image is predominantly a camera feed (faces) rather
    than a document, slide, or screen-share.

    Uses a conservative skin-tone dominance check combined with lack of
    high-contrast text-like edges. Only returns True when the frame is very
    likely just video of people — in doubt it returns False (keeps the frame).

    This ensures slides are never discarded, even if some camera-feed frames
    also pass through.
    """
    try:
        import numpy as np

        # Downscale for speed (max ~200px wide)
        thumb = img.copy()
        thumb.thumbnail((200, 200))
        arr = np.array(thumb, dtype=np.float32)
        if arr.ndim != 3 or arr.shape[2] < 3:
            return False

        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        total_pixels = r.size

        # --- Skin-tone detection (YCbCr color space) ---
        # Convert RGB to YCbCr
        y = 0.299 * r + 0.587 * g + 0.114 * b
        cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
        cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b

        # Skin-tone range in YCbCr (generous bounds)
        skin_mask = (
            (y > 60) & (y < 240) &
            (cb > 77) & (cb < 127) &
            (cr > 133) & (cr < 180)
        )
        skin_ratio = float(np.count_nonzero(skin_mask)) / total_pixels

        # --- Edge/text density (Sobel-like on grayscale) ---
        gray = y  # reuse Y channel
        # Simple horizontal + vertical gradient magnitude
        gx = np.abs(np.diff(gray, axis=1))
        gy = np.abs(np.diff(gray, axis=0))
        # Count "strong edge" pixels (threshold at 30 for text-like contrast)
        edge_threshold = 30.0
        edge_pixels_x = float(np.count_nonzero(gx > edge_threshold))
        edge_pixels_y = float(np.count_nonzero(gy > edge_threshold))
        edge_ratio = (edge_pixels_x + edge_pixels_y) / (2.0 * total_pixels)

        # --- Decision ---
        # Only discard if: high skin-tone AND low text/edge density.
        # This is conservative — any frame with meaningful text content is kept.
        if skin_ratio > 0.45 and edge_ratio < 0.06:
            return True

        return False
    except Exception:
        # On any error, keep the frame (fail-open).
        return False


class ScreenshotCapturer:
    """Periodically captures a window on a background thread, skipping duplicates."""

    def __init__(
        self,
        hwnd: int,
        interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
        output_dir: Path = DEFAULT_SCREENSHOT_DIR,
        filter_faces: bool = False,
    ):
        """Initialize the capturer.

        Args:
            hwnd: Window handle of the application window to capture.
            interval_seconds: Seconds between capture attempts.
            output_dir: Directory where unique screenshots are saved.
            filter_faces: If True, discard frames that are predominantly
                camera feeds (high skin-tone area, low text/edge density).
        """
        self._hwnd = hwnd
        self._interval = max(1, int(interval_seconds))
        self._output_dir = Path(output_dir)
        self._filter_faces = filter_faces
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._last_hash: Optional[str] = None
        self._saved_count = 0

    @property
    def saved_count(self) -> int:
        """Number of unique screenshots saved so far."""
        return self._saved_count

    def start(self) -> None:
        """Begin capturing on a background thread."""
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop capturing and wait for the background thread to finish."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _capture_loop(self) -> None:
        """Capture at each interval until stopped, ignoring unchanged frames."""
        # Capture immediately, then every interval afterwards.
        self._capture_once()
        while not self._stop_event.wait(self._interval):
            self._capture_once()

    def _capture_once(self) -> None:
        """Take one screenshot, save it if it differs from the previous one."""
        timestamp = datetime.now()
        img = capture_window(self._hwnd)
        if img is None:
            return

        try:
            digest = hashlib.md5(img.tobytes()).hexdigest()
        except Exception:
            digest = None

        if digest is not None and digest == self._last_hash:
            # Identical to the previous screenshot — ignore it.
            return

        self._last_hash = digest
        stamp = timestamp.strftime("%Y-%m-%d_%H-%M-%S-%f")[:-3]
        filename = f"screenshot_{stamp}.png"
        try:
            if self._filter_faces and _is_camera_feed(img):
                return
            img.save(str(self._output_dir / filename), "PNG")
            self._saved_count += 1
        except Exception:
            pass
