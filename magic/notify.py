"""收更新跑完時叫你回來：響一聲、把命令列視窗叫到前面（工作列閃一下）、右下角跳一個提醒。

‧ Windows：MessageBeep、FlashWindowEx（工作列閃）、把縮小的命令列視窗還原；右下角的小提醒（Tk）。
‧ Mac：通知中心（osascript）＋ 叫出終端機。Linux：notify-send（有的話）＋ 響鈴。
‧ 全部都是「盡量」：做不到就算了，不會讓收更新失敗。
‧ 自動測試（MAGIC_NO_NOTIFY=1、pytest、雲端）不響、不跳。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

TOAST_SECONDS = 30


def enabled():
    return not (os.environ.get("MAGIC_NO_NOTIFY") or os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("CI"))


def beep(ok=True):
    try:
        if os.name == "nt":
            import winsound
            winsound.MessageBeep(0x40 if ok else 0x30)          # 資訊 / 警告的聲音
        else:
            sys.stdout.write("\a")
            sys.stdout.flush()
    except Exception:
        pass


def console_to_front():
    """命令列視窗：縮小了就還原、叫到前面；Windows 不讓搶前景時至少工作列會閃。"""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
            hwnd = k32.GetConsoleWindow()
            if not hwnd:
                return False
            if u32.IsIconic(hwnd):
                u32.ShowWindow(hwnd, 9)                            # SW_RESTORE

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                            ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
            fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 3 | 12, 0, 0)   # FLASHW_ALL | FLASHW_TIMERNOFG
            u32.FlashWindowEx(ctypes.byref(fi))
            u32.SetForegroundWindow(hwnd)
            return True
        except Exception:
            return False
    if sys.platform == "darwin":
        try:
            subprocess.Popen(["osascript", "-e", 'tell application "Terminal" to activate'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False
    return False


def system_notice(title, text):
    """作業系統的通知（Mac 通知中心、Linux notify-send）。Windows 用 toast()。"""
    try:
        if sys.platform == "darwin":
            t = text.replace('"', "'")
            s = title.replace('"', "'")
            subprocess.Popen(["osascript", "-e", f'display notification "{t}" with title "{s}" sound name "Glass"'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        if os.name != "nt" and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", title, text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    except Exception:
        pass
    return False


def toast(title, text, ok=True, seconds=TOAST_SECONDS):
    """右下角跳一個小提醒（最上層），按「知道了」或 seconds 秒後自己關掉。沒有畫面（雲端、SSH）就不跳。"""
    if os.name != "nt" and not os.environ.get("DISPLAY") and sys.platform != "darwin":
        return False
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:
        return False
    try:
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        bg, fg, bd = (("#ecfdf5", "#065f46", "#10b981") if ok else ("#fef2f2", "#991b1b", "#ef4444"))
        root.configure(bg=bd)
        box = tk.Frame(root, bg=bg, padx=16, pady=12)
        box.pack(padx=2, pady=2)
        tk.Label(box, text=title, bg=bg, fg=fg, font=("Microsoft JhengHei UI", 12, "bold"), anchor="w",
                 justify="left").pack(fill="x")
        tk.Label(box, text=text, bg=bg, fg="#111827", font=("Microsoft JhengHei UI", 10), anchor="w",
                 justify="left", wraplength=360).pack(fill="x", pady=(4, 8))
        tk.Button(box, text="知道了", command=root.destroy, relief="flat", bg=bd, fg="white",
                  activebackground=fg, activeforeground="white", padx=14, pady=2).pack(anchor="e")
        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"+{max(0, sw - w - 24)}+{max(0, sh - h - 72)}")      # 右下角（工作列上面）
        root.deiconify()
        root.lift()
        root.after(int(seconds * 1000), root.destroy)
        root.bind("<Escape>", lambda e: root.destroy())
        root.mainloop()
        return True
    except Exception:
        try:
            root.destroy()
        except Exception:
            pass
        return False


def attention(title, text, ok=True, popup=True):
    """叫你回來看：響一聲、命令列視窗叫到前面；popup=True 再跳提醒（Windows 右下角、Mac / Linux 系統通知）。"""
    if not enabled():
        return False
    beep(ok)
    console_to_front()
    if not popup:
        return True
    if os.name == "nt":
        toast(title, text, ok)
    elif not system_notice(title, text):
        toast(title, text, ok)
    return True
