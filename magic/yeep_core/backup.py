"""備份：改檔案之前先留一份（加上時間），只留最近幾份。

做什麼
  backup_file(檔案, 資料夾=None, keep=10)   複製一份到 <資料夾>/<檔名>.<時間>.bak，回傳備份的路徑（檔案不存在 → None）
  list_backups(檔案, 資料夾=None)            這個檔案的備份（新的在前面）
  prune(檔案, 資料夾=None, keep=10)          只留最近 keep 份
  restore(備份, 檔案)                        用備份蓋回去（蓋之前也先備份一次現在的）

怎麼用
  例如紀錄檔升級格式前：backup_file(csv_path)；資料夾不給 = 原檔旁邊的 _backup 資料夾。

依賴：只有標準函式庫。
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path


def _dir(src, folder):
    return Path(folder) if folder else Path(src).parent / "_backup"


def backup_file(src, folder=None, keep=10):
    src = Path(src)
    if not src.is_file():
        return None
    d = _dir(src, folder)
    d.mkdir(parents=True, exist_ok=True)
    ns = time.time_ns()                                   # 同一秒內好幾份也照時間排（檔名就是順序）
    stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(ns // 1_000_000_000)) + f"_{ns % 1_000_000_000:09d}"
    dst = d / f"{src.name}.{stamp}.bak"
    while dst.exists():
        ns += 1
        stamp = stamp[:-9] + f"{ns % 1_000_000_000:09d}"
        dst = d / f"{src.name}.{stamp}.bak"
    shutil.copy2(src, dst)
    prune(src, folder, keep)
    return dst


def list_backups(src, folder=None):
    src = Path(src)
    d = _dir(src, folder)
    if not d.is_dir():
        return []
    return sorted(d.glob(f"{src.name}.*.bak"), key=lambda p: p.name, reverse=True)      # 檔名裡的時間排（copy2 會保留原檔的修改時間）


def prune(src, folder=None, keep=10):
    removed = []
    for p in list_backups(src, folder)[max(int(keep), 1):]:
        try:
            p.unlink()
            removed.append(p)
        except OSError:
            pass
    return removed


def restore(bak, dst, folder=None):
    dst = Path(dst)
    if dst.is_file():
        backup_file(dst, folder)
    shutil.copy2(bak, dst)
    return dst
