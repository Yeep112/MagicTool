"""處理方法（可以追溯）：匯出的結果附上「方法.txt」——檔案、參數、軟體版本，加一段可以直接貼進論文的方法敘述。

不碰 Tk（pytest 直接測）。敘述用分析的參數產生；沒有專門寫的分析用通用的一句。
"""
from __future__ import annotations

import os
import time

TC_EN = {"50%（中點）": "the temperature at which it drops to 50% of the normal-state value (midpoint)",
         "90%（onset）": "the temperature at which it drops to 90% of the normal-state value (onset)",
         "10%（零電阻 / 完全抗磁）": "the temperature at which it drops to 10% of the normal-state value",
         "最大斜率 |dy/dT|": "the temperature of the maximum slope |dy/dT|"}


def _v(params, key, default=""):
    v = (params or {}).get(key, default)
    if isinstance(v, (list, tuple)):
        lo, hi = (list(v) + [None, None])[:2]
        if lo is None and hi is None:
            return ""
        return f"{'' if lo is None else f'{lo:g}'}–{'' if hi is None else f'{hi:g}'}"
    return "" if v is None else str(v).strip()


def paper_sentence(instrument, analysis, params, version):
    """一段英文方法敘述（論文的 Methods 用）＋ 一句中文。"""
    p = params or {}
    sw = f"Magic Tool v{version}"
    if analysis in ("R–T 與 Tc", "M–T 與 Tc", "多樣品 R–T 比較", "多樣品 M–T 比較"):
        what = "resistance" if instrument == "PPMS" else "magnetic moment"
        rng = _v(p, "normal_range")
        tc = TC_EN.get(_v(p, "method"), "the selected criterion")
        en = (f"The superconducting transition temperature Tc was determined from the {what} as {tc}; "
              f"the normal-state value was taken {'between ' + rng + ' K' if rng else 'from the high-temperature plateau'}, "
              f"and cooling and warming sweeps were analyzed separately ({sw}).")
        zh = f"Tc 定義為{_v(p, 'method') or '所選的判斷方式'}（{sw}），降溫、升溫分開算。"
        return en, zh
    if analysis == "M–H 迴線":
        bg = _v(p, "bg_field")
        en = (f"Magnetization loops were split by field-sweep direction"
              + (f"; a linear background fitted for |H| ≥ {bg} was subtracted" if bg else "")
              + f"; for ferromagnetic loops, Ms and the linear background were obtained by fitting M = χH ± Ms to "
              + (f"|H| ≥ {bg}" if bg else "the highest 30% of the field range") + ", and Hc and Mr are averages of the two field directions"
              + f" ({sw}).")
        zh = f"M–H 依掃描方向分段" + (f"，扣除 |H| ≥ {bg} 擬合的線性背景" if bg else "") + "；鐵磁體用 M = χH ± Ms 擬合高場，Hc、Mr 取兩個方向的平均" + f"（{sw}）。"
        return en, zh
    if analysis in ("石墨烯 G / 2D 峰", "多檔峰值總表"):
        fit = bool(p.get("fit", True)) and str(p.get("fit")).lower() not in ("false", "0")
        en = (f"Raman spectra were baseline-corrected ({_v(p, 'baseline') or 'polynomial'}, order {_v(p, 'degree') or 3}) "
              f"and the G ({_v(p, 'G_win')} cm⁻¹) and 2D ({_v(p, 'D2_win')} cm⁻¹) peaks were "
              f"{'fitted with Lorentzian line shapes' if fit else 'located by their maxima'} ({sw}).")
        zh = f"Raman 先扣背景，再{'用 Lorentzian 擬合' if fit else '找最大值'} G、2D 峰（{sw}）。"
        return en, zh
    if analysis == "SdH 量子振盪（FFT、有效質量）":
        en = (f"Shubnikov–de Haas frequencies were obtained from the FFT of the background-subtracted resistance versus 1/B "
              f"(polynomial background, order {_v(p, 'poly') or 3}); the effective mass and the Dingle temperature were obtained from a "
              f"global Lifshitz–Kosevich fit, ΔR ∝ X/sinh X · exp(−2π²k_B T_D m*/ħeB) · cos(2πF/B + φ), to all temperatures ({sw}).")
        zh = f"SdH：扣多項式背景後對 1/B 做 FFT 求頻率；所有溫度一起用 Lifshitz–Kosevich 公式擬合有效質量和 Dingle 溫度（{sw}）。"
        return en, zh
    if instrument == "AFM":
        en = f"AFM images were processed and analyzed with {sw} (processing steps listed below)."
        zh = f"AFM 影像用 {sw} 處理與量測（處理步驟見下）。"
        return en, zh
    en = f"Data were analyzed with {sw} ({instrument}: {analysis}; parameters listed below)."
    zh = f"用 {sw} 分析（{instrument}：{analysis}，參數見下）。"
    return en, zh


