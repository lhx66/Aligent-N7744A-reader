# power_logger_paned_csv_onefile.spec
# onefile spec for PowerLoggerPanedCSV (final)
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
import sys
import os

block_cipher = None

# collect matplotlib data (fonts, styles)
datas = collect_data_files('matplotlib')

# Add VISA runtime libraries if they exist
visa_dll_paths = []
possible_visa_paths = [
    r'C:\Program Files\IVI Foundation\VISA\Win64',
    r'C:\Program Files (x86)\IVI Foundation\VISA\Win64',
    r'C:\Program Files\IVI Foundation\VISA',
    r'C:\Program Files (x86)\IVI Foundation\VISA',
    r'C:\Windows\System32',
    r'C:\Windows\SysWOW64',
]

# Search recursively for VISA DLLs
for root_dir in possible_visa_paths:
    if os.path.exists(root_dir):
        for root, dirs, files in os.walk(root_dir):
            for file in files:
                if file.lower().endswith('.dll') and any(visa_name in file.lower() for visa_name in ['visa', 'ni-visa', 'agvisa', 'keysight']):
                    dll_path = os.path.join(root, file)
                    visa_dll_paths.append((dll_path, '.'))

# Also search common Windows directories
import glob
for pattern in [
    r'C:\Windows\System32\*.dll',
    r'C:\Windows\SysWOW64\*.dll',
]:
    for dll_file in glob.glob(pattern):
        if any(visa_name in os.path.basename(dll_file).lower() for visa_name in ['visa', 'ni-visa', 'agvisa', 'keysight']):
            visa_dll_paths.append((dll_file, '.'))

hiddenimports = [
    'pyvisa', 'pyvisa.highlevel', 'pyvisa.resources',
    'pyvisa.ctwrapper', 'pyvisa.ctwrapper.functions', 'pyvisa.ctwrapper.highlevel',
    'pyvisa.ctwrapper.types', 'pyvisa.ctwrapper.cthelper',
    'matplotlib.backends.backend_tkagg', 'matplotlib.backends.backend_agg',
    'matplotlib.figure', 'matplotlib.pyplot',
    'pandas',
    # openpyxl not required for CSV-only program, but keep if you later enable Excel export
    'openpyxl',
    'pyvisa.util', 'pyvisa.constants', 'pyvisa.errors', 'pyvisa.rname', 'pyvisa.attributes',
    'pyvisa.events', 'pyvisa.typing', 'pyvisa.thirdparty',
    'ctypes', 'ctypes.util', 'ctypes.wintypes',
    # 添加更多可能缺失的库
    'tkinter', 'tkinter.ttk', 'tkinter.scrolledtext', 'tkinter.filedialog',
    'tkinter.messagebox', 'tkinter.canvas',
    'threading', 'queue', 'collections.deque',
    'logging', 'traceback',
    # 确保 VISA 相关库都被包含
    'pyvisa_py', 'pyvisa-py', 'pyvisa-sim', 'pyvisa.testsuite',
    # 包含 pyvisa-py 的所有子模块
    'pyvisa_py.tcpip', 'pyvisa_py.serial', 'pyvisa_py.usb', 'pyvisa_py.gpib',
    'pyvisa_py.rname', 'pyvisa_py.util', 'pyvisa_py.sessions', 'pyvisa_py.highlevel',
]
# add all pyvisa submodules to be safe
hiddenimports += collect_submodules('pyvisa')
hiddenimports += collect_submodules('pyvisa.ctwrapper')
hiddenimports += collect_submodules('pyvisa_py')

a = Analysis(
    ['power_logger_paned_csv_final.py'],   # <-- 请确保文件名与此一致
    pathex=['.'],
    binaries=visa_dll_paths,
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
    name='功率计读取',
    debug=False,   # 发布版本关闭调试模式
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,    # keep False to improve compatibility
    console=False  # 发布版本不显示控制台
)
