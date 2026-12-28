"""每個分析的白話說明（v0.105.0，簡單模式用）：給沒有背景、第一次用的人看。

    short(機台, 分析)          一句話：這個分析回答什麼問題（左邊清單的小字）
    about(機台, 分析)          這張圖怎麼看（圖上面的小字）
    answer(機台, 分析, 結果)    把算出來的數字講成一句話（圖上面的大字）；沒有把握就回空字串，不要亂講

只說圖上真的看得到的事：不確定的寫「可能」，不下判斷。新的分析要加在 TEXT（tests/test_v1050.py 會檢查）。
"""
from __future__ import annotations

import re

import numpy as np

# (機台, 分析) → (這個分析回答什麼, 圖怎麼看)。同名的分析兩台共用時機台寫 "*"
TEXT = {
    ("PPMS", "曲線檢視"): ("先看看量到的資料", "把量到的數字直接畫出來，旁邊寫的是量了什麼。要換成別的，在「進階設定」改 X 軸、Y 軸。"),
    ("PPMS", "R–T 與 Tc"): ("幾度會變成超導？", "左圖是全部的資料，右圖放大電阻突然掉下來的地方。掉到一半時的溫度叫 Tc。"),
    ("PPMS", "R–H：磁阻與 Hall"): ("裡面有多少可以導電的電荷？", "加磁場時，旁邊會多出一個電壓（Hall 效應）。斜率越小，會動的電荷越多。"),
    ("PPMS", "兩種載子擬合（ρxx + ρxy）"): ("正電荷和負電荷是不是都在導電？", "Hall 的線彎彎的，常常是兩種電荷一起導電。虛線是用兩種電荷算出來的。"),
    ("PPMS", "SdH 量子振盪（FFT、有效質量）"): ("電阻隨磁場規律地上下跳動嗎？", "樣品很乾淨時電阻會規律振盪。振盪的快慢可以算出電荷有多少。"),
    ("PPMS", "弱局域化 / 反弱局域化（HLN）"): ("電子可以走多遠還記得自己的方向？", "磁場接近 0 的地方有一個小尖角，形狀可以算出這個距離。"),
    ("PPMS", "Hc2(T) 相圖與 GL 擬合"): ("多強的磁場會破壞超導？", "右圖的線下面是超導、上面不是。越冷，要越強的磁場才會破壞它。"),
    ("PPMS", "Hc2 異向性（⊥ 與 ∥）"): ("磁場從不同方向加，差多少？", "薄的超導體，磁場平行表面時比較不容易被破壞。兩條線差越多，越像一層薄片。"),
    ("PPMS", "BKT 轉變（2D 超導）"): ("很薄的超導體，幾度才真的沒有電阻？", "薄膜會先「快要超導」，再冷一點才真的變成 0。直線碰到橫軸的地方就是那個溫度。"),
    ("PPMS", "自訂公式擬合"): ("用自己的公式去對資料", "虛線是公式算出來的，越貼近資料點越好。R² 越接近 1 表示越吻合。"),
    ("PPMS", "多樣品 R–T 比較"): ("哪一個樣品比較早變成超導？", "每條線是一個樣品，高度調成一樣，方便比較誰在比較高的溫度掉下來。"),
    ("SQUID", "曲線檢視"): ("先看看量到的資料", "把量到的數字直接畫出來，旁邊寫的是量了什麼。要換成別的，在「進階設定」改 X 軸、Y 軸。"),
    ("SQUID", "M–T 與 Tc"): ("幾度會變成超導？", "超導體會把磁場推出去，所以磁性會突然變成負的。掉到一半時的溫度叫 Tc。"),
    ("SQUID", "M–H 迴線"): ("加磁場時，樣品的磁性怎麼變？", "磁場加大再減小走一圈。來回兩條線分開，表示樣品會記住磁場。"),
    ("SQUID", "扣基板背景"): ("把底下基板的訊號拿掉", "樣品很小，量到的多半是基板。扣掉以後才是樣品自己的。"),
    ("SQUID", "超導體積分率（ZFC / FC）"): ("有多少比例真的變成超導？", "100% 表示整塊都把磁場推出去。要先填樣品的長、寬、高。"),
    ("SQUID", "Curie–Weiss 擬合"): ("裡面的小磁鐵喜歡同方向還是反方向？", "右圖應該是直線，線碰到橫軸的溫度叫 θ。負的表示喜歡反方向排，正的表示喜歡同方向。"),
    ("SQUID", "自訂公式擬合"): ("用自己的公式去對資料", "虛線是公式算出來的，越貼近資料點越好。R² 越接近 1 表示越吻合。"),
    ("SQUID", "多樣品 M–T 比較"): ("哪一個樣品比較早變成超導？", "每條線是一個樣品，方便比較誰在比較高的溫度掉下來。"),
    ("Raman", "光譜檢視"): ("先看看量到的光譜", "用雷射照樣品，每種材料會在固定的位置出現尖峰，像指紋一樣。"),
    ("Raman", "石墨烯 G / 2D 峰"): ("這片石墨烯是不是只有一層？", "左邊的尖峰叫 G，右邊叫 2D。2D 比 G 高很多、又很瘦，通常就是一層。"),
    ("Raman", "依製程步驟比較（同一片）"): ("做完每一步，樣品有沒有變？", "同一片在不同步驟量的光譜疊在一起。尖峰移動，表示樣品被拉扯或帶電了。"),
    ("Raman", "材料峰分析（選材料）"): ("這片材料有幾層？", "兩個尖峰離得越遠，層數越多。虛線是電腦找到的峰。"),
    ("Raman", "背景扣除"): ("把底下慢慢變的背景拿掉", "虛線是電腦猜的背景。扣掉以後，尖峰的高度才可以比較。"),
    ("Raman", "Raman mapping（分布圖）"): ("整片上面哪裡一樣、哪裡不一樣？", "每一格是一個點的結果，顏色代表數字大小。顏色均勻表示整片差不多。"),
    ("Raman", "線掃描 / 序列（色圖）"): ("沿著一條線走，光譜怎麼變？", "橫軸是走到哪裡，亮的地方是尖峰。亮線歪掉，表示那裡和別的地方不一樣。"),
    ("Raman", "多檔峰值總表"): ("把很多個檔的結果排成一張表", "每一個點是一個檔，可以看出誰和別人不一樣。"),
    ("Raman", "應變 / 摻雜分解（ωG–ω2D）"): ("石墨烯被拉扯了，還是帶電了？", "點沿著藍線移動是被拉扯，沿著紅線移動是帶電。"),
    ("Raman", "偏振（XX / XY、角度）"): ("材料的晶體朝哪個方向？", "轉動樣品時尖峰忽高忽低，最高的方向就和晶體方向有關。"),
    ("Etching", "蝕刻速率趨勢"): ("最近蝕刻的速度穩不穩？", "每個點是一次蝕刻。點排得越平，機台越穩定。"),
    ("Etching", "多時間線性擬合"): ("一秒可以蝕刻掉多少？", "時間越久、蝕刻越深，連起來的斜線就是速度。"),
    ("Etching", "管制圖（製程穩定度）"): ("機台有沒有出現異常？", "點跑到上下兩條虛線外面（紅色），表示那次和平常不一樣。"),
    ("Etching", "反推蝕刻時間"): ("這次要蝕刻幾秒？", "右圖的橫線是想要的深度，★ 對應的時間就是建議的秒數。"),
    ("Etching", "條件比較（平均 ± 標準差）"): ("換了條件，速度差多少？", "長條越高越快。上面的線段越長，表示每次差越多。"),
    ("Etching", "線寬比較"): ("很細的線會不會蝕刻得比較慢？", "橫軸是線的寬度。越往左越細，速度掉下來就要多給一點時間。"),
}


