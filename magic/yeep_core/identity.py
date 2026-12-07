"""使用者身分：所有 Yeep 的軟體共用一個檔案 %LOCALAPPDATA%\\Yeep\\identity.json，內容 {"name": "顯示名稱"}。

做什麼
  path()          identity.json 在哪裡（Windows %LOCALAPPDATA%\\Yeep、Mac ~/Library/Application Support/Yeep）
  load()          讀整個檔（沒有或壞掉 → None）
  get_name()      顯示名稱（沒有 → 空字串）
  save_name(名稱)  寫回去（檔裡其他欄位保留；先寫 .tmp 再改名）

怎麼用
  不存在時由各軟體的設定精靈建立（save_name）；已存在就直接讀（get_name）。
  測試時設環境變數 YEEP_DATA 指到暫存資料夾，不會碰到真的檔。

依賴：yeep_core.settings（只用標準函式庫）。
"""
from __future__ import annotations

import os
from pathlib import Path

from . import settings as S

FILE = "identity.json"


def folder(create=False):
    env = os.environ.get("YEEP_DATA")
    if env:
        p = Path(env)
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p
    return S.app_data_dir("Yeep", unix_name=".yeep", create=create)


def path():
    return folder() / FILE


def load():
    p = path()
    if not p.is_file():
        return None
    d = S.read_json(p, default={})
    return d if isinstance(d, dict) else None


def get_name(default=""):
    d = load() or {}
    n = str(d.get("name") or "").strip()
    return n or default


def save_name(name):
    name = str(name or "").strip()
    d = load() or {}
    d["name"] = name
    folder(create=True)
    return S.write_json(path(), d, indent=2)
