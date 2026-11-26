# -*- mode: python ; coding: utf-8 -*-
# PyInstaller onedir — nhẹ: PySide6-Essentials, không WebEngine.
import os
from PyInstaller.utils.hooks import collect_data_files

SPECDIR = SPECPATH if os.path.isdir(SPECPATH) else os.path.dirname(os.path.abspath(SPECPATH))
ROOT = os.path.abspath(os.path.join(SPECDIR, ".."))

datas = [
    (os.path.join(ROOT, "data", "xsxs-seed.db"), "data"),
    (os.path.join(ROOT, "branding", "xsxs.ico"), "branding"),
]
datas += collect_data_files("tzdata")

excludes = [
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtDesigner",
    "PySide6.QtUiTools",
    "PySide6.QtHelp",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtRemoteObjects",
    "PySide6.QtTextToSpeech",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.QtNetworkAuth",
    "PySide6.QtHttpServer",
    "PySide6.QtSpatialAudio",
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "tkinter",
    "unittest",
    "IPython",
    "jupyter",
    "pytest",
]

a = Analysis(
    [os.path.join(ROOT, "xsxs.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=["tzdata"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="XSXS",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=os.path.join(ROOT, "branding", "xsxs.ico"),
    version=os.path.join(ROOT, "packaging", "version_info.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="XSXS",
)