def short(inst, name):
    return TEXT.get((inst, name), ("", ""))[0]


def about(inst, name):
    return TEXT.get((inst, name), ("", ""))[1]


def _num(s):
    m = re.search(r"[-+−]?\d+(?:\.\d+)?", str(s).replace("−", "-"))
    return float(m.group()) if m else float("nan")


def celsius(k):
    return f"攝氏 {k - 273.15:.0f} 度".replace("-", "−")


def _card(res, *starts):
    for lab, val, *rest in getattr(res, "card", None) or []:
        if any(str(lab).startswith(s) for s in starts):
            return str(val), (str(rest[0]) if rest else "")
    return None, ""


def _tc(inst, res):
    ts = [_num(c[1]) for c in res.card or [] if str(c[0]).startswith("Tc") and str(c[1]).rstrip().endswith("K")]
    ts = [t for t in ts if np.isfinite(t)]
    if not ts:
        return ""
    t = float(np.mean(ts))
    what = "電阻突然掉下來。掉到 0 就是超導" if inst == "PPMS" else "開始把磁場推出去，這是超導體的特徵"
    if inst == "PPMS" and "沒有降到 0" in str(getattr(res, "text", "")):       # v0.123
        return f"冷到 {t:.3g} K（{celsius(t)}）附近，電阻突然變小，但沒有掉到 0，還不能說是超導。"
    return f"冷到 {t:.3g} K（{celsius(t)}）附近，{what}。"


def _etch(res):
    rows = (res.summary or {}).get("rows") or []
    if not rows:
        return ""
    t, s, d = (float(rows[0].get(k, np.nan)) for k in ("建議時間 (s)", "± (s)", "目標深度 (nm)"))
    if not np.isfinite(t):
        return ""
    pm = f"，誤差大約 {max(s, 0.1):.1g} 秒" if np.isfinite(s) else ""
    if len(rows) == 1:
        return f"想蝕刻掉 {d:g} nm，大約要 {t:.0f} 秒{pm}。"
    ts = [float(r["建議時間 (s)"]) for r in rows if np.isfinite(r.get("建議時間 (s)", np.nan))]
    return f"想蝕刻掉 {d:g} nm：{len(rows)} 種做法各要 {min(ts):.0f} 到 {max(ts):.0f} 秒。先在中間的表點一筆這次要用的做法。"


