"""沒存檔的工作自動暫存：閃退、停電、直接關視窗都救得回來。不碰 Tk，可以在背景執行緒呼叫。

做什麼
  一種工作一個檔：<資料夾>/<kind>.json =
      {"version": 1, "kind": "flake", "saved_at": "2026-11-30 23:40:12", "meta": {...}, "payload": {...}}
  write(kind, payload)  寫一份（先寫 .tmp 再改名）       read(kind)  讀回來（壞掉的改名成 .bad，不會一直問）
  clear(kind)           正常存檔 / 放棄修改後刪掉         pending()   還沒處理的（上次沒存檔就結束的工作）

怎麼用
  程式啟動時呼叫一次 configure(root=傳回資料夾的函式, labels={kind: 給人看的名稱})；
  沒有 configure 時放在 yeep_core.settings.app_data_dir("Yeep")/autosave。

依賴：只有標準函式庫（和 yeep_core.settings）。
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

VERSION = 1
_LOCK = threading.Lock()
LABELS = {}
_ROOT = None


def configure(root=None, labels=None):
    """root：沒有參數、回傳資料夾（Path）的函式；labels：{kind: 名稱}（加進 LABELS）。"""
    global _ROOT
    if root is not None:
        _ROOT = root
    if labels:
        LABELS.update(labels)


def label(kind):
    """暫存名稱 → 給人看的名稱（step-3f2a… → 樣品步驟（編輯到一半））。"""
    return LABELS.get(kind) or LABELS.get(str(kind).split("-")[0]) or str(kind)


def folder() -> Path:
    if _ROOT is not None:
        base = Path(_ROOT())
    else:
        from .settings import app_data_dir
        base = app_data_dir("Yeep", unix_name=".yeep")
    p = base / "autosave"
    p.mkdir(parents=True, exist_ok=True)
    return p


def path(kind) -> Path:
    return folder() / f"{kind}.json"


def write(kind, payload, meta=None):
    """寫一份暫存（先寫 .tmp 再改名：寫到一半當機也不會壞掉舊的那份）。回傳路徑。"""
    rec = {"version": VERSION, "kind": kind, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "meta": dict(meta or {}), "payload": payload}
    p = path(kind)
    tmp = p.with_name(p.name + ".tmp")
    with _LOCK:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, p)
    return p


def read(kind):
    """讀回暫存；沒有或壞掉回傳 None（壞掉的改名成 .bad 留著，不會一直問）。"""
    p = path(kind)
    if not p.is_file():
        return None
    try:
        with open(p, encoding="utf-8") as f:
            rec = json.load(f)
        if not isinstance(rec, dict) or "payload" not in rec:
            raise ValueError("格式不對")
        return rec
    except Exception:
        try:
            os.replace(p, p.with_name(p.name + ".bad"))
        except OSError:
            pass
        return None


def clear(kind):
    with _LOCK:
        try:
            path(kind).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def pending():
    """還沒處理的暫存（上次沒有存檔就結束的工作），依時間排序。"""
    out = []
    for p in sorted(folder().glob("*.json")):
        rec = read(p.stem)
        if rec is not None:
            out.append(rec)
    out.sort(key=lambda r: r.get("saved_at", ""))
    return out
