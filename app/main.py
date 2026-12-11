import ctypes
import sys
import threading

import webview

from app.api import Api
from core import updater
from core.config import load_config
from core.resources import resource_path
from core.ui_theme import apply_titlebar, is_dark, window_background

# Запуск из исходников на Windows: без правок окно выглядело бы как python.exe.
# В собранном .exe иконка и группировка на панели задач уже свои.
FROM_SOURCE_ON_WINDOWS = sys.platform == "win32" and not getattr(sys, "frozen", False)


def main() -> None:
    if FROM_SOURCE_ON_WINDOWS:
        # Свой AppUserModelID: иначе панель задач группирует окно с python.exe и берёт его иконку.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ReleaseNotify.dev")

    # Хвосты прошлого обновления (exe.old и т.п.). Старый процесс в этот момент ещё закрывается
    # и держит свой файл, поэтому с задержкой; не вышло — удалим при следующем запуске.
    cleanup = threading.Timer(5, updater.cleanup)
    cleanup.daemon = True
    cleanup.start()

    api = Api()
    theme = load_config().theme
    window = webview.create_window(
        "Release Notify",
        str(resource_path("app/web/index.html")),
        js_api=api,
        width=1120, height=720, min_size=(960, 620),
        # фон окна до загрузки страницы — под тему, чтобы не было вспышки
        background_color=window_background(theme),
    )
    api._window = window

    def on_before_show(window):
        # Вызывается синхронно в UI-потоке до Show(): заголовок красится без белой вспышки.
        # HWND есть только у WinForms-бэкенда; на macOS заголовок системный.
        if sys.platform == "win32":
            api._hwnd = window.native.Handle.ToInt32()
            apply_titlebar(api._hwnd, is_dark(theme))
        if FROM_SOURCE_ON_WINDOWS:
            from System.Drawing import Icon
            window.native.Icon = Icon(str(resource_path("assets/icon/icon.ico")))

    window.events.before_show += on_before_show
    webview.start()


if __name__ == "__main__":
    main()
