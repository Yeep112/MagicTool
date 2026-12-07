"""結果檔（result.json）：寫 schema 2（含 provenance）、讀舊的 schema 1、比對分析參數、找回來源檔。不碰 Tk。

格式（schema 2，舊的欄位全部保留，舊程式照樣讀得到）
  {
    "schema": 2, "format": "magic-sample-result",
    "software": "Magic Tool", "version": "0.52.0", "time": "...", "instrument": "...", "analysis": "...",
    "params": {...}, "sources": [...], "summary": {...}, "warnings": [...], "files": [...],
    "provenance": {"params": {...}, "app": "Magic Tool", "app_version": "0.52.0", "user": "顯示名稱",
                   "qcodes_guid": ["..."]}                 ← 來源是 qcodes 時才有
  }
  沒有 "schema" 的舊檔 = schema 1（read 會補上 provenance，用法一樣）。

做什麼
  provenance(params, app, app_version, user, sources)   組 provenance（sources 裡有 qcodes_guid / guid 的會收集起來）
  stamp(record, app, app_version, user)                  舊格式的 dict → 加上 schema 2 欄位（不改原本的欄位）
  read(path) / upgrade(record)                           讀檔；任何軟體寫的 schema 1 / 2 都讀得到（看 app 欄位是誰寫的）
  schema_of(record)                                      1 或 2
  diff_params(用的, 預設, kinds=None)                     參數和預設哪裡不一樣 → [dict(key, used, default, what)]
  sha256(path) / locate(record, json_path, folder)        重現時找回當時的來源檔（搬過家也找得到、比對內容有沒有變）

依賴：只有標準函式庫。
"""
from __future__ import annotations

import hashlib
import json
import os

SCHEMA = 2
FORMAT = "magic-sample-result"


def _guids(sources):
    out = []
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        for k in ("qcodes_guid", "guid"):
            v = s.get(k)
            for g in (v if isinstance(v, (list, tuple)) else [v]):
                if g and str(g) not in out:
                    out.append(str(g))
    return out


def provenance(params, app, app_version, user="", sources=None):
    p = {"params": dict(params or {}), "app": str(app or ""), "app_version": str(app_version or ""),
         "user": str(user or "")}
    g = _guids(sources)
    if g:
        p["qcodes_guid"] = g
    return p


def stamp(record, app, app_version, user=""):
    """舊格式的結果 dict → schema 2（原本的欄位不動，只加 schema / format / provenance）。"""
    rec = dict(record)
    rec["schema"] = SCHEMA
    rec.setdefault("format", FORMAT)
    rec["provenance"] = provenance(rec.get("params"), app, app_version, user, rec.get("sources"))
    return rec


def schema_of(record):
    try:
        return int(record.get("schema") or 1)
    except (TypeError, ValueError, AttributeError):
        return 1


def upgrade(record):
    """讀進來的 dict → 一律有 provenance 可以用（schema 1 用舊欄位補；不寫回檔案）。"""
    if not isinstance(record, dict):
        raise ValueError("結果檔的內容不對")
    rec = dict(record)
    if schema_of(rec) < 2 or not isinstance(rec.get("provenance"), dict):
        rec["provenance"] = provenance(rec.get("params"), rec.get("software", ""), rec.get("version", ""),
                                       rec.get("user", ""), rec.get("sources"))
    return rec


def read(path):
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    return upgrade(rec)


def app_of(record):
    p = record.get("provenance") if isinstance(record.get("provenance"), dict) else {}
    return str(p.get("app") or record.get("software") or "")


def _txt(v, kind=None):
    if kind == "bool" or isinstance(v, bool):
        return "1" if (v if not isinstance(v, str) else v.strip().lower() in ("1", "true", "yes", "on")) else "0"
    return "" if v is None else str(v).strip()


def _same(a, b, kind=None):
    ta, tb = _txt(a, kind), _txt(b, kind)
    if ta == tb:
        return True
    try:                                               # 1e-3 和 0.001 是一樣的
        fa, fb = float(ta.replace(",", "")), float(tb.replace(",", ""))
        return abs(fa - fb) <= 1e-12 * max(1.0, abs(fa), abs(fb))
    except ValueError:
        return False


def diff_params(used, defaults, kinds=None, labels=None):
    """這次用的參數 vs 現在的預設 → 不一樣的 [dict(key, label, used, default, what)]。
    what："changed" 數值不同、"removed" 這個版本已經沒有這個參數、"added" 新的參數（當時沒有，用預設）。
    底線開頭的（內部紀錄，例如 Raman 的編修）不比。"""
    kinds, labels = kinds or {}, labels or {}
    used = {k: v for k, v in (used or {}).items() if not str(k).startswith("_")}
    out = []
    for k, d in (defaults or {}).items():
        lab = labels.get(k, k)
        if k not in used:
            out.append(dict(key=k, label=lab, used=None, default=d, what="added"))
        elif not _same(used[k], d, kinds.get(k)):
            out.append(dict(key=k, label=lab, used=used[k], default=d, what="changed"))
    for k, v in used.items():
        if k not in (defaults or {}):
            out.append(dict(key=k, label=labels.get(k, k), used=v, default=None, what="removed"))
    return out


# ---------------------------------------------------------------------------- 重現：找回來源檔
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
    found 都在同一個資料夾（以第一個找到的資料夾為準）。"""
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
    if other:                                          # 不同資料夾的：一次只能開一個資料夾
        missing += [os.path.basename(p) + "（在別的資料夾）" for p in other]
        found = [p for p in found if os.path.dirname(p) == folder_out]
    return dict(folder=folder_out, found=found, missing=missing, changed=changed, moved=moved)
