"""離線優先（v0.63）：先存本機，連得上網路再送。

做什麼
  online(timeout)              連得上網路嗎（試著連 Google 的 443 埠，最多等 timeout 秒；不送任何資料）
  is_network_error(e)          這個錯誤是不是網路造成的（沒網路、逾時、找不到主機、連線被切斷）
  set_forced(開/關) / forced()  離線模式（⚙ 設定 → 外觀）：開著時什麼都不連網，要上傳的先排進待送清單
  allow_for(秒)                離線模式開著、你自己按「⇪ 現在送出」：接下來這幾秒照常連網送出（離線模式還是開著）
  Outbox(路徑)                 待送清單（JSON 檔，存在設定資料夾）：add / pending / failed / remove / mark_error / retry_failed
  flush(outbox, handlers)      依序送出：網路的錯 → 停下來、留著下次送；其他錯（例如找不到那一列）→ 標成「送不出去」，繼續送下一筆
  Backoff                      沒送成功時多久後再試（1 → 2 → 5 → 10 分鐘），送成功就回到 1 分鐘

怎麼用
  蝕刻紀錄寫 Google Sheet 失敗（沒網路）就 Outbox.add("etch_append", {...})；magic/gui/offline_sync.py 每隔一陣子
  檢查有沒有待送的、連得上網路就 flush。待送清單只放在這台電腦（%LOCALAPPDATA%），不會上傳到 GitHub。

依賴：只有標準函式庫。
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
import uuid

PROBE_HOSTS = ("www.google.com", "script.google.com")
_forced = False
_allow_until = 0.0              # 離線模式開著、你按了「現在送出」：到這個時間以前照常連網


def set_forced(on):
    """離線模式開 / 關（整個軟體共用；Google Sheet 讀寫、檢查更新都會看這個）。"""
    global _forced, _allow_until
    _forced = bool(on)
    _allow_until = 0.0


def allow_for(seconds):
    """你自己按的送出（和 LowTempAnalysis 的「立刻同步」一樣）：離線模式開著也照常連網 seconds 秒，送完自動回到不連網。
    0 = 馬上結束。"""
    global _allow_until
    _allow_until = time.time() + float(seconds) if seconds and seconds > 0 else 0.0


def forced():
    return _forced and time.time() >= _allow_until


def online(timeout=3.0, hosts=PROBE_HOSTS):
    """連得上網路嗎：能連上其中一台的 443 埠就算（只開連線、馬上關掉）。離線模式開著 → False（不連）。"""
    if forced():
        return False
    for h in hosts:
        try:
            socket.create_connection((h, 443), timeout=timeout).close()
            return True
        except OSError:
            continue
    return False


_NET_WORDS = ("timed out", "timeout", "getaddrinfo", "name or service not known", "nodename nor servname",
              "temporary failure in name resolution", "network is unreachable", "no route to host",
              "connection refused", "connection reset", "connection aborted", "remote end closed",
              "urlopen error", "max retries exceeded", "failed to establish", "連不到", "連不上", "沒有網路", "逾時")
_NET_CLASSES = ("connection", "timeout", "transport", "urlerror", "gaierror", "socket")


def is_network_error(e):
    """是不是網路造成的錯（值得之後再試）。會順著例外的原因（raise … from / 在 except 裡丟出的）往回找。"""
    import urllib.error
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, urllib.error.HTTPError):
            if e.code >= 500 or e.code in (408, 429):          # 伺服器忙、逾時、太多次：等一下再試
                return True
        elif isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, socket.gaierror)):
            return True
        name = type(e).__name__.lower()
        if any(k in name for k in _NET_CLASSES) and not isinstance(e, (FileNotFoundError, PermissionError)):
            return True
        msg = str(e).lower()
        if any(w in msg for w in _NET_WORDS):
            return True
        e = e.__cause__ or e.__context__
    return False


class Outbox:
    """待送清單。每一筆：{id, kind, payload, time, error}；error 不是空的 = 送過但不是網路的問題（不會自動再送）。"""

    def __init__(self, path):
        self.path = str(path)
        self._lock = threading.RLock()
        self.jobs = self._read()

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return [j for j in data if isinstance(j, dict) and j.get("kind")] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self):
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.jobs, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)                 # 寫到一半當機也不會壞掉

    def add(self, kind, payload, note=""):
        job = {"id": uuid.uuid4().hex[:12], "kind": kind, "payload": payload,
               "time": time.strftime("%Y-%m-%d %H:%M"), "note": note, "error": ""}
        with self._lock:
            self.jobs.append(job)
            self._save()
        return job["id"]

    def replace(self, job_id, payload, note=None):
        with self._lock:
            for j in self.jobs:
                if j["id"] == job_id:
                    j["payload"] = payload
                    if note is not None:
                        j["note"] = note
                    self._save()
                    return True
        return False

    def pending(self):
        with self._lock:
            return [dict(j) for j in self.jobs if not j.get("error")]

    def failed(self):
        with self._lock:
            return [dict(j) for j in self.jobs if j.get("error")]

    def all(self):
        with self._lock:
            return [dict(j) for j in self.jobs]

    def __len__(self):
        with self._lock:
            return len(self.jobs)

    def remove(self, ids):
        ids = set(ids)
        with self._lock:
            n = len(self.jobs)
            self.jobs = [j for j in self.jobs if j["id"] not in ids]
            if len(self.jobs) != n:
                self._save()
            return n - len(self.jobs)

    def mark_error(self, job_id, msg):
        with self._lock:
            for j in self.jobs:
                if j["id"] == job_id:
                    j["error"] = str(msg) or "送不出去"
                    self._save()
                    return True
        return False

    def retry_failed(self):
        """「送不出去」的那幾筆再試一次（使用者按 ⇪ 現在送出 時）。"""
        with self._lock:
            n = 0
            for j in self.jobs:
                if j.get("error"):
                    j["error"] = ""
                    n += 1
            if n:
                self._save()
            return n


def flush(outbox, handlers, include_failed=False):
    """依序送出待送清單。handlers：{kind: 函式(payload)}。
    回傳 {"sent": 送出幾筆, "failed": 這次新增幾筆送不出去, "offline": 是不是因為網路停下來, "error": 最後的錯誤}。"""
    if include_failed:
        outbox.retry_failed()
    res = {"sent": 0, "failed": 0, "offline": False, "error": ""}
    for job in outbox.pending():
        fn = handlers.get(job["kind"])
        if fn is None:
            outbox.mark_error(job["id"], f"不認得的種類：{job['kind']}")
            res["failed"] += 1
            continue
        try:
            fn(job["payload"])
        except Exception as e:                     # noqa: BLE001 —— 任何錯都不能讓待送的東西不見
            res["error"] = str(e)
            if is_network_error(e):
                res["offline"] = True
                break                              # 後面的也一定送不出去；而且要照順序送（先新增才能修改）
            outbox.mark_error(job["id"], str(e))
            res["failed"] += 1
            continue
        outbox.remove([job["id"]])
        res["sent"] += 1
    return res


class Backoff:
    """沒送成功時，下一次多久後再試（秒）。"""
    STEPS = (60, 120, 300, 600)

    def __init__(self):
        self.i = 0

    def next(self):
        s = self.STEPS[min(self.i, len(self.STEPS) - 1)]
        self.i += 1
        return s

    def reset(self):
        self.i = 0
