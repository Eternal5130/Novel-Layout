# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for 小说排版助手
# 打包命令: pyinstaller novel_layout.spec

import sys
from pathlib import Path

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        # 将 rules.json 打包进去作为初始默认规则
        # 运行时程序会把用户修改后的规则保存到用户目录，不会修改这个内置文件
        ('rules.json', '.'),
        ('icon.ico', '.'),
    ],
    hiddenimports=[
        # opencc-python-reimplemented 用动态加载，需要手动声明
        'opencc',
        # ebooklib 内部用到
        'ebooklib',
        'ebooklib.epub',
        # lxml
        'lxml',
        'lxml.etree',
        'lxml._elementpath',
        # beautifulsoup4
        'bs4',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 排除不需要的大模块，减小体积
        'tkinter',
        'matplotlib',
        'numpy',
        'scipy',
        'pandas',
        'IPython',
        'jupyter',
        'PyQt5',
        'PyQt6',
        'wx',
    ],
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
    name='小说排版助手',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,          # 启用 UPX 压缩（需要安装 UPX，可选）
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,     # False = 不显示控制台窗口（GUI 程序）
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icon.ico',  # 取消注释并替换为你的图标路径
)
