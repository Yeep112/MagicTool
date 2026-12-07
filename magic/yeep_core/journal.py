"""研究日誌（實驗筆記）：一筆紀錄一列，只新增、不改舊的列。Magic Tool、LowTempAnalysis、Telegram 都寫同一份。

資料放哪裡
  Google Sheet「Sample Tracking」的「日誌」分頁（第一次寫入時自動新增）。「工作表1」不在這裡處理。
  這台電腦另外存一份（journal_cache.json）和還沒送出去的（journal_outbox.json）：沒網路也能記，連上時再送。

一筆紀錄（dict）
  id          這筆的編號（時間 + 亂數，不會重複）
  time        "2026-12-07 18:05"（或只有日期 "2026-12-07"）
  user        樣品的擁有者（編號邏輯是誰的）
  samples     [編號…]（可以空：一般筆記；可以好幾顆：例如一場組會討論 150、151）
  kind        步驟種類（marker、contact、rie…，和 magic.fab.steps 一樣）或 measurement / analysis，
              以及自由筆記 idea（想法）/ meeting（組會）/ literature（文獻）：raw = 標題、note = 內容、links = DOI / 網址
  n           第幾次（marker 2、contact 1…；不是這三種 → 空）
  aligns      contact / top gate 對準第幾次 marker
  raw         參數原文（試算表的寫法，例如 "RIE_18s OE_3nm"）
  params      結構化參數 dict（寫成 JSON）
  result      結果 dict（例如 {"r_ohm": 1700, "sc": true, "tc_k": 4.2}）
  note        備註
  files       [相對路徑…]（Synology 同步資料夾裡；不寫電腦的絕對路徑）
  links       [yeep://… 或 db 檔 + run id …]
  author      誰記的（identity.json）
  source      MagicTool / LowTempAnalysis / Telegram / import（舊資料匯入）
  supersedes  這筆取代哪一筆（修改 = 新增一筆指向舊的；刪除 = 新增一筆 state=deleted）
  state       ok / draft（自動產生、還沒確認）/ deleted

做什麼
  new(kind, samples, …)            新的一筆（自動填 id、time）
  edit(舊的, **改的) / delete(舊的)  修改、刪除（都是新增一筆）
  fold(全部)                       套用修改和刪除 → 目前有效的紀錄（依時間排）
  for_sample(全部, user, 編號)       某一顆樣品的紀錄
  check(某顆樣品的紀錄, 新的)         規則檢查 → [(level, 訊息)]，level = "error"（擋下）/ "warn"
  by_day(全部)                      {日期: [紀錄…]}：時間軸
  to_row / from_rows               和試算表的一列互轉
  Journal(資料夾)                   本機快取 + 待送清單；sync(writer) 送出並更新快取

依賴：只有標準函式庫；能在 Python 3.9 跑。
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time as _time
from datetime import datetime

SHEET_NAME = "日誌"
COLUMNS = ["ID", "時間", "使用者", "樣品", "類型", "輪次", "對準", "參數原文", "參數", "結果", "備註",
           "檔案", "連結", "記錄者", "來源", "取代", "狀態"]
FIELDS = ["id", "time", "user", "samples", "kind", "n", "aligns", "raw", "params", "result", "note",
          "files", "links", "author", "source", "supersedes", "state"]

NEEDS_MARKER = ("contact", "top_gate")          # 一定要先有 marker
ROUND_KINDS = ("marker", "contact", "top_gate")
FREE_KINDS = {"idea": "想法", "meeting": "組會", "literature": "文獻"}    # 自由筆記（v0.54 起介面可以寫）
SAMPLE_SEP = "、"


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def new_id():
    return _time.strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(3)


def new(kind, samples=(), user="", author="", source="MagicTool", time=None, **fields):
    e = {k: None for k in FIELDS}
    e.update(id=new_id(), time=time or now_text(), user=user or "", samples=[str(s) for s in samples if str(s).strip()],
             kind=str(kind), author=author or "", source=source, state="ok", params={}, result={}, files=[], links=[],
             note="", raw="", supersedes="")
    for k, v in fields.items():
        if k not in FIELDS:
            raise KeyError(f"日誌沒有「{k}」這個欄位")
        e[k] = v
    return e


def edit(old, author="", source="MagicTool", **changes):
    e = dict(old)
    e.update(changes)
    e.update(id=new_id(), supersedes=old["id"], author=author or old.get("author", ""), source=source)
    e.setdefault("state", "ok")
    if e.get("state") == "deleted":
        e["state"] = "ok"
    if "state" in changes:
        e["state"] = changes["state"]
    return e


def delete(old, author="", source="MagicTool"):
    return edit(old, author=author, source=source, state="deleted")


def fold(entries):
    """套用修改 / 刪除。被取代的那一筆消失；鏈狀取代（A ← B ← C）留最後一筆。"""
    by_id = {e["id"]: e for e in entries if e.get("id")}
    replaced = {e.get("supersedes") for e in entries if e.get("supersedes")}
    out = [e for e in by_id.values() if e["id"] not in replaced and e.get("state") != "deleted"]
    return sorted(out, key=lambda e: (str(e.get("time") or ""), e["id"]))


def for_sample(entries, user, label):
    lab = str(label).strip().lower()
    return [e for e in entries if (e.get("user") or "") == (user or "")
            and any(str(s).strip().lower() == lab for s in e.get("samples") or [])]


def _rounds(entries, kind):
    return [e for e in entries if e.get("kind") == kind and e.get("state") != "draft"]


def next_round(sample_entries, kind, existing_steps=()):
    """下一次是第幾次（existing_steps：紀錄檔裡原本的步驟 [{kind, n}]，例如從試算表匯入的）。"""
    ns = [int(e.get("n") or 0) for e in _rounds(sample_entries, kind)]
    ns += [int(s.get("n") or 0) for s in existing_steps if s.get("kind") == kind]
    cnt = len([s for s in existing_steps if s.get("kind") == kind]) + len(_rounds(sample_entries, kind))
    return max(ns + [cnt]) + 1


def check(sample_entries, entry, existing_steps=()):
    """規則：contact / top gate 之前一定要有 marker（擋下）；對準的 marker 要存在（擋下）；
    同一顆樣品同一個時間同一種步驟記兩次 → 提醒。"""
    out = []
    k = entry.get("kind")
    markers = len(_rounds(sample_entries, "marker")) + len([s for s in existing_steps if s.get("kind") == "marker"])
    if k in NEEDS_MARKER:
        if markers == 0:
            out.append(("error", "還沒有 marker：要先做 marker（曝光對準用的標記）才能做 contact / top gate"))
        elif entry.get("aligns"):
            try:
                a = int(entry["aligns"])
            except (TypeError, ValueError):
                a = 0
            if a < 1 or a > markers:
                out.append(("error", f"對準的 marker #{entry['aligns']} 不存在（目前有 {markers} 次 marker）"))
    for e in sample_entries:
        if e.get("id") != entry.get("id") and e.get("kind") == k and e.get("time") == entry.get("time") \
                and e.get("raw") == entry.get("raw") and k not in FREE_KINDS:
            out.append(("warn", "同一個時間已經記過一樣的步驟，是不是重複了？"))
            break
    return out


def by_day(entries):
    out = {}
    for e in entries:
        out.setdefault(str(e.get("time") or "")[:10] or "日期不明", []).append(e)
    return dict(sorted(out.items(), reverse=True))


# ---------------------------------------------------------------------------
# 試算表的一列
# ---------------------------------------------------------------------------
def _cell(v):
    """寫進試算表的文字。開頭加 ' 讓 Google Sheet 一律當文字（不然 2026-12-07 18:05、038 會被改成日期、數字）。"""
    if v is None or v == "" or v == [] or v == {}:
        return ""
    if isinstance(v, (dict, list)) and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
        s = json.dumps(v, ensure_ascii=False, sort_keys=True)
    elif isinstance(v, list):
        s = SAMPLE_SEP.join(v)
    else:
        s = str(v)
    return "'" + s


