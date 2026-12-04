import subprocess
import sys

DARK_BG = "#121116"
LIGHT_BG = "#f6f4ef"
DARK_TEXT = "#f2f0f7"
LIGHT_TEXT = "#16161d"

# Атрибуты DwmSetWindowAttribute (dwmapi.h)
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20      # Win10 20H1+ / Win11
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19  # Win10 до 20H1
_DWMWA_CAPTION_COLOR = 35                # Win11 22000+
_DWMWA_TEXT_COLOR = 36                   # Win11 22000+


def system_prefers_dark() -> bool:
    """Best-effort: тёмная ли тема ОС. При любой ошибке — False."""
    try:
        if sys.platform == "win32":
            import winreg
            key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                value, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return value == 0
        if sys.platform == "darwin":
            out = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                                 capture_output=True, text=True, timeout=2)
            return out.stdout.strip().lower() == "dark"
    except Exception:
        return False
    return False


def is_dark(theme: str) -> bool:
    return theme == "dark" or (theme == "system" and system_prefers_dark())


def window_background(theme: str) -> str:
    return DARK_BG if is_dark(theme) else LIGHT_BG


def colorref(hex_color: str) -> int:
    """'#rrggbb' -> COLORREF (0x00BBGGRR)."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return r | g << 8 | b << 16


def _dwm_set(hwnd: int, attr: int, value: int) -> bool:
    import ctypes
    from ctypes import wintypes

    fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
    fn.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    v = ctypes.c_int(value)
    return fn(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0


def apply_titlebar(hwnd: int | None, dark: bool) -> bool:
    """Красит нативный заголовок окна Windows под тему приложения.

    Тёмный режим кнопок — Win10 20H1+, точный цвет заголовка и текста — Win11.
    Вне Windows, без hwnd или при ошибке — no-op. True, если цвет заголовка применён.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        if not _dwm_set(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark)):
            _dwm_set(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, int(dark))
        caption = _dwm_set(hwnd, _DWMWA_CAPTION_COLOR, colorref(DARK_BG if dark else LIGHT_BG))
        _dwm_set(hwnd, _DWMWA_TEXT_COLOR, colorref(DARK_TEXT if dark else LIGHT_TEXT))
        return caption
    except Exception:
        return False
