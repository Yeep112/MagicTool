"""把檔案 / 資料夾從檔案總管拖進視窗（v0.111.0）。

只做 Windows：用系統本身的拖放訊息（WM_DROPFILES），不加套件、不開別的程式。Mac、Linux 的 install() 回傳 False，
其他照舊（按「選資料夾」「選檔案」）。拖進來的東西只在這台電腦上打開，和自己按「選檔案」一樣。

做法：告訴 Windows 這個視窗收檔案（DragAcceptFiles），再接手視窗的訊息處理（WndProc）：看到 WM_DROPFILES 就把路徑記下來，
其他訊息原封不動交回去。處理函式要一直留著（_KEEP），被 Python 回收的話視窗一收到訊息就會當掉。
訊息處理裡不碰 Tk（見 install 的說明）。
"""
from __future__ import annotations

import sys

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4
_KEEP = []                                   # 接手的處理函式：整個程式期間都不能被回收
_HOOKS = {}                                  # 視窗代號 → 原本的處理函式（關軟體時一定要還回去，見 _restore_all）
_LIBS = []


def _api():
    import ctypes
    from ctypes import wintypes
    if not _LIBS:                            # 自己開一份（不用 ctypes.windll 共用的那一份：在上面設參數型別會影響到別的程式碼）
        _LIBS.extend((ctypes.WinDLL("user32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")))
    u, sh, k = _LIBS
    lres = ctypes.c_ssize_t
    proc_t = ctypes.WINFUNCTYPE(lres, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    setp = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW          # 32 位元的 Python 沒有 …PtrW
    setp.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    setp.restype = ctypes.c_void_p
    u.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.CallWindowProcW.restype = lres
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.DefWindowProcW.restype = lres
    u.IsWindow.argtypes = [wintypes.HWND]
    sh.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
    sh.DragQueryFileW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_wchar_p, wintypes.UINT]
    sh.DragQueryFileW.restype = wintypes.UINT
    sh.DragFinish.argtypes = [ctypes.c_void_p]
    k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k.GlobalAlloc.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    return ctypes, u, sh, k, proc_t, setp


def _paths(ctypes, sh, hdrop):
    n = sh.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
    out = []
    for i in range(min(int(n), 500)):
        size = sh.DragQueryFileW(hdrop, i, None, 0) + 1
        buf = ctypes.create_unicode_buffer(size)
        sh.DragQueryFileW(hdrop, i, buf, size)
        if buf.value:
            out.append(buf.value)
    return out


POLL_MS = 300                                # 多久看一次有沒有拖進來的東西


def install(win, on_drop):
    """讓 win（Tk 的視窗）收得到拖進來的檔案：on_drop(路徑清單) 在主執行緒、平常的時機叫。→ 裝好沒。
    訊息處理（proc）裡面只把路徑記下來，**不碰 Tk**：那時候 Tk 正在處理訊息，從裡面再叫 Tk（after、改元件）會把 tkinter
    記的執行狀態弄亂，下一個按鈕事件就當掉。所以另外每 0.3 秒看一次有沒有記下來的（poll），有才叫 on_drop。"""
    if sys.platform != "win32":
        return False
    try:
        ctypes, u, sh, _k, proc_t, setp = _api()
        win.update_idletasks()
        hwnd = win.winfo_id()
    except Exception:                                       # noqa: BLE001 - 裝不起來就當作沒有這個功能
        return False
    state, box = {}, []

    def proc(h, msg, wp, lp):
        if msg == WM_DROPFILES:
            try:
                files = _paths(ctypes, sh, wp)
                if files:
                    box.append(files)
            except Exception:                               # noqa: BLE001
                pass
            try:
                sh.DragFinish(wp)
            except Exception:                               # noqa: BLE001
                pass
            return 0
        old = state.get("old")
        if not old:
            return u.DefWindowProcW(h, msg, wp, lp)
        return u.CallWindowProcW(old, h, msg, wp, lp)

    def poll():
        if getattr(win, "_drop_hook", None) is None:
            return
        while box:
            files = box.pop(0)
            try:
                on_drop(files)
            except Exception:                               # noqa: BLE001 - 開檔出錯不要讓拖放從此失效
                pass
        try:
            win._drop_poll = win.after(POLL_MS, poll)
        except Exception:                                   # noqa: BLE001 - 視窗關掉了
            pass

    new = proc_t(proc)
    _KEEP.append(new)
    sh.DragAcceptFiles(hwnd, True)
    state["old"] = setp(hwnd, GWLP_WNDPROC, ctypes.cast(new, ctypes.c_void_p))
    if not state["old"]:
        return False
    win._drop_hook = (hwnd, state["old"])
    win._drop_box = box
    win._drop_poll = win.after(POLL_MS, poll)
    if not _HOOKS:
        import atexit
        atexit.register(_restore_all)
    _HOOKS[hwnd] = state["old"]
    # 視窗不管怎麼關（包括沒有經過 App.close 的），關之前都把訊息處理還回去
    win.bind("<Destroy>", lambda e: uninstall(win) if e.widget is win else None, add="+")
    return True


