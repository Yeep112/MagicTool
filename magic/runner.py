"""不開介面直接執行分析（Jupyter、自我測試、之後的批次功能共用；結果和介面完全一樣）。

    from magic.runner import run
    fig, res = run("PPMS", "R–T 與 Tc", [r"...\\300K_10K_4K_to_10K_300K.dat"], T_range="2, 12")
    print(res.text)
    res.tables["Tc"]            # pandas DataFrame
    fig                          # matplotlib Figure（在 notebook 會直接顯示）

Etching 的分析：sources 給紀錄 CSV 的路徑（或 DataFrame）。

會修改原始資料的分析（扣背景、對稱化、退磁修正…，介面上有「顯示原始（修正前）」的）：
    fig, res = run("Raman", "石墨烯 G / 2D 峰", [fp], view="修正後")     # 只畫扣背景後；"原始"、"對比" 也可以
    paths = save_views("Raman", "石墨烯 G / 2D 峰", [fp], folder="out")   # 修正後 / 原始 / 對比 各存一張（只算一次）
    has_raw("Raman", "光譜檢視")                                          # 這個分析有沒有原始 / 修正後可以選
"""
from __future__ import annotations

import os

from .core.columns import ColumnNotFound, fix_params, why_missing  # noqa: E402
from .core.plotstyle import PLOT_CYCLE  # noqa: E402（和介面同一份配色）


def list_analyses(instrument=None):
    from .core.registry import load_analyses
    a = load_analyses()
    if instrument:
        return [x.name for x in a.get(instrument, [])]
    return {k: [x.name for x in v] for k, v in a.items()}


def make_items(instrument, sources, colors=None):
    from .core.registry import INSTRUMENTS, Item
    from .readers import Dataset, load
    colors = colors or PLOT_CYCLE
    inst = INSTRUMENTS[instrument]
    if inst.source == "records":
        import pandas as pd
        from .etching.store import normalize, read_log
        src = sources[0] if isinstance(sources, (list, tuple)) else sources
        if isinstance(src, pd.DataFrame):
            df = src if "#" in src.columns else normalize(src)
            path = "(DataFrame)"
        else:
            df, path = read_log(src), os.fspath(src)
        return [Item(path, "紀錄", colors[0], Dataset(path, "Etching", df))]
    items = []
    for k, s in enumerate(sources):
        ds = load(s)
        items.append(Item(ds.path, os.path.splitext(ds.name)[0], colors[k % len(colors)], ds))
    return items


def parse_params(analysis, overrides=None):
    """預設值 + overrides（可以是文字或已經轉好的值）→ 分析用的參數 dict。"""
    p = {}
    overrides = overrides or {}
    for q in analysis.params:
        raw = overrides.get(q.key, q.default)
        if q.kind == "range" and isinstance(raw, (list, tuple)):
            p[q.key] = tuple(raw)
        else:
            p[q.key] = q.parse(raw)
    for k, v in overrides.items():                  # 「_」開頭 = 畫法的選擇（例如 _view：存原始 / 修正後 / 對比），不是參數
        if str(k).startswith("_"):
            p[k] = v
    unknown = {k for k in overrides if not str(k).startswith("_")} - {q.key for q in analysis.params}
    if unknown:
        raise KeyError(f"「{analysis.name}」沒有參數 {sorted(unknown)}；可用：{[q.key for q in analysis.params]}")
    return p


VIEW_NAMES = {"修正後": "corrected", "原始": "raw", "對比": "both", "corrected": "corrected", "raw": "raw",
              "both": "both"}


def _view_key(view):
    if view is None:
        return None
    v = VIEW_NAMES.get(str(view).strip())
    if v is None:
        raise ValueError(f"view 要是「修正後」「原始」或「對比」（收到 {view!r}）")
    return v


def has_raw(instrument, name):
    """這個分析會修改原始資料、可以選畫原始 / 修正後 / 對比嗎（介面上的「顯示原始（修正前）」）。"""
    from .core import rawview as RV
    from .core.registry import find
    a = find(instrument, name)
    return bool(a is not None and RV.has(a))