def to_row(e):
    """一筆 → [值…]（順序同 COLUMNS）。"""
    return [_cell(e.get(f)) for f in FIELDS]


def to_cells(e):
    return [(j, v) for j, v in enumerate(to_row(e)) if v != ""]


def _json(s, default):
    s = (s or "").strip()
    if not s:
        return default
    try:
        v = json.loads(s)
    except ValueError:
        return {"text": s} if isinstance(default, dict) else default
    return v


def _list(s):
    s = (s or "").strip()
    if not s:
        return []
    if s.startswith("["):
        v = _json(s, [])
        return [str(x) for x in v] if isinstance(v, list) else []
    return [x.strip() for x in re.split(r"[、,，]", s) if x.strip()]


def from_rows(values):
    """試算表的全部格子（第一列是標題）→ [紀錄…]。欄位順序可以不一樣（用標題找）；沒有 ID 的列略過。"""
    if not values:
        return []
    head = [str(h).strip() for h in values[0]]
    idx = {f: (head.index(c) if c in head else None) for f, c in zip(FIELDS, COLUMNS)}
    if idx["id"] is None:
        return []
    out = []
    for row in values[1:]:
        get = lambda f: (str(row[idx[f]]).lstrip("'") if idx[f] is not None and idx[f] < len(row) else "").strip()  # noqa: E731
        if not get("id"):
            continue
        e = {f: get(f) for f in FIELDS}
        e["samples"] = _list(e["samples"])
        e["files"] = _list(e["files"])
        e["links"] = _list(e["links"])
        e["params"] = _json(e["params"], {})
        e["result"] = _json(e["result"], {})
        for f in ("n", "aligns"):
            e[f] = int(e[f]) if re.fullmatch(r"\d+", e[f] or "") else None
        e["state"] = e["state"] or "ok"
        out.append(e)
    return out


