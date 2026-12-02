"""樣品清單的進階搜尋：搜尋框可以打條件（和一般文字混著用，空白分開）。

    hbn<20        hBN 厚度（AFM 那一步）小於 20 nm        hbn>=10、hbn=15 也可以
    tc>5          Tc（結果）大於 5 K
    r<1000        電阻（結果）小於 1000 Ω
    有:afm        有 AFM 這一步（也可以 有:contact、有:raman、有:transfer…，或中文 有:轉移）
    沒有:contact  還沒有 contact
    狀態:量測中   狀態（製作中、擱置、量測中、已量測、放棄）
    其他文字      編號、類型、專案名稱裡有這些字
"""
from __future__ import annotations

import re

from . import steps as K

_COND = re.compile(r"^(hbn|tc|r)\s*(<=|>=|<|>|=)\s*([-+]?\d*\.?\d+)$", re.I)
OPS = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b,
       "=": lambda a, b: abs(a - b) < 1e-9 * max(1.0, abs(b))}
HELP = "進階：hbn<20　tc>5　r<1000　有:afm　沒有:contact　狀態:量測中（可以混著用，空白分開）"


def parse(text):
    """回傳 (條件清單, 一般文字清單)。"""
    conds, words = [], []
    for tok in str(text or "").replace("：", ":").split():
        m = _COND.match(tok)
        if m:
            conds.append(("num", m.group(1).lower(), m.group(2), float(m.group(3))))
            continue
        if ":" in tok:
            k, _, v = tok.partition(":")
            k = k.strip().lower()
            if k in ("有", "has") and v:
                conds.append(("has", _kind(v), True, None))
                continue
            if k in ("沒有", "無", "no") and v:
                conds.append(("has", _kind(v), False, None))
                continue
            if k in ("狀態", "state") and v:
                conds.append(("state", _state(v), None, None))
                continue
        words.append(tok.lower())
    return conds, words


def _kind(v):
    v = v.strip().lower()
    for k in K.LIBRARY:
        if v == k or v == str(K.label(k)).lower():
            return k
    return v


def _state(v):
    v = v.strip().lower()
    for k, (zh, en, _) in K.STATES.items():
        if v in (k, zh.lower(), en.lower()):
            return k
    return v


def values(rec):
    """紀錄裡可以比的數值：hBN 厚度（最後一次 AFM）、Tc、R。"""
    out = {}
    for st in rec.get("steps", []) or []:
        if st.get("kind") == "afm" and (st.get("params") or {}).get("hbn_nm") is not None:
            try:
                out["hbn"] = float(st["params"]["hbn_nm"])
            except (TypeError, ValueError):
                pass
    res = rec.get("results") or {}
    for key, k2 in (("tc", "tc_k"), ("r", "r_ohm")):
        try:
            if res.get(k2) is not None:
                out[key] = float(res[k2])
        except (TypeError, ValueError):
            pass
    return out


def kinds(rec):
    out = set()
    for st in rec.get("steps", []) or []:
        out.add(st.get("kind"))
        for sub in st.get("subs", []) or []:
            if isinstance(sub, dict) and sub.get("on", True):
                out.add(sub.get("kind"))
    return out


def match(hay, rec, state, conds, words):
    """hay：編號、類型、專案…合在一起的文字；rec：樣品紀錄；state：目前狀態。"""
    h = str(hay or "").lower()
    if any(w not in h for w in words):
        return False
    vals = values(rec or {})
    ks = kinds(rec or {})
    for typ, a, b, c in conds:
        if typ == "num":
            if a not in vals or not OPS[b](vals[a], c):
                return False
        elif typ == "has":
            if (a in ks) != b:
                return False
        elif typ == "state":
            if state != a:
                return False
    return True


def related_files(label, folders, limit=200):
    """在幾個資料夾裡找檔名有這個樣品編號的量測檔（編號前後不能是數字或英文字母：202 不會配到 2021）。
    回傳 [(資料夾, 路徑)]。"""
    import os
    lab = re.escape(str(label).strip())
    if not lab:
        return []
    pat = re.compile(rf"(?<![0-9A-Za-z]){lab}(?![0-9A-Za-z])", re.I)
    out = []
    for folder in folders:
        if not folder or not os.path.isdir(folder):
            continue
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("MagicTool 輸出", "筆記圖")]
            for fn in files:
                if pat.search(fn) and not fn.startswith("~$"):
                    out.append((folder, os.path.join(root, fn)))
                    if len(out) >= limit:
                        return out
            if root.count(os.sep) - folder.count(os.sep) >= 2:
                dirs[:] = []
    return out


def guess_sample(path, info, samples):
    """量測檔 → 哪一顆樣品：檔名或 .dat 檔頭（INFO 行，例如 SAMPLE_MATERIAL、SAMPLE_COMMENT）裡有樣品編號
    （前後不是數字或英文字母）。好幾顆都對得上時取編號最長的。沒有 → None。"""
    import os
    texts = [os.path.basename(str(path or ""))] + [str(v) for v in (info or {}).values()]
    best = None
    for smp in samples:
        lab = str(smp.get("label", "")).strip()
        if len(lab) < 2:
            continue
        pat = re.compile(rf"(?<![0-9A-Za-z]){re.escape(lab)}(?![0-9A-Za-z])", re.I)
        if any(pat.search(t) for t in texts):
            if best is None or len(lab) > len(best["label"]):
                best = smp
    return best
