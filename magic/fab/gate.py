"""樣品的閘極與幾何（v0.72.0）：底閘 / 頂閘的電容和每伏特誘發的載子濃度、通道寬 W / 長 L、樣品座（哪個磁場軸垂直樣品）。

存在紀錄檔的 "gate"（只存使用者改過的；沒存的用預設）：
    {"bg": {"material": "SiO2", "t_nm": 280, "eps": 3.9, "on": true},
     "tg": {"material": "hBN", "t_nm": null, "eps": 3.4, "on": true},   # t_nm 空白 = 用 AFM 量到的頂層 hBN
     "w_um": 2.0, "l_um": 5.0,
     "holder": "parallel" | "vertical" | ""}
LowTempAnalysis 讀得到（樣品資料夾的 <資料夾>.json，只讀）；格式改了要記在 docs/shared-code.md。

換算：C = ε0·εr / t（F/m²）、n/V = C / e；SiO2 280 nm → 12.3 nF/cm²、7.7×10¹⁰ cm⁻²/V。
樣品座：平行板 → y 垂直樣品（x、z 在面內）；垂直板 → z 垂直樣品（x、y 在面內）（使用者 2026-12 說的）。
只用標準函式庫。
"""
from __future__ import annotations

import copy

EPS0 = 8.8541878128e-12      # F/m
E = 1.602176634e-19          # C

# 常見的介電層（相對介電常數；換材料時帶入這個值，使用者可以再改）
EPS = {"SiO2": 3.9, "hBN": 3.4, "Al2O3": 9.0, "HfO2": 20.0, "Si3N4": 7.5}

HOLDERS = {"parallel": ("平行板", "y", ("x", "z")), "vertical": ("垂直板", "z", ("x", "y"))}

DEFAULT = {"bg": {"material": "SiO2", "t_nm": 280.0, "eps": 3.9, "on": True},
           "tg": {"material": "hBN", "t_nm": None, "eps": 3.4, "on": False},
           "w_um": None, "l_um": None, "holder": ""}


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def eps_of(material, default=None):
    """材料名 → 介電常數（不分大小寫、忽略底線和空白）；不認得 → default。"""
    k = str(material or "").replace("_", "").replace(" ", "").lower()
    for name, e in EPS.items():
        if name.lower() == k:
            return e
    return default


def top_hbn_nm(rec):
    """頂層 hBN 厚度：最後一次 AFM 量的 hbn_nm；沒有 → 第一次轉移最上面那層 hBN 寫的厚度；都沒有 → None。"""
    rec = rec or {}
    found = None
    for st in rec.get("steps", []) or []:
        p = st.get("params") or {}
        if st.get("kind") == "afm" and _num(p.get("hbn_nm")) is not None:
            found = _num(p["hbn_nm"])
    if found is not None:
        return found
    for st in rec.get("steps", []) or []:
        if st.get("kind") == "transfer":
            layers = (st.get("params") or {}).get("layers") or []
            if layers:
                m, t = layers[-1][0], layers[-1][1] if len(layers[-1]) > 1 else None
                if "hbn" in str(m).lower().replace("-", "") and _num(t) is not None:
                    return _num(t)
            break
    return None


def has_top_gate(rec):
    """紀錄裡看得出有頂閘嗎：有鍍膜步驟的名字或參數寫 top gate / 頂閘 / TG。"""
    for st in (rec or {}).get("steps", []) or []:
        txt = " ".join(str(v) for v in [st.get("name", ""), st.get("note", "")] + list((st.get("params") or {}).values()))
        low = txt.lower()
        if "top gate" in low or "topgate" in low or "頂閘" in txt or "上閘" in txt or " tg" in f" {low}":
            return True
    return False


def settings(rec):
    """紀錄的 "gate" 合上預設（不改 rec）。頂閘沒寫厚度 → t_auto = 頂層 hBN 厚度。"""
    g = copy.deepcopy(DEFAULT)
    saved = (rec or {}).get("gate") or {}
    for side in ("bg", "tg"):
        if isinstance(saved.get(side), dict):
            g[side].update({k: v for k, v in saved[side].items() if k in DEFAULT[side]})
    for k in ("w_um", "l_um", "holder"):
        if k in saved:
            g[k] = saved[k]
    if "tg" not in saved or "on" not in (saved.get("tg") or {}):
        g["tg"]["on"] = has_top_gate(rec)
    g["tg"]["t_auto"] = top_hbn_nm(rec)
    return g


