"""流暢度紀錄：每次在你電腦上發佈前的檢查（selftest --release）量到的數字，存在設定資料夾的 perf_history.csv。

雲端測試機是共用虛擬機，數字抖動很大、不能拿來比；真正有意義的是同一台電腦、版本和版本之間的比較。
發佈時會印出「和上一版比」，明顯變慢會提醒（但不擋發佈，擋發佈的是固定門檻）。
"""
from __future__ import annotations

import csv
import os
import platform
import sys
import time

FILE = "perf_history.csv"
FIELDS = ["time", "version", "machine", "python", "switch_med", "switch_max", "bg_gap", "draw_max", "anim_max",
          "bench"]                 # v0.80：速度基準（100 個元件顯示一次）：分得出「電腦這次比較忙」和「程式變慢」
LABELS = {"switch_max": "切換機台最慢", "bg_gap": "背景計算時畫面停頓", "anim_max": "蝕刻動畫最長一格",
          "draw_max": "單張圖最久繪製", "flake_raise": "Flake 拉到前面"}     # v0.64：Flake 在自己的視窗
SLOWER = 1.3          # 比上一版慢 30% 以上，而且多 15 ms 以上 → 提醒
SLOWER_MS = 15.0
BUSY = 1.25           # 速度基準比上一次慢 25% 以上 → 這次是電腦本身比較慢（同時在跑別的程式、省電模式…）


def path(base=None):
    if base is None:
        from .settings import data_dir
        base = data_dir()
    return os.path.join(str(base), FILE)


def machine():
    return f"{platform.node() or '?'} / {platform.system()} {platform.release()}"


