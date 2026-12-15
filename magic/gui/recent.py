"""最近開過的資料夾（或檔案）：每一頁一個清單，「◷ 最近」點一下就開，不用每次從頭點。

‧ 清單存在 app.state["recent"][種類]（最新的在前面，最多 MAX 個；同一個路徑不會重複，Windows 不分大小寫）。
‧ 打開選單時不檢查資料夾還在不在（網路磁碟、隨身碟可能要等好幾秒，會卡住畫面）；
  點了才檢查，找不到就說一聲、從清單拿掉。
‧ 清單的函式不碰 Tk（pytest 可以直接測）；RecentButton 才是介面。
"""
from __future__ import annotations

import os

MAX = 8


def _norm(p):
    p = os.path.normpath(str(p))
    return os.path.normcase(p)


def items(app, kind):
    rec = app.state.get("recent")
    if not isinstance(rec, dict):
        return []
    return [p for p in rec.get(kind, []) if isinstance(p, str) and p]


def add(app, kind, path):
    """記下剛打開的路徑（放到最前面）。"""
    if not path:
        return
    path = os.path.normpath(str(path))
    rec = app.state.get("recent")
    if not isinstance(rec, dict):
        rec = {}
    lst = [p for p in rec.get(kind, []) if isinstance(p, str) and _norm(p) != _norm(path)]
    rec[kind] = ([path] + lst)[:MAX]
    app.state["recent"] = rec
    try:
        app.save_state_soon()
    except Exception:
        pass


def remove(app, kind, path):
    rec = app.state.get("recent")
    if isinstance(rec, dict) and kind in rec:
        rec[kind] = [p for p in rec[kind] if _norm(p) != _norm(path)]
        try:
            app.save_state_soon()
        except Exception:
            pass


def clear(app, kind):
    rec = app.state.get("recent")
    if isinstance(rec, dict):
        rec[kind] = []
        try:
            app.save_state_soon()
        except Exception:
            pass


def label(path, width=56):
    """選單上顯示：「資料夾名稱　（上一層路徑）」，太長從前面省略。"""
    path = os.path.normpath(str(path))
    name = os.path.basename(path) or path
    parent = os.path.dirname(path)
    if parent and parent != path:
        room = max(10, width - len(name) - 4)
        if len(parent) > room:
            parent = "…" + parent[-(room - 1):]
        return f"{name}　（{parent}）"
    return name


# ------------------------------------------------------------------------------------------- 介面
def RecentButton(parent, app, kind, on_pick, style="Neutral.Small.TButton", text="◷ 最近", what="資料夾",
                 exists=os.path.isdir):
    """「◷ 最近」按鈕：按了跳出選單，列出最近開過的（最新的在上面），點一下呼叫 on_pick(路徑)。"""
    import tkinter as tk
    from tkinter import ttk
    btn = ttk.Button(parent, text=text, style=style)
    menu = tk.Menu(btn, tearoff=False)
    btn._tip_text = f"最近開過的{what}：點一下直接打開（最多記 {MAX} 個，最新的在上面）"
    btn._recent_kind = kind

    def pick(p):
        if not exists(p):
            remove(app, kind, p)
            try:
                app.status(f"找不到這個{what}：{p}（可能是隨身碟沒插、網路磁碟沒連上，或已經搬走）；已經從清單拿掉", "warn")
            except Exception:
                pass
            return False
        on_pick(p)
        return True

    def fill():
        menu.delete(0, "end")
        lst = items(app, kind)
        if not lst:
            menu.add_command(label=f"（還沒有開過的{what}）", state="disabled")
            return
        for p in lst:
            menu.add_command(label=label(p), command=lambda p=p: pick(p))
        menu.add_separator()
        menu.add_command(label="清除這個清單", command=lambda: clear(app, kind))

    def popup():
        fill()
        try:
            x, y = btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height()
            px = getattr(btn, "_flash_proxy", None)        # v0.64：按鈕畫在畫布上（真的按鈕不排出來）→ 從畫的位置彈出
            if not btn.winfo_ismapped() and px is not None and hasattr(px, "box_of"):
                b = px.box_of(btn)
                if b is not None:
                    x, y = px.winfo_rootx() + int(b[0]), px.winfo_rooty() + int(b[3])
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass
    btn.configure(command=popup)
    btn._fill_recent = fill
    btn._pick_recent = pick
    btn._menu = menu
    return btn
