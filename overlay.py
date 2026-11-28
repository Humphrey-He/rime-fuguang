"""
Weasel Anime Skin Overlay Engine v2 (Scheme B)
- Native Win32 per-pixel alpha layered window (UpdateLayeredWindow)
- Zero focus stealing, full mouse click-through, Per-Monitor DPI-aware
- Supports both single-layer themes (Emilia, Chino) and interactive split-layer themes (Mashiro + Q-bounce White Cat)
- 120ms EaseOutCubic fade-in + 4px gentle drop with 220ms continuity grace
- Low-level read-only keyboard event watcher (gated on Weasel visibility)
- Warm polyphonic acoustic audio engine (+-3% pitch/vol jitter, C-major pentatonic flow, cat easter egg, office mute)
- 2s sliding-window CPM 3-stage flow FX (warm pink halo, outer shimmer rim, <=10 sakura petals above text, cat ^ ^ & heart/note bubbles)
- One-click multi-theme switching via tray menu & Rime /skinswi
"""

import ctypes
import ctypes.wintypes as w
import json
import math
import os
import random
import re
import tempfile
import subprocess
import sys
import time
import winreg
from pathlib import Path

import numpy as np
from PIL import Image

from engine.config_safety import (
    MAX_IMAGE_DIMENSION, MAX_SOURCE_IMAGE_PIXELS, MAX_FRAME_PIXELS,
    MAX_CACHED_IMAGE_BYTES, MIN_OVERLAY_SCALE, MAX_OVERLAY_SCALE,
    MAX_BREATHING_STEPS, finite_number as _finite_number,
    validate_overlay_config, validate_asset_plan, validate_image_dimensions,
)

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

SWITCH_REQ_PREFIX = "weasel_skin_switch_request_"
SWITCH_REQ_GLOB = f"{SWITCH_REQ_PREFIX}*.txt"
WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012


def find_rime_user_dir() -> Path:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    result = appdata / "Rime"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Rime\Weasel") as key:
            value, _ = winreg.QueryValueEx(key, "RimeUserDir")
            if value:
                result = Path(value)
    except OSError:
        pass
    return result


RIME_USER_DIR = find_rime_user_dir()
SWITCH_REQ_DIR = RIME_USER_DIR


def drain_switch_requests(directory: Path, allowed_ids: set[str]) -> str | None:
    selected = None
    requests = []
    for path in directory.glob(SWITCH_REQ_GLOB):
        try:
            requests.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    for _mtime, request in sorted(requests, key=lambda item: (item[0], item[1].name)):
        try:
            if request.stat().st_size > 128:
                request.unlink(missing_ok=True)
                continue
            theme_id = request.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            continue
        try:
            request.unlink(missing_ok=True)
        except OSError:
            pass
        if theme_id in allowed_ids and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", theme_id):
            selected = theme_id
    return selected

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.audio_engine import AudioEngine
from engine.flow_tracker import FlowTracker
from engine.fx_engine import FxEngine

# --- Win32 constants ---
LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

GWL_STYLE = -16
GWL_EXSTYLE = -20

HWND_TOPMOST = w.HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

SW_HIDE = 0

ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0
BI_RGB = 0

DWMWA_CLOAKED = 14
MONITOR_DEFAULTTONEAREST = 2

EVENT_OBJECT_DESTROY = 0x8001
EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_HIDE = 0x8003
EVENT_OBJECT_REORDER = 0x8004
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
GW_HWNDPREV = 3
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
LLKHF_INJECTED = 0x00000010

WM_DESTROY = 0x0002
WM_TIMER = 0x0113
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

IDI_APPLICATION = 32512
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_CHECKED = 0x00000008
MF_POPUP = 0x00000010
TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

ID_MENU_TOGGLE = 1001
ID_MENU_ANIM = 1002
ID_MENU_SOUND = 1003
ID_MENU_EASTER = 1004
ID_MENU_FX = 1005
ID_MENU_VOL_LOW = 1011
ID_MENU_VOL_MID = 1012
ID_MENU_VOL_HIGH = 1013
ID_MENU_OPEN_CFG = 1020
ID_MENU_RELOAD = 1021
ID_MENU_EXIT = 1022
ID_MENU_AUTOSTART = 1023
ID_MENU_THEME_BASE = 2000

RUN_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "WeaselSkinStudioOverlay"

TIMER_TICK_ID = 1

# Virtual Key groups
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_OEM_PLUS = 0xBB
VK_OEM_MINUS = 0xBD

PAGE_VKS = {VK_OEM_MINUS, VK_OEM_PLUS, VK_LEFT, VK_RIGHT, VK_UP, VK_DOWN, VK_PRIOR, VK_NEXT, VK_TAB}
COMMIT_VKS = {VK_SPACE, VK_RETURN, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37}

# --- Win32 structs ---
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)
WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", w.DWORD),
        ("scanCode", w.DWORD),
        ("flags", w.DWORD),
        ("time", w.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.UINT),
        ("style", w.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON),
        ("hCursor", w.HANDLE),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
        ("hIconSm", w.HICON),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", w.DWORD),
        ("biWidth", w.LONG),
        ("biHeight", w.LONG),
        ("biPlanes", w.WORD),
        ("biBitCount", w.WORD),
        ("biCompression", w.DWORD),
        ("biSizeImage", w.DWORD),
        ("biXPelsPerMeter", w.LONG),
        ("biYPelsPerMeter", w.LONG),
        ("biClrUsed", w.DWORD),
        ("biClrImportant", w.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", w.DWORD * 3),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("rcMonitor", w.RECT),
        ("rcWork", w.RECT),
        ("dwFlags", w.DWORD),
    ]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", w.DWORD), ("Data2", w.WORD), ("Data3", w.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("hWnd", w.HWND),
        ("uID", w.UINT),
        ("uFlags", w.UINT),
        ("uCallbackMessage", w.UINT),
        ("hIcon", w.HICON),
        ("szTip", w.WCHAR * 128),
        ("dwState", w.DWORD),
        ("dwStateMask", w.DWORD),
        ("szInfo", w.WCHAR * 256),
        ("uTimeout", w.UINT),
        ("szInfoTitle", w.WCHAR * 64),
        ("dwInfoFlags", w.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", w.HICON),
    ]


# --- Bind Win32 APIs ---
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32
dwmapi = ctypes.windll.dwmapi

