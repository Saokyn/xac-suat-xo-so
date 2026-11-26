# -*- mode: python ; coding: utf-8 -*-
# PyInstaller onedir — runtime (Python + Qt + numpy) tách khỏi app/xsxs.zip.
# Entry: packaging/launcher.py (không nhúng gói xsxs vào PYZ).
import os
from PyInstaller.utils.hooks import collect_data_files

SPECDIR = SPECPATH if os.path.isdir(SPECPATH) else os.path.dirname(os.path.abspath(SPECPATH))
ROOT = os.path.abspath(os.path.join(SPECDIR, ".."))
PKG = os.path.join(ROOT, "packaging")

datas = [
    (os.path.join(ROOT, "data", "xsxs-seed.db"), "data"),
    (os.path.join(ROOT, "branding", "xsxs.ico"), "branding"),
]
datas += collect_data_files("tzdata")

excludes = [
    "xsxs",
    "xsxs.app",
    "xsxs.ui",
    "xsxs.fetchers",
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
    "scipy",
    "pandas",
    "tkinter",
    "unittest",
    "IPython",
    "jupyter",
    "pytest",
]

hiddenimports = [
    "runtime_imports",
    "tzdata",
    "numpy",
    "numpy.core",
    "numpy.linalg",
    "PySide6",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtNetwork",
    "shiboken6",
]

a = Analysis(
    [os.path.join(PKG, "launcher.py")],
    pathex=[ROOT, PKG],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# Phòng hờ: gỡ mã xsxs nếu Analysis vẫn lôi vào.
a.pure = [x for x in a.pure if not (x[0] == "xsxs" or x[0].startswith("xsxs."))]
a.datas = [x for x in a.datas if "xsxs" not in str(x[0]).replace("\\\\", "/").split("/")[:1] or "tzdata" in str(x[0])]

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
