#!/usr/bin/env python3
# power_logger_paned_csv_final.py
"""
Power Logger — PanedWindow + CSV (final)
- 保存 minimal CSV: elapsed_s, slot1_W, slot2_W
- READ:POWer:ALL? (binary) 优先 -> fallback INIT+FETCh CSV (wait ATIMe)
- Start 时立即在选定目录创建 CSV
- 绘图批量更新 + 更实时刷新
- Suppress libpng iCCP warnings
"""

import threading
import time
import datetime
import math
import os
import csv
import warnings
import sys
import traceback
import logging
from collections import deque
from queue import Queue, Empty
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import atexit

# 屏蔽 libpng iCCP 警告（临时）；推荐升级 pillow/matplotlib 或修图片
warnings.filterwarnings("ignore", message=".*iCCP.*")

# 设置详细的调试日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('powermeter_debug.log', mode='a', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)  # 也输出到控制台
    ]
)

logger = logging.getLogger(__name__)

# 在启动时记录环境信息
logger.info("=" * 60)
logger.info("功率计程序启动")
logger.info(f"Python 版本: {sys.version}")
logger.info(f"当前工作目录: {os.getcwd()}")

try:
    import pyvisa as visa
    logger.info(f"PyVISA 版本: {visa.__version__}")
    logger.info(f"PyVISA 位置: {visa.__file__}")
except ImportError as e:
    logger.error(f"无法导入 PyVISA: {e}")
    raise

# 检查是否在 PyInstaller 环境中运行
if getattr(sys, 'frozen', False):
    logger.info("运行在 PyInstaller 打包环境中")
    logger.info(f"sys.frozen: {getattr(sys, 'frozen', False)}")
    logger.info(f"sys._MEIPASS: {getattr(sys, '_MEIPASS', 'Not set')}")
else:
    logger.info("运行在普通 Python 环境中")

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

# 如果你想快速打开手册（已上传），路径：
MANUAL_PDF_PATH = "/mnt/data/2e7b7884-358d-4c1f-aa41-3e61e5bac509.pdf"

# ---------------- helpers ----------------
def timestamped_filename(base, ext=".csv"):
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{base}_{ts}{ext}"

def parse_vals_from_string(s):
    if s is None:
        return []
    ss = str(s).strip().replace('"','').replace('|', ',')
    parts = [p.strip() for p in ss.split(',') if p.strip()!='']
    out = []
    for p in parts:
        num = ''
        for ch in p:
            if ch in '0123456789.-+eE':
                num += ch
            else:
                break
        try:
            out.append(float(num) if num != '' else None)
        except Exception:
            out.append(None)
    return out

