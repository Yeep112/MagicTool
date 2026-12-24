"""圖上的字：中文 / English（v0.104.0）。論文、投影片要英文圖；介面照舊是中文。

作法：分析照舊畫中文，畫完最後一步 apply(fig) 才把圖上每一段文字換成英文（原文記在那個文字上，切回中文就還原）。
只換 Text（標題、軸、圖例、標註），不動線的 label：圖例點選、隱藏的線都用 label 記，不能跟著變。
新增分析時：圖上有新的中文就在 WORDS 加一句，tests/test_figlang.py 會把每個分析、每個選項都畫一次，還有中文就不過。
"""
from __future__ import annotations

import re

LANGS = ("中文", "English")
CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff01-\uff5e]")
_NOW = {"lang": LANGS[0]}

# 長的先換（排序在下面做）。值的前後空白有意義：括號、標點另外換成半形
WORDS = {
    # ---- 共用
    "沒有數值": "no values", "編號 → 文字結果": "numbers: see text result", "空白": "blank", "全部": "all", "原始與背景": "Raw and background",
    "原始檔": "raw file", "編修前": "before editing", "原始": "raw", "修正後": "corrected", "平均": "mean ", "殘差": "Residual",
    "自訂公式擬合": "Custom fit", "紅線 = 擬合": "red = fit", "紅虛線 = 擬合": "red dashed = fit", "擬合": "fit", "正規化": "normalized",
    "對數座標": "log axes", "對數": "log", "日期": "Date", "距離": "Distance", "點數": "Counts", "分布": "Distribution",
    "振幅對溫度": "Amplitude vs temperature", "振幅": "Amplitude", "強度（最高 = 1）": "Intensity (max = 1)",
    # ---- R–T、Tc、M–T
    "完整曲線（黃色 = 分析範圍）": "Full curve (yellow = analysis range)", "Tc 附近": "Near Tc", "d/dT（淡色）": "d/dT (faint)", "淡色": "faint",
    "中點": "midpoint", "零電阻 / 完全抗磁": "zero resistance / full diamagnetism", "最大斜率": "max slope ", "比較": " comparison",
    "正常態": "normal state", "低溫": "low T", "實線 = 降溫，虛線 = 升溫": "solid = cooling, dashed = warming",
    # ---- 磁場、Hall、2D 超導
    "Hall（虛線 = 擬合的斜率）": "Hall (dashed = fitted slope)", "磁阻 MR": "Magnetoresistance", "反對稱化": "antisymmetrized", "對稱化": "symmetrized",
    "兩種載子": "two-carrier", "縱向": "longitudinal", "相圖": " phase diagram", "垂直": "perpendicular", "平行": "parallel",
    "GL 擬合": "GL fit", "藍": "blue", "橘": "orange", "異向比": "Anisotropy ratio", "選同一個樣品 ⊥ 和 ∥ 的檔案": "Select the ⊥ and ∥ files of one sample",
    "就會畫異向比 γ(T)": "to plot the anisotropy γ(T)", "與": " and ", "I–V（對數座標）": "I–V (log axes)",
    "R–T（紅虛線 = Halperin–Nelson）": "R–T (red dashed = Halperin–Nelson)", "α = 3（紅虛線）的溫度 = T_BKT": "T where α = 3 (red dashed) = T_BKT",
    "直線和 T 軸的交點 = T_BKT": "Intercept with the T axis = T_BKT",
    "扣掉背景的振盪": "Oscillation, background removed", "每條往上錯開": "offset for clarity", "1/B 的 FFT": "FFT in 1/B",
    "FFT 峰的振幅": "FFT peak amplitude", "FFT 振幅": "FFT amplitude", "沒有寬長": "no W/L",
    "磁電導（點）與 HLN 擬合（線）": "Magnetoconductance (dots) and HLN fit (lines)", "選好幾個溫度的檔案": "Select files at several temperatures",
    "每個檔一個溫度": "one temperature per file", "就會畫 lφ(T)": "to plot lφ(T)",
    # ---- SQUID
    "Moment − 背景": "Moment − background", "應該是直線，和 T 軸的交點 = θ": "Should be linear; T-axis intercept = θ", "扣完背景": "Background subtracted",
    "已扣背景": "background subtracted", "內插": "interpolated", "體積分率（100% = 完全抗磁）": "Volume fraction (100% = full diamagnetism)",
    "最低溫的分率": "Fraction at the lowest T", "分率": "Fraction", "沒有退磁修正": "no demagnetization correction",
    # ---- Raman
    "扣背景後": "Background subtracted", "扣背景": "background subtracted", "前處理後": "after preprocessing", "背景": "Background", "多項式": "polynomial",
    "只用無峰區": "peak-free regions", "指數": "exponential", "手動": "manual", "錨點": "anchors", "自動": "auto", "無": "none",
    "往上平移": "offset for clarity", "平移疊圖": "offset for clarity", "雙聲子": "two-phonon", "峰寬（FWHM）": "FWHM", "峰寬": "Width", "峰位": "Peak position",
    "位置": "position", "強度（高度）": "Height", "強度": "Intensity", "面積": "Area", "兩峰間距": "Peak separation", "兩峰強度比": "Peak height ratio",
    "主峰 / Si 強度比": "Main peak / Si ratio", "厚度（強度比校正）": "Thickness (intensity-ratio calibration)", "層數（依材料規則）": "Layer number (material rule)",
    "可能單層": "likely monolayer", "多層 / 有應力摻雜": "multilayer / strained or doped", "可能": "likely ", "單層": "monolayer", "多層": "multilayer",
    "1 層": "1L", "2 層": "2L", "3 層": "3L", "4 層": "4L", "5 層": "5L", "以上": " or more", "塊材": "bulk",
    "低於門檻 / 沒選到": "below threshold / not selected", "區域裡": "in region", "平均光譜": "Mean spectrum", "只看": "only ", "帶狀 = ±1σ": "band = ±1σ",
    "沒有有效的點": "no valid points", "點": " points", "線掃描": "line scan", "深度": "depth", "變溫": "temperature series", "時間序列": "time series", "序列": "series",
    "條光譜": " spectra", "條": " spectra", "第幾條": "Spectrum no.", "溫度": "Temperature", "時間 (s)": "Time (s)",
    "這個檔案不是 mapping（只有一條光譜）": "Not a mapping file (only one spectrum)", "每條的峰位": "Peak position per spectrum",
    "每個角度的強度": "Intensity at each angle", "強度對角度": "Intensity vs angle", "偏振角度": "Polarization angle",
    "交叉 / 平行偏振的強度比": "Cross / parallel intensity ratio", "< 0.5 → A 模": "< 0.5 → A mode", "→ A 模": "→ A mode",
    "應變 ε（石墨烯）": "Strain ε", "摻雜 n（石墨烯）": "Doping n", "電洞摻雜軸": "hole-doping axis", "電洞摻雜 n": "Hole doping n", "應變軸": "strain axis",
    "應變 ε": "Strain ε", "> 0 = 拉伸": "> 0 = tensile", "虛線 = 等應變線，每": "dashed = iso-strain, every", "換算結果": "Converted", "原點 O": "origin O",
    "石墨烯 / 石墨": "Graphene / graphite", "石墨烯": "graphene", "黑磷（BP）": "Black phosphorus", "基板": "substrate",
    # ---- 蝕刻
    "蝕穿，下限": "etched through, lower bound", "蝕穿": "etched through", "蝕刻速率": "Etch rate", "相對蝕刻率（÷ 最寬線寬）": "Relative etch rate (÷ widest line)",
    "蝕刻率": "Etch rate", "蝕刻時間 t": "Etch time t", "蝕刻時間": "Etch time", "分段時為加總": "sum of segments", "蝕刻深度": " etch depth", "預測深度": "Predicted depth",
    "pattern 線寬": "Pattern line width", "線寬": "Line width", "紀錄編號 #": "Record no.", "紀錄（依時間）": "Record (by time)", "紀錄": "Record", "依時間": "by time",
    "依時間排序（點旁邊是紀錄編號）": "Sorted by time (labels = record no.)", "實心 = 材料、空心 = SiO2": "filled = material, open = SiO2", "材料": "Material",
    "選擇比": "Selectivity", "取數字": "numeric", "的時間": " ", "★ = 蝕刻": "★ = time to etch", "中心線": "center line", "平均線": "mean line",
    # ---- AFM
    "處理後": "processed", "平面校正": "plane levelled", "逐行校正": "row aligned", "中位數": "median", "遮罩": "mask", "不參與校正": "excluded",
    "基板 = 0": "substrate = 0", "佔": " ",
    "厚度": "Thickness", "高度": "Height", "扣掉基準線": "baseline removed", "pixel 數": "Pixels", "基板框": "substrate box", "flake 框": "flake box",
    "扣掉基板平面": "substrate plane removed", "顆粒門檻": "grain threshold", "扣掉範圍內的平面，中位數 = 0": "plane removed, median = 0", "基": "S",
    "整平前": "before leveling", "空間頻率": "Spatial frequency", "1D 功率譜密度（每一行平均）": "1D power spectral density (row average)", "位移": "Shift",
    "自相關": "Autocorrelation", "虛線 = 相關長度": "dashed = correlation length",
}
_ORDER = sorted(WORDS, key=len, reverse=True)
_WORD_RE = re.compile("|".join(re.escape(w) for w in _ORDER))
_DIR = {"升溫": "warming", "降溫": "cooling", "上掃": "up", "下掃": "down", "固定": "hold"}
_SEG = re.compile(r"(?:第)?(?<!分)(\d*)段 ?(升溫|降溫|上掃|下掃|固定)?")
_PUNCT = str.maketrans({"（": " (", "）": ")", "：": ": ", "，": ", ", "、": ", ", "；": "; ", "｜": " | ", "。": ". ", "「": '"', "」": '"',
                        "％": "%", "＝": "=", "　": " "})


