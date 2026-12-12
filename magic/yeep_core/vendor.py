"""把 yeep_core 的固定版本複製進各軟體，並檢查複製來的檔案沒有被直接改過。

  fingerprint(path)                檔案內容（換行統一成 \\n）的 SHA-256 前 12 碼（和以前 docs/shared-code.md 用的一樣）
  vendor(dst, modules=None)        把這個套件（或只挑幾個模組）複製到 dst，寫 dst/_yeep_core.json：
                                   {"package": "yeep-core", "version", "source", "files": {檔名: 指紋}}；回傳 manifest
  read_manifest(folder)            讀 _yeep_core.json（沒有就回 None）
  verify(folder)                   比對 folder 裡的檔案和 manifest：回傳 [(檔名, 原因)]，全部一樣 = []
                                   原因：「不見了」「被改過」；manifest 沒列、但看起來是複製來的不算（軟體自己的檔可以放旁邊）

軟體自己的檔名可以和 yeep_core 的模組放在同一個資料夾（例如 LowTempAnalysis 的 lta/core/），verify 只看 manifest 列的。
依賴：只用標準函式庫；能在 Python 3.9 跑。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil

MANIFEST = "_yeep_core.json"
SOURCE = "https://github.com/Yeep112/yeep-core"
_HERE = os.path.dirname(os.path.abspath(__file__))


def fingerprint(path) -> str:
    with open(path, "rb") as f:
        data = f.read().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()[:12]


def _version() -> str:
    try:
        from . import __version__
        return str(__version__)
    except ImportError:          # 被當成單一檔案載入時
        return "0.0.0"


def available_modules() -> list:
    return sorted(n[:-3] for n in os.listdir(_HERE) if n.endswith(".py") and n != "__init__.py")


def vendor(dst, modules=None, with_init=True) -> dict:
    """複製到 dst。modules=None → 全部（含 __init__.py、README.md）；給清單 → 只複製那些模組（不含 __init__，除非 with_init）。"""
    os.makedirs(dst, exist_ok=True)
    if modules is None:
        names = [n for n in os.listdir(_HERE) if n.endswith(".py") or n == "README.md"]
    else:
        unknown = [m for m in modules if m not in available_modules()]
        if unknown:
            raise ValueError("yeep_core 沒有這些模組：" + "、".join(unknown))
        names = [m + ".py" for m in modules] + (["__init__.py"] if with_init else [])
    files = {}
    for n in sorted(names):
        shutil.copyfile(os.path.join(_HERE, n), os.path.join(dst, n))
        files[n] = fingerprint(os.path.join(dst, n))
    man = {"package": "yeep-core", "version": _version(), "source": SOURCE, "files": files,
           "note": "這個資料夾列在 files 的檔案是從 yeep-core 複製來的固定版本，不要直接改；要改先改 yeep-core、發新版本，再重新複製。"}
    with open(os.path.join(dst, MANIFEST), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return man


def read_manifest(folder):
    p = os.path.join(folder, MANIFEST)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def verify(folder) -> list:
    man = read_manifest(folder)
    if man is None:
        return [(MANIFEST, "不見了")]
    bad = []
    for name, fp in sorted(man.get("files", {}).items()):
        p = os.path.join(folder, name)
        if not os.path.exists(p):
            bad.append((name, "不見了"))
        elif fingerprint(p) != fp:
            bad.append((name, "被改過"))
    return bad