# ---------------------------------------------------------------------------
# 本機快取 + 待送清單
# ---------------------------------------------------------------------------
def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data):
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class Journal:
    """folder：這台電腦放日誌快取的資料夾（各軟體自己的設定資料夾底下）。"""

    def __init__(self, folder):
        self.folder = str(folder)
        os.makedirs(self.folder, exist_ok=True)
        self.cache_path = os.path.join(self.folder, "journal_cache.json")
        self.outbox_path = os.path.join(self.folder, "journal_outbox.json")
        self.cache = _read(self.cache_path, [])
        self.outbox = _read(self.outbox_path, [])
        self._lock = threading.Lock()                # 背景送出時主執行緒還可以新增（只鎖住改清單的那一下，不鎖網路）
        self._sync_lock = threading.Lock()           # 一次只送一批
        self.last_sync = ""
        self.last_error = ""

    def all(self):
        """所有紀錄（包含還沒送出去的），套用修改 / 刪除後。"""
        return fold(self.raw())

    def raw(self):
        with self._lock:
            cache, outbox = list(self.cache), list(self.outbox)
        ids = {e["id"] for e in cache}
        return cache + [e for e in outbox if e["id"] not in ids]

    def add(self, entry):
        with self._lock:
            self.outbox.append(entry)
            _write(self.outbox_path, self.outbox)
        return entry

    def pending(self):
        with self._lock:
            return list(self.outbox)

    def sync(self, writer):
        """送出待送的紀錄、讀回整個分頁更新快取。writer：yeep_core.gsync 的 ScriptSheet / GspreadSheet（指到「日誌」分頁）。
        送過但沒收到回應（網路斷掉）的，下次會先比對 ID，不會送兩次。回傳 (送出幾筆, 全部幾筆)。"""
        with self._sync_lock:
            try:
                values = _values(writer)
                have = {e["id"] for e in from_rows(values)}
                todo = [e for e in self.pending() if e["id"] not in have]
                if todo:
                    _append(writer, [to_cells(e) for e in todo])
                    values = _values(writer)
                cache = from_rows(values)
            except Exception as e:
                self.last_error = str(e)
                raise
            sent = {e["id"] for e in cache}
            with self._lock:
                self.cache = cache
                self.outbox = [e for e in self.outbox if e["id"] not in sent]
                _write(self.cache_path, self.cache)
                _write(self.outbox_path, self.outbox)
            self.last_sync = now_text()
            self.last_error = ""
            return len(todo), len(cache)


def _values(writer):
    try:
        return writer.values()
    except Exception as e:                         # 分頁還沒建：當成空的（第一次 append 會建）
        if "找不到工作表" in str(e):
            return []
        raise


def _append(writer, rows):
    header = (0, COLUMNS)
    if hasattr(writer, "call"):                    # Apps Script：分頁不存在就自動新增
        return writer.call("append", rows=[[list(c) for c in cells] for cells in rows], key_cols=[0],
                           header=list(header), create=True)
    return writer.append(rows, key_cols=[0], header=header)
