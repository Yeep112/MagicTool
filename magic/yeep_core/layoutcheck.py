"""排版檢查（layoutcheck）：找出被切掉的文字 / 按鈕、超出視窗的元件。只讀 Tk 元件的大小，不改任何東西。

做什麼
  audit(widget, where="")  → (問題清單 ["位置：說明", …], 有問題的元件框 [(x, y, w, h), …])
     ‧ 寬度比需要的小 = 被切掉（文字、按鈕、勾選、單選）
     ‧ 高度比需要的小 = 被切掉（在可以捲動的區塊裡不算：捲得到）
     ‧ 跑出視窗外
     ‧ 只有圖示的按鈕不看字；圖示在上、字在下（compound top / bottom，例如工具列）的照樣檢查
  clip_diag(元件)          被切掉時多寫一點線索（樣式、字型、外面幾層要多高 / 拿到多高）
  in_scroll(元件)          是不是在可以捲動的區塊（Canvas 裡）

怎麼用
  自我測試把視窗縮到最小、各種縮放（100% / 125% / 150%）各跑一次 audit(頁面)；有問題就截圖、列出來。

依賴：tkinter（標準函式庫）。
"""
from __future__ import annotations

TEXTY = {"Label", "TLabel", "Button", "TButton", "Checkbutton", "TCheckbutton", "Radiobutton", "TRadiobutton"}


def in_scroll(w):
    """在 ScrollFrame 裡面（直的超出可以捲動）。"""
    while w is not None:
        m = getattr(w, "master", None)
        if m is not None and m.winfo_class() == "Canvas":
            return True
        w = m
    return False


def clip_diag(w):
    """被切掉的時候多寫一點線索（樣式、字型、父層要多高 / 拿到多高），雲端沒過時一看就知道是哪一層。"""
    try:
        bits = []
        if w.winfo_class() == "TButton":
            from tkinter import ttk as _ttk
            st = str(w.cget("style") or "TButton")
            bits.append(f"style {st}")
            bits.append(f"padding {_ttk.Style(w).lookup(st, 'padding')}")
            bits.append(f"font {_ttk.Style(w).lookup(st, 'font')}")
        m, k = w.master, 0
        while m is not None and k < 4:
            bits.append(f"{m.winfo_class()} {m.winfo_height()}/{m.winfo_reqheight()}")
            m, k = m.master, k + 1
        return "　〔" + "；".join(bits) + "〕"
    except Exception:
        return ""


def _text_checked(w):
    """要不要看這個元件的字：有字；沒有圖示，或圖示和字一起顯示（工具列的圖示在上、字在下）。"""
    try:
        text = str(w.cget("text") or "")
    except Exception:
        return ""
    if not text.strip():
        return ""
    try:
        img = str(w.cget("image") or "")
    except Exception:
        img = ""
    if img:
        try:
            comp = str(w.cget("compound") or "")
        except Exception:
            comp = ""
        if comp not in ("top", "bottom"):
            return ""
    return text


def audit(widget, where=""):
    out, rects = [], []
    try:
        top = widget.winfo_toplevel()
        tx, ty, tw, th = top.winfo_rootx(), top.winfo_rooty(), top.winfo_width(), top.winfo_height()
    except Exception:
        return out, rects

    def walk(w):
        try:
            if not w.winfo_ismapped() or not w.winfo_viewable():
                return
            if w.winfo_class() in TEXTY:
                text = _text_checked(w)
                if text:
                    ww, wh, rw, rh = w.winfo_width(), w.winfo_height(), w.winfo_reqwidth(), w.winfo_reqheight()
                    t = text.replace("\n", " ")[:24]
                    scroll = in_scroll(w)
                    n0 = len(out)
                    if ww > 1 and ww + 3 < rw:
                        out.append(f"{where}：「{t}」被切掉（寬 {ww} < 需要 {rw}）")
                    elif wh > 1 and wh + 3 < rh and not scroll:
                        out.append(f"{where}：「{t}」被切掉（高 {wh} < 需要 {rh}）" + clip_diag(w))
                    elif not scroll and (w.winfo_rootx() + ww > tx + tw + 3 or w.winfo_rooty() + wh > ty + th + 3):
                        out.append(f"{where}：「{t}」超出視窗")
                    if len(out) > n0:
                        rects.append((w.winfo_rootx(), w.winfo_rooty(), max(ww, 1), max(wh, 1)))
            for c in w.winfo_children():
                walk(c)
        except Exception:
            pass
    walk(widget)
    return out, rects