user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = w.ATOM
user32.CreateWindowExW.argtypes = [
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID,
]
user32.CreateWindowExW.restype = w.HWND
user32.DestroyWindow.argtypes = [w.HWND]
user32.DestroyWindow.restype = w.BOOL
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.ShowWindow.restype = w.BOOL
user32.SetWindowPos.argtypes = [
    w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT
]
user32.SetWindowPos.restype = w.BOOL
user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.GetWindowRect.restype = w.BOOL
user32.IsWindow.argtypes = [w.HWND]
user32.IsWindow.restype = w.BOOL
user32.IsWindowVisible.argtypes = [w.HWND]
user32.IsWindowVisible.restype = w.BOOL
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowTextLengthW.argtypes = [w.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = w.LONG
user32.GetWindow.argtypes = [w.HWND, w.UINT]
user32.GetWindow.restype = w.HWND
user32.EnumWindows.argtypes = [WNDENUMPROC, w.LPARAM]
user32.EnumWindows.restype = w.BOOL
user32.SetWinEventHook.argtypes = [
    w.DWORD, w.DWORD, w.HMODULE, WINEVENTPROC, w.DWORD, w.DWORD, w.DWORD
]
user32.SetWinEventHook.restype = w.HANDLE
user32.UnhookWinEvent.argtypes = [w.HANDLE]
user32.UnhookWinEvent.restype = w.BOOL
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]
user32.SetWindowsHookExW.restype = w.HANDLE
user32.UnhookWindowsHookEx.argtypes = [w.HANDLE]
user32.UnhookWindowsHookEx.restype = w.BOOL
user32.CallNextHookEx.argtypes = [w.HANDLE, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UpdateLayeredWindow.argtypes = [
    w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE),
    w.HDC, ctypes.POINTER(w.POINT), w.COLORREF,
    ctypes.POINTER(BLENDFUNCTION), w.DWORD,
]
user32.UpdateLayeredWindow.restype = w.BOOL
user32.GetDC.argtypes = [w.HWND]
user32.GetDC.restype = w.HDC
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.SetTimer.argtypes = [w.HWND, ULONG_PTR, w.UINT, ctypes.c_void_p]
user32.SetTimer.restype = ULONG_PTR
user32.KillTimer.argtypes = [w.HWND, ULONG_PTR]
user32.KillTimer.restype = w.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
user32.GetMessageW.restype = w.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(w.MSG)]
user32.TranslateMessage.restype = w.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.LoadIconW.argtypes = [w.HINSTANCE, w.LPCWSTR]
user32.LoadIconW.restype = w.HICON
user32.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
user32.LoadImageW.restype = w.HANDLE
user32.DestroyIcon.argtypes = [w.HICON]
user32.DestroyIcon.restype = w.BOOL
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = w.HMENU
user32.AppendMenuW.argtypes = [w.HMENU, w.UINT, ULONG_PTR, w.LPCWSTR]
user32.AppendMenuW.restype = w.BOOL
user32.TrackPopupMenu.argtypes = [
    w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, ctypes.c_void_p
]
user32.TrackPopupMenu.restype = w.BOOL
user32.DestroyMenu.argtypes = [w.HMENU]
user32.DestroyMenu.restype = w.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
user32.GetCursorPos.restype = w.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.SetForegroundWindow.restype = w.BOOL
user32.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
user32.MonitorFromPoint.restype = w.HMONITOR
user32.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = w.BOOL

gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.DeleteDC.argtypes = [w.HDC]
gdi32.DeleteDC.restype = w.BOOL
gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
gdi32.DeleteObject.restype = w.BOOL
gdi32.CreateDIBSection.argtypes = [
    w.HDC, ctypes.POINTER(BITMAPINFO), w.UINT,
    ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD,
]
gdi32.CreateDIBSection.restype = w.HBITMAP

kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HMODULE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
kernel32.CreateMutexW.restype = w.HANDLE
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = w.DWORD
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.CloseHandle.restype = w.BOOL

shell32.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = w.BOOL
dwmapi.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long


def enable_dpi_awareness():
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = w.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


