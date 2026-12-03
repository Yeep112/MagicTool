"""新增蝕刻紀錄：先選「樣品種類」（測試片 / 實際樣品），再選「怎麼量」。
每一種只列出一定要填的格子（必填），其他都收在「選填」。精靈的排版和測試都用這裡的表（不用 Tk）。"""
from __future__ import annotations

from . import methods as MT

# ---------------------------------------------------------------------------------------------- ① 樣品種類
KINDS = {
    "test": dict(icon="🧪", title="測試片", sub="單純 hBN + marker", note="去光阻後量"),
    "stack": dict(icon="🥪", title="實際樣品", sub="hBN / graphene / hBN", note="光阻還在"),
}

# ---------------------------------------------------------------------------------------------- ② 怎麼量
TEST_PLANS = {
    "marker": dict(title="marker 當基準", tag="最常用", sio2="marker", mat="outside",
                   what="材料、marker 都從被吃過的地板量；marker 不會被吃，SiO2 被吃多少自動算出來"),
    "inside": dict(title="圖案內台階", tag="最簡單", sio2="none", mat="inside",
                   what="去光阻後在材料上量一個台階（保護區 − 蝕刻區）= 被吃掉的深度"),
    "sio2_step": dict(title="SiO2 台階", tag="旁邊留 SiO2", sio2="afm_step", mat="outside",
                      what="旁邊留一塊被光阻保護的 SiO2，量它的台階 = SiO2 被吃多少，再算材料"),
    "ellipsometer": dict(title="膜厚儀", tag="量 SiO2 厚度", sio2="ellipsometer", mat="outside",
                         what="膜厚儀量蝕刻前、後的 SiO2 厚度，再從地板量材料"),
    "custom": dict(title="自訂", tag="自己選量法", what="自己選 SiO2 和材料的量法"),
}
STACK_PLANS = {
    "auto": dict(title="自動", tag="填什麼算什麼", what="量到的都填：能算的算法都會算、互相比較（主要的用 R1 → R2 → R3）"),
    "R1b": dict(title="R1 marker 當基準", tag="最準・bottom", what="marker 不會被吃，拿它當尺；在只有 bottom hBN 的地方量"),
    "R1t": dict(title="R1 marker 當基準", tag="整疊", what="同 R1，在整疊（top + graphene + bottom）的地方量"),
    "R2": dict(title="R2 光阻當尺", tag="marker 一半蓋光阻", what="比 hBN 旁和 marker 上的光阻台階：不用 SiO2、不用知道光阻剩多少"),
    "R3b": dict(title="R3 以前的 r_SiO2", tag="沒有 marker・bottom", what="用以前同配方的 SiO2 蝕刻率，扣掉地板往下掉的量"),
    "R3t": dict(title="R3 以前的 r_SiO2", tag="沒有 marker・整疊", what="同 R3，在整疊的地方量"),
    "R2n": dict(title="R2n 以前的 r_PMMA", tag="沒有 marker", what="只量 hBN 旁的光阻台階，用以前的光阻蝕刻率"),
    "R4": dict(title="R4 殘留台階", tag="已經吃穿", what="hBN 吃完後留下的 SiO2 台階 → 選擇比 → 蝕刻率"),
}

# ---------------------------------------------------------------------------------------------- 每一格
# key → (符號, 名稱, 什麼時候量)；什麼時候：before 蝕刻前 / after 蝕刻後 / ref 以前的紀錄 / time 時間 / other
LABELS = {
    "steps": ("t", "蝕刻時間 (s)", "time"),
    # 測試片
    "mat_before": ("T", "材料厚度", "before"),
    "mat_out": ("H_out", "地板 → 材料頂", "after"),
    "mat_step": ("S", "圖案內台階", "after"),
    "marker_after_own": ("T'_m", "marker 自己的厚度", "after"),
    "sio2_step": ("S_SiO2", "SiO2 台階", "after"),
    "sio2_before": ("h", "SiO2 厚度", "before"),
    "sio2_after": ("h'", "SiO2 厚度", "after"),
    "resist_thickness": ("", "光阻厚度", "before"),
    "resist_after": ("", "光阻厚度", "after"),
    "line_width": ("", "pattern 線寬（開口寬度）", "other"),
    # 實際樣品
    "bot_before": ("T_bot", "bottom hBN 厚度", "before"),
    "top_before": ("T_top", "top hBN 厚度", "before"),
    "ph_before": ("P_h0", "hBN 旁的光阻台階", "before"),
    "pm_before": ("P_m0", "marker 上的光阻台階", "before"),
    "bot_out": ("H_bot", "地板 → bottom hBN", "after"),
    "tot_out": ("H_tot", "地板 → top hBN", "after"),
    "ph_after": ("P_h", "hBN 旁的光阻台階", "after"),
    "pm_after": ("P_m", "marker 上的光阻台階", "after"),
    "res_step": ("H_res", "殘留台階", "after"),
    "r_sio2_ref": ("r_SiO2", "以前的 SiO2 蝕刻率 (nm/s)", "ref"),
    "r_resist_ref": ("r_PMMA", "以前的光阻蝕刻率 (nm/s)", "ref"),
    "marker_delta": ("Δ_m", "marker 高度變化", "other"),
    "afm_sigma": ("", "單點量測的誤差", "other"),
    "meas_width": ("", "量測處的開口寬度", "other"),
    "ref_width": ("", "測試片的開口寬度", "other"),
    # 兩種都有
    "marker_before": ("T_m", "marker 厚度", "before"),
    "marker_out": ("H_m", "地板 → marker 頂", "after"),
}
TEST_SYM = {"marker_out": "H_m,out"}               # 測試片的符號（和推導動畫、計算過程一樣）
PHASE_NAMES = {"before": "蝕刻前", "after": "蝕刻後", "ref": "以前的紀錄", "time": "", "other": "其他"}

