"""Самообновление собранного приложения из GitHub Releases.

Ничего не знает об UI: Api спрашивает последний релиз, ставит его и перезапускает приложение.
Windows: запущенный exe нельзя перезаписать, но можно переименовать — exe → exe.old, новый на место.
macOS: бандл .app заменяется целиком, новый запускается через `open -n`.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import requests

REPO = "petr-ananev/telegram-release-notify"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
STAGING = ".ReleaseNotify-update"     # рядом с .app на macOS: тот же том — атомарное переименование

_ASSETS = {
    ("Windows", "x64"): "ReleaseNotify-windows.exe",
    ("Darwin", "arm64"): "ReleaseNotify-macos-arm64.zip",
    ("Darwin", "x64"): "ReleaseNotify-macos-intel.zip",
}
_ARCH = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")

Progress = Callable[[int], None]


class UpdateError(Exception):
    """Обновление невозможно; reason — код для UI (source, readonly, no_asset, size…)."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(detail or reason)
        self.reason = reason


@dataclass(frozen=True)
class Release:
    tag: str
    url: str
    assets: list = field(default_factory=list)    # [{name, url, size}]


# ── версии и релиз ──

def parse_version(tag) -> tuple[int, int, int] | None:
    m = _VERSION.match(tag or "")
    return tuple(int(x) for x in m.groups()) if m else None


def is_newer(latest, current) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def latest_release(timeout: float = 10) -> Release:
    r = requests.get(API_LATEST, headers={"Accept": "application/vnd.github+json"}, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    assets = [{"name": a.get("name"), "url": a.get("browser_download_url"), "size": a.get("size")}
              for a in data.get("assets") or []]
    return Release(data.get("tag_name") or "", data.get("html_url") or RELEASES_PAGE, assets)


def pick_asset(assets: list, system: str | None = None, machine: str | None = None) -> dict | None:
    system = system or platform.system()
    arch = _ARCH.get((machine or platform.machine()).lower())
    name = _ASSETS.get((system, arch))
    return next((a for a in assets if a.get("name") == name), None) if name else None


# ── что подменять ──

def _writable(directory: Path) -> bool:
    try:
        with tempfile.TemporaryFile(dir=directory):
            return True
    except OSError:
        return False


def _frozen(frozen) -> bool:
    return getattr(sys, "frozen", False) if frozen is None else frozen


def install_target(frozen=None, executable=None, system=None) -> tuple[Path | None, str | None]:
    """(путь для подмены, None) или (None, причина): source, not_bundle, translocated, readonly, unsupported."""
    if not _frozen(frozen):
        return None, "source"
    system = system or platform.system()
    exe = Path(executable or sys.executable)
    if system == "Windows":
        target = exe
    elif system == "Darwin":
        # …/ReleaseNotify.app/Contents/MacOS/ReleaseNotify
        target = exe.parents[2] if len(exe.parents) > 2 else exe
        if target.suffix != ".app":
            return None, "not_bundle"
        if "AppTranslocation" in target.parts:
            return None, "translocated"
    else:
        return None, "unsupported"
    if not _writable(target.parent):
        return None, "readonly"
    return target, None


# ── скачивание и подмена ──

def download(url: str, dest: Path, size: int | None, progress: Progress, timeout: float = 30) -> None:
    dest = Path(dest)
    try:
        with requests.get(url, stream=True, timeout=timeout) as r:
            r.raise_for_status()
            total = size or int(r.headers.get("Content-Length") or 0)
            done, last = 0, -1
            with open(dest, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
                    done += len(chunk)
                    pct = min(100, done * 100 // total) if total else -1
                    if pct != last and pct >= 0:
                        progress(pct)
                        last = pct
        if size and dest.stat().st_size != size:
            raise UpdateError("size", f"скачано {dest.stat().st_size} из {size} байт")
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def apply_windows(exe: Path, new: Path) -> None:
    old = exe.with_name(exe.name + ".old")
    old.unlink(missing_ok=True)
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)
        raise


def apply_macos(bundle: Path, archive: Path, staging: Path) -> None:
    unpacked = staging / "unpacked"
    shutil.rmtree(unpacked, ignore_errors=True)
    # ditto, а не zipfile: сохраняет права, симлинки и структуру бандла
    subprocess.run(["ditto", "-x", "-k", str(archive), str(unpacked)], check=True, capture_output=True)
    apps = sorted(unpacked.glob("*.app"))
    if not apps:
        raise UpdateError("bad_archive", "в архиве нет .app")
    subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(apps[0])], check=False, capture_output=True)
    old = staging / "old.app"
    shutil.rmtree(old, ignore_errors=True)
    os.replace(bundle, old)
    try:
        os.replace(apps[0], bundle)
    except OSError:
        os.replace(old, bundle)
        raise


def install(release: Release, progress: Progress, *, system=None, machine=None,
            frozen=None, executable=None) -> Path:
    """Скачивает и ставит сборку релиза; возвращает путь для restart()."""
    system = system or platform.system()
    target, reason = install_target(frozen, executable, system)
    if target is None:
        raise UpdateError(reason)
    asset = pick_asset(release.assets, system, machine)
    if asset is None:
        raise UpdateError("no_asset")
    if system == "Windows":
        new = target.with_name(target.name + ".download")
        download(asset["url"], new, asset.get("size"), progress)
        apply_windows(target, new)
    else:
        staging = target.parent / STAGING
        staging.mkdir(exist_ok=True)
        archive = staging / asset["name"]
        download(asset["url"], archive, asset.get("size"), progress)
        apply_macos(target, archive, staging)
    return target


def restart(target: Path, system=None) -> None:
    system = system or platform.system()
    if system == "Windows":
        # без сброса onefile-сборка решит, что она дочерний процесс старой, и возьмёт её временную папку
        env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(target)], env=env, close_fds=True, creationflags=flags)
    else:
        subprocess.Popen(["open", "-n", str(target)])


def cleanup(frozen=None, executable=None, system=None) -> None:
    """Убирает хвосты прошлого обновления; ошибки не важны — попробуем в следующий раз."""
    if not _frozen(frozen):
        return
    system = system or platform.system()
    exe = Path(executable or sys.executable)
    if system == "Windows":
        for suffix in (".old", ".download"):
            try:
                exe.with_name(exe.name + suffix).unlink(missing_ok=True)
            except OSError:
                pass
    elif system == "Darwin" and len(exe.parents) > 2 and exe.parents[2].suffix == ".app":
        shutil.rmtree(exe.parents[2].parent / STAGING, ignore_errors=True)
