# power_logger_paned_csv_release.spec
# onefile spec for PowerLogger Release Version
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
import sys
import os

block_cipher = None

# collect matplotlib data (fonts, styles)
datas = collect_data_files('matplotlib')

hiddenimports = [
    'pyvisa', 'pyvisa.highlevel', 'pyvisa.resources',
    'pyvisa.ctwrapper', 'pyvisa.ctwrapper.functions', 'pyvisa.ctwrapper.highlevel',
    'pyvisa.ctwrapper.types', 'pyvisa.ctwrapper.cthelper',
    'matplotlib.backends.backend_tkagg', 'matplotlib.backends.backend_agg',
    'matplotlib.figure', 'matplotlib.pyplot',
    'tkinter', 'tkinter.ttk', 'tkinter.scrolledtext', 'tkinter.filedialog',
    'tkinter.messagebox',
    'threading', 'queue', 'collections',
    'logging', 'traceback',
    # pyvisa-py 后端支持
    'pyvisa_py', 'pyvisa_py.tcpip', 'pyvisa_py.serial', 'pyvisa_py.usb',
]

# 收集所有子模块
hiddenimports += collect_submodules('pyvisa')
hiddenimports += collect_submodules('pyvisa_py')

a = Analysis(
    ['power_logger_paned_csv_release.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name='功率计读取_最终版',
    debug=False,   # 发布版本关闭调试模式
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,    # keep False to improve compatibility
    console=False  # 发布版本不显示控制台
)