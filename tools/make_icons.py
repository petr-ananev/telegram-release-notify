"""Генерирует иконки приложения из SVG.

Запускать после правки assets/icon/*.svg:

    pip install playwright && playwright install chromium
    python tools/make_icons.py

Результат коммитится в git, чтобы CI и PyInstaller не зависели от браузера:

    assets/icon/icon.ico        16–32 px из icon-small.svg, 40–256 px из icon.svg
    assets/icon/icon.icns       icon.svg по сетке macOS (824 из 1024)
    app/web/assets/favicon.ico  16 и 32 px из icon-small.svg
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ICON_DIR = ROOT / "assets" / "icon"
FAVICON = ROOT / "app" / "web" / "assets" / "favicon.ico"

SMALL_SIZES = (16, 20, 24, 32)
LARGE_SIZES = (40, 48, 64, 256)
ICO_SIZES = SMALL_SIZES + LARGE_SIZES
FAVICON_SIZES = (16, 32)
ICNS_CANVAS = 1024
ICNS_ART = 824  # сетка иконок macOS: рисунок 824 px в холсте 1024 px

_PAGE = """<!doctype html><html><head><style>
html, body { margin: 0; background: transparent; }
#c { width: {canvas}px; height: {canvas}px; display: flex; align-items: center; justify-content: center; }
#c > svg { width: {art}px; height: {art}px; display: block; }
</style></head><body><div id="c">{svg}</div></body></html>"""


def build_ico(images: dict[int, Image.Image], path: Path) -> None:
    """Пишет .ico, где каждый размер — своя картинка, без даунскейла.

    Pillow кладёт в .ico только размеры, для которых передана картинка,
    поэтому все размеры передаются явно через append_images.
    """
    sizes = sorted(images)
    largest = images[sizes[-1]]
    largest.save(path, format="ICO", sizes=[(s, s) for s in sizes],
                 append_images=[images[s] for s in sizes[:-1]])


def build_icns(image: Image.Image, path: Path) -> None:
    """Пишет .icns из картинки 1024×1024 (мелкие размеры Pillow делает сам)."""
    if image.size != (ICNS_CANVAS, ICNS_CANVAS):
        raise ValueError(f"icns source must be {ICNS_CANVAS}x{ICNS_CANVAS}, got {image.size}")
    image.save(path, format="ICNS")


def render_svg(page, svg_text: str, size: int, canvas: int | None = None) -> Image.Image:
    """Рендерит SVG в size×size по центру прозрачного холста canvas×canvas."""
    canvas = canvas or size
    html = (_PAGE.replace("{canvas}", str(canvas))
            .replace("{art}", str(size))
            .replace("{svg}", svg_text))
    page.set_viewport_size({"width": canvas, "height": canvas})
    page.set_content(html)
    png = page.locator("#c").screenshot(omit_background=True)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def main() -> int:
    # Playwright нужен только здесь: тесты импортируют модуль без него.
    from playwright.sync_api import sync_playwright

    big = (ICON_DIR / "icon.svg").read_text(encoding="utf-8")
    small = (ICON_DIR / "icon-small.svg").read_text(encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=1)
        ico = {s: render_svg(page, small, s) for s in SMALL_SIZES}
        ico |= {s: render_svg(page, big, s) for s in LARGE_SIZES}
        icns = render_svg(page, big, ICNS_ART, canvas=ICNS_CANVAS)
        browser.close()

    build_ico(ico, ICON_DIR / "icon.ico")
    build_icns(icns, ICON_DIR / "icon.icns")
    build_ico({s: ico[s] for s in FAVICON_SIZES}, FAVICON)
    for path in (ICON_DIR / "icon.ico", ICON_DIR / "icon.icns", FAVICON):
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
