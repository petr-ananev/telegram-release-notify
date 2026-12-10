import ctypes
import sys

import webview

from app.api import MIN_SIZE, Api
from core.config import load_config
from core.resources import resource_path
from core.ui_theme import window_background

# Запуск из исходников на Windows: без правок окно выглядело бы как python.exe.
# В собранном .exe иконка и группировка на панели задач уже свои.
FROM_SOURCE_ON_WINDOWS = sys.platform == "win32" and not getattr(sys, "frozen", False)


def main() -> None:
    if FROM_SOURCE_ON_WINDOWS:
        # Свой AppUserModelID: иначе панель задач группирует окно с python.exe и берёт его иконку.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ReleaseNotify.dev")

    api = Api()
    window = webview.create_window(
        "Release Notify",
        str(resource_path("app/web/index.html")),
        js_api=api,
        width=1120, height=720, min_size=MIN_SIZE,
        # Рамку и заголовок в стиле XP рисует страница; тянуть окно — за заголовок
        # (.pywebview-drag-region), а не за любое место, иначе не работает выделение текста.
        frameless=True, easy_drag=False,
        # фон окна до загрузки страницы — лицо диалога схемы, чтобы не было белой вспышки
        background_color=window_background(load_config().theme),
    )
    api._window = window

    def on_maximized():
        api._maximized = True

    def on_restored():
        api._maximized = False

    # развернуть/восстановить могут и система (Win+↑), и двойной клик — флаг следует за окном
    window.events.maximized += on_maximized
    window.events.restored += on_restored

    if FROM_SOURCE_ON_WINDOWS:
        def on_before_show(window):
            from System.Drawing import Icon
            window.native.Icon = Icon(str(resource_path("assets/icon/icon.ico")))

        window.events.before_show += on_before_show
    webview.start()


if __name__ == "__main__":
    main()
