"""AFM、Flake 定位、樣品頁的「一句話說結論」（v0.107.0，簡單模式用；量測頁的在 plain.py）。

每個函式回傳 (一句話, 這一頁怎麼看)。只用已經算好的數字，不自己下新的判斷：
  ‧ 高低差和雜訊分不開 → 直接說「看不出來」，不給厚度；
  ‧ 正反兩個方向差很多 → 說先不要用；
  ‧ 層數一定寫「如果是 hBN」；只有一兩層時 AFM 本來就不準，請人用 Raman 確認；
  ‧ 設計沒有檢查過（或檢查之後又改過）→ 說還沒檢查，不說沒問題。
算不出來就回空字串。tests/test_v1070.py 用已知答案的合成資料逐句檢查。
"""
from __future__ import annotations

import math

HBN_NM = 0.333
AFM_ABOUT = {
    "line": "上面那張是從正上方看的高度，越亮越高。下面是沿著那條線走過去的高低，中間高起來的就是這片樣品。",
    "boxes": "框在樣品上的平均高度，減掉框在旁邊基板上的，就是厚度。",
    "map": "顏色是每一個位置的厚度，越亮越厚。",
    "hist": "橫軸是高度。兩座山一座是基板、一座是樣品，中間隔多遠就是多厚。",
    "rough": "數字越小表面越平。圈起來的是找到的突起。",
}
SAMPLE_ABOUT = "中間由上到下是做過的每一步；點一步，右邊會出現那一步的細節和照片。"


def _ok(v):
    try:
        return v is not None and math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def nm(t):
    """厚度寫法：10 nm 以下留一位小數，再大就整數（多寫的位數沒有意義）。"""
    return f"{t:.1f}" if abs(t) < 9.95 else f"{t:.0f}"


def step_noise(res):
    """這次量測「高低差多小就和雜訊分不開」（nm）：3 倍不確定度，至少 0.3（一層的厚度）。"""
    s = 0.0
    for key in ("step", "boxes"):
        d = (res or {}).get(key) or {}
        if _ok(d.get("s_h")):
            s = max(s, float(d["s_h"]))
    hs = [float(h) for h in (res or {}).get("multi_h") or [] if _ok(h)]
    if len(hs) > 1:
        m = sum(hs) / len(hs)
        s = max(s, math.sqrt(sum((h - m) ** 2 for h in hs) / (len(hs) - 1)))
    return max(3 * s, 0.3)


def afm(mode, res, t=None, unit="nm", pair=None):
    """AFM。t = 目前的厚度（page.thickness()）；pair = (這個方向, 另一個方向) 或 None。"""
    about = AFM_ABOUT.get(mode, "")
    res = res or {}
    if not res:
        return "", ""
    if unit != "nm":
        return "", about
    if mode == "rough":
        ro, g = res.get("rough") or {}, res.get("grains") or {}
        if not ro.get("n") or not _ok(ro.get("Sq")):
            return "", about
        q = float(ro["Sq"])
        s = f"表面高高低低大約差 {q:.2g} nm" + ("，很平。" if q < 0.5 else "，不太平，可能有殘膠或氣泡。" if q > 2 else "。")
        if g.get("ok") and g.get("n"):
            s += f"找到 {g['n']} 個{'凹洞' if g.get('pits') else '突起'}。"
        return s, about
    if not _ok(t):
        why = {"line": "把線拉長一點，讓兩端都落在旁邊的基板上。", "boxes": "樣品上和旁邊的基板上都要各框一塊。"}.get(mode, "")
        return "這樣還看不出厚度。" + why, about
    t = abs(float(t))
    if pair and all(_ok(v) for v in pair) and abs(pair[0] - pair[1]) > max(1.0, 0.03 * max(abs(pair[0]), abs(pair[1]))):
        return f"來回兩次量到的不一樣（{nm(pair[0])} 和 {nm(pair[1])} nm），這個厚度先不要用。", about
    if t < step_noise(res):
        return "高低差太小，和雜訊分不開：看不出來這裡有沒有東西。", about
    if mode == "map":
        mp = res.get("map") or {}
        lo, hi = mp.get("p5"), mp.get("p95")
        if _ok(lo) and _ok(hi):
            even = hi - lo <= max(2.0, 0.1 * t)
            return f"這片平均 {nm(t)} nm 厚，" + ("各處差不多一樣厚。" if even else f"但是不均勻：大部分在 {nm(lo)} 到 {nm(hi)} nm。"), about
    n = max(1, int(round(t / HBN_NM)))
    if t < 1.5:
        return f"這片很薄，大約 {nm(t)} nm，可能只有幾層。這麼薄 AFM 不準，層數要用 Raman 確認。", about
    return f"這片大約 {nm(t)} nm 厚。如果是 hBN，大約 {n} 層。" if t <= 300 else f"這裡高低差大約 {nm(t)} nm。", about


