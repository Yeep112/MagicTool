"""處理流程：「去宇宙射線 → Si 校正 → 平滑 → 背景 → 擬合」這一串步驟（看得到、點得到），和存成檔案分享給同學。

流程檔（.magicflow.json）= 哪一台機台、哪一個分析、全部參數（文字），加上給人看的步驟清單。
讀進來時：同一個分析就套參數（可以 Ctrl+Z 復原）；不認得的參數不管、少的參數用預設。不碰 Tk。
"""
from __future__ import annotations

import json
import os
import time

EXT = ".magicflow.json"
VERSION = 1

# 每一步：(名稱, 控制它的參數, 說明這一步現在怎麼做（p → 文字；None = 這一步關掉）)
#   名稱照實際的順序（平滑在背景之前：都是線性的，先後結果幾乎一樣）


def _on(v):
    return v not in (False, None, "", 0, "0", "False", "false")


def _despike(p):
    return "開" if _on(p.get("despike")) else None


def _si(p):
    return "對齊 520.7" if _on(p.get("si_cal")) else None


def _smooth(p):
    try:
        k = int(p.get("smooth") or 0)
    except (TypeError, ValueError):
        return None
    if k < 3:
        return None
    return f"{max(5, k + (1 - k % 2))} 點"


def _bg(p):
    b = str(p.get("baseline") or p.get("method") or "")
    if not b or b.startswith("不") or b == "無":
        return None
    if "多項式" in b:
        return f"{b}（{p.get('degree', 3)} 階）"
    return b


def _fit(p):
    if "fit" in p and not _on(p.get("fit")):
        return "取範圍內最大值"
    prof = str(p.get("profile") or "Lorentzian")
    return prof.split("（")[0]


STEPS = [
    ("去宇宙射線", "despike", _despike),
    ("Si 校正", "si_cal", _si),
    ("平滑", "smooth", _smooth),
    ("背景", ("baseline", "method"), _bg),
    ("擬合", ("fit", "profile"), _fit),
]


def steps(keys, p):
    """這個分析有的步驟：[(序號, 名稱, 現在怎麼做 or None, 要跳到的參數)]。keys = 這個分析有哪些參數。"""
    keys = set(keys)
    out = []
    for name, ctl, how in STEPS:
        ctls = ctl if isinstance(ctl, tuple) else (ctl,)
        have = [k for k in ctls if k in keys]
        if not have:
            continue
        if name == "擬合" and "fit" not in keys and "profile" not in keys:
            continue
        out.append((len(out) + 1, name, how(p), have[0]))
    return out


def steps_text(st):
    marks = "①②③④⑤⑥⑦⑧⑨"
    return " → ".join(f"{marks[i - 1] if i <= len(marks) else i} {n}" + (f"（{h}）" if h else "（關）")
                      for i, n, h, _ in st)


def make(instrument, analysis, params, keys=None, note=""):
    from .. import __version__
    st = steps(keys if keys is not None else params.keys(), params)
    return {"magic_flow": VERSION, "instrument": instrument, "analysis": analysis,
            "params": {k: (bool(v) if isinstance(v, bool) else str(v)) for k, v in params.items()},
            "steps": [f"{n}：{h or '關'}" for _, n, h, _ in st], "note": note,
            "app": f"Magic Tool {__version__}", "saved": time.strftime("%Y-%m-%d %H:%M")}


def save(path, flow):
    if not str(path).lower().endswith(".json"):
        path = str(path) + EXT
    with open(path, "w", encoding="utf-8") as f:
        json.dump(flow, f, ensure_ascii=False, indent=2)
    return path


def load(path):
    """讀流程檔；格式不對丟 ValueError（中文說明）。"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except json.JSONDecodeError:
        raise ValueError(f"{os.path.basename(path)} 不是流程檔（JSON 格式不對）") from None
    if not isinstance(d, dict) or "magic_flow" not in d:
        if isinstance(d, dict) and "analysis" in d and "params" in d and "instrument" in d:
            return d                                    # result.json 也有分析和參數：一樣可以套
        raise ValueError(f"{os.path.basename(path)} 不是 Magic Tool 的流程檔")
    if not isinstance(d.get("params"), dict) or not d.get("analysis"):
        raise ValueError("流程檔裡沒有分析或參數")
    return d
