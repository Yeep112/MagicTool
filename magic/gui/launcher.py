"""軟體啟動器（取自 LowTempAnalysis）：先顯示載入畫面，再載入 numpy / matplotlib / 分析功能，最後打開主視窗。

開始功能表與桌面捷徑執行的是：
    pythonw.exe -m magic app      （pythonw = 沒有黑色命令列視窗）

這個檔案刻意只在最上面匯入標準函式庫，讓載入畫面能在一秒內出現。
"""
from __future__ import annotations

import os
import sys
import time
import traceback

_T_PROCESS = time.perf_counter()     # 程式開始執行（開軟體時間的起點，logs/startup.log）

APP_ID = "Yeep.MagicTool"
APP_NAME = "Magic Tool 實驗分析"
TOOL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = os.path.join(TOOL_ROOT, "assets")


def data_dir():
    """和 magic.core.settings.data_dir() 相同（這裡只用標準函式庫，讓載入畫面先出現）。"""
    env = os.environ.get("MAGIC_DATA")
    if env:
        path = env
    elif os.environ.get("LOCALAPPDATA"):
        path = os.path.join(os.environ["LOCALAPPDATA"], "MagicTool")
    elif sys.platform == "darwin":
        path = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "MagicTool")
    else:
        path = os.path.join(os.path.expanduser("~"), ".magictool")
    os.makedirs(path, exist_ok=True)
    return path


def log_dir():
    path = os.path.join(data_dir(), "logs")
    os.makedirs(path, exist_ok=True)
    return path


def permission_hint(e):
    """macOS 的隱私權限制（文件 / 桌面 / 下載項目 / 外接硬碟）→ 說明怎麼允許。"""
    import errno
    if sys.platform == "darwin" and isinstance(e, OSError) and e.errno in (errno.EPERM, errno.EACCES):
        return ("\nmacOS 不允許 Magic Tool 讀這個位置：系統偏好設定 → 安全性與隱私 → 隱私權 →"
                "「檔案與檔案夾」或「完整磁碟取用權」，允許 Magic Tool（沒有的話按 ＋ 加入「應用程式」裡的 Magic Tool），再重開")
    return ""


def register_paths():
    """記下程式資料夾與 Python 的位置，讓任何地方的啟動檔（複製出去的 run_analysis.bat、捷徑）都找得到。
    檔案：%LOCALAPPDATA%\\MagicTool\\tool_path.txt、python_path.txt（系統預設編碼，cmd 讀得懂）"""
    try:
        d = data_dir()
        enc = "mbcs" if os.name == "nt" else "utf-8"
        exe_dir = os.path.dirname(sys.executable)
        py = os.path.join(exe_dir, "python.exe") if os.name == "nt" else sys.executable
        if not os.path.exists(py):
            py = sys.executable
        for name, value in (("tool_path.txt", TOOL_ROOT), ("python_path.txt", py)):
            with open(os.path.join(d, name), "w", encoding=enc, errors="replace") as f:
                f.write(value + "\n")
    except Exception:
        pass


LAST_CRASH = ""        # 上一次開啟是不是閃退（crash.log 最後一段有 Fatal Python error）→ 那次的時間；不是 = ""


LAST_HANG = False      # 上一次整個沒有反應、只好強制關掉 → True（v0.125.0；停在哪裡記在 logs/freeze.log）


def watch_hang(root):
    """整個停住再也沒回來的那種（v0.125.0，yeep-core 的 hang）：stallwatch 要等畫面回來才寫得出來，被強制關掉就什麼都沒有。
    停住超過 30 秒時由 Python 內建的看門的寫下停在哪一行，下次打開時搬進 logs/freeze.log。只有檔名、行號、函式名；
    只在這台電腦、不給 AI 連線讀（magic/ai/devinfo.py 沒有列它），使用者按「打包診斷」才會帶出去。"""
    from ..yeep_core import hang

    def note(text):
        global LAST_HANG
        LAST_HANG = True
        with open(os.path.join(log_dir(), "freeze.log"), "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")
    return hang.Watch(root, log_dir(), note, name=APP_NAME, crash=False, back=False).start()


def last_crash(path, tail=200_000):
    """crash.log 最後一段（最後一個「===== 時間 啟動」之後）有沒有閃退紀錄 → 那次啟動的時間；沒有 / 讀不到 → ""。"""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    i = text.rfind("===== ")
    if i < 0:
        return ""
    last = text[i:]
    if "Fatal Python error" not in last and "Windows fatal exception" not in last:
        return ""
    return last[6:25].strip()