# ---------------- instrument wrapper ----------------
class PowerInstrument:
    def __init__(self, resource_str=None, timeout_ms=5000):
        self.resource_str = resource_str
        self.inst = None
        self.timeout_ms = int(timeout_ms)

        # 详细的 VISA 后端初始化调试
        logger.info("开始初始化 VISA ResourceManager...")

        # 尝试不同的后端并记录详细信息
        # 在打包环境中，优先使用 pyvisa-py 后端，因为它不需要系统 VISA 库
        if getattr(sys, 'frozen', False):
            # 在打包环境中，只使用 pyvisa-py 后端
            backends_to_try = ['@py']
            logger.info("运行在打包环境中，仅尝试 pyvisa-py 后端")
        else:
            # 在开发环境中，尝试所有后端
            backends_to_try = ['@py', '@sim', '']  # '' 为默认后端

        self.rm = None
        self.backend_used = None

        for backend in backends_to_try:
            try:
                backend_name = backend if backend else 'default'
                logger.info(f"尝试使用 VISA 后端: {backend_name}")

                # 特别处理 pyvisa-py 后端
                if backend == '@py':
                    logger.info("尝试导入 pyvisa-py...")
                    try:
                        import pyvisa_py
                        logger.info(f"pyvisa-py 版本: {pyvisa_py.__version__}")
                        logger.info(f"pyvisa-py 位置: {pyvisa_py.__file__}")
                    except ImportError:
                        logger.warning("pyvisa-py 未安装，尝试使用此后端可能会失败")

                self.rm = visa.ResourceManager(backend)
                self.backend_used = backend_name
                logger.info(f"成功使用 VISA 后端: {backend_name}")
                break
            except Exception as e:
                logger.warning(f"使用 VISA 后端 {backend_name} 失败: {e}")
                logger.debug(f"详细错误信息: {traceback.format_exc()}")
                continue

        if self.rm is None:
            error_msg = "无法初始化任何 VISA 后端"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        # 记录 ResourceManager 信息
        try:
            logger.info(f"ResourceManager 类型: {type(self.rm)}")
            logger.info(f"ResourceManager 属性: {dir(self.rm)}")

            # 尝试列出资源
            try:
                resources = self.rm.list_resources()
                logger.info(f"找到的 VISA 资源: {resources}")
            except Exception as e:
                logger.warning(f"列出 VISA 资源时出错: {e}")
                logger.debug(f"详细错误信息: {traceback.format_exc()}")

        except Exception as e:
            logger.warning(f"获取 ResourceManager 信息时出错: {e}")

    def open(self, resource_str=None):
        if resource_str:
            self.resource_str = resource_str
        if not self.resource_str:
            raise ValueError("No resource string provided")

        logger.info(f"尝试打开资源: {self.resource_str}")
        logger.info(f"使用超时: {self.timeout_ms} ms")
        logger.info(f"使用 VISA 后端: {self.backend_used}")

        try:
            self.inst = self.rm.open_resource(self.resource_str, timeout=self.timeout_ms)
            logger.info(f"成功打开资源: {self.resource_str}")
            logger.info(f"实例类型: {type(self.inst)}")
        except Exception as e:
            logger.error(f"打开资源失败: {e}")
            logger.debug(f"详细错误信息: {traceback.format_exc()}")
            raise

        try:
            self.inst.read_termination = '\n'
            self.inst.write_termination = '\n'
            logger.info("设置读写终止符为 '\\n'")
        except Exception as e:
            logger.warning(f"设置终止符失败: {e}")
            logger.debug(f"详细错误信息: {traceback.format_exc()}")

        # 尝试查询设备信息
        try:
            logger.info("尝试查询设备 IDN...")
            idn = self.query("*IDN?")
            logger.info(f"设备 IDN: {idn}")
            return idn.strip()
        except Exception as e:
            logger.error(f"查询设备 IDN 失败: {e}")
            logger.debug(f"详细错误信息: {traceback.format_exc()}")
            raise

    def close(self):
        try:
            if self.inst:
                self.inst.close()
        except Exception:
            pass

    def write(self, cmd):
        logger.debug(f"发送命令: {cmd}")
        try:
            result = self.inst.write(cmd)
            logger.debug(f"命令发送成功: {cmd}")
            return result
        except Exception as e:
            logger.error(f"发送命令失败 '{cmd}': {e}")
            logger.debug(f"详细错误信息: {traceback.format_exc()}")
            raise

    def query(self, cmd):
        logger.debug(f"查询命令: {cmd}")
        try:
            result = self.inst.query(cmd)
            logger.debug(f"查询成功 '{cmd}': {result}")
            return result
        except Exception as e:
            logger.error(f"查询失败 '{cmd}': {e}")
            logger.debug(f"详细错误信息: {traceback.format_exc()}")
            raise

    def query_binary_values_safe(self, cmd, **kwargs):
        """如果后端支持 query_binary_values 则返回 list，否则抛异常"""
        if not hasattr(self.inst, 'query_binary_values'):
            raise RuntimeError("query_binary_values not available on this backend")
        return self.inst.query_binary_values(cmd, **kwargs)

    def read_two_slots(self):
        """
        返回 (slot1_w, slot2_w, note)
        优先:
          1) READ:POWer:ALL? (binary block -> parse)
          2) READ:POWer:ALL? (text -> parse)
        退而求其次:
          INITiate:IMMediate -> wait ATIMe -> FETCh:POWer:ALL:CSV?
        最后兜底:
          分别 READ1/READ2 读取（若支持）
        """
        # 1) try READ:POWer:ALL? binary via query_binary_values
        try:
            try:
                vals = self.query_binary_values_safe('READ:POWer:ALL?', datatype='f', is_big_endian=False)
                if vals and len(vals) >= 1:
                    v1 = vals[0]
                    v2 = vals[1] if len(vals) >= 2 else None
                    return v1, v2, 'READ:POWer:ALL? (binary)'
            except Exception:
                # try text form
                try:
                    resp = self.query('READ:POWer:ALL?')
                    parsed = parse_vals_from_string(resp)
                    if parsed:
                        v1 = parsed[0] if len(parsed) >= 1 else None
                        v2 = parsed[1] if len(parsed) >= 2 else None
                        return v1, v2, 'READ:POWer:ALL? (text)'
                except Exception:
                    pass
        except Exception:
            pass

        # 2) fallback: INITiate:IMMediate -> wait ATIMe -> FETCh:POWer:ALL:CSV?
        atime_s = 0.005
        try:
            # try querying averaging time
            try:
                resp_at = self.query('SENSe1:POWer:ATIMe?')
                if resp_at is not None:
                    atime_s = float(str(resp_at).strip())
            except Exception:
                try:
                    resp_at = self.query('SENSe:POWer:ATIMe?')
                    if resp_at is not None:
                        atime_s = float(str(resp_at).strip())
                except Exception:
                    pass
        except Exception:
            pass

        # trigger one immediate measurement
        try:
            try:
                self.write('INITiate:IMMediate')
            except Exception:
                try:
                    self.write(':INITiate:IMMediate')
                except Exception:
                    pass
        except Exception:
            pass

        time.sleep(max(0.002, atime_s + 0.002))

        try:
            resp = self.query('FETCh:POWer:ALL:CSV?')
            parsed = parse_vals_from_string(resp)
            v1 = parsed[0] if len(parsed) >= 1 else None
            v2 = parsed[1] if len(parsed) >= 2 else None
            return v1, v2, 'INIT+FETCh:ALL:CSV?'
        except Exception:
            pass

        # final fallback: per-slot READ
        try:
            v1 = None; v2 = None
            try:
                r1 = self.query('READ1:POWer:DC?')
                v1 = parse_vals_from_string(r1)[0] if r1 is not None else None
            except Exception:
                try:
                    r1 = self.query('READ:POWer:DC?')
                    v1 = parse_vals_from_string(r1)[0] if r1 is not None else None
                except Exception:
                    v1 = None
            try:
                r2 = self.query('READ2:POWer:DC?')
                v2 = parse_vals_from_string(r2)[0] if r2 is not None else None
            except Exception:
                v2 = None
            return v1, v2, 'per-slot fallback'
        except Exception as e:
            return None, None, f'ERR:{e}'

