from PIL import Image

import pytest

from tools import make_icons


def _solid(size, rgb):
    return Image.new("RGBA", (size, size), (*rgb, 255))


def _colour(size):
    # своя метка цвета на каждый размер (компоненты ≤ 255)
    return (size % 256, 0, 200)


def _pixel(path, size):
    im = Image.open(path)
    im.size = (size, size)
    im.load()
    return im.getpixel((size // 2, size // 2))[:3]


def test_build_ico_keeps_each_size_own_image(tmp_path):
    images = {s: _solid(s, _colour(s)) for s in make_icons.ICO_SIZES}
    out = tmp_path / "x.ico"
    make_icons.build_ico(images, out)
    assert sorted(Image.open(out).info["sizes"]) == [(s, s) for s in make_icons.ICO_SIZES]
    for s in make_icons.ICO_SIZES:
        assert _pixel(out, s) == _colour(s)


def test_build_icns_writes_retina_sizes(tmp_path):
    out = tmp_path / "x.icns"
    make_icons.build_icns(_solid(1024, (10, 20, 30)), out)
    assert (512, 512, 2) in Image.open(out).info["sizes"]


def test_build_icns_rejects_wrong_canvas(tmp_path):
    with pytest.raises(ValueError):
        make_icons.build_icns(_solid(512, (0, 0, 0)), tmp_path / "x.icns")


def test_committed_ico_has_all_sizes():
    sizes = Image.open(make_icons.ICON_DIR / "icon.ico").info["sizes"]
    assert sorted(sizes) == [(s, s) for s in make_icons.ICO_SIZES]


def test_committed_icns_has_1024():
    assert (512, 512, 2) in Image.open(make_icons.ICON_DIR / "icon.icns").info["sizes"]


def test_favicon_has_16_and_32():
    assert sorted(Image.open(make_icons.FAVICON).info["sizes"]) == [(16, 16), (32, 32)]


def test_build_spec_uses_icons():
    spec = (make_icons.ROOT / "build.spec").read_text(encoding="utf-8")
    assert "assets/icon/icon.ico" in spec
    assert "assets/icon/icon.icns" in spec