def read_all(base=None):
    try:
        with open(path(base), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def last(base=None, same_machine=True):
    rows = read_all(base)
    if same_machine:
        rows = [r for r in rows if r.get("machine") == machine()]
    return rows[-1] if rows else None


def append(values, version, base=None):
    rec = {"time": time.strftime("%Y-%m-%d %H:%M"), "version": version, "machine": machine(),
           "python": sys.version.split()[0]}
    rec.update({k: f"{float(values[k]):.1f}" for k in FIELDS[4:] if k in values})
    fp = path(base)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    new = not os.path.exists(fp)
    if not new:
        _upgrade_header(fp)
    with open(fp, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(rec)
    return rec


def _upgrade_header(fp):
    """舊的紀錄檔欄位比較少（沒有 bench）：照現在的欄位重寫一次（舊的那幾筆新欄位空著），之後才不會欄位對不上。"""
    try:
        with open(fp, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            if list(rd.fieldnames or []) == FIELDS:
                return
            rows = [{k: r.get(k, "") for k in FIELDS} for r in rd]
        tmp = fp + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, fp)
    except OSError:
        pass


def busy(prev, cur):
    """這次的速度基準比上一次慢多少倍（例如 1.6）；慢不到 BUSY 倍、或有一邊沒量到 → None。"""
    try:
        a, b = float((prev or {}).get("bench") or 0), float((cur or {}).get("bench") or 0)
    except (TypeError, ValueError):
        return None
    return b / a if a > 0 and b > a * BUSY else None


BUSY_CAP = 1.5        # 切換門檻最多照電腦變慢的比例放寬到 1.5 倍（150 → 最多 225 ms）
BUSY_LAST = 5         # 「不忙時的速度基準」= 這台電腦最近 5 次收更新裡最快的一次（和 perf_baseline.json 的 user_bench_ms 一起比）


def always_slow(base=None, usual=None, ratio=1.5, n=3):
    """v0.95：最近 n 次收更新量到的速度基準都比 usual 慢超過 ratio 倍 = 這台電腦這陣子一直這麼慢，
    等幾分鐘也不會恢復（使用者電腦 2026-12-22 起 165 → 225 → 209 → 195 ms，每次白等 5 分鐘）。
    紀錄不到 n 次、沒有 usual → False（照舊等）。只決定「要不要等」，門檻不受影響。"""
    try:
        lim = float(usual) * float(ratio)
    except (TypeError, ValueError):
        return False
    if lim <= 0:
        return False
    vals = []
    for r in read_all(base):
        if r.get("machine") != machine():
            continue
        try:
            v = float(r.get("bench") or 0)
        except (TypeError, ValueError):
            continue
        if v > 0:
            vals.append(v)
    vals = vals[-n:]
    return len(vals) >= n and all(v > lim for v in vals)


def usual_bench(base=None, seed=None):
    """這台電腦「不忙的時候」的速度基準：最近 BUSY_LAST 次有量到的、加上 seed（perf_baseline.json 記的 user_bench_ms，
    2026-12-14 在使用者電腦量的 110 ms）裡面最小的那個。用最小的：沒過的那幾次（電腦在忙）也會記進來，取中位數會被它們帶偏，
    之後就永遠「和平常差不多」了。還沒有紀錄也沒有 seed → None。"""
    vals = []
    for r in read_all(base):
        if r.get("machine") != machine():
            continue
        try:
            v = float(r.get("bench") or 0)
        except (TypeError, ValueError):
            continue
        if v > 0:
            vals.append(v)
    vals = vals[-BUSY_LAST:]
    try:
        if seed and float(seed) > 0:
            vals.append(float(seed))
    except (TypeError, ValueError):
        pass
    return min(vals) if vals else None


def busy_factor(bench_now, base=None, seed=None):
    """v0.80（使用者 2026-12-22 同意）：切換門檻照「這次的速度基準 ÷ 這台電腦不忙時的速度基準」換算 → (倍數, 不忙時的基準)。
    只在電腦這次明顯比較慢（> BUSY 倍）時放寬，最多 BUSY_CAP 倍；比較快、差不多、沒有東西可以比 → 1.0（門檻照舊，不會變嚴）。
    速度基準是固定的 100 個 Label 顯示一次，和各頁有幾個元件無關：頁面變重不會讓它變大，所以程式變慢照樣擋得住。"""
    ref = usual_bench(base, seed)
    try:
        now = float(bench_now or 0)
    except (TypeError, ValueError):
        now = 0.0
    if not ref or now <= ref * BUSY:
        return 1.0, ref
    return min(now / ref, BUSY_CAP), ref


def compare(prev, cur, why=None):
    """回傳 (說明行, 明顯變慢的項目)。why = {項目: 那一次最慢的時候在做什麼}：明顯變慢的那一行下面接著印出來，
    不用再跑一次才知道原因。"""
    why = why or {}
    if not prev:
        return ["（這台電腦第一次記錄流暢度，下次發佈開始會和這次比較）"], []
    lines, slower = [f"和上一次比（v{prev.get('version')}，{prev.get('time')}）："], []
    for k, label in LABELS.items():
        try:
            a, b = float(prev[k]), float(cur[k])
        except (KeyError, TypeError, ValueError):
            continue
        mark = ""
        if b > a * SLOWER and b - a > SLOWER_MS:
            mark = "　⚠ 明顯變慢"
            slower.append(label)
        elif a > 0 and b < a * 0.77:
            mark = "　↓ 變快"
        lines.append(f"    {label}：{a:.0f} → {b:.0f} ms{mark}")
        if mark.endswith("明顯變慢") and why.get(k):
            lines.append(f"      └ {why[k]}")
    try:
        a, b = float(prev.get("bench") or 0), float(cur.get("bench") or 0)
    except (TypeError, ValueError):
        a = b = 0.0
    if a > 0 and b > 0:
        r = busy(prev, cur)
        lines.append(f"    電腦的速度基準（100 個元件顯示一次）：{a:.0f} → {b:.0f} ms"
                     + (f"　⚠ 這次電腦本身慢了 {(r - 1) * 100:.0f}%" if r else "　（差不多，上面的差別是程式造成的）"))
    return lines, slower