def method_text(instrument, analysis, params, version, sources=(), labels=None, steps=(), when=None):
    """方法.txt 的內容。params = 參數文字（key → 值）；labels = key → 介面上的名稱；steps = 處理步驟（AFM）。"""
    labels = labels or {}
    when = when or time.strftime("%Y-%m-%d %H:%M:%S")
    en, zh = paper_sentence(instrument, analysis, params, version)
    out = ["處理方法（Magic Tool 自動產生）", "",
           f"軟體：Magic Tool v{version}", f"時間：{when}", f"機台：{instrument}", f"分析：{analysis}", "",
           "論文的方法敘述（可以直接貼）：", en, "", zh, ""]
    if steps:
        out.append("處理步驟：")
        out += [f"  {i}. {s}" for i, s in enumerate(steps, 1)]
        out.append("")
    if params:
        out.append("參數：")
        for k, v in params.items():
            if str(k).startswith("_"):
                continue
            out.append(f"  {labels.get(k, k)}：{_v(params, k) if not isinstance(v, bool) else ('是' if v else '否')}")
        out.append("")
    if sources:
        out.append("資料檔：")
        for s in sources:
            if isinstance(s, dict):
                nm = s.get("name") or os.path.basename(str(s.get("path", s.get("records", ""))))
                extra = "，".join(x for x in (f"{s['size']} bytes" if s.get("size") is not None else "",
                                              f"修改 {s['modified']}" if s.get("modified") else "",
                                              f"SHA-256 {s['sha256'][:16]}…" if s.get("sha256") else "") if x)
                out.append(f"  {nm}" + (f"（{extra}）" if extra else ""))
            else:
                out.append(f"  {os.path.basename(str(s))}")
        out.append("")
    out.append("同一個資料夾的 result.json 有完整的參數與檔案指紋（SHA-256），可以確認用的是同一份資料。")
    return "\n".join(out) + "\n"


def figure_metadata(instrument, analysis, params, version, sources=(), fmt="png"):
    """存圖時寫進圖檔的說明（PNG / PDF / SVG 的檔案內容裡，不會另外多一個檔）。JPG 不支援 → None。
    每種格式能用的欄位不一樣（SVG 不認得的欄位會出錯），這裡分開給。"""
    en, _ = paper_sentence(instrument, analysis, params, version)
    names = ", ".join(os.path.basename(str(s.get("path", "") if isinstance(s, dict) else s)) for s in sources)
    desc = (f"{instrument} / {analysis}. {en}" + (f" Files: {names}." if names else ""))[:2000]
    title, sw = f"{instrument} {analysis}", f"Magic Tool v{version}"
    fmt = str(fmt).lower().lstrip(".")
    if fmt == "png":
        return {"Title": title, "Software": sw, "Description": desc}
    if fmt == "pdf":
        return {"Title": title, "Subject": desc, "Creator": sw}
    if fmt == "svg":
        return {"Title": title, "Description": desc, "Creator": sw}
    return None
