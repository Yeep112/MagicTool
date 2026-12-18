"""Yeep Hub 的 Magic Tool 卡片：樣品數、最近一次蝕刻速率、最近匯出的結果（v0.74.0）（v0.64.0；寫檔用 yeep-core 1.1.0 的 hubstatus）。

Yeep Hub 打開、視窗回到前面時讀 `%LOCALAPPDATA%\\Yeep\\status\\magictool.json`（格式見 Yeep112/YeepHub 的 docs/integration.md）。
樣品頁和蝕刻精靈各自知道一半的資料，所以這裡把「上次寫的值」存在 Magic Tool 自己的資料夾（hub_card.json），
每次只更新知道的那一半，再把整份寫出去。

- context 的 `sample` 是樣品頁現在選的樣品編號：Yeep Hub 外掛的按鈕可以寫 `{sample}`（例如 `D:\\Data\\{sample}`）。
- 測試（MAGIC_DATA 指到暫存資料夾）而且沒設 YEEPHUB_STATUS_DIR 時，寫到 MAGIC_DATA\\Yeep\\status，不碰真的 Yeep Hub
  （跟 identity.json 的做法一樣，見 core/settings.py 的 `_identity_env`）。
- 任何錯誤都吞掉：給卡片看的東西不能讓 Magic Tool 本身出錯。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

APP_ID = "magictool"
CACHE = "hub_card.json"


def status_dir():
    """None = 用 yeep-core hubstatus 的預設位置。"""
    if os.environ.get("YEEPHUB_STATUS_DIR"):
        return os.environ["YEEPHUB_STATUS_DIR"]
    if os.environ.get("MAGIC_DATA"):
        return str(Path(os.environ["MAGIC_DATA"]) / "Yeep" / "status")
    return None


def _cache_path():
    from . import settings as S
    return S.data_dir() / CACHE


def _load():
    try:
        with open(_cache_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def fmt_rate(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return ""
    if v != v:                       # NaN
        return ""
    return f"{v:.3g} nm/s"


def etch_from_log(path):
    """紀錄 CSV 的最後一筆（最新寫入的）→ {"rate", "material", "date", "through"}；沒有紀錄回傳 None。"""
    from ..etching import store
    df = store.read_log(path)
    if not len(df):
        return None
    row = df.iloc[-1]
    rate = fmt_rate(row.get("R_hBN(nm/sec)"))
    if not rate:
        return None
    return {"rate": rate, "material": str(row.get("Material") or "").strip(),
            "date": str(row.get("DateTime") or "").strip()[:16], "through": bool(row.get("Etched through"))}


def build(data):
    """快取的值 → hubstatus 的 (items, line, context)。"""
    items, parts = [], []
    if data.get("samples") is not None:
        items.append(("樣品", f"{data['samples']} 個"))
        if data.get("active"):
            items.append(("進行中", f"{data['active']} 個", "info"))
    etch = data.get("etch") or {}
    if etch.get("rate"):
        mat = etch.get("material") or ""
        items.append(("最近蝕刻速率", (f"≥ " if etch.get("through") else "") + etch["rate"] + (f" {mat}" if mat else "")))
        if etch.get("date"):
            parts.append(f"最近一次蝕刻 {etch['date']}")
    res = data.get("result") or {}
    if res.get("value"):                                  # v0.74.0：最近匯出的分析結果
        items.append(("最近結果", (f"{res['sample']} " if res.get("sample") else "") + res["value"]))
        if res.get("analysis"):
            parts.append(f"最近匯出 {res['analysis']}" + (f"（{res['date']}）" if res.get("date") else ""))
    if data.get("sample"):
        parts.append(f"現在選的樣品 {data['sample']}")
    ctx = {"sample": data["sample"]} if data.get("sample") else {}
    return items, "；".join(parts), ctx


def update(samples=None, active=None, etch=None, sample=None, now=None, result=None):
    """更新知道的那幾項（None = 不變），寫出卡片的即時數據。成功回傳路徑，失敗回傳 None。"""
    try:
        data = _load()
        if samples is not None:
            data["samples"] = int(samples)
        if active is not None:
            data["active"] = int(active)
        if etch is not None:
            data["etch"] = etch or {}
        if sample is not None:
            data["sample"] = str(sample)
        if result is not None:
            data["result"] = dict(result)
        data["t"] = time.time() if now is None else now
        _save(data)
        from ..yeep_core import hubstatus
        items, line, ctx = build(data)
        return hubstatus.write(APP_ID, items, line=line, context=ctx, base=status_dir(), now=now)
    except Exception:  # noqa: BLE001
        return None


def update_etch(path):
    """蝕刻紀錄寫入／修改之後（可以在背景執行緒呼叫：只讀 CSV、寫小檔，不碰 Tk）。"""
    try:
        return update(etch=etch_from_log(path) or {})
    except Exception:  # noqa: BLE001
        return None
