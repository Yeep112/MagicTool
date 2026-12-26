"""功能地圖（v0.66）：⌕ 我想要…（F1）沒打字時，全部功能照頁面分組列出來；打字時一樣是搜尋。

‧ 搜尋的引擎是 yeep-core 的 findhelp（v0.66 起，和 LowTempAnalysis 同一套）：同義字（內建的「匯出 ↔ 輸出」…
  ＋ 這裡的 SYNONYMS ＋ 使用者自己加的 synonyms.json）、打錯一個字也找得到、用過的排前面、找不到時列最接近的 3 個。
‧ 使用次數：按鈕每按一次記一次（findhelp.UseLog，存在這台電腦的 usage.json，不上傳；舊版記在 app.state["use_n"] 的第一次會搬過去）；
  搜尋結果、地圖裡用得多的排前面，地圖最上面一組是「你最常用的」。
‧ 找不到的字：記在 search_misses.json（findhelp.MissLog），之後補同義字或說明。
‧ 快捷鍵：從說明裡的「（Ctrl+S）」這種字抓出來，地圖多一欄。
‧ ⇩ 匯出清單：全部功能＋使用次數存成 CSV（盤點、整理介面用）。
"""
from __future__ import annotations

import csv
import time

from . import guide
from ..yeep_core import findhelp as FH

MAX_COUNTS = 1500            # 最多記幾個功能的次數（超過丟掉用最少的）
TOP_N = 12                   # 地圖最上面「你最常用的」幾個
SAVE_EVERY = 10.0            # 次數最多幾秒存一次（關掉軟體時也存）

# Magic Tool 自己的同義字（一般的「匯出 ↔ 輸出」「刪除 ↔ 刪掉」在 findhelp.BASE_SYNONYMS）
SYNONYMS = (
    ("圖", "圖片", "照片", "影像", "image"),
    ("座標", "位置", "coord"),
    ("厚度", "高度", "thickness"),
    ("對位", "對齊", "align"),
)


def _data_file(name, app=None):
    """data 資料夾裡的檔；app 不是真的視窗（測試用的假 app，沒有 root）→ None（只記在記憶體，不碰這台電腦的檔）。"""
    if app is not None and getattr(app, "root", None) is None:
        return None
    try:
        from ..core import settings as S
        return str(S.data_dir() / name)
    except Exception:
        return None


def synonyms(app=None):
    """內建 ＋ Magic Tool 的 ＋ 使用者自己加的同義字（data 資料夾的 synonyms.json）。"""
    path = _data_file("synonyms.json", app) if app is not None else None
    return tuple(SYNONYMS) + (FH.load_synonyms(path) if path else ())


# ---------------------------------------------------------------------------------------------- 使用次數
def entry_key(entry):
    """搜尋清單的一筆 → 記次數用的 key（和 tips.mark_used 同一種）；說明卡片、設定這類 → None。"""
    title, where, desc, scope, act = entry
    kind, arg = act
    if kind in ("button", "analysis") and isinstance(arg, str):
        return guide.used_key(scope, arg)
    return None


def usage_log(app):
    """這台電腦的使用次數（findhelp.UseLog）；舊版 app.state["use_n"] 第一次會搬過來。"""
    lg = getattr(app, "_uselog", None)
    if lg is not None:
        return lg
    lg = FH.UseLog(_data_file("usage.json", app))
    lg.MAX = MAX_COUNTS
    st = getattr(app, "state", None)
    old = st.get("use_n") if isinstance(st, dict) else None
    if isinstance(old, dict) and old:
        for k, v in old.items():
            try:
                lg.n[str(k)] = lg.n.get(str(k), 0) + int(v)
            except (TypeError, ValueError):
                pass
        lg.dirty = True
        if lg.save() or lg.path is None:
            st.pop("use_n", None)                         # 搬好了：設定檔裡的舊次數拿掉
    lg._saved_at = time.time()
    try:
        app._uselog = lg
    except Exception:
        pass
    return lg


