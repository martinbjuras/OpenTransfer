# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone OpenTransfer macOS (.app) and Windows (.exe) bundles."""

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
ENTRY = ROOT / "backend" / "opentransfer" / "cli.py"
STATIC_DIR = ROOT / "backend" / "opentransfer" / "static"
ICON_ICNS = ROOT / "packaging" / "icon.icns"
ICON_ICO = ROOT / "packaging" / "icon.ico"

datas = []
if STATIC_DIR.exists():
    datas.append((str(STATIC_DIR), "opentransfer/static"))

datas += collect_data_files("pymobiledevice3")
datas += collect_data_files("certifi")

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "PIL._imaging",
]
hiddenimports += collect_submodules("pymobiledevice3.services")
hiddenimports += collect_submodules("pymobiledevice3.lockdown")
hiddenimports += collect_submodules("pymobiledevice3.usbmux")

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT / "backend")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "IPython", "matplotlib", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="OpenTransfer",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="OpenTransfer",
    )
    app = BUNDLE(
        coll,
        name="OpenTransfer.app",
        icon=str(ICON_ICNS) if ICON_ICNS.exists() else None,
        bundle_identifier="org.opentransfer.app",
        info_plist={
            "CFBundleDisplayName": "OpenTransfer",
            "CFBundleName": "OpenTransfer",
            "CFBundleShortVersionString": "0.1.0",
            "NSHighResolutionCapable": True,
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="OpenTransfer",
        icon=str(ICON_ICO) if ICON_ICO.exists() else None,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
    )