def _seg(m):
    out = f"#{m[1]}" if m[1] else "#"
    return out + (f" {_DIR[m[2]]}" if m[2] else "")


def tr(text, protect=()):
    """一段圖上的字 → 英文。認不得的字原樣留著；protect：不能換的字（檔名可能是中文）。"""
    s = str(text)
    if not CJK.search(s):
        return s
    zh_first = bool(re.match(r"[\u4e00-\u9fff]", s))
    marks = {}
    for i, name in enumerate(sorted({str(p) for p in protect if p and CJK.search(str(p))}, key=len, reverse=True)):
        if name in s:
            marks[chr(0xE000 + i)] = name                      # 私用區的字：先換掉，最後放回來
            s = s.replace(name, chr(0xE000 + i))
    s = _SEG.sub(_seg, s)
    for zh, en in _DIR.items():
        if zh not in ("升溫", "降溫") or "= " + zh not in s:         # 「實線 = 降溫」整句在 WORDS 裡
            s = s.replace(zh, en)
    s = _WORD_RE.sub(lambda m: WORDS[m[0]], s).translate(_PUNCT)
    out = []
    for ln in s.split("\n"):
        ln = re.sub(r" {2,}", " ", ln)
        ln = re.sub(r"\( +", "(", ln)
        ln = re.sub(r" +([),:;])", r"\1", ln)
        ln = re.sub(r"(?<=[\w)]) \)", ")", ln)
        out.append(re.sub(r"\b1 spectra\b", "1 spectrum", ln.strip()))
    s = "\n".join(out)
    if zh_first and s[:1].islower():
        s = s[0].upper() + s[1:]
    for k, name in marks.items():
        s = s.replace(k, name)
    return s