# ---------------- logger thread ----------------
class LoggerThread(threading.Thread):
    def __init__(self, instr: PowerInstrument, duration_s, interval_s, csv_file_handle,
                 csv_writer, csv_lock, out_queue: Queue, status_cb=None,
                 unit='W', fsync_every=10):
        super().__init__(daemon=True)
        self.instr = instr
        self.duration_s = float(duration_s)
        self.interval_s = float(interval_s)
        self.csv_file_handle = csv_file_handle
        self.csv_writer = csv_writer
        self.csv_lock = csv_lock
        self.out_q = out_queue
        self.stop_event = threading.Event()
        self.status_cb = status_cb
        self.unit = unit
        self._written_lines = 0
        self._fsync_every = fsync_every

    def run(self):
        start_t = time.time()
        end_t = start_t + self.duration_s
        n = 0
        while (time.time() < end_t) and (not self.stop_event.is_set()):
            t0 = time.time()
            elapsed = t0 - start_t
            try:
                v1_w, v2_w, note = self.instr.read_two_slots()
            except Exception as e:
                v1_w, v2_w, note = None, None, f"EX:{e}"
            # write minimal CSV row: elapsed_s, slot1, slot2
            if self.csv_writer is not None and self.csv_file_handle is not None:
                row = [
                    f"{elapsed:.6f}",
                    (f"{v1_w:.12e}" if v1_w is not None else ""),
                    (f"{v2_w:.12e}" if v2_w is not None else "")
                ]
                try:
                    with self.csv_lock:
                        self.csv_writer.writerow(row)
                        # flush each line to stream buffer
                        self.csv_file_handle.flush()
                        self._written_lines += 1
                        if self._written_lines % self._fsync_every == 0:
                            try:
                                os.fsync(self.csv_file_handle.fileno())
                            except Exception:
                                pass
                except Exception as e:
                    if self.status_cb:
                        self.status_cb(f"CSV write error: {e}")
            # push slot1 to plot queue
            if self.out_q:
                try:
                    self.out_q.put_nowait((elapsed, v1_w))
                except Exception:
                    pass
            n += 1
            if self.status_cb:
                try:
                    self.status_cb(f"#{n} t={elapsed:.3f}s slot1={v1_w} slot2={v2_w} ({note})")
                except Exception:
                    pass
            # sleep for interval accounting for elapsed time
            dt = time.time() - t0
            to_sleep = self.interval_s - dt
            if to_sleep > 0:
                time.sleep(to_sleep)
            else:
                if self.status_cb:
                    try:
                        self.status_cb("Warning: read slower than requested interval")
                    except Exception:
                        pass
        if self.status_cb:
            try:
                self.status_cb(f"采集结束，共 {n} 点")
            except Exception:
                pass

    def stop(self):
        self.stop_event.set()