def counts(app):
    """{key: 次數}（flake_ribbon「★ 照我常用的補滿」、地圖排序用）。"""
    return usage_log(app).n


def add_use(app, keys):
    """這些 key 各加一次（tips.mark_used 每次按都會呼叫）；最多 SAVE_EVERY 秒存一次。"""
    if not keys:
        return
    lg = usage_log(app)
    for k in keys:
        lg.add(k)
    if time.time() - getattr(lg, "_saved_at", 0) > SAVE_EVERY:
        flush(app)


def flush(app):
    """存次數（軟體存設定、關掉時呼叫）。"""
    lg = getattr(app, "_uselog", None)
    if lg is not None:
        lg.save()
        lg._saved_at = time.time()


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
    return FH.keys_of(f"{entry[0]} {entry[2]}")


# ---------------------------------------------------------------------------------------------- 搜尋
def misses(app):
    ml = getattr(app, "_misslog", None)
    if ml is None:
        ml = FH.MissLog(_data_file("search_misses.json", app))
        try:
            app._misslog = ml
        except Exception:
            pass
    return ml


def _literal_first(res, query):
    """打的字本身（不是同義字）出現在標題的排最前面、在說明裡的其次（和 v0.66 以前一樣：打「大照片」先列「大照片…」，不是「圖層表」）。"""
    toks = [t for t in str(query).lower().split() if t]

    def rank(e):
        t, rest = e[0].lower(), f"{e[1]} {e[2]}".lower()
        if all(k in t for k in toks):
            return 0
        if all(k in t or k in rest for k in toks):
            return 1
        return 2
    return sorted(res, key=rank)          # sorted 是穩定的：同一級照 findhelp 原本的分數


def search(app, index, query, limit=80, guess=True, log=True):
    """每個字（或同義字、打錯一個字）都要出現；分數：標題 3、在哪裡 2、說明 1，再加用過的次數。
    找不到 → 記下這個字，回傳最接近的 3 個（app._finder_nearest = True）。
    guess=False：找不到就算了（v0.118：已經找到樣品、檔案）；log=False：不記（打的是樣品編號、檔名，那是資料，不是「缺少的功能」）。"""
    q = str(query or "").strip()
    try:
        app._finder_nearest = False
    except Exception:
        pass
    if not q:
        return list(index[:limit])
    n = counts(app)
    syn = synonyms(app)
    res = FH.search(index, q, fields=lambda e: (e[0], e[1], e[2]), synonyms=syn,
                    uses=lambda e: uses(app, e, n), limit=limit)
    if res:
        return _literal_first(res, q)
    if not guess:
        return []
    if log:
        misses(app).add(q)
    near = FH.nearest(index, q, fields=lambda e: (e[0], e[1], e[2]), synonyms=syn, k=3)
    try:
        app._finder_nearest = bool(near)
    except Exception:
        pass
    return near


# ---------------------------------------------------------------------------------------------- 地圖
def page_of(entry):
    """「Flake 定位 →「⋯ 更多 ▾」裡面」→ 「Flake 定位」。"""
    return entry[1].split(" →")[0].strip() or "其他"


def in_dialog(entry):
    """這個功能是不是在小視窗裡（要先按別的按鈕才看得到）。"""
    return len(entry) > 3 and entry[3] in guide.DIALOG_OPEN


def groups(app, index, current=None):
    """[(組名, [entry…])]：最上面「★ 你最常用的」（有用過才有），接著目前這一頁，其他頁照原本順序。
    每一組裡：用過的照次數排前面；沒用過的先列主畫面上直接看得到的，要先開小視窗才有的排後面（v0.111.0：
    以前第一次打開，最上面是「整批」小視窗裡的「開始」「停止」，這一頁的分析反而要往下找）。"""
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
        es = sorted(es, key=lambda e: (-uses(app, e, n), in_dialog(e), idx[id(e)]))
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