def current():
    return _NOW["lang"]


def set_lang(name):
    _NOW["lang"] = name if name in LANGS else LANGS[0]


def apply(fig, lang=None, keep=(), protect=()):
    """圖上的每段文字換成 lang（預設用現在的設定）。keep：使用者自己打的字，整段不換；protect：檔名。→ 換了幾段。"""
    from matplotlib.text import Text
    lang = lang or current()
    n = 0
    if lang == LANGS[1]:
        keep = {str(k) for k in keep if k}
        for t in fig.findobj(Text):
            s = t.get_text()
            if s and s not in keep and CJK.search(s):
                en = tr(s, protect)
                if en != s:
                    t._mt_zh = (s, en)
                    t.set_text(en)
                    n += 1
        return n
    if not getattr(fig, "_mt_en", False):
        return 0
    for t in fig.findobj(Text):
        zh = getattr(t, "_mt_zh", None)
        if zh is not None and t.get_text() == zh[1]:           # 沒有被別人改過才還原
            t.set_text(zh[0])
            n += 1
        t._mt_zh = None
    return n


def hook(fig, protect=lambda: ()):
    """自己管畫圖流程的圖（AFM）：每次真的要畫（畫面、存檔都算）之前先換字。"""
    real = fig.draw

    def draw(renderer, *a, **k):
        sync(fig, protect=protect())
        return real(renderer, *a, **k)
    fig.draw = draw


def sync(fig, keep=(), protect=()):
    """依現在的設定換字，並記得這張圖換過（切回中文時才要找）。畫完圖、改樣式後呼叫。"""
    n = apply(fig, keep=keep, protect=protect)
    fig._mt_en = current() == LANGS[1]
    return n