def capacitance(t_nm, eps):
    """→ (C nF/cm², n 每伏特 cm⁻²/V)；厚度或介電常數不對 → (None, None)。"""
    t, e = _num(t_nm), _num(eps)
    if not t or t <= 0 or not e or e <= 0:
        return None, None
    c = EPS0 * e / (t * 1e-9)                 # F/m²
    return c * 1e5, c / E * 1e-4               # nF/cm²（1 F/m² = 1e5 nF/cm²）、cm⁻²/V


def compute(g):
    """settings() 的結果 → {"bg": {...,"t":, "C":, "n_per_V":}, "tg": …, "squares": L/W, "perp": "y"/"z"/None}。"""
    out = {}
    for side in ("bg", "tg"):
        s = dict(g.get(side) or {})
        t = _num(s.get("t_nm"))
        src = "填的"
        if t is None and side == "tg":
            t, src = _num(s.get("t_auto")), "頂層 hBN"
        c, n = capacitance(t, s.get("eps"))
        s.update(t=t, t_src=src, C=c, n_per_V=n)
        out[side] = s
    w, l_ = _num(g.get("w_um")), _num(g.get("l_um"))
    out["w_um"], out["l_um"] = w, l_
    out["squares"] = l_ / w if w and l_ and w > 0 else None
    h = HOLDERS.get(g.get("holder") or "")
    out["perp"] = h[1] if h else None
    out["inplane"] = h[2] if h else None
    return out


def sci(v, digits=2):
    """7.7e10 → '7.7×10¹⁰'。"""
    if v is None:
        return "—"
    m, e = f"{v:.{digits - 1}e}".split("e")
    sup = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
    return f"{m}×10{str(int(e)).translate(sup)}"


def _g(v):
    return "—" if v is None else f"{v:g}"


def summary_rows(g):
    """樣品頁「閘極與幾何」那幾列：[(標題, 文字)]。"""
    r = compute(g)
    rows = []
    for side, name in (("bg", "底閘"), ("tg", "頂閘")):
        s = r[side]
        if not s.get("on"):
            rows.append((name, "沒有"))
            continue
        if s["t"] is None:
            rows.append((name, f"{s['material']}（ε {_g(s['eps'])}）厚度還不知道：填厚度，或量 AFM 頂層 hBN"))
            continue
        auto = "（自動：頂層 hBN）" if s["t_src"] != "填的" else ""
        rows.append((name, f"{s['material']} {_g(round(s['t'], 2))} nm{auto}，ε {_g(s['eps'])} → "
                           f"{s['C']:.3g} nF/cm²，{sci(s['n_per_V'])} cm⁻²/V"))
    if r["w_um"] and r["l_um"]:
        rows.append(("通道", f"W {_g(r['w_um'])} µm × L {_g(r['l_um'])} µm（L/W = {r['squares']:.3g} 格）"))
    else:
        rows.append(("通道", "W、L 還沒填（填了 PPMS 的 R–H 會自動帶入，算片電阻和遷移率）"))
    if r["perp"]:
        h = HOLDERS[g["holder"]]
        rows.append(("樣品座", f"{h[0]}：{r['perp']} 垂直樣品（B⊥），{'、'.join(r['inplane'])} 在面內（B∥）"))
    else:
        rows.append(("樣品座", "還沒選（平行板 = y 垂直樣品；垂直板 = z 垂直樣品）"))
    return rows


def to_record(g):
    """要存回紀錄檔的 "gate"（去掉算出來的 t_auto）。"""
    out = {"bg": {k: g["bg"].get(k) for k in DEFAULT["bg"]}, "tg": {k: g["tg"].get(k) for k in DEFAULT["tg"]}}
    for k in ("w_um", "l_um", "holder"):
        out[k] = g.get(k)
    return out


def field_axis(holder, axis):
    """樣品座 + PPMS / 磁鐵的軸（x / y / z）→ "⊥"（垂直樣品）、"∥"（在面內）；不知道 → ""。"""
    h = HOLDERS.get(holder or "")
    a = str(axis or "").strip().lower()[:1]
    if not h or a not in "xyz" or not a:
        return ""
    return "⊥" if a == h[1] else "∥"


def axis_from_name(path):
    """檔名裡的磁場軸：…_By_…、Hz、B_x、field-x → "y" / "z" / "x"；看不出來 → ""。"""
    import os
    import re
    name = os.path.basename(str(path or ""))
    m = re.search(r"(?<![A-Za-z])(?:B|H|field)[ _-]?([xyzXYZ])(?![A-Za-z])", name)
    return m.group(1).lower() if m else ""


def for_sample(rec):
    """PPMS 等分析用：{"w_um", "l_um", "holder", "perp"}；沒有就是 None。"""
    g = settings(rec)
    r = compute(g)
    return {"w_um": r["w_um"], "l_um": r["l_um"], "holder": g.get("holder") or "", "perp": r["perp"]}
