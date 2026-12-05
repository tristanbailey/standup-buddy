"""Seconds since the last keyboard or mouse input, without dependencies.

idle_seconds() returns None when the platform gives no way to tell; callers
then behave as if there were no break detection at all.

- macOS: HIDIdleTime from `ioreg`
- Windows: GetLastInputInfo via ctypes
- Linux: `xprintidle` (X11), else GNOME's Mutter IdleMonitor over `gdbus`
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys


def _run(cmd: list[str]) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def _macos() -> float | None:
    out = _run(["ioreg", "-c", "IOHIDSystem", "-d", "4"])
    m = out and re.search(r'"HIDIdleTime" = (\d+)', out)
    return int(m.group(1)) / 1e9 if m else None


def _windows() -> float | None:
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    # Both are 32-bit millisecond counters; mask handles wrap-around.
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def _linux() -> float | None:
    if shutil.which("xprintidle"):
        out = _run(["xprintidle"])
        if out and out.strip().isdigit():
            return int(out) / 1000
    if shutil.which("gdbus"):
        out = _run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                    "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                    "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"])
        m = out and re.search(r"(\d+)", out)
        if m:
            return int(m.group(1)) / 1000
    return None


def _front_macos() -> str | None:
    asn = _run(["lsappinfo", "front"])
    out = asn and _run(["lsappinfo", "info", "-only", "name", asn.strip()])
    m = out and re.search(r'"LSDisplayName"="([^"]*)"', out)
    return m.group(1) if m else None


def _front_windows() -> str | None:
    import ctypes
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
    # Window titles look like "Doc - App"; the app is usually the last part.
    return buf.value.rsplit(" - ", 1)[-1] or None


def _front_linux() -> str | None:
    if shutil.which("xdotool"):
        out = _run(["xdotool", "getactivewindow", "getwindowclassname"])
        return out.strip() or None if out else None
    return None


def frontmost_app() -> str | None:
    """Name of the app in front ("Zoom", "Code"...), or None if unknown.
    Needs no permissions: lsappinfo on macOS, the window title on Windows,
    xdotool on Linux (X11)."""
    try:
        if sys.platform == "darwin":
            return _front_macos()
        if sys.platform == "win32":
            return _front_windows()
        return _front_linux()
    except Exception:
        return None


def idle_seconds() -> float | None:
    try:
        if sys.platform == "darwin":
            return _macos()
        if sys.platform == "win32":
            return _windows()
        return _linux()
    except Exception:  # never let idle detection break the check-in loop
        return None


if __name__ == "__main__":
    print(f"idle {idle_seconds()} s, front app {frontmost_app()!r}")
