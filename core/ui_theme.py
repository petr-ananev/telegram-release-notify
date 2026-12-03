import subprocess
import sys

DARK_BG = "#121116"
LIGHT_BG = "#f6f4ef"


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


def window_background(theme: str) -> str:
    dark = theme == "dark" or (theme == "system" and system_prefers_dark())
    return DARK_BG if dark else LIGHT_BG
