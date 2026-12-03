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
    monkeypatch.setattr(ui_theme.sys, "platform", "linux")
    assert ui_theme.system_prefers_dark() is False


def test_system_prefers_dark_swallows_errors(monkeypatch):
    monkeypatch.setattr(ui_theme.sys, "platform", "darwin")

    def boom(*args, **kwargs):
        raise OSError("no defaults binary")

    monkeypatch.setattr(ui_theme.subprocess, "run", boom)
    assert ui_theme.system_prefers_dark() is False


def test_system_prefers_dark_macos_dark(monkeypatch):
    monkeypatch.setattr(ui_theme.sys, "platform", "darwin")

    class Out:
        stdout = "Dark\n"

    monkeypatch.setattr(ui_theme.subprocess, "run", lambda *a, **k: Out())
    assert ui_theme.system_prefers_dark() is True
