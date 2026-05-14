# -*- mode: python ; coding: utf-8 -*-
"""
StaySmart - Standalone Desktop Application (Single EXE)
Uses pywebview for native desktop window (no browser needed)
"""
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
PROJECT_DIR = os.path.abspath('.')

a = Analysis(
    ['app.py'],
    pathex=[PROJECT_DIR],
    binaries=[],
    datas=[
        ('static', 'static'),
        ('data_deploy', 'data_deploy'),
        ('models', 'models'),
    ],
    hiddenimports=[
        'pandas', 'numpy', 'sklearn', 'sklearn.utils._typedefs',
        'sklearn.utils._heap', 'sklearn.tree', 'sklearn.ensemble',
        'sklearn.preprocessing', 'flask', 'flask_cors', 'jinja2',
        'webview', 'webview.platforms', 'webview.platforms.winforms',
        'webview.platforms.edgechromium', 'webview.platforms.mswm',
        'clr', 'clr_loader',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6',
              'IPython', 'notebook', 'jupyter'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='StaySmart',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
