"""v0.49 匯出前選存到哪裡：每個匯出功能都可以自己選資料夾 / 檔名（⚙ 設定 → 資料夾「匯出時問我存到哪裡」，預設打開）。

  ‧ ask_folder：選資料夾（一次存好幾個檔：Flake 的 DXF + GDS、匯出結果、整批…）
  ‧ ask_file：選檔名（只存一個檔：CSV、PDF、拼好的照片…）
  ‧ 每一種匯出記住上次存的資料夾（app.state["export_dirs"][種類]），下次從那裡開始
  ‧ 關掉「問我」= 和以前一樣直接存到預設的地方
  ‧ 取消 = 不存（回傳 None）
"""
from __future__ import annotations

import os

from . import filehints as FH


def asking(app):
    return bool(app.state.get("export_ask", True))


def last_dir(app, key, default=""):
    d = (app.state.get("export_dirs") or {}).get(key)
    return d if d and os.path.isdir(d) else default


def remember(app, key, folder):
    if not folder:
        return
    dirs = app.state.get("export_dirs")
    if not isinstance(dirs, dict):
        dirs = {}
        app.state["export_dirs"] = dirs
    dirs[key] = folder
    try:
        app.save_state_soon()
    except Exception:                                    # noqa: BLE001
        pass


def ask_folder(app, key, parent, default_dir, title, hint="export_out"):
    """→ 要存的資料夾；不問的時候 = default_dir；取消 = None。"""
    if not asking(app):
        return default_dir
    start = last_dir(app, key, default_dir if default_dir and os.path.isdir(default_dir) else "")
    kw = {"initialdir": start} if start else {}
    p = FH.ask_dir(hint, parent, title, inside=False, **kw)
    if not p:
        return None
    remember(app, key, p)
    return p


def ask_file(app, key, parent, default_path, title, hint="export_file", filetypes=None):
    """→ 要存的檔案路徑；不問的時候 = default_path；取消 = None。"""
    if not asking(app):
        return default_path
    d0 = os.path.dirname(default_path) if default_path else ""
    start = last_dir(app, key, d0 if d0 and os.path.isdir(d0) else "")
    ext = os.path.splitext(default_path or "")[1]
    kw = {"initialfile": os.path.basename(default_path or "")}
    if start:
        kw["initialdir"] = start
    if ext:
        kw["defaultextension"] = ext
    if filetypes:
        kw["filetypes"] = filetypes
    elif ext:
        kw["filetypes"] = [(f"{ext[1:].upper()} 檔", f"*{ext}"), ("所有檔案", "*.*")]
    p = FH.ask_save(hint, parent, title, **kw)
    if not p:
        return None
    remember(app, key, os.path.dirname(p))
    return p
