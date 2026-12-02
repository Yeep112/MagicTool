"""沒存檔的工作自動暫存：閃退、停電、直接關視窗都救得回來。不碰 Tk，可以在背景執行緒呼叫。

暫存放在資料夾（Windows：%LOCALAPPDATA%\\MagicTool\\autosave）裡，一種工作一個檔：
    flake.json = {"version": 1, "kind": "flake", "saved_at": "2026-11-30 23:40:12", "meta": {...}, "payload": {...}}
正常存檔、放棄修改後就刪掉；下次開啟時還在 = 上次沒有存檔就結束了，問使用者要不要復原。
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

VERSION = 1
_LOCK = threading.Lock()
LABELS = {"flake": "Flake 定位的設計", "step": "樣品步驟（編輯到一半）", "result": "樣品結果（填到一半）",
          "etch": "蝕刻紀錄（填到一半）", "note": "分析筆記（寫到一半）", "ramanmat": "Raman 材料（編輯到一半）"}


def label(kind):
    """暫存名稱 → 給人看的名稱（step-3f2a… → 樣品步驟（編輯到一半））。"""
    return LABELS.get(kind) or LABELS.get(str(kind).split("-")[0]) or str(kind)


def folder() -> Path:
    from .settings import data_dir
    p = data_dir() / "autosave"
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
