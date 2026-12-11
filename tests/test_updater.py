import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core import updater
from core.updater import Release, UpdateError

WIN_EXE = {"name": "ReleaseNotify-windows.exe", "url": "https://x/win.exe", "size": 5}
MAC_ARM = {"name": "ReleaseNotify-macos-arm64.zip", "url": "https://x/arm.zip", "size": 7}
MAC_INTEL = {"name": "ReleaseNotify-macos-intel.zip", "url": "https://x/intel.zip", "size": 9}
ASSETS = [MAC_ARM, MAC_INTEL, WIN_EXE]


# ── версии ──

@pytest.mark.parametrize("tag, expected", [
    ("v1.2.3", (1, 2, 3)),
    ("1.10.0", (1, 10, 0)),
    ("v2.0.0-rc1", None),
    ("dev", None),
    ("", None),
    (None, None),
])
def test_parse_version(tag, expected):
    assert updater.parse_version(tag) == expected


@pytest.mark.parametrize("latest, current, expected", [
    ("v1.10.0", "v1.9.0", True),
    ("v1.2.0", "v1.2.0", False),
    ("v1.1.9", "v1.2.0", False),
    ("v1.2.0", "dev", False),       # dev-сборка сама обновиться не предлагает
    ("garbage", "v1.0.0", False),
])
def test_is_newer(latest, current, expected):
    assert updater.is_newer(latest, current) is expected


# ── выбор файла ──

@pytest.mark.parametrize("system, machine, expected", [
    ("Windows", "AMD64", WIN_EXE),
    ("Darwin", "arm64", MAC_ARM),
    ("Darwin", "x86_64", MAC_INTEL),
    ("Linux", "x86_64", None),
    ("Darwin", "ppc", None),
])
def test_pick_asset(system, machine, expected):
    assert updater.pick_asset(ASSETS, system, machine) == expected


def test_pick_asset_missing_in_release():
    assert updater.pick_asset([MAC_ARM], "Windows", "AMD64") is None


# ── GitHub API ──

def test_latest_release(monkeypatch):
    resp = MagicMock()
    resp.json.return_value = {
        "tag_name": "v1.3.0",
        "html_url": "https://github.com/r/releases/tag/v1.3.0",
        "assets": [{"name": "ReleaseNotify-windows.exe", "browser_download_url": "https://x/win.exe",
                    "size": 5, "content_type": "application/octet-stream"}],
    }
    calls = []
    monkeypatch.setattr(updater.requests, "get", lambda url, **kw: (calls.append((url, kw)), resp)[1])
    rel = updater.latest_release()
    assert rel == Release("v1.3.0", "https://github.com/r/releases/tag/v1.3.0", [WIN_EXE])
    assert calls[0][0] == updater.API_LATEST and calls[0][1]["timeout"]
    resp.raise_for_status.assert_called_once()


def test_latest_release_http_error(monkeypatch):
    resp = MagicMock()
    resp.raise_for_status.side_effect = RuntimeError("403 rate limit")
    monkeypatch.setattr(updater.requests, "get", lambda url, **kw: resp)
    with pytest.raises(RuntimeError, match="rate limit"):
        updater.latest_release()


# ── что подменять ──

def test_install_target_from_source():
    assert updater.install_target(False, "C:/py/python.exe", "Windows") == (None, "source")


def test_install_target_windows(tmp_path):
    exe = tmp_path / "ReleaseNotify-windows.exe"
    assert updater.install_target(True, str(exe), "Windows") == (exe, None)


def _bundle(root: Path, name="ReleaseNotify.app") -> Path:
    exe = root / name / "Contents" / "MacOS" / "ReleaseNotify"
    exe.parent.mkdir(parents=True)
    exe.write_text("old")
    return exe


def test_install_target_macos(tmp_path):
    exe = _bundle(tmp_path)
    assert updater.install_target(True, str(exe), "Darwin") == (tmp_path / "ReleaseNotify.app", None)


def test_install_target_macos_not_bundle(tmp_path):
    assert updater.install_target(True, str(tmp_path / "bin" / "x"), "Darwin") == (None, "not_bundle")


def test_install_target_translocated(tmp_path):
    exe = _bundle(tmp_path / "AppTranslocation" / "ABC" / "d")
    assert updater.install_target(True, str(exe), "Darwin") == (None, "translocated")


@pytest.mark.parametrize("system, executable", [
    ("Windows", "ReleaseNotify.exe"),
    ("Darwin", "ReleaseNotify.app/Contents/MacOS/ReleaseNotify"),
])
def test_install_target_readonly(tmp_path, monkeypatch, system, executable):
    monkeypatch.setattr(updater, "_writable", lambda d: False)
    assert updater.install_target(True, str(tmp_path / executable), system) == (None, "readonly")


