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


def test_is_dark(monkeypatch):
    monkeypatch.setattr(ui_theme, "system_prefers_dark", lambda: True)
    assert ui_theme.is_dark("dark") is True
    assert ui_theme.is_dark("light") is False
    assert ui_theme.is_dark("system") is True


def test_colorref_is_bgr():
    assert ui_theme.colorref("#121116") == 0x00161112
    assert ui_theme.colorref("#F6F4EF") == 0x00EFF4F6


def _fake_dwm(monkeypatch, fail=()):
    calls = []

    def fake(hwnd, attr, value):
        calls.append((hwnd, attr, value))
        return attr not in fail

    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(ui_theme, "_dwm_set", fake)
    return calls


def test_apply_titlebar_dark(monkeypatch):
    calls = _fake_dwm(monkeypatch)
    assert ui_theme.apply_titlebar(42, True) is True
    assert calls == [
        (42, 20, 1),
        (42, 35, ui_theme.colorref(ui_theme.DARK_BG)),
        (42, 36, ui_theme.colorref(ui_theme.DARK_TEXT)),
    ]


def test_apply_titlebar_light(monkeypatch):
    calls = _fake_dwm(monkeypatch)
    assert ui_theme.apply_titlebar(42, False) is True
    assert calls == [
        (42, 20, 0),
        (42, 35, ui_theme.colorref(ui_theme.LIGHT_BG)),
        (42, 36, ui_theme.colorref(ui_theme.LIGHT_TEXT)),
    ]


def test_apply_titlebar_old_win10_falls_back(monkeypatch):
    # Win10 до 20H1: атрибут 20 неизвестен (19), цвет заголовка не поддерживается
    calls = _fake_dwm(monkeypatch, fail={20, 35, 36})
    assert ui_theme.apply_titlebar(42, True) is False
    assert [a for _, a, _ in calls] == [20, 19, 35, 36]


def test_apply_titlebar_noop_without_hwnd_or_off_windows(monkeypatch):
    calls = _fake_dwm(monkeypatch)
    assert ui_theme.apply_titlebar(None, True) is False
    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="darwin"))
    assert ui_theme.apply_titlebar(42, True) is False
    assert calls == []


def test_apply_titlebar_swallows_errors(monkeypatch):
    def boom(*a):
        raise OSError("no dwmapi")

    monkeypatch.setattr(ui_theme, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(ui_theme, "_dwm_set", boom)
    assert ui_theme.apply_titlebar(42, True) is False
