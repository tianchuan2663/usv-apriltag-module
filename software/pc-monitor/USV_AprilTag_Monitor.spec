# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 打包配置
用法:  pyinstaller USV_AprilTag_Monitor.spec
"""

import os, sys

# ── 路径设置 ──
HERE      = os.path.dirname(os.path.abspath(SPEC))
SRC_DIR   = HERE
ICON_FILE = os.path.join(HERE, 'monitor.ico')
MAIN_SCRIPT = os.path.join(SRC_DIR, 'usv_apriltag_monitor.py')
VERSION_FILE = os.path.join(HERE, 'version_info.txt')

a = Analysis(
    [MAIN_SCRIPT],
    pathex=[SRC_DIR],
    binaries=[],
    datas=[
        # 将图标打包进 exe 内部，运行时可通过 sys._MEIPASS 访问
        (ICON_FILE, '.'),
    ],
    hiddenimports=[
        'matplotlib.backends.backend_qtagg',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter', 'unittest',
        'pydoc', 'doctest',
        'numpy.testing', 'scipy',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='USV_AprilTag_Monitor',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,                  # 正式模式：无控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON_FILE,
    version=VERSION_FILE,
)