# ---------------- GUI ----------------
class PowerLoggerApp:
    MAX_PLOT_POINTS = 5000
    REDRAW_INTERVAL_MS = 100

    def __init__(self, root):
        self.root = root
        root.title("Power Logger — final")
        topf = ttk.Frame(root, padding=6)
        topf.grid(row=0, column=0, sticky='nsew')
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        ttk.Label(topf, text="VISA resource:").grid(row=0, column=0, sticky='w')
        self.resource_entry = ttk.Entry(topf, width=48)
        self.resource_entry.grid(row=0, column=1, sticky='we', padx=4)
        self.resource_entry.insert(0, 'TCPIP0::192.168.1.100::inst0::INSTR')
        ttk.Button(topf, text="List", command=self.list_resources).grid(row=0, column=2, padx=4)
        ttk.Button(topf, text="Connect", command=self.connect).grid(row=0, column=3, padx=4)
        ttk.Button(topf, text="Disconnect", command=self.disconnect).grid(row=0, column=4, padx=4)
        topf.columnconfigure(1, weight=1)

        ttk.Label(topf, text="Total time (s):").grid(row=1, column=0, sticky='w', pady=6)
        self.total_entry = ttk.Entry(topf, width=10); self.total_entry.grid(row=1, column=1, sticky='w'); self.total_entry.insert(0,"10")
        ttk.Label(topf, text="Interval (s):").grid(row=1, column=2, sticky='w')
        self.interval_entry = ttk.Entry(topf, width=10); self.interval_entry.grid(row=1, column=3, sticky='w'); self.interval_entry.insert(0,"0.1")
        ttk.Label(topf, text="Save base name:").grid(row=2, column=0, sticky='w', pady=6)
        self.base_entry = ttk.Entry(topf, width=30); self.base_entry.grid(row=2, column=1, sticky='w', padx=4)
        ttk.Button(topf, text="Choose folder...", command=self.choose_folder).grid(row=2, column=2, padx=4)
        self.folder_label = ttk.Label(topf, text="Folder: (not selected)"); self.folder_label.grid(row=2, column=3, columnspan=3, sticky='w')

        self.start_btn = ttk.Button(topf, text="Start", command=self.start_acq, state='disabled'); self.start_btn.grid(row=3, column=0, pady=8)
        self.stop_btn  = ttk.Button(topf, text="Stop",  command=self.stop_acq, state='disabled'); self.stop_btn.grid(row=3, column=1, pady=8)
        self.save_btn  = ttk.Button(topf, text="Flush CSV", command=self.save_now); self.save_btn.grid(row=3, column=2, pady=8)
        self.clear_btn = ttk.Button(topf, text="Clear plot", command=self.clear_plot); self.clear_btn.grid(row=3, column=3, pady=8)
        self.conn_status = tk.StringVar(value="Not connected"); ttk.Label(topf, textvariable=self.conn_status).grid(row=3, column=4, columnspan=2, sticky='w')

        paned = ttk.PanedWindow(root, orient=tk.VERTICAL); paned.grid(row=1, column=0, sticky='nsew', padx=6, pady=(0,6))
        plotf = ttk.Frame(paned); plotf.columnconfigure(0, weight=1); plotf.rowconfigure(0, weight=1)
        self.fig = Figure(figsize=(6,3)); self.ax = self.fig.add_subplot(111); self.ax.set_xlabel("Elapsed (s)"); self.ax.set_ylabel("Power (W)"); self.ax.grid(True)
        self.line, = self.ax.plot([], [], linewidth=1, marker='.', markersize=3)
        self.canvas = FigureCanvasTkAgg(self.fig, master=plotf); self.canvas.get_tk_widget().grid(row=0, column=0, sticky='nsew')
        paned.add(plotf, weight=3)
        logf = ttk.Frame(paned); logf.columnconfigure(0, weight=1); logf.rowconfigure(0, weight=1)
        self.log_widget = ScrolledText(logf, height=8, state='disabled'); self.log_widget.grid(row=0, column=0, sticky='nsew')
        paned.add(logf, weight=1)

        self.instr = None
        self.plot_q = Queue()
        self.plot_x = deque(maxlen=self.MAX_PLOT_POINTS)
        self.plot_y = deque(maxlen=self.MAX_PLOT_POINTS)
        self.logger_thread = None
        self.csv_file = None
        self.csv_writer = None
        self.csv_lock = threading.Lock()
        self.folder = None
        self.min_interval = 0.001
        self.root = root
        self._last_draw_ts = 0.0

        self.root.after(self.REDRAW_INTERVAL_MS, self._update_plot)
        atexit.register(self._cleanup)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def log(self, txt):
        ts = datetime.datetime.now().isoformat(timespec='milliseconds')
        self.log_widget.configure(state='normal'); self.log_widget.insert('end', f"[{ts}] {txt}\n"); self.log_widget.see('end'); self.log_widget.configure(state='disabled')

    def list_resources(self):
        try:
            try: rm = visa.ResourceManager('@py')
            except Exception: rm = visa.ResourceManager()
            res = rm.list_resources()
            if not res: messagebox.showinfo("VISA", "No resources found."); return
            sel = res[0]; self.resource_entry.delete(0, tk.END); self.resource_entry.insert(0, sel); self.log(f"Found {len(res)} resource(s). Selected: {sel}")
        except Exception as e:
            messagebox.showerror("List resources error", str(e)); self.log(f"List resources error: {e}")

    def connect(self):
        r = self.resource_entry.get().strip()
        if not r: messagebox.showwarning("Connect", "Please enter VISA resource string."); return
        try:
            self.instr = PowerInstrument(resource_str=r, timeout_ms=5000)
            idn = self.instr.open()
            self.conn_status.set(f"Connected: {idn}"); self.log(f"Connected to {idn}")
            idn_up = idn.upper()
            if "N775" in idn_up or "N776" in idn_up:
                self.min_interval = 0.002; self.log("Detected N775x -> min interval set to 2 ms")
            else:
                self.min_interval = 0.001; self.log(f"Device detected -> default min interval {self.min_interval*1000:.1f} ms")
            self.start_btn.config(state='normal')
        except Exception as e:
            messagebox.showerror("Connect failed", f"{e}"); self.log(f"Connect failed: {e}"); self.instr = None; self.conn_status.set("Not connected")

    def disconnect(self):
        try:
            if self.instr: self.instr.close(); self.log("Disconnected instrument")
        except Exception: pass
        self.instr = None; self.conn_status.set("Not connected"); self.start_btn.config(state='disabled')

    def choose_folder(self):
        d = filedialog.askdirectory()
        if d: self.folder = d; self.folder_label.config(text=f"Folder: {d}")

    def start_acq(self):
        if not self.instr:
            messagebox.showwarning("Start", "Please connect to instrument first."); return
        try:
            duration = float(self.total_entry.get()); interval = float(self.interval_entry.get())
        except Exception:
            messagebox.showwarning("Params", "Please enter numeric total time and interval."); return
        if interval < self.min_interval:
            messagebox.showwarning("Interval too small", f"Minimum allowed interval: {self.min_interval} s"); return
        base = self.base_entry.get().strip() or "power_log"
        folder = self.folder if self.folder else "."
        fname = timestamped_filename(base, ext=".csv")
        fullpath = os.path.join(folder, fname)
        try:
            f = open(fullpath, 'w', newline='', encoding='utf-8')
            writer = csv.writer(f)
            writer.writerow(['elapsed_s','slot1_W','slot2_W'])
            f.flush(); os.fsync(f.fileno())
        except Exception as e:
            messagebox.showerror("File open failed", f"Cannot open file for writing: {e}"); return
        self.csv_file = f; self.csv_writer = writer
        # start logger thread
        self.logger_thread = LoggerThread(instr=self.instr, duration_s=duration, interval_s=interval,
                                          csv_file_handle=self.csv_file, csv_writer=self.csv_writer,
                                          csv_lock=self.csv_lock, out_queue=self.plot_q,
                                          status_cb=lambda s: self.root.after(0, self.log, s))
        self.logger_thread.start()
        self.start_btn.config(state='disabled'); self.stop_btn.config(state='normal')
        self.log(f"Acquisition started. Streaming CSV to: {fullpath}")

    def stop_acq(self):
        if self.logger_thread:
            self.logger_thread.stop(); self.logger_thread = None
        if self.csv_file:
            try:
                with self.csv_lock:
                    self.csv_file.flush(); os.fsync(self.csv_file.fileno()); self.csv_file.close()
            except Exception:
                pass
            self.log("CSV file closed."); self.csv_file = None; self.csv_writer = None
        self.start_btn.config(state='normal'); self.stop_btn.config(state='disabled'); self.log("Acquisition stopped by user")

    def save_now(self):
        if self.csv_file:
            try:
                with self.csv_lock:
                    self.csv_file.flush(); os.fsync(self.csv_file.fileno())
                messagebox.showinfo("Saved", "Current CSV flushed to disk."); self.log("Flushed CSV to disk.")
            except Exception as e:
                messagebox.showerror("Flush failed", str(e)); self.log(f"Flush failed: {e}")
        else:
            messagebox.showinfo("No file", "No active CSV file. Start acquisition to create CSV.")

    def clear_plot(self):
        self.plot_x.clear(); self.plot_y.clear(); self.line.set_data([], []); self.ax.relim(); self.ax.autoscale_view(); self.canvas.draw_idle(); self.log("Plot cleared")

    def _update_plot(self):
        updated = False
        batch_x = []; batch_y = []
        try:
            while True:
                elapsed, val = self.plot_q.get_nowait()
                batch_x.append(elapsed); batch_y.append(val if val is not None else float('nan'))
        except Empty:
            pass
        if batch_x:
            self.plot_x.extend(batch_x); self.plot_y.extend(batch_y); updated = True
        if updated and self.plot_x:
            xs = list(self.plot_x); ys = list(self.plot_y)
            now = time.time()
            if now - self._last_draw_ts >= (self.REDRAW_INTERVAL_MS / 1000.0):
                self.line.set_data(xs, ys)
                try:
                    self.ax.relim(); self.ax.autoscale_view()
                except Exception:
                    pass
                # 更及时的绘制：draw + update_idletasks
                try:
                    self.canvas.draw()
                    self.canvas.get_tk_widget().update_idletasks()
                except Exception:
                    pass
                self._last_draw_ts = now
                last = ys[-1]
                self.conn_status.set(f"Last: {last}")
        self.root.after(self.REDRAW_INTERVAL_MS, self._update_plot)

    def _cleanup(self):
        try:
            if self.logger_thread:
                self.logger_thread.stop()
            if self.csv_file:
                with self.csv_lock:
                    self.csv_file.flush(); os.fsync(self.csv_file.fileno()); self.csv_file.close()
        except Exception:
            pass
        try:
            if self.instr:
                self.instr.close()
        except Exception:
            pass

    def _on_close(self):
        self._cleanup(); self.root.destroy()

def main():
    root = tk.Tk(); app = PowerLoggerApp(root); root.geometry("1100x700"); root.minsize(900,500); root.mainloop()

if __name__ == "__main__":
    main()
