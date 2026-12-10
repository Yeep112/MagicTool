"""清理暫存（v0.60）：「⚙ 設定 → 外觀 → ⌧ 清理暫存…」和開軟體時的紀錄檔整理。

可以放心刪的三種（不碰設定、金鑰、蝕刻紀錄、筆記、還沒存檔的工作、紀錄檔旁的 _backup）：
  tmp   系統暫存資料夾裡以前留下的 magic_…（自我測試、匯出 PPT、收更新的暫存）。這次執行正在用的、
        10 分鐘內還有動過的（例如另一個視窗正在跑收更新）不碰。
  logs  %LOCALAPPDATA%\\MagicTool\\logs 的紀錄檔（.log 清空內容、保留檔案，因為軟體可能正開著它）、
        沒過時的截圖（selftest_fail_*.png）、收更新報告、打包的 zip。
  demo  範例資料（demo、demo_samples；合成資料，按「範例資料」會重新產生）。正在看的不刪。

  scan(...)          → [{"key", "title", "why", "items": [路徑], "bytes", "n", "default", "names"}]
                       另外列「超過 90 天的錯誤紀錄（段落）」「超過 90 天的舊版本備份（最新一份留著）」：預設不勾，列出檔名讓使用者確認
  delete_groups(群)  照種類刪（舊紀錄只刪舊段落）
  delete(items)      → (刪掉幾個, 清出多少 bytes, [刪不掉的路徑])
  trim_logs(...)     紀錄檔只留最近：超過 30 天的截圖 / 報告刪掉；超過 5 MB 的 .log 只留最後 1 MB（開軟體時在背景跑）

只用標準函式庫；不碰 Tk（pytest 測得到）。
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time

from ..yeep_core import tmpfiles as TMP

TMP_PREFIX = "magic_"
BUSY_S = TMP.MANUAL_AGE_S        # 1 小時內還有動過的暫存：可能正在用（另一個收更新、自我測試），不碰（和「⌫ 清理暫存」一樣）
LOG_KEEP_DAYS = 30
LOG_MAX_BYTES = 5_000_000
LOG_KEEP_BYTES = 1_000_000
LOG_FILE_EXT = (".log", ".png", ".txt", ".zip", ".jsonl")
OLD_DAYS = TMP.OLD_LOG_DAYS      # 舊紀錄段落、舊版本備份：超過 90 天才列出來（要使用者自己勾）
DEMO_DIRS = ("demo", "demo_samples")


def _tree(path):
    """→ (bytes, 最新的修改時間)。"""
    try:
        if os.path.isfile(path) or os.path.islink(path):
            st = os.lstat(path)
            return st.st_size, st.st_mtime
        size, newest = 0, os.path.getmtime(path)
        for r, _ds, fs in os.walk(path):
            for f in fs:
                try:
                    st = os.lstat(os.path.join(r, f))
                except OSError:
                    continue
                size += st.st_size
                newest = max(newest, st.st_mtime)
        return size, newest
    except OSError:
        return 0, 0.0


def _inside(path, roots):
    p = os.path.normcase(os.path.abspath(path))
    for r in roots:
        if not r:
            continue
        r = os.path.normcase(os.path.abspath(str(r)))
        if p == r or p.startswith(r.rstrip("\\/") + os.sep) or r.startswith(p.rstrip("\\/") + os.sep):
            return True
    return False


def scan(data_dir, log_dir, tmp_base=None, in_use=(), now=None, busy_s=BUSY_S, backup_dir=None, old_days=OLD_DAYS):
    """可以清的東西各有哪些、多大。in_use = 正在用的路徑（這次執行的暫存、正在看的範例資料夾）。
    另外兩種要使用者自己勾（default False，列出檔名確認）：紀錄檔裡超過 old_days 天的段落、超過 old_days 天的舊版本備份。"""
    now = time.time() if now is None else now
    tmp_base = tmp_base or tempfile.gettempdir()
    out = []
    # 1) 系統暫存
    items, size = [], 0
    # 和「⌫ 清理暫存」同一套規則（yeep_core/tmpfiles.find_old）：magic_ 開頭、1 小時沒動過、不是這次執行建的；
    # 舊版沒給名字留下的空 tmpXXXXXXXX 也算（空的才算）
    for p in TMP.find_old(TMP_PREFIX, busy_s, root=tmp_base, now=now, empty_tmp=True):
        if _inside(p, in_use):
            continue
        b, newest = _tree(p)
        if now - newest < busy_s:                          # 裡面還有剛動過的檔案：可能正在用
            continue
        items.append(p)
        size += b
    out.append({"key": "tmp", "title": "以前留下的暫存", "why": f"系統暫存資料夾裡的 {TMP_PREFIX}…（自我測試、匯出 PPT、收更新）、舊版留下的空 tmp 資料夾",
                "items": items, "bytes": size, "n": len(items)})
    # 2) 紀錄檔
    items, size = [], 0
    try:
        names = sorted(os.listdir(str(log_dir)))
    except OSError:
        names = []
    for nm in names:
        p = os.path.join(str(log_dir), nm)
        if not os.path.isfile(p) or not nm.lower().endswith(LOG_FILE_EXT):
            continue
        b = _tree(p)[0]
        if b == 0 and nm.lower().endswith(".log"):
            continue
        items.append(p)
        size += b
    out.append({"key": "logs", "title": "紀錄檔和截圖", "why": "logs 資料夾：除錯用的紀錄（.log 會清空內容）、沒過時的截圖、收更新報告",
                "items": items, "bytes": size, "n": len(items)})
    # 3) 範例資料
    items, size = [], 0
    for nm in DEMO_DIRS:
        p = os.path.join(str(data_dir), nm)
        if os.path.isdir(p) and not _inside(p, in_use):
            items.append(p)
            size += _tree(p)[0]
    out.append({"key": "demo", "title": "範例資料", "why": "程式產生的合成資料；按「範例資料」會重新產生",
                "items": items, "bytes": size, "n": len(items)})
    # 4) 紀錄檔裡超過 old_days 天的段落（只刪舊的段落、最近的留著；要自己勾）
    items, size, names_ = [], 0, []
    for nm in names:
        p = os.path.join(str(log_dir), nm)
        if not os.path.isfile(p) or not nm.lower().endswith(".log"):
            continue
        n_b, b = TMP.old_log_blocks(p, old_days, now)
        if n_b:
            items.append(p)
            size += b
            names_.append(f"{nm}：{n_b} 段（{human(b)}）")
    out.append({"key": "old_logs", "title": f"超過 {old_days} 天的錯誤紀錄", "default": False, "names": names_,
                "why": f"紀錄檔（error.log、crash.log…）裡 {old_days} 天以前的段落；最近的留著，檔案也留著",
                "items": items, "bytes": size, "n": len(items)})
    # 5) 超過 old_days 天的舊版本備份（收更新前留的 _backup；最新一份一定留著；要自己勾）
    items, size, names_ = [], 0, []
    if backup_dir:
        for p in TMP.old_backups(str(backup_dir), old_days, now, keep_newest=1):
            b = _tree(p)[0]
            items.append(p)
            size += b
            names_.append(f"{os.path.basename(p)}（{human(b)}）")
    out.append({"key": "backups", "title": f"超過 {old_days} 天的舊版本備份", "default": False, "names": names_,
                "why": "收更新前留的 _backup；最新的一份不管多舊都留著（還原上一版用）",
                "items": items, "bytes": size, "n": len(items)})
    return out


def delete_groups(groups):
    """→ (刪掉幾個, 清出多少 bytes, [刪不掉的路徑])。old_logs 只刪舊段落；其他照 delete()。"""
    n, freed, failed = 0, 0, []
    rest = []
    for g in groups:
        if g.get("key") == "old_logs":
            for p in g["items"]:
                b = TMP.trim_log_blocks(p)
                if b:
                    n += 1
                    freed += b
        else:
            rest += list(g["items"])
    if rest:
        n2, f2, bad = delete(rest)
        n, freed, failed = n + n2, freed + f2, failed + bad
    return n, freed, failed


def _truncate(path):
    with open(path, "w", encoding="utf-8"):
        pass


def delete(items):
    """→ (刪掉幾個, 清出多少 bytes, [刪不掉的路徑])。.log 只清空內容（軟體可能正開著它）。"""
    n, freed, failed = 0, 0, []
    for p in items:
        b = _tree(p)[0]
        try:
            if os.path.isdir(p) and not os.path.islink(p) and os.path.basename(p).lower().startswith("tmp"):
                os.rmdir(p)                                # 空的 tmpXXXXXXXX：有東西就刪不掉，不會誤刪別的程式的
            elif os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
                if os.path.exists(p):
                    left = _tree(p)[0]
                    freed += b - left
                    failed.append(p)
                    continue
            elif p.lower().endswith(".log"):
                _truncate(p)
            else:
                os.remove(p)
        except OSError:
            failed.append(p)
            continue
        n += 1
        freed += b
    return n, freed, failed


def human(b):
    b = float(b)
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024 or u == "GB":
            return f"{b:.0f} {u}" if u == "B" else f"{b:.1f} {u}"
        b /= 1024.0
    return f"{b:.1f} GB"


def trim_logs(log_dir, keep_days=LOG_KEEP_DAYS, max_bytes=LOG_MAX_BYTES, keep_bytes=LOG_KEEP_BYTES, now=None):
    """紀錄檔只留最近：超過 keep_days 天沒動過的截圖、報告、zip 刪掉；超過 max_bytes 的 .log / .jsonl 只留最後
    keep_bytes（從一整行開始），前面加一行說明。→ (刪掉幾個, 縮短幾個)。"""
    now = time.time() if now is None else now
    n_del = n_trim = 0
    try:
        names = os.listdir(str(log_dir))
    except OSError:
        return 0, 0
    for nm in names:
        p = os.path.join(str(log_dir), nm)
        low = nm.lower()
        try:
            if not os.path.isfile(p):
                continue
            if low.endswith((".png", ".zip")) or (low.endswith(".txt") and now - os.path.getmtime(p) > keep_days * 86400):
                if now - os.path.getmtime(p) > keep_days * 86400:
                    os.remove(p)
                    n_del += 1
                continue
            if low.endswith((".log", ".jsonl")) and os.path.getsize(p) > max_bytes:
                with open(p, "rb") as f:
                    f.seek(-keep_bytes, os.SEEK_END)
                    tail = f.read()
                cut = tail.find(b"\n")
                tail = tail[cut + 1:] if 0 <= cut < len(tail) - 1 else tail
                head = (f"（{time.strftime('%Y-%m-%d %H:%M')} 紀錄檔超過 {max_bytes // 1_000_000} MB，"
                        f"前面比較舊的已經刪掉，只留最後 {keep_bytes // 1_000_000} MB）\n").encode("utf-8")
                with open(p, "wb") as f:
                    f.write((head if low.endswith(".log") else b"") + tail)
                n_trim += 1
        except OSError:
            continue
    return n_del, n_trim