def setup_environment():
    """1) pythonw 沒有 stdout/stderr → 導到 log 檔；
    2) 沒有先「啟用」conda 環境時，補上 DLL 搜尋路徑（numpy、scipy、Tk 需要）；
    3) Windows：高 DPI 不模糊、工作列使用本軟體的圖示。"""
    try:                                                   # v0.60：紀錄檔只留最近（30 天、每個最多 5 MB）
        from ..core.cleanup import trim_logs
        trim_logs(log_dir())
    except Exception:
        pass
    if sys.stdout is None or sys.stderr is None or os.path.basename(sys.executable).lower() == "pythonw.exe":
        try:
            f = open(os.path.join(log_dir(), "app.log"), "a", encoding="utf-8", buffering=1)
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')}  {sys.executable}\n")
            sys.stdout = sys.stderr = f
        except OSError:
            pass
    try:
        # 程式整個閃退（不是一般錯誤）時，把當時每個執行緒在做什麼寫進 crash.log，方便找原因
        import faulthandler
        global _CRASH_LOG, LAST_CRASH
        LAST_CRASH = last_crash(os.path.join(log_dir(), "crash.log"))
        _CRASH_LOG = open(os.path.join(log_dir(), "crash.log"), "a", encoding="utf-8")
        _CRASH_LOG.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} 啟動\n")
        _CRASH_LOG.flush()
        faulthandler.enable(file=_CRASH_LOG, all_threads=True)
    except Exception:
        pass
    if os.name == "nt":
        prefix = sys.prefix
        extra = [prefix, os.path.join(prefix, "Library", "mingw-w64", "bin"),
                 os.path.join(prefix, "Library", "usr", "bin"), os.path.join(prefix, "Library", "bin"),
                 os.path.join(prefix, "Scripts"), os.path.join(prefix, "bin")]
        extra = [p for p in extra if os.path.isdir(p)]
        os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])
        for p in extra:
            try:
                os.add_dll_directory(p)
            except (OSError, AttributeError):
                pass
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass
    if TOOL_ROOT not in sys.path:
        sys.path.insert(0, TOOL_ROOT)


def fatal(msg):
    """連 Tk 都起不來時：Windows 用原生訊息框、macOS 用 osascript；也寫進 error.log。"""
    print(msg, file=sys.stderr)
    try:
        with open(os.path.join(log_dir(), "error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')}\n{msg}\n")
    except OSError:
        pass
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, APP_NAME, 0x10)
        elif sys.platform == "darwin" and os.environ.get("MAGIC_LAUNCHER") != "macapp":   # App 的殼會自己顯示
            import subprocess
            subprocess.run(["osascript", "-e", "on run argv", "-e", "activate",
                            "-e", f'display alert "{APP_NAME}" message (item 1 of argv) as critical',
                            "-e", "end run", msg[:1500]], timeout=600)
    except Exception:
        pass


def _load_matplotlib():
    """matplotlib 載入時會替每一個圖形類別產生一大段說明文字（給 help() 看的），佔載入的四分之一：軟體用不到，先跳過。"""
    import matplotlib
    import matplotlib.artist as A
    keep = getattr(A, "kwdoc", None)
    try:
        if keep is not None:
            A.kwdoc = lambda *a, **k: ""
        matplotlib.use("TkAgg")
        import matplotlib.figure  # noqa: F401
        from matplotlib.backends import backend_tkagg  # noqa: F401
    finally:
        if keep is not None:
            A.kwdoc = keep


def _check_packages():
    """scipy、pandas 晚一點才載入，可是沒裝的話還是要在開軟體時就說（以前也是這樣）。只看有沒有，不載入。"""
    from importlib.util import find_spec
    for name in ("scipy", "pandas"):
        if find_spec(name) is None:
            raise ModuleNotFoundError(f"No module named '{name}'")


