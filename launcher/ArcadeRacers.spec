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
# The Windows C runtime is part of Windows 10 and 11; PyInstaller would pick up copies from any program on PATH.
a.binaries = [b for b in a.binaries if not b[0].lower().startswith(('api-ms-win-', 'ucrtbase'))]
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
    upx=False,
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
    upx=False,
    upx_exclude=[],
    name='ArcadeRacers',
)