def answer(inst, name, res):
    """結果 → 一句話。畫不出來、數字沒有把握 → ""（畫面就只寫「圖怎麼看」）。"""
    try:
        return _answer(inst, name, res)
    except Exception:                                          # 說明而已：算不出來就不說，不能影響畫圖
        return ""


def _answer(inst, name, res):
    if name in ("R–T 與 Tc", "M–T 與 Tc"):
        return _tc(inst, res)
    if name == "R–H：磁阻與 Hall":
        n, kind = _card(res, "n")
        return f"導電的主要是{'帶正電的「電洞」' if '電洞' in kind else '帶負電的「電子」'}，每平方公分大約 {n.replace(' cm⁻²', '')} 個。" \
            if n and ("電洞" in kind or "電子" in kind) else ""
    if name == "Hc2(T) 相圖與 GL 擬合":
        h, _ = _card(res, "Hc2(0)")
        t, _ = _card(res, "Tc(0)")
        return f"估計最冷的時候，大約要 {h.replace(' T', ' 特斯拉').strip()}的磁場才能破壞超導；不加磁場時，冷到 {t} 就會超導。" if h and t else ""
    if name == "BKT 轉變（2D 超導）":
        t, _ = _card(res, "T_BKT")
        return f"大約 {t}（{celsius(_num(t))}）才真的沒有電阻。" if t else ""
    if name == "SdH 量子振盪（FFT、有效質量）":
        f, _ = _card(res, "F")
        return f"算出來的振盪頻率是 {f}。先看左圖是不是真的有規律的起伏，沒有的話這個數字不能用。" if f else ""
    if name == "弱局域化 / 反弱局域化（HLN）":
        v, _ = _card(res, "lφ")
        return f"電子大約走 {v} 就會忘記原本的方向。" if v else ""
    if name == "M–H 迴線":
        hc, _ = _card(res, "Hc")                               # v0.124：鐵磁體
        if hc:
            return f"這是會記住磁場的材料（像磁鐵）：反方向加到 {hc} 才能把磁性消掉。"
        v, _ = _card(res, "H_c")
        return f"磁場加到大約 {v} 時，樣品的反應明顯改變。" if v else ""
    if name == "Curie–Weiss 擬合":
        v, _ = _card(res, "θ")
        x = _num(v) if v else np.nan
        if not np.isfinite(x) or len(res.card or []) > 3:
            return ""
        lean = "偏向一正一反交錯排列" if x < -1 else ("偏向排成同一個方向" if x > 1 else "幾乎互不影響")
        return f"裡面的小磁鐵{lean}（θ = {v}）。"
    if name == "超導體積分率（ZFC / FC）":
        for lab, val, *_r in res.card or []:
            if "%" in str(val):
                return f"大約有 {val} 的體積變成超導。"
        return ""
    if name == "石墨烯 G / 2D 峰":
        v, _ = _card(res, "層數參考")
        r, _ = _card(res, "I(2D)/I(G)")
        if not v:
            return ""
        if "單層" in v:
            return f"看起來像只有一層的石墨烯（2D 峰是 G 峰的 {_num(r):.1f} 倍高）。" if r else "看起來像只有一層的石墨烯。"
        return "看起來不只一層，或是被拉扯、帶電了。要確定的話用 AFM 量厚度。"
    if name == "材料峰分析（選材料）":
        v, _ = _card(res, "層數參考")
        return f"看起來大約是 {v}。" if v and "層" in v and len(v) < 12 else ""
    if name == "Raman mapping（分布圖）":
        s = res.summary or {}
        if s.get("total"):
            return f"量了 {s['total']} 個點，其中 {s['n']} 個點看得到訊號。"
        return ""
    if name == "線掃描 / 序列（色圖）":
        s = res.summary or {}
        return f"這個檔裡有 {s['n']} 條光譜，{s['n_ok']} 條找得到尖峰。" if s.get("n") else ""
    if name == "應變 / 摻雜分解（ωG–ω2D）":
        v, _ = _card(res, "應變")
        x = _num(v) if v else np.nan
        if not np.isfinite(x):
            return ""
        return f"估計{'被拉長' if x > 0 else '被壓縮'}了大約 {abs(x):.2g}%。" if abs(x) >= 0.02 else "幾乎沒有被拉扯。"
    if name == "反推蝕刻時間":
        return _etch(res)
    if name == "蝕刻速率趨勢":
        n = (res.summary or {}).get("records")
        return f"目前畫了 {n} 次蝕刻紀錄。" if n else ""
    if name.startswith("自訂公式"):
        v, _ = _card(res, "R²")
        x = _num(v) if v else np.nan
        return "" if not np.isfinite(x) else ("公式和資料很吻合。" if x > 0.99 else ("公式和資料大致吻合。" if x > 0.9 else "公式和資料對不太起來，換一個公式或縮小範圍試試。"))
    return ""
