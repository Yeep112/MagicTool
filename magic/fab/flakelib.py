"""團隊的 flake 資料庫：描好的 flake（材料、大小、厚度、位置、樣品、設計檔）存在這台電腦，
有接上實驗室的 Google 試算表（⚙ 設定 → 蝕刻紀錄的 Apps Script）時，同步到同一份試算表的「Flake 資料庫」分頁。

同步用的是蝕刻紀錄同一套 Apps Script（version 3 會自動新增分頁；舊版要自己先建一個叫「Flake 資料庫」的分頁）。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid

import numpy as np

TAB = "Flake 資料庫"
COLUMNS = ["時間", "使用者", "樣品", "材料", "厚度 nm", "大小 µm", "面積 µm²", "位置 x µm", "位置 y µm", "設計檔", "備註", "ID"]
FILE = "flake_library.json"
_lock = threading.Lock()


def path():
    from ..core import settings as S
    return os.path.join(str(S.data_dir()), FILE)


def load(p=None):
    p = p or path()
    try:
        with open(p, encoding="utf-8") as f:
            rows = json.load(f)
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def save(rows, p=None):
    p = p or path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def row_from(f, design, user=""):
    from ..layout import geom
    pts = np.asarray(f["pts"], float)
    b = geom.bbox(pts)
    c = geom.centroid(pts)
    return {"id": uuid.uuid4().hex[:10], "time": time.strftime("%Y-%m-%d %H:%M"), "user": user,
            "sample": design.get("sample", ""), "material": f.get("name", ""),
            "thickness_nm": f.get("thickness"), "size": f"{b[2] - b[0]:.1f} × {b[3] - b[1]:.1f}",
            "area_um2": round(abs(geom.area(pts)), 2), "x": round(c[0], 3), "y": round(c[1], 3),
            "design": design.get("name", ""), "notes": "", "synced": False}


def cells(r):
    vals = [r.get("time", ""), r.get("user", ""), r.get("sample", ""), r.get("material", ""),
            "" if r.get("thickness_nm") is None else f"{r['thickness_nm']:g}", r.get("size", ""),
            f"{r.get('area_um2', '')}", f"{r.get('x', '')}", f"{r.get('y', '')}", r.get("design", ""),
            r.get("notes", ""), r.get("id", "")]
    return [(j, str(v)) for j, v in enumerate(vals) if str(v) != ""]


def add_local(app, f, design, p=None):
    user = ""
    try:
        sp = app.pages.get("Samples")
        user = sp.user() if sp is not None else ""
    except Exception:
        user = ""
    r = row_from(f, design, user)
    with _lock:
        rows = load(p)
        rows.append(r)
        save(rows, p)
    return r


def writer(settings):
    from ..etching import gsync
    et = (settings or {}).get("etching", {}) or {}
    url = (et.get("gsheet_script_url") or "").strip()
    if not url:
        return None
    return gsync.ScriptSheet(url, et.get("gsheet_token", ""), TAB, "")


def sync(settings, p=None):
    """把還沒同步的那幾列寫到試算表 → (寫了幾列, 錯誤訊息)。沒設定 Apps Script → (0, None)。"""
    with _lock:
        rows = load(p)
    todo = [r for r in rows if not r.get("synced")]
    if not todo:
        return 0, None
    sh = writer(settings)
    if sh is None:
        return 0, None
    try:
        sh.call("append", rows=[[list(c) for c in cells(r)] for r in todo], key_cols=[len(COLUMNS) - 1],
                header=[0, COLUMNS], create=True)
    except Exception as e:
        msg = str(e)
        if "找不到工作表" in msg:
            msg = f"試算表裡沒有「{TAB}」分頁：請新增一個這個名稱的分頁（或把 Apps Script 換成新版，會自動新增）"
        return 0, msg
    ids = {r["id"] for r in todo}
    with _lock:
        rows = load(p)
        for r in rows:
            if r.get("id") in ids:
                r["synced"] = True
        save(rows, p)
    return len(todo), None


def sync_soon(app):
    def run():
        n, err = sync(app.settings)
        if n or err:
            try:
                app.root.after(0, lambda: app.status(err or f"Flake 資料庫：已同步 {n} 筆到試算表", "warn" if err else "ok"))
            except Exception:
                pass
    threading.Thread(target=run, daemon=True).start()