def test_install_target_unsupported(tmp_path):
    assert updater.install_target(True, str(tmp_path / "x"), "Linux") == (None, "unsupported")


def test_writable(tmp_path):
    assert updater._writable(tmp_path) is True
    assert updater._writable(tmp_path / "missing") is False


# ── скачивание ──

def _stream(monkeypatch, chunks, status_error=None):
    resp = MagicMock()
    resp.__enter__.return_value = resp
    resp.iter_content.return_value = chunks
    resp.headers = {}
    if status_error:
        resp.raise_for_status.side_effect = status_error
    monkeypatch.setattr(updater.requests, "get", lambda url, **kw: resp)
    return resp


def test_download_reports_progress(tmp_path, monkeypatch):
    _stream(monkeypatch, [b"ab", b"cd"])
    dest, seen = tmp_path / "new", []
    updater.download("https://x", dest, 4, seen.append)
    assert dest.read_bytes() == b"abcd"
    assert seen == [50, 100]


def test_download_size_mismatch_removes_file(tmp_path, monkeypatch):
    _stream(monkeypatch, [b"ab"])
    dest = tmp_path / "new"
    with pytest.raises(UpdateError) as e:
        updater.download("https://x", dest, 4, lambda p: None)
    assert e.value.reason == "size"
    assert not dest.exists()


def test_download_http_error_removes_file(tmp_path, monkeypatch):
    _stream(monkeypatch, [], status_error=RuntimeError("404"))
    dest = tmp_path / "new"
    with pytest.raises(RuntimeError):
        updater.download("https://x", dest, 4, lambda p: None)
    assert not dest.exists()


# ── подмена: Windows ──

def test_apply_windows(tmp_path):
    exe, new = tmp_path / "R.exe", tmp_path / "R.exe.download"
    exe.write_text("old")
    new.write_text("new")
    (tmp_path / "R.exe.old").write_text("older")       # хвост прошлого обновления
    updater.apply_windows(exe, new)
    assert exe.read_text() == "new"
    assert (tmp_path / "R.exe.old").read_text() == "old"
    assert not new.exists()


def test_apply_windows_rolls_back(tmp_path, monkeypatch):
    exe, new = tmp_path / "R.exe", tmp_path / "R.exe.download"
    exe.write_text("old")
    new.write_text("new")
    real = os.replace

    def flaky(src, dst):
        if Path(src) == new:
            raise PermissionError("locked")
        real(src, dst)

    monkeypatch.setattr(updater.os, "replace", flaky)
    with pytest.raises(PermissionError):
        updater.apply_windows(exe, new)
    assert exe.read_text() == "old"
    assert not (tmp_path / "R.exe.old").exists()


# ── подмена: macOS ──

def _fake_ditto(monkeypatch, app_name="ReleaseNotify.app", calls=None):
    def run(cmd, **kw):
        if calls is not None:
            calls.append(cmd)
        if cmd[0] == "ditto":
            app = Path(cmd[-1]) / app_name / "Contents" / "MacOS"
            if app_name:
                app.mkdir(parents=True)
                (app / "ReleaseNotify").write_text("new")
            else:
                Path(cmd[-1]).mkdir(parents=True)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(updater.subprocess, "run", run)


def test_apply_macos(tmp_path, monkeypatch):
    calls = []
    _fake_ditto(monkeypatch, calls=calls)
    bundle = _bundle(tmp_path).parents[2]
    staging = tmp_path / updater.STAGING
    staging.mkdir()
    archive = staging / "a.zip"
    archive.write_text("zip")
    updater.apply_macos(bundle, archive, staging)
    assert (bundle / "Contents" / "MacOS" / "ReleaseNotify").read_text() == "new"
    assert (staging / "old.app" / "Contents" / "MacOS" / "ReleaseNotify").read_text() == "old"
    assert calls[0][:3] == ["ditto", "-x", "-k"]
    assert calls[1][:3] == ["xattr", "-dr", "com.apple.quarantine"]


def test_apply_macos_archive_without_app(tmp_path, monkeypatch):
    _fake_ditto(monkeypatch, app_name="")
    bundle = _bundle(tmp_path).parents[2]
    staging = tmp_path / updater.STAGING
    staging.mkdir()
    with pytest.raises(UpdateError) as e:
        updater.apply_macos(bundle, staging / "a.zip", staging)
    assert e.value.reason == "bad_archive"
    assert (bundle / "Contents" / "MacOS" / "ReleaseNotify").read_text() == "old"


