# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = []
datas += collect_data_files('customtkinter')


a = Analysis(
    ['ImposiPDF.py'],
    pathex=[],
    binaries=[],
    datas=datas,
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
    name='IMPOSIPDF__Mac',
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
    icon=['../IMPOSIPDF__Mac/IMPOSIPDF__Mac.app/Contents/Resources/generated-a195c25ab6a1d54f5cc13b0b141d025ab0713bca0dccbd458a04080a57e5b142.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='IMPOSIPDF__Mac',
)
app = BUNDLE(
    coll,
    name='IMPOSIPDF__Mac.app',
    icon='../IMPOSIPDF__Mac/IMPOSIPDF__Mac.app/Contents/Resources/generated-a195c25ab6a1d54f5cc13b0b141d025ab0713bca0dccbd458a04080a57e5b142.icns',
    bundle_identifier=None,
)
