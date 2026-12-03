import webview

from app.api import Api
from core.config import load_config
from core.resources import resource_path
from core.ui_theme import window_background


def main() -> None:
    api = Api()
    window = webview.create_window(
        "Release Notify",
        str(resource_path("app/web/index.html")),
        js_api=api,
        width=1120, height=720, min_size=(960, 620),
        # фон окна до загрузки страницы — под тему, чтобы не было вспышки
        background_color=window_background(load_config().theme),
    )
    api._window = window
    webview.start()


if __name__ == "__main__":
    main()