class Splash:
    """啟動載入畫面。"""
    W, H = 560, 300

    def __init__(self, root):
        import tkinter as tk
        self.tk = tk
        self.win = win = tk.Toplevel(root)
        if sys.platform != "darwin":             # macOS 的 Tk：無邊框視窗有時不會顯示、拿不到焦點，用一般小視窗
            win.overrideredirect(True)
        else:
            win.title(APP_NAME)
            win.resizable(False, False)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{self.W}x{self.H}+{(sw - self.W) // 2}+{(sh - self.H) // 2}")
        c = self.c = tk.Canvas(win, width=self.W, height=self.H, highlightthickness=0, bd=0, bg="#231d3a")
        c.pack(fill="both", expand=True)
        # v0.106.0：上面是顯微鏡下的薄片（和首頁同一張），下面一條深色
        self.img = None
        try:
            from PIL import ImageTk

            from . import art
            self.img = ImageTk.PhotoImage(art.hero(self.W, 206), master=win)
            c.create_image(0, 0, image=self.img, anchor="nw")
        except Exception:
            c.create_rectangle(0, 0, self.W, 206, fill="#5b4f94", width=0)
        fam = self._font_family()
        c.create_text(28, 128, text=APP_NAME, anchor="w", fill="white", font=(fam, 26, "bold"))
        try:
            from .. import __version__
        except Exception:
            __version__ = ""
        c.create_text(30, 164, text=f"實驗分析　v{__version__}", anchor="w", fill="#e4def5", font=(fam, 10))
        self.msg = c.create_text(28, 238, text="啟動中…", anchor="w", fill="#e4def5", font=(fam, 10))
        c.create_rectangle(28, 262, self.W - 28, 266, fill="#40376a", width=0)
        self.bar = c.create_rectangle(28, 262, 28, 266, fill="#3fc6ca", width=0)
        from .tkpump import pump_events
        pump_events(win, 0.3)                       # 先把載入畫面畫出來（不用 update()：Mac 偶爾停不下來）

    def _font_family(self):
        try:
            from tkinter import font as tkfont
            fams = set(tkfont.families())
            for f in ("Microsoft JhengHei UI", "Microsoft JhengHei", "PingFang TC", "Heiti TC", "Noto Sans CJK TC"):
                if f in fams:
                    return f
        except Exception:
            pass
        return "TkDefaultFont"

    def step(self, text, frac):
        self.c.itemconfigure(self.msg, text=text)
        self.c.coords(self.bar, 28, 262, 28 + int((self.W - 56) * frac), 266)
        from .tkpump import pump_events
        pump_events(self.win, 0.1)

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


def main(open_path=None, check_updates=True, start=None):
    setup_environment()
    try:
        import tkinter as tk
    except Exception as e:
        fatal(f"無法載入 tkinter：{e}\n\n請確認使用的是 Anaconda 的 Python（{sys.executable}）。")
        return 1

    try:
        root = tk.Tk()
    except Exception as e:
        fatal(f"無法開啟視窗（Tk）：{e}\n\n如果是 macOS，請確認使用的是 Anaconda 的 Python；"
              "詳細紀錄在 ~/Library/Application Support/MagicTool/logs/")
        return 1
    root.withdraw()
    root.title(APP_NAME)
    try:
        if os.name == "nt":
            root.iconbitmap(default=os.path.join(ASSETS, "icon.ico"))
        root._magic_icon = tk.PhotoImage(file=os.path.join(ASSETS, "icon_256.png"))
        root.iconphoto(True, root._magic_icon)
    except Exception:
        pass
    splash = Splash(root)
    t0 = time.time()
    from . import startup_trace
    trace = startup_trace.start(root, os.path.join(log_dir(), "startup.log"), t_process=_T_PROCESS)
    import gc
    gc.disable()                         # v0.115：載入時會產生幾十萬個不會丟掉的物件，一邊載入一邊回收只是浪費時間（視窗出來後打開）
    try:
        # v0.115.0：只載入「看到視窗」需要的。scipy（佔載入時間的一半以上）、pandas 等視窗出來之後在背景載入（App.start_background）
        tp = time.perf_counter()
        splash.step("載入繪圖（numpy、matplotlib）…", 0.15)
        import numpy  # noqa: F401
        trace.phase("載入 numpy", tp)
        tp = time.perf_counter()
        _load_matplotlib()
        trace.phase("載入 matplotlib", tp)
        tp = time.perf_counter()
        splash.step("載入分析功能…", 0.55)
        _check_packages()
        register_paths()                 # 套件都在才記下這個 Python
        from .app import App, prepare
        prepare(root)
        trace.phase("載入分析功能", tp)
        tp = time.perf_counter()
        splash.step("建立視窗…", 0.75)
        app = App(root, open_path, check_updates=check_updates, start=start, hold=True)
        trace.phase("建立主視窗（第一頁）", tp)
        # 載入畫面至少停留一下，避免一閃而過（v0.115：不再多停下來畫一次「完成」，那 0.1 秒直接給主視窗）
        remain = 0.5 - (time.time() - t0)
        if remain > 0:
            time.sleep(remain)
    except Exception:
        tb = traceback.format_exc()
        print(tb, file=sys.stderr)
        splash.close()
        log = os.path.join(log_dir(), "error.log")
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')}\n{tb}")
        except OSError:
            pass
        from tkinter import messagebox
        if messagebox.askyesno(APP_NAME, f"啟動失敗：\n\n{tb.strip().splitlines()[-1]}\n\n詳細記錄：{log}\n\n"
                                         "要把錯誤紀錄打包成 zip（放在桌面），方便傳給維護軟體的人嗎？", icon="error"):
            _offer_report(None)
        root.destroy()
        return 1
    tp = time.perf_counter()
    splash.close()
    root.deiconify()
    root.lift()
    try:
        root.state("zoomed")            # Windows：最大化開啟
    except Exception:
        pass
    if sys.platform == "darwin":                       # macOS 沒有 zoomed：直接放到螢幕大小（扣掉選單列、Dock）
        try:
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            root.geometry(f"{sw}x{max(sh - 110, 600)}+0+25")
        except Exception:
            pass
    root.focus_force()
    root.report_callback_exception = _report_callback(root)
    root.after(400, lambda: set_taskbar_relaunch(root))
    if sys.platform == "darwin":
        def _refresh():
            try:
                from ..install import refresh_mac_app
                refresh_mac_app()
            except Exception:
                pass
        root.after(3000, _refresh)              # 舊版的 Magic Tool.app 自動換成新版的啟動腳本
    if start == "story":                        # v0.101：一顆樣品從頭到尾（視窗放好之後才開始）
        from .story import begin
        root.after(1200, lambda: begin(app))
    trace.phase("打開視窗", tp)
    trace.mainloop_started()                    # 記下視窗第一次排版、畫完花多久（logs/startup.log）
    root.after_idle(app.start_background)       # 視窗畫好了：背景工作開始做、載入 scipy
    try:
        watch = watch_hang(root)
    except Exception:
        watch = None
    root.mainloop()
    if watch is not None:
        watch.stop()                            # 正常關掉：不算停住
    return 0


def set_taskbar_relaunch(root):
    """讓工作列上「釘選」的圖示能直接啟動本軟體。

    Windows 預設會把 pythonw.exe（沒有參數）釘選上去，點了什麼都不會發生；
    這裡在視窗上寫入 AppUserModel 的 RelaunchCommand → 釘選後執行 MagicTool.pyw。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        import uuid
        from ctypes import wintypes
        from ..install import pythonw_path  # noqa

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                        ("Data4", ctypes.c_ubyte * 8)]

        def guid(text):
            u = uuid.UUID(text)
            g = GUID(u.time_low, u.time_mid, u.time_hi_version)
            for i, b in enumerate(u.bytes[8:]):
                g.Data4[i] = b
            return g

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", ctypes.c_ulong)]

        class PROPVARIANT(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                        ("r3", ctypes.c_ushort), ("pwszVal", ctypes.c_wchar_p), ("pad", ctypes.c_void_p)]

        hwnd = int(root.wm_frame(), 16) or ctypes.windll.user32.GetParent(root.winfo_id())
        store = ctypes.c_void_p()
        iid = guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")              # IID_IPropertyStore
        hr = ctypes.windll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(iid),
                                                               ctypes.byref(store))
        if hr != 0 or not store:
            return False
        vtbl = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY),
                                       ctypes.POINTER(PROPVARIANT))(vtbl[6])
        commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        fmt = guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")              # PKEY_AppUserModel_*
        pyw = os.path.join(TOOL_ROOT, "MagicTool.pyw")
        values = [(2, f'"{pythonw_path()}" "{pyw}"'),                    # RelaunchCommand
                  (4, APP_NAME),                                          # RelaunchDisplayNameResource
                  (3, os.path.join(ASSETS, "icon.ico")),                  # RelaunchIconResource
                  (5, APP_ID)]                                            # ID
        keep = []
        for pid, text in values:
            key, var = PROPERTYKEY(fmt, pid), PROPVARIANT()
            var.vt = 31                                                   # VT_LPWSTR
            var.pwszVal = text
            keep.append((key, var))
            set_value(store, ctypes.byref(key), ctypes.byref(var))
        commit(store)
        release(store)
        return True
    except Exception as e:
        print(f"設定工作列釘選失敗：{e}", file=sys.stderr)
        return False


def _offer_report(parent):
    from tkinter import messagebox
    try:
        from ..core.report import make_report, open_folder
        fp = make_report()
        messagebox.showinfo(APP_NAME, f"已存好：\n{fp}\n\n把這個 zip 傳給維護軟體的人就可以了。", parent=parent)
        open_folder(fp.parent)
    except Exception as e:
        messagebox.showerror(APP_NAME, f"打包失敗：{e}", parent=parent)


def _report_callback(root):
    """介面操作中發生未預期錯誤時：寫 log + 跳出提示，不會整個關掉。"""
    def handler(exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        print(text, file=sys.stderr)
        log = os.path.join(log_dir(), "error.log")
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}")
        except OSError:
            pass
        try:
            from tkinter import messagebox
            if messagebox.askyesno(APP_NAME, f"發生錯誤：{val}\n\n詳細記錄：{log}\n\n"
                                             "要把錯誤紀錄打包成 zip（放在桌面），方便傳給維護軟體的人嗎？"
                                             "（也可以之後在 ⚙ 設定 → 連線與更新 打包）", icon="error", parent=root):
                _offer_report(root)
        except Exception:
            pass
    return handler


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
