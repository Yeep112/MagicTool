"""設定檔的通用部分：每台電腦的資料夾在哪裡、讀寫 JSON / 簡單的 TOML、和預設值合併、安全地寫檔。

做什麼
  app_data_dir(名稱)      這台電腦放設定的資料夾（Windows %LOCALAPPDATA%\\名稱、Mac ~/Library/Application Support/名稱）
  merge(預設, 讀到的)      巢狀 dict 合併（讀到的蓋過預設；預設有、讀到沒有的保留）
  load_toml / dumps        讀 TOML（Python 3.11+ 用 tomllib，3.9 / 3.10 用 tomli，都沒有就用內建的簡單讀法）、寫成 TOML
  atomic_write_text        先寫 .tmp 再改名（寫到一半當機也不會壞掉舊檔）
  read_json / write_json   讀不到回傳預設值；寫入用 atomic_write_text

怎麼用
  root = app_data_dir("MagicTool", env="MAGIC_DATA", unix_name=".magictool")
  data = merge(DEFAULTS, load_toml(root / "settings.toml"))

依賴：只有標準函式庫（tomllib / tomli 有就用）。
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path


def app_data_dir(app, env=None, unix_name=None, create=True):
    """這台電腦放 app 設定的資料夾。env：測試或攜帶式使用時可以用這個環境變數指定別的位置。"""
    if env and os.environ.get(env):
        p = Path(os.environ[env])
    elif os.environ.get("LOCALAPPDATA"):
        p = Path(os.environ["LOCALAPPDATA"]) / app
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / app
    else:
        p = Path.home() / (unix_name or "." + app.lower())
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def load_toml(path):
    try:
        import tomllib
    except ModuleNotFoundError:          # Python 3.10 以前
        try:
            import tomli as tomllib
        except ModuleNotFoundError:
            return load_toml_fallback(path)
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_toml_fallback(path):
    """沒有 tomllib / tomli 時，只讀得懂 dumps 寫出來的簡單格式。"""
    out, table = {}, None
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            table = out.setdefault(line[1:-1].strip(), {})
            continue
        if "=" not in line:
            continue
        k, v = (s.strip() for s in line.split("=", 1))
        (table if table is not None else out)[k] = parse_scalar(v)
    return out


def parse_scalar(v):
    if v.startswith("'") and v.endswith("'"):
        return v[1:-1]
    if v.startswith('"') and v.endswith('"'):
        return json.loads(v)
    if v in ("true", "false"):
        return v == "true"
    if v.startswith("["):
        try:
            return json.loads(v.replace("'", '"'))
        except ValueError:
            return []
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    s = "" if v is None else str(v)
    if "'" not in s and "\n" not in s:
        return f"'{s}'"                      # 單引號：Windows 路徑的反斜線不用寫兩次
    return json.dumps(s, ensure_ascii=False)


def dumps(data, header=""):
    """dict → TOML 文字（一層表格；更深的 dict 不寫）。header 放在最上面（註解）。"""
    lines = [header] if header else []
    for k, v in data.items():
        if not isinstance(v, dict):
            lines.append(f"{k} = {toml_value(v)}")
    for name, table in data.items():
        if isinstance(table, dict):
            lines.append(f"\n[{name}]")
            for k, v in table.items():
                if not isinstance(v, dict):
                    lines.append(f"{k} = {toml_value(v)}")
    return "\n".join(lines) + "\n"


def atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default) if default is not None else {}


def write_json(path, data, indent=1):
    return atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent, default=str))