def run(instrument, name, sources, fig=None, progress=None, edits=True, view=None, fig_lang=None, **params):
    """fig_lang："English" = 圖上的字換成英文。
    edits：Raman 是否套用介面裡做的橡皮擦與手動背景（True = 套用，False = 用原始資料，
    或直接給 {路徑: 編修} dict）。
    view：會修改原始資料的分析要畫哪一種 ——「修正後」「原始」「對比」（None = 照參數 show_raw，和介面一樣）。"""
    v = _view_key(view)
    if v is not None:
        params["_view"] = v
    from .core.registry import find
    a = find(instrument, name)
    if a is None:
        raise KeyError(f"{instrument} 沒有「{name}」；可用：{list_analyses(instrument)}")
    items = make_items(instrument, sources)
    if instrument == "Raman" and edits:
        from .raman.edits import EditStore, apply_all
        snap = edits if isinstance(edits, dict) else EditStore().snapshot([it.path for it in items])
        snap = {os.path.normcase(os.path.abspath(k)): v for k, v in snap.items()}
        apply_all(items, snap)
    try:
        return _run(a, items, params, fig, progress, fig_lang)
    except ColumnNotFound as e:                               # 說清楚這是什麼檔，不是只列出一長串欄位
        why = next((w for w in (why_missing(it.data, e.name) for it in items if hasattr(it.data, "df")) if w), "")
        if why:
            e.args = (f"{why}（{e.args[0]}）",)
        raise


def _run(a, items, params, fig, progress, fig_lang):
    p, col_notes = fix_params(a.params, parse_params(a, params), items)
    from .core import plotstyle
    plotstyle.apply()
    if fig is None:
        from matplotlib.figure import Figure
        fig = Figure(figsize=(11, 5.5), layout="constrained")
    data = a.compute(items, dict(p), progress or (lambda k, n, t="": None)) if a.compute else None
    res = a.func(fig, items, p, data)
    res.warnings = list(res.warnings) + col_notes
    from .core.qd import tidy_legends
    tidy_legends(fig)
    if fig_lang:
        from .core import figlang
        figlang.apply(fig, "English" if str(fig_lang).lower().startswith("en") else "中文", protect=[it.label for it in items])
    return fig, res


def save_views(instrument, name, sources, folder=".", basename=None, views=("修正後", "原始", "對比"), fmt="png",
               dpi=200, edits=True, **params):
    """會修改原始資料的分析：同一份計算，修正後 / 原始 / 對比各畫一張、各存一個檔（檔名加 _修正後 / _原始 / _對比）。
    回傳 {"修正後": 路徑, …}。沒有原始 / 修正後可以選的分析只存一張（鍵是 "圖"）。"""
    from matplotlib.figure import Figure

    from .core import plotstyle
    from .core import rawview as RV
    from .core.records import safe_name
    from .core.registry import find
    a = find(instrument, name)
    if a is None:
        raise KeyError(f"{instrument} 沒有「{name}」；可用：{list_analyses(instrument)}")
    items = make_items(instrument, sources)
    if instrument == "Raman" and edits:
        from .raman.edits import EditStore, apply_all
        snap = edits if isinstance(edits, dict) else EditStore().snapshot([it.path for it in items])
        snap = {os.path.normcase(os.path.abspath(k)): v for k, v in snap.items()}
        apply_all(items, snap)
    p, _ = fix_params(a.params, parse_params(a, params), items)
    plotstyle.apply()
    data = a.compute(items, dict(p), lambda k, n, t="": None) if a.compute else None
    os.makedirs(folder, exist_ok=True)
    base = basename or safe_name(items[0].label if items else name)
    out = {}
    todo = [(_view_key(v), v) for v in views] if RV.has(a) else [(None, "圖")]
    for v, label in todo:
        fig = Figure(figsize=(11, 5.5), layout="constrained")
        q = dict(p, _view=v) if v else dict(p)
        a.func(fig, items, q, data)
        fp = os.path.join(folder, f"{base}{RV.suffix(v) if v else ''}.{fmt}")
        fig.savefig(fp, dpi=dpi, bbox_inches="tight")
        out[label] = fp
    return out
