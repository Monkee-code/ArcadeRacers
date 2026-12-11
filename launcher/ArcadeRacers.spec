# -*- mode: python ; coding: utf-8 -*-
# Builds dist/ArcadeRacers (the exe and its _internal folder): run build.cmd, or
#   .venv\Scripts\python -m PyInstaller --noconfirm ArcadeRacers.spec


a = Analysis(
    ['wheel_launcher.py'],
    pathex=[],
    binaries=[],
    datas=[('icon/ArcadeRacers-icon-1024-night.png', 'icon')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ArcadeRacers',
    icon='icon/ArcadeRacers-night.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ArcadeRacers',
)
