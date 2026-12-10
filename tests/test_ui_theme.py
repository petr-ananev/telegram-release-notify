from core import ui_theme


def test_window_background_per_scheme():
    assert ui_theme.window_background("blue") == "#ECE9D8"
    assert ui_theme.window_background("olive") == "#ECE9D8"
    assert ui_theme.window_background("silver") == "#E0DFE3"


def test_window_background_unknown_falls_back_to_blue():
    assert ui_theme.window_background("dark") == "#ECE9D8"
    assert ui_theme.window_background(None) == "#ECE9D8"
