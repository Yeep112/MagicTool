"""把圖複製到剪貼簿（v0.111.0）：圖上面工具列的 ⧉、Ctrl+Shift+C。貼到 PowerPoint、Word、LINE、小畫家都可以。

只做 Windows（用系統本身的剪貼簿函式，不加套件、不開別的程式）；Mac、Linux 回傳 (False, 原因)，請使用者改用存圖。
複製的是使用者自己按的那一張圖，只放進這台電腦的剪貼簿；不寫檔、不上網，AI 連線也沒有讀剪貼簿的工具。
"""
from __future__ import annotations

import io
import sys

CF_DIB = 8
GMEM_MOVEABLE = 0x0002
UNSUPPORTED = "這台電腦還不能直接複製圖（目前只有 Windows 可以）：請用旁邊的「存圖」"


def dib_bytes(img):
    """PIL 影像 → 剪貼簿的 CF_DIB（BMP 去掉最前面 14 bytes 的檔頭）。透明的地方鋪白色。"""
    from PIL import Image
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        white = Image.new("RGB", img.size, (255, 255, 255))
        white.paste(img, mask=img.getchannel("A"))
        img = white
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    return buf.getvalue()[14:]


def figure_image(fig, dpi=200):
    """matplotlib 的圖 → PIL 影像（照存圖的解析度畫一次，不動畫面上那一張）。"""
    from PIL import Image
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor=fig.get_facecolor())
    buf.seek(0)
    img = Image.open(buf)
    img.load()
    return img


def has_image():
    """剪貼簿裡現在有沒有圖（測試用）。不是 Windows → None。"""
    if sys.platform != "win32":
        return None
    import ctypes
    return bool(ctypes.WinDLL("user32").IsClipboardFormatAvailable(CF_DIB))


def copy_image(img, tries=5, wait=0.05, hwnd=None):
    """→ (成功沒, 說明)。別的程式剛好佔著剪貼簿就等一下再試（最多 tries 次）。
    hwnd：自己視窗的代號（Tk 的 winfo_id()）。給了比較穩：Windows 的說明寫「沒有擁有者的剪貼簿可能放不進資料」。"""
    if sys.platform != "win32":
        return False, UNSUPPORTED
    import ctypes
    import time
    from ctypes import wintypes
    data = dib_bytes(img)
    u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")    # 自己開一份：在共用的 ctypes.windll 上設參數型別會影響到別的程式碼
    u.OpenClipboard.argtypes = [wintypes.HWND]
    u.OpenClipboard.restype = wintypes.BOOL
    u.OpenClipboard.argtypes = [wintypes.HWND]
    u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    u.SetClipboardData.restype = ctypes.c_void_p
    k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k.GlobalAlloc.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k.GlobalFree.argtypes = [ctypes.c_void_p]
    for _ in range(max(1, tries)):
        if u.OpenClipboard(hwnd or None):
            break
        time.sleep(wait)
    else:
        return False, "剪貼簿正被別的程式佔著，等一下再按一次"
    try:
        u.EmptyClipboard()
        h = k.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            return False, "記憶體不夠，圖太大了：請用「存圖」"
        p = k.GlobalLock(h)
        if not p:
            k.GlobalFree(h)
            return False, "記憶體不夠，圖太大了：請用「存圖」"
        ctypes.memmove(p, data, len(data))
        k.GlobalUnlock(h)
        if not u.SetClipboardData(CF_DIB, h):                # 成功的話這塊記憶體就歸系統管，不能自己釋放
            k.GlobalFree(h)
            return False, "複製不了：請用「存圖」"
    finally:
        u.CloseClipboard()
    return True, f"已複製圖（{img.size[0]} × {img.size[1]} px）：到 PowerPoint、Word、LINE 按 Ctrl+V 貼上"


def copy_from(app, make, instead="請用「存圖」"):
    """每一頁的「⧉ 複製圖」共用：make() → PIL 影像（None = 沒有圖）→ 放進剪貼簿，結果寫在狀態列。→ 成功沒。"""
    try:
        img = make()
        if img is None:
            app.status("還沒有圖可以複製：先畫一張", "warn")
            return False
        ok, msg = copy_image(img, hwnd=app.root.winfo_id())
    except Exception as e:                                   # noqa: BLE001 - 複製不了不能讓軟體停住
        ok, msg = False, f"複製不了（{e}）：{instead}"
    app.status(msg, "ok" if ok else "warn")
    if ok:
        from . import tips
        tips.mark_used(app, scope="App", label="複製圖")
    return ok


def png_image(render):
    """render(BytesIO) 會畫一張 PNG → PIL 影像（存圖用的同一支程式，複製出來 = 存出來的樣子）。"""
    from PIL import Image
    buf = io.BytesIO()
    render(buf)
    buf.seek(0)
    img = Image.open(buf)
    img.load()
    return img
