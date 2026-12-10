"""這台電腦的設定與資料夾位置。

所有「每台電腦不一樣」的東西都放在使用者資料夾，不放在工具資料夾（更新、上傳 GitHub 都不會碰到）：
    Windows：%LOCALAPPDATA%\\MagicTool\\
        settings.toml        資料夾、輸出位置、蝕刻紀錄、Google Sheet（可以用記事本改，也可以在 ⚙ 設定 改）
        gui_state.json       介面狀態：上次的資料夾、功能、參數、分隔線位置
        secrets\\             金鑰（service_account.json）；不會被同步或上傳
        logs\\                app.log、error.log、crash.log
    macOS  ：~/Library/Application Support/MagicTool/（同樣的檔案）
    其他系統：~/.magictool/

測試或攜帶式使用時，可以用環境變數 MAGIC_DATA 指定別的位置。
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from ..yeep_core import settings as YS

APP_FOLDER = "MagicTool"
TOOL_ROOT = Path(__file__).resolve().parents[2]

DEFAULTS = {
    # 每台機台預設開啟的資料夾（空白 = 第一次使用時自己選）
    "folders": {"PPMS": "", "SQUID": "", "Raman": ""},
    # 分析結果（圖、CSV、result.json）存放位置；空白 = 文件\MagicTool 輸出
    "output_root": "",
    "fig_format": "png",
    "dpi": 200,
    "update_backups": 3,             # v0.60：收更新前留幾份舊版本（D:\MagicTool\_backup；1 ～ 10）
    "etching": {
        "csv_path": "",              # 空白 = %LOCALAPPDATA%\MagicTool\etching\etch_rate_log.csv
        "xlsx_mirror": False,        # True = 每次寫入也更新同名 .xlsx
        "gsheet_enabled": False,     # True = 新增 / 修改 / 刪除時也同步到 Google Sheet
        "gsheet_key": "",            # 試算表網址或 key（網址裡的 gid 會用來選工作表）
        "gsheet_worksheet": "",      # 工作表名稱；空白 = 網址裡的那張（沒有 gid 就是第一張）
        "gsheet_script_url": "",     # Apps Script 網頁應用程式網址（…/exec）；有填就用它寫入（同事不需要金鑰）
        "gsheet_token": "",          # Apps Script 的通行碼
        "service_account": "",       # 金鑰路徑；空白 = secrets\service_account.json
    },
    # 製程 → 樣品頁
    "samples": {
        "user": "",                  # 使用者名稱（每個人的樣品分開記）
        "root": "",                  # 樣品根目錄，例如 …\SynologyDrive\00 Users\01 Yeep\00 Samples
        "record_name": "{folder}.json",   # 每個樣品資料夾裡的紀錄檔名稱；{folder} = 樣品資料夾名稱
        "folder_rule": "",           # 步驟資料夾的命名規則（正規表示式）；空白 = 「NN 名稱」
        "sheet": "",                 # 試算表網址或 .xlsx / .csv 檔
        "service_account": "",       # 空白 = 和蝕刻紀錄共用
        "sheet_sync": False,         # True = 新增 / 修改步驟、狀態、結果時自動寫進試算表
        "sheet_script_url": "",      # 裝在樣品試算表裡的 Apps Script 網址（…/exec）
        "sheet_token": "",           # Apps Script 通行碼
    },
}


def data_dir() -> Path:
    return YS.app_data_dir(APP_FOLDER, env="MAGIC_DATA", unix_name=".magictool")


def secrets_dir() -> Path:
    p = data_dir() / "secrets"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings_path() -> Path:
    return data_dir() / "settings.toml"


# v0.52：讀寫設定檔的通用部分在 magic/yeep_core/settings.py（之後所有軟體共用）；這裡留 Magic Tool 自己的預設值和位置
_merge = YS.merge
_load_toml = YS.load_toml
_load_toml_fallback = YS.load_toml_fallback
_parse_scalar = YS.parse_scalar
_toml_value = YS.toml_value


HEADER = """# ============================================================
#  Magic Tool 這台電腦的設定（也可以在軟體的 ⚙ 設定 裡修改）
#  Windows 路徑請用單引號 '...'，反斜線就不用寫兩次
# ============================================================
"""


def dumps(data: dict) -> str:
    return YS.dumps(data, HEADER)


def load_settings() -> dict:
    path = settings_path()
    if not path.exists():
        return copy.deepcopy(DEFAULTS)
    try:
        return _merge(DEFAULTS, _load_toml(path))
    except Exception:
        return copy.deepcopy(DEFAULTS)


def save_settings(data: dict) -> Path:
    path = settings_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(dumps(_merge(DEFAULTS, data)), encoding="utf-8")
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------------------
# v0.52：使用者身分（所有 Yeep 的軟體共用 %LOCALAPPDATA%\Yeep\identity.json）
# ---------------------------------------------------------------------------
def _identity_env():
    """測試（MAGIC_DATA 指到暫存資料夾）時，身分檔也放在那裡，不碰真的 identity.json。"""
    if os.environ.get("MAGIC_DATA") and not os.environ.get("YEEP_DATA"):
        os.environ["YEEP_DATA"] = str(Path(os.environ["MAGIC_DATA"]) / "Yeep")


def user_name(settings=None) -> str:
    """顯示名稱：identity.json 優先；沒有就用以前存在設定裡的（樣品頁的使用者名稱）。"""
    from ..yeep_core import identity
    _identity_env()
    n = identity.get_name()
    if n:
        return n
    s = settings if settings is not None else load_settings()
    return str((s.get("samples") or {}).get("user") or "").strip()


def set_user_name(name) -> Path:
    from ..yeep_core import identity
    _identity_env()
    return identity.save_name(name)


def identity_exists() -> bool:
    from ..yeep_core import identity
    _identity_env()
    return identity.load() is not None


def documents_dir() -> Path:
    home = Path.home()
    for cand in (home / "Documents", home / "文件", home / "My Documents"):
        if cand.is_dir():
            return cand
    return home


def output_root(settings=None) -> Path:
    s = settings or load_settings()
    p = s.get("output_root") or ""
    return Path(os.path.expandvars(os.path.expanduser(p))) if p else documents_dir() / "MagicTool 輸出"


def etching_csv(settings=None) -> Path:
    s = settings or load_settings()
    p = (s.get("etching") or {}).get("csv_path") or ""
    return Path(os.path.expandvars(os.path.expanduser(p))) if p else data_dir() / "etching" / "etch_rate_log.csv"


def service_account_path(settings=None) -> Path:
    s = settings or load_settings()
    p = (s.get("etching") or {}).get("service_account") or ""
    return Path(os.path.expandvars(os.path.expanduser(p))) if p else secrets_dir() / "service_account.json"


# ---------------------------------------------------------------------------
# 介面狀態（JSON，程式自己讀寫）
# ---------------------------------------------------------------------------
def gui_state_path() -> Path:
    return data_dir() / "gui_state.json"


def load_gui_state() -> dict:
    try:
        return json.loads(gui_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_gui_state(data: dict) -> None:
    path = gui_state_path()
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass
