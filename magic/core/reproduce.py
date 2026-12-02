"""從匯出的 result.json 重現同一張圖：找回當時的來源檔（搬過家也找得到）、比對內容有沒有變。不碰 Tk。"""
from __future__ import annotations

import hashlib
import json
import os


def load(path):
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if not isinstance(rec, dict) or rec.get("software") != "Magic Tool" or not rec.get("analysis"):
        raise ValueError("這不是 Magic Tool 匯出的 result.json")
    return rec


def sha256(path, limit=200 * 1024 * 1024):
    try:
        if os.path.getsize(path) > limit:
            return None
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _candidates(src, json_path, folder):
    """原本的路徑 → result.json 旁邊（含上兩層）→ 目前開的資料夾：同名的檔。"""
    p = src.get("path") or ""
    name = src.get("name") or os.path.basename(p)
    yield p
    base = os.path.dirname(os.path.abspath(json_path))
    for d in (base, os.path.dirname(base), os.path.dirname(os.path.dirname(base)), folder):
        if d:
            yield os.path.join(d, name)


def locate(rec, json_path, folder=None):
    """回傳 dict(folder, found [路徑], missing [檔名], changed [檔名], moved [檔名])；
    found 都在同一個資料夾（量測頁一次只開一個資料夾：以第一個找到的資料夾為準）。"""
    found, missing, changed, moved = [], [], [], []
    sources = [s for s in rec.get("sources") or [] if isinstance(s, dict) and (s.get("path") or s.get("name"))]
    for s in sources:
        hit = None
        for c in _candidates(s, json_path, folder):
            if c and os.path.isfile(c):
                if s.get("sha256"):
                    h = sha256(c)
                    if h is not None and h != s["sha256"] and hit is None:
                        hit = (c, False)               # 同名但內容不同：先記著，看有沒有內容一樣的
                        continue
                hit = (c, True)
                break
        if hit is None:
            missing.append(s.get("name") or os.path.basename(s.get("path", "")))
            continue
        c, same = hit
        if not same:
            changed.append(os.path.basename(c))
        if os.path.normcase(os.path.abspath(c)) != os.path.normcase(os.path.abspath(s.get("path") or "")):
            moved.append(os.path.basename(c))
        found.append(os.path.normpath(c))
    folder_out = os.path.dirname(found[0]) if found else None
    other = [p for p in found if os.path.dirname(p) != folder_out]
    if other:                                          # 不同資料夾的：這一頁一次只能開一個資料夾
        missing += [os.path.basename(p) + "（在別的資料夾）" for p in other]
        found = [p for p in found if os.path.dirname(p) == folder_out]
    return dict(folder=folder_out, found=found, missing=missing, changed=changed, moved=moved)