def _restore_all():
    """關軟體時：還開著的視窗全部把訊息處理還回去。Python 收尾時會把上面的處理函式回收掉，
    視窗如果還指著它，Tk 最後關視窗時就會跳到已經不在的程式碼 → 關軟體時當掉。"""
    try:
        _ctypes, u, sh, _k, _t, setp = _api()
    except Exception:                                       # noqa: BLE001
        return
    for hwnd, old in list(_HOOKS.items()):
        try:
            if u.IsWindow(hwnd):
                setp(hwnd, GWLP_WNDPROC, old)
                sh.DragAcceptFiles(hwnd, False)
        except Exception:                                   # noqa: BLE001
            pass
    _HOOKS.clear()


def uninstall(win):
    """關視窗之前把訊息處理還回去。"""
    hook = getattr(win, "_drop_hook", None)
    if not hook or sys.platform != "win32":
        return
    win._drop_hook = None
    _HOOKS.pop(hook[0], None)
    try:
        win.after_cancel(win._drop_poll)
    except Exception:                                       # noqa: BLE001
        pass
    try:
        _ctypes, u, sh, _k, _t, setp = _api()
        if u.IsWindow(hook[0]):
            setp(hook[0], GWLP_WNDPROC, hook[1])
            sh.DragAcceptFiles(hook[0], False)
    except Exception:                                       # noqa: BLE001
        pass


def fake_drop(win, paths):
    """測試用：做一份和檔案總管一樣的資料（HDROP）丟給視窗，走的是真的那條路。→ 丟出去沒。"""
    if sys.platform != "win32" or not getattr(win, "_drop_hook", None):
        return False
    ctypes, u, _sh, k, _t, _setp = _api()
    from ctypes import wintypes

    class DROPFILES(ctypes.Structure):
        _fields_ = [("pFiles", wintypes.DWORD), ("x", wintypes.LONG), ("y", wintypes.LONG), ("fNC", wintypes.BOOL),
                    ("fWide", wintypes.BOOL)]
    data = ("\0".join(paths) + "\0\0").encode("utf-16-le")
    head = ctypes.sizeof(DROPFILES)
    h = k.GlobalAlloc(0x0042, head + len(data))             # GMEM_MOVEABLE | GMEM_ZEROINIT
    p = k.GlobalLock(h)
    df = DROPFILES.from_address(p)
    df.pFiles, df.fWide = head, 1
    ctypes.memmove(p + head, data, len(data))
    k.GlobalUnlock(h)
    return bool(u.PostMessageW(win._drop_hook[0], WM_DROPFILES, h, 0))   # 收到的那一邊會 DragFinish（釋放）