def flake(done, contacts=0, leads=0, others=0, photo=0, issues=None):
    """Flake 定位。done = 五個步驟做完沒；photo = 對位最糟的程度（0 沒問題、1 注意、2 可能有錯）；
    issues = 檢查結果的清單（[] = 沒有問題；None = 還沒檢查，或檢查之後又改過）。"""
    about = "左邊照 1 到 5 的順序做，中間是設計圖，右邊是選到的東西。"
    tpl, aligned, target, arr, exported = (list(done) + [False] * 5)[:5]
    if photo >= 2:
        return "照片可能沒有對準。先回到第 2 步「對位」，看紅色的那一項。", about
    if not contacts:
        if target:
            return "樣品的形狀描好了，還沒有畫電極。", about
        if aligned:
            return "照片對好了，接著描出樣品的形狀。", about
        if tpl:
            return "範本放好了，接著開一張顯微鏡照片來對位。", about
        return "還是空的。從第 1 步開始：選範本，放到樣品的位置。", about
    s = f"畫好 {contacts} 條電極，" + ("都接到外面了。" if leads >= contacts else f"還有 {contacts - leads} 條沒有接到外面。" if leads else "還沒有接到外面。")
    if photo == 1:
        s += "照片的對位有一項要注意。"
    if issues is None:
        return s + "還沒檢查線有沒有太近或碰到別的東西。", about
    bad = sum(1 for i in issues if i.get("level") == "error")
    if bad:
        return s + f"檢查到 {bad} 個一定要改的地方。", about
    if issues:
        return s + f"檢查過，沒有一定要改的，有 {len(issues)} 個提醒。", about
    return s + ("檢查過沒有問題，也匯出了。" if exported else "檢查過沒有問題，可以匯出。" if leads >= contacts else "檢查過沒有問題。"), about


def _date(d):
    p = str(d or "").split("-")
    return f"{p[0]}/{p[1]}/{p[2]}" if len(p) == 3 else ""


def last_step(steps):
    """做到哪一步 = 時間軸最下面那一步（和畫面上看到的一樣）。不用日期排：很多步驟沒寫日期。"""
    return steps[-1] if steps else None


def sample(rec, name=lambda st: st.get("kind", "")):
    """樣品頁。rec = 紀錄；name(步驟) → 「Contact #2」。（還沒有紀錄檔、是照資料夾猜的：頁面自己那一行會寫。）"""
    rec = rec or {}
    steps, st = rec.get("steps") or [], rec.get("status") or {}
    about = SAMPLE_ABOUT
    if not steps:
        return "還沒有任何步驟。按「＋ 新增步驟」開始記。", about
    last = last_step(steps)
    day = _date(last.get("date_end") or last.get("date"))
    at = f"「{name(last)}」" + (f"（{day}）" if day else "")
    state = st.get("state", "active")
    why = f"原因：{st['reason']}。" if st.get("reason") else ""
    nxt = f"接下來：{st['next']}。" if st.get("next") else ""
    if state == "abandoned":
        return f"這顆不做了，停在{at}。{why}", about
    if state == "hold":
        return f"這顆先放著，做到{at}。{why}{nxt}", about
    if state == "measured":
        r = rec.get("results") or {}
        got = [f"低溫電阻 {r['r_ohm']:g} Ω"] if _ok(r.get("r_ohm")) else []
        got += [f"{r['tc_k']:g} K 變成超導"] if _ok(r.get("tc_k")) else []
        return f"這顆已經量完了，一共 {len(steps)} 步。" + (f"結果：{'、'.join(got)}。" if got else ""), about
    return f"{'這顆正在量測' if state == 'measuring' else f'做到{at}'}，一共 {len(steps)} 步。{nxt}", about
