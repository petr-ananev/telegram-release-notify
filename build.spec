# -*- mode: python ; coding: utf-8 -*-
import sys

IS_MACOS = sys.platform == "darwin"

# Иконка генерируется tools/make_icons.py; на macOS и EXE получает .icns,
# чтобы PyInstaller не конвертировал .ico.
ICON = 'assets/icon/icon.icns' if IS_MACOS else 'assets/icon/icon.ico'

# pywebview выбирает бэкенд по платформе; PyInstaller не видит этот динамический
# импорт, поэтому нужный бэкенд перечисляем явно.
hiddenimports = (
    ["webview.platforms.cocoa"] if IS_MACOS
    else ["webview.platforms.edgechromium"]
)

a = Analysis(
    ['app/main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('core/workflow_matrix.json', 'core'),
        ('app/web', 'app/web'),
    ],
    hiddenimports=hiddenimports,
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ReleaseNotify',
    icon=ICON,
    console=False,
    upx=True,
)

if IS_MACOS:
    app = BUNDLE(
        exe,
        name='ReleaseNotify.app',
        icon=ICON,
        bundle_identifier='com.release-notify.app',
        info_plist={
            'NSHighResolutionCapable': True,
        },
    )
