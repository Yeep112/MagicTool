"""功能地圖（v0.66）：⌕ 我想要…（F1）沒打字時，全部功能照頁面分組列出來；打字時一樣是搜尋。

‧ 使用次數：按鈕每按一次記一次（只存在這台電腦的設定檔 app.state["use_n"]，不上傳）；
  搜尋結果、地圖裡用得多的排前面，地圖最上面一組是「你最常用的」。
‧ 同義字：打「輸出」也找得到「匯出」、打「刪掉」找得到「刪除」（SYNONYMS）。
‧ 快捷鍵：從說明裡的「（Ctrl+S）」這種字抓出來，地圖多一欄。
‧ ⇩ 匯出清單：全部功能＋使用次數存成 CSV（盤點、整理介面用）。
"""
from __future__ import annotations

import csv
import math
import re

from . import guide

MAX_COUNTS = 1500            # 最多記幾個功能的次數（超過丟掉用最少的）
TOP_N = 12                   # 地圖最上面「你最常用的」幾個

# 同一組裡的字互相代替（打其中一個，標題 / 說明裡有另一個也算找到）
SYNONYMS = (
    ("匯出", "輸出", "export", "存成", "另存"),
    ("存", "儲存", "save"),
    ("刪除", "刪掉", "移除", "拿掉", "delete"),
    ("打開", "開啟", "讀", "載入", "匯入", "open", "import"),
    ("復原", "還原", "undo"),
    ("設定", "選項", "偏好", "settings"),
    ("圖", "圖片", "照片", "影像", "image"),
    ("座標", "位置", "coord"),
    ("厚度", "高度", "thickness"),
    ("對位", "對齊", "align"),
    ("找", "搜尋", "尋找", "search", "find"),
    ("快捷鍵", "熱鍵", "hotkey", "shortcut"),
    ("說明", "教學", "help"),
)

_KEY_RE = re.compile(r"(?<![A-Za-z])((?:Ctrl|Alt|Shift|Cmd)(?:\s*\+\s*(?:Ctrl|Alt|Shift|Cmd))*\s*\+\s*"
                     r"(?:F\d{1,2}|[A-Za-z0-9]|Enter|Tab|Space|Delete|Del|Esc|←|→|↑|↓|[=+\-\[\]/,.])"
                     r"|F\d{1,2})(?![A-Za-z0-9])")


# ---------------------------------------------------------------------------------------------- 使用次數
def entry_key(entry):
    """搜尋清單的一筆 → 記次數用的 key（和 tips.mark_used 同一種）；說明卡片、設定這類 → None。"""
    title, where, desc, scope, act = entry
    kind, arg = act
    if kind in ("button", "analysis") and isinstance(arg, str):
        return guide.used_key(scope, arg)
    return None


def counts(app):
    n = app.state.get("use_n") if isinstance(getattr(app, "state", None), dict) else None
    return n if isinstance(n, dict) else {}


def add_use(app, keys):
    """這些 key 各加一次（tips.mark_used 每次按都會呼叫）。"""
    st = getattr(app, "state", None)
    if not isinstance(st, dict) or not keys:
        return
    n = st.get("use_n")
    if not isinstance(n, dict):
        n = st["use_n"] = {}
    for k in keys:
        try:
            n[k] = int(n.get(k, 0)) + 1
        except (TypeError, ValueError):
            n[k] = 1
    if len(n) > MAX_COUNTS:
        for k, _v in sorted(n.items(), key=lambda kv: kv[1])[:len(n) - MAX_COUNTS]:
            n.pop(k, None)


def uses(app, entry, n=None):
    k = entry_key(entry)
    if k is None:
        return 0
    n = counts(app) if n is None else n
    try:
        return int(n.get(k, 0))
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------------------------- 快捷鍵
def keys_of(entry):
    """說明裡寫到的快捷鍵（「Ctrl+S」「F1」）→ 「Ctrl+S / F1」；沒有 → ""。"""
    text = f"{entry[0]} {entry[2]}"
    out = []
    for m in _KEY_RE.finditer(text):
        k = re.sub(r"\s*\+\s*", "+", m.group(1))
        if k not in out:
            out.append(k)
    return " / ".join(out[:2])


# ---------------------------------------------------------------------------------------------- 搜尋
def _variants(token):
    t = token.lower()
    for grp in SYNONYMS:
        low = [g.lower() for g in grp]
        if t in low or any(len(g) >= 2 and g in t for g in low):
            return {t, *low}
    return {t}


def search(app, index, query, limit=80):
    """每個字（或它的同義字）都要出現；分數：標題 3、在哪裡 2、說明 1，再加用過的次數。"""
    q = [t for t in query.lower().split() if t]
    if not q:
        return list(index[:limit])
    n = counts(app)
    groups = [_variants(t) for t in q]
    scored = []
    for e in index:
        title, where, desc = e[0].lower(), e[1].lower(), e[2].lower()
        sc = 0
        ok = True
        for t, vs in zip(q, groups):
            hit = 0
            for v in vs:
                w = 1 if v != t else 1.5                      # 打的那個字本身比同義字多一點分
                if v in title:
                    hit = max(hit, 3 * w)
                elif v in where:
                    hit = max(hit, 2 * w)
                elif v in desc:
                    hit = max(hit, 1 * w)
            if not hit:
                ok = False
                break
            sc += hit
        if not ok:
            continue
        if title.startswith(q[0]):
            sc += 2
        sc += min(3.0, math.log1p(uses(app, e, n)))
        scored.append((-sc, len(title), e))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [e for _, _, e in scored[:limit]]


# ---------------------------------------------------------------------------------------------- 地圖
def page_of(entry):
    """「Flake 定位 →「⋯ 更多 ▾」裡面」→ 「Flake 定位」。"""
    return entry[1].split(" →")[0].strip() or "其他"


def groups(app, index, current=None):
    """[(組名, [entry…])]：最上面「★ 你最常用的」（有用過才有），接著目前這一頁，其他頁照原本順序。
    每一組裡：用過的照次數排前面，其他照原本順序。"""
    n = counts(app)
    by, order = {}, []
    for e in index:
        p = page_of(e)
        if p not in by:
            by[p] = []
            order.append(p)
        by[p].append(e)
    out = []
    used = sorted((e for e in index if uses(app, e, n) > 0), key=lambda e: -uses(app, e, n))
    if used:
        seen, top = set(), []
        for e in used:
            k = entry_key(e)
            if k in seen:
                continue
            seen.add(k)
            top.append(e)
            if len(top) >= TOP_N:
                break
        out.append(("★ 你最常用的", top))
    cur = guide.PAGE_NAMES.get(current, current) if current else None
    if cur in by:
        order.remove(cur)
        order.insert(0, cur)
    for p in order:
        es = by[p]
        idx = {id(e): i for i, e in enumerate(es)}
        es = sorted(es, key=lambda e: (-uses(app, e, n), idx[id(e)]))
        out.append((p, es))
    return out


# ---------------------------------------------------------------------------------------------- 匯出
def export_csv(app, index, path):
    """全部功能＋使用次數 → CSV（utf-8-sig：Excel 直接打開不會變亂碼）。→ 筆數"""
    n = counts(app)
    rows = 0
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["頁面", "在哪裡", "功能", "用過幾次", "快捷鍵", "做什麼"])
        for e in index:
            w.writerow([page_of(e), e[1], e[0], uses(app, e, n), keys_of(e), e[2].split("　")[0]])
            rows += 1
    return rows