class ReusableDIB:
    """Reusable 32-bit top-down DIB buffer to avoid per-frame GDI allocations."""

    def __init__(self):
        self.hbmp: w.HBITMAP | None = None
        self.bits_ptr = 0
        self.width = 0
        self.height = 0

    def ensure(self, width: int, height: int):
        if self.hbmp and self.width == width and self.height == height:
            return
        self.release()
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        ptr = ctypes.c_void_p()
        hdc = user32.GetDC(None)
        hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(ptr), None, 0)
        user32.ReleaseDC(None, hdc)
        if not hbmp:
            raise RuntimeError("CreateDIBSection failed")
        self.hbmp = hbmp
        self.bits_ptr = ptr.value
        self.width = width
        self.height = height

    def upload_pil_rgba(self, img: Image.Image):
        w0, h0 = img.size
        self.ensure(w0, h0)
        rgba = np.asarray(img, dtype=np.uint8)
        a = rgba[:, :, 3:4].astype(np.uint16)
        rgb = ((rgba[:, :, :3].astype(np.uint16) * a + 127) // 255).astype(np.uint8)
        bgra = np.empty((h0, w0, 4), dtype=np.uint8)
        bgra[:, :, 0] = rgb[:, :, 2]
        bgra[:, :, 1] = rgb[:, :, 1]
        bgra[:, :, 2] = rgb[:, :, 0]
        bgra[:, :, 3] = rgba[:, :, 3]
        raw = np.ascontiguousarray(bgra).tobytes()
        ctypes.memmove(self.bits_ptr, raw, len(raw))

    def release(self):
        if self.hbmp:
            gdi32.DeleteObject(self.hbmp)
            self.hbmp = None
            self.bits_ptr = 0
            self.width = 0
            self.height = 0


def apply_breathing_pil(img: Image.Image, phase: float, scale_y_amp: float, shift_y_px: float, pad_top: int) -> Image.Image:
    w0, h0 = img.size
    canvas_h = h0 + pad_top
    s = 0.5 * (1.0 - math.cos(phase))
    sy = 1.0 + scale_y_amp * s
    dy = shift_y_px * s
    new_h = max(1, int(round(h0 * sy)))
    resized = img.resize((w0, new_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (w0, canvas_h), (0, 0, 0, 0))
    paste_y = int(round(canvas_h - new_h - dy * 0.35))
    canvas.alpha_composite(resized, dest=(0, max(0, paste_y)))
    return canvas


class ThemeAssets:
    """Pre-scaled PIL sprite sets for both single-layer and split-layer (Girl + Cat) themes."""

    def __init__(self):
        self.layered = False
        self.full_w = 0
        self.full_h = 0
        self.pad_top = 0

        # Single-layer breathing frames: state -> [PIL.Image]
        self.single_frames: dict[str, list[Image.Image]] = {}

        # Split-layer (Girl + independent interactive Cat)
        self.girl_frames: dict[str, list[Image.Image]] = {}
        self.cat_base: dict[str, Image.Image] = {}
        self.cat_rel_x = 0
        self.cat_rel_y = 0

        # Corner / edge static decorations slot
        self.decorations: list[dict] = []
        self.cached_image_bytes = 0

    def _reserve_image(self, width: int, height: int):
        validate_image_dimensions(width, height)
        pixels = width * height
        image_bytes = pixels * 4
        if self.cached_image_bytes + image_bytes > MAX_CACHED_IMAGE_BYTES:
            raise ValueError(f"Theme image cache exceeds {MAX_CACHED_IMAGE_BYTES // (1024 * 1024)} MiB")
        self.cached_image_bytes += image_bytes

    def load(self, cfg: dict):
        validate_overlay_config(cfg)
        validate_asset_plan(cfg, BASE_DIR)
        self.single_frames.clear()
        self.girl_frames.clear()
        self.cat_base.clear()
        self.decorations.clear()
        self.cached_image_bytes = 0

        scale = float(cfg.get("scale", 0.50))
        anim_cfg = cfg.get("animation", {})
        breath_cfg = anim_cfg.get("breathing", {})
        breath_on = bool(anim_cfg.get("enabled", True) and breath_cfg.get("enabled", True))
        steps = max(4, int(breath_cfg.get("steps", 24))) if breath_on else 1
        sy_amp = float(breath_cfg.get("scale_y_amp", 0.015))
        dy_px = float(breath_cfg.get("shift_y_px", 1.5))

        layers_cfg = cfg.get("layers", {})
        meta_path = BASE_DIR / layers_cfg.get("meta", "") if layers_cfg.get("enabled") else None

        if layers_cfg.get("enabled") and meta_path and meta_path.is_file():
            self.layered = True
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.full_w = max(16, int(round(meta["full_size"][0] * scale)))
            self.full_h = max(16, int(round(meta["full_size"][1] * scale)))
            if self.full_w > MAX_IMAGE_DIMENSION or self.full_h > MAX_IMAGE_DIMENSION:
                raise ValueError("Layer metadata exceeds the supported image dimensions")
            self.cat_rel_x = int(round(meta["cat_rel_to_girl"][0] * scale))
            self.cat_rel_y = int(round(meta["cat_rel_to_girl"][1] * scale))

            def load_img(rel: str) -> Image.Image:
                path = BASE_DIR / rel
                with Image.open(path) as source:
                    if source.width > MAX_IMAGE_DIMENSION or source.height > MAX_IMAGE_DIMENSION or source.width * source.height > MAX_SOURCE_IMAGE_PIXELS:
                        raise ValueError(f"Source image exceeds limits: {path}")
                    size = (max(8, int(round(source.width * scale))), max(8, int(round(source.height * scale))))
                    self._reserve_image(*size)
                    return source.convert("RGBA").resize(size, Image.Resampling.LANCZOS)

            g_open = load_img(layers_cfg["girl_open"])
            g_half = load_img(layers_cfg["girl_half"])
            g_closed = load_img(layers_cfg["girl_closed"])
            self.pad_top = int(math.ceil(g_open.height * sy_amp + dy_px + 4)) if breath_on else 0

            for st, im in [("open", g_open), ("half", g_half), ("closed", g_closed)]:
                frames = []
                for i in range(steps):
                    if breath_on:
                        self._reserve_image(im.width, im.height + self.pad_top)
                        frame = apply_breathing_pil(im, (2.0 * math.pi * i) / steps, sy_amp, dy_px, self.pad_top)
                    else:
                        frame = im
                    frames.append(frame)
                self.girl_frames[st] = frames

            self.cat_base["open"] = load_img(layers_cfg["cat_open"])
            self.cat_base["happy"] = load_img(layers_cfg["cat_happy"])
            self.cat_base["ear"] = load_img(layers_cfg["cat_ear"])
            self.full_h += self.pad_top
        else:
            self.layered = False
            frames_cfg = cfg.get("frames", {})
            fb = BASE_DIR / frames_cfg.get("fallback_static", "assets/mashiro_cutout.png")

            def load_single(k: str) -> Image.Image:
                p = BASE_DIR / frames_cfg.get(k, "")
                if not p.is_file():
                    p = fb
                with Image.open(p) as source:
                    if source.width > MAX_IMAGE_DIMENSION or source.height > MAX_IMAGE_DIMENSION or source.width * source.height > MAX_SOURCE_IMAGE_PIXELS:
                        raise ValueError(f"Source image exceeds limits: {p}")
                    size = (max(16, int(round(source.width * scale))), max(16, int(round(source.height * scale))))
                    self._reserve_image(*size)
                    return source.convert("RGBA").resize(size, Image.Resampling.LANCZOS)

            s_open = load_single("open")
            s_half = load_single("half")
            s_closed = load_single("closed")
            self.pad_top = int(math.ceil(s_open.height * sy_amp + dy_px + 4)) if breath_on else 0
            for st, im in [("open", s_open), ("half", s_half), ("closed", s_closed)]:
                frames = []
                for i in range(steps):
                    if breath_on:
                        self._reserve_image(im.width, im.height + self.pad_top)
                        frame = apply_breathing_pil(im, (2.0 * math.pi * i) / steps, sy_amp, dy_px, self.pad_top)
                    else:
                        frame = im
                    frames.append(frame)
                self.single_frames[st] = frames
            self.full_w, self.full_h = self.single_frames["open"][0].size

        if self.full_w * self.full_h > MAX_FRAME_PIXELS:
            raise ValueError(f"Overlay canvas exceeds {MAX_FRAME_PIXELS} pixels: {self.full_w}x{self.full_h}")

        # Load corner/edge decoration stickers if declared in theme.json
        for d_item in cfg.get("decorations", []):
            img_rel = d_item.get("image", "")
            p = BASE_DIR / img_rel
            if not img_rel or not p.is_file():
                continue
            d_scale = _finite_number(d_item.get("scale", 1.0), "decoration.scale", 0.05, 3.0)
            d_op = _finite_number(d_item.get("opacity", 1.0), "decoration.opacity", 0.0, 1.0)
            with Image.open(p) as source:
                if source.width > MAX_IMAGE_DIMENSION or source.height > MAX_IMAGE_DIMENSION or source.width * source.height > MAX_SOURCE_IMAGE_PIXELS:
                    raise ValueError(f"Source image exceeds limits: {p}")
                size = (max(4, int(round(source.width * d_scale))), max(4, int(round(source.height * d_scale))))
                self._reserve_image(*size)
                im = source.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
            if d_op < 0.99:
                im = im.copy()
                im.putalpha(im.getchannel("A").point(lambda v: int(v * d_op)))
            self.decorations.append(
                {
                    "img": im,
                    "anchor": str(d_item.get("anchor", "top_left")),
                    "ox": int(d_item.get("offset_x", 0)),
                    "oy": int(d_item.get("offset_y", 0)),
                }
            )


class WeaselOverlayApp:
    def __init__(self, debug: bool = False):
        self.debug = debug
        self.cfg = {}
        self.cfg_mtime: int | None = None
        self.cfg_failed_mtime: int | None = None

        self.assets = ThemeAssets()
        self.dib = ReusableDIB()
        self.audio = AudioEngine(BASE_DIR)
        self.flow = FlowTracker()
        self.fx = FxEngine()

        self.hwnd: w.HWND | None = None
        self.target_hwnd: w.HWND | None = None
        self.target_rect: tuple[int, int, int, int] | None = None
        self.visible = False
        self.weasel_visible = False
        self.last_hide_ts = 0.0
        self.fade_start_ts = 0.0

        self.enabled = True
        self.anim_enabled = True

        self.start_time = time.perf_counter()
        self.last_tick_ts = self.start_time

        # Typing session state
        self.session_key_count = 0

        # Girl blink state machine
        self.blink_phase = "idle"
        self.next_blink_time = self.start_time + random.uniform(3.5, 5.5)
        self.blink_step_end = 0.0
        self.pending_double_blink = False

        # Independent White Cat interactive state
        self.cat_bounce_age = 99.0
        self.cat_bounce_dur = 0.145
        self.cat_happy_until = 0.0
        self.cat_ear_until = 0.0
        self.cat_pause_until = 0.0
        self.next_cat_ear_time = self.start_time + random.uniform(4.2, 8.0)

        # Last computed geometry for particle spawning
        self._last_pill_spawn = (100.0, 140.0)
        self._last_card_span = (30.0, 520.0, 140.0)
        self._last_pet_top: tuple[float, float] | None = None
        self._last_pet_center: tuple[float, float] | None = None
        self._last_steam_origin: tuple[float, float] | None = None

        # Keep ctypes callbacks alive
        self._wndproc = WNDPROC(self._on_wndproc)
        self._winevent_cb = WINEVENTPROC(self._on_win_event)
        self._kb_cb = HOOKPROC(self._on_kb_hook)
        self._hooks: list[w.HANDLE] = []
        self._kb_hook: w.HANDLE | None = None
        self._tray_added = False
        self._custom_hicon: w.HICON | None = None
        self._cleaned = False
        self._mutex: w.HANDLE | None = None
        self._suspended = False
        self._switch_process = None
        self._switch_log = None
        self._switch_log_path: Path | None = None
        self._queued_theme: str | None = None
        self._switch_theme_id: str | None = None
        self._last_heartbeat = 0.0

        self.load_config(force=True)

    def log(self, msg: str):
        if self.debug:
            print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

    def load_config(self, force: bool = False):
        try:
            mtime = CONFIG_PATH.stat().st_mtime_ns
        except OSError:
            return
        if not force and mtime in (self.cfg_mtime, self.cfg_failed_mtime):
            return
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                new_cfg = json.load(f)
            validate_overlay_config(new_cfg)
            audio_cfg = new_cfg.get("audio", {})
            fx_cfg = new_cfg.get("fx", {})
            if not isinstance(audio_cfg, dict) or not isinstance(fx_cfg, dict):
                raise ValueError("audio and fx must be objects")
            sound_dir = audio_cfg.get("sound_dir")
            if sound_dir is not None and not isinstance(sound_dir, str):
                raise ValueError("audio.sound_dir must be a string or null")
            volume = _finite_number(audio_cfg.get("master_volume", 0.65), "audio.master_volume", 0.0, 1.0)

            new_assets = ThemeAssets()
            new_assets.load(new_cfg)
            new_fx = FxEngine()
            new_fx.configure(fx_cfg)
            new_enabled = bool(new_cfg.get("enabled", True))
            new_anim_enabled = bool(new_cfg.get("animation", {}).get("enabled", True))

            self.audio.load_pack(sound_dir)
            if force:
                self.audio.enabled = bool(audio_cfg.get("enabled", True))
                self.audio.easter_egg_enabled = bool(audio_cfg.get("easter_egg_enabled", True))
                self.audio.master_volume = volume

            new_fx.enabled = bool(fx_cfg.get("enabled", new_assets.layered))
            self.cfg = new_cfg
            self.cfg_mtime = mtime
            self.cfg_failed_mtime = None
            self.enabled = new_enabled
            self.anim_enabled = new_anim_enabled
            self.assets = new_assets
            self.fx = new_fx
            self.log(f"Loaded config theme={self.cfg.get('theme_id')} layered={self.assets.layered} fx={self.fx.enabled} decor={len(self.assets.decorations)} audio={bool(self.audio.samples)}")
        except Exception as e:
            self.cfg_failed_mtime = mtime
            self.log(f"Config reload rejected; keeping previous config: {e}")

    def _on_kb_hook(self, nCode, wParam, lParam):
        if self._suspended:
            return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)
        if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
            try:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED):
                    vk = int(kb.vkCode)
                    # Global office-safe mute hotkey: Ctrl + Alt + M
                    if vk == 0x4D:
                        ctrl_down = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
                        alt_down = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
                        if ctrl_down and alt_down:
                            self.audio.enabled = not self.audio.enabled
                            self.log(f"Global mute hotkey Ctrl+Alt+M -> audio.enabled={self.audio.enabled}")
                            return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

                    now = time.perf_counter()
                    # Gate strictly on Weasel visibility (or 140ms grace right on commit close)
                    active_ime = self.weasel_visible or (now - self.last_hide_ts) < 0.14
                    if active_ime and self.enabled:
                        self._handle_ime_key(vk, now)
            except Exception:
                pass
        return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

    def _handle_ime_key(self, vk: int, now: float):
        if 0x41 <= vk <= 0x5A:  # A-Z
            if not self.flow.record_key(vk, now):
                return
            self.session_key_count += 1
            self.cat_bounce_age = 0.0  # Pet Q-bounce nod or zero-gravity float-hop!
            self.audio.play_key(self.flow.stage)
            cl, cr, ct = self._last_card_span
            self.fx.on_key_in_flow(self.flow.stage, cl, cr, ct, self._last_pet_top, self._last_steam_origin)
            self.fx.trigger_pet_sparkle(self._last_pet_center)
        elif vk == VK_BACK:
            self.flow.record_backspace(now)
            self.session_key_count = max(0, self.session_key_count - 1)
            self.audio.play_backspace()
        elif vk in COMMIT_VKS:
            is_long = self.session_key_count >= 10
            self.session_key_count = 0
            self.audio.play_commit(is_long_sentence=is_long)
            self.cat_happy_until = now + 0.35
            self.cat_pause_until = now + 0.24
            px, py = self._last_pill_spawn
            self.fx.trigger_commit_burst(px, py, self._last_steam_origin)
            self.fx.trigger_magic_ring(self._last_pet_center)
        elif vk in PAGE_VKS:
            self.audio.play_page()
            self.fx.trigger_select_pulse()

    def is_weasel_panel(self, hwnd: int) -> bool:
        if not hwnd or hwnd == self.hwnd:
            return False
        if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
            return False
        cloaked = w.DWORD(0)
        if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
            if cloaked.value != 0:
                return False
        cls_buf = ctypes.create_unicode_buffer(128)
        if user32.GetClassNameW(hwnd, cls_buf, 128) <= 0:
            return False
        prefix = self.cfg.get("window_detection", {}).get("class_prefix", "ATL:")
        if not cls_buf.value.startswith(prefix):
            return False
        if user32.GetWindowTextLengthW(hwnd) != 0:
            return False
        style = user32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
        if not (style & WS_POPUP):
            return False
        if not ((ex_style & WS_EX_TOOLWINDOW) and (ex_style & WS_EX_NOACTIVATE)):
            return False
        rect = w.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False
        rw, rh = rect.right - rect.left, rect.bottom - rect.top
        det = self.cfg.get("window_detection", {})
        return (det.get("min_width", 60) <= rw <= det.get("max_width", 2400)) and (
            det.get("min_height", 24) <= rh <= det.get("max_height", 800)
        )

    def scan_for_weasel(self):
        found = [None, None]

        def cb(hwnd, _lp):
            if self.is_weasel_panel(hwnd):
                r = w.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    found[0] = hwnd
                    found[1] = (r.left, r.top, r.right, r.bottom)
                    return False
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        return found[0], found[1]

    def get_current_eye_state(self, now: float) -> str:
        anim_cfg = self.cfg.get("animation", {})
        blink_cfg = anim_cfg.get("blinking", {})
        if not (self.anim_enabled and blink_cfg.get("enabled", True)):
            return "open"
        half_s = float(blink_cfg.get("half_ms", 45)) / 1000.0
        closed_s = float(blink_cfg.get("closed_ms", 95)) / 1000.0
        if self.blink_phase == "idle":
            if now >= self.next_blink_time:
                self.blink_phase = "closing"
                self.blink_step_end = now + half_s
                self.pending_double_blink = random.random() < float(blink_cfg.get("double_blink_prob", 0.20))
                return "half"
            return "open"
        if self.blink_phase == "closing":
            if now >= self.blink_step_end:
                self.blink_phase = "closed"
                self.blink_step_end = now + closed_s
                return "closed"
            return "half"
        if self.blink_phase == "closed":
            if now >= self.blink_step_end:
                self.blink_phase = "opening"
                self.blink_step_end = now + half_s
                return "half"
            return "closed"
        if self.blink_phase == "opening":
            if now >= self.blink_step_end:
                if self.pending_double_blink:
                    self.pending_double_blink = False
                    self.blink_phase = "double_gap"
                    self.blink_step_end = now + 0.11
                else:
                    self.blink_phase = "idle"
                    self.next_blink_time = now + random.uniform(
                        float(blink_cfg.get("min_interval_sec", 4.0)),
                        float(blink_cfg.get("max_interval_sec", 6.2)),
                    )
                return "open"
            return "half"
        if self.blink_phase == "double_gap":
            if now >= self.blink_step_end:
                self.blink_phase = "closing"
                self.blink_step_end = now + half_s
                return "half"
            return "open"
        return "open"

    def _compose_and_present(self, target_rect: tuple[int, int, int, int], now: float, dt: float, force_zorder: bool = False):
        if not self.hwnd:
            return
        left, top, right, bottom = target_rect
        rw, rh = right - left, bottom - top
        sw, sh = self.assets.full_w, self.assets.full_h
        if sw <= 0 or sh <= 0:
            return

        ox = int(self.cfg.get("offset_x", -16))
        oy = int(self.cfg.get("offset_y", 48))
        shadow_pad = int(self.cfg.get("weasel_shadow_pad", 12))

        # 120ms EaseOutCubic fade-in + 4px gentle downward settle
        fade_ms = float(self.cfg.get("fade_in_ms", 120))
        drop_px = float(self.cfg.get("fade_drop_px", 4))
        if fade_ms > 1.0 and self.fade_start_ts > 0.0:
            u = min(1.0, max(0.0, (now - self.fade_start_ts) * 1000.0 / fade_ms))
            ease = 1.0 - (1.0 - u) ** 3
        else:
            ease = 1.0
        alpha_byte = int(round(int(self.cfg.get("opacity", 255)) * ease))
        drop_dy = int(round(-drop_px * (1.0 - ease)))

        use_full_canvas = self.assets.layered or self.fx.enabled or bool(self.assets.decorations)
        if use_full_canvas:
            # Expanded transparent click-through canvas covering full card + top stage + left decor margin
            pad_lr = 38
            top_extra = max(sh - oy + 44, 125)
            pad_bot = 22
            canvas_w = max(rw + pad_lr * 2, sw + pad_lr * 2)
            canvas_h = top_extra + rh + pad_bot
            try:
                validate_image_dimensions(canvas_w, canvas_h)
            except ValueError as error:
                self.log(f"Skipping oversized candidate canvas: {error}")
                self.hide_overlay(now)
                return

            win_x = left - pad_lr
            win_y = top - top_extra + drop_dy

            # Visible card border inside canvas (accounting for Weasel transparent shadow margin)
            card_l = pad_lr + shadow_pad
            card_t = top_extra + shadow_pad
            card_r = pad_lr + rw - shadow_pad
            card_b = top_extra + rh - shadow_pad

            # Adapt 1st-candidate pill box to single-layer vs double-layer card (inline_preedit: false -> taller 2-row card)
            vis_h = card_b - card_t
            if vis_h >= 72:
                # Double-layer card: Row 1 is preedit, Row 2 (bottom ~42px) holds candidate pills!
                pill_box = (card_l + 14, card_b - 44, min(card_r - 20, card_l + 126), card_b - 8)
            else:
                pill_box = (card_l + 12, card_t + 8, min(card_r - 20, card_l + 122), card_b - 8)

            self._last_pill_spawn = ((pill_box[0] + pill_box[2]) * 0.5, float(pill_box[1]))
            self._last_card_span = (float(card_l), float(card_r), float(card_t))

            # Character top-left inside canvas (anchored to right edge of target_rect)
            char_x = pad_lr + rw - sw + ox
            char_y = top_extra - sh + oy

            cat_top_center = None
            if self.assets.layered and "open" in self.assets.cat_base:
                cb = self.assets.cat_base["open"]
                cat_top_center = (
                    float(char_x + self.assets.cat_rel_x + cb.width * 0.5),
                    float(char_y + self.assets.pad_top + self.assets.cat_rel_y),
                )

            steam_origin = None
            fx_cfg = self.cfg.get("fx", {})
            if "steam_anchor_rel" in fx_cfg:
                scale = float(self.cfg.get("scale", 0.50))
                srx, sry = fx_cfg["steam_anchor_rel"]
                steam_origin = (
                    float(char_x + srx * scale),
                    float(char_y + self.assets.pad_top + sry * scale),
                )

            self._last_pet_top = cat_top_center
            self._last_steam_origin = steam_origin

            # Tick particles & pet bounce
            self.fx.tick(dt, self.flow.stage, float(card_l), float(card_r), float(card_t), cat_top_center, steam_origin)
            if self.cat_bounce_age < self.cat_bounce_dur:
                self.cat_bounce_age += dt

            canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

            # 1. Stage 2/3 warm halo behind character & pet
            self.fx.render_background_fx(canvas, self.flow.stage2_alpha, (char_x + sw // 2, char_y + sh // 2))

            # 1b. Render static corner/edge decoration stickers (e.g. top-left blossom, frost crystal, cafe bunny)
            for dec in self.assets.decorations:
                dim = dec["img"]
                anc = dec["anchor"]
                if anc == "bottom_left":
                    dx, dy = card_l + dec["ox"], card_b - dim.height + dec["oy"]
                elif anc == "left_center":
                    dx, dy = card_l + dec["ox"], (card_t + card_b - dim.height) // 2 + dec["oy"]
                elif anc == "top_right":
                    dx, dy = card_r - dim.width + dec["ox"], card_t + dec["oy"]
                elif anc == "bottom_right":
                    dx, dy = card_r - dim.width + dec["ox"], card_b - dim.height + dec["oy"]
                else:  # top_left
                    dx, dy = card_l + dec["ox"], card_t + dec["oy"]
                self._safe_composite(canvas, dim, dx, dy)

            # 2. Render Girl + Independent Pet (or single-layer sprite)
            eye_state = self.get_current_eye_state(now)
            breath_cfg = self.cfg.get("animation", {}).get("breathing", {})
            period = max(1.0, float(breath_cfg.get("period_sec", 4.2)))

            if self.assets.layered:
                g_list = self.assets.girl_frames.get(eye_state) or self.assets.girl_frames["open"]
                g_idx = int(((now - self.start_time) % period) / period * len(g_list)) % len(g_list) if self.anim_enabled else 0
                g_im = g_list[g_idx]
                self._safe_composite(canvas, g_im, char_x, char_y)

                # Independent Pet: idle mochi breathing + ear twitch + keypress Q-bounce + Stage 3 happy ^ ^
                if now >= self.next_cat_ear_time:
                    self.cat_ear_until = now + 0.22
                    self.next_cat_ear_time = now + random.uniform(4.5, 8.5)

                if self.flow.stage >= 3 or now < self.cat_happy_until:
                    cat_im = self.assets.cat_base["happy"]
                elif now < self.cat_ear_until:
                    cat_im = self.assets.cat_base["ear"]
                else:
                    cat_im = self.assets.cat_base["open"]

                layers_cfg = self.cfg.get("layers", {})
                pet_motion = str(layers_cfg.get("pet_motion", "squash"))
                cw0, ch0 = cat_im.size

                if pet_motion == "float":
                    # Zero-gravity spirit hover (Puck): smooth sinusoidal vertical float + upward tap-hop!
                    float_period = max(0.8, float(layers_cfg.get("pet_float_period", 2.5)))
                    float_amp = float(layers_cfg.get("pet_float_amp", 3.5))
                    hop_px = float(layers_cfg.get("pet_hop_px", 3.0))
                    # Brief serene hover pause right on commit magic ring
                    t_eff = self.cat_pause_until - 0.24 if now < self.cat_pause_until else now
                    hover_dy = math.sin(2.0 * math.pi * ((t_eff - self.start_time) / float_period)) * float_amp
                    hop_dy = 0.0
                    if self.cat_bounce_age < self.cat_bounce_dur:
                        bu = self.cat_bounce_age / self.cat_bounce_dur
                        hop_dy = -hop_px * math.sin(math.pi * bu) * math.exp(-bu * 0.9)
                    cat_draw = cat_im
                    cat_x = char_x + self.assets.cat_rel_x
                    cat_y = int(round(char_y + self.assets.pad_top + self.assets.cat_rel_y + hover_dy + hop_dy))
                    pet_center_now = (float(cat_x + cw0 * 0.5), float(cat_y + ch0 * 0.45))
                else:
                    pet_breath_amp = float(layers_cfg.get("pet_breath_amp", 0.018))
                    pet_squash_amp = float(layers_cfg.get("pet_bounce_squash", 0.055))
                    b_phase = 2.0 * math.pi * (((now - self.start_time) % period) / period)
                    sy = 1.0 + pet_breath_amp * 0.5 * (1.0 - math.cos(b_phase + 0.6))
                    sx = 1.0
                    if self.cat_bounce_age < self.cat_bounce_dur:
                        bu = self.cat_bounce_age / self.cat_bounce_dur
                        sq = math.sin(math.pi * bu) * math.exp(-bu * 1.35)
                        sy *= (1.0 - pet_squash_amp * sq)
                        sx *= (1.0 + pet_squash_amp * 0.68 * sq)

                    ncw = max(8, int(round(cw0 * sx)))
                    nch = max(8, int(round(ch0 * sy)))
                    validate_image_dimensions(ncw, nch)
                    cat_draw = cat_im.resize((ncw, nch), Image.Resampling.BILINEAR) if (ncw != cw0 or nch != ch0) else cat_im
                    cat_x = char_x + self.assets.cat_rel_x - (ncw - cw0) // 2
                    cat_y = char_y + self.assets.pad_top + self.assets.cat_rel_y + (ch0 - nch)
                    pet_center_now = (float(cat_x + ncw * 0.5), float(cat_y + nch * 0.5))

                self._last_pet_center = pet_center_now
                self._safe_composite(canvas, cat_draw, cat_x, cat_y)
            else:
                pet_center_now = None
                s_list = self.assets.single_frames.get(eye_state) or self.assets.single_frames["open"]
                s_idx = int(((now - self.start_time) % period) / period * len(s_list)) % len(s_list) if self.anim_enabled else 0
                self._safe_composite(canvas, s_list[s_idx], char_x, char_y)

            glint_pos = None
            if "glint_anchor_rel" in fx_cfg:
                scale = float(self.cfg.get("scale", 0.50))
                grx, gry = fx_cfg["glint_anchor_rel"]
                glint_pos = (float(char_x + grx * scale), float(char_y + self.assets.pad_top + gry * scale))

            # 3. Foreground FX (outer shimmer border, 1st-pill pulse, storybook flow badge, Puck spirits, particles)
            badge_pos = (max(card_l + 90, char_x - 36), max(8, char_y + 12))
            self.fx.render_foreground_fx(
                canvas, now, self.flow.stage2_alpha, self.flow.stage3_alpha,
                self.flow.cpm, (card_l, card_t, card_r, card_b), pill_box,
                badge_pos=badge_pos, pet_center=pet_center_now, glint_pos=glint_pos,
            )
        else:
            # Compact single-layer mode (Emilia / Chino when FX off)
            win_x = right - sw + ox
            win_y = top - sh + oy + drop_dy
            eye_state = self.get_current_eye_state(now)
            breath_cfg = self.cfg.get("animation", {}).get("breathing", {})
            period = max(1.0, float(breath_cfg.get("period_sec", 3.8)))
            s_list = self.assets.single_frames.get(eye_state) or self.assets.single_frames["open"]
            s_idx = int(((now - self.start_time) % period) / period * len(s_list)) % len(s_list) if self.anim_enabled else 0
            canvas = s_list[s_idx]

        # Clamp gently to monitor bounds
        if self.cfg.get("clamp_to_screen", True):
            pt = w.POINT((left + right) // 2, (top + bottom) // 2)
            hmon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                wr = mi.rcMonitor
                win_x = max(wr.left - 30, min(win_x, wr.right - canvas.width + 30))
                win_y = max(wr.top - 10, min(win_y, wr.bottom - canvas.height + 20))

        self.dib.upload_pil_rgba(canvas)
        hdc_screen = user32.GetDC(None)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        old_obj = gdi32.SelectObject(hdc_mem, self.dib.hbmp)

        pt_dst = w.POINT(win_x, win_y)
        pt_src = w.POINT(0, 0)
        sz = w.SIZE(self.dib.width, self.dib.height)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, alpha_byte, AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(
            self.hwnd, hdc_screen, ctypes.byref(pt_dst), ctypes.byref(sz),
            hdc_mem, ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA
        )
        gdi32.SelectObject(hdc_mem, old_obj)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None, hdc_screen)

        if not self.visible:
            user32.SetWindowPos(
                self.hwnd, HWND_TOPMOST, win_x, win_y, self.dib.width, self.dib.height,
                SWP_NOACTIVATE | SWP_SHOWWINDOW
            )
            self.visible = True
        elif force_zorder or not self._is_above_target():
            # Keep overlay strictly ABOVE WeaselPanel even when Weasel re-asserts HWND_TOPMOST on each keystroke!
            user32.SetWindowPos(
                self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE
            )

    def _is_above_target(self) -> bool:
        """Return True iff self.hwnd is strictly higher in Z-order than self.target_hwnd."""
        if not self.hwnd or not self.target_hwnd:
            return True
        cur = user32.GetWindow(self.target_hwnd, GW_HWNDPREV)
        steps = 0
        while cur and steps < 24:
            if cur == self.hwnd:
                return True
            cur = user32.GetWindow(cur, GW_HWNDPREV)
            steps += 1
        return False

    @staticmethod
    def _safe_composite(canvas: Image.Image, sprite: Image.Image, x: int, y: int):
        cw, ch = canvas.size
        sw, sh = sprite.size
        if x + sw <= 0 or y + sh <= 0 or x >= cw or y >= ch:
            return
        sx0, sy0 = max(0, -x), max(0, -y)
        sx1, sy1 = min(sw, cw - x), min(sh, ch - y)
        if sx1 > sx0 and sy1 > sy0:
            crop = sprite if (sx0 == 0 and sy0 == 0 and sx1 == sw and sy1 == sh) else sprite.crop((sx0, sy0, sx1, sy1))
            canvas.alpha_composite(crop, (max(0, x), max(0, y)))

    def hide_overlay(self, now: float):
        if self.visible and self.hwnd:
            user32.ShowWindow(self.hwnd, SW_HIDE)
            self.visible = False
        if self.weasel_visible:
            self.weasel_visible = False
            self.last_hide_ts = now

    def _on_weasel_appeared(self, now: float):
        grace_s = float(self.cfg.get("continuity_grace_ms", 220)) / 1000.0
        idle_gap = now - self.last_hide_ts if self.last_hide_ts > 0.0 else 999.0
        if idle_gap > grace_s:
            self.fade_start_ts = now
        if idle_gap >= 45.0:
            self.audio.maybe_play_wake_easter_egg()
        self.weasel_visible = True

    def sync_to_target(self, now: float, dt: float, force_zorder: bool = False):
        if not self.enabled:
            self.hide_overlay(now)
            return

        if self.target_hwnd and self.is_weasel_panel(self.target_hwnd):
            r = w.RECT()
            if user32.GetWindowRect(self.target_hwnd, ctypes.byref(r)):
                self.target_rect = (r.left, r.top, r.right, r.bottom)
            else:
                self.target_hwnd = None
                self.target_rect = None
        else:
            self.target_hwnd, self.target_rect = self.scan_for_weasel()

        if self.target_hwnd and self.target_rect:
            was_vis = self.weasel_visible
            if not was_vis:
                self._on_weasel_appeared(now)
            self._compose_and_present(self.target_rect, now, dt, force_zorder=force_zorder or (not was_vis))
        else:
            self.hide_overlay(now)

    def _on_win_event(self, _hook, event, hwnd, id_obj, id_child, _thread, _time):
        if id_obj != 0 or id_child != 0 or not self.enabled or self._suspended:
            return
        now = time.perf_counter()
        if event in (EVENT_OBJECT_SHOW, EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_REORDER):
            if hwnd == self.target_hwnd or self.is_weasel_panel(hwnd):
                r = w.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    is_new = (hwnd != self.target_hwnd) or (not self.weasel_visible)
                    self.target_hwnd = hwnd
                    self.target_rect = (r.left, r.top, r.right, r.bottom)
                    if is_new:
                        self._on_weasel_appeared(now)
                    self._compose_and_present(self.target_rect, now, 0.0, force_zorder=True)
        elif event in (EVENT_OBJECT_HIDE, EVENT_OBJECT_DESTROY):
            if hwnd == self.target_hwnd:
                self.target_hwnd = None
                self.target_rect = None
                self.hide_overlay(now)

    def _discover_themes(self) -> list[tuple[str, str]]:
        themes = []
        tdir = BASE_DIR / "themes"
        if tdir.is_dir():
            for p in sorted(tdir.glob("*/theme.json")):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                    themes.append((d["id"], d.get("name", d["id"])))
                except Exception:
                    pass
        return themes

    def _switch_theme(self, theme_id: str):
        allowed = {tid for tid, _name in self._discover_themes()}
        if theme_id not in allowed or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", theme_id):
            self._report_switch_error("未知或无效的皮肤 ID")
            return
        if self._switch_process is not None:
            self._queued_theme = theme_id
            return
        applier = BASE_DIR / "scripts" / "apply_theme.py"
        if not applier.is_file():
            self._report_switch_error("找不到皮肤安装脚本")
            return
        try:
            fd, name = tempfile.mkstemp(prefix="weasel_skin_apply_", suffix=".log")
            self._switch_log_path = Path(name)
            self._switch_log = os.fdopen(fd, "wb")
            self._switch_process = subprocess.Popen(
                [sys.executable, str(applier), theme_id],
                cwd=str(BASE_DIR),
                creationflags=0x08000000,
                stdout=self._switch_log, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self._switch_theme_id = theme_id
            self._write_switch_status("pending", "正在切换皮肤…")
        except Exception as e:
            self._close_switch_log()
            self._report_switch_error(f"无法启动皮肤切换：{e}")

    def _close_switch_log(self) -> str:
        output = ""
        if self._switch_log is not None:
            self._switch_log.close()
            self._switch_log = None
        if self._switch_log_path is not None:
            try:
                with self._switch_log_path.open("rb") as stream:
                    stream.seek(max(0, self._switch_log_path.stat().st_size - 8192))
                    output = stream.read().decode("utf-8", errors="replace")
                self._switch_log_path.unlink(missing_ok=True)
            except OSError:
                pass
            self._switch_log_path = None
        return output

    def _write_switch_status(self, state: str, message: str):
        path = RIME_USER_DIR / "weasel_skin_status.tsv"
        temp_path = None
        try:
            fd, name = tempfile.mkstemp(prefix=".weasel_skin_status.", suffix=".tmp", dir=path.parent)
            temp_path = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                clean = " ".join(message.split())[:240]
                stream.write(f"{int(time.time())}\t{state}\t{clean}\n")
            os.replace(temp_path, path)
        except OSError as error:
            self.log(f"Cannot write theme status: {error}")
        finally:
            if temp_path:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _report_switch_error(self, message: str):
        self.log(message)
        self._write_switch_status("error", message)
        if self._tray_added and self.hwnd:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(nid)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = NIF_INFO
            nid.szInfoTitle = "皮肤切换失败"
            nid.szInfo = message[:255]
            nid.dwInfoFlags = 3
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _poll_theme_switch(self):
        if self._switch_process is None:
            return
        result = self._switch_process.poll()
        if result is None:
            return
        output = self._close_switch_log()
        self._switch_process = None
        if result != 0:
            details = next((line for line in reversed(output.splitlines()) if line.strip()), f"退出码 {result}")
            self._report_switch_error(details)
        else:
            self._write_switch_status("ok", "皮肤切换成功")
        queued, self._queued_theme = self._queued_theme, None
        if queued is not None:
            self._switch_theme(queued)

    def _update_heartbeat(self):
        now = time.monotonic()
        if now - self._last_heartbeat < 5.0:
            return
        path = RIME_USER_DIR / "weasel_skin_heartbeat.txt"
        temp_path = None
        try:
            fd, name = tempfile.mkstemp(prefix=".weasel_skin_heartbeat.", suffix=".tmp", dir=path.parent)
            temp_path = Path(name)
            with os.fdopen(fd, "w", encoding="ascii") as stream:
                stream.write(str(int(time.time())))
            os.replace(temp_path, path)
            self._last_heartbeat = now
        except OSError as error:
            self.log(f"Cannot write overlay heartbeat: {error}")
            self._last_heartbeat = now
        finally:
            if temp_path:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _check_switch_request(self):
        if not next(SWITCH_REQ_DIR.glob(SWITCH_REQ_GLOB), None):
            return
        allowed = {theme_id for theme_id, _name in self._discover_themes()}
        theme_id = drain_switch_requests(SWITCH_REQ_DIR, allowed)
        if theme_id:
            self.log(f"Received /skinswi -> {theme_id}")
            self._switch_theme(theme_id)

    def _show_tray_menu(self):
        menu = user32.CreatePopupMenu()
        themes = self._discover_themes()
        active_tid = self.cfg.get("theme_id", "")

        if themes:
            sub = user32.CreatePopupMenu()
            for idx, (tid, tname) in enumerate(themes):
                user32.AppendMenuW(sub, MF_STRING | (MF_CHECKED if tid == active_tid else 0), ID_MENU_THEME_BASE + idx, tname)
            user32.AppendMenuW(menu, MF_POPUP, sub, "切换皮肤主题")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)

        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.enabled else 0), ID_MENU_TOGGLE, "启用输入法挂件")
        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.anim_enabled else 0), ID_MENU_ANIM, "呼吸与眨眼动效")
        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.fx.enabled else 0), ID_MENU_FX, "心流光晕与花瓣特效")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)

        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.audio.enabled else 0), ID_MENU_SOUND, "风格打字音效（静音切换）")
        user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.audio.easter_egg_enabled else 0), ID_MENU_EASTER, "小白猫彩蛋音效")

        vol_sub = user32.CreatePopupMenu()
        v = self.audio.master_volume
        user32.AppendMenuW(vol_sub, MF_STRING | (MF_CHECKED if v <= 0.45 else 0), ID_MENU_VOL_LOW, "轻柔 (35%)")
        user32.AppendMenuW(vol_sub, MF_STRING | (MF_CHECKED if 0.45 < v <= 0.75 else 0), ID_MENU_VOL_MID, "适中 (65%)")
        user32.AppendMenuW(vol_sub, MF_STRING | (MF_CHECKED if v > 0.75 else 0), ID_MENU_VOL_HIGH, "清晰 (90%)")
        user32.AppendMenuW(menu, MF_POPUP, vol_sub, "音效音量")

        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(
            menu, MF_STRING | (MF_CHECKED if self._is_autostart_enabled() else 0),
            ID_MENU_AUTOSTART, "开机随小狼毫自动启动"
        )
        user32.AppendMenuW(menu, MF_STRING, ID_MENU_OPEN_CFG, "打开配置文件 (config.json)")
        user32.AppendMenuW(menu, MF_STRING, ID_MENU_RELOAD, "重新加载素材与配置")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_MENU_EXIT, "退出输入法挂件")

        pt = w.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD, pt.x, pt.y, 0, self.hwnd, None)
        user32.DestroyMenu(menu)

        if cmd >= ID_MENU_THEME_BASE and (cmd - ID_MENU_THEME_BASE) < len(themes):
            self._switch_theme(themes[cmd - ID_MENU_THEME_BASE][0])
        elif cmd == ID_MENU_TOGGLE:
            self.enabled = not self.enabled
            if not self.enabled:
                self.hide_overlay(time.perf_counter())
        elif cmd == ID_MENU_ANIM:
            self.anim_enabled = not self.anim_enabled
        elif cmd == ID_MENU_FX:
            self.fx.enabled = not self.fx.enabled
            if not self.fx.enabled:
                self.fx.clear()
        elif cmd == ID_MENU_SOUND:
            self.audio.enabled = not self.audio.enabled
        elif cmd == ID_MENU_EASTER:
            self.audio.easter_egg_enabled = not self.audio.easter_egg_enabled
        elif cmd == ID_MENU_VOL_LOW:
            self.audio.master_volume = 0.35
        elif cmd == ID_MENU_VOL_MID:
            self.audio.master_volume = 0.65
        elif cmd == ID_MENU_VOL_HIGH:
            self.audio.master_volume = 0.90
        elif cmd == ID_MENU_AUTOSTART:
            self._set_autostart(not self._is_autostart_enabled())
        elif cmd == ID_MENU_OPEN_CFG:
            subprocess.Popen(["notepad.exe", str(CONFIG_PATH)])
        elif cmd == ID_MENU_RELOAD:
            self.load_config(force=True)
            self.sync_to_target(time.perf_counter(), 0.0, force_zorder=True)
        elif cmd == ID_MENU_EXIT:
            user32.DestroyWindow(self.hwnd)

    @staticmethod
    def _is_autostart_enabled() -> bool:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_READ) as k:
                val, _ = winreg.QueryValueEx(k, RUN_REG_NAME)
                return bool(val)
        except OSError:
            return False

    @staticmethod
    def _set_autostart(enable: bool):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_SET_VALUE) as k:
                if enable:
                    pyw = Path(sys.executable).with_name("pythonw.exe")
                    exe = pyw if pyw.is_file() else Path(sys.executable)
                    cmd_str = f'"{exe}" "{BASE_DIR / "overlay.py"}"'
                    winreg.SetValueEx(k, RUN_REG_NAME, 0, winreg.REG_SZ, cmd_str)
                else:
                    try:
                        winreg.DeleteValue(k, RUN_REG_NAME)
                    except OSError:
                        pass
        except OSError:
            pass

    @staticmethod
    def _ensure_weasel_server_running():
        """Ensure WeaselServer.exe is awake on boot so Weasel + Overlay always start bundled together."""
        try:
            out = subprocess.check_output(
                ["tasklist", "/FI", "IMAGENAME eq WeaselServer.exe", "/NH"],
                creationflags=0x08000000,
                text=True,
                errors="ignore",
            )
            if "WeaselServer.exe" in out:
                return
            for sub in (r"SOFTWARE\WOW6432Node\Rime\Weasel", r"SOFTWARE\Rime\Weasel"):
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub) as k:
                        wroot, _ = winreg.QueryValueEx(k, "WeaselRoot")
                        srv = Path(wroot) / "WeaselServer.exe"
                        if srv.is_file():
                            subprocess.Popen([str(srv)], cwd=str(wroot), creationflags=0x08000000)
                            return
                except OSError:
                    pass
        except Exception:
            pass

    def _on_wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TIMER and wparam == TIMER_TICK_ID:
            if self._suspended:
                return 0
            now = time.perf_counter()
            dt = min(0.1, max(0.001, now - self.last_tick_ts))
            self.last_tick_ts = now

            self._poll_theme_switch()
            self._check_switch_request()
            self._update_heartbeat()
            self.load_config(force=False)
            self.audio.tick()
            if self.flow.tick(now, dt):
                self.audio.play_cooldown_chord()
            self.sync_to_target(now, dt, force_zorder=False)
            return 0
        if msg == WM_TRAYICON:
            if lparam == WM_RBUTTONUP:
                self._show_tray_menu()
                return 0
            if lparam == WM_LBUTTONDBLCLK:
                self.audio.enabled = not self.audio.enabled
                return 0
        if msg == WM_DESTROY:
            self.cleanup()
            user32.PostQuitMessage(0)
            return 0
        if msg == WM_POWERBROADCAST:
            if self._handle_power_event(int(wparam)):
                return 1
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _install_keyboard_hook(self):
        if self._kb_hook:
            return
        self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_cb, None, 0)
        if not self._kb_hook:
            self.log("Warning: WH_KEYBOARD_LL failed; sound/flow triggers disabled.")

    def _remove_keyboard_hook(self):
        if self._kb_hook:
            if not user32.UnhookWindowsHookEx(self._kb_hook):
                self.log("Warning: could not remove WH_KEYBOARD_LL hook")
                return
            self._kb_hook = None

    def _handle_power_event(self, event: int) -> bool:
        if event == PBT_APMSUSPEND:
            self._suspended = True
            self._remove_keyboard_hook()
            self.audio.close()
            return True
        if event in (PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND):
            self._suspended = False
            self.last_tick_ts = time.perf_counter()
            self._install_keyboard_hook()
            self.audio.resume()
            return True
        return False

    def _load_app_hicon(self) -> w.HICON:
        ico_path = BASE_DIR / "assets" / "app_icon.ico"
        if ico_path.is_file():
            h = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if h:
                self._custom_hicon = h
                return h
        return user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, w.LPCWSTR))

    def add_tray_icon(self):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._load_app_hicon()
        nid.szTip = "小狼毫皮肤挂件 (右键切换皮肤/静音)"
        if shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
            self._tray_added = True

    def remove_tray_icon(self):
        if self._tray_added and self.hwnd:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self._tray_added = False
        if self._custom_hicon:
            user32.DestroyIcon(self._custom_hicon)
            self._custom_hicon = None

    def cleanup(self):
        if self._cleaned:
            return
        self._cleaned = True
        if self.hwnd:
            user32.KillTimer(self.hwnd, TIMER_TICK_ID)
        for h in self._hooks:
            user32.UnhookWinEvent(h)
        self._hooks.clear()
        self._remove_keyboard_hook()
        self.audio.close()
        self.remove_tray_icon()
        self.dib.release()
        try:
            (RIME_USER_DIR / "weasel_skin_heartbeat.txt").unlink(missing_ok=True)
        except OSError:
            pass
        if self._switch_process is None or self._switch_process.poll() is not None:
            self._close_switch_log()
        elif self._switch_log is not None:
            # The child owns an inherited descriptor and may finish its transaction.
            self._switch_log.close()
            self._switch_log = None
        if self._mutex:
            kernel32.CloseHandle(self._mutex)
            self._mutex = None

    def run(self):
        enable_dpi_awareness()
        self._mutex = kernel32.CreateMutexW(None, False, "Local\\WeaselMashiroOverlayMutex")
        if kernel32.GetLastError() == 183:
            self.log("Overlay already running.")
            kernel32.CloseHandle(self._mutex)
            self._mutex = None
            return

        try:
            self._ensure_weasel_server_running()

            hinst = kernel32.GetModuleHandleW(None)
            cls_name = "WeaselMashiroOverlayWnd"
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            user32.RegisterClassExW(ctypes.byref(wc))

            ex_style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            self.hwnd = user32.CreateWindowExW(
                ex_style, cls_name, "WeaselMashiroOverlay", WS_POPUP,
                0, 0, max(1, self.assets.full_w), max(1, self.assets.full_h),
                None, None, hinst, None
            )
            if not self.hwnd:
                raise RuntimeError("Failed to create overlay window")

            self.add_tray_icon()

            flags = WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS
            for ev_min, ev_max in [
                (EVENT_OBJECT_DESTROY, EVENT_OBJECT_REORDER),
                (EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_LOCATIONCHANGE),
            ]:
                h = user32.SetWinEventHook(ev_min, ev_max, None, self._winevent_cb, 0, 0, flags)
                if h:
                    self._hooks.append(h)

            self._install_keyboard_hook()
            fps = max(15, min(60, int(self.cfg.get("animation", {}).get("fps", 30))))
            user32.SetTimer(self.hwnd, TIMER_TICK_ID, max(16, int(round(1000.0 / fps))), None)

            self.log(f"Overlay v2 running (fps={fps}, kb_hook={bool(self._kb_hook)}, audio={bool(self.audio.samples)})")
            msg = w.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self.cleanup()


if __name__ == "__main__":
    WeaselOverlayApp(debug="--debug" in sys.argv).run()