SIO2_REQ = {"marker": ["marker_before", "marker_out"], "afm_step": ["sio2_step"],
            "ellipsometer": ["sio2_before", "sio2_after"], "none": []}
SIO2_OPT = {"marker": ["marker_after_own"]}
MAT_REQ = {"inside": ["mat_step"], "outside": ["mat_before", "mat_out"]}
MAT_OPT = {"inside": ["mat_before"]}
TEST_MEASURE = ["mat_before", "mat_out", "mat_step", "marker_before", "marker_out", "marker_after_own", "sio2_step",
                "sio2_before", "sio2_after"]
TEST_EXTRA = ["resist_thickness", "resist_after", "line_width"]
STACK_MEASURE = list(MT.STACK_KEYS) + ["r_sio2_ref", "r_resist_ref"]
STACK_EXTRA = ["meas_width", "ref_width", "afm_sigma"]


def label(key, kind="test", phase=False):
    """「符號　名稱」；phase = 在名稱後面加（蝕刻前）/（蝕刻後）（選填那一區沒有分組標題時用）。"""
    sym, name, ph = LABELS[key]
    if kind == "test":
        sym = TEST_SYM.get(key, sym)
    txt = f"{sym}　{name}" if sym else name
    if phase and ph in ("before", "after"):
        txt += f"（{PHASE_NAMES[ph]}）"
    return txt


def symbol(key, kind="test"):
    sym = (TEST_SYM.get(key) if kind == "test" else None) or LABELS[key][0]
    return sym or LABELS[key][1]


def phase(key):
    return LABELS[key][2]


def test_plan_of(sio2, mat):
    """SiO2 量法 + 材料量法 → 對應的分類（沒有對應的 = 自訂）。"""
    for k, p in TEST_PLANS.items():
        if p.get("sio2") == sio2 and p.get("mat") == mat:
            return k
    return "custom"


def fields(kind, plan=None, sio2="marker", mat="outside"):
    """→ dict(req=必填, main=要填但不是每一格都必要（自動）, opt=這個方法可以多填的, other=其他量法的格子, extra=其他設定)。
    必填一定有蝕刻時間（steps）。"""
    if kind == "stack":
        if plan not in MT.METHOD_FIELDS:                     # 自動：量到的都填
            return dict(req=["steps"], main=list(STACK_MEASURE), opt=[], other=[], extra=list(STACK_EXTRA))
        used = MT.METHOD_FIELDS[plan]
        opt = [f for f in MT.METHOD_OPTIONAL.get(plan, [])]
        req = ["steps"] + [f for f in used if f not in opt]
        other = [f for f in STACK_MEASURE if f not in used]
        return dict(req=req, main=[], opt=opt, other=other, extra=list(STACK_EXTRA))
    req = ["steps"] + MAT_REQ.get(mat, []) + SIO2_REQ.get(sio2, [])
    opt = [f for f in MAT_OPT.get(mat, []) + SIO2_OPT.get(sio2, []) if f not in req]
    other = [f for f in TEST_MEASURE if f not in req + opt]
    return dict(req=req, main=[], opt=opt, other=other, extra=list(TEST_EXTRA))


def missing(kind, values, plan=None, sio2="marker", mat="outside"):
    """必填裡還沒填的格子（values：key → 文字）。"""
    return [k for k in fields(kind, plan, sio2, mat)["req"] if not str(values.get(k, "") or "").strip()]
