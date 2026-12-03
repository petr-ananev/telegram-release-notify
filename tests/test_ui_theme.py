import sys
from types import SimpleNamespace

from core import ui_theme


def test_window_background_explicit():
    assert ui_theme.window_background("dark") == "#121116"
    assert ui_theme.window_background("light") == "#f6f4ef"


def test_window_background_system(monkeypatch):
    monkeypatch.setattr(ui_theme, "system_prefers_dark", lambda: True)
    assert ui_theme.window_background("system") == "#121116"
    monkeypatch.setattr(ui_theme, "system_prefers_dark", lambda: False)
    assert ui_theme.window_background("system") == "#f6f4ef"


def test_system_prefers_dark_unknown_platform(monkeypatch):
    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="linux"))
    assert ui_theme.system_prefers_dark() is False


def test_system_prefers_dark_swallows_errors(monkeypatch):
    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="darwin"))

    def boom(*args, **kwargs):
        raise OSError("no defaults binary")

    monkeypatch.setattr(ui_theme, "subprocess", SimpleNamespace(run=boom))
    assert ui_theme.system_prefers_dark() is False


def test_system_prefers_dark_macos_dark(monkeypatch):
    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="darwin"))

    class Out:
        stdout = "Dark\n"

    monkeypatch.setattr(ui_theme, "subprocess", SimpleNamespace(run=lambda *a, **k: Out()))
    assert ui_theme.system_prefers_dark() is True


def test_system_prefers_dark_windows(monkeypatch):
    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="win32"))

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    fake = SimpleNamespace(
        HKEY_CURRENT_USER=0,
        OpenKey=lambda *a, **k: Key(),
        QueryValueEx=lambda k, name: (0, 4),
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)
    assert ui_theme.system_prefers_dark() is True
