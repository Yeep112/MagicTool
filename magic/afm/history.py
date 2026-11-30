"""AFM 量測紀錄：每次量測（檔案、方法、線或框的位置、結果）存起來，重開同一個檔案時把線和框還原。

存在使用者資料夾（data_dir()/afm_measurements.json），不在程式資料夾裡，所以更新程式不會不見。
- records：按「存這次量測」或寫入樣品時存的紀錄（可以加備註、比較、還原、刪除）。
- last：每個檔案最後一次的設定（線、框、校正參數…），重開時自動還原。

同一個檔案的判斷：完整路徑一樣；或檔名和影像大小一樣（資料夾搬家、換電腦也找得到）。
"""
from __future__ import annotations

import json
import os
import time
import uuid

FILE = "afm_measurements.json"
MAX_RECORDS = 5000
MAX_LAST = 800


def default_path():
    from ..core.settings import data_dir
    return os.path.join(str(data_dir()), FILE)


def file_key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def jsonable(x):
    """numpy 數字、tuple → JSON 存得下的形式。"""
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if type(x).__name__ in ("bool_", "bool8", "bool"):
        return bool(x)
    if isinstance(x, int):
        return int(x)
    try:
        f = float(x)
    except (TypeError, ValueError):
        return str(x)
    if f.is_integer() and type(x).__name__.startswith(("int", "uint")):
        return int(f)
    return f


class History:
    def __init__(self, path=None):
        self.path = path or default_path()
        self.data = {"version": 1, "records": [], "last": {}}
        self.dirty = False
        self.load()

    # ---------------------------------------------------------------- 檔案
    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(d, dict):
            recs = d.get("records")
            last = d.get("last")
            self.data["records"] = [r for r in recs if isinstance(r, dict)] if isinstance(recs, list) else []
            self.data["last"] = {k: v for k, v in last.items() if isinstance(v, dict)} if isinstance(last, dict) else {}

    def save(self):
        if not self.dirty:
            return True
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            return False
        self.dirty = False
        return True

    # ---------------------------------------------------------------- 比對
    @staticmethod
    def _same(entry, path, shape):
        if entry.get("key") == file_key(path):
            return True
        same_shape = shape is None or list(entry.get("shape") or []) == [int(s) for s in shape]
        return entry.get("name") == os.path.basename(str(path)) and same_shape

    # ---------------------------------------------------------------- 紀錄
    def records(self, path=None, shape=None):
        """這個檔案的紀錄（舊 → 新）；path = None 就是全部。"""
        rs = self.data["records"]
        if path is not None:
            rs = [r for r in rs if self._same(r, path, shape)]
        return sorted(rs, key=lambda r: r.get("time", ""))

    def add(self, path, shape, rec):
        rec = jsonable(dict(rec))
        rec.setdefault("id", uuid.uuid4().hex[:12])
        rec.setdefault("time", now_text())
        rec.update(key=file_key(path), file=os.path.abspath(str(path)), name=os.path.basename(str(path)),
                   shape=[int(s) for s in shape])
        self.data["records"].append(rec)
        if len(self.data["records"]) > MAX_RECORDS:
            self.data["records"] = sorted(self.data["records"], key=lambda r: r.get("time", ""))[-MAX_RECORDS:]
        self.dirty = True
        return rec

    def get(self, rid):
        return next((r for r in self.data["records"] if r.get("id") == rid), None)

    def delete(self, rid):
        n = len(self.data["records"])
        self.data["records"] = [r for r in self.data["records"] if r.get("id") != rid]
        self.dirty = self.dirty or len(self.data["records"]) != n
        return len(self.data["records"]) != n

    def set_note(self, rid, note):
        r = self.get(rid)
        if r is not None:
            r["note"] = str(note)
            self.dirty = True
        return r

    # ---------------------------------------------------------------- 最後一次的設定
    def set_last(self, path, shape, snap):
        k = file_key(path)
        new = jsonable(dict(snap, key=k, name=os.path.basename(str(path)), shape=[int(s) for s in shape]))
        old = self.data["last"].get(k)
        if old is not None and {a: b for a, b in old.items() if a != "time"} == new:
            return old                                 # 沒變就不用重寫檔案
        new["time"] = now_text()
        self.data["last"][k] = new
        if len(self.data["last"]) > MAX_LAST:
            keep = sorted(self.data["last"].items(), key=lambda kv: kv[1].get("time", ""))[-MAX_LAST:]
            self.data["last"] = dict(keep)
        self.dirty = True
        return new

    def get_last(self, path, shape=None):
        e = self.data["last"].get(file_key(path))
        if e is not None and (shape is None or list(e.get("shape") or []) == [int(s) for s in shape]):
            return e
        cands = [v for v in self.data["last"].values() if self._same(v, path, shape)]
        return max(cands, key=lambda v: v.get("time", "")) if cands else None