def test_apply_macos_rolls_back(tmp_path, monkeypatch):
    _fake_ditto(monkeypatch)
    bundle = _bundle(tmp_path).parents[2]
    staging = tmp_path / updater.STAGING
    staging.mkdir()
    real = os.replace

    def flaky(src, dst):
        if Path(dst) == bundle and Path(src).parent.name == "unpacked":
            raise PermissionError("busy")
        real(src, dst)

    monkeypatch.setattr(updater.os, "replace", flaky)
    with pytest.raises(PermissionError):
        updater.apply_macos(bundle, staging / "a.zip", staging)
    assert (bundle / "Contents" / "MacOS" / "ReleaseNotify").read_text() == "old"


# ── install / restart / cleanup ──

def _fake_download(monkeypatch, got):
    def download(url, dest, size, progress):
        got.append((url, Path(dest)))
        Path(dest).write_text("new")
        progress(100)

    monkeypatch.setattr(updater, "download", download)


def test_install_windows(tmp_path, monkeypatch):
    got, seen = [], []
    _fake_download(monkeypatch, got)
    exe = tmp_path / "ReleaseNotify-windows.exe"
    exe.write_text("old")
    target = updater.install(Release("v2.0.0", "u", ASSETS), seen.append,
                             system="Windows", machine="AMD64", frozen=True, executable=str(exe))
    assert target == exe and exe.read_text() == "new"
    assert got == [(WIN_EXE["url"], tmp_path / "ReleaseNotify-windows.exe.download")]
    assert seen == [100]


def test_install_macos(tmp_path, monkeypatch):
    got = []
    _fake_download(monkeypatch, got)
    _fake_ditto(monkeypatch)
    exe = _bundle(tmp_path)
    target = updater.install(Release("v2.0.0", "u", ASSETS), lambda p: None,
                             system="Darwin", machine="arm64", frozen=True, executable=str(exe))
    assert target == tmp_path / "ReleaseNotify.app"
    assert exe.read_text() == "new"
    assert got == [(MAC_ARM["url"], tmp_path / updater.STAGING / MAC_ARM["name"])]


def test_install_refuses_without_target():
    with pytest.raises(UpdateError) as e:
        updater.install(Release("v2", "u", ASSETS), lambda p: None, system="Windows", machine="AMD64",
                        frozen=False, executable="python.exe")
    assert e.value.reason == "source"


def test_install_refuses_without_asset(tmp_path):
    with pytest.raises(UpdateError) as e:
        updater.install(Release("v2", "u", [MAC_ARM]), lambda p: None, system="Windows", machine="AMD64",
                        frozen=True, executable=str(tmp_path / "R.exe"))
    assert e.value.reason == "no_asset"


def test_restart_windows_resets_pyinstaller_env(monkeypatch):
    popen = MagicMock()
    monkeypatch.setattr(updater.subprocess, "Popen", popen)
    updater.restart(Path("C:/apps/R.exe"), system="Windows")
    args, kwargs = popen.call_args
    assert args[0] == [str(Path("C:/apps/R.exe"))]
    assert kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_restart_macos_opens_new_instance(monkeypatch):
    popen = MagicMock()
    monkeypatch.setattr(updater.subprocess, "Popen", popen)
    updater.restart(Path("/Applications/ReleaseNotify.app"), system="Darwin")
    assert popen.call_args[0][0] == ["open", "-n", str(Path("/Applications/ReleaseNotify.app"))]


def test_cleanup_windows(tmp_path):
    exe = tmp_path / "R.exe"
    exe.write_text("x")
    for suffix in (".old", ".download"):
        (tmp_path / f"R.exe{suffix}").write_text("x")
    updater.cleanup(frozen=True, executable=str(exe), system="Windows")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["R.exe"]


def test_cleanup_macos(tmp_path):
    exe = _bundle(tmp_path)
    (tmp_path / updater.STAGING / "old.app").mkdir(parents=True)
    updater.cleanup(frozen=True, executable=str(exe), system="Darwin")
    assert not (tmp_path / updater.STAGING).exists()


def test_cleanup_ignores_source_and_errors(tmp_path, monkeypatch):
    (tmp_path / "python.exe.old").write_text("x")
    updater.cleanup(frozen=False, executable=str(tmp_path / "python.exe"), system="Windows")
    assert (tmp_path / "python.exe.old").exists()

    def boom(self, missing_ok=False):
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "unlink", boom)
    updater.cleanup(frozen=True, executable=str(tmp_path / "python.exe"), system="Windows")   # не падает


# ── версия сборки ──

def test_repo_version_is_dev_and_ci_stamps_it():
    from core.version import VERSION
    assert VERSION == "dev"           # релизную версию вписывает только CI
    workflow = (Path(__file__).parents[1] / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
    assert "core/version.py" in workflow and "GITHUB_REF_NAME" in workflow
